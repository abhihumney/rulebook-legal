"use client";

import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import {
  ApiError,
  approvePR,
  consolidatePRs,
  dismissPR,
  fetchOverview,
  fetchPRs,
  revertPR,
} from "@/lib/api";
import {
  cleanDealTitle,
  cleanPRSummary,
  humanizeChangeType,
  humanizeCondition,
  humanizeTheme,
  humanizeTopic,
} from "@/lib/format";
import type { OverviewResponse, PlaybookPR } from "@/lib/types";
import { computeSurgicalDiffOps } from "@/lib/wordDiff";

type StatusFilter = "pending" | "auto_accepted" | "approved" | "dismissed" | "all";

const DISMISS_PRESETS = [
  "One-off enterprise concession",
  "Customer-paper quirk - keep standard rule",
  "Strategic executive discount",
];

function extractDiffPairs(pr: PlaybookPR): Array<{ before: string; after: string; deal: string }> {
  const patch = pr.proposed_patch || {};
  const rawExamples = Array.isArray(patch.examples)
    ? (patch.examples as Array<Record<string, string>>)
    : [];
  const pairs: Array<{ before: string; after: string; deal: string }> = [];
  const prefixIndex = new Map<string, number>();

  const pushPair = (beforeRaw: unknown, afterRaw: unknown, dealRaw: unknown) => {
    const before = String(beforeRaw ?? "").trim();
    const after = String(afterRaw ?? "").trim();
    if (!before && !after) return;
    // Deduplicate near-identical prefix pairs (e.g. truncated 240-char vs 280-char copy of the same edit)
    const sig = `${before.slice(0, 80).toLowerCase()}=>${after.slice(0, 80).toLowerCase()}`;
    const deal = dealRaw ? cleanDealTitle(String(dealRaw)) : "";
    const existingIdx = prefixIndex.get(sig);
    if (existingIdx !== undefined) {
      const existing = pairs[existingIdx];
      if (before.length + after.length > existing.before.length + existing.after.length) {
        pairs[existingIdx] = { before, after, deal: deal || existing.deal };
      }
      return;
    }
    prefixIndex.set(sig, pairs.length);
    pairs.push({ before, after, deal });
  };

  const patchBefore = patch.before_span;
  const patchAfter =
    patch.after_span ?? patch.position ?? patch.preferred_position ?? patch.walk_away_red_line;
  if (patchBefore || patchAfter) {
    pushPair(
      patchBefore,
      patchAfter,
      patch.source_deal || (pr.supporting_deals[0] ?? ""),
    );
  }
  for (const ex of rawExamples) {
    pushPair(ex.before, ex.after, ex.deal);
  }
  return pairs;
}

function targetPlaybookSection(changeType: PlaybookPR["change_type"]): string {
  switch (changeType) {
    case "add_acceptable_fallback":
      return "Approved Fallbacks";
    case "add_surgical_exemplar":
      return "Preferred Redline Examples";
    case "update_preferred":
      return "Standard Position";
    case "add_new_rule":
      return "New Playbook Policy";
    case "tighten_red_line":
      return "Walk-Away Red Lines";
    default:
      return "Playbook Rule";
  }
}

function buildProposedChangeText(pr: PlaybookPR): string {
  const patch = pr.proposed_patch || {};
  const explicit = String(patch.proposed_change_text ?? "").trim();
  if (explicit && !/\b[a-z]+_[a-z_]+\b/.test(explicit)) {
    return explicit;
  }
  const topic = humanizeTopic(pr.rule_id);
  const sub = humanizeTheme(pr.theme, pr.rule_id);
  const target = sub && sub.toLowerCase() !== topic.toLowerCase() ? `${topic} - ${sub}` : topic;

  if (pr.change_type === "add_acceptable_fallback") {
    const cond = humanizeCondition(String(patch.condition ?? "any"));
    const pos = String(patch.position ?? patch.after_span ?? "").trim();
    return `Add an approved fallback to ${target} (${cond})${pos ? `: "${pos.slice(0, 180)}${pos.length > 180 ? "..." : ""}"` : "."}`;
  }
  if (pr.change_type === "add_new_rule") {
    return `Create a new Playbook policy for ${topic} using counsel's standard wording and example.`;
  }
  if (pr.change_type === "update_preferred") {
    const pos = String(patch.preferred_position ?? patch.position ?? "").trim();
    return `Update ${topic} preferred position${pos ? `: "${pos.slice(0, 180)}${pos.length > 180 ? "..." : ""}"` : "."}`;
  }
  if (pr.change_type === "tighten_red_line") {
    const rl = String(patch.walk_away_red_line ?? "").trim();
    return `Add a walk-away limit to ${topic}${rl ? `: "${rl}"` : "."}`;
  }
  return `Save counsel's preferred redline phrasing under ${target} so Rulebook applies it automatically in future reviews.`;
}

function renderPlainWordDiff(before: string, after: string) {
  if (!before && after) {
    return (
      <div className="legal-diff">
        <span className="ins-span">{after}</span>
      </div>
    );
  }
  if (before && !after) {
    return (
      <div className="legal-diff">
        <span className="del-span">{before}</span>{" "}
        <span className="hint" style={{ fontFamily: "var(--font-sans)" }}>
          (Removed by counsel)
        </span>
      </div>
    );
  }
  const ops = computeSurgicalDiffOps(before, after);
  return (
    <div className="legal-diff">
      {ops.map((op, i) => {
        if (op.type === "equal") {
          return <React.Fragment key={i}>{op.text}</React.Fragment>;
        }
        if (op.type === "delete") {
          return (
            <span key={i} className="del-span">
              {op.oldText}
            </span>
          );
        }
        if (op.type === "insert") {
          return (
            <span key={i} className="ins-span">
              {op.newText}
            </span>
          );
        }
        return (
          <React.Fragment key={i}>
            <span className="del-span">{op.oldText}</span>{" "}
            <span className="ins-span">{op.newText}</span>
          </React.Fragment>
        );
      })}
    </div>
  );
}

export default function PlaybookUpdatesPage() {
  const [prs, setPrs] = useState<PlaybookPR[]>([]);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("pending");
  const [topicFilter, setTopicFilter] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [consolidating, setConsolidating] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [refreshTick, setRefreshTick] = useState(0);
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  // Human-friendly Edit & Accept dialog state
  const [activePr, setActivePr] = useState<PlaybookPR | null>(null);
  const [patchCondition, setPatchCondition] = useState("");
  const [patchPosition, setPatchPosition] = useState("");
  const [patchMaxLimit, setPatchMaxLimit] = useState("");
  const [patchBeforeSpan, setPatchBeforeSpan] = useState("");
  const [patchAfterSpan, setPatchAfterSpan] = useState("");
  const [patchNotes, setPatchNotes] = useState("");
  const [patchJsonRaw, setPatchJsonRaw] = useState("");

  // Dismiss dialog state
  const [dismissReason, setDismissReason] = useState(DISMISS_PRESETS[0]);

  // Locked override confirmation state
  const [forceTargetPr, setForceTargetPr] = useState<PlaybookPR | null>(null);
  const [forcePatchOverride, setForcePatchOverride] = useState<Record<string, unknown> | undefined>(
    undefined,
  );
  const [forceAction, setForceAction] = useState<"approve" | "revert">("approve");

  const editDialogRef = useRef<HTMLDialogElement>(null);
  const dismissDialogRef = useRef<HTMLDialogElement>(null);
  const forceDialogRef = useRef<HTMLDialogElement>(null);

  const editTitleId = useId();
  const dismissTitleId = useId();
  const dismissReasonId = useId();
  const forceTitleId = useId();
  const condId = useId();
  const posId = useId();
  const maxId = useId();
  const beforeId = useId();
  const afterId = useId();
  const notesId = useId();
  const rawJsonId = useId();

  const loadUpdates = useCallback(async () => {
    setLoading(true);
    try {
      const [list, ov] = await Promise.all([
        fetchPRs(statusFilter === "all" ? undefined : statusFilter),
        fetchOverview(),
      ]);
      const sorted = [...list].sort((a, b) => {
        if (b.evidence_count !== a.evidence_count) {
          return b.evidence_count - a.evidence_count;
        }
        return b.created_at.localeCompare(a.created_at);
      });
      setPrs(sorted);
      setOverview(ov);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not load suggested updates.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadUpdates();
  }, [loadUpdates]);

  const topicCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const pr of prs) {
      counts.set(pr.rule_id, (counts.get(pr.rule_id) ?? 0) + 1);
    }
    return [...counts.entries()].sort((a, b) => {
      if (b[1] !== a[1]) return b[1] - a[1];
      return humanizeTopic(a[0]).localeCompare(humanizeTopic(b[0]));
    });
  }, [prs]);

  useEffect(() => {
    if (topicFilter !== "all" && !prs.some((p) => p.rule_id === topicFilter)) {
      setTopicFilter("all");
    }
  }, [prs, topicFilter]);

  const filteredPrs = useMemo(() => {
    if (topicFilter === "all") return prs;
    return prs.filter((p) => p.rule_id === topicFilter);
  }, [prs, topicFilter]);

  const { recurringPending, oneOffPending } = useMemo(() => {
    if (statusFilter !== "pending") {
      return { recurringPending: filteredPrs, oneOffPending: [] as PlaybookPR[] };
    }
    const recurring: PlaybookPR[] = [];
    const oneOff: PlaybookPR[] = [];
    for (const pr of filteredPrs) {
      if (pr.evidence_count >= 2) {
        recurring.push(pr);
      } else {
        oneOff.push(pr);
      }
    }
    return { recurringPending: recurring, oneOffPending: oneOff };
  }, [filteredPrs, statusFilter]);

  const handleConsolidate = async () => {
    setConsolidating(true);
    setErrorMsg("");
    setStatusMsg("");
    try {
      const res = await consolidatePRs(false);
      setStatusMsg(
        `Consolidated ${res.before_count} pending update(s) into ${res.after_count} (${res.merged_count} duplicates merged, ${res.cleaned_noise_count} noise cleaned, ${res.auto_accepted_count} auto-accepted).`,
      );
      setRefreshTick((t) => t + 1);
      await loadUpdates();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not consolidate updates.");
    } finally {
      setConsolidating(false);
    }
  };

  const handleApprove = async (
    pr: PlaybookPR,
    opts: { force?: boolean; edited_patch?: Record<string, unknown> } = {},
  ) => {
    setBusyId(pr.pr_id);
    setErrorMsg("");
    setStatusMsg("");
    try {
      await approvePR(pr.pr_id, opts);
      editDialogRef.current?.close();
      forceDialogRef.current?.close();
      setStatusMsg(`Updated "${humanizeTopic(pr.rule_id)}" in your Living Playbook.`);
      setRefreshTick((t) => t + 1);
      await loadUpdates();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && !opts.force) {
        editDialogRef.current?.close();
        setForceAction("approve");
        setForceTargetPr(pr);
        setForcePatchOverride(opts.edited_patch);
        forceDialogRef.current?.showModal();
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Could not apply this update.");
      }
    } finally {
      setBusyId("");
    }
  };

  const handleRevert = async (pr: PlaybookPR, force = false) => {
    setBusyId(pr.pr_id);
    setErrorMsg("");
    setStatusMsg("");
    try {
      await revertPR(pr.pr_id, force);
      forceDialogRef.current?.close();
      setStatusMsg(
        `Reverted "${humanizeTopic(pr.rule_id)}" update from your Living Playbook.`,
      );
      setRefreshTick((t) => t + 1);
      await loadUpdates();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && !force) {
        setForceAction("revert");
        setForceTargetPr(pr);
        setForcePatchOverride(undefined);
        forceDialogRef.current?.showModal();
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Could not revert this update.");
      }
    } finally {
      setBusyId("");
    }
  };

  const openAdjustDialog = (pr: PlaybookPR) => {
    const patch = pr.proposed_patch || {};
    setActivePr(pr);
    setPatchCondition(String(patch.condition ?? ""));
    setPatchPosition(String(patch.position ?? patch.preferred_position ?? ""));
    setPatchMaxLimit(String(patch.max_limit ?? patch.walk_away_red_line ?? ""));
    setPatchBeforeSpan(String(patch.before_span ?? ""));
    setPatchAfterSpan(String(patch.after_span ?? ""));
    setPatchNotes(String(patch.notes ?? ""));
    setPatchJsonRaw(JSON.stringify(patch, null, 2));
    editDialogRef.current?.showModal();
  };

  const handleAdjustSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activePr) return;
    let merged: Record<string, unknown>;
    try {
      merged = JSON.parse(patchJsonRaw) as Record<string, unknown>;
    } catch {
      merged = { ...activePr.proposed_patch };
    }

    if (activePr.change_type === "add_acceptable_fallback") {
      merged.condition = patchCondition.trim() || "any";
      merged.position = patchPosition.trim();
      merged.max_limit = patchMaxLimit.trim();
    } else if (activePr.change_type === "add_surgical_exemplar") {
      merged.before_span = patchBeforeSpan.trim();
      merged.after_span = patchAfterSpan.trim();
      merged.notes = patchNotes.trim();
    } else if (activePr.change_type === "update_preferred" || activePr.change_type === "add_new_rule") {
      merged.preferred_position = patchPosition.trim();
    } else if (activePr.change_type === "tighten_red_line") {
      merged.walk_away_red_line = patchMaxLimit.trim();
    }

    await handleApprove(activePr, { edited_patch: merged });
  };

  const openDismissDialog = (pr: PlaybookPR) => {
    setActivePr(pr);
    setDismissReason(DISMISS_PRESETS[0]);
    dismissDialogRef.current?.showModal();
  };

  const handleDismissSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activePr) return;
    setBusyId(activePr.pr_id);
    setErrorMsg("");
    try {
      await dismissPR(activePr.pr_id, dismissReason);
      dismissDialogRef.current?.close();
      setStatusMsg(
        `Ignored suggestion for "${humanizeTopic(activePr.rule_id)}" as a one-off exception.`,
      );
      setRefreshTick((t) => t + 1);
      await loadUpdates();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not dismiss suggestion.");
    } finally {
      setBusyId("");
    }
  };

  const renderPRCard = (pr: PlaybookPR) => {
    const pairs = extractDiffPairs(pr);
    const dealsList = pr.supporting_deals.map(cleanDealTitle).filter(Boolean).join(", ");
    const subtopic = humanizeTheme(pr.theme, pr.rule_id);
    const topicTitle = humanizeTopic(pr.rule_id);
    const summaryText = cleanPRSummary(
      pr.rule_id,
      pr.theme,
      pr.change_type,
      pr.summary,
      pr.evidence_count,
      pr.supporting_deals,
    );
    const proposedText = buildProposedChangeText(pr);

    return (
      <article key={pr.pr_id} className="clause-card">
        <div className="clause-card-header">
          <div className="btn-row">
            <h2 className="clause-card-title">{topicTitle}</h2>
            {subtopic && subtopic.toLowerCase() !== topicTitle.toLowerCase() && (
              <span className="badge badge-draft">{subtopic}</span>
            )}
            <span className="badge badge-neutral">{humanizeChangeType(pr.change_type)}</span>
          </div>
          <div className="btn-row" style={{ gap: "0.35rem" }}>
            {pr.status === "auto_accepted" ? (
              <span className="badge badge-approved">
                Auto-Accepted (Seen {pr.evidence_count}x)
              </span>
            ) : pr.status === "approved" ? (
              <span className="badge badge-approved">
                Accepted (Seen {pr.evidence_count}x)
              </span>
            ) : pr.status === "dismissed" ? (
              <span className="badge badge-neutral">Ignored</span>
            ) : (
              <span className={`badge ${pr.evidence_count >= 2 ? "badge-high" : "badge-neutral"}`}>
                Seen {pr.evidence_count}x
              </span>
            )}
          </div>
        </div>

        <p style={{ margin: 0 }}>{summaryText}</p>

        {dealsList && (
          <p className="hint" style={{ margin: 0 }}>
            Seen in deal(s): <strong>{dealsList}</strong>
          </p>
        )}

        {pairs.length > 0 && (
          <div className="form-stack" style={{ gap: "0.55rem" }}>
            <div className="note-block-label" style={{ marginBottom: 0 }}>
              What Changed (Before vs. Lawyer&apos;s Final Wording)
            </div>
            {renderPlainWordDiff(pairs[0].before, pairs[0].after)}
            {pairs.length > 1 && (
              <details className="disclosure" style={{ padding: "0.5rem 0.75rem" }}>
                <summary style={{ fontSize: "0.84rem" }}>
                  Show {pairs.length - 1} more deal example{pairs.length - 1 === 1 ? "" : "s"}
                </summary>
                <div className="form-stack" style={{ gap: "0.55rem", marginTop: "0.55rem" }}>
                  {pairs.slice(1).map((pair, idx) => (
                    <div key={idx} className="form-stack" style={{ gap: "0.25rem" }}>
                      {pair.deal && (
                        <span className="hint" style={{ fontSize: "0.78rem" }}>
                          {pair.deal}
                        </span>
                      )}
                      {renderPlainWordDiff(pair.before, pair.after)}
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}

        {(() => {
          const patch = pr.proposed_patch || {};
          const sectionTarget = targetPlaybookSection(pr.change_type);
          const beforeText = String(patch.before_span ?? pairs[0]?.before ?? "").trim();
          const afterText = String(
            patch.after_span ?? patch.position ?? patch.preferred_position ?? pairs[0]?.after ?? "",
          ).trim();
          const conditionText = String(patch.condition ?? "").trim();
          const maxLimitText = String(patch.max_limit ?? "").trim();
          const redLineText = String(patch.walk_away_red_line ?? "").trim();
          const newRuleTitle = String(patch.title ?? topicTitle).trim();

          return (
            <div
              className="form-stack"
              style={{
                gap: "0.55rem",
                padding: "0.75rem 0.95rem",
                background: "var(--surface-subtle)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-sm)",
              }}
            >
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "0.4rem",
                }}
              >
                <div className="note-block-label" style={{ marginBottom: 0 }}>
                  Proposed Playbook Update (What Will Be Saved)
                </div>
                <span className="badge badge-neutral" style={{ fontSize: "0.74rem" }}>
                  {topicTitle} &rarr; {sectionTarget}
                </span>
              </div>

              {pr.change_type === "add_surgical_exemplar" && (
                <div className="form-stack" style={{ gap: "0.45rem" }}>
                  {beforeText && (
                    <div style={{ fontSize: "0.86rem" }}>
                      <span className="hint" style={{ fontWeight: 600 }}>
                        When counterparty contract says:
                      </span>{" "}
                      <span style={{ fontFamily: "var(--font-serif)" }}>
                        &ldquo;{beforeText}&rdquo;
                      </span>
                    </div>
                  )}
                  {afterText && (
                    <div
                      style={{
                        fontSize: "0.9rem",
                        padding: "0.45rem 0.65rem",
                        background: "var(--success-soft)",
                        borderLeft: "3px solid var(--success)",
                        borderRadius: "4px",
                      }}
                    >
                      <div className="hint" style={{ fontWeight: 600, color: "var(--success)" }}>
                        Rulebook will propose this wording:
                      </div>
                      <div style={{ fontFamily: "var(--font-serif)", color: "var(--ink)" }}>
                        {afterText}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {pr.change_type === "add_acceptable_fallback" && (
                <div className="form-stack" style={{ gap: "0.4rem" }}>
                  <div style={{ fontSize: "0.85rem" }}>
                    <span className="hint" style={{ fontWeight: 600 }}>
                      When this fallback applies:
                    </span>{" "}
                    <strong>{humanizeCondition(conditionText)}</strong>
                  </div>
                  {afterText && (
                    <div
                      style={{
                        fontSize: "0.9rem",
                        padding: "0.45rem 0.65rem",
                        background: "var(--success-soft)",
                        borderLeft: "3px solid var(--success)",
                        borderRadius: "4px",
                      }}
                    >
                      <div className="hint" style={{ fontWeight: 600, color: "var(--success)" }}>
                        Approved fallback position to save:
                      </div>
                      <div style={{ fontFamily: "var(--font-serif)", color: "var(--ink)" }}>
                        {afterText}
                      </div>
                    </div>
                  )}
                  {maxLimitText && (
                    <div style={{ fontSize: "0.83rem" }}>
                      <span className="hint" style={{ fontWeight: 600 }}>
                        Hard limit:
                      </span>{" "}
                      {maxLimitText}
                    </div>
                  )}
                </div>
              )}

              {(pr.change_type === "update_preferred" || pr.change_type === "add_new_rule") && (
                <div className="form-stack" style={{ gap: "0.4rem" }}>
                  {pr.change_type === "add_new_rule" && (
                    <div style={{ fontSize: "0.85rem" }}>
                      <span className="hint" style={{ fontWeight: 600 }}>
                        New policy title:
                      </span>{" "}
                      <strong>{newRuleTitle}</strong>{" "}
                      <span className="hint">(initial status: Draft)</span>
                    </div>
                  )}
                  {afterText && (
                    <div
                      style={{
                        fontSize: "0.9rem",
                        padding: "0.45rem 0.65rem",
                        background: "var(--success-soft)",
                        borderLeft: "3px solid var(--success)",
                        borderRadius: "4px",
                      }}
                    >
                      <div className="hint" style={{ fontWeight: 600, color: "var(--success)" }}>
                        Standard position to save in Playbook:
                      </div>
                      <div style={{ fontFamily: "var(--font-serif)", color: "var(--ink)" }}>
                        {afterText}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {pr.change_type === "tighten_red_line" && redLineText && (
                <div
                  style={{
                    fontSize: "0.9rem",
                    padding: "0.45rem 0.65rem",
                    background: "var(--danger-soft)",
                    borderLeft: "3px solid var(--danger)",
                    borderRadius: "4px",
                  }}
                >
                  <div className="hint" style={{ fontWeight: 600, color: "var(--danger)" }}>
                    Walk-away red line to add:
                  </div>
                  <div style={{ fontFamily: "var(--font-serif)", color: "var(--ink)" }}>
                    {redLineText}
                  </div>
                </div>
              )}

              {!afterText && !redLineText && (
                <p style={{ margin: 0, fontSize: "0.9rem" }}>{proposedText}</p>
              )}
            </div>
          );
        })()}

        {pr.status === "dismissed" && pr.dismiss_reason && (
          <p className="hint" style={{ margin: 0 }}>
            <strong>Reason ignored:</strong> {pr.dismiss_reason}
          </p>
        )}

        {pr.status === "pending" && (
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busyId === pr.pr_id}
              onClick={() => void handleApprove(pr)}
            >
              {busyId === pr.pr_id ? "Applying..." : "Accept into Playbook"}
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={busyId === pr.pr_id}
              onClick={() => openAdjustDialog(pr)}
            >
              Adjust &amp; Accept
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={busyId === pr.pr_id}
              onClick={() => openDismissDialog(pr)}
            >
              Ignore (One-Off Deal)
            </button>
          </div>
        )}

        {(pr.status === "auto_accepted" || pr.status === "approved") && (
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-sm"
              disabled={busyId === pr.pr_id}
              onClick={() => void handleRevert(pr)}
            >
              {busyId === pr.pr_id ? "Reverting..." : "Undo / Revert"}
            </button>
            {pr.applied_at && (
              <span className="hint" style={{ fontSize: "0.8rem" }}>
                Applied {new Date(pr.applied_at).toLocaleDateString()}
              </span>
            )}
          </div>
        )}

        {pr.status === "dismissed" && (
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-sm"
              disabled={busyId === pr.pr_id}
              onClick={() => void handleApprove(pr)}
            >
              {busyId === pr.pr_id ? "Applying..." : "Accept Anyway"}
            </button>
          </div>
        )}
      </article>
    );
  };

  const prStats = overview?.prs;

  return (
    <AppShell narrow refreshTrigger={refreshTick}>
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

      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: "0.75rem",
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: "1.9rem" }}>Suggested Playbook Updates</h1>
          <p className="muted" style={{ margin: "0.25rem 0 0" }}>
            Patterns seen 3+ times across deals auto-apply to your Playbook (except Locked
            policies) with 1-click Undo.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-sm"
          disabled={consolidating || loading}
          onClick={() => void handleConsolidate()}
        >
          {consolidating ? "Consolidating..." : "Consolidate Duplicates"}
        </button>
      </div>

      {/* Status Filter Pills */}
      <div className="pill-group" role="group" aria-label="Filter suggested updates by status">
        {(
          [
            ["pending", "Waiting for Review", prStats?.pending],
            ["auto_accepted", "Auto-Accepted", prStats?.auto_accepted ?? 0],
            ["approved", "Accepted", prStats?.approved],
            ["dismissed", "Ignored (One-Offs)", prStats?.dismissed],
            ["all", "All", prStats?.total],
          ] as const
        ).map(([val, label, count]) => (
          <button
            key={val}
            type="button"
            className="pill-btn"
            aria-pressed={statusFilter === val}
            onClick={() => setStatusFilter(val)}
          >
            {label}
            {typeof count === "number" ? ` (${count})` : ""}
          </button>
        ))}
      </div>

      {/* Clause Topic Filter Pills */}
      {!loading && topicCounts.length > 0 && (
        <div className="pill-group" role="group" aria-label="Filter updates by clause topic">
          <button
            type="button"
            className="pill-btn"
            style={{ minHeight: "30px", padding: "0.25rem 0.7rem", fontSize: "0.8rem" }}
            aria-pressed={topicFilter === "all"}
            onClick={() => setTopicFilter("all")}
          >
            All Topics ({prs.length})
          </button>
          {topicCounts.map(([ruleId, count]) => (
            <button
              key={ruleId}
              type="button"
              className="pill-btn"
              style={{ minHeight: "30px", padding: "0.25rem 0.7rem", fontSize: "0.8rem" }}
              aria-pressed={topicFilter === ruleId}
              onClick={() => setTopicFilter(ruleId)}
            >
              {humanizeTopic(ruleId)} ({count})
            </button>
          ))}
        </div>
      )}

      {loading ? (
        <div className="surface-card">
          <p className="muted" style={{ margin: 0 }}>
            Loading suggested updates...
          </p>
        </div>
      ) : filteredPrs.length === 0 ? (
        <div className="surface-card">
          <p className="muted" style={{ margin: 0 }}>
            {statusFilter === "pending"
              ? "All caught up - no pending Playbook suggestions right now."
              : statusFilter === "auto_accepted"
                ? "No updates have been auto-accepted yet. Patterns seen 3+ times across deals appear here with 1-click Undo."
                : "No updates in this view."}
          </p>
        </div>
      ) : statusFilter === "pending" ? (
        <div className="form-stack">
          {recurringPending.length > 0 && (
            <div className="form-stack">
              <div className="note-block-label" style={{ marginBottom: 0 }}>
                High-Frequency Patterns ({recurringPending.length})
              </div>
              {recurringPending.map(renderPRCard)}
            </div>
          )}

          {oneOffPending.length > 0 && (
            <details className="disclosure" open={recurringPending.length === 0}>
              <summary>
                Single-Deal Suggestions (Seen 1x - {oneOffPending.length})
              </summary>
              <div className="form-stack" style={{ marginTop: "0.85rem" }}>
                {oneOffPending.map(renderPRCard)}
              </div>
            </details>
          )}
        </div>
      ) : (
        <div className="form-stack">{filteredPrs.map(renderPRCard)}</div>
      )}

      {/* Human-Friendly Adjust & Accept Dialog */}
      <dialog ref={editDialogRef} aria-labelledby={editTitleId}>
        <h1 id={editTitleId}>
          Adjust Update: {activePr ? humanizeTopic(activePr.rule_id) : ""}
        </h1>
        {activePr && (
          <form className="form-stack" onSubmit={(e) => void handleAdjustSubmit(e)}>
            {activePr.change_type === "add_acceptable_fallback" && (
              <>
                <div className="field">
                  <label htmlFor={condId}>When This Fallback Applies</label>
                  <input
                    id={condId}
                    type="text"
                    value={patchCondition}
                    onChange={(e) => setPatchCondition(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor={posId}>Approved Fallback Position</label>
                  <textarea
                    id={posId}
                    required
                    value={patchPosition}
                    onChange={(e) => setPatchPosition(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor={maxId}>Hard Limit</label>
                  <input
                    id={maxId}
                    type="text"
                    value={patchMaxLimit}
                    onChange={(e) => setPatchMaxLimit(e.target.value)}
                  />
                </div>
              </>
            )}

            {activePr.change_type === "add_surgical_exemplar" && (
              <>
                <div className="field">
                  <label htmlFor={beforeId}>Original Contract Wording</label>
                  <textarea
                    id={beforeId}
                    required
                    value={patchBeforeSpan}
                    onChange={(e) => setPatchBeforeSpan(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor={afterId}>Preferred Redline Wording</label>
                  <textarea
                    id={afterId}
                    required
                    value={patchAfterSpan}
                    onChange={(e) => setPatchAfterSpan(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor={notesId}>Guidance Note (optional)</label>
                  <input
                    id={notesId}
                    type="text"
                    value={patchNotes}
                    onChange={(e) => setPatchNotes(e.target.value)}
                  />
                </div>
              </>
            )}

            {(activePr.change_type === "update_preferred" ||
              activePr.change_type === "add_new_rule") && (
              <div className="field">
                <label htmlFor={posId}>Standard Position</label>
                <textarea
                  id={posId}
                  required
                  value={patchPosition}
                  onChange={(e) => setPatchPosition(e.target.value)}
                />
              </div>
            )}

            {activePr.change_type === "tighten_red_line" && (
              <div className="field">
                <label htmlFor={maxId}>Walk-Away Red Line</label>
                <input
                  id={maxId}
                  type="text"
                  required
                  value={patchMaxLimit}
                  onChange={(e) => setPatchMaxLimit(e.target.value)}
                />
              </div>
            )}

            <details className="disclosure">
              <summary>Advanced raw details</summary>
              <div className="field">
                <label htmlFor={rawJsonId}>Raw Patch Payload</label>
                <textarea
                  id={rawJsonId}
                  style={{ minHeight: "140px", fontSize: "0.86rem" }}
                  value={patchJsonRaw}
                  onChange={(e) => setPatchJsonRaw(e.target.value)}
                />
              </div>
            </details>

            <div className="btn-row" style={{ justifyContent: "flex-end" }}>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  if (editDialogRef.current) {
                    editDialogRef.current.returnValue = "";
                    editDialogRef.current.close();
                  }
                }}
              >
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={Boolean(busyId)}>
                Save &amp; Accept
              </button>
            </div>
          </form>
        )}
      </dialog>

      {/* Ignore One-Off Dialog */}
      <dialog ref={dismissDialogRef} aria-labelledby={dismissTitleId}>
        <h1 id={dismissTitleId}>Ignore as a one-off exception?</h1>
        <form className="form-stack" onSubmit={(e) => void handleDismissSubmit(e)}>
          <div className="pill-group" role="group" aria-label="Quick reasons">
            {DISMISS_PRESETS.map((preset) => (
              <button
                key={preset}
                type="button"
                className="pill-btn"
                aria-pressed={dismissReason === preset}
                onClick={() => setDismissReason(preset)}
              >
                {preset}
              </button>
            ))}
          </div>
          <div className="field">
            <label htmlFor={dismissReasonId}>Reason (optional note for audit log)</label>
            <input
              id={dismissReasonId}
              type="text"
              required
              value={dismissReason}
              onChange={(e) => setDismissReason(e.target.value)}
            />
          </div>
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <button
              type="button"
              className="btn"
              autoFocus
              onClick={() => {
                if (dismissDialogRef.current) {
                  dismissDialogRef.current.returnValue = "";
                  dismissDialogRef.current.close();
                }
              }}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn-warning" disabled={Boolean(busyId)}>
              Ignore Update
            </button>
          </div>
        </form>
      </dialog>

      {/* Locked Policy Override Confirmation Dialog */}
      <dialog ref={forceDialogRef} aria-labelledby={forceTitleId}>
        <h1 id={forceTitleId}>
          {forceAction === "revert" ? "Confirm revert on policy" : "This policy is locked"}
        </h1>
        <p>
          <strong>{forceTargetPr ? humanizeTopic(forceTargetPr.rule_id) : "This policy"}</strong>{" "}
          {forceAction === "revert"
            ? "is locked or was manually edited after this update applied. Revert anyway?"
            : "is currently marked as Locked to prevent automatic changes. Do you want to apply this update anyway?"}
        </p>
        <div className="btn-row" style={{ justifyContent: "flex-end" }}>
          <button
            type="button"
            className="btn"
            autoFocus
            onClick={() => {
              if (forceDialogRef.current) {
                forceDialogRef.current.returnValue = "";
                forceDialogRef.current.close();
              }
            }}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={Boolean(busyId)}
            onClick={() => {
              if (!forceTargetPr) return;
              if (forceAction === "revert") {
                void handleRevert(forceTargetPr, true);
              } else {
                void handleApprove(forceTargetPr, {
                  force: true,
                  edited_patch: forcePatchOverride,
                });
              }
            }}
          >
            {forceAction === "revert" ? "Revert Anyway" : "Apply to Locked Policy"}
          </button>
        </div>
      </dialog>
    </AppShell>
  );
}
