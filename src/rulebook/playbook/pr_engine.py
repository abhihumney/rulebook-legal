"""Apply and surgically revert Playbook PRs while enforcing lock_state and anti-poisoning guards."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rulebook.models import (
    FallbackBand,
    Playbook,
    PlaybookPR,
    PlaybookRule,
    SurgicalExemplar,
)
from rulebook.playbook.pr_similarity import are_semantically_similar
from rulebook.playbook.store import RulebookDB, save_playbook


class LockedRuleError(PermissionError):
    """Raised when attempting to mutate a locked PlaybookRule without force=True."""


def _pr_before_after(pr: PlaybookPR) -> tuple[str, str]:
    patch = pr.proposed_patch or {}
    before = str(patch.get("before_span") or "")
    after = str(
        patch.get("after_span")
        or patch.get("position")
        or patch.get("preferred_position")
        or patch.get("walk_away_red_line")
        or ""
    )
    return before, after


def apply_playbook_pr(
    playbook: Playbook,
    pr: PlaybookPR,
    *,
    force: bool = False,
    auto_accepted: bool = False,
) -> Playbook:
    """Apply an approved or auto-accepted PlaybookPR patch to an in-memory Playbook copy."""
    updated: Playbook = playbook.model_copy(deep=True)
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    rule = next((r for r in updated.rules if r.clause_id == pr.rule_id), None)
    patch = pr.proposed_patch or {}

    if pr.change_type == "add_new_rule" and rule is None:
        rule_payload = {k: v for k, v in patch.items() if k in PlaybookRule.model_fields}
        if "clause_id" not in rule_payload:
            rule_payload["clause_id"] = pr.rule_id
        if "title" not in rule_payload:
            rule_payload["title"] = pr.rule_id.replace("_", " ").title()
        if "preferred_position" not in rule_payload:
            rule_payload["preferred_position"] = str(
                patch.get("after_span") or patch.get("position") or pr.summary
            )
        new_rule = PlaybookRule.model_validate(rule_payload)
        new_rule.metadata.setdefault("history", []).append(
            {
                "pr_id": pr.pr_id,
                "change_type": pr.change_type,
                "applied_at": now,
                "auto_accepted": auto_accepted,
                "summary": pr.summary,
                "supporting_deals": pr.supporting_deals,
            }
        )
        updated.rules.append(new_rule)
        updated.updated_at = now
        pr.status = "auto_accepted" if auto_accepted else "approved"
        pr.auto_accepted = auto_accepted
        pr.applied_at = now
        pr.revert_meta = {
            "kind": "new_rule",
            "created_new_rule": True,
            "clause_id": new_rule.clause_id,
        }
        return updated

    if rule is None:
        raise KeyError(f"Rule '{pr.rule_id}' not found in playbook")

    if rule.lock_state == "locked" and not force:
        raise LockedRuleError(
            f"Rule '{rule.clause_id}' is locked; cannot apply PR '{pr.pr_id}' without force=True"
        )

    revert_meta: dict[str, Any] = {}
    if pr.change_type == "add_acceptable_fallback":
        band = FallbackBand(
            condition=str(patch.get("condition") or "any"),
            position=str(patch.get("position") or patch.get("after_span") or ""),
            max_limit=str(patch.get("max_limit") or ""),
        )
        rule.acceptable_range.append(band)
        revert_meta = {
            "kind": "fallback",
            "condition": band.condition,
            "position": band.position,
            "max_limit": band.max_limit,
        }
    elif pr.change_type == "add_surgical_exemplar":
        exemplar = SurgicalExemplar(
            before_span=str(patch.get("before_span") or ""),
            after_span=str(patch.get("after_span") or ""),
            diff_words=int(patch.get("diff_words") or 0),
            source_deal=str(patch.get("source_deal") or ""),
            notes=str(patch.get("notes") or ""),
        )
        rule.surgical_exemplars.append(exemplar)
        revert_meta = {
            "kind": "exemplar",
            "before_span": exemplar.before_span,
            "after_span": exemplar.after_span,
            "source_deal": exemplar.source_deal,
        }
    elif pr.change_type == "update_preferred":
        prev_pos = rule.preferred_position
        new_pos = str(patch.get("preferred_position") or patch.get("position") or prev_pos)
        rule.preferred_position = new_pos
        revert_meta = {
            "kind": "preferred",
            "previous_preferred_position": prev_pos,
            "applied_preferred_position": new_pos,
        }
    elif pr.change_type == "tighten_red_line":
        red_line = str(patch.get("walk_away_red_line", "")).strip()
        added = False
        if red_line and red_line not in rule.walk_away_red_lines:
            rule.walk_away_red_lines.append(red_line)
            added = True
        revert_meta = {
            "kind": "red_line",
            "walk_away_red_line": red_line,
            "added": added,
        }
    elif pr.change_type == "add_new_rule":
        prev_pos = rule.preferred_position
        if "preferred_position" in patch:
            rule.preferred_position = str(patch["preferred_position"])
        revert_meta = {
            "kind": "preferred",
            "previous_preferred_position": prev_pos,
            "applied_preferred_position": rule.preferred_position,
        }

    rule.metadata.setdefault("history", []).append(
        {
            "pr_id": pr.pr_id,
            "change_type": pr.change_type,
            "applied_at": now,
            "auto_accepted": auto_accepted,
            "summary": pr.summary,
            "supporting_deals": pr.supporting_deals,
        }
    )
    updated.updated_at = now
    pr.status = "auto_accepted" if auto_accepted else "approved"
    pr.auto_accepted = auto_accepted
    pr.applied_at = now
    pr.revert_meta = revert_meta
    return updated


def revert_playbook_pr(
    playbook: Playbook,
    pr: PlaybookPR,
    *,
    force: bool = False,
) -> Playbook:
    """Surgically revert an approved or auto-accepted PlaybookPR using content matching."""
    if pr.status not in {"auto_accepted", "approved"}:
        raise ValueError(f"PR '{pr.pr_id}' is '{pr.status}' and cannot be reverted.")

    updated: Playbook = playbook.model_copy(deep=True)
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = pr.revert_meta or {}
    patch = pr.proposed_patch or {}
    rule = next((r for r in updated.rules if r.clause_id == pr.rule_id), None)

    if meta.get("kind") == "new_rule" and meta.get("created_new_rule"):
        if rule is not None and rule.lock_state == "locked" and not force:
            raise LockedRuleError(
                f"Rule '{rule.clause_id}' is locked; cannot revert PR '{pr.pr_id}' without force=True"
            )
        updated.rules = [r for r in updated.rules if r.clause_id != pr.rule_id]
        updated.updated_at = now
        pr.status = "dismissed"
        pr.auto_accepted = False
        pr.dismiss_reason = "Reverted by counsel"
        return updated

    if rule is not None:
        if rule.lock_state == "locked" and not force:
            raise LockedRuleError(
                f"Rule '{rule.clause_id}' is locked; cannot revert PR '{pr.pr_id}' without force=True"
            )

        kind = str(meta.get("kind") or "")
        if not kind:
            if pr.change_type == "add_acceptable_fallback":
                kind = "fallback"
            elif pr.change_type == "add_surgical_exemplar":
                kind = "exemplar"
            elif pr.change_type == "tighten_red_line":
                kind = "red_line"
            elif pr.change_type == "update_preferred":
                kind = "preferred"

        if kind == "fallback":
            cond = str(meta.get("condition") or patch.get("condition") or "any")
            pos = str(
                meta.get("position") or patch.get("position") or patch.get("after_span") or ""
            )
            for idx in range(len(rule.acceptable_range) - 1, -1, -1):
                item = rule.acceptable_range[idx]
                if item.condition == cond and item.position == pos:
                    rule.acceptable_range.pop(idx)
                    break
        elif kind == "exemplar":
            b_span = str(meta.get("before_span") or patch.get("before_span") or "")
            a_span = str(meta.get("after_span") or patch.get("after_span") or "")
            for idx in range(len(rule.surgical_exemplars) - 1, -1, -1):
                exemplar_item = rule.surgical_exemplars[idx]
                if exemplar_item.before_span == b_span and exemplar_item.after_span == a_span:
                    rule.surgical_exemplars.pop(idx)
                    break
        elif kind == "red_line":
            rl = str(
                meta.get("walk_away_red_line") or patch.get("walk_away_red_line") or ""
            ).strip()
            if rl and meta.get("added", True):
                for idx in range(len(rule.walk_away_red_lines) - 1, -1, -1):
                    if rule.walk_away_red_lines[idx] == rl:
                        rule.walk_away_red_lines.pop(idx)
                        break
        elif kind == "preferred":
            applied_pos = str(meta.get("applied_preferred_position") or "")
            prev_pos = str(meta.get("previous_preferred_position") or "")
            if applied_pos and rule.preferred_position != applied_pos and not force:
                raise ValueError(
                    f"Rule '{rule.clause_id}' preferred position was manually edited after this update was applied."
                )
            if prev_pos:
                rule.preferred_position = prev_pos

        hist = rule.metadata.get("history")
        if isinstance(hist, list):
            rule.metadata["history"] = [
                h for h in hist if not (isinstance(h, dict) and h.get("pr_id") == pr.pr_id)
            ]

    updated.updated_at = now
    pr.status = "dismissed"
    pr.auto_accepted = False
    pr.dismiss_reason = "Reverted by counsel"
    return updated


def was_pattern_reverted(pr: PlaybookPR, db: RulebookDB) -> bool:
    """Return True if counsel previously reverted a semantically matching PR for this rule."""
    b_cur, a_cur = _pr_before_after(pr)
    for old in db.list_dismissed_prs(pr.rule_id):
        if not old.dismiss_reason.lower().startswith("reverted"):
            continue
        if old.change_type != pr.change_type:
            continue
        b_old, a_old = _pr_before_after(old)
        if are_semantically_similar(
            b_old,
            a_old,
            b_cur,
            a_cur,
            theme_a=old.theme,
            theme_b=pr.theme,
            rule_id=pr.rule_id,
        ):
            return True
    return False


def maybe_auto_accept_prs(
    playbook: Playbook,
    prs: list[PlaybookPR],
    db: RulebookDB,
    *,
    playbook_path: Path | None = None,
    threshold: int = 3,
) -> tuple[Playbook, list[PlaybookPR]]:
    """Auto-accept pending PRs seen >= threshold times across distinct deals (skipping locked/reverted)."""
    updated: Playbook = playbook.model_copy(deep=True)
    auto_accepted: list[PlaybookPR] = []

    for pr in prs:
        if pr.status != "pending":
            continue
        distinct_deals = {d.strip().lower() for d in pr.supporting_deals if d.strip()}
        if len(distinct_deals) < threshold or pr.evidence_count < threshold:
            continue

        rule = next((r for r in updated.rules if r.clause_id == pr.rule_id), None)
        if rule is not None and rule.lock_state == "locked":
            continue
        if was_pattern_reverted(pr, db):
            continue

        updated = apply_playbook_pr(updated, pr, auto_accepted=True)
        db.save_pr(pr)
        auto_accepted.append(pr)

    if auto_accepted:
        if playbook_path is not None:
            save_playbook(updated, playbook_path)
        db.index_playbook_precedents(updated)

    return updated, auto_accepted
