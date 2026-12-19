"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import DroppedEditsWarning from "@/components/DroppedEditsWarning";
import {
  deleteReview,
  estimateReview,
  fetchOverview,
  fetchReviewDetail,
  fetchReviewJob,
  fetchReviews,
  isNotFoundError,
  reviewDownloadUrl,
  startReviewJob,
  uploadLawyerFeedback,
} from "@/lib/api";
import {
  cleanDealTitle,
  detectFilenameDealValue,
  formatShortDate,
  humanizePaperType,
  humanizeRiskLevel,
  humanizeTopic,
  parseInternalComment,
} from "@/lib/format";
import type {
  OverviewResponse,
  PlaybookPR,
  ReviewDetail,
  ReviewEstimate,
  ReviewJobStatus,
  ReviewSummary,
} from "@/lib/types";

type WorkspaceTab = "redlines" | "untouched" | "teach";
type RiskFilter = "all" | "critical" | "high" | "medium";

export default function ContractsWorkspacePage() {
  const router = useRouter();
  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<ReviewDetail | null>(null);
  const [mode, setMode] = useState<"new" | "detail">("new");
  const [dealSearch, setDealSearch] = useState("");
  const [loadingList, setLoadingList] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);

  // Active deal tabs & filter
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("redlines");
  const [riskFilter, setRiskFilter] = useState<RiskFilter>("all");

  // New Contract Review form
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dealPreset, setDealPreset] = useState<"standard" | "100k" | "250k" | "custom">("standard");
  const [customDealValue, setCustomDealValue] = useState("");
  const [paperType, setPaperType] = useState<"auto" | "customer_paper" | "our_paper">("auto");
  const [quickPreviewOnly, setQuickPreviewOnly] = useState(false);
  const [dragActive, setDragActive] = useState(false);

  // Estimate & confirmation modal + active background job
  const [estimating, setEstimating] = useState(false);
  const [submittingReview, setSubmittingReview] = useState(false);
  const [estimate, setEstimate] = useState<ReviewEstimate | null>(null);
  const [activeJob, setActiveJob] = useState<ReviewJobStatus | null>(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [deletingReview, setDeletingReview] = useState(false);

  // Teach Rulebook (Lawyer_v2.docx)
  const [feedbackFile, setFeedbackFile] = useState<File | null>(null);
  const [uploadingFeedback, setUploadingFeedback] = useState(false);
  const [feedbackResult, setFeedbackResult] = useState<{
    feedback_count: number;
    prs_generated: number;
    auto_accepted_count?: number;
    pending_count?: number;
    prs: PlaybookPR[];
  } | null>(null);

  const confirmDialogRef = useRef<HTMLDialogElement>(null);
  const deleteDialogRef = useRef<HTMLDialogElement>(null);
  const fileInputId = useId();
  const dealSearchId = useId();
  const customValueId = useId();
  const feedbackInputId = useId();
  const confirmTitleId = useId();
  const deleteTitleId = useId();

  const filenameDetectedValue = useMemo(
    () => (selectedFile ? detectFilenameDealValue(selectedFile.name) : null),
    [selectedFile],
  );

  const effectiveDealValueString = useMemo(() => {
    if (dealPreset === "100k") return "100000";
    if (dealPreset === "250k") return "250000";
    if (dealPreset === "custom") return customDealValue.trim();
    return "";
  }, [dealPreset, customDealValue]);

  const loadData = useCallback(
    async (selectRunId?: string, forceNewMode = false) => {
      setLoadingList(true);
      try {
        const [list, ov] = await Promise.all([fetchReviews(), fetchOverview()]);
        setReviews(list);
        setOverview(ov);
        const skipped =
          typeof window !== "undefined" &&
          window.sessionStorage.getItem("rulebook_skip_onboarding") === "1";
        if (
          !forceNewMode &&
          !skipped &&
          ov.onboarding &&
          !ov.onboarding.completed &&
          ov.playbook.rule_count === 0 &&
          list.length === 0
        ) {
          router.replace("/onboarding");
          return;
        }
        if (forceNewMode || list.length === 0) {
          if (list.length === 0) setSelectedDetail(null);
          if (forceNewMode) setMode("new");
        } else {
          const targetId = selectRunId || list[0]?.run_id;
          if (targetId) {
            const detail = await fetchReviewDetail(targetId);
            setSelectedDetail(detail);
            setMode("detail");
          }
        }
      } catch (err) {
        setErrorMsg(
          err instanceof Error
            ? `Could not connect to the Rulebook server (${err.message}). Start it with 'uv run rulebook serve'.`
            : "Could not load reviewed contracts.",
        );
      } finally {
        setLoadingList(false);
      }
    },
    [router],
  );

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleFileChosen = (file: File | null) => {
    setSelectedFile(file);
    if (!file) return;
    const detected = detectFilenameDealValue(file.name);
    if (detected !== null) {
      setDealPreset("custom");
      setCustomDealValue(String(detected));
    }
  };

  const handleSelectDeal = async (runId: string) => {
    setErrorMsg("");
    setFeedbackResult(null);
    setActiveTab("redlines");
    setRiskFilter("all");
    try {
      const detail = await fetchReviewDetail(runId);
      setSelectedDetail(detail);
      setMode("detail");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not open this contract.");
    }
  };

  const buildFormData = (): FormData => {
    const fd = new FormData();
    if (selectedFile) fd.append("file", selectedFile);
    if (effectiveDealValueString) fd.append("deal_value", effectiveDealValueString);
    fd.append("paper_type", paperType);
    if (quickPreviewOnly) fd.append("max_clauses", "6");
    return fd;
  };

  const handleEstimateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg("");
    setStatusMsg("");
    if (!selectedFile) {
      setErrorMsg("Choose a Word (.docx) contract first.");
      return;
    }
    setEstimating(true);
    try {
      const est = await estimateReview(buildFormData());
      setEstimate(est);
      confirmDialogRef.current?.showModal();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not estimate contract review.");
    } finally {
      setEstimating(false);
    }
  };

  const closeConfirmDialog = () => {
    if (confirmDialogRef.current) {
      confirmDialogRef.current.returnValue = "";
      confirmDialogRef.current.close();
    }
  };

  const closeDeleteDialog = () => {
    if (deleteDialogRef.current) {
      deleteDialogRef.current.returnValue = "";
      deleteDialogRef.current.close();
    }
  };

  const handleDeleteReview = async () => {
    if (!selectedDetail) return;
    const runId = selectedDetail.run_id;
    const dealTitle = cleanDealTitle(selectedDetail.source_name);
    setDeletingReview(true);
    setErrorMsg("");
    try {
      await deleteReview(runId);
      closeDeleteDialog();
      const remaining = reviews.filter((r) => r.run_id !== runId);
      setReviews(remaining);
      setSelectedDetail(null);
      setStatusMsg(`Deleted review for ${dealTitle}.`);
      if (remaining.length > 0) {
        await loadData(remaining[0].run_id);
      } else {
        await loadData(undefined, true);
      }
    } catch (err) {
      closeDeleteDialog();
      setErrorMsg(err instanceof Error ? err.message : "Could not delete this review.");
    } finally {
      setDeletingReview(false);
    }
  };

  const handleConfirmRun = async () => {
    if (!selectedFile) return;
    setSubmittingReview(true);
    setErrorMsg("");
    try {
      const job = await startReviewJob(buildFormData());
      closeConfirmDialog();
      setSelectedFile(null);
      setDealPreset("standard");
      setCustomDealValue("");
      setQuickPreviewOnly(false);
      setFeedbackResult(null);
      setActiveJob(job);
      setMode("new");
    } catch (err) {
      closeConfirmDialog();
      setErrorMsg(err instanceof Error ? err.message : "Contract review failed to start.");
    } finally {
      setSubmittingReview(false);
    }
  };

  const activeJobId = activeJob?.job_id ?? "";
  const activeJobStatus = activeJob?.status ?? "";

  useEffect(() => {
    if (!activeJobId || activeJobStatus !== "running") return;

    let cancelled = false;
    const poll = window.setInterval(async () => {
      try {
        const latest = await fetchReviewJob(activeJobId);
        if (cancelled) return;
        if (latest.status === "completed" && latest.detail) {
          setActiveJob(null);
          setActiveTab("redlines");
          setRiskFilter("all");
          setStatusMsg(
            `Finished reviewing ${cleanDealTitle(latest.detail.source_name)}: ${latest.detail.edit_count} proposed redline(s), ${latest.detail.untouched_favorable_count} favorable clause(s) left untouched.`,
          );
          setRefreshTick((t) => t + 1);
          await loadData(latest.detail.run_id);
        } else if (latest.status === "incomplete" && latest.detail) {
          const failedCount =
            latest.detail.failed_batch_count ?? latest.detail.failed_batches?.length ?? 0;
          setActiveJob(null);
          setActiveTab("redlines");
          setRiskFilter("all");
          setStatusMsg("");
          setErrorMsg(
            `Incomplete review: ${failedCount} section group(s) were NOT reviewed. Check the warning banner below before relying on this redline.`,
          );
          setRefreshTick((t) => t + 1);
          await loadData(latest.detail.run_id);
        } else if (latest.status === "failed") {
          setActiveJob(null);
          setErrorMsg(latest.error || "Contract review failed.");
        } else {
          setActiveJob(latest);
        }
      } catch (err) {
        if (cancelled) return;
        if (isNotFoundError(err)) {
          setActiveJob(null);
          setErrorMsg(
            "This review job is no longer available (it may have expired or the server restarted). Your finished reviews are in the list on the left.",
          );
          return;
        }
        // Transient network hiccup during polling; keep trying on next tick.
      }
    }, 1500);

    return () => {
      cancelled = true;
      window.clearInterval(poll);
    };
  }, [activeJobId, activeJobStatus, loadData]);

  const handleFeedbackSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDetail || !feedbackFile) {
      setErrorMsg("Select your reviewed Word file (Lawyer_v2.docx) first.");
      return;
    }
    setUploadingFeedback(true);
    setErrorMsg("");
    try {
      const fd = new FormData();
      fd.append("file", feedbackFile);
      const res = await uploadLawyerFeedback(selectedDetail.run_id, fd);
      setFeedbackResult(res);
      setFeedbackFile(null);
      setRefreshTick((t) => t + 1);
      setStatusMsg(
        res.prs_generated > 0
          ? `Found ${res.prs_generated} suggested playbook update(s) from your edits.`
          : `Analyzed ${res.feedback_count} clause(s); no new playbook updates needed yet.`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not analyze lawyer edits.");
    } finally {
      setUploadingFeedback(false);
    }
  };

  const filteredReviews = useMemo(() => {
    const q = dealSearch.trim().toLowerCase();
    if (!q) return reviews;
    return reviews.filter(
      (r) =>
        r.source_name.toLowerCase().includes(q) ||
        cleanDealTitle(r.source_name).toLowerCase().includes(q),
    );
  }, [reviews, dealSearch]);

  const filteredRecords = useMemo(() => {
    if (!selectedDetail) return [];
    if (riskFilter === "all") return selectedDetail.records;
    return selectedDetail.records.filter((r) => r.edit.risk_level === riskFilter);
  }, [selectedDetail, riskFilter]);

  return (
    <AppShell refreshTrigger={refreshTick}>
      {overview?.llm?.configured === false && (
        <div className="banner banner-warning" role="status" aria-live="polite">
          <span>
            <strong>AI Model Not Connected:</strong> Connect an AI provider key (or local Ollama)
            before running a contract review.
          </span>
          <div className="btn-row">
            <Link href="/playbook?tab=ai-model" className="btn btn-primary btn-sm">
              Set Up AI Model
            </Link>
            <Link href="/onboarding" className="btn btn-sm">
              Setup Wizard
            </Link>
          </div>
        </div>
      )}

      {errorMsg && (
        <div className="banner banner-danger" role="alert">
          <span>{errorMsg}</span>
          <button type="button" className="btn btn-sm" onClick={() => setErrorMsg("")}>
            Dismiss
          </button>
        </div>
      )}

      {statusMsg && (
        <div className="banner banner-success" role="status" aria-live="polite">
          <span>{statusMsg}</span>
          <button type="button" className="btn btn-sm" onClick={() => setStatusMsg("")}>
            Dismiss
          </button>
        </div>
      )}

      <div className="workspace-shell">
        {/* Left Rail: Reviewed Deals & + New Review */}
        <aside className="rail-panel" aria-label="Contract review history">
          <button
            type="button"
            className="btn btn-primary"
            style={{ width: "100%" }}
            onClick={() => {
              setMode("new");
              setErrorMsg("");
              setStatusMsg("");
            }}
          >
            + New Contract Review
          </button>

          <search>
            <div className="field">
              <label htmlFor={dealSearchId} style={{ fontSize: "0.82rem" }}>
                Find a deal
              </label>
              <input
                id={dealSearchId}
                type="search"
                placeholder="Search contract name…"
                value={dealSearch}
                onChange={(e) => setDealSearch(e.target.value)}
              />
            </div>
          </search>

          {loadingList && reviews.length === 0 ? (
            <p className="muted" style={{ margin: "0.25rem 0" }}>
              Loading contracts…
            </p>
          ) : filteredReviews.length === 0 ? (
            <p className="muted" style={{ margin: "0.25rem 0" }}>
              {reviews.length === 0
                ? "No contracts reviewed yet. Drop a .docx agreement on the right to start."
                : "No matching deals."}
            </p>
          ) : (
            <div className="rail-list">
              {filteredReviews.map((r) => {
                const isSelected = mode === "detail" && selectedDetail?.run_id === r.run_id;
                const highCount = r.risk_counts.critical + r.risk_counts.high;
                return (
                  <button
                    key={r.run_id}
                    type="button"
                    className="rail-item"
                    aria-current={isSelected ? "true" : undefined}
                    onClick={() => void handleSelectDeal(r.run_id)}
                  >
                    <div className="rail-item-top">
                      <span className="rail-item-title">{cleanDealTitle(r.source_name)}</span>
                      {(r.review_status === "incomplete" || (r.failed_batch_count ?? 0) > 0) && (
                        <span className="badge badge-critical">Incomplete</span>
                      )}
                      {highCount > 0 && (
                        <span
                          className={`badge ${r.risk_counts.critical > 0 ? "badge-critical" : "badge-high"}`}
                        >
                          {highCount}
                        </span>
                      )}
                    </div>
                    <span className="rail-item-meta tabular">
                      {r.edit_count} redlines · {r.untouched_favorable_count} favorable
                      {r.deal_value ? ` · $${(r.deal_value / 1000).toFixed(0)}k` : ""}
                    </span>
                    <span className="rail-item-meta">{formatShortDate(r.created_at)}</span>
                  </button>
                );
              })}
            </div>
          )}
        </aside>

        {/* Right Workspace: Active Job, Mode A (New Review), or Mode B (Focused Deal View) */}
        <div>
          {activeJob && activeJob.status === "running" && mode === "new" ? (
            <section
              className="surface-card"
              style={{ maxWidth: "660px", marginInline: "auto" }}
              role="status"
              aria-live="polite"
              aria-labelledby="review-progress-heading"
            >
              <span className="badge badge-draft">Review in progress</span>
              <h1
                id="review-progress-heading"
                style={{ margin: "0.75rem 0 0.35rem", fontSize: "1.65rem" }}
              >
                {cleanDealTitle(activeJob.filename)}
              </h1>
              <p className="muted" style={{ margin: "0 0 0.85rem" }}>
                Analyzing clauses against your Playbook and preparing Track Changes…
              </p>
              <div
                className="progress-track"
                role="progressbar"
                aria-label="Contract review progress"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.max(0, Math.min(100, activeJob.progress_pct ?? 0))}
              >
                <div
                  className="progress-fill"
                  style={{ width: `${Math.max(0, Math.min(100, activeJob.progress_pct ?? 0))}%` }}
                />
              </div>
              <div className="brief-grid">
                <div className="brief-tile">
                  <div className="brief-tile-label">Completed</div>
                  <div className="brief-tile-value tabular">
                    {Math.max(0, Math.min(100, activeJob.progress_pct ?? 0))}%
                  </div>
                </div>
                <div className="brief-tile">
                  <div className="brief-tile-label">Status</div>
                  <div className="brief-tile-value" style={{ fontSize: "1.05rem" }}>
                    {activeJob.stage || "Starting review…"}
                  </div>
                </div>
              </div>
              <p className="hint" style={{ margin: "1rem 0 0" }}>
                Live progress from the review engine - feel free to browse existing deals on the
                left while it finishes.
              </p>
            </section>
          ) : mode === "new" || !selectedDetail ? (
            <section
              className="surface-card"
              style={{ maxWidth: "660px", marginInline: "auto" }}
              aria-labelledby="new-review-heading"
            >
              <h1 id="new-review-heading" style={{ margin: "0 0 0.35rem", fontSize: "1.75rem" }}>
                Review a contract
              </h1>
              <p className="muted" style={{ margin: "0 0 1.4rem" }}>
                Upload a Word agreement (.docx). Rulebook checks every clause against your Playbook,
                leaves favorable terms untouched, and prepares both an internal redline and a clean
                copy for the customer.
              </p>

              <form className="form-stack" onSubmit={(e) => void handleEstimateSubmit(e)}>
                <div
                  className={`dropzone${dragActive ? " active" : ""}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragActive(true);
                  }}
                  onDragLeave={() => setDragActive(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragActive(false);
                    const dropped = e.dataTransfer.files?.[0];
                    if (dropped) handleFileChosen(dropped);
                  }}
                >
                  <label
                    htmlFor={fileInputId}
                    style={{ display: "block", fontWeight: 600, marginBottom: "0.5rem" }}
                  >
                    Drag a .docx agreement here, or choose a file
                  </label>
                  <input
                    id={fileInputId}
                    name="file"
                    type="file"
                    accept=".docx"
                    onChange={(e) => handleFileChosen(e.target.files?.[0] ?? null)}
                  />
                  {selectedFile && (
                    <div style={{ marginTop: "0.75rem" }}>
                      <span className="badge badge-approved">Ready: {selectedFile.name}</span>
                      {filenameDetectedValue !== null && (
                        <div className="hint" style={{ marginTop: "0.35rem" }}>
                          Detected <strong>${filenameDetectedValue.toLocaleString()}</strong> from
                          filename (automatically removed from customer copy).
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* Deal Size Quick Picker */}
                <div className="field">
                  <label>Deal Size (adjusts fallback flexibility)</label>
                  <div className="pill-group" role="group" aria-label="Deal size presets">
                    {(
                      [
                        ["standard", "Standard (< $100k)"],
                        ["100k", "$100k+"],
                        ["250k", "$250k+"],
                        ["custom", "Custom $"],
                      ] as const
                    ).map(([key, label]) => (
                      <button
                        key={key}
                        type="button"
                        className="pill-btn"
                        aria-pressed={dealPreset === key}
                        onClick={() => setDealPreset(key)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  {dealPreset === "custom" && (
                    <div style={{ marginTop: "0.45rem" }}>
                      <label htmlFor={customValueId} style={{ fontSize: "0.84rem" }}>
                        Annual contract value in USD
                      </label>
                      <input
                        id={customValueId}
                        type="text"
                        inputMode="decimal"
                        placeholder="e.g. 250000"
                        value={customDealValue}
                        onChange={(e) => setCustomDealValue(e.target.value)}
                      />
                    </div>
                  )}
                  <span className="hint">
                    Larger deals automatically unlock your Playbook&apos;s pre-approved enterprise
                    fallbacks.
                  </span>
                </div>

                {/* Secondary options tucked inside <details> */}
                <details className="disclosure">
                  <summary>Advanced options (contract type &amp; quick spot-check)</summary>
                  <div className="form-stack">
                    <fieldset>
                      <legend>Whose contract template is this?</legend>
                      <div className="radio-group">
                        {(
                          [
                            ["auto", "Detect automatically (recommended)"],
                            ["customer_paper", "Customer's contract"],
                            ["our_paper", "Counterparty edits on our template"],
                          ] as const
                        ).map(([val, label]) => (
                          <label key={val} className="radio-option">
                            <input
                              type="radio"
                              name="paper_type"
                              value={val}
                              checked={paperType === val}
                              onChange={() => setPaperType(val)}
                            />
                            <span>{label}</span>
                          </label>
                        ))}
                      </div>
                    </fieldset>

                    <label className="radio-option">
                      <input
                        type="checkbox"
                        checked={quickPreviewOnly}
                        onChange={(e) => setQuickPreviewOnly(e.target.checked)}
                      />
                      <span>Quick 6-clause spot-check only (faster, ~$0.10)</span>
                    </label>
                  </div>
                </details>

                <div className="btn-row" style={{ justifyContent: "flex-end" }}>
                  <button
                    type="submit"
                    className="btn btn-primary"
                    disabled={estimating || !selectedFile}
                  >
                    {estimating ? "Checking Cost ($0)…" : "Preview Cost & Start Review"}
                  </button>
                </div>
              </form>
            </section>
          ) : (
            /* Mode B: Focused Single-Deal Workspace */
            <div className="form-stack">
              {(selectedDetail.review_status === "incomplete" ||
                (selectedDetail.failed_batches?.length ?? 0) > 0) &&
                (() => {
                  const failedBatches = selectedDetail.failed_batches ?? [];
                  const failedCount = selectedDetail.failed_batch_count ?? failedBatches.length;
                  const unreviewedNames = Array.from(
                    new Set(failedBatches.map((fb) => humanizeTopic(fb.clause_id)).filter(Boolean)),
                  );
                  const firstReason = failedBatches.find((fb) => fb.error_message)?.error_message;
                  const totalBatches = selectedDetail.total_batches ?? 0;
                  const completedBatches = selectedDetail.completed_batches ?? 0;
                  return (
                    <div className="banner banner-danger" role="alert" style={{ display: "block" }}>
                      <div style={{ fontWeight: 700, marginBottom: "0.35rem" }}>
                        Incomplete Review: {failedCount} clause group(s) were NOT reviewed
                        {totalBatches > 0
                          ? ` (${completedBatches} of ${totalBatches} groups completed)`
                          : ""}
                      </div>
                      {unreviewedNames.length > 0 && (
                        <div style={{ marginBottom: "0.25rem" }}>
                          <strong>Unreviewed sections:</strong> {unreviewedNames.join(", ")}
                        </div>
                      )}
                      {firstReason && (
                        <div style={{ marginBottom: "0.25rem" }}>
                          <strong>Reason:</strong> {firstReason}
                        </div>
                      )}
                      <div>
                        Do not treat this document as a complete redline or send to the counterparty
                        until the skipped sections are reviewed.
                      </div>
                    </div>
                  );
                })()}

              <DroppedEditsWarning droppedEdits={selectedDetail.dropped_edits} />

              {(selectedDetail.invariant_violations?.length ?? 0) > 0 && (
                <div className="banner banner-danger" role="alert" style={{ display: "block" }}>
                  <div style={{ fontWeight: 700, marginBottom: "0.35rem" }}>
                    Consistency checks flagged {selectedDetail.invariant_violations?.length}{" "}
                    issue(s): lawyer review required before sending
                  </div>
                  <ul style={{ margin: "0 0 0.35rem 1.1rem", padding: 0 }}>
                    {selectedDetail.invariant_violations?.map((violation, idx) => (
                      <li key={`${violation.kind}-${idx}`}>{violation.detail}</li>
                    ))}
                  </ul>
                  <div>
                    Check each flagged paragraph pair in the redline before this document goes to
                    the counterparty.
                  </div>
                </div>
              )}

              {/* Deal Header & 2 Crystal-Clear Downloads */}
              <section className="surface-card" aria-labelledby="deal-title">
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "flex-start",
                    justifyContent: "space-between",
                    gap: "1rem",
                  }}
                >
                  <div>
                    <h1 id="deal-title" style={{ margin: 0, fontSize: "1.8rem" }}>
                      {cleanDealTitle(selectedDetail.source_name)}
                    </h1>
                    <p className="muted" style={{ margin: "0.3rem 0 0" }}>
                      {humanizePaperType(selectedDetail.paper_type)}
                      {selectedDetail.deal_value
                        ? ` · Deal value: $${selectedDetail.deal_value.toLocaleString()}`
                        : ""}
                      {selectedDetail.matched_template
                        ? ` · Matched template: ${selectedDetail.matched_template}`
                        : ""}
                      {` · Reviewed ${formatShortDate(selectedDetail.created_at)}`}
                    </p>
                  </div>

                  <div className="btn-row">
                    {selectedDetail.has_ai_docx && (
                      <a
                        href={reviewDownloadUrl(selectedDetail.run_id, "ai_v1")}
                        className="btn btn-primary"
                      >
                        Download for Legal (.docx)
                      </a>
                    )}
                    {selectedDetail.has_ready_docx && (
                      <a
                        href={reviewDownloadUrl(selectedDetail.run_id, "customer_ready")}
                        className="btn"
                      >
                        Clean for Counterparty (.docx)
                      </a>
                    )}
                    <Link href="/pilot" className="btn">
                      Score in Pilot
                    </Link>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => deleteDialogRef.current?.showModal()}
                    >
                      Delete review
                    </button>
                  </div>
                </div>

                {/* 3-Tile Executive Brief */}
                <div className="brief-grid" style={{ marginTop: "1.25rem" }}>
                  <div className="brief-tile">
                    <div className="brief-tile-label">Walk-Away / High Risks</div>
                    <div className="brief-tile-value tabular">
                      {selectedDetail.risk_counts.critical + selectedDetail.risk_counts.high}
                    </div>
                  </div>
                  <div className="brief-tile">
                    <div className="brief-tile-label">Proposed Redlines</div>
                    <div className="brief-tile-value tabular">{selectedDetail.edit_count}</div>
                  </div>
                  <div className="brief-tile">
                    <div className="brief-tile-label">Favorable (Untouched)</div>
                    <div className="brief-tile-value tabular">
                      {selectedDetail.untouched_favorable.length}
                    </div>
                  </div>
                </div>
              </section>

              {/* Accessible 3-Tab Switcher */}
              <div className="tablist" role="tablist" aria-label="Contract review sections">
                <button
                  type="button"
                  role="tab"
                  id="tab-redlines"
                  className="tab-btn"
                  aria-selected={activeTab === "redlines"}
                  onClick={() => setActiveTab("redlines")}
                >
                  Redlines ({selectedDetail.records.length})
                </button>
                <button
                  type="button"
                  role="tab"
                  id="tab-untouched"
                  className="tab-btn"
                  aria-selected={activeTab === "untouched"}
                  onClick={() => setActiveTab("untouched")}
                >
                  Left Untouched ({selectedDetail.untouched_favorable.length})
                </button>
                <button
                  type="button"
                  role="tab"
                  id="tab-teach"
                  className="tab-btn"
                  aria-selected={activeTab === "teach"}
                  onClick={() => setActiveTab("teach")}
                >
                  Teach Rulebook
                </button>
              </div>

              {/* Tab 1: Spacious Clause Cards */}
              <div role="tabpanel" aria-labelledby="tab-redlines" hidden={activeTab !== "redlines"}>
                <div className="form-stack">
                  <div className="pill-group" role="group" aria-label="Filter redlines by risk">
                    {(
                      [
                        ["all", `All (${selectedDetail.records.length})`],
                        ["critical", `Walk-Away (${selectedDetail.risk_counts.critical})`],
                        ["high", `High (${selectedDetail.risk_counts.high})`],
                        ["medium", `Medium (${selectedDetail.risk_counts.medium})`],
                      ] as const
                    ).map(([lvl, label]) => (
                      <button
                        key={lvl}
                        type="button"
                        className="pill-btn"
                        aria-pressed={riskFilter === lvl}
                        onClick={() => setRiskFilter(lvl)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  {filteredRecords.length === 0 ? (
                    <div className="surface-card">
                      <p className="muted" style={{ margin: 0 }}>
                        No redlines match this filter.
                      </p>
                    </div>
                  ) : (
                    filteredRecords.map((rec, idx) => {
                      const parsed = parseInternalComment(rec.edit.internal_comment);
                      return (
                        <article key={`${rec.edit.paragraph_index}-${idx}`} className="clause-card">
                          <div className="clause-card-header">
                            <div className="btn-row">
                              <h2 className="clause-card-title">
                                {humanizeTopic(rec.edit.clause_id)}
                              </h2>
                              <span className="badge badge-neutral">
                                {rec.edit.section
                                  ? `Section ${rec.edit.section}`
                                  : `Clause ${rec.edit.paragraph_index + 1}`}
                              </span>
                            </div>
                            <span className={`badge badge-${rec.edit.risk_level}`}>
                              {humanizeRiskLevel(rec.edit.risk_level)}
                            </span>
                          </div>

                          <div className="legal-diff" aria-label="Proposed wording change">
                            {rec.edit.target_span && (
                              <span className="del-span">{rec.edit.target_span}</span>
                            )}{" "}
                            {rec.edit.replacement_span && (
                              <span className="ins-span">{rec.edit.replacement_span}</span>
                            )}
                          </div>

                          <div className="notes-columns">
                            <div>
                              <div className="note-block-label">
                                Internal Counsel Note (Auto-Removed Before Sending)
                              </div>
                              {parsed.why && (
                                <p style={{ margin: "0 0 0.45rem", fontSize: "0.92rem" }}>
                                  {parsed.why}
                                </p>
                              )}
                              {parsed.extraLines.map((ln, lIdx) => (
                                <p key={lIdx} className="hint" style={{ margin: "0 0 0.35rem" }}>
                                  {ln}
                                </p>
                              ))}
                              {(parsed.pastDealsSegments.length > 0 ||
                                (rec.resolved_precedents &&
                                  rec.resolved_precedents.length > 0)) && (
                                <div className="btn-row" style={{ marginTop: "0.35rem" }}>
                                  {parsed.pastDealsSegments.some((s) => s.type === "link") ? (
                                    <span
                                      style={{ fontSize: "0.86rem", color: "var(--ink-secondary)" }}
                                    >
                                      <strong>Past deals: </strong>
                                      {parsed.pastDealsSegments.map((seg, sIdx) =>
                                        seg.type === "link" && seg.url ? (
                                          <a
                                            key={sIdx}
                                            href={seg.url}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="precedent-chip"
                                            style={{ marginInline: "0.2rem" }}
                                          >
                                            {seg.text} ↗
                                          </a>
                                        ) : (
                                          <span key={sIdx}>{seg.text}</span>
                                        ),
                                      )}
                                    </span>
                                  ) : (
                                    rec.resolved_precedents?.map((lp, pIdx) =>
                                      lp.url ? (
                                        <a
                                          key={pIdx}
                                          href={lp.url}
                                          target="_blank"
                                          rel="noopener noreferrer"
                                          className="precedent-chip"
                                        >
                                          {lp.label} ↗
                                        </a>
                                      ) : (
                                        <span key={pIdx} className="badge badge-neutral">
                                          {lp.label}
                                        </span>
                                      ),
                                    )
                                  )}
                                </div>
                              )}
                            </div>

                            <div>
                              <div className="note-block-label">
                                Note to Counterparty (Shown in Customer Copy)
                              </div>
                              <p
                                style={{
                                  margin: 0,
                                  fontSize: "0.92rem",
                                  color: rec.edit.external_comment
                                    ? "var(--ink)"
                                    : "var(--ink-muted)",
                                }}
                              >
                                {rec.edit.external_comment ||
                                  "No comment attached - minor wording adjustment only."}
                              </p>
                            </div>
                          </div>
                        </article>
                      );
                    })
                  )}
                </div>
              </div>

              {/* Tab 2: Favorable Clauses Left Untouched */}
              <div
                role="tabpanel"
                aria-labelledby="tab-untouched"
                hidden={activeTab !== "untouched"}
              >
                <div className="form-stack">
                  {selectedDetail.untouched_favorable.length === 0 ? (
                    <div className="surface-card">
                      <p className="muted" style={{ margin: 0 }}>
                        No favorable clauses were flagged as untouched on this review.
                      </p>
                    </div>
                  ) : (
                    selectedDetail.untouched_favorable.map((u, idx) => (
                      <article key={`${u.paragraph_index}-${idx}`} className="clause-card">
                        <div className="clause-card-header">
                          <h2 className="clause-card-title">{humanizeTopic(u.clause_id)}</h2>
                          <span className="badge badge-approved">
                            {u.section ? `Section ${u.section}` : `Clause ${u.paragraph_index + 1}`}{" "}
                            · Favorable
                          </span>
                        </div>
                        <p style={{ margin: 0, fontSize: "0.94rem" }}>{u.reason}</p>
                      </article>
                    ))
                  )}
                </div>
              </div>

              {/* Tab 3: Teach Rulebook (Lawyer_v2.docx) */}
              <div role="tabpanel" aria-labelledby="tab-teach" hidden={activeTab !== "teach"}>
                <section className="surface-card">
                  <h2 style={{ margin: "0 0 0.35rem", fontSize: "1.35rem" }}>
                    Teach Rulebook from your Word edits
                  </h2>
                  <p className="muted" style={{ margin: "0 0 1rem" }}>
                    After editing <strong>{selectedDetail.source_name}</strong> in Microsoft Word,
                    upload your final version here. Rulebook compares what you kept, adjusted, or
                    rejected ($0 offline) and proposes Playbook updates for your approval.
                  </p>

                  <form className="form-stack" onSubmit={(e) => void handleFeedbackSubmit(e)}>
                    <div className="field">
                      <label htmlFor={feedbackInputId}>
                        Upload your reviewed Word file (.docx)
                      </label>
                      <input
                        id={feedbackInputId}
                        type="file"
                        accept=".docx"
                        onChange={(e) => setFeedbackFile(e.target.files?.[0] ?? null)}
                      />
                    </div>
                    <div className="btn-row">
                      <button
                        type="submit"
                        className="btn btn-primary"
                        disabled={uploadingFeedback || !feedbackFile}
                      >
                        {uploadingFeedback ? "Comparing Edits…" : "Analyze Lawyer Edits ($0)"}
                      </button>
                    </div>
                  </form>

                  {feedbackResult && (
                    <div
                      className="banner banner-success"
                      style={{ marginTop: "1rem" }}
                      role="status"
                    >
                      <span>
                        Analyzed {feedbackResult.feedback_count} clause(s):{" "}
                        <strong>{feedbackResult.auto_accepted_count ?? 0}</strong> auto-added to
                        Playbook,{" "}
                        <strong>
                          {feedbackResult.pending_count ?? feedbackResult.prs_generated}
                        </strong>{" "}
                        suggested update(s) queued for review.
                      </span>
                      <Link href="/prs" className="btn btn-sm">
                        Review Suggested Updates →
                      </Link>
                    </div>
                  )}
                </section>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Delete Review Confirmation Dialog */}
      <dialog ref={deleteDialogRef} aria-labelledby={deleteTitleId}>
        <h1 id={deleteTitleId}>Delete this review?</h1>
        <p>
          Delete the review for{" "}
          <strong>
            {selectedDetail ? cleanDealTitle(selectedDetail.source_name) : "this uploaded contract"}
          </strong>
          ?
        </p>
        <p className="muted">
          This removes the uploaded contract, the generated Word files and manifest, and this
          review&apos;s feedback upload folder. Learned Playbook updates from this review stay in
          your Living Playbook and Suggested Updates.
        </p>
        <div className="btn-row" style={{ justifyContent: "flex-end" }}>
          <button
            type="button"
            className="btn"
            autoFocus
            disabled={deletingReview}
            onClick={closeDeleteDialog}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={deletingReview}
            onClick={() => void handleDeleteReview()}
          >
            {deletingReview ? "Deleting…" : "Delete review"}
          </button>
        </div>
      </dialog>

      {/* Pre-Flight Spend Confirmation Dialog */}
      <dialog ref={confirmDialogRef} aria-labelledby={confirmTitleId}>
        <h1 id={confirmTitleId}>Ready to review this contract?</h1>
        {estimate && (
          <div className="form-stack">
            <p style={{ margin: 0 }}>
              <strong>{cleanDealTitle(estimate.filename)}</strong> (
              {humanizePaperType(estimate.detected_paper_type)}
              {estimate.matched_template ? ` · matches ${estimate.matched_template}` : ""})
            </p>

            <div className="brief-grid">
              <div className="brief-tile">
                <div className="brief-tile-label">Clauses to Check</div>
                <div className="brief-tile-value tabular">{estimate.estimated_clauses}</div>
              </div>
              <div className="brief-tile">
                <div className="brief-tile-label">Estimated AI Cost</div>
                <div className="brief-tile-value tabular">
                  ~${estimate.estimated_cost_usd.toFixed(3)}
                </div>
              </div>
            </div>

            <p className="hint" style={{ margin: 0 }}>
              Customer-ready filename will be <strong>{estimate.customer_ready_filename}</strong>
              {estimate.deal_value
                ? ` · applying $${estimate.deal_value.toLocaleString()} fallback rules.`
                : "."}
            </p>

            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn"
                autoFocus
                disabled={submittingReview}
                onClick={closeConfirmDialog}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={submittingReview}
                onClick={() => void handleConfirmRun()}
              >
                {submittingReview ? "Reviewing…" : "Start Review"}
              </button>
            </div>
          </div>
        )}
      </dialog>
    </AppShell>
  );
}
