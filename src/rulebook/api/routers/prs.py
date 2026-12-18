"""Playbook PR inbox routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
)

from rulebook.api.context import ApiContext
from rulebook.api.errors import detail_with_code, friendly_error
from rulebook.api.helpers import (
    ApprovePRRequest,
    ConsolidatePRsRequest,
    DismissPRRequest,
    OptionalLiteral,
    RevertPRRequest,
    _load_or_default_playbook,
)
from rulebook.llm.client import HTTPXLLMClient
from rulebook.playbook.pr_engine import (
    LockedRuleError,
    apply_playbook_pr,
    revert_playbook_pr,
)
from rulebook.playbook.store import save_playbook
from rulebook.review.feedback import (
    consolidate_prs,
)

# Log records keep the pre-split logger name: log tooling and the
# WC-35 rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")


def migrate_legacy_prs(ctx: ApiContext) -> None:
    """Consolidate legacy pending Playbook PRs once at application startup (P1-1).

    Checks the ``prs_semantic_migrated_v1`` sync meta flag. When the flag is
    not set and pending PRs from the pre-semantic schema exist (missing theme
    or a legacy "surgical exemplar" summary), runs ``consolidate_prs`` under
    the Playbook write lock and records the flag. ``GET /api/prs`` stays a
    pure read and never performs this migration.
    """
    with ctx.open_db() as db:
        if db.get_sync_meta("prs_semantic_migrated_v1") == "1":
            return
        pending = db.list_prs(status="pending")
        has_legacy = any(
            (not p.theme) or ("surgical exemplar" in p.summary.lower()) for p in pending
        )
        if has_legacy:
            with ctx.playbook_write():
                playbook = _load_or_default_playbook(ctx.pb_path)
                consolidate_prs(
                    db,
                    playbook,
                    playbook_path=ctx.pb_path if ctx.pb_path.exists() else None,
                    auto_accept_threshold=ctx.cfg.pr_auto_accept_threshold,
                )
        db.set_sync_meta("prs_semantic_migrated_v1", "1")


def build_prs_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/prs")
    def list_prs(
        status: OptionalLiteral | str | None = Query(None),
        rule_id: str | None = Query(None),
    ) -> list[dict[str, Any]]:
        with ctx.open_db() as db:
            prs = db.list_prs(
                status=status if status else None,
                rule_id=rule_id if rule_id else None,
            )
        return [p.model_dump(mode="json") for p in prs]

    @router.post("/api/prs/consolidate")
    def post_consolidate_prs(payload: ConsolidatePRsRequest | None = None) -> dict[str, Any]:
        use_llm = bool(payload and payload.use_llm)
        try:
            llm = ctx.make_llm() if use_llm else None
            if isinstance(llm, HTTPXLLMClient):
                llm.ensure_configured()
        except Exception as exc:
            message, code = friendly_error(
                exc,
                fallback=(
                    "Could not configure the model provider. Check the server LLM settings, "
                    "then try again."
                ),
                fallback_code="llm_config_error",
            )
            logger.warning(
                "PR consolidation LLM configuration failed",
                extra={
                    "event": "pr_consolidation_llm_config_failed",
                    "error_type": type(exc).__name__,
                    "error_code": code,
                },
            )
            raise HTTPException(status_code=400, detail=detail_with_code(message, code)) from exc
        try:
            with ctx.open_db() as db:
                with ctx.playbook_write():
                    playbook = _load_or_default_playbook(ctx.pb_path)
                    res = consolidate_prs(
                        db,
                        playbook,
                        playbook_path=ctx.pb_path if ctx.pb_path.exists() else None,
                        auto_accept_threshold=ctx.cfg.pr_auto_accept_threshold,
                        llm_client=llm,
                    )
                db.set_sync_meta("prs_semantic_migrated_v1", "1")
        except Exception as exc:
            message, code = friendly_error(
                exc,
                fallback=(
                    "Could not consolidate Playbook updates. Check the server logs for the "
                    "error code, then try again."
                ),
                fallback_code="pr_consolidation_failed",
            )
            status_code = 400 if code == "llm_not_configured" else 500
            logger.warning(
                "PR consolidation failed",
                extra={
                    "event": "pr_consolidation_failed",
                    "error_type": type(exc).__name__,
                    "error_code": code,
                },
            )
            raise HTTPException(
                status_code=status_code, detail=detail_with_code(message, code)
            ) from exc
        return res

    @router.post("/api/prs/{pr_id}/approve")
    def approve_pr(pr_id: str, payload: ApprovePRRequest) -> dict[str, Any]:
        with ctx.open_db() as db, ctx.playbook_write():
            playbook = _load_or_default_playbook(ctx.pb_path)
            pr = db.get_pr(pr_id)
            if pr is None:
                raise HTTPException(status_code=404, detail=f"Playbook PR not found: {pr_id}")
            if payload.edited_patch is not None:
                pr.proposed_patch = payload.edited_patch
            try:
                updated_pb = apply_playbook_pr(playbook, pr, force=payload.force)
            except LockedRuleError as exc:
                # Controlled domain message (rule and PR ids only, no raw
                # provider or exception text), safe to show as a 409.
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except KeyError as exc:
                # Controlled lookup message naming the missing rule id only.
                raise HTTPException(status_code=404, detail=str(exc)) from exc

            save_playbook(updated_pb, ctx.pb_path)
            db.save_pr(pr)
            db.index_playbook_precedents(updated_pb)
            return {
                "pr": pr.model_dump(mode="json"),
                "playbook_updated_at": updated_pb.updated_at,
                "rule_count": len(updated_pb.rules),
            }

    @router.post("/api/prs/{pr_id}/revert")
    def revert_pr(pr_id: str, payload: RevertPRRequest | None = None) -> dict[str, Any]:
        force = bool(payload and payload.force)
        with ctx.open_db() as db, ctx.playbook_write():
            playbook = _load_or_default_playbook(ctx.pb_path)
            pr = db.get_pr(pr_id)
            if pr is None:
                raise HTTPException(status_code=404, detail=f"Playbook PR not found: {pr_id}")
            try:
                updated_pb = revert_playbook_pr(playbook, pr, force=force)
            except LockedRuleError as exc:
                # Controlled domain message (rule and PR ids only, no raw
                # provider or exception text), safe to show as a 409.
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ValueError as exc:
                # Controlled revert-state message naming the PR id only.
                raise HTTPException(status_code=409, detail=str(exc)) from exc

            save_playbook(updated_pb, ctx.pb_path)
            db.save_pr(pr)
            db.index_playbook_precedents(updated_pb)
            return {
                "pr": pr.model_dump(mode="json"),
                "playbook_updated_at": updated_pb.updated_at,
                "rule_count": len(updated_pb.rules),
            }

    @router.post("/api/prs/{pr_id}/dismiss")
    def dismiss_pr(pr_id: str, payload: DismissPRRequest) -> dict[str, Any]:
        with ctx.open_db() as db:
            pr = db.get_pr(pr_id)
            if pr is None:
                raise HTTPException(status_code=404, detail=f"Playbook PR not found: {pr_id}")
            pr.status = "dismissed"
            pr.dismiss_reason = payload.reason.strip() or "One-off deal concession"
            db.save_pr(pr)
            return {"pr": pr.model_dump(mode="json")}

    # ------------------------------------------------------------------
    # 5-Minute Customer Onboarding & Company Profile Endpoints
    # ------------------------------------------------------------------

    return router
