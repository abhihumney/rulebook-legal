/**
 * One workbench card (single edit) or grouped table card in the Word taskpane.
 * Extracted from the page's renderWorkbenchNode closure (WC-42) with no
 * behavior change: all state and handlers still live in useWordTaskpane
 * and arrive as props.
 */

import React from "react";

import { humanizeRiskLevel, humanizeTopic, parseInternalComment } from "@/lib/format";
import { computeSurgicalDiffOps } from "@/lib/wordDiff";
import type { WorkbenchItem } from "@/lib/wordWorkbench";

import type { useWordTaskpane } from "./useWordTaskpane";

type WordTaskpaneVm = ReturnType<typeof useWordTaskpane>;

interface WordWorkbenchNodeProps extends Pick<
  WordTaskpaneVm,
  | "appliedKeys"
  | "applySpecificEntries"
  | "bulkStatus"
  | "busyKey"
  | "customDrafts"
  | "dismissedKeys"
  | "editCommentId"
  | "editWordingId"
  | "editingKey"
  | "handleApplyOne"
  | "handleDismissOne"
  | "handleJump"
  | "hostInfo"
  | "setCustomDrafts"
  | "setDismissedKeys"
  | "setEditingKey"
> {
  node: WorkbenchItem;
}

function ClauseDiff({
  targetSpan,
  replacementSpan,
}: {
  targetSpan: string;
  replacementSpan: string;
}) {
  return (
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
}

export function WordWorkbenchNode({
  node,
  appliedKeys,
  applySpecificEntries,
  bulkStatus,
  busyKey,
  customDrafts,
  dismissedKeys,
  editCommentId,
  editWordingId,
  editingKey,
  handleApplyOne,
  handleDismissOne,
  handleJump,
  hostInfo,
  setCustomDrafts,
  setDismissedKeys,
  setEditingKey,
}: WordWorkbenchNodeProps) {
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
              {node.items.length} table cell edits · {appliedInGroup} of {node.items.length} applied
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
              void applySpecificEntries(node.items, customDrafts, appliedKeys, dismissedKeys, true)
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
                  {rec.edit.target_span && (
                    <ClauseDiff
                      targetSpan={rec.edit.target_span}
                      replacementSpan={effectiveReplacement}
                    />
                  )}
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
                        disabled={!hostInfo.isWordHost || !rec.edit.target_span || busyKey === key}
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

      {rec.edit.target_span && (
        <ClauseDiff targetSpan={rec.edit.target_span} replacementSpan={effectiveReplacement} />
      )}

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
}
