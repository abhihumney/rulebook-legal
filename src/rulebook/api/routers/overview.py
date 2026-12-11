"""Overview, health, and budget routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import (
    APIRouter,
)

from rulebook import __version__
from rulebook.api.context import ApiContext
from rulebook.api.helpers import (
    AddBudgetRequest,
    _budget_snapshot,
    _load_or_default_playbook,
)
from rulebook.drive.sync import (
    add_today_budget_bonus,
)

# Log records keep the pre-split logger name: log tooling and the
# WC-35 rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")


def build_overview_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/healthz")
    def healthz() -> dict[str, str]:
        """Liveness only (WC-34): no playbook, database, or disk access.

        Cheap enough for the Compose healthcheck to poll every few
        seconds, and exempt from the shared API key because the
        response carries no data (see ``_require_api_key``).
        """
        return {"status": "ok", "version": __version__}

    @router.get("/api/overview")
    def get_overview() -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        with ctx.open_db() as db:
            templates = db.list_templates()
            manifests = db.list_manifests()
            all_prs = db.list_prs()
            budget = _budget_snapshot(db, ctx.cfg)
            last_sync = db.get_sync_meta("last_sync_at", "")
            drive_inbox = db.list_drive_items(folder_role="inbox")
            profile = db.get_company_profile()
            onboarding_docs = db.list_onboarding_docs()
        return {
            "playbook": {
                "name": playbook.name,
                "version": playbook.version,
                "our_role": playbook.our_role,
                "updated_at": playbook.updated_at,
                "rule_count": len(playbook.rules),
                "locked_count": sum(1 for r in playbook.rules if r.lock_state == "locked"),
                "playbook_path": str(ctx.pb_path),
            },
            "onboarding": {
                "completed": bool(profile.onboarding_completed) if profile else False,
                "tier": profile.onboarding_tier if profile else "none",
                "company_legal_name": profile.company_legal_name if profile else "",
                "legal_notice_email": profile.legal_notice_email if profile else "",
                "uploaded_docs_count": len(onboarding_docs),
            },
            "templates_count": len(templates),
            "reviews_count": len(manifests),
            "prs": {
                "total": len(all_prs),
                "pending": sum(1 for p in all_prs if p.status == "pending"),
                "auto_accepted": sum(1 for p in all_prs if p.status == "auto_accepted"),
                "approved": sum(1 for p in all_prs if p.status == "approved"),
                "dismissed": sum(1 for p in all_prs if p.status == "dismissed"),
            },
            "budget": budget,
            "drive": {
                "last_sync_at": last_sync,
                "inbox_items": len(drive_inbox),
            },
            "llm": {
                "provider": ctx.cfg.provider,
                "model": ctx.cfg.model,
                "triage_model": ctx.cfg.triage_model,
            },
        }

    @router.post("/api/budget/add")
    def post_add_budget(payload: AddBudgetRequest) -> dict[str, Any]:
        with ctx.open_db() as db:
            add_today_budget_bonus(db, payload.add_usd)
            budget = _budget_snapshot(db, ctx.cfg)
        return {"added_usd": payload.add_usd, "budget": budget}

    return router
