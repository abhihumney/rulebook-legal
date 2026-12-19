"use client";

import DroppedEditsWarning from "@/components/DroppedEditsWarning";
import { WordWorkbenchNode } from "@/components/word/WordWorkbenchNode";
import { useWordTaskpane } from "@/components/word/useWordTaskpane";
import { cleanDealTitle, humanizeRiskLevel, humanizeTopic } from "@/lib/format";
import type { LiveEditPreview } from "@/lib/types";
import { reviewDownloadUrl } from "@/lib/api";
import { FALLBACK_STEPS, formatDurationRange, matchBestBaselineRunId } from "@/lib/wordWorkbench";

export default function WordTaskpanePage() {
  const {
    activeJob,
    appliedKeys,
    appliedTotalCount,
    applyRecordList,
    applySpecificEntries,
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
    learnBaselineRunId,
    learnBaselineSelectId,
    learnFallbackFileId,
    learnFinalFile,
    learnFinalResult,
    learnFinalSubmitting,
    learningResult,
    learningSubmitting,
    needsDecisionEntries,
    needsDecisionItems,
    overview,
    paperType,
    paperTypeId,
    recentReviews,
    remainingApplyCount,
    reviewMode,
    riskFilter,
    scanOpenDocument,
    selectedExistingId,
    showLearnFromFinalPanel,
    showMoment1Banner,
    standardEntries,
    standardItems,
    starting,
    statusMsg,
    strippingComments,
    visibleRecords,
    setCustomDealValue,
    setCustomDrafts,
    setDismissedKeys,
    setEditingKey,
    setDealPreset,
    setErrorMsg,
    setHideApplied,
    setIncludeInternalNotes,
    setLearnBaselineRunId,
    setLearnFinalFile,
    setLearningPromptDismissed,
    setPaperType,
    setReviewMode,
    setRiskFilter,
    setShowLearnFromFinalPanel,
    setStatusMsg,
  } = useWordTaskpane();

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

      {overview?.llm?.configured === false && (
        <div
          className="banner banner-warning"
          role="status"
          aria-live="polite"
          style={{ padding: "0.6rem 0.75rem", fontSize: "0.82rem" }}
        >
          <span>
            <strong>AI Model Not Connected:</strong> Connect a provider key or Ollama before
            starting a review.
          </span>
          <a
            href="/playbook?tab=ai-model"
            target="_blank"
            rel="noreferrer"
            className="btn btn-primary btn-sm"
          >
            Set Up AI Model
          </a>
        </div>
      )}

      {errorMsg && (
        <div
          className="banner banner-danger"
          role="alert"
          style={{ padding: "0.6rem 0.75rem", fontSize: "0.82rem" }}
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setErrorMsg("");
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
            onClick={() => void handleStartReview()}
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
          <DroppedEditsWarning droppedEdits={detail.dropped_edits} />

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
                  {needsDecisionItems.map((node) => (
                    <WordWorkbenchNode
                      key={node.kind === "table" ? node.id : node.item.key}
                      node={node}
                      appliedKeys={appliedKeys}
                      applySpecificEntries={applySpecificEntries}
                      bulkStatus={bulkStatus}
                      busyKey={busyKey}
                      customDrafts={customDrafts}
                      dismissedKeys={dismissedKeys}
                      editCommentId={editCommentId}
                      editWordingId={editWordingId}
                      editingKey={editingKey}
                      handleApplyOne={handleApplyOne}
                      handleDismissOne={handleDismissOne}
                      handleJump={handleJump}
                      hostInfo={hostInfo}
                      setCustomDrafts={setCustomDrafts}
                      setDismissedKeys={setDismissedKeys}
                      setEditingKey={setEditingKey}
                    />
                  ))}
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
                      {standardItems.map((node) => (
                        <WordWorkbenchNode
                          key={node.kind === "table" ? node.id : node.item.key}
                          node={node}
                          appliedKeys={appliedKeys}
                          applySpecificEntries={applySpecificEntries}
                          bulkStatus={bulkStatus}
                          busyKey={busyKey}
                          customDrafts={customDrafts}
                          dismissedKeys={dismissedKeys}
                          editCommentId={editCommentId}
                          editWordingId={editWordingId}
                          editingKey={editingKey}
                          handleApplyOne={handleApplyOne}
                          handleDismissOne={handleDismissOne}
                          handleJump={handleJump}
                          hostInfo={hostInfo}
                          setCustomDrafts={setCustomDrafts}
                          setDismissedKeys={setDismissedKeys}
                          setEditingKey={setEditingKey}
                        />
                      ))}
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
