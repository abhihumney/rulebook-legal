"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import { ApiError, fetchReviewDetail, reviewDownloadUrl } from "@/lib/api";
import { humanizePaperType, humanizeRiskLevel, humanizeTopic } from "@/lib/format";
import {
  exportPilotScorecard,
  fetchPilotState,
  resetPilotWorkspace,
  savePilotWorkspace,
} from "@/lib/pilotApi";
import type {
  EditGrade,
  FlagTriage,
  PaperType,
  PilotDeal,
  PilotExportResponse,
  PilotFlagItem,
  PilotReviewOption,
  PilotStateResponse,
  PilotWorkspace,
} from "@/lib/pilotTypes";
import type { ReviewDetail } from "@/lib/types";

type PilotStep = 1 | 2 | 3 | 4;

const STEP_ITEMS: Array<{ step: PilotStep; label: string; title: string }> = [
  { step: 1, label: "Step 1", title: "Set up & lock rules" },
  { step: 2, label: "Step 2", title: "Pick 3–5 past deals" },
  { step: 3, label: "Step 3", title: "Grade deals" },
  { step: 4, label: "Step 4", title: "Scorecard & share" },
];

const MINUTES_PRESETS = [15, 30, 45, 60, 90, 120];

const FLAG_ORDER = [
  "inverted_super_cap",
  "assignment_merger_contradiction",
  "suspension_days_mismatch",
  "split_boundary_orphan",
  "protected_exception_removed",
  "protected_exception_capped",
  "breach_refund_stripped",
  "redacted_span_replaced",
];

function makeDealId(): string {
  return `deal_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
}

function nextDealCode(existing: PilotDeal[]): string {
  const used = new Set(existing.map((d) => d.deal_code.toUpperCase()));
  for (let i = 1; i <= 99; i += 1) {
    const cand = `D${i}`;
    if (!used.has(cand)) return cand;
  }
  return `D${existing.length + 1}`;
}

function downloadTextFile(filename: string, content: string, mime: string): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function paperLabel(paperType: PaperType): string {
  return paperType === "customer_paper" ? "Their template" : "Our template";
}

function formatPct(rate: number): string {
  return `${(rate * 100).toFixed(1)}%`;
}

function countGradedEdits(deal: PilotDeal, review?: PilotReviewOption): number {
  if (deal.manual_mode || !deal.run_id) {
    return deal.manual_accept_as_is + deal.manual_accept_modified + deal.manual_reject;
  }
  if (!review) return 0;
  let count = 0;
  for (let i = 0; i < review.edit_count; i += 1) {
    if (deal.edit_grades[String(i)]) count += 1;
  }
  return count;
}

function countUnresolvedFlags(deal: PilotDeal, review?: PilotReviewOption): number {
  if (deal.manual_mode || !deal.run_id) {
    return Object.values(deal.manual_flag_counts || {}).reduce(
      (sum, row) => sum + (row.unresolved || 0),
      0,
    );
  }
  if (!review) return 0;
  return review.flags.reduce((sum, fl) => {
    const state = deal.flag_triage[fl.key] || "unresolved";
    return sum + (state === "unresolved" ? 1 : 0);
  }, 0);
}

export default function PilotWorkspacePage() {
  const [step, setStep] = useState<PilotStep>(1);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveLabel, setSaveLabel] = useState("");
  const [conflictMsg, setConflictMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [playbookChanged, setPlaybookChanged] = useState(false);
  const [ruleCount, setRuleCount] = useState(0);
  const [todayIso, setTodayIso] = useState("");
  const [reviews, setReviews] = useState<PilotReviewOption[]>([]);
  const [flagLabels, setFlagLabels] = useState<
    Record<string, { title: string; description: string }>
  >({});
  const [workspace, setWorkspace] = useState<PilotWorkspace | null>(null);
  const [revision, setRevision] = useState("");
  const [activeDealId, setActiveDealId] = useState<string>("");
  const [reviewDetails, setReviewDetails] = useState<Record<string, ReviewDetail>>({});
  const [loadingDetailFor, setLoadingDetailFor] = useState<string | null>(null);
  const [exportData, setExportData] = useState<PilotExportResponse | null>(null);
  const [loadingExport, setLoadingExport] = useState(false);
  const [copiedSummary, setCopiedSummary] = useState(false);
  const [resetting, setResetting] = useState(false);

  const resetDialogRef = useRef<HTMLDialogElement>(null);
  const revisionRef = useRef("");
  const pilotCodeId = useId();
  const minAcceptId = useId();

  useEffect(() => {
    revisionRef.current = revision;
  }, [revision]);

  const applyLoadedState = useCallback((state: PilotStateResponse) => {
    setWorkspace(state.workspace);
    setRevision(state.revision);
    revisionRef.current = state.revision;
    setPlaybookChanged(state.playbook_changed);
    setRuleCount(state.defaults.rule_count);
    setTodayIso(state.defaults.today);
    setReviews(state.reviews);
    setFlagLabels(state.flag_labels);
    setConflictMsg("");
    setActiveDealId((prev) => {
      if (prev && state.workspace.deals.some((d) => d.id === prev)) return prev;
      return state.workspace.deals[0]?.id || "";
    });
  }, []);

  const loadState = useCallback(async () => {
    setLoading(true);
    setErrorMsg("");
    try {
      const state = await fetchPilotState();
      applyLoadedState(state);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? `Could not load the pilot workspace (${err.message}). Make sure Rulebook is running.`
          : "Could not load the pilot workspace.",
      );
    } finally {
      setLoading(false);
    }
  }, [applyLoadedState]);

  useEffect(() => {
    void loadState();
  }, [loadState]);

  const persistWorkspace = useCallback(
    async (next: PilotWorkspace, toast?: string): Promise<boolean> => {
      setWorkspace(next);
      setSaving(true);
      setSaveLabel("Saving...");
      setErrorMsg("");
      try {
        const res = await savePilotWorkspace(next, revisionRef.current || undefined);
        setRevision(res.revision);
        revisionRef.current = res.revision;
        setSaveLabel("Saved");
        setConflictMsg("");
        if (toast) setStatusMsg(toast);
        return true;
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setConflictMsg(err.message);
          setSaveLabel("Out of sync");
        } else {
          setErrorMsg(err instanceof Error ? err.message : "Could not save pilot progress.");
          setSaveLabel("Not saved");
        }
        return false;
      } finally {
        setSaving(false);
      }
    },
    [],
  );

  const reviewById = useMemo(() => {
    const map = new Map<string, PilotReviewOption>();
    for (const r of reviews) map.set(r.run_id, r);
    return map;
  }, [reviews]);

  const activeDeal = useMemo(
    () => workspace?.deals.find((d) => d.id === activeDealId) || workspace?.deals[0] || null,
    [workspace, activeDealId],
  );

  const activeReview = activeDeal?.run_id ? reviewById.get(activeDeal.run_id) : undefined;
  const activeDetail = activeDeal?.run_id ? reviewDetails[activeDeal.run_id] : undefined;

  useEffect(() => {
    if (step !== 3 || !activeDeal || activeDeal.manual_mode || !activeDeal.run_id) return;
    if (reviewDetails[activeDeal.run_id]) return;
    if (!reviewById.has(activeDeal.run_id)) return;
    let cancelled = false;
    setLoadingDetailFor(activeDeal.run_id);
    fetchReviewDetail(activeDeal.run_id)
      .then((detail) => {
        if (!cancelled) {
          setReviewDetails((prev) => ({ ...prev, [detail.run_id]: detail }));
        }
      })
      .catch(() => {
        if (!cancelled) {
          setErrorMsg("Could not load proposed edits for this deal. Try reloading.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingDetailFor(null);
      });
    return () => {
      cancelled = true;
    };
  }, [step, activeDeal, reviewDetails, reviewById]);

  const loadExport = useCallback(async () => {
    setLoadingExport(true);
    setErrorMsg("");
    try {
      const data = await exportPilotScorecard();
      setExportData(data);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not calculate the pilot scorecard.");
    } finally {
      setLoadingExport(false);
    }
  }, []);

  useEffect(() => {
    if (step === 4 && workspace) {
      void loadExport();
    }
  }, [step, workspace?.deals.length, loadExport]); // eslint-disable-line react-hooks/exhaustive-deps

  const updateDeal = (dealId: string, updater: (deal: PilotDeal) => PilotDeal) => {
    if (!workspace) return;
    const next: PilotWorkspace = {
      ...workspace,
      deals: workspace.deals.map((d) => (d.id === dealId ? updater(d) : d)),
    };
    void persistWorkspace(next);
  };

  const handleLockAndContinue = async () => {
    if (!workspace) return;
    const cleanCode = workspace.pilot_code.trim() || "PILOT-1";
    const next: PilotWorkspace = {
      ...workspace,
      pilot_code: cleanCode,
      locked: true,
      locked_on: workspace.locked_on || todayIso || new Date().toISOString().slice(0, 10),
    };
    const ok = await persistWorkspace(next, "Test rules locked. Now pick 3 to 5 closed deals.");
    if (ok) setStep(2);
  };

  const handleAddDeal = () => {
    if (!workspace || workspace.deals.length >= 5) return;
    const usedRunIds = new Set(workspace.deals.map((d) => d.run_id).filter(Boolean));
    const suggested = reviews.find((r) => !usedRunIds.has(r.run_id) && !r.is_mock);
    const deal: PilotDeal = {
      id: makeDealId(),
      deal_code: nextDealCode(workspace.deals),
      run_id: suggested ? suggested.run_id : null,
      manual_mode: !suggested,
      paper_type: suggested ? suggested.paper_type : workspace.deals.length === 1 ? "our_paper" : "customer_paper",
      word_count: suggested?.word_count || 0,
      pass_a_completed: false,
      edit_grades: {},
      manual_edit_count: 0,
      manual_accept_as_is: 0,
      manual_accept_modified: 0,
      manual_reject: 0,
      missed_critical: 0,
      missed_non_critical: 0,
      flag_triage: {},
      manual_flag_counts: {},
      readability_checked: 0,
      readability_unreadable: 0,
      minutes_saved_reported: 0,
      model_cost_usd_override: null,
    };
    const next = { ...workspace, deals: [...workspace.deals, deal] };
    setActiveDealId(deal.id);
    void persistWorkspace(next);
  };

  const handleRemoveDeal = (dealId: string) => {
    if (!workspace) return;
    const remaining = workspace.deals.filter((d) => d.id !== dealId);
    if (activeDealId === dealId) setActiveDealId(remaining[0]?.id || "");
    void persistWorkspace({ ...workspace, deals: remaining });
  };

  const handleLinkRun = (dealId: string, runId: string) => {
    if (runId === "__manual__") {
      updateDeal(dealId, (d) => ({
        ...d,
        run_id: null,
        manual_mode: true,
        pass_a_completed: false,
      }));
      return;
    }
    const r = reviewById.get(runId);
    updateDeal(dealId, (d) => ({
      ...d,
      run_id: runId || null,
      manual_mode: false,
      paper_type: r ? r.paper_type : d.paper_type,
      word_count: r?.word_count ?? d.word_count,
      edit_grades: {},
      flag_triage: {},
      pass_a_completed: false,
      model_cost_usd_override: null,
    }));
  };

  const handleSetEditGrade = (dealId: string, idx: number, grade: EditGrade) => {
    updateDeal(dealId, (d) => ({
      ...d,
      edit_grades: { ...d.edit_grades, [String(idx)]: grade },
    }));
  };

  const handleSetFlagTriage = (dealId: string, key: string, status: FlagTriage) => {
    updateDeal(dealId, (d) => ({
      ...d,
      flag_triage: { ...d.flag_triage, [key]: status },
    }));
  };

  const handleConfirmReset = async () => {
    setResetting(true);
    try {
      await resetPilotWorkspace();
      resetDialogRef.current?.close();
      setExportData(null);
      setStep(1);
      setStatusMsg("Started a fresh pilot. Your reviewed contracts were kept.");
      await loadState();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not reset pilot.");
    } finally {
      setResetting(false);
    }
  };

  const handleCopySummary = async () => {
    if (!exportData) return;
    try {
      await navigator.clipboard.writeText(exportData.executive_summary);
      setCopiedSummary(true);
      setStatusMsg("Copied plain-English summary to clipboard.");
      setTimeout(() => setCopiedSummary(false), 2500);
    } catch {
      setErrorMsg("Clipboard copy was blocked by the browser. Download the summary (.md) instead.");
    }
  };

  const deals = workspace?.deals || [];
  const hasCustomerPaper = deals.some((d) => d.paper_type === "customer_paper");
  const hasOurPaper = deals.some((d) => d.paper_type === "our_paper");
  const dealCountOk = deals.length >= 3 && deals.length <= 5;
  const wordCheckOk = Boolean(workspace?.word_check_done);
  const allDealsGraded =
    deals.length > 0 &&
    deals.every((d) => {
      const r = d.run_id ? reviewById.get(d.run_id) : undefined;
      if (d.manual_mode || !d.run_id) {
        return d.manual_edit_count > 0 && countGradedEdits(d, r) === d.manual_edit_count;
      }
      if (!r) return false;
      return d.pass_a_completed && countGradedEdits(d, r) === r.edit_count;
    });

  const activeTotalEdits = activeDeal
    ? activeDeal.manual_mode || !activeDeal.run_id
      ? activeDeal.manual_edit_count
      : activeReview?.edit_count || 0
    : 0;
  const activeGradedCount = activeDeal ? countGradedEdits(activeDeal, activeReview) : 0;
  const activePassAReady =
    activeDeal && (activeDeal.manual_mode || !activeDeal.run_id)
      ? activeDeal.manual_edit_count > 0 && activeGradedCount === activeDeal.manual_edit_count
      : activeTotalEdits === 0 || activeGradedCount === activeTotalEdits;

  return (
    <AppShell>
      <div className="pilot-page">
        <header className="pilot-hero">
          <div>
            <p className="pilot-eyebrow">Safe evaluation · Zero live deals sent</p>
            <h1>Try Rulebook on 3–5 past deals</h1>
            <p className="pilot-subtitle">
              Test Rulebook on closed contracts before trusting it live. Grade edits right here,
              check how much time it saves, and export a one-page summary for your General Counsel.
            </p>
          </div>
          <div className="pilot-hero-actions" style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "0.45rem" }}>
            <span className="pilot-privacy-pill">
              <span aria-hidden="true">&#10003;</span>
              Counts only leave this tool
            </span>
            {saveLabel && (
              <span className="pilot-field-help" role="status" aria-live="polite">
                {saving ? "Saving progress..." : saveLabel}
              </span>
            )}
          </div>
        </header>

        {errorMsg && (
          <div className="banner banner-danger pilot-no-print" role="alert">
            <span>{errorMsg}</span>
            <button type="button" className="btn btn-sm" onClick={() => setErrorMsg("")}>
              Dismiss
            </button>
          </div>
        )}

        {conflictMsg && (
          <div className="banner banner-warning pilot-no-print" role="alert">
            <span>{conflictMsg}</span>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => void loadState()}>
              Reload latest
            </button>
          </div>
        )}

        {statusMsg && (
          <div className="banner banner-info pilot-no-print" role="status" aria-live="polite">
            <span>{statusMsg}</span>
            <button type="button" className="btn btn-sm" onClick={() => setStatusMsg("")}>
              Dismiss
            </button>
          </div>
        )}

        {playbookChanged && (
          <div className="banner banner-warning pilot-no-print" role="status">
            <span>
              <strong>Playbook changed after rules were locked.</strong> For an apples-to-apples
              test, keep the Playbook steady until the pilot finishes or start a fresh pilot.
            </span>
          </div>
        )}

        <div className="pilot-stepper" role="tablist" aria-label="Pilot steps">
          {STEP_ITEMS.map((item) => {
            const done =
              (item.step === 1 && workspace?.locked) ||
              (item.step === 2 && dealCountOk && hasCustomerPaper && hasOurPaper && wordCheckOk) ||
              (item.step === 3 && allDealsGraded) ||
              (item.step === 4 && exportData?.verdict === "PASS");
            return (
              <button
                key={item.step}
                type="button"
                role="tab"
                id={`pilot-tab-${item.step}`}
                aria-selected={step === item.step}
                aria-controls={`pilot-panel-${item.step}`}
                className="pilot-step-tab"
                onClick={() => setStep(item.step)}
              >
                <span className="pilot-step-num">
                  {done ? <span aria-hidden="true">&#10003;</span> : null}
                  {item.label}
                  {done ? " · Done" : ""}
                </span>
                <span className="pilot-step-title">{item.title}</span>
              </button>
            );
          })}
        </div>

        {loading || !workspace ? (
          <section className="pilot-panel">
            <p className="pilot-subtitle">Loading your pilot workspace...</p>
          </section>
        ) : (
          <>
            {/* STEP 1: Set up & lock rules */}
            <section
              id="pilot-panel-1"
              role="tabpanel"
              aria-labelledby="pilot-tab-1"
              className="pilot-panel"
              hidden={step !== 1}
            >
              <div className="pilot-panel-header">
                <div>
                  <h2>1. Lock your test rules first</h2>
                  <p>
                    Recording your setup and pass bars before grading keeps the evaluation fair.
                    Rulebook filled in your current AI model and Playbook automatically.
                  </p>
                </div>
                {workspace.locked && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => resetDialogRef.current?.showModal()}
                  >
                    Start a fresh pilot
                  </button>
                )}
              </div>

              {ruleCount === 0 && (
                <div className="banner banner-warning" role="status">
                  <span>
                    Your Playbook has no policies yet. Complete{" "}
                    <Link href="/onboarding">5-Minute Setup</Link> first so Rulebook knows your
                    positions.
                  </span>
                </div>
              )}

              <div className="pilot-grid-3">
                <div className="pilot-stat-card">
                  <span className="pilot-stat-label">AI setup</span>
                  <span className="pilot-stat-value" style={{ fontSize: "1.15rem" }}>
                    {workspace.provider} / {workspace.model}
                  </span>
                  <span className="pilot-stat-note">Typical spend: $0.10 to $0.85 per deal</span>
                </div>
                <div className="pilot-stat-card">
                  <span className="pilot-stat-label">Playbook version</span>
                  <span className="pilot-stat-value" style={{ fontSize: "1.15rem" }}>
                    {workspace.playbook_version}
                  </span>
                  <span className="pilot-stat-note">
                    {ruleCount} {ruleCount === 1 ? "policy" : "policies"} loaded
                  </span>
                </div>
                <div className="pilot-stat-card">
                  <span className="pilot-stat-label">Rules date</span>
                  <span className="pilot-stat-value" style={{ fontSize: "1.15rem" }}>
                    {workspace.locked_on || todayIso || "Today"}
                  </span>
                  <span className="pilot-stat-note">
                    {workspace.locked ? "Locked before grading" : "Will lock when you continue"}
                  </span>
                </div>
              </div>

              <div className="pilot-grid-2">
                <div className="pilot-field-stack">
                  <label htmlFor={pilotCodeId}>Short pilot label (no client names)</label>
                  <input
                    id={pilotCodeId}
                    type="text"
                    className="input"
                    value={workspace.pilot_code}
                    disabled={workspace.locked}
                    maxLength={32}
                    onChange={(e) =>
                      setWorkspace({ ...workspace, pilot_code: e.target.value })
                    }
                    placeholder="PILOT-1"
                  />
                  <span className="pilot-field-help">
                    Use letters, numbers, dashes, or underscores only (for example: PILOT-1).
                  </span>
                </div>

                <div className="pilot-field-stack">
                  <label htmlFor={minAcceptId}>Pass bar: edits accepted</label>
                  <select
                    id={minAcceptId}
                    className="input"
                    disabled={workspace.locked}
                    value={Math.round(workspace.thresholds.min_acceptance_rate * 100)}
                    onChange={(e) =>
                      setWorkspace({
                        ...workspace,
                        thresholds: {
                          ...workspace.thresholds,
                          min_acceptance_rate: Number(e.target.value) / 100,
                        },
                      })
                    }
                  >
                    <option value={70}>At least 70% (recommended default)</option>
                    <option value={75}>At least 75%</option>
                    <option value={80}>At least 80%</option>
                    <option value={85}>At least 85%</option>
                    <option value={90}>At least 90%</option>
                  </select>
                  <span className="pilot-field-help">
                    Includes edits you keep as-is or keep with minor wording tweaks.
                  </span>
                </div>
              </div>

              <div className="pilot-grid-3">
                <div className="pilot-stat-card pilot-stat-card--pass">
                  <span className="pilot-stat-label">Gate 1</span>
                  <span className="pilot-stat-value">
                    {Math.round(workspace.thresholds.min_acceptance_rate * 100)}%+
                  </span>
                  <span className="pilot-stat-note">Of proposed edits accepted</span>
                </div>
                <div className="pilot-stat-card pilot-stat-card--pass">
                  <span className="pilot-stat-label">Gate 2</span>
                  <span className="pilot-stat-value">
                    {workspace.thresholds.max_missed_critical_traps}
                  </span>
                  <span className="pilot-stat-note">Critical risks missed (unlimited liability, etc.)</span>
                </div>
                <div className="pilot-stat-card pilot-stat-card--pass">
                  <span className="pilot-stat-label">Gate 3</span>
                  <span className="pilot-stat-value">
                    {workspace.thresholds.max_unresolved_invariant_violations}
                  </span>
                  <span className="pilot-stat-note">Unresolved safety or formatting flags</span>
                </div>
              </div>

              <div className="pilot-step-footer">
                <span className="pilot-field-help">
                  Drafts are never sent to a counterparty. Approve any AI API spend with your team
                  before running real deals.
                </span>
                {workspace.locked ? (
                  <button type="button" className="btn btn-primary" onClick={() => setStep(2)}>
                    Continue to Step 2
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => void handleLockAndContinue()}
                  >
                    Lock rules &amp; continue
                  </button>
                )}
              </div>
            </section>

            {/* STEP 2: Pick 3-5 past deals */}
            <section
              id="pilot-panel-2"
              role="tabpanel"
              aria-labelledby="pilot-tab-2"
              className="pilot-panel"
              hidden={step !== 2}
            >
              <div className="pilot-panel-header">
                <div>
                  <h2>2. Pick 3 to 5 closed deals</h2>
                  <p>
                    Use past deals where your team already finished a final redline. Include at least
                    one deal on <strong>their template</strong> and one on{" "}
                    <strong>our template</strong>. Keep nicknames anonymous (D1, D2, D3).
                  </p>
                </div>
                <div className="btn-row">
                  <Link href="/" className="btn btn-sm">
                    Review a contract first
                  </Link>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={handleAddDeal}
                    disabled={deals.length >= 5}
                  >
                    + Add deal ({deals.length}/5)
                  </button>
                </div>
              </div>

              <div className="pilot-checklist" aria-label="Deal selection checklist">
                <span className={`pilot-check-chip ${dealCountOk ? "pilot-check-chip--ok" : ""}`}>
                  {dealCountOk ? "✓" : "○"} 3 to 5 deals ({deals.length} added)
                </span>
                <span
                  className={`pilot-check-chip ${hasCustomerPaper ? "pilot-check-chip--ok" : ""}`}
                >
                  {hasCustomerPaper ? "✓" : "○"} At least 1 their template
                </span>
                <span className={`pilot-check-chip ${hasOurPaper ? "pilot-check-chip--ok" : ""}`}>
                  {hasOurPaper ? "✓" : "○"} At least 1 our template
                </span>
                <span className={`pilot-check-chip ${wordCheckOk ? "pilot-check-chip--ok" : ""}`}>
                  {wordCheckOk ? "✓" : "○"} Word open check done
                </span>
              </div>

              {deals.length === 0 ? (
                <div className="pilot-deal-row">
                  <p style={{ margin: 0, color: "var(--ink-secondary)" }}>
                    No deals added yet. Click <strong>+ Add deal</strong> above to link your first
                    reviewed contract (or enter counts manually).
                  </p>
                </div>
              ) : (
                deals.map((deal) => {
                  const linked = deal.run_id ? reviewById.get(deal.run_id) : undefined;
                  const missing = Boolean(!deal.manual_mode && deal.run_id && !linked);
                  const mismatched = Boolean(
                    linked &&
                      workspace.locked &&
                      ((linked.provider &&
                        linked.provider.toLowerCase() !== workspace.provider.toLowerCase()) ||
                        (linked.playbook_version &&
                          linked.playbook_version !== workspace.playbook_version)),
                  );
                  return (
                    <div key={deal.id} className="pilot-deal-row">
                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "0.75rem",
                        }}
                      >
                        <strong className="serif-heading" style={{ fontSize: "1.1rem" }}>
                          {deal.deal_code} · {paperLabel(deal.paper_type)}
                        </strong>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => handleRemoveDeal(deal.id)}
                        >
                          Remove
                        </button>
                      </div>

                      <div className="pilot-grid-3">
                        <div className="pilot-field-stack">
                          <label htmlFor={`code-${deal.id}`}>Anonymous code</label>
                          <input
                            id={`code-${deal.id}`}
                            className="input"
                            type="text"
                            maxLength={32}
                            value={deal.deal_code}
                            onChange={(e) =>
                              updateDeal(deal.id, (d) => ({ ...d, deal_code: e.target.value }))
                            }
                            placeholder="D1"
                          />
                        </div>

                        <div className="pilot-field-stack">
                          <label htmlFor={`run-${deal.id}`}>Linked review</label>
                          <select
                            id={`run-${deal.id}`}
                            className="input"
                            value={deal.manual_mode || !deal.run_id ? "__manual__" : deal.run_id}
                            onChange={(e) => handleLinkRun(deal.id, e.target.value)}
                          >
                            <option value="__manual__">Enter counts manually (no link)</option>
                            {reviews.map((r) => (
                              <option key={r.run_id} value={r.run_id}>
                                {r.source_name} ({r.edit_count} edits
                                {r.is_mock ? " · simulated" : ""}
                                {r.review_status === "incomplete" ? " · incomplete" : ""})
                              </option>
                            ))}
                          </select>
                        </div>

                        <div className="pilot-field-stack">
                          <label htmlFor={`side-${deal.id}`}>Template side</label>
                          <select
                            id={`side-${deal.id}`}
                            className="input"
                            value={deal.paper_type}
                            onChange={(e) =>
                              updateDeal(deal.id, (d) => ({
                                ...d,
                                paper_type: e.target.value as PaperType,
                              }))
                            }
                          >
                            <option value="customer_paper">Their template (customer paper)</option>
                            <option value="our_paper">Our template (our paper)</option>
                          </select>
                        </div>
                      </div>

                      <div className="pilot-grid-2">
                        <div className="pilot-field-stack">
                          <label htmlFor={`words-${deal.id}`}>Document word count</label>
                          <input
                            id={`words-${deal.id}`}
                            className="input tabular"
                            type="number"
                            min={0}
                            step={1}
                            value={deal.word_count}
                            onChange={(e) =>
                              updateDeal(deal.id, (d) => ({
                                ...d,
                                word_count: Math.max(0, Math.floor(Number(e.target.value) || 0)),
                              }))
                            }
                          />
                          <span className="pilot-field-help">
                            Current document text only (dollar value is never recorded, to protect
                            confidentiality).
                          </span>
                        </div>

                        {linked && (
                          <div className="pilot-field-stack">
                            <label>Open in Word to check formatting</label>
                            <div className="btn-row">
                              {linked.has_ai_docx ? (
                                <a
                                  href={reviewDownloadUrl(linked.run_id, "ai_v1")}
                                  className="btn btn-sm"
                                >
                                  Download redlined (.docx)
                                </a>
                              ) : (
                                <span className="pilot-field-help">Redlined file unavailable</span>
                              )}
                              {linked.has_ready_docx ? (
                                <a
                                  href={reviewDownloadUrl(linked.run_id, "customer_ready")}
                                  className="btn btn-sm"
                                >
                                  Download clean copy (.docx)
                                </a>
                              ) : null}
                            </div>
                          </div>
                        )}
                      </div>

                      {missing && (
                        <div className="banner banner-danger" role="alert">
                          <span>
                            The linked review was deleted from Contracts. Pick another review or
                            switch to manual counts.
                          </span>
                        </div>
                      )}
                      {linked?.is_mock && (
                        <div className="banner banner-warning" role="status">
                          <span>
                            This looks like a simulated rehearsal run. It cannot count as real pilot
                            evidence.
                          </span>
                        </div>
                      )}
                      {linked && linked.review_status === "incomplete" && (
                        <div className="banner banner-warning" role="status">
                          <span>
                            This review did not finish all sections ({linked.failed_batch_count}{" "}
                            failed). Re-run it before scoring.
                          </span>
                        </div>
                      )}
                      {mismatched && (
                        <div className="banner banner-warning" role="status">
                          <span>
                            Heads up: this deal used a different AI model or Playbook version than
                            your locked Step 1 setup.
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })
              )}

              <div className="pilot-deal-row" style={{ background: "var(--surface-subtle)" }}>
                <label
                  style={{
                    display: "flex",
                    alignItems: "flex-start",
                    gap: "0.65rem",
                    cursor: "pointer",
                    fontSize: "0.92rem",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={workspace.word_check_done}
                    onChange={(e) =>
                      void persistWorkspace({ ...workspace, word_check_done: e.target.checked })
                    }
                    style={{ marginTop: "0.2rem" }}
                  />
                  <span>
                    <strong>Word check:</strong> I opened one redlined `.docx` and one
                    customer-ready `.docx` in Microsoft Word, and both opened cleanly without errors
                    or broken Track Changes.
                  </span>
                </label>
              </div>

              <div className="pilot-step-footer">
                <button type="button" className="btn" onClick={() => setStep(1)}>
                  Back to Step 1
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => setStep(3)}
                  disabled={deals.length === 0}
                >
                  Continue to Step 3
                </button>
              </div>
            </section>

            {/* STEP 3: Grade deals (2 quick passes) */}
            <section
              id="pilot-panel-3"
              role="tabpanel"
              aria-labelledby="pilot-tab-3"
              className="pilot-panel"
              hidden={step !== 3}
            >
              <div className="pilot-panel-header">
                <div>
                  <h2>3. Grade each deal in 2 quick passes</h2>
                  <p>
                    Pass A happens <strong>before</strong> you open your final redline, so hindsight
                    does not bias the score. Pass B records anything Rulebook missed, flags to double
                    check, and time saved.
                  </p>
                </div>
              </div>

              {!workspace.word_check_done && (
                <div className="banner banner-warning" role="status">
                  <span>
                    Finish the Word check in Step 2 first so you are not grading a broken document.
                  </span>
                  <button type="button" className="btn btn-sm" onClick={() => setStep(2)}>
                    Go to Step 2
                  </button>
                </div>
              )}

              {deals.length === 0 ? (
                <p className="pilot-subtitle">Add at least one deal in Step 2 to start grading.</p>
              ) : (
                <div className="pilot-grade-layout">
                  <aside className="pilot-deal-switcher" aria-label="Choose deal to grade">
                    {deals.map((d) => {
                      const r = d.run_id ? reviewById.get(d.run_id) : undefined;
                      const total =
                        d.manual_mode || !d.run_id ? d.manual_edit_count : r?.edit_count || 0;
                      const graded = countGradedEdits(d, r);
                      const unr = countUnresolvedFlags(d, r);
                      return (
                        <button
                          key={d.id}
                          type="button"
                          className="pilot-deal-switch"
                          aria-pressed={activeDeal?.id === d.id}
                          onClick={() => setActiveDealId(d.id)}
                        >
                          <span>
                            <strong>{d.deal_code}</strong>
                            <br />
                            <small style={{ opacity: 0.85 }}>{paperLabel(d.paper_type)}</small>
                          </span>
                          <span className="tabular" style={{ fontSize: "0.78rem" }}>
                            {graded}/{total}
                            {unr > 0 ? ` · ${unr} flag${unr === 1 ? "" : "s"}` : ""}
                          </span>
                        </button>
                      );
                    })}
                  </aside>

                  {activeDeal && (
                    <div style={{ display: "flex", flexDirection: "column", gap: "1.15rem" }}>
                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "0.5rem",
                        }}
                      >
                        <h3 className="serif-heading" style={{ margin: 0, fontSize: "1.25rem" }}>
                          {activeDeal.deal_code} · {humanizePaperType(activeDeal.paper_type)}
                        </h3>
                        <span className="pilot-check-chip tabular">
                          {activeGradedCount} of {activeTotalEdits} edits graded
                        </span>
                      </div>

                      {/* Manual counts entry (when no linked review) */}
                      {activeDeal.manual_mode || !activeDeal.run_id ? (
                        <div className="pilot-deal-row">
                          <h4 style={{ margin: 0 }}>Pass A · Edit counts (manual entry)</h4>
                          <p className="pilot-field-help" style={{ margin: 0 }}>
                            Use this if you reviewed the contract solely inside Microsoft Word.
                          </p>
                          <div className="pilot-grid-2">
                            <div className="pilot-field-stack">
                              <label htmlFor={`man-total-${activeDeal.id}`}>
                                Total proposed edits
                              </label>
                              <input
                                id={`man-total-${activeDeal.id}`}
                                className="input tabular"
                                type="number"
                                min={0}
                                value={activeDeal.manual_edit_count}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    manual_edit_count: Math.max(
                                      0,
                                      Math.floor(Number(e.target.value) || 0),
                                    ),
                                  }))
                                }
                              />
                            </div>
                            <div className="pilot-field-stack">
                              <label htmlFor={`man-as-is-${activeDeal.id}`}>Keep as-is</label>
                              <input
                                id={`man-as-is-${activeDeal.id}`}
                                className="input tabular"
                                type="number"
                                min={0}
                                value={activeDeal.manual_accept_as_is}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    manual_accept_as_is: Math.max(
                                      0,
                                      Math.floor(Number(e.target.value) || 0),
                                    ),
                                  }))
                                }
                              />
                            </div>
                            <div className="pilot-field-stack">
                              <label htmlFor={`man-mod-${activeDeal.id}`}>Keep with tweak</label>
                              <input
                                id={`man-mod-${activeDeal.id}`}
                                className="input tabular"
                                type="number"
                                min={0}
                                value={activeDeal.manual_accept_modified}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    manual_accept_modified: Math.max(
                                      0,
                                      Math.floor(Number(e.target.value) || 0),
                                    ),
                                  }))
                                }
                              />
                            </div>
                            <div className="pilot-field-stack">
                              <label htmlFor={`man-rej-${activeDeal.id}`}>Reject</label>
                              <input
                                id={`man-rej-${activeDeal.id}`}
                                className="input tabular"
                                type="number"
                                min={0}
                                value={activeDeal.manual_reject}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    manual_reject: Math.max(
                                      0,
                                      Math.floor(Number(e.target.value) || 0),
                                    ),
                                  }))
                                }
                              />
                            </div>
                          </div>
                        </div>
                      ) : (
                        /* Linked review blind Pass A */
                        <div className="pilot-deal-row">
                          <div
                            style={{
                              display: "flex",
                              flexWrap: "wrap",
                              alignItems: "center",
                              justifyContent: "space-between",
                              gap: "0.5rem",
                            }}
                          >
                            <div>
                              <h4 style={{ margin: 0 }}>
                                Pass A · Blind first check (do this before opening your final redline)
                              </h4>
                              <p className="pilot-field-help" style={{ margin: "0.15rem 0 0" }}>
                                Grade each proposed edit purely on whether it is sound under your
                                Playbook.
                              </p>
                            </div>
                            {activeDeal.pass_a_completed && (
                              <span className="pilot-check-chip pilot-check-chip--ok">
                                ✓ Pass A complete
                              </span>
                            )}
                          </div>

                          {loadingDetailFor === activeDeal.run_id ? (
                            <p className="pilot-field-help">Loading proposed edits...</p>
                          ) : activeDetail && activeDetail.records.length > 0 ? (
                            <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
                              {activeDetail.records.map((rec, idx) => {
                                const grade = activeDeal.edit_grades[String(idx)];
                                const isMissingClause =
                                  rec.edit.disposition === "MISSING_REQUIRED_CLAUSE" ||
                                  !rec.edit.target_span.trim();
                                return (
                                  <article
                                    key={`${activeDeal.run_id}-${idx}`}
                                    className={`pilot-edit-card ${grade ? "pilot-edit-card--graded" : ""}`}
                                  >
                                    <div
                                      style={{
                                        display: "flex",
                                        flexWrap: "wrap",
                                        alignItems: "center",
                                        justifyContent: "space-between",
                                        gap: "0.5rem",
                                      }}
                                    >
                                      <strong>
                                        {idx + 1}. {humanizeTopic(rec.edit.clause_id)}
                                        {rec.edit.section ? ` · Sec. ${rec.edit.section}` : ""}
                                      </strong>
                                      <span className="pilot-check-chip">
                                        {humanizeRiskLevel(rec.edit.risk_level)}
                                      </span>
                                    </div>

                                    <div className="pilot-diff-grid">
                                      <div className="pilot-diff-box pilot-diff-box--del">
                                        <strong style={{ display: "block", fontSize: "0.75rem", marginBottom: "0.2rem" }}>
                                          {isMissingClause ? "Missing clause" : "Original wording"}
                                        </strong>
                                        {isMissingClause
                                          ? "No existing wording found; Rulebook proposes adding this clause."
                                          : rec.edit.target_span}
                                      </div>
                                      <div className="pilot-diff-box pilot-diff-box--ins">
                                        <strong style={{ display: "block", fontSize: "0.75rem", marginBottom: "0.2rem" }}>
                                          Rulebook&apos;s edit
                                        </strong>
                                        {rec.edit.replacement_span || rec.edit.rationale}
                                      </div>
                                    </div>

                                    {rec.edit.external_comment && (
                                      <p className="pilot-field-help" style={{ margin: 0 }}>
                                        <strong>Draft note to counterparty:</strong>{" "}
                                        {rec.edit.external_comment}
                                      </p>
                                    )}

                                    <div
                                      className="pilot-grade-buttons"
                                      role="group"
                                      aria-label={`Grade edit ${idx + 1}`}
                                    >
                                      <button
                                        type="button"
                                        className="pilot-grade-btn pilot-grade-btn--as-is"
                                        aria-pressed={grade === "accept_as_is"}
                                        onClick={() =>
                                          handleSetEditGrade(activeDeal.id, idx, "accept_as_is")
                                        }
                                      >
                                        Keep as-is
                                      </button>
                                      <button
                                        type="button"
                                        className="pilot-grade-btn pilot-grade-btn--mod"
                                        aria-pressed={grade === "accept_modified"}
                                        onClick={() =>
                                          handleSetEditGrade(activeDeal.id, idx, "accept_modified")
                                        }
                                      >
                                        Keep with tweak
                                      </button>
                                      <button
                                        type="button"
                                        className="pilot-grade-btn pilot-grade-btn--rej"
                                        aria-pressed={grade === "reject"}
                                        onClick={() =>
                                          handleSetEditGrade(activeDeal.id, idx, "reject")
                                        }
                                      >
                                        Reject
                                      </button>
                                    </div>
                                  </article>
                                );
                              })}
                            </div>
                          ) : (
                            <p className="pilot-field-help">
                              No proposed edits were generated on this deal.
                            </p>
                          )}

                          {!activeDeal.pass_a_completed && (
                            <div
                              style={{
                                display: "flex",
                                flexWrap: "wrap",
                                alignItems: "center",
                                justifyContent: "space-between",
                                gap: "0.75rem",
                              }}
                            >
                              <span className="pilot-field-help">
                                {activePassAReady
                                  ? "Every edit is graded. Lock Pass A to reveal Pass B."
                                  : `Grade the remaining ${activeTotalEdits - activeGradedCount} edit(s) before comparing to your final redline.`}
                              </span>
                              <button
                                type="button"
                                className="btn btn-primary"
                                disabled={!activePassAReady}
                                onClick={() =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    pass_a_completed: true,
                                  }))
                                }
                              >
                                Finish blind pass &amp; open Pass B
                              </button>
                            </div>
                          )}
                        </div>
                      )}

                      {/* Pass B: Compare to final deal & triage flags (only shown after blind pass) */}
                      {(activeDeal.manual_mode ||
                        !activeDeal.run_id ||
                        activeDeal.pass_a_completed) && (
                        <div className="pilot-deal-row">
                          <h4 style={{ margin: 0 }}>
                            Pass B · Compare to your final redline &amp; check flags
                          </h4>
                          <p className="pilot-field-help" style={{ margin: 0 }}>
                            Now open your actual final redline side by side and record anything
                            Rulebook missed.
                          </p>

                          {activeReview && activeReview.deferred_budget_count > 0 && (
                            <div className="banner banner-info" role="status">
                              <span>
                                <strong>{activeReview.deferred_budget_count}</strong> suggested
                                edit(s) were held back automatically by the document-length limit.
                                Do not count those as missed risks.
                              </span>
                            </div>
                          )}

                          <div className="pilot-grid-2">
                            <div className="pilot-field-stack">
                              <label htmlFor={`miss-crit-${activeDeal.id}`}>
                                Critical risks missed
                              </label>
                              <div className="pilot-counter">
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  aria-label="Decrease critical risks missed"
                                  onClick={() =>
                                    updateDeal(activeDeal.id, (d) => ({
                                      ...d,
                                      missed_critical: Math.max(0, d.missed_critical - 1),
                                    }))
                                  }
                                >
                                  −
                                </button>
                                <input
                                  id={`miss-crit-${activeDeal.id}`}
                                  className="input tabular"
                                  type="number"
                                  min={0}
                                  value={activeDeal.missed_critical}
                                  onChange={(e) =>
                                    updateDeal(activeDeal.id, (d) => ({
                                      ...d,
                                      missed_critical: Math.max(
                                        0,
                                        Math.floor(Number(e.target.value) || 0),
                                      ),
                                    }))
                                  }
                                />
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  aria-label="Increase critical risks missed"
                                  onClick={() =>
                                    updateDeal(activeDeal.id, (d) => ({
                                      ...d,
                                      missed_critical: d.missed_critical + 1,
                                    }))
                                  }
                                >
                                  +
                                </button>
                              </div>
                              <span className="pilot-field-help">
                                Examples: unlimited liability, one-way indemnity, inverted cap.
                              </span>
                            </div>

                            <div className="pilot-field-stack">
                              <label htmlFor={`miss-minor-${activeDeal.id}`}>
                                Minor edits missed
                              </label>
                              <div className="pilot-counter">
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  aria-label="Decrease minor edits missed"
                                  onClick={() =>
                                    updateDeal(activeDeal.id, (d) => ({
                                      ...d,
                                      missed_non_critical: Math.max(0, d.missed_non_critical - 1),
                                    }))
                                  }
                                >
                                  −
                                </button>
                                <input
                                  id={`miss-minor-${activeDeal.id}`}
                                  className="input tabular"
                                  type="number"
                                  min={0}
                                  value={activeDeal.missed_non_critical}
                                  onChange={(e) =>
                                    updateDeal(activeDeal.id, (d) => ({
                                      ...d,
                                      missed_non_critical: Math.max(
                                        0,
                                        Math.floor(Number(e.target.value) || 0),
                                      ),
                                    }))
                                  }
                                />
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  aria-label="Increase minor edits missed"
                                  onClick={() =>
                                    updateDeal(activeDeal.id, (d) => ({
                                      ...d,
                                      missed_non_critical: d.missed_non_critical + 1,
                                    }))
                                  }
                                >
                                  +
                                </button>
                              </div>
                              <span className="pilot-field-help">
                                Everything else your final redline changed that Rulebook left alone.
                              </span>
                            </div>
                          </div>

                          {/* Safety & formatting flags triage */}
                          <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
                            <strong>Safety &amp; formatting flags</strong>
                            {activeDeal.manual_mode || !activeDeal.run_id ? (
                              <details className="pilot-inline-disclosure">
                                <summary>Record flag counts (if any appeared in Word)</summary>
                                <div
                                  className="pilot-grid-2"
                                  style={{ marginTop: "0.6rem" }}
                                >
                                  {FLAG_ORDER.slice(0, 4).map((kind) => {
                                    const row = activeDeal.manual_flag_counts[kind] || {
                                      confirmed: 0,
                                      false_alarm: 0,
                                      unresolved: 0,
                                    };
                                    return (
                                      <div key={kind} className="pilot-stat-card">
                                        <strong>{flagLabels[kind]?.title || kind}</strong>
                                        <div className="btn-row" style={{ marginTop: "0.35rem" }}>
                                          <label className="pilot-field-help">
                                            Real{" "}
                                            <input
                                              type="number"
                                              min={0}
                                              className="input tabular"
                                              style={{ width: "4rem" }}
                                              value={row.confirmed}
                                              onChange={(e) =>
                                                updateDeal(activeDeal.id, (d) => ({
                                                  ...d,
                                                  manual_flag_counts: {
                                                    ...d.manual_flag_counts,
                                                    [kind]: {
                                                      ...row,
                                                      confirmed: Math.max(
                                                        0,
                                                        Math.floor(Number(e.target.value) || 0),
                                                      ),
                                                    },
                                                  },
                                                }))
                                              }
                                            />
                                          </label>
                                          <label className="pilot-field-help">
                                            False alarm{" "}
                                            <input
                                              type="number"
                                              min={0}
                                              className="input tabular"
                                              style={{ width: "4rem" }}
                                              value={row.false_alarm}
                                              onChange={(e) =>
                                                updateDeal(activeDeal.id, (d) => ({
                                                  ...d,
                                                  manual_flag_counts: {
                                                    ...d.manual_flag_counts,
                                                    [kind]: {
                                                      ...row,
                                                      false_alarm: Math.max(
                                                        0,
                                                        Math.floor(Number(e.target.value) || 0),
                                                      ),
                                                    },
                                                  },
                                                }))
                                              }
                                            />
                                          </label>
                                        </div>
                                      </div>
                                    );
                                  })}
                                </div>
                              </details>
                            ) : activeReview && activeReview.flags.length === 0 ? (
                              <div className="pilot-stat-card pilot-stat-card--pass">
                                <span className="pilot-stat-note">
                                  ✓ No safety or formatting flags were raised on this deal.
                                </span>
                              </div>
                            ) : (
                              activeReview?.flags.map((fl: PilotFlagItem) => {
                                const state = activeDeal.flag_triage[fl.key] || "unresolved";
                                return (
                                  <div key={fl.key} className="pilot-edit-card">
                                    <div
                                      style={{
                                        display: "flex",
                                        flexWrap: "wrap",
                                        alignItems: "center",
                                        justifyContent: "space-between",
                                        gap: "0.5rem",
                                      }}
                                    >
                                      <strong>
                                        {fl.title}
                                        {fl.source === "withheld_edit"
                                          ? " (withheld from draft)"
                                          : ""}
                                      </strong>
                                      <span className="pilot-check-chip">
                                        {state === "confirmed"
                                          ? "Real issue"
                                          : state === "false_alarm"
                                            ? "False alarm"
                                            : "Needs decision"}
                                      </span>
                                    </div>
                                    <p className="pilot-field-help" style={{ margin: 0 }}>
                                      {fl.description}
                                      {fl.section ? ` (Sec. ${fl.section})` : ""}
                                    </p>
                                    {fl.detail && (
                                      <p className="pilot-field-help" style={{ margin: 0 }}>
                                        <strong>Local note (never exported):</strong> {fl.detail}
                                      </p>
                                    )}
                                    <div className="pilot-grade-buttons">
                                      <button
                                        type="button"
                                        className="pilot-grade-btn pilot-grade-btn--rej"
                                        aria-pressed={state === "confirmed"}
                                        onClick={() =>
                                          handleSetFlagTriage(activeDeal.id, fl.key, "confirmed")
                                        }
                                      >
                                        Real issue
                                      </button>
                                      <button
                                        type="button"
                                        className="pilot-grade-btn pilot-grade-btn--as-is"
                                        aria-pressed={state === "false_alarm"}
                                        onClick={() =>
                                          handleSetFlagTriage(activeDeal.id, fl.key, "false_alarm")
                                        }
                                      >
                                        False alarm
                                      </button>
                                      <button
                                        type="button"
                                        className="pilot-grade-btn"
                                        aria-pressed={state === "unresolved"}
                                        onClick={() =>
                                          handleSetFlagTriage(activeDeal.id, fl.key, "unresolved")
                                        }
                                      >
                                        Still unsure
                                      </button>
                                    </div>
                                  </div>
                                );
                              })
                            )}
                          </div>

                          <div className="pilot-grid-2">
                            <div className="pilot-field-stack">
                              <label htmlFor={`read-chk-${activeDeal.id}`}>
                                Word formatting spots checked
                              </label>
                              <input
                                id={`read-chk-${activeDeal.id}`}
                                className="input tabular"
                                type="number"
                                min={0}
                                value={activeDeal.readability_checked}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    readability_checked: Math.max(
                                      0,
                                      Math.floor(Number(e.target.value) || 0),
                                    ),
                                  }))
                                }
                              />
                              <span className="pilot-field-help">
                                Accept all Track Changes in a copy and check sentences crossing
                                paragraphs or page breaks.
                              </span>
                            </div>
                            <div className="pilot-field-stack">
                              <label htmlFor={`read-bad-${activeDeal.id}`}>
                                Spots that read awkwardly
                              </label>
                              <input
                                id={`read-bad-${activeDeal.id}`}
                                className="input tabular"
                                type="number"
                                min={0}
                                max={activeDeal.readability_checked}
                                value={activeDeal.readability_unreadable}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    readability_unreadable: Math.max(
                                      0,
                                      Math.min(
                                        d.readability_checked,
                                        Math.floor(Number(e.target.value) || 0),
                                      ),
                                    ),
                                  }))
                                }
                              />
                            </div>
                          </div>

                          <div className="pilot-field-stack">
                            <label htmlFor={`mins-${activeDeal.id}`}>
                              Estimated minutes saved (self-reported)
                            </label>
                            <div className="btn-row" style={{ flexWrap: "wrap" }}>
                              {MINUTES_PRESETS.map((m) => (
                                <button
                                  key={m}
                                  type="button"
                                  className="pilot-grade-btn"
                                  aria-pressed={activeDeal.minutes_saved_reported === m}
                                  onClick={() =>
                                    updateDeal(activeDeal.id, (d) => ({
                                      ...d,
                                      minutes_saved_reported: m,
                                    }))
                                  }
                                >
                                  {m} min
                                </button>
                              ))}
                              <input
                                id={`mins-${activeDeal.id}`}
                                className="input tabular"
                                style={{ width: "6.5rem" }}
                                type="number"
                                min={0}
                                step={5}
                                value={activeDeal.minutes_saved_reported}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    minutes_saved_reported: Math.max(
                                      0,
                                      Number(e.target.value) || 0,
                                    ),
                                  }))
                                }
                              />
                            </div>
                          </div>

                          {(activeDeal.manual_mode ||
                            (activeReview &&
                              activeReview.cost_source === "unknown" &&
                              activeReview.estimated_cost_usd === 0)) && (
                            <div className="pilot-field-stack">
                              <label htmlFor={`cost-${activeDeal.id}`}>
                                Actual AI spend for this deal (USD)
                              </label>
                              <input
                                id={`cost-${activeDeal.id}`}
                                className="input tabular"
                                style={{ width: "9rem" }}
                                type="number"
                                min={0}
                                step="0.01"
                                placeholder="e.g. 0.35"
                                value={activeDeal.model_cost_usd_override ?? ""}
                                onChange={(e) =>
                                  updateDeal(activeDeal.id, (d) => ({
                                    ...d,
                                    model_cost_usd_override:
                                      e.target.value === ""
                                        ? null
                                        : Math.max(0, Number(e.target.value) || 0),
                                  }))
                                }
                              />
                              <span className="pilot-field-help">
                                This run did not report exact provider billing. Enter the amount
                                from your AI bill if available.
                              </span>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              <div className="pilot-step-footer">
                <button type="button" className="btn" onClick={() => setStep(2)}>
                  Back to Step 2
                </button>
                <button type="button" className="btn btn-primary" onClick={() => setStep(4)}>
                  View Scorecard &amp; Export
                </button>
              </div>
            </section>

            {/* STEP 4: Scorecard & Share */}
            <section
              id="pilot-panel-4"
              role="tabpanel"
              aria-labelledby="pilot-tab-4"
              className="pilot-panel"
              hidden={step !== 4}
            >
              <div className="pilot-panel-header">
                <div>
                  <h2>4. Pilot Scorecard ({workspace.pilot_code})</h2>
                  <p>
                    Counts only: zero contract text, party names, filenames, or deal values leave
                    this screen when you copy, print, or download.
                  </p>
                </div>
                <button
                  type="button"
                  className="btn btn-sm pilot-no-print"
                  onClick={() => void loadExport()}
                  disabled={loadingExport}
                >
                  {loadingExport ? "Refreshing..." : "Refresh numbers"}
                </button>
              </div>

              {loadingExport && !exportData ? (
                <p className="pilot-subtitle">Calculating scorecard...</p>
              ) : exportData ? (
                <>
                  <div
                    className={`pilot-verdict-banner ${
                      exportData.verdict === "PASS"
                        ? "pilot-verdict-banner--pass"
                        : exportData.verdict === "NEEDS_WORK"
                          ? "pilot-verdict-banner--warn"
                          : "pilot-verdict-banner--fail"
                    }`}
                    role="status"
                  >
                    <div>
                      <h3>Overall result: {exportData.verdict_label}</h3>
                      <p>
                        {exportData.verdict === "PASS"
                          ? "Every locked pass bar was met across your closed deals."
                          : exportData.verdict === "NEEDS_WORK"
                            ? "The pilot is complete, but at least one pass bar fell short. Review the counts below."
                            : "Finish the checklist items below before sharing a final pass or fail verdict."}
                      </p>
                    </div>
                  </div>

                  {(exportData.readiness_issues.length > 0 || exportData.errors.length > 0) && (
                    <div className="pilot-deal-row pilot-no-print" style={{ borderColor: "var(--warning-border)", background: "var(--warning-soft)" }}>
                      <strong>To finish before sharing a final verdict:</strong>
                      <ul style={{ margin: 0, paddingLeft: "1.2rem" }}>
                        {[...exportData.readiness_issues, ...exportData.errors].map((msg, i) => (
                          <li key={i} style={{ fontSize: "0.9rem" }}>
                            {msg}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {exportData.warnings.length > 0 && (
                    <div className="pilot-deal-row" style={{ borderColor: "var(--border-strong)", background: "var(--surface-subtle)" }}>
                      <strong>Notes to keep with this report:</strong>
                      <ul style={{ margin: 0, paddingLeft: "1.2rem" }}>
                        {exportData.warnings.map((msg, i) => (
                          <li key={i} style={{ fontSize: "0.88rem" }}>
                            {msg}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {exportData.additional_flag_notes.length > 0 && (
                    <div className="banner banner-warning" role="status">
                      <span>
                        <strong>Additional safety checks included:</strong>{" "}
                        {exportData.totals.extended_flags.raised} newer-category flag(s) were
                        checked and counted in the verdict above. Keep the readable summary (.md)
                        alongside the JSON scorecard because the legacy JSON format excludes them.
                      </span>
                    </div>
                  )}

                  <div className="pilot-grid-3">
                    <div
                      className={`pilot-stat-card ${
                        exportData.totals.verdicts.acceptance_rate
                          ? "pilot-stat-card--pass"
                          : "pilot-stat-card--fail"
                      }`}
                    >
                      <span className="pilot-stat-label">Edits accepted</span>
                      <span className="pilot-stat-value">
                        {formatPct(exportData.totals.acceptance_rate)}
                      </span>
                      <span className="pilot-stat-note">
                        {exportData.totals.accepted_count} of {exportData.totals.edit_count} edits
                        (target: {Math.round(workspace.thresholds.min_acceptance_rate * 100)}%+)
                      </span>
                    </div>

                    <div
                      className={`pilot-stat-card ${
                        exportData.totals.verdicts.missed_critical_traps
                          ? "pilot-stat-card--pass"
                          : "pilot-stat-card--fail"
                      }`}
                    >
                      <span className="pilot-stat-label">Critical risks missed</span>
                      <span className="pilot-stat-value">{exportData.totals.missed_critical}</span>
                      <span className="pilot-stat-note">
                        Target: at most {workspace.thresholds.max_missed_critical_traps}
                      </span>
                    </div>

                    <div
                      className={`pilot-stat-card ${
                        exportData.totals.verdicts.unresolved_invariant_violations
                          ? "pilot-stat-card--pass"
                          : "pilot-stat-card--fail"
                      }`}
                    >
                      <span className="pilot-stat-label">Unresolved flags</span>
                      <span className="pilot-stat-value">
                        {exportData.totals.unresolved_all_flags}
                      </span>
                      <span className="pilot-stat-note">
                        All 8 safety checks (target: 0)
                      </span>
                    </div>
                  </div>

                  <div className="pilot-grid-3">
                    <div className="pilot-stat-card">
                      <span className="pilot-stat-label">Closed deals tested</span>
                      <span className="pilot-stat-value">{exportData.totals.deals}</span>
                      <span className="pilot-stat-note">
                        {exportData.totals.word_count.toLocaleString()} words total
                      </span>
                    </div>
                    <div className="pilot-stat-card">
                      <span className="pilot-stat-label">Time saved (self-reported)</span>
                      <span className="pilot-stat-value">
                        {exportData.totals.minutes_saved_reported} min
                      </span>
                      <span className="pilot-stat-note">
                        About {(exportData.totals.minutes_saved_reported / 60).toFixed(1)} lawyer
                        hours
                      </span>
                    </div>
                    <div className="pilot-stat-card">
                      <span className="pilot-stat-label">Total AI spend</span>
                      <span className="pilot-stat-value">
                        ${exportData.totals.model_cost_usd.toFixed(2)}
                      </span>
                      <span className="pilot-stat-note">
                        Formatting checks: {exportData.totals.readability_unreadable} awkward of{" "}
                        {exportData.totals.readability_checked}
                      </span>
                    </div>
                  </div>

                  <div className="pilot-table-wrap">
                    <table className="pilot-table">
                      <thead>
                        <tr>
                          <th>Deal</th>
                          <th>Template</th>
                          <th className="num">Words</th>
                          <th className="num">Edits</th>
                          <th className="num">Accepted</th>
                          <th className="num">Missed crit.</th>
                          <th className="num">Missed minor</th>
                          <th className="num">Min saved</th>
                          <th className="num">AI cost</th>
                        </tr>
                      </thead>
                      <tbody>
                        {exportData.totals.deal_rows.map((row) => (
                          <tr key={row.deal_code}>
                            <td>
                              <strong>{row.deal_code}</strong>
                            </td>
                            <td>{paperLabel(row.paper_type)}</td>
                            <td className="num">{row.word_count.toLocaleString()}</td>
                            <td className="num">{row.edit_count}</td>
                            <td className="num">{formatPct(row.accepted_rate)}</td>
                            <td className="num">{row.missed_critical}</td>
                            <td className="num">{row.missed_non_critical}</td>
                            <td className="num">{row.minutes_saved_reported}</td>
                            <td className="num">${row.model_cost_usd.toFixed(2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div className="btn-row pilot-no-print" style={{ flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => void handleCopySummary()}
                    >
                      {copiedSummary ? "✓ Summary copied" : "Copy summary for General Counsel"}
                    </button>
                    <button type="button" className="btn" onClick={() => window.print()}>
                      Print / Save as PDF
                    </button>
                    <button
                      type="button"
                      className="btn"
                      onClick={() =>
                        downloadTextFile(
                          `${workspace.pilot_code.toLowerCase()}-summary.md`,
                          exportData.markdown,
                          "text/markdown;charset=utf-8",
                        )
                      }
                    >
                      Download Summary (.md)
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={!exportData.v1_scorecard_valid}
                      onClick={() =>
                        downloadTextFile(
                          `${workspace.pilot_code.toLowerCase()}-scorecard.json`,
                          JSON.stringify(exportData.scorecard, null, 2) + "\n",
                          "application/json;charset=utf-8",
                        )
                      }
                    >
                      Download Anonymized Scorecard (.json)
                    </button>
                  </div>
                </>
              ) : null}

              <div className="pilot-step-footer">
                <button type="button" className="btn" onClick={() => setStep(3)}>
                  Back to Step 3
                </button>
                <span className="pilot-field-help">
                  A small 3–5 deal sample is a confidence check, not a firm-wide statistical claim.
                </span>
              </div>
            </section>
          </>
        )}

        <dialog ref={resetDialogRef} aria-labelledby="pilot-reset-title">
          <h2 id="pilot-reset-title" className="serif-heading" style={{ marginTop: 0 }}>
            Start a fresh pilot?
          </h2>
          <p style={{ color: "var(--ink-secondary)" }}>
            This clears the current pilot checklist and grades so you can start a new evaluation
            with a different model or Playbook. All reviewed contracts in your Contracts tab stay
            untouched.
          </p>
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <button
              type="button"
              className="btn"
              onClick={() => resetDialogRef.current?.close()}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn btn-danger"
              disabled={resetting}
              onClick={() => void handleConfirmReset()}
            >
              {resetting ? "Resetting..." : "Yes, start fresh"}
            </button>
          </div>
        </dialog>
      </div>
    </AppShell>
  );
}
