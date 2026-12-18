import { humanizeTopic } from "@/lib/format";
import type { DroppedEdit } from "@/lib/types";

interface DroppedEditsWarningProps {
  droppedEdits?: DroppedEdit[] | null;
}

/**
 * Persistent notice for edits the pipeline withheld instead of writing them
 * into the .docx (invariant block policy or large-document edit budget).
 * It deliberately has no dismiss control: the review's audit record still
 * contains these withheld edits, so the warning must stay visible with it.
 */
export default function DroppedEditsWarning({ droppedEdits }: DroppedEditsWarningProps) {
  const edits = droppedEdits ?? [];
  if (edits.length === 0) return null;
  const withheld = edits.filter((edit) => edit.kind !== "deferred_over_edit_budget");
  const deferred = edits.filter((edit) => edit.kind === "deferred_over_edit_budget");

  const items = (entries: DroppedEdit[]) => (
    <ul style={{ margin: "0 0 0.35rem 1.1rem", padding: 0 }}>
      {entries.map((edit, idx) => (
        <li key={`${edit.paragraph_index}-${edit.kind}-${idx}`} style={{ marginBottom: "0.45rem" }}>
          <div>
            <strong>{edit.clause_id ? humanizeTopic(edit.clause_id) : "Clause"}</strong>
            {edit.section ? ` · Section ${edit.section}` : ""} · Paragraph{" "}
            {edit.paragraph_index + 1}
          </div>
          <div>
            <strong>Violation:</strong> {edit.kind}
            {edit.detail ? ` - ${edit.detail}` : ""}
          </div>
          {edit.target_span && (
            <div>
              <strong>Proposed target text:</strong> &ldquo;{edit.target_span}&rdquo;
            </div>
          )}
          {edit.replacement_span && (
            <div>
              <strong>Proposed replacement text:</strong> &ldquo;{edit.replacement_span}&rdquo;
            </div>
          )}
          {edit.rationale && (
            <div>
              <strong>Rationale:</strong> {edit.rationale}
            </div>
          )}
        </li>
      ))}
    </ul>
  );

  return (
    <div className="form-stack" data-testid="dropped-edits-warning">
      {withheld.length > 0 && (
        <div className="banner banner-danger" role="alert" style={{ display: "block" }}>
          <div style={{ fontWeight: 700, marginBottom: "0.35rem" }}>
            {withheld.length} edit{withheld.length === 1 ? "" : "s"} withheld by the invariant
            policy
          </div>
          <div style={{ marginBottom: "0.35rem" }}>
            These proposed edits were <strong>not</strong> written to the .docx. Review the proposed
            wording below before sending; reapply an edit manually only if it is safe.
          </div>
          {items(withheld)}
        </div>
      )}
      {deferred.length > 0 && (
        <div className="banner banner-warning" role="alert" style={{ display: "block" }}>
          <div style={{ fontWeight: 700, marginBottom: "0.35rem" }}>
            {deferred.length} edit{deferred.length === 1 ? "" : "s"} deferred by the large-document
            edit budget
          </div>
          <div style={{ marginBottom: "0.35rem" }}>
            These proposed edits were <strong>not</strong> written to this markup round. They remain
            in the review audit record for a later pass.
          </div>
          {items(deferred)}
        </div>
      )}
    </div>
  );
}
