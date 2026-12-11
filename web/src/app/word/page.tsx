"use client";

import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  ApiError,
  estimateReview,
  fetchOverview,
  fetchReviewDetail,
  fetchReviewJob,
  fetchReviews,
  reviewDownloadUrl,
  startReviewJob,
  submitWordInlineFeedback,
  uploadLawyerFeedback,
  type WordClauseFeedbackPayload,
} from "@/lib/api";
import {
  cleanDealTitle,
  humanizeRiskLevel,
  humanizeTopic,
  parseInternalComment,
} from "@/lib/format";
import type {
  LiveEditPreview,
  OverviewResponse,
  ReviewDetail,
  ReviewEstimate,
  ReviewJobStatus,
  ReviewJobStep,
  ReviewRecord,
  ReviewSummary,
} from "@/lib/types";
import {
  applyEditInWord,
  exportOpenDocumentFile,
  initWordHost,
  jumpToClauseInWord,
  stripInternalCommentsInWord,
  type WordHostInfo,
} from "@/lib/wordBridge";
import { computeSurgicalDiffOps } from "@/lib/wordDiff";

type RiskFilter = "all" | "critical" | "high" | "medium";
type ReviewMode = "suggest" | "auto_redline";
type RiskLevel = ReviewRecord["edit"]["risk_level"];

interface LawyerDraft {
  replacement: string;
  externalComment: string;
}

interface IndexedRecord {
  rec: ReviewRecord;
  idx: number;
  key: string;
}

type WorkbenchItem =
  | { kind: "single"; item: IndexedRecord }
  | {
      kind: "table";
      id: string;
      title: string;
      highestRisk: RiskLevel;
      items: IndexedRecord[];
    };

const RISK_RANK: Record<RiskLevel, number> = {
  critical: 4,
  high: 3,
  medium: 2,
  low: 1,
};

function groupRecordsIntoWorkbenchItems(records: IndexedRecord[]): WorkbenchItem[] {
  const legacyGroupCounts: Record<string, number> = {};
  for (const entry of records) {
    const ed = entry.rec.edit;
    if (ed.table_group?.trim()) continue;
    const sec = (ed.section || "").trim();
    const isShortCellCandidate =
      Boolean(ed.target_span) &&
      ed.target_span.length <= 180 &&
      (/^(?:Exhibit|Schedule)\b/i.test(sec) ||
        (sec === "1" && (ed.clause_id === "insurance" || ed.clause_id === "sla_support")));
    if (isShortCellCandidate) {
      const legacyKey = `legacy:${sec}:${ed.clause_id}`;
      legacyGroupCounts[legacyKey] = (legacyGroupCounts[legacyKey] || 0) + 1;
    }
  }

  const out: WorkbenchItem[] = [];
  const tableMap = new Map<string, Extract<WorkbenchItem, { kind: "table" }>>();

  for (const entry of records) {
    const ed = entry.rec.edit;
    const explicitGroup = ed.table_group?.trim() || "";
    const sec = (ed.section || "").trim();
    const legacyKey = `legacy:${sec}:${ed.clause_id}`;
    const useLegacyGroup = !explicitGroup && (legacyGroupCounts[legacyKey] || 0) >= 3;

    if (!explicitGroup && !useLegacyGroup) {
      out.push({ kind: "single", item: entry });
      continue;
    }

    const groupId = explicitGroup ? `tg:${explicitGroup}` : legacyKey;
    const existing = tableMap.get(groupId);
    if (existing) {
      existing.items.push(entry);
      if (RISK_RANK[ed.risk_level] > RISK_RANK[existing.highestRisk]) {
        existing.highestRisk = ed.risk_level;
      }
    } else {
      const title = explicitGroup
        ? explicitGroup
        : `${sec ? `Section ${sec}` : humanizeTopic(ed.clause_id)} Table`;
      const created: Extract<WorkbenchItem, { kind: "table" }> = {
        kind: "table",
        id: groupId,
        title,
        highestRisk: ed.risk_level,
        items: [entry],
      };
      tableMap.set(groupId, created);
      out.push(created);
    }
  }

  // Collapse 1-item tables back into single cards so there is no pointless wrapper
  return out.map((node) =>
    node.kind === "table" && node.items.length === 1
      ? { kind: "single", item: node.items[0] }
      : node,
  );
}

const FALLBACK_STEPS: ReviewJobStep[] = [
  {
    id: "parse",
    label: "Read agreement & map parties",
    status: "active",
    detail: "Starting review…",
  },
  { id: "route", label: "Match playbook rules & route clauses", status: "pending" },
  { id: "evaluate", label: "Analyze clauses & draft redlines", status: "pending" },
  { id: "readability", label: "Verify Accept-All readability", status: "pending" },
  { id: "consistency", label: "Cross-section & partner pre-send audit", status: "pending" },
  { id: "finalize", label: "Prepare Track Changes & clean copy", status: "pending" },
];

function formatDurationRange(minSec: number, maxSec: number): string {
  if (maxSec < 90) {
    return `~${minSec}-${maxSec}s`;
  }
  const minMins = Math.max(1, Math.round(minSec / 60));
  const maxMins = Math.max(minMins + 1, Math.round(maxSec / 60));
  return `~${minMins}-${maxMins} min`;
}

function matchBestBaselineRunId(docName: string, reviews: ReviewSummary[]): string {
  if (reviews.length === 0) return "";
  const normDoc = cleanDealTitle(docName).toLowerCase();
  if (!normDoc || normDoc === "open word document") {
    return reviews[0].run_id;
  }
  const docWords = new Set(normDoc.split(/\s+/).filter((w) => w.length > 2));
  let bestId = reviews[0].run_id;
  let bestScore = -1;
  for (const r of reviews) {
    const title = cleanDealTitle(r.source_name).toLowerCase();
    if (title === normDoc) return r.run_id;
    const words = title.split(/\s+/).filter((w) => w.length > 2);
    const overlap = words.filter((w) => docWords.has(w)).length;
    if (overlap > bestScore) {
      bestScore = overlap;
      bestId = r.run_id;
    }
  }
  return bestId;
}

export default function WordTaskpanePage() {
  const [hostInfo, setHostInfo] = useState<WordHostInfo>({
    isWordHost: false,
    platform: "Connecting…",
    supportsTrackChanges: false,
    supportsComments: false,
    documentName: "Open_Word_Document.docx",
  });
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [recentReviews, setRecentReviews] = useState<ReviewSummary[]>([]);
  const [selectedExistingId, setSelectedExistingId] = useState("");
  const [detail, setDetail] = useState<ReviewDetail | null>(null);

  const [dealPreset, setDealPreset] = useState<"standard" | "100k" | "250k" | "custom">("standard");
  const [customDealValue, setCustomDealValue] = useState("");
  const [paperType, setPaperType] = useState<"auto" | "customer_paper" | "our_paper">("auto");
  const [reviewMode, setReviewMode] = useState<ReviewMode>("suggest");
  const [includeInternalNotes, setIncludeInternalNotes] = useState(false);

  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [estimate, setEstimate] = useState<ReviewEstimate | null>(null);
  const [estimating, setEstimating] = useState(false);
  const [starting, setStarting] = useState(false);
  const [budgetExceededPrompt, setBudgetExceededPrompt] = useState(false);
  const [activeJob, setActiveJob] = useState<ReviewJobStatus | null>(null);

  const [riskFilter, setRiskFilter] = useState<RiskFilter>("all");
  const [hideApplied, setHideApplied] = useState(false);
  const [appliedKeys, setAppliedKeys] = useState<Record<string, boolean>>({});
  const [dismissedKeys, setDismissedKeys] = useState<Record<string, boolean>>({});
  const [customDrafts, setCustomDrafts] = useState<Record<string, LawyerDraft>>({});
  const [editingKey, setEditingKey] = useState("");
  const [busyKey, setBusyKey] = useState("");
  const [bulkStatus, setBulkStatus] = useState<{
    active: boolean;
    current: number;
    total: number;
    label: string;
  }>({
    active: false,
    current: 0,
    total: 0,
    label: "",
  });
  const [strippingComments, setStrippingComments] = useState(false);
  const [readyForCustomerDone, setReadyForCustomerDone] = useState(false);
  const [learningPromptDismissed, setLearningPromptDismissed] = useState(false);
  const [learningSubmitting, setLearningSubmitting] = useState(false);
  const [learningResult, setLearningResult] = useState<{
    capturedCount: number;
    prsGenerated: number;
    autoAcceptedCount: number;
    pendingCount: number;
  } | null>(null);

  const [showLearnFromFinalPanel, setShowLearnFromFinalPanel] = useState(false);
  const [learnBaselineRunId, setLearnBaselineRunId] = useState("");
  const [learnFinalFile, setLearnFinalFile] = useState<File | null>(null);
  const [learnFinalSubmitting, setLearnFinalSubmitting] = useState(false);
  const [learnFinalResult, setLearnFinalResult] = useState<{
    feedbackCount: number;
    prsGenerated: number;
    autoAcceptedCount: number;
    pendingCount: number;
  } | null>(null);

  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  const customValId = useId();
  const paperTypeId = useId();
  const existingSelectId = useId();
  const learnBaselineSelectId = useId();
  const learnFallbackFileId = useId();
  const editWordingId = useId();
  const editCommentId = useId();

  const autoScannedRef = useRef(false);
  const pendingAutoApplyDetailRef = useRef<ReviewDetail | null>(null);
  const reviewModeRef = useRef<ReviewMode>("suggest");
  reviewModeRef.current = reviewMode;
  const includeInternalRef = useRef(false);
  includeInternalRef.current = includeInternalNotes;

  const refreshSidebarData = useCallback(async () => {
    try {
      const [ov, list] = await Promise.all([fetchOverview(), fetchReviews()]);
      setOverview(ov);
      setRecentReviews(list);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? `Cannot reach Rulebook API (${err.message}). Start 'uv run rulebook serve'.`
          : "Cannot reach Rulebook API.",
      );
    }
  }, []);

  useEffect(() => {
    let active = true;
    void (async () => {
      const info = await initWordHost();
      if (active) setHostInfo(info);
    })();
    void refreshSidebarData();
    return () => {
      active = false;
    };
  }, [refreshSidebarData]);

  useEffect(() => {
    if (recentReviews.length > 0 && !learnBaselineRunId) {
      setLearnBaselineRunId(matchBestBaselineRunId(hostInfo.documentName, recentReviews));
    }
  }, [hostInfo.documentName, learnBaselineRunId, recentReviews]);

  const effectiveDealValue = useMemo(() => {
    if (dealPreset === "100k") return "100000";
    if (dealPreset === "250k") return "250000";
    if (dealPreset === "custom") return customDealValue.trim();
    return "";
  }, [dealPreset, customDealValue]);

  const recordKey = useCallback(
    (rec: ReviewRecord, idx: number) => `${rec.edit.paragraph_index}:${rec.edit.clause_id}:${idx}`,
    [],
  );

  const scanOpenDocument = useCallback(
    async (reuseCachedFile = false) => {
      setErrorMsg("");
      setEstimating(true);
      try {
        const docFile =
          reuseCachedFile && pendingFile
            ? pendingFile
            : await exportOpenDocumentFile(hostInfo.documentName);
        if (!reuseCachedFile || !pendingFile) {
          setPendingFile(docFile);
        }
        const fd = new FormData();
        fd.append("file", docFile);
        if (effectiveDealValue) fd.append("deal_value", effectiveDealValue);
        fd.append("paper_type", paperType);
        const est = await estimateReview(fd);
        setEstimate(est);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Could not scan open Word document.");
      } finally {
        setEstimating(false);
      }
    },
    [effectiveDealValue, hostInfo.documentName, paperType, pendingFile],
  );

  // Auto-scan the active Word document once when opened inside Word
  useEffect(() => {
    if (!hostInfo.isWordHost || detail || activeJob || autoScannedRef.current) return;
    autoScannedRef.current = true;
    void scanOpenDocument(false);
  }, [activeJob, detail, hostInfo.isWordHost, scanOpenDocument]);

  // Re-estimate ($0) automatically when Deal Size or Contract Type changes if file already captured
  useEffect(() => {
    if (!pendingFile || detail || activeJob) return;
    const timer = window.setTimeout(() => {
      void scanOpenDocument(true);
    }, 150);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [effectiveDealValue, paperType]);

  const applySpecificEntries = useCallback(
    async (
      entries: IndexedRecord[],
      draftsMap: Record<string, LawyerDraft>,
      appliedMap: Record<string, boolean>,
      dismissedMap: Record<string, boolean>,
      filterRemainingOnly: boolean,
      autoTriggered = false,
    ) => {
      const queue = entries.filter(({ rec, key }) => {
        if (!rec.edit.target_span) return false;
        if (filterRemainingOnly && (appliedMap[key] || dismissedMap[key])) return false;
        return true;
      });

      if (queue.length === 0) {
        setStatusMsg("No unapplied redlines left to insert.");
        return;
      }

      setErrorMsg("");
      setBulkStatus({
        active: true,
        current: 0,
        total: queue.length,
        label: autoTriggered ? "Auto-redlining open document…" : "Applying redlines…",
      });

      let appliedCount = 0;
      let missedCount = 0;
      try {
        for (let q = 0; q < queue.length; q += 1) {
          const { rec, key } = queue[q];
          const secLabel = rec.edit.section ? `Section ${rec.edit.section} ` : "";
          setBulkStatus({
            active: true,
            current: q + 1,
            total: queue.length,
            label: `${secLabel}${humanizeTopic(rec.edit.clause_id)}`,
          });
          const draft = draftsMap[key];
          const effectiveEdit = draft
            ? {
                ...rec.edit,
                replacement_span: draft.replacement,
                external_comment: draft.externalComment,
              }
            : rec.edit;

          const res = await applyEditInWord(effectiveEdit, {
            includeInternalNote: includeInternalRef.current,
          });
          if (res.applied) {
            appliedCount += 1;
            setAppliedKeys((prev) => ({ ...prev, [key]: true }));
          } else {
            missedCount += 1;
          }
        }
        setStatusMsg(
          `${autoTriggered ? "Auto-redlined" : "Applied"} ${appliedCount} of ${queue.length} clause(s) with Track Changes${
            missedCount > 0 ? ` (${missedCount} need manual review)` : ""
          }.`,
        );
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Bulk apply requires Microsoft Word.");
      } finally {
        setBulkStatus({ active: false, current: 0, total: 0, label: "" });
      }
    },
    [],
  );

  const applyRecordList = useCallback(
    async (
      targetDetail: ReviewDetail,
      filterRemainingOnly: boolean,
      draftsMap: Record<string, LawyerDraft>,
      appliedMap: Record<string, boolean>,
      dismissedMap: Record<string, boolean>,
      autoTriggered = false,
    ) => {
      const entries: IndexedRecord[] = targetDetail.records.map((rec, idx) => ({
        rec,
        idx,
        key: recordKey(rec, idx),
      }));
      await applySpecificEntries(
        entries,
        draftsMap,
        appliedMap,
        dismissedMap,
        filterRemainingOnly,
        autoTriggered,
      );
    },
    [applySpecificEntries, recordKey],
  );

  const handleStartReview = async (overrideBudget = false) => {
    setErrorMsg("");
    setStatusMsg("");
    setBudgetExceededPrompt(false);
    setStarting(true);
    try {
      const docFile = pendingFile ?? (await exportOpenDocumentFile(hostInfo.documentName));
      if (!pendingFile) setPendingFile(docFile);

      const fd = new FormData();
      fd.append("file", docFile);
      if (effectiveDealValue) fd.append("deal_value", effectiveDealValue);
      fd.append("paper_type", paperType);
      if (overrideBudget) fd.append("override_budget", "true");

      const job = await startReviewJob(fd);
      setActiveJob(job);
    } catch (err) {
      if (err instanceof ApiError && err.status === 402) {
        setBudgetExceededPrompt(true);
      }
      setErrorMsg(err instanceof Error ? err.message : "Could not start review.");
    } finally {
      setStarting(false);
    }
  };

  const activeJobId = activeJob?.job_id ?? "";
  const activeJobStatus = activeJob?.status ?? "";

  useEffect(() => {
    if (!activeJobId || activeJobStatus !== "running") return;
    let cancelled = false;
    const poll = async () => {
      try {
        const latest = await fetchReviewJob(activeJobId);
        if (cancelled) return;
        if ((latest.status === "completed" || latest.status === "incomplete") && latest.detail) {
          const loaded = latest.detail;
          setActiveJob(null);
          setDetail(loaded);
          setAppliedKeys({});
          setDismissedKeys({});
          setCustomDrafts({});
          setEditingKey("");
          setReadyForCustomerDone(false);
          setLearningPromptDismissed(false);
          setLearningResult(null);
          setLearnFinalResult(null);
          setSelectedExistingId(loaded.run_id);
          void refreshSidebarData();

          if (reviewModeRef.current === "auto_redline" && hostInfo.isWordHost) {
            pendingAutoApplyDetailRef.current = loaded;
          } else {
            setStatusMsg(
              `Review ready: ${loaded.edit_count} suggested redline(s), ${loaded.untouched_favorable_count} favorable clause(s) kept untouched.`,
            );
          }
        } else if (latest.status === "failed") {
          setActiveJob(null);
          setErrorMsg(latest.error || "Contract review failed.");
        } else {
          setActiveJob(latest);
        }
      } catch {
        // Retry next tick
      }
    };
    void poll();
    const timer = window.setInterval(() => {
      void poll();
    }, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeJobId, activeJobStatus, hostInfo.isWordHost, refreshSidebarData]);

  // Execute auto-redline immediately after review lands in state
  useEffect(() => {
    const queued = pendingAutoApplyDetailRef.current;
    if (!queued || detail?.run_id !== queued.run_id) return;
    pendingAutoApplyDetailRef.current = null;
    void applyRecordList(queued, false, {}, {}, {}, true);
  }, [applyRecordList, detail]);

  const handleLoadExistingReview = async (runId: string) => {
    setSelectedExistingId(runId);
    if (!runId) return;
    setErrorMsg("");
    setStatusMsg("");
    try {
      const loaded = await fetchReviewDetail(runId);
      setDetail(loaded);
      setAppliedKeys({});
      setDismissedKeys({});
      setCustomDrafts({});
      setEditingKey("");
      setReadyForCustomerDone(false);
      setLearningPromptDismissed(false);
      setLearningResult(null);
      setLearnFinalResult(null);
      setStatusMsg(`Loaded ${cleanDealTitle(loaded.source_name)} (${loaded.edit_count} redlines).`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not load selected review.");
    }
  };

  const handleJump = async (
    targetSpan: string,
    rationale: string,
    section: string,
    paragraphIndex?: number,
  ) => {
    setErrorMsg("");
    try {
      const found = await jumpToClauseInWord(
        targetSpan || rationale || "",
        section,
        paragraphIndex,
      );
      if (!found) {
        setStatusMsg(
          `Could not auto-scroll to Section ${section || "?"}: text may have changed in the document.`,
        );
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Locate requires Microsoft Word.");
    }
  };

  const handleApplyOne = async (rec: ReviewRecord, idx: number, overrideDraft?: LawyerDraft) => {
    const key = recordKey(rec, idx);
    const draft = overrideDraft ?? customDrafts[key];
    const effectiveEdit = draft
      ? {
          ...rec.edit,
          replacement_span: draft.replacement,
          external_comment: draft.externalComment,
        }
      : rec.edit;

    setBusyKey(key);
    setErrorMsg("");
    try {
      const res = await applyEditInWord(effectiveEdit, {
        includeInternalNote: includeInternalNotes,
      });
      if (!res.applied) {
        setErrorMsg(res.reason || "Could not locate target span in open Word document.");
        return;
      }
      setAppliedKeys((prev) => ({ ...prev, [key]: true }));
      if (editingKey === key) setEditingKey("");
      setStatusMsg(
        `Applied ${draft ? "your edited " : ""}${humanizeTopic(rec.edit.clause_id)}${
          res.commented ? " + comment" : ""
        }.`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Apply requires Microsoft Word.");
    } finally {
      setBusyKey("");
    }
  };

  const handleDismissOne = (rec: ReviewRecord, idx: number) => {
    const key = recordKey(rec, idx);
    if (editingKey === key) setEditingKey("");
    setDismissedKeys((prev) => ({ ...prev, [key]: true }));
  };

  const handleStripForCustomer = async () => {
    setStrippingComments(true);
    setErrorMsg("");
    try {
      const res = await stripInternalCommentsInWord();
      setReadyForCustomerDone(true);
      if (res.deleted === 0 && res.cleaned === 0) {
        setStatusMsg(
          `Ready for customer: verified 0 internal notes remain (${res.remaining} counterparty comment(s) kept).`,
        );
      } else {
        setStatusMsg(
          `Ready for customer: removed ${res.deleted} internal note(s), trimmed ${res.cleaned}; ${res.remaining} counterparty comment(s) kept.`,
        );
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Comment cleanup requires Microsoft Word.");
    } finally {
      setStrippingComments(false);
    }
  };

  const handleResetToNewReview = () => {
    setDetail(null);
    setActiveJob(null);
    setAppliedKeys({});
    setDismissedKeys({});
    setCustomDrafts({});
    setEditingKey("");
    setReadyForCustomerDone(false);
    setLearningPromptDismissed(false);
    setLearningResult(null);
    setLearnFinalResult(null);
    setSelectedExistingId("");
    setStatusMsg("");
    setErrorMsg("");
    if (hostInfo.isWordHost) {
      void scanOpenDocument(false);
    }
  };

  const customizedWordingEntries = useMemo(() => {
    if (!detail) return [] as IndexedRecord[];
    return detail.records
      .map((rec, idx) => ({ rec, idx, key: recordKey(rec, idx) }))
      .filter(({ rec, key }) => {
        const draft = customDrafts[key];
        if (!draft) return false;
        return draft.replacement.trim() !== rec.edit.replacement_span.trim();
      });
  }, [customDrafts, detail, recordKey]);

  const appliedCustomizedCount = useMemo(
    () => customizedWordingEntries.filter(({ key }) => Boolean(appliedKeys[key])).length,
    [appliedKeys, customizedWordingEntries],
  );

  const dismissedEntries = useMemo(() => {
    if (!detail) return [] as IndexedRecord[];
    return detail.records
      .map((rec, idx) => ({ rec, idx, key: recordKey(rec, idx) }))
      .filter(({ key }) => Boolean(dismissedKeys[key]));
  }, [detail, dismissedKeys, recordKey]);

  const showMoment1Banner =
    Boolean(detail) &&
    !learningPromptDismissed &&
    !learningResult &&
    (appliedCustomizedCount >= 1 ||
      (readyForCustomerDone &&
        (customizedWordingEntries.length >= 1 || dismissedEntries.length >= 1)));

  const handleCaptureWordLearning = async () => {
    if (!detail) return;
    setLearningSubmitting(true);
    setErrorMsg("");
    try {
      const editsPayload: WordClauseFeedbackPayload[] = [];
      for (const { rec, key } of customizedWordingEntries) {
        const draft = customDrafts[key];
        if (!draft) continue;
        editsPayload.push({
          paragraph_index: rec.edit.paragraph_index,
          clause_id: rec.edit.clause_id,
          action: "modified",
          target_span: rec.edit.target_span,
          ai_replacement_span: rec.edit.replacement_span,
          lawyer_replacement_span: draft.replacement,
        });
      }
      for (const { rec } of dismissedEntries) {
        editsPayload.push({
          paragraph_index: rec.edit.paragraph_index,
          clause_id: rec.edit.clause_id,
          action: "rejected",
          target_span: rec.edit.target_span,
          ai_replacement_span: rec.edit.replacement_span,
          lawyer_replacement_span: rec.edit.target_span,
        });
      }
      const res = await submitWordInlineFeedback(detail.run_id, {
        deal_name: cleanDealTitle(detail.source_name),
        edits: editsPayload,
      });
      setLearningResult({
        capturedCount: res.captured_count,
        prsGenerated: res.prs_generated,
        autoAcceptedCount: res.auto_accepted_count,
        pendingCount: res.pending_count,
      });
      void refreshSidebarData();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Could not capture edits for Playbook learning.",
      );
    } finally {
      setLearningSubmitting(false);
    }
  };

  const handleLearnFromFinalDoc = async (targetRunId: string) => {
    if (!targetRunId) {
      setErrorMsg("Select the baseline review run to compare against first.");
      return;
    }
    setLearnFinalSubmitting(true);
    setErrorMsg("");
    try {
      const docFile = hostInfo.isWordHost
        ? await exportOpenDocumentFile(hostInfo.documentName)
        : learnFinalFile;
      if (!docFile) {
        setErrorMsg("Open this agreement in Microsoft Word or choose a .docx file first.");
        return;
      }
      const fd = new FormData();
      fd.append("file", docFile);
      const res = await uploadLawyerFeedback(targetRunId, fd);
      setLearnFinalResult({
        feedbackCount: res.feedback_count,
        prsGenerated: res.prs_generated,
        autoAcceptedCount: res.auto_accepted_count ?? 0,
        pendingCount: res.pending_count ?? res.prs_generated,
      });
      setShowLearnFromFinalPanel(false);
      void refreshSidebarData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not analyze final document.");
    } finally {
      setLearnFinalSubmitting(false);
    }
  };

  const remainingApplyCount = useMemo(() => {
    if (!detail) return 0;
    return detail.records.reduce((count, rec, idx) => {
      const key = recordKey(rec, idx);
      if (!rec.edit.target_span || appliedKeys[key] || dismissedKeys[key]) return count;
      return count + 1;
    }, 0);
  }, [appliedKeys, detail, dismissedKeys, recordKey]);

  const appliedTotalCount = useMemo(() => {
    if (!detail) return 0;
    return detail.records.reduce((count, rec, idx) => {
      const key = recordKey(rec, idx);
      return appliedKeys[key] ? count + 1 : count;
    }, 0);
  }, [appliedKeys, detail, recordKey]);

  const visibleRecords = useMemo(() => {
    if (!detail) return [];
    return detail.records
      .map((rec, idx) => ({ rec, idx, key: recordKey(rec, idx) }))
      .filter(({ rec, key }) => {
        if (dismissedKeys[key]) return false;
        if (hideApplied && appliedKeys[key]) return false;
        if (riskFilter === "all") return true;
        return rec.edit.risk_level === riskFilter;
      });
  }, [appliedKeys, detail, dismissedKeys, hideApplied, recordKey, riskFilter]);

  const { needsDecisionItems, standardItems } = useMemo(() => {
    const grouped = groupRecordsIntoWorkbenchItems(visibleRecords);
    const needsDecision: WorkbenchItem[] = [];
    const standard: WorkbenchItem[] = [];
    for (const node of grouped) {
      if (node.kind === "single") {
        const lvl = node.item.rec.edit.risk_level;
        if (lvl === "critical" || lvl === "high") {
          needsDecision.push(node);
        } else {
          standard.push(node);
        }
      } else {
        if (node.highestRisk === "critical") {
          needsDecision.push(node);
        } else {
          standard.push(node);
        }
      }
    }
    return { needsDecisionItems: needsDecision, standardItems: standard };
  }, [visibleRecords]);

  const needsDecisionEntries = useMemo(
    () => needsDecisionItems.flatMap((n) => (n.kind === "single" ? [n.item] : n.items)),
    [needsDecisionItems],
  );

  const standardEntries = useMemo(
    () => standardItems.flatMap((n) => (n.kind === "single" ? [n.item] : n.items)),
    [standardItems],
  );

  const cachedPct = useMemo(() => {
    const cached = detail?.usage?.cached_tokens ?? 0;
    const prompt = detail?.usage?.prompt_tokens ?? 0;
    if (cached <= 0 || prompt <= 0) return 0;
    return Math.min(99, Math.round((100 * cached) / prompt));
  }, [detail]);

  const countRemainingIn = useCallback(
    (entries: IndexedRecord[]) =>
      entries.filter(
        ({ rec, key }) => Boolean(rec.edit.target_span) && !appliedKeys[key] && !dismissedKeys[key],
      ).length,
    [appliedKeys, dismissedKeys],
  );

  const renderClauseDiff = (targetSpan: string, replacementSpan: string) => (
    <div className="word-diff">
      {computeSurgicalDiffOps(targetSpan, replacementSpan).map((op, opIdx) => {
        if (op.type === "equal") {
          return <React.Fragment key={opIdx}>{op.text}</React.Fragment>;
        }
        if (op.type === "delete") {
          return (
            <span key={opIdx} className="del-span">
              {op.oldText}
            </span>
          );
        }
        if (op.type === "insert") {
          return (
            <span key={opIdx} className="ins-span">
              {op.newText}
            </span>
          );
        }
        return (
          <React.Fragment key={opIdx}>
            <span className="del-span">{op.oldText}</span>{" "}
            <span className="ins-span">{op.newText}</span>
          </React.Fragment>
        );
      })}
    </div>
  );

  const renderWorkbenchNode = (node: WorkbenchItem) => {
    if (node.kind === "table") {
      const appliedInGroup = node.items.filter(({ key }) => Boolean(appliedKeys[key])).length;
      const unappliedInGroup = node.items.filter(
        ({ rec, key }) => Boolean(rec.edit.target_span) && !appliedKeys[key] && !dismissedKeys[key],
      );
      const leadItem = node.items[0];
      return (
        <article key={node.id} className="word-table-card form-stack" style={{ gap: "0.55rem" }}>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "flex-start",
              gap: "0.4rem",
            }}
          >
            <div>
              <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>{node.title}</div>
              <div style={{ fontSize: "0.76rem", color: "var(--ink-secondary)" }}>
                {node.items.length} table cell edits · {appliedInGroup} of {node.items.length}{" "}
                applied
              </div>
            </div>
            <div className="btn-row" style={{ gap: "0.25rem" }}>
              {appliedInGroup === node.items.length && (
                <span className="badge badge-approved">Applied</span>
              )}
              <span className={`badge badge-${node.highestRisk}`}>
                {humanizeRiskLevel(node.highestRisk)}
              </span>
            </div>
          </div>

          <div className="word-actions" style={{ paddingTop: 0 }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={!hostInfo.isWordHost || !leadItem}
              onClick={() =>
                leadItem &&
                void handleJump(
                  leadItem.rec.edit.target_span,
                  leadItem.rec.edit.rationale || "",
                  leadItem.rec.edit.section,
                  leadItem.rec.edit.paragraph_index,
                )
              }
            >
              Locate Table
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={!hostInfo.isWordHost || bulkStatus.active || unappliedInGroup.length === 0}
              onClick={() =>
                void applySpecificEntries(
                  node.items,
                  customDrafts,
                  appliedKeys,
                  dismissedKeys,
                  true,
                )
              }
            >
              {unappliedInGroup.length === 0
                ? "All Cells Applied"
                : `Apply All (${unappliedInGroup.length} Cells)`}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => {
                setDismissedKeys((prev) => {
                  const next = { ...prev };
                  for (const { key } of node.items) next[key] = true;
                  return next;
                });
              }}
            >
              Dismiss Table
            </button>
          </div>

          <details className="disclosure" style={{ padding: "0.45rem 0.6rem" }}>
            <summary style={{ fontSize: "0.8rem" }}>
              Inspect &amp; edit individual cells ({node.items.length})
            </summary>
            <div className="word-table-cell-list">
              {node.items.map(({ rec, idx, key }) => {
                const isApplied = Boolean(appliedKeys[key]);
                const isEditing = editingKey === key;
                const draft = customDrafts[key];
                const effectiveReplacement = draft ? draft.replacement : rec.edit.replacement_span;
                const effectiveComment = draft ? draft.externalComment : rec.edit.external_comment;
                return (
                  <div key={key} className="word-table-cell-row">
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "0.35rem",
                      }}
                    >
                      <span style={{ fontSize: "0.75rem", fontWeight: 600 }}>
                        {humanizeTopic(rec.edit.clause_id)}
                      </span>
                      <div className="btn-row" style={{ gap: "0.2rem" }}>
                        {isApplied && <span className="badge badge-approved">Applied</span>}
                        <span className={`badge badge-${rec.edit.risk_level}`}>
                          {humanizeRiskLevel(rec.edit.risk_level)}
                        </span>
                      </div>
                    </div>
                    {rec.edit.target_span &&
                      renderClauseDiff(rec.edit.target_span, effectiveReplacement)}
                    {isEditing ? (
                      <div className="form-stack" style={{ gap: "0.35rem" }}>
                        <textarea
                          className="word-editor-textarea"
                          aria-label="Edit cell wording"
                          value={effectiveReplacement}
                          onChange={(e) => {
                            const val = e.target.value;
                            setCustomDrafts((prev) => ({
                              ...prev,
                              [key]: {
                                replacement: val,
                                externalComment:
                                  prev[key]?.externalComment ?? rec.edit.external_comment,
                              },
                            }));
                          }}
                        />
                        <div className="word-actions" style={{ paddingTop: 0 }}>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            disabled={!hostInfo.isWordHost || busyKey === key}
                            onClick={() =>
                              void handleApplyOne(rec, idx, {
                                replacement: effectiveReplacement,
                                externalComment: effectiveComment,
                              })
                            }
                          >
                            Apply Cell
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => setEditingKey("")}
                          >
                            Done
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="word-actions" style={{ paddingTop: 0 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={!hostInfo.isWordHost}
                          onClick={() =>
                            void handleJump(
                              rec.edit.target_span,
                              rec.edit.rationale || "",
                              rec.edit.section,
                              rec.edit.paragraph_index,
                            )
                          }
                        >
                          Locate
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => setEditingKey(key)}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={
                            !hostInfo.isWordHost || !rec.edit.target_span || busyKey === key
                          }
                          onClick={() => void handleApplyOne(rec, idx)}
                        >
                          {isApplied ? "Re-apply" : "Apply"}
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </details>
        </article>
      );
    }

    const { rec, idx, key } = node.item;
    const parsed = parseInternalComment(rec.edit.internal_comment || "");
    const isApplied = Boolean(appliedKeys[key]);
    const isEditing = editingKey === key;
    const draft = customDrafts[key];
    const effectiveReplacement = draft ? draft.replacement : rec.edit.replacement_span;
    const effectiveComment = draft ? draft.externalComment : rec.edit.external_comment;
    const isCustomized =
      Boolean(draft) &&
      (draft.replacement !== rec.edit.replacement_span ||
        draft.externalComment !== rec.edit.external_comment);

    return (
      <article key={key} className="word-card form-stack" style={{ gap: "0.55rem" }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: "0.4rem",
          }}
        >
          <div style={{ fontWeight: 600, fontSize: "0.9rem" }}>
            {rec.edit.section ? `Section ${rec.edit.section} · ` : ""}
            {humanizeTopic(rec.edit.clause_id)}
          </div>
          <div className="btn-row" style={{ gap: "0.25rem" }}>
            {isCustomized && <span className="badge badge-info">Edited</span>}
            {isApplied && <span className="badge badge-approved">Applied</span>}
            <span className={`badge badge-${rec.edit.risk_level}`}>
              {humanizeRiskLevel(rec.edit.risk_level)}
            </span>
          </div>
        </div>

        {rec.edit.target_span && renderClauseDiff(rec.edit.target_span, effectiveReplacement)}

        {isEditing && (
          <div
            className="form-stack"
            style={{
              gap: "0.45rem",
              padding: "0.55rem",
              background: "var(--surface-subtle)",
              borderRadius: "var(--radius-sm)",
              border: "1px solid var(--border)",
            }}
          >
            <div className="field">
              <label htmlFor={editWordingId} style={{ fontSize: "0.76rem" }}>
                Your Proposed Clause Wording (Live Redline Preview Above)
              </label>
              <textarea
                id={editWordingId}
                className="word-editor-textarea"
                value={effectiveReplacement}
                onChange={(e) => {
                  const val = e.target.value;
                  setCustomDrafts((prev) => ({
                    ...prev,
                    [key]: {
                      replacement: val,
                      externalComment: prev[key]?.externalComment ?? rec.edit.external_comment,
                    },
                  }));
                }}
              />
            </div>

            <div className="field">
              <label htmlFor={editCommentId} style={{ fontSize: "0.76rem" }}>
                Comment to Counterparty (Optional)
              </label>
              <textarea
                id={editCommentId}
                className="word-editor-textarea"
                value={effectiveComment}
                placeholder="Add a clear explanation for the counterparty…"
                onChange={(e) => {
                  const val = e.target.value;
                  setCustomDrafts((prev) => ({
                    ...prev,
                    [key]: {
                      replacement: prev[key]?.replacement ?? rec.edit.replacement_span,
                      externalComment: val,
                    },
                  }));
                }}
              />
            </div>

            <div className="word-actions">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={!hostInfo.isWordHost || !rec.edit.target_span || busyKey === key}
                onClick={() =>
                  void handleApplyOne(rec, idx, {
                    replacement: effectiveReplacement,
                    externalComment: effectiveComment,
                  })
                }
              >
                {busyKey === key ? "Applying…" : "Apply My Edit"}
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setEditingKey("")}>
                Done
              </button>
              {isCustomized && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => {
                    setCustomDrafts((prev) => {
                      const next = { ...prev };
                      delete next[key];
                      return next;
                    });
                  }}
                >
                  Reset
                </button>
              )}
            </div>
          </div>
        )}

        {parsed.why && (
          <p style={{ margin: 0, fontSize: "0.82rem", color: "var(--ink-secondary)" }}>
            <strong>Why:</strong> {parsed.why}
          </p>
        )}

        {rec.resolved_precedents && rec.resolved_precedents.length > 0 && (
          <div className="btn-row" style={{ gap: "0.3rem" }}>
            {rec.resolved_precedents.slice(0, 2).map((p, pi) =>
              p.url ? (
                <a
                  key={pi}
                  href={p.url}
                  target="_blank"
                  rel="noreferrer"
                  className="precedent-chip"
                  style={{ fontSize: "0.74rem", padding: "0.15rem 0.5rem" }}
                >
                  {p.label}
                </a>
              ) : (
                <span key={pi} className="badge badge-neutral" style={{ fontSize: "0.74rem" }}>
                  {p.label}
                </span>
              ),
            )}
          </div>
        )}

        {effectiveComment && !isEditing && (
          <p style={{ margin: 0, fontSize: "0.8rem", color: "var(--ink-muted)" }}>
            <strong>To counterparty:</strong> {effectiveComment}
          </p>
        )}

        {!isEditing && (
          <div className="word-actions">
            <button
              type="button"
              className="btn btn-sm"
              disabled={!hostInfo.isWordHost}
              onClick={() =>
                void handleJump(
                  rec.edit.target_span,
                  rec.edit.rationale || "",
                  rec.edit.section,
                  rec.edit.paragraph_index,
                )
              }
            >
              Locate
            </button>
            {rec.edit.target_span && (
              <button type="button" className="btn btn-sm" onClick={() => setEditingKey(key)}>
                Edit
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={!hostInfo.isWordHost || !rec.edit.target_span || busyKey === key}
              onClick={() => void handleApplyOne(rec, idx)}
            >
              {busyKey === key ? "Applying…" : isApplied ? "Re-apply" : "Apply"}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => handleDismissOne(rec, idx)}
            >
              Dismiss
            </button>
          </div>
        )}
      </article>
    );
  };

  const jobSteps =
    activeJob?.steps && activeJob.steps.length > 0 ? activeJob.steps : FALLBACK_STEPS;
  const liveEdits: LiveEditPreview[] = activeJob?.live_edits ?? [];

  return (
    <main className="word-pane">
      {/* Compact Header */}
      <header className="word-header">
        <h1 className="brand" style={{ fontSize: "1.02rem", margin: 0 }}>
          <span className="brand-mark" aria-hidden="true">
            R
          </span>
          <span>Rulebook</span>
        </h1>
        <div className="btn-row" style={{ gap: "0.3rem" }}>
          <span className={`badge ${hostInfo.isWordHost ? "badge-approved" : "badge-neutral"}`}>
            {hostInfo.isWordHost ? `Word · ${hostInfo.platform}` : hostInfo.platform}
          </span>
          {overview && (
            <span className="badge badge-neutral">{overview.playbook.rule_count} rules</span>
          )}
        </div>
      </header>

      {errorMsg && (
        <div
          className="banner banner-danger"
          role="alert"
          style={{ padding: "0.6rem 0.75rem", fontSize: "0.82rem" }}
        >
          <span>{errorMsg}</span>
          {budgetExceededPrompt && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => void handleStartReview(true)}
            >
              Override Budget &amp; Start
            </button>
          )}
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setErrorMsg("");
              setBudgetExceededPrompt(false);
            }}
          >
            Dismiss
          </button>
        </div>
      )}

      {statusMsg && (
        <div
          className="banner banner-success"
          role="status"
          aria-live="polite"
          style={{ padding: "0.6rem 0.75rem", fontSize: "0.82rem" }}
        >
          <span>{statusMsg}</span>
          <button type="button" className="btn btn-sm" onClick={() => setStatusMsg("")}>
            Dismiss
          </button>
        </div>
      )}

      {/* STATE 1: Frictionless Review Setup */}
      {!activeJob && !detail && (
        <section className="word-card form-stack" aria-label="Review open Word document">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "flex-start",
              gap: "0.5rem",
            }}
          >
            <div style={{ minWidth: 0 }}>
              <div className="note-block-label">Open Agreement</div>
              <div style={{ fontWeight: 600, fontSize: "0.92rem", wordBreak: "break-word" }}>
                {hostInfo.documentName}
              </div>
            </div>
            {hostInfo.isWordHost && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={estimating}
                onClick={() => void scanOpenDocument(false)}
              >
                {estimating ? "Scanning…" : "Re-scan"}
              </button>
            )}
          </div>

          <div>
            <div className="note-block-label">Deal Value (Unlocks Approved Fallbacks)</div>
            <div className="pill-group">
              {(
                [
                  ["standard", "<$100k"],
                  ["100k", "$100k+"],
                  ["250k", "$250k+"],
                  ["custom", "Custom"],
                ] as const
              ).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  className="pill-btn"
                  style={{ minHeight: "30px", padding: "0.25rem 0.65rem", fontSize: "0.8rem" }}
                  aria-pressed={dealPreset === val}
                  onClick={() => setDealPreset(val)}
                >
                  {label}
                </button>
              ))}
            </div>
            {dealPreset === "custom" && (
              <div className="field" style={{ marginTop: "0.45rem" }}>
                <label htmlFor={customValId} style={{ fontSize: "0.8rem" }}>
                  Annual Value (USD)
                </label>
                <input
                  id={customValId}
                  type="text"
                  placeholder="e.g., 350000"
                  value={customDealValue}
                  onChange={(e) => setCustomDealValue(e.target.value)}
                />
              </div>
            )}
          </div>

          <div>
            <div className="note-block-label">How Would You Like to Review?</div>
            <div className="word-mode-grid" role="group" aria-label="Review workflow mode">
              <button
                type="button"
                className="word-mode-card"
                aria-pressed={reviewMode === "suggest"}
                onClick={() => setReviewMode("suggest")}
              >
                <strong style={{ fontSize: "0.85rem" }}>Review &amp; Suggest Redlines</strong>
                <span style={{ fontSize: "0.76rem", color: "var(--ink-secondary)" }}>
                  Inspect each change, edit wording inline, or apply all at once.
                </span>
              </button>
              <button
                type="button"
                className="word-mode-card"
                aria-pressed={reviewMode === "auto_redline"}
                onClick={() => setReviewMode("auto_redline")}
              >
                <strong style={{ fontSize: "0.85rem" }}>Review &amp; Auto-Redline Document</strong>
                <span style={{ fontSize: "0.76rem", color: "var(--ink-secondary)" }}>
                  Automatically insert surgical Track Changes right into this document.
                </span>
              </button>
            </div>
          </div>

          {/* Automatic Time & Cost Estimate Strip */}
          {hostInfo.isWordHost && (
            <div className="word-estimate-strip" role="status" aria-live="polite">
              {estimating ? (
                <span style={{ color: "var(--ink-secondary)" }}>
                  Scanning clauses for time &amp; cost estimate…
                </span>
              ) : estimate ? (
                <>
                  <span>
                    <strong>~{estimate.estimated_clauses}</strong> clauses ·{" "}
                    <strong>
                      {formatDurationRange(
                        estimate.estimated_seconds_min ?? 30,
                        estimate.estimated_seconds_max ?? 60,
                      )}
                    </strong>
                  </span>
                  <span style={{ fontWeight: 600 }} className="tabular">
                    Est. ~${estimate.estimated_cost_usd.toFixed(3)}
                  </span>
                </>
              ) : (
                <span style={{ color: "var(--ink-secondary)" }}>
                  Ready to estimate &amp; review
                </span>
              )}
            </div>
          )}

          <button
            type="button"
            className="btn btn-primary"
            disabled={starting || estimating || !hostInfo.isWordHost}
            onClick={() => void handleStartReview(false)}
          >
            {starting
              ? "Starting Review…"
              : !hostInfo.isWordHost
                ? "Open in Microsoft Word to Start"
                : reviewMode === "auto_redline"
                  ? "Start Review & Auto-Redline"
                  : "Start Review"}
          </button>

          {recentReviews.length > 0 && (
            <div className="form-stack" style={{ gap: "0.5rem" }}>
              <button
                type="button"
                className="btn btn-sm"
                aria-expanded={showLearnFromFinalPanel}
                onClick={() => {
                  setShowLearnFromFinalPanel((v) => !v);
                  if (!learnBaselineRunId) {
                    setLearnBaselineRunId(
                      matchBestBaselineRunId(hostInfo.documentName, recentReviews),
                    );
                  }
                }}
              >
                Learn from Final Doc
              </button>

              {showLearnFromFinalPanel && (
                <div
                  className="form-stack"
                  style={{
                    gap: "0.55rem",
                    padding: "0.65rem",
                    background: "var(--surface-subtle)",
                    borderRadius: "var(--radius-sm)",
                    border: "1px solid var(--border)",
                  }}
                >
                  <div className="note-block-label" style={{ marginBottom: 0 }}>
                    Capture Approved Fallbacks ($0)
                  </div>
                  <p className="hint" style={{ margin: 0, fontSize: "0.78rem" }}>
                    Diff this finalized agreement against the original review to extract approved
                    team positions into Playbook Updates.
                  </p>
                  <div className="field">
                    <label htmlFor={learnBaselineSelectId} style={{ fontSize: "0.78rem" }}>
                      Baseline Review to Compare Against
                    </label>
                    <select
                      id={learnBaselineSelectId}
                      value={learnBaselineRunId}
                      onChange={(e) => setLearnBaselineRunId(e.target.value)}
                    >
                      {recentReviews.map((r) => (
                        <option key={r.run_id} value={r.run_id}>
                          {cleanDealTitle(r.source_name)} ({r.edit_count} edits)
                        </option>
                      ))}
                    </select>
                  </div>
                  {!hostInfo.isWordHost && (
                    <div className="field">
                      <label htmlFor={learnFallbackFileId} style={{ fontSize: "0.78rem" }}>
                        Final Signed/Reviewed .docx
                      </label>
                      <input
                        id={learnFallbackFileId}
                        type="file"
                        accept=".docx"
                        onChange={(e) => setLearnFinalFile(e.target.files?.[0] ?? null)}
                      />
                    </div>
                  )}
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={
                      learnFinalSubmitting ||
                      !learnBaselineRunId ||
                      (!hostInfo.isWordHost && !learnFinalFile)
                    }
                    onClick={() => void handleLearnFromFinalDoc(learnBaselineRunId)}
                  >
                    {learnFinalSubmitting ? "Analyzing Final Doc..." : "Compare & Learn"}
                  </button>
                </div>
              )}

              {learnFinalResult && (
                <div
                  className="banner banner-success"
                  role="status"
                  style={{ padding: "0.55rem 0.7rem", fontSize: "0.8rem" }}
                >
                  <span>
                    Compared {learnFinalResult.feedbackCount} clause(s):{" "}
                    <strong>{learnFinalResult.autoAcceptedCount}</strong> auto-added to Playbook,{" "}
                    <strong>{learnFinalResult.pendingCount}</strong> queued for review.
                  </span>
                  <a href="/prs" target="_blank" rel="noreferrer" className="btn btn-sm">
                    Open Updates
                  </a>
                </div>
              )}
            </div>
          )}

          <details className="disclosure" style={{ padding: "0.5rem 0.7rem" }}>
            <summary style={{ fontSize: "0.82rem" }}>Advanced Options &amp; Past Reviews</summary>
            <div className="form-stack" style={{ gap: "0.6rem" }}>
              <div className="field">
                <label htmlFor={paperTypeId} style={{ fontSize: "0.8rem" }}>
                  Contract Type{" "}
                  {estimate
                    ? `(Detected: ${estimate.detected_paper_type === "our_paper" ? "Our Template" : "Customer Paper"})`
                    : ""}
                </label>
                <select
                  id={paperTypeId}
                  value={paperType}
                  onChange={(e) =>
                    setPaperType(e.target.value as "auto" | "customer_paper" | "our_paper")
                  }
                >
                  <option value="auto">Auto-detect</option>
                  <option value="customer_paper">Customer&apos;s Contract</option>
                  <option value="our_paper">Counterparty Edits on Our Template</option>
                </select>
              </div>

              <label className="radio-option" style={{ fontSize: "0.8rem" }}>
                <input
                  type="checkbox"
                  checked={includeInternalNotes}
                  onChange={(e) => setIncludeInternalNotes(e.target.checked)}
                />
                <span>Include [INTERNAL] playbook notes in Word comments</span>
              </label>

              {recentReviews.length > 0 && (
                <div className="field">
                  <label htmlFor={existingSelectId} style={{ fontSize: "0.8rem" }}>
                    Load Past Review ($0)
                  </label>
                  <select
                    id={existingSelectId}
                    value={selectedExistingId}
                    onChange={(e) => void handleLoadExistingReview(e.target.value)}
                  >
                    <option value="">Select a completed review…</option>
                    {recentReviews.map((r) => (
                      <option key={r.run_id} value={r.run_id}>
                        {cleanDealTitle(r.source_name)} ({r.edit_count} edits)
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          </details>

          {!hostInfo.isWordHost && (
            <p className="hint" style={{ margin: 0, fontSize: "0.78rem" }}>
              Browser preview mode. Open &ldquo;Advanced Options &amp; Past Reviews&rdquo; above to
              inspect completed cards, or open in Microsoft Word.
            </p>
          )}
        </section>
      )}

      {/* STATE 2: Live Progress Bar, 6-Step Checklist & Live Document Findings */}
      {activeJob && (
        <section className="word-card form-stack" aria-label="Review progress">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "flex-start",
              gap: "0.5rem",
            }}
          >
            <div style={{ minWidth: 0 }}>
              <div className="note-block-label">
                {reviewMode === "auto_redline"
                  ? "Reviewing & Auto-Redlining"
                  : "Reviewing Agreement"}
              </div>
              <div style={{ fontWeight: 600, fontSize: "0.9rem", wordBreak: "break-word" }}>
                {cleanDealTitle(activeJob.filename)}
              </div>
            </div>
          </div>

          <div className="form-stack" style={{ gap: "0.3rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.82rem" }}>
              <span style={{ color: "var(--ink-secondary)" }}>{activeJob.stage}</span>
              <strong className="tabular">{activeJob.progress_pct ?? 5}%</strong>
            </div>
            <progress
              className="word-progress"
              max={100}
              value={activeJob.progress_pct ?? 5}
              aria-label="Contract review progress"
            />
          </div>

          <ul className="word-checklist" aria-label="Review pipeline checklist">
            {jobSteps.map((step) => {
              const glyph =
                step.status === "done"
                  ? "✓"
                  : step.status === "failed"
                    ? "!"
                    : step.status === "active"
                      ? "•"
                      : "○";
              return (
                <li key={step.id} className="word-step" data-status={step.status}>
                  <span className="word-step-dot" aria-hidden="true">
                    {glyph}
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <div>{step.label}</div>
                    {step.detail && (
                      <div
                        style={{ fontSize: "0.75rem", color: "var(--ink-muted)", fontWeight: 400 }}
                      >
                        {step.detail}
                      </div>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>

          {liveEdits.length > 0 && (
            <div
              className="form-stack"
              style={{ gap: "0.4rem", paddingTop: "0.25rem", borderTop: "1px solid var(--border)" }}
            >
              <div
                style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}
              >
                <span className="note-block-label" style={{ margin: 0 }}>
                  Live Document Findings ({liveEdits.length})
                </span>
                <span style={{ fontSize: "0.74rem", color: "var(--ink-muted)" }}>
                  Jump while QA finishes
                </span>
              </div>
              <div className="word-live-feed">
                {liveEdits.map((item, li) => (
                  <div
                    key={`${item.paragraph_index}:${item.clause_id}:${li}`}
                    className="word-live-item"
                  >
                    <div style={{ minWidth: 0 }}>
                      <div
                        style={{
                          fontWeight: 600,
                          whiteSpace: "nowrap",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                        }}
                      >
                        {item.section ? `Section ${item.section} · ` : ""}
                        {humanizeTopic(item.clause_id)}
                      </div>
                      <span
                        className={`badge badge-${item.risk_level}`}
                        style={{ fontSize: "0.68rem", padding: "0.05rem 0.35rem" }}
                      >
                        {humanizeRiskLevel(item.risk_level)}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={!hostInfo.isWordHost || !item.target_span}
                      onClick={() =>
                        void handleJump(
                          item.target_span,
                          item.rationale,
                          item.section,
                          item.paragraph_index,
                        )
                      }
                    >
                      Locate
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* STATE 3: Review Workbench */}
      {detail && (
        <section className="form-stack" aria-label="Proposed redlines">
          {/* Sticky Top Action Bar */}
          <div className="word-toolbar form-stack" style={{ gap: "0.55rem" }}>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "flex-start",
                gap: "0.4rem",
              }}
            >
              <div style={{ minWidth: 0 }}>
                <strong style={{ fontSize: "0.92rem", display: "block" }}>
                  {cleanDealTitle(detail.source_name)}
                </strong>
                <span style={{ fontSize: "0.76rem", color: "var(--ink-secondary)" }}>
                  {appliedTotalCount} of {detail.edit_count} applied ·{" "}
                  {detail.untouched_favorable_count} favorable kept
                  {cachedPct > 0 ? ` · ${cachedPct}% cached` : ""}
                </span>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={handleResetToNewReview}
              >
                New Review
              </button>
            </div>

            {bulkStatus.active && (
              <div className="form-stack" style={{ gap: "0.25rem" }}>
                <div
                  style={{ display: "flex", justifyContent: "space-between", fontSize: "0.76rem" }}
                >
                  <span style={{ color: "var(--ink-secondary)" }}>
                    Applying {bulkStatus.current} of {bulkStatus.total}: {bulkStatus.label}
                  </span>
                </div>
                <progress
                  className="word-progress"
                  max={Math.max(1, bulkStatus.total)}
                  value={bulkStatus.current}
                  aria-label="Applying redlines to Word"
                />
              </div>
            )}

            <div className="btn-row" style={{ gap: "0.35rem" }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={!hostInfo.isWordHost || bulkStatus.active || remainingApplyCount === 0}
                onClick={() =>
                  void applyRecordList(
                    detail,
                    true,
                    customDrafts,
                    appliedKeys,
                    dismissedKeys,
                    false,
                  )
                }
              >
                {bulkStatus.active
                  ? "Applying…"
                  : remainingApplyCount === 0
                    ? "All Applied"
                    : `Apply All (${remainingApplyCount})`}
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={!hostInfo.isWordHost || strippingComments || bulkStatus.active}
                onClick={() => void handleStripForCustomer()}
                title="Remove all [INTERNAL] notes and comments so this document can be sent to the counterparty"
              >
                {strippingComments ? "Preparing…" : "Ready for Customer"}
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={!hostInfo.isWordHost || learnFinalSubmitting || bulkStatus.active}
                onClick={() => void handleLearnFromFinalDoc(detail.run_id)}
                title="Compare the current open document against the initial review to capture approved fallbacks ($0)"
              >
                {learnFinalSubmitting ? "Learning..." : "Learn from Final Doc"}
              </button>
              <a
                href={reviewDownloadUrl(detail.run_id, "customer_ready")}
                className="btn btn-ghost btn-sm"
              >
                Clean .docx
              </a>
            </div>

            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "0.35rem",
              }}
            >
              <div className="pill-group" role="group" aria-label="Filter by risk">
                {(
                  [
                    ["all", "All"],
                    ["critical", `Crit (${detail.risk_counts.critical})`],
                    ["high", `High (${detail.risk_counts.high})`],
                    ["medium", `Med (${detail.risk_counts.medium})`],
                  ] as const
                ).map(([rf, label]) => (
                  <button
                    key={rf}
                    type="button"
                    className="pill-btn"
                    style={{ minHeight: "26px", padding: "0.18rem 0.5rem", fontSize: "0.75rem" }}
                    aria-pressed={riskFilter === rf}
                    onClick={() => setRiskFilter(rf)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                aria-pressed={hideApplied}
                onClick={() => setHideApplied((v) => !v)}
                style={{ fontSize: "0.74rem" }}
              >
                {hideApplied ? "Show applied" : "Hide applied"}
              </button>
            </div>
          </div>

          {showMoment1Banner && (
            <div
              className="word-card form-stack"
              style={{ gap: "0.45rem", background: "var(--accent-soft)", borderColor: "#bfdbfe" }}
              role="region"
              aria-label="Capture edits for Playbook learning"
            >
              <div style={{ fontSize: "0.84rem", fontWeight: 600, color: "#1e3a8a" }}>
                {customizedWordingEntries.length >= 1
                  ? `You customized ${customizedWordingEntries.length} clause${customizedWordingEntries.length === 1 ? "" : "s"}. Capture your edits for Playbook learning?`
                  : `Finished preparing for customer. Capture your ${dismissedEntries.length} dismissed suggestion${dismissedEntries.length === 1 ? "" : "s"} for Playbook learning?`}
              </div>
              <div className="btn-row" style={{ gap: "0.4rem" }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={learningSubmitting}
                  onClick={() => void handleCaptureWordLearning()}
                >
                  {learningSubmitting ? "Capturing..." : "Capture for Playbook"}
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  disabled={learningSubmitting}
                  onClick={() => setLearningPromptDismissed(true)}
                >
                  Not now
                </button>
              </div>
            </div>
          )}

          {learningResult && (
            <div
              className="banner banner-success"
              role="status"
              style={{ padding: "0.55rem 0.7rem", fontSize: "0.8rem" }}
            >
              <span>
                Captured {learningResult.capturedCount} edit(s):{" "}
                <strong>{learningResult.autoAcceptedCount}</strong> auto-added to Playbook,{" "}
                <strong>{learningResult.pendingCount}</strong> queued for review.
              </span>
              <a href="/prs" target="_blank" rel="noreferrer" className="btn btn-sm">
                Open Updates
              </a>
            </div>
          )}

          {learnFinalResult && (
            <div
              className="banner banner-success"
              role="status"
              style={{ padding: "0.55rem 0.7rem", fontSize: "0.8rem" }}
            >
              <span>
                Compared {learnFinalResult.feedbackCount} clause(s):{" "}
                <strong>{learnFinalResult.autoAcceptedCount}</strong> auto-added to Playbook,{" "}
                <strong>{learnFinalResult.pendingCount}</strong> queued for review.
              </span>
              <a href="/prs" target="_blank" rel="noreferrer" className="btn btn-sm">
                Open Updates
              </a>
            </div>
          )}

          {visibleRecords.length === 0 ? (
            <div
              className="word-card"
              style={{ textAlign: "center", color: "var(--ink-secondary)", fontSize: "0.85rem" }}
            >
              No redlines match the current filter.
            </div>
          ) : (
            <>
              {needsDecisionItems.length > 0 && (
                <div className="form-stack" style={{ gap: "0.55rem" }}>
                  <div className="word-bucket-header">
                    <div>
                      <strong style={{ fontSize: "0.84rem" }}>
                        Needs Lawyer Decision ({needsDecisionItems.length})
                      </strong>
                      <div style={{ fontSize: "0.73rem", color: "var(--ink-secondary)" }}>
                        Critical &amp; high-risk commercial pushbacks
                      </div>
                    </div>
                    {countRemainingIn(needsDecisionEntries) > 0 && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={!hostInfo.isWordHost || bulkStatus.active}
                        onClick={() =>
                          void applySpecificEntries(
                            needsDecisionEntries,
                            customDrafts,
                            appliedKeys,
                            dismissedKeys,
                            true,
                          )
                        }
                      >
                        Apply Decisions ({countRemainingIn(needsDecisionEntries)})
                      </button>
                    )}
                  </div>
                  {needsDecisionItems.map((node) => renderWorkbenchNode(node))}
                </div>
              )}

              {standardItems.length > 0 && (
                <div className="form-stack" style={{ gap: "0.55rem" }}>
                  <div className="word-bucket-header">
                    <div>
                      <strong style={{ fontSize: "0.84rem" }}>
                        Standard Playbook Cleanup ({standardItems.length})
                      </strong>
                      <div style={{ fontSize: "0.73rem", color: "var(--ink-secondary)" }}>
                        Routine terms &amp; grouped tables
                      </div>
                    </div>
                    {countRemainingIn(standardEntries) > 0 && (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={!hostInfo.isWordHost || bulkStatus.active}
                        onClick={() =>
                          void applySpecificEntries(
                            standardEntries,
                            customDrafts,
                            appliedKeys,
                            dismissedKeys,
                            true,
                          )
                        }
                      >
                        Apply All Standard ({countRemainingIn(standardEntries)})
                      </button>
                    )}
                  </div>
                  <details className="disclosure" open={needsDecisionItems.length === 0}>
                    <summary style={{ fontSize: "0.8rem" }}>
                      Inspect or edit standard items ({standardItems.length})
                    </summary>
                    <div className="form-stack" style={{ gap: "0.55rem", marginTop: "0.5rem" }}>
                      {standardItems.map((node) => renderWorkbenchNode(node))}
                    </div>
                  </details>
                </div>
              )}
            </>
          )}
        </section>
      )}
    </main>
  );
}
