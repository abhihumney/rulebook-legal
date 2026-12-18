"""FastAPI application assembly for the Rulebook Legal Team Web UI.

WC-42 split: request models, upload guards, and serializers live in
``rulebook.api.helpers``; per-app state (database factory, LLM factories,
job registry, write lock, rate limiters) lives in ``ApiContext``
(``rulebook.api.context``); and the endpoints are grouped per resource in
``rulebook.api.routers``. This module keeps ``create_app`` and the
app-level API-key dependency, and re-exports the helper names existing
imports use.
"""

from __future__ import annotations

import logging
import os
import secrets
from collections.abc import Callable
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from rulebook import __version__
from rulebook.api.context import ApiContext
from rulebook.api.helpers import (
    SlidingWindowRateLimiter as SlidingWindowRateLimiter,
)
from rulebook.api.helpers import (
    _read_upload_capped as _read_upload_capped,
)
from rulebook.api.helpers import (
    _serialize_review_summary as _serialize_review_summary,
)
from rulebook.api.helpers import (
    _stream_upload_capped as _stream_upload_capped,
)
from rulebook.api.routers.onboarding import build_onboarding_router
from rulebook.api.routers.overview import build_overview_router
from rulebook.api.routers.playbook import build_playbook_router
from rulebook.api.routers.prs import build_prs_router, migrate_legacy_prs
from rulebook.api.routers.reviews import build_reviews_router
from rulebook.api.routers.templates import build_templates_router
from rulebook.config import RulebookSettings
from rulebook.llm.client import LLMClient
from rulebook.logging_config import configure_logging

logger = logging.getLogger("rulebook.api.server")


def create_app(
    *,
    playbook_path: str | Path = "playbook.yaml",
    db_path: str | Path = "runs/rulebook.db",
    uploads_dir: str | Path = "runs/web_uploads",
    settings: RulebookSettings | None = None,
    llm_factory: Callable[[], LLMClient] | None = None,
    triage_llm_factory: Callable[[], LLMClient | None] | None = None,
) -> FastAPI:
    """Create the FastAPI application backing the Rulebook Legal Team Web UI."""
    pb_path = Path(playbook_path)
    sqlite_path = Path(db_path)
    uploads_root = Path(uploads_dir)
    uploads_root.mkdir(parents=True, exist_ok=True)
    cfg = settings or RulebookSettings()
    # Structured JSON logging (WC-34): one handler on the root logger,
    # run/job IDs bound per request thread in the route groups.
    # Idempotent across create_app calls (for example in tests).
    configure_logging(cfg.log_level)

    def _require_api_key(request: Request) -> None:
        """Enforce the optional shared API key (WC-33) as a FastAPI dependency.

        No-op when ``RULEBOOK_API_KEY`` is unset or blank, preserving the
        local UX. When configured, requests must present the key as
        ``X-API-Key`` or ``Authorization: Bearer <key>``; anything else gets
        a plain-English 401. The comparison is constant-time and neither
        the configured nor a supplied key is ever logged or echoed.
        """
        # Liveness probes carry no credentials and expose no data
        # (WC-34), so /healthz is exempt: the Compose healthcheck must
        # pass while a key is configured (WC-53 wires the shipped stack).
        if request.url.path == "/healthz":
            return
        expected = cfg.api_key.get_secret_value().strip()
        if not expected:
            return
        supplied = request.headers.get("x-api-key", "").strip()
        if not supplied:
            authorization = request.headers.get("authorization", "").strip()
            if authorization.lower().startswith("bearer "):
                supplied = authorization[7:].strip()
        if not supplied or not secrets.compare_digest(supplied, expected):
            raise HTTPException(
                status_code=401,
                detail=(
                    "A valid Rulebook API key is required. Send it as the "
                    "X-API-Key header (or Authorization: Bearer) because "
                    "RULEBOOK_API_KEY is configured on this server."
                ),
                headers={"WWW-Authenticate": "Bearer"},
            )

    api = FastAPI(
        title="Rulebook Legal API",
        version=__version__,
        description="Privacy-first B2B legal contract redlining & Living Playbook API.",
        dependencies=[Depends(_require_api_key)],
    )

    # Rate limits for expensive endpoints (WC-35): one sliding-window
    # limiter per category, keyed by client address as seen by the API
    # process (see ApiContext.enforce_rate_limit in context.py). The
    # review limiter covers both review entry points and the onboarding
    # limiter both onboarding entry points, because the route groups
    # share this context. Cheap reads, /healthz, and the Drive watch
    # loop are not limited here. These limiters bound request bursts;
    # there is no in-app daily spend cap, so set a spend limit on your
    # provider key.
    ctx = ApiContext(
        pb_path=pb_path,
        sqlite_path=sqlite_path,
        uploads_root=uploads_root,
        cfg=cfg,
        llm_factory=llm_factory,
        triage_llm_factory=triage_llm_factory,
        review_rate_limiter=SlidingWindowRateLimiter(
            cfg.rate_limit_reviews, cfg.rate_limit_window_seconds
        ),
        onboarding_rate_limiter=SlidingWindowRateLimiter(
            cfg.rate_limit_onboarding, cfg.rate_limit_window_seconds
        ),
    )

    # Legacy PR backlog consolidation runs once at startup instead of on
    # GET /api/prs, which stays a pure read (P1-1). A migration failure must
    # never prevent the server from starting; logs carry error_type only.
    try:
        migrate_legacy_prs(ctx)
    except Exception as exc:  # noqa: BLE001 - startup must survive migration failures
        logger.warning(
            "Legacy Playbook PR migration failed",
            extra={
                "event": "prs_legacy_migration_failed",
                "error_type": type(exc).__name__,
            },
        )

    env_origins = [
        o.strip() for o in os.environ.get("RULEBOOK_WEB_ORIGINS", "").split(",") if o.strip()
    ]
    allowed_origins = list(
        dict.fromkeys(
            [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "https://localhost:3443",
                "https://127.0.0.1:3443",
                *env_origins,
            ]
        )
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api.include_router(build_overview_router(ctx))
    api.include_router(build_reviews_router(ctx))
    api.include_router(build_playbook_router(ctx))
    api.include_router(build_templates_router(ctx))
    api.include_router(build_prs_router(ctx))
    api.include_router(build_onboarding_router(ctx))

    return api
