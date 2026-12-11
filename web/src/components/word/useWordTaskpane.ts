/**
 * Taskpane state, effects, and handlers for the Word add-in page.
 * Extracted from the page component (WC-42) with no behavior change:
 * the page calls this hook unconditionally at the top and renders from
 * the returned view-model values.
 */

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  ApiError,
  estimateReview,
  fetchOverview,
  fetchReviewDetail,
  fetchReviewJob,
  fetchReviews,
  startReviewJob,
  submitWordInlineFeedback,
  uploadLawyerFeedback,
  type WordClauseFeedbackPayload,
} from "@/lib/api";
import { cleanDealTitle, humanizeTopic } from "@/lib/format";
import type {
  OverviewResponse,
  ReviewDetail,
  ReviewEstimate,
  ReviewJobStatus,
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
import {
  groupRecordsIntoWorkbenchItems,
  matchBestBaselineRunId,
  type IndexedRecord,
  type LawyerDraft,
  type ReviewMode,
  type RiskFilter,
  type WorkbenchItem,
} from "@/lib/wordWorkbench";

export function useWordTaskpane() {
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

  return {
    activeJob,
    activeJobId,
    activeJobStatus,
    appliedCustomizedCount,
    appliedKeys,
    appliedTotalCount,
    applyRecordList,
    applySpecificEntries,
    autoScannedRef,
    budgetExceededPrompt,
    bulkStatus,
    busyKey,
    cachedPct,
    countRemainingIn,
    customDealValue,
    customDrafts,
    customValId,
    customizedWordingEntries,
    dealPreset,
    detail,
    dismissedEntries,
    dismissedKeys,
    editCommentId,
    editWordingId,
    editingKey,
    effectiveDealValue,
    errorMsg,
    estimate,
    estimating,
    existingSelectId,
    handleApplyOne,
    handleCaptureWordLearning,
    handleDismissOne,
    handleJump,
    handleLearnFromFinalDoc,
    handleLoadExistingReview,
    handleResetToNewReview,
    handleStartReview,
    handleStripForCustomer,
    hideApplied,
    hostInfo,
    includeInternalNotes,
    includeInternalRef,
    learnBaselineRunId,
    learnBaselineSelectId,
    learnFallbackFileId,
    learnFinalFile,
    learnFinalResult,
    learnFinalSubmitting,
    learningPromptDismissed,
    learningResult,
    learningSubmitting,
    needsDecisionEntries,
    needsDecisionItems,
    overview,
    paperType,
    paperTypeId,
    pendingAutoApplyDetailRef,
    pendingFile,
    readyForCustomerDone,
    recentReviews,
    recordKey,
    refreshSidebarData,
    remainingApplyCount,
    reviewMode,
    reviewModeRef,
    riskFilter,
    scanOpenDocument,
    selectedExistingId,
    setActiveJob,
    setAppliedKeys,
    setBudgetExceededPrompt,
    setBulkStatus,
    setBusyKey,
    setCustomDealValue,
    setCustomDrafts,
    setDealPreset,
    setDetail,
    setDismissedKeys,
    setEditingKey,
    setErrorMsg,
    setEstimate,
    setEstimating,
    setHideApplied,
    setHostInfo,
    setIncludeInternalNotes,
    setLearnBaselineRunId,
    setLearnFinalFile,
    setLearnFinalResult,
    setLearnFinalSubmitting,
    setLearningPromptDismissed,
    setLearningResult,
    setLearningSubmitting,
    setOverview,
    setPaperType,
    setPendingFile,
    setReadyForCustomerDone,
    setRecentReviews,
    setReviewMode,
    setRiskFilter,
    setSelectedExistingId,
    setShowLearnFromFinalPanel,
    setStarting,
    setStatusMsg,
    setStrippingComments,
    showLearnFromFinalPanel,
    showMoment1Banner,
    standardEntries,
    standardItems,
    starting,
    statusMsg,
    strippingComments,
    visibleRecords,
  };
}
