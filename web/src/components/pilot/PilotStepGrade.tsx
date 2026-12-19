"use client";

import React from "react";
import { humanizePaperType, humanizeRiskLevel, humanizeTopic } from "@/lib/format";
import type {
  EditGrade,
  FlagTriage,
  PaperType,
  PilotDeal,
  PilotFlagItem,
  PilotReviewOption,
} from "@/lib/pilotTypes";
import type { ReviewDetail } from "@/lib/types";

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

function paperLabel(paperType: PaperType): string {
  return paperType === "customer_paper" ? "Their template" : "Our template";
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

interface PilotStepGradeProps {
  visible: boolean;
  wordCheckDone: boolean;
  deals: PilotDeal[];
  reviewById: Map<string, PilotReviewOption>;
  activeDeal: PilotDeal | null;
  activeReview?: PilotReviewOption;
  activeDetail?: ReviewDetail;
  loadingDetailFor: string | null;
  flagLabels: Record<string, { title: string; description: string }>;
  onSelectDeal: (dealId: string) => void;
  onUpdateDeal: (dealId: string, updater: (deal: PilotDeal) => PilotDeal) => void;
  onSetEditGrade: (dealId: string, idx: number, grade: EditGrade) => void;
  onSetFlagTriage: (dealId: string, key: string, status: FlagTriage) => void;
  onGoToStep: (step: 2 | 4) => void;
}

export default function PilotStepGrade({
  visible,
  wordCheckDone,
  deals,
  reviewById,
  activeDeal,
  activeReview,
  activeDetail,
  loadingDetailFor,
  flagLabels,
  onSelectDeal,
  onUpdateDeal,
  onSetEditGrade,
  onSetFlagTriage,
  onGoToStep,
}: PilotStepGradeProps) {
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
    <section
      id="pilot-panel-3"
      role="tabpanel"
      aria-labelledby="pilot-tab-3"
      className="pilot-panel"
      hidden={!visible}
    >
      <div className="pilot-panel-header">
        <div>
          <h2>3. Grade each deal in 2 quick passes</h2>
          <p>
            Pass A happens <strong>before</strong> you open your final redline, so hindsight does
            not bias the score. Pass B records anything Rulebook missed, flags to double check, and
            time saved.
          </p>
        </div>
      </div>

      {!wordCheckDone && (
        <div className="banner banner-warning" role="status">
          <span>
            Finish the Word check in Step 2 first so you are not grading a broken document.
          </span>
          <button type="button" className="btn btn-sm" onClick={() => onGoToStep(2)}>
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
              const total = d.manual_mode || !d.run_id ? d.manual_edit_count : r?.edit_count || 0;
              const graded = countGradedEdits(d, r);
              const unr = countUnresolvedFlags(d, r);
              return (
                <button
                  key={d.id}
                  type="button"
                  className="pilot-deal-switch"
                  aria-pressed={activeDeal?.id === d.id}
                  onClick={() => onSelectDeal(d.id)}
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

              {activeDeal.manual_mode || !activeDeal.run_id ? (
                <div className="pilot-deal-row">
                  <h4 style={{ margin: 0 }}>Pass A · Edit counts (manual entry)</h4>
                  <p className="pilot-field-help" style={{ margin: 0 }}>
                    Use this if you reviewed the contract solely inside Microsoft Word.
                  </p>
                  <div className="pilot-grid-2">
                    <div className="pilot-field-stack">
                      <label htmlFor={`man-total-${activeDeal.id}`}>Total proposed edits</label>
                      <input
                        id={`man-total-${activeDeal.id}`}
                        className="input tabular"
                        type="number"
                        min={0}
                        value={activeDeal.manual_edit_count}
                        onChange={(e) =>
                          onUpdateDeal(activeDeal.id, (d) => ({
                            ...d,
                            manual_edit_count: Math.max(0, Math.floor(Number(e.target.value) || 0)),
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
                          onUpdateDeal(activeDeal.id, (d) => ({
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
                          onUpdateDeal(activeDeal.id, (d) => ({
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
                          onUpdateDeal(activeDeal.id, (d) => ({
                            ...d,
                            manual_reject: Math.max(0, Math.floor(Number(e.target.value) || 0)),
                          }))
                        }
                      />
                    </div>
                  </div>
                </div>
              ) : (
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
                        Grade each proposed edit purely on whether it is sound under your Playbook.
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
                                <strong
                                  style={{
                                    display: "block",
                                    fontSize: "0.75rem",
                                    marginBottom: "0.2rem",
                                  }}
                                >
                                  {isMissingClause ? "Missing clause" : "Original wording"}
                                </strong>
                                {isMissingClause
                                  ? "No existing wording found; Rulebook proposes adding this clause."
                                  : rec.edit.target_span}
                              </div>
                              <div className="pilot-diff-box pilot-diff-box--ins">
                                <strong
                                  style={{
                                    display: "block",
                                    fontSize: "0.75rem",
                                    marginBottom: "0.2rem",
                                  }}
                                >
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
                                  onSetEditGrade(activeDeal.id, idx, "accept_as_is")
                                }
                              >
                                Keep as-is
                              </button>
                              <button
                                type="button"
                                className="pilot-grade-btn pilot-grade-btn--mod"
                                aria-pressed={grade === "accept_modified"}
                                onClick={() =>
                                  onSetEditGrade(activeDeal.id, idx, "accept_modified")
                                }
                              >
                                Keep with tweak
                              </button>
                              <button
                                type="button"
                                className="pilot-grade-btn pilot-grade-btn--rej"
                                aria-pressed={grade === "reject"}
                                onClick={() => onSetEditGrade(activeDeal.id, idx, "reject")}
                              >
                                Reject
                              </button>
                            </div>
                          </article>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="pilot-field-help">No proposed edits were generated on this deal.</p>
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
                          onUpdateDeal(activeDeal.id, (d) => ({ ...d, pass_a_completed: true }))
                        }
                      >
                        Finish blind pass &amp; open Pass B
                      </button>
                    </div>
                  )}
                </div>
              )}

              {(activeDeal.manual_mode || !activeDeal.run_id || activeDeal.pass_a_completed) && (
                <div className="pilot-deal-row">
                  <h4 style={{ margin: 0 }}>
                    Pass B · Compare to your final redline &amp; check flags
                  </h4>
                  <p className="pilot-field-help" style={{ margin: 0 }}>
                    Now open your actual final redline side by side and record anything Rulebook
                    missed.
                  </p>

                  {activeReview && activeReview.deferred_budget_count > 0 && (
                    <div className="banner banner-info" role="status">
                      <span>
                        <strong>{activeReview.deferred_budget_count}</strong> suggested edit(s)
                        were held back automatically by the document-length limit. Do not count
                        those as missed risks.
                      </span>
                    </div>
                  )}

                  <div className="pilot-grid-2">
                    <div className="pilot-field-stack">
                      <label htmlFor={`miss-crit-${activeDeal.id}`}>Critical risks missed</label>
                      <div className="pilot-counter">
                        <button
                          type="button"
                          className="btn btn-sm"
                          aria-label="Decrease critical risks missed"
                          onClick={() =>
                            onUpdateDeal(activeDeal.id, (d) => ({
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
                            onUpdateDeal(activeDeal.id, (d) => ({
                              ...d,
                              missed_critical: Math.max(0, Math.floor(Number(e.target.value) || 0)),
                            }))
                          }
                        />
                        <button
                          type="button"
                          className="btn btn-sm"
                          aria-label="Increase critical risks missed"
                          onClick={() =>
                            onUpdateDeal(activeDeal.id, (d) => ({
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
                      <label htmlFor={`miss-minor-${activeDeal.id}`}>Minor edits missed</label>
                      <div className="pilot-counter">
                        <button
                          type="button"
                          className="btn btn-sm"
                          aria-label="Decrease minor edits missed"
                          onClick={() =>
                            onUpdateDeal(activeDeal.id, (d) => ({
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
                            onUpdateDeal(activeDeal.id, (d) => ({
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
                            onUpdateDeal(activeDeal.id, (d) => ({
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

                  <div style={{ display: "flex", flexDirection: "column", gap: "0.6rem" }}>
                    <strong>Safety &amp; formatting flags</strong>
                    {activeDeal.manual_mode || !activeDeal.run_id ? (
                      <details className="pilot-inline-disclosure">
                        <summary>Record flag counts (if any appeared in Word)</summary>
                        <div className="pilot-grid-2" style={{ marginTop: "0.6rem" }}>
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
                                        onUpdateDeal(activeDeal.id, (d) => ({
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
                                        onUpdateDeal(activeDeal.id, (d) => ({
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
                                {fl.source === "withheld_edit" ? " (withheld from draft)" : ""}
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
                                onClick={() => onSetFlagTriage(activeDeal.id, fl.key, "confirmed")}
                              >
                                Real issue
                              </button>
                              <button
                                type="button"
                                className="pilot-grade-btn pilot-grade-btn--as-is"
                                aria-pressed={state === "false_alarm"}
                                onClick={() =>
                                  onSetFlagTriage(activeDeal.id, fl.key, "false_alarm")
                                }
                              >
                                False alarm
                              </button>
                              <button
                                type="button"
                                className="pilot-grade-btn"
                                aria-pressed={state === "unresolved"}
                                onClick={() =>
                                  onSetFlagTriage(activeDeal.id, fl.key, "unresolved")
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
                          onUpdateDeal(activeDeal.id, (d) => ({
                            ...d,
                            readability_checked: Math.max(
                              0,
                              Math.floor(Number(e.target.value) || 0),
                            ),
                          }))
                        }
                      />
                      <span className="pilot-field-help">
                        Accept all Track Changes in a copy and check sentences crossing paragraphs
                        or page breaks.
                      </span>
                    </div>
                    <div className="pilot-field-stack">
                      <label htmlFor={`read-bad-${activeDeal.id}`}>Spots that read awkwardly</label>
                      <input
                        id={`read-bad-${activeDeal.id}`}
                        className="input tabular"
                        type="number"
                        min={0}
                        max={activeDeal.readability_checked}
                        value={activeDeal.readability_unreadable}
                        onChange={(e) =>
                          onUpdateDeal(activeDeal.id, (d) => ({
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
                            onUpdateDeal(activeDeal.id, (d) => ({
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
                          onUpdateDeal(activeDeal.id, (d) => ({
                            ...d,
                            minutes_saved_reported: Math.max(0, Number(e.target.value) || 0),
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
                          onUpdateDeal(activeDeal.id, (d) => ({
                            ...d,
                            model_cost_usd_override:
                              e.target.value === "" ? null : Math.max(0, Number(e.target.value) || 0),
                          }))
                        }
                      />
                      <span className="pilot-field-help">
                        This run did not report exact provider billing. Enter the amount from your
                        AI bill if available.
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
        <button type="button" className="btn" onClick={() => onGoToStep(2)}>
          Back to Step 2
        </button>
        <button type="button" className="btn btn-primary" onClick={() => onGoToStep(4)}>
          View Scorecard &amp; Export
        </button>
      </div>
    </section>
  );
}
