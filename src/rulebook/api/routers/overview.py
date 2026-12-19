"""Overview and health routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import (
    APIRouter,
)

from rulebook import __version__
from rulebook.api.context import ApiContext
from rulebook.api.helpers import _load_or_default_playbook
from rulebook.llm.settings_store import build_redacted_llm_settings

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
            last_sync = db.get_sync_meta("last_sync_at", "")
            drive_inbox = db.list_drive_items(folder_role="inbox")
            profile = db.get_company_profile()
            onboarding_docs = db.list_onboarding_docs()
        eff = ctx.effective_settings()
        llm_redacted = build_redacted_llm_settings(ctx.cfg, ctx.get_persisted_llm_settings())
        return {
            "playbook": {
                "name": playbook.name,
                "version": playbook.version,
                "our_role": playbook.our_role,
                "updated_at": playbook.updated_at,
                "rule_count": len(playbook.rules),
                "locked_count": sum(1 for r in playbook.rules if r.lock_state == "locked"),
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
            "drive": {
                "last_sync_at": last_sync,
                "inbox_items": len(drive_inbox),
            },
            "llm": {
                "provider": eff.provider,
                "model": eff.model,
                "triage_model": eff.triage_model,
                "configured": llm_redacted["configured"],
                "has_key": llm_redacted["has_key"],
                "openrouter_zdr": eff.openrouter_zdr,
                "reasoning_effort": eff.reasoning_effort,
            },
        }

    return router
