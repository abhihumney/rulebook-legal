"""Playbook PR inbox routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
)
from fastapi.responses import JSONResponse

from rulebook.api.context import ApiContext
from rulebook.api.helpers import (
    ApprovePRRequest,
    ConsolidatePRsRequest,
    DismissPRRequest,
    OptionalLiteral,
    RevertPRRequest,
    _budget_snapshot,
    _load_or_default_playbook,
)
from rulebook.budget import (
    estimate_cost_with_settings,
    model_pricing_known,
    release_reservation,
    reserve_budget,
    settle_reservation,
    usage_cost_usd,
)
from rulebook.llm.client import usage_delta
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


def build_prs_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/prs")
    def list_prs(
        status: OptionalLiteral | str | None = Query(None),
        rule_id: str | None = Query(None),
    ) -> list[dict[str, Any]]:
        with ctx.open_db() as db:
            if db.get_sync_meta("prs_semantic_migrated_v1") != "1":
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
            prs = db.list_prs(
                status=status if status else None,
                rule_id=rule_id if rule_id else None,
            )
        return [p.model_dump(mode="json") for p in prs]

    @router.post("/api/prs/consolidate")
    def post_consolidate_prs(payload: ConsolidatePRsRequest | None = None) -> Any:
        use_llm = bool(payload and payload.use_llm)
        reservation_id: str | None = None
        llm = None
        if use_llm:
            if not model_pricing_known(ctx.cfg.provider, ctx.cfg.model, ctx.cfg):
                return JSONResponse(
                    status_code=402,
                    content={
                        "detail": (
                            "Cannot enforce the daily budget for LLM PR consolidation: pricing "
                            f"is unknown for model '{ctx.cfg.model}'. Configure "
                            "RULEBOOK_UNKNOWN_MODEL_INPUT_COST_PER_1M_USD and "
                            "RULEBOOK_UNKNOWN_MODEL_OUTPUT_COST_PER_1M_USD (or choose a priced model)."
                        ),
                        "pricing_unknown": True,
                    },
                )
            with ctx.open_db() as db:
                pending_count = len(db.list_prs(status="pending"))
            if pending_count > 0:
                estimate, source = estimate_cost_with_settings(
                    ctx.cfg.provider,
                    ctx.cfg.model,
                    max(1, pending_count) * 3400,
                    max(1, pending_count) * 1200,
                    ctx.cfg,
                )
                if source == "unknown":
                    return JSONResponse(
                        status_code=402,
                        content={
                            "detail": (
                                "Cannot enforce the daily budget for LLM PR consolidation: "
                                f"pricing is unknown for model '{ctx.cfg.model}'."
                            ),
                            "pricing_unknown": True,
                        },
                    )
                with ctx.open_db() as db:
                    reservation_id = reserve_budget(
                        db,
                        estimate_usd=estimate,
                        base_cap=ctx.cfg.drive_max_spend_usd,
                        kind="pr_consolidation",
                    )
                    if reservation_id is None:
                        budget = _budget_snapshot(db, ctx.cfg)
                        return JSONResponse(
                            status_code=402,
                            content={
                                "detail": (
                                    "Daily budget reached before LLM PR consolidation "
                                    f"(${budget['today_spend_usd']:.4f} / "
                                    f"${budget['daily_budget_usd']:.2f}). Add daily budget "
                                    "or consolidate without the LLM tie-breaker."
                                ),
                                "budget_exceeded": True,
                                "budget": budget,
                            },
                        )
            try:
                llm = ctx.make_llm()
            except Exception as exc:
                if reservation_id is not None:
                    with ctx.open_db() as db:
                        release_reservation(db, reservation_id)
                raise HTTPException(
                    status_code=400, detail=f"LLM client configuration error: {exc}"
                ) from exc

        try:
            with ctx.open_db() as db:
                get_usage = getattr(llm, "get_usage", None)
                usage_before = get_usage() if callable(get_usage) else None
                with ctx.playbook_write():
                    playbook = _load_or_default_playbook(ctx.pb_path)
                    res = consolidate_prs(
                        db,
                        playbook,
                        playbook_path=ctx.pb_path if ctx.pb_path.exists() else None,
                        auto_accept_threshold=ctx.cfg.pr_auto_accept_threshold,
                        llm_client=llm,
                    )
                if reservation_id is not None:
                    usage_after = get_usage() if callable(get_usage) else None
                    delta = usage_delta(usage_before, usage_after)
                    settle_reservation(db, reservation_id, usage_cost_usd(delta, ctx.cfg))
                db.set_sync_meta("prs_semantic_migrated_v1", "1")
            return res
        except Exception:
            if reservation_id is not None:
                with ctx.open_db() as db:
                    release_reservation(db, reservation_id)
            raise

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
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except KeyError as exc:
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
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ValueError as exc:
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
