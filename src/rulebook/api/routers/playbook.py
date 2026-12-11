"""Playbook rule CRUD routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
)

from rulebook.api.context import ApiContext
from rulebook.api.helpers import (
    LockStateRequest,
    RuleUpdateRequest,
    _load_or_default_playbook,
    _utc_now,
)
from rulebook.models import (
    PlaybookRule,
)
from rulebook.playbook.store import save_playbook

# Log records keep the pre-split logger name: log tooling and the
# WC-35 rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")


def build_playbook_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/playbook")
    def get_playbook() -> dict[str, Any]:
        return _load_or_default_playbook(ctx.pb_path).model_dump(mode="json")

    @router.post("/api/playbook/rules")
    def create_playbook_rule(rule: PlaybookRule) -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        if any(r.clause_id == rule.clause_id for r in playbook.rules):
            raise HTTPException(
                status_code=409, detail=f"Rule '{rule.clause_id}' already exists in playbook."
            )
        playbook.rules.append(rule)
        playbook.updated_at = _utc_now()
        save_playbook(playbook, ctx.pb_path)
        with ctx.open_db() as db:
            db.index_playbook_precedents(playbook)
        return playbook.model_dump(mode="json")

    @router.put("/api/playbook/rules/{clause_id}")
    def update_playbook_rule(
        clause_id: str,
        payload: RuleUpdateRequest,
        force: bool = Query(False),
    ) -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        idx = next((i for i, r in enumerate(playbook.rules) if r.clause_id == clause_id), None)
        if idx is None:
            raise HTTPException(status_code=404, detail=f"Rule not found: {clause_id}")

        existing = playbook.rules[idx]
        effective_force = force or payload.force
        if existing.lock_state == "locked" and not effective_force:
            raise HTTPException(
                status_code=409,
                detail=f"Rule '{clause_id}' is locked. Unlock it first or pass force=true.",
            )

        updated_rule = PlaybookRule(
            clause_id=clause_id,
            title=payload.title,
            our_role=payload.our_role,
            lock_state=payload.lock_state,
            favorable_direction=payload.favorable_direction,
            preferred_position=payload.preferred_position,
            standard_language=payload.standard_language,
            acceptable_range=payload.acceptable_range,
            walk_away_red_lines=[ln.strip() for ln in payload.walk_away_red_lines if ln.strip()],
            surgical_exemplars=payload.surgical_exemplars,
            precedents=existing.precedents,
            metadata=existing.metadata,
        )
        playbook.rules[idx] = updated_rule
        playbook.updated_at = _utc_now()
        save_playbook(playbook, ctx.pb_path)
        with ctx.open_db() as db:
            db.index_playbook_precedents(playbook)
        return updated_rule.model_dump(mode="json")

    @router.patch("/api/playbook/rules/{clause_id}/lock")
    def patch_rule_lock(clause_id: str, payload: LockStateRequest) -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        rule = next((r for r in playbook.rules if r.clause_id == clause_id), None)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"Rule not found: {clause_id}")
        rule.lock_state = payload.lock_state
        playbook.updated_at = _utc_now()
        save_playbook(playbook, ctx.pb_path)
        return rule.model_dump(mode="json")

    @router.delete("/api/playbook/rules/{clause_id}")
    def delete_playbook_rule(clause_id: str, force: bool = Query(False)) -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        rule = next((r for r in playbook.rules if r.clause_id == clause_id), None)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"Rule not found: {clause_id}")
        if rule.lock_state == "locked" and not force:
            raise HTTPException(
                status_code=409,
                detail=f"Rule '{clause_id}' is locked. Unlock it first or pass force=true.",
            )
        playbook.rules = [r for r in playbook.rules if r.clause_id != clause_id]
        playbook.updated_at = _utc_now()
        save_playbook(playbook, ctx.pb_path)
        with ctx.open_db() as db:
            db.index_playbook_precedents(playbook)
        return {"deleted": clause_id, "rule_count": len(playbook.rules)}

    return router
