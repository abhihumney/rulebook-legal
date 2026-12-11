"""FastAPI backend for the Rulebook Legal Team Web UI."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from rulebook import __version__
from rulebook.config import RulebookSettings
from rulebook.corpus.onboarding import (
    determine_onboarding_tier,
    guess_doc_kind,
    ingest_onboarding_documents,
)
from rulebook.corpus.templates import (
    build_template_profile,
    detect_silent_template_edits,
    enrich_playbook_with_template,
    match_document_to_templates,
)
from rulebook.drive.sync import (
    add_today_budget_bonus,
    add_today_spend,
    get_effective_daily_budget,
    get_today_budget_bonus,
    get_today_spend,
    parse_deal_value_from_filename,
)
from rulebook.llm.client import (
    LLMClient,
    create_llm_client,
    create_triage_llm_client,
    estimate_cost_usd,
)
from rulebook.logging_config import bind_correlation, configure_logging
from rulebook.models import (
    CompanyProfile,
    FallbackBand,
    Playbook,
    PlaybookRule,
    ReviewManifest,
    SurgicalExemplar,
)
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.sanitizer import sanitize_docx
from rulebook.playbook.baseline import apply_profile_to_playbook
from rulebook.playbook.pr_engine import (
    LockedRuleError,
    apply_playbook_pr,
    maybe_auto_accept_prs,
    revert_playbook_pr,
)
from rulebook.playbook.store import RulebookDB, load_playbook, save_playbook
from rulebook.review.feedback import (
    analyze_feedback,
    analyze_inline_feedback,
    consolidate_prs,
)
from rulebook.review.redline_agent import (
    TOC_LINE_RE,
    _match_rule_for_paragraph,
    precedent_source_url,
    review_document,
)

_URL_RE = re.compile(r"https?://[^\s<>)\]]+")

logger = logging.getLogger(__name__)


class AddBudgetRequest(BaseModel):
    add_usd: float = Field(..., gt=0.0, le=500.0)


class LockStateRequest(BaseModel):
    lock_state: Literal["draft", "approved", "locked"]


class RuleUpdateRequest(BaseModel):
    clause_id: str | None = None
    title: str
    our_role: Literal["vendor", "customer"] = "vendor"
    lock_state: Literal["draft", "approved", "locked"] = "approved"
    favorable_direction: str = ""
    preferred_position: str
    standard_language: str = ""
    acceptable_range: list[FallbackBand] = Field(default_factory=list)
    walk_away_red_lines: list[str] = Field(default_factory=list)
    surgical_exemplars: list[SurgicalExemplar] = Field(default_factory=list)
    force: bool = False


class ApprovePRRequest(BaseModel):
    force: bool = False
    edited_patch: dict[str, Any] | None = None


class DismissPRRequest(BaseModel):
    reason: str = "One-off deal concession"


class RevertPRRequest(BaseModel):
    force: bool = False


class ConsolidatePRsRequest(BaseModel):
    use_llm: bool = False


class WordClauseFeedback(BaseModel):
    paragraph_index: int
    clause_id: str = ""
    action: Literal["modified", "rejected"] = "modified"
    target_span: str = ""
    ai_replacement_span: str = ""
    lawyer_replacement_span: str = ""


class WordInlineFeedbackRequest(BaseModel):
    deal_name: str = ""
    edits: list[WordClauseFeedback] = Field(default_factory=list)


class ProfileUpdateRequest(CompanyProfile):
    apply_to_playbook: bool = True
    playbook_mode: Literal["merge", "replace"] = "merge"


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_filename(raw_name: str | None, default_name: str = "agreement.docx") -> str:
    name = Path(raw_name or default_name).name.strip()
    return name or default_name


_UPLOAD_CHUNK_BYTES = 1024 * 1024


def _upload_limit_detail(filename: str, max_bytes: int) -> str:
    mib = max_bytes / (1024 * 1024)
    limit = f"{mib:g} MB" if mib == int(mib) else f"{max_bytes} bytes"
    return (
        f"File '{filename}' is too large. "
        f"The maximum allowed upload size is {limit}. Please upload a smaller file."
    )


async def _read_upload_capped(file: UploadFile, filename: str, max_bytes: int) -> bytes:
    """Read an upload in chunks, aborting with HTTP 413 past ``max_bytes`` (WC-16)."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail=_upload_limit_detail(filename, max_bytes))
        chunks.append(chunk)
    return b"".join(chunks)


async def _stream_upload_capped(file: UploadFile, dest: Path, filename: str, max_bytes: int) -> int:
    """Stream an upload to ``dest`` in chunks, aborting with HTTP 413 past ``max_bytes`` (WC-16).

    The partial destination file is removed on rejection so oversized uploads
    never leave files behind in the uploads folder.
    """
    total = 0
    try:
        with dest.open("wb") as fh:
            while True:
                chunk = await file.read(_UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        status_code=413, detail=_upload_limit_detail(filename, max_bytes)
                    )
                fh.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    return total


class SlidingWindowRateLimiter:
    """Thread-safe in-process sliding-window limiter (WC-35).

    Each key (a client address as seen by the API) may record at most
    ``limit`` hits inside ``window_seconds``. ``check`` records the hit
    and returns ``None`` when allowed, or the seconds until the oldest
    hit in the window expires when rejected; rejected hits are not
    recorded, so retrying early never extends the wait. A limit of 0
    disables the limiter. State lives in this process only, matching
    the single-instance design (one API process per database).
    """

    def __init__(
        self,
        limit: int,
        window_seconds: int,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = float(window_seconds)
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> float | None:
        if self._limit <= 0:
            return None
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            cutoff = now - self._window
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self._limit:
                return max(1.0, hits[0] + self._window - now)
            hits.append(now)
            return None


def _client_id(request: Request) -> str:
    """Rate-limit identity: the client address as seen by this API process.

    ``X-Forwarded-For`` is deliberately not trusted: no trusted-proxy
    chain is configured, so a caller could rotate that header to dodge
    the limit. Behind the shipped Next.js rewrite proxy (or a reverse
    proxy) every browser client therefore shares the proxy's bucket,
    which makes the limit deployment-wide there; direct API clients on
    a private network are limited per address.
    """
    return request.client.host if request.client is not None else "unknown"


def _format_wait(retry_after_seconds: float) -> str:
    seconds = max(1, math.ceil(retry_after_seconds))
    if seconds < 60:
        return f"{seconds} second" if seconds == 1 else f"{seconds} seconds"
    minutes = math.ceil(seconds / 60)
    return f"{minutes} minute" if minutes == 1 else f"{minutes} minutes"


def _parse_optional_float(raw: str | None) -> float | None:
    if raw is None or not str(raw).strip():
        return None
    clean = str(raw).strip().replace(",", "").lstrip("$")
    try:
        val = float(clean)
        return val if val >= 0 else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid numeric value: {raw}") from exc


def _parse_optional_int(raw: str | None) -> int | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        val = int(str(raw).strip())
        return val if val > 0 else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid integer value: {raw}") from exc


def _parse_bool(raw: str | bool | None) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return False
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _load_or_default_playbook(playbook_path: Path) -> Playbook:
    if playbook_path.exists():
        return load_playbook(playbook_path)
    return Playbook(
        name="Rulebook Living Playbook",
        our_role="vendor",
        updated_at=_utc_now(),
        rules=[],
    )


def _budget_snapshot(db: RulebookDB, settings: RulebookSettings) -> dict[str, Any]:
    base_cap = float(settings.drive_max_spend_usd)
    bonus = get_today_budget_bonus(db)
    effective_cap = get_effective_daily_budget(db, base_cap)
    today_spend = get_today_spend(db)
    exceeded = effective_cap > 0 and today_spend >= effective_cap
    remaining = max(0.0, round(effective_cap - today_spend, 6)) if effective_cap > 0 else None
    return {
        "today_spend_usd": round(today_spend, 6),
        "base_daily_budget_usd": round(base_cap, 4),
        "bonus_usd": round(bonus, 4),
        "daily_budget_usd": round(effective_cap, 4),
        "remaining_usd": remaining,
        "exceeded": exceeded,
        "unlimited": effective_cap <= 0,
    }


def _risk_counts(manifest: ReviewManifest) -> dict[str, int]:
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for rec in manifest.records:
        lvl = rec.edit.risk_level
        counts[lvl] = counts.get(lvl, 0) + 1
    return counts


_REVIEW_STEP_DEFS: tuple[tuple[str, str, int, int], ...] = (
    ("parse", "Read agreement & map parties", 0, 17),
    ("route", "Match playbook rules & route clauses", 18, 23),
    ("evaluate", "Analyze clauses & draft redlines", 24, 81),
    ("readability", "Verify Accept-All readability", 82, 90),
    ("consistency", "Cross-section & partner pre-send audit", 91, 94),
    ("finalize", "Prepare Track Changes & clean copy", 95, 100),
)


def _estimate_review_seconds(
    triage_calls: int,
    eval_calls: int,
    qa_calls: int,
    cross_calls: int,
    has_audit: bool,
) -> tuple[int, int]:
    parallel_eval_waves = max(1, (eval_calls + 3) // 4)
    min_sec = max(
        20,
        8
        + triage_calls * 5
        + parallel_eval_waves * 22
        + qa_calls * 10
        + cross_calls * 14
        + (18 if has_audit else 0),
    )
    max_sec = max(
        min_sec + 25,
        16
        + triage_calls * 10
        + parallel_eval_waves * 42
        + qa_calls * 20
        + cross_calls * 26
        + (32 if has_audit else 0),
    )
    return min_sec, max_sec


def _build_review_steps(
    pct: int,
    stage: str,
    *,
    completed: bool = False,
    failed: bool = False,
    live_edit_count: int = 0,
) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    clamped = max(0, min(100, int(pct)))
    for step_id, label, start_pct, end_pct in _REVIEW_STEP_DEFS:
        if completed or clamped > end_pct:
            status = "done"
        elif clamped >= start_pct:
            status = "failed" if failed else "active"
        else:
            status = "pending"

        detail = ""
        if status in {"active", "failed"} and stage:
            detail = stage
        elif step_id == "evaluate" and status == "done" and live_edit_count > 0:
            detail = f"{live_edit_count} redline(s) drafted"

        steps.append(
            {
                "id": step_id,
                "label": label,
                "status": status,
                "detail": detail,
            }
        )
    return steps


def _resolve_ready_path(manifest: ReviewManifest, db: RulebookDB, uploads_dir: Path) -> Path | None:
    meta_path = db.get_sync_meta(f"ready_docx:{manifest.run_id}")
    if meta_path:
        p = Path(meta_path)
        if p.exists():
            return p
    out_p = Path(manifest.output_docx)
    if out_p.exists():
        stem = Path(manifest.source_docx).stem
        _, customer_stem = parse_deal_value_from_filename(stem)
        candidates = [
            out_p.parent / f"{customer_stem}_Customer_Ready.docx",
            out_p.parent / f"{stem}_Customer_Ready.docx",
            uploads_dir / manifest.run_id / f"{customer_stem}_Customer_Ready.docx",
        ]
        for cand in candidates:
            if cand.exists():
                return cand
    return None


def _extract_precedent_links(
    refs: list[str], clause_id: str, playbook: Playbook
) -> list[dict[str, str]]:
    rule_precs = []
    for r in playbook.rules:
        if r.clause_id == clause_id:
            rule_precs = r.precedents
            break

    links: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for raw in refs:
        m = _URL_RE.search(raw)
        if m:
            url = m.group(0).rstrip(".,;:")
            label = raw[: m.start()].strip(" \u2014:-") or raw
            if url not in seen_urls:
                seen_urls.add(url)
                links.append({"label": label, "url": url})
        else:
            matched_url = ""
            for rp in rule_precs:
                if rp.deal_id and rp.deal_id.lower() in raw.lower():
                    url = precedent_source_url(rp.source_file) or ""
                    if url:
                        matched_url = url
                        break
            links.append({"label": raw, "url": matched_url})
    return links


def _serialize_review_summary(
    manifest: ReviewManifest, db: RulebookDB, uploads_dir: Path
) -> dict[str, Any]:
    ai_exists = Path(manifest.output_docx).exists()
    ready_path = _resolve_ready_path(manifest, db, uploads_dir)
    return {
        "run_id": manifest.run_id,
        "created_at": manifest.created_at,
        "source_name": Path(manifest.source_docx).name,
        "output_name": Path(manifest.output_docx).name,
        "our_role": manifest.our_role,
        "paper_type": manifest.paper_type,
        "deal_value": manifest.deal_value,
        "matched_template": manifest.matched_template,
        "template_similarity": manifest.template_similarity,
        "triage_matched_count": manifest.triage_matched_count,
        "review_status": manifest.review_status,
        "total_batches": manifest.total_batches,
        "completed_batches": manifest.completed_batches,
        "failed_batch_count": len(manifest.failed_batches),
        "failed_batches": [fb.model_dump(mode="json") for fb in manifest.failed_batches],
        "invariant_violation_count": len(manifest.invariant_violations),
        "invariant_violations": [
            iv.model_dump(mode="json") for iv in manifest.invariant_violations
        ],
        "edit_count": len(manifest.records),
        "untouched_favorable_count": len(manifest.untouched_favorable),
        "risk_counts": _risk_counts(manifest),
        "usage": manifest.usage.model_dump(mode="json"),
        "has_ai_docx": ai_exists,
        "has_ready_docx": ready_path is not None or ai_exists,
    }


def _serialize_review_detail(
    manifest: ReviewManifest,
    db: RulebookDB,
    uploads_dir: Path,
    playbook: Playbook,
) -> dict[str, Any]:
    summary = _serialize_review_summary(manifest, db, uploads_dir)
    records_out: list[dict[str, Any]] = []
    for rec in manifest.records:
        rec_dict = rec.model_dump(mode="json")
        rec_dict["resolved_precedents"] = _extract_precedent_links(
            rec.edit.precedent_refs, rec.edit.clause_id, playbook
        )
        records_out.append(rec_dict)
    summary["playbook_version"] = manifest.playbook_version
    summary["records"] = records_out
    summary["untouched_favorable"] = [
        u.model_dump(mode="json") for u in manifest.untouched_favorable
    ]
    return summary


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
    # run/job IDs bound per request thread below. Idempotent across
    # create_app calls (for example in tests).
    configure_logging(cfg.log_level)

    @contextmanager
    def _open_db() -> Iterator[RulebookDB]:
        db = RulebookDB(sqlite_path)
        try:
            yield db
        finally:
            db.close()

    def _make_llm() -> LLMClient:
        if llm_factory is not None:
            return llm_factory()
        return create_llm_client(cfg)

    def _make_triage_llm() -> LLMClient | None:
        if triage_llm_factory is not None:
            return triage_llm_factory()
        return create_triage_llm_client(cfg)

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
    jobs_lock = threading.Lock()
    playbook_lock = threading.Lock()
    jobs: dict[str, dict[str, Any]] = {}

    # Rate limits for expensive endpoints (WC-35): one sliding-window
    # limiter per category, keyed by client address (see _client_id).
    # The review limiter covers both review entry points (async start
    # and the sync upload) because they share _prepare_review_job; the
    # onboarding limiter covers both onboarding entry points (async
    # start and sync complete) through _stage_onboarding_files when
    # files are staged. Cheap reads, /healthz, and the Drive watch
    # loop (a CLI process with its own poll interval, per-cycle file
    # cap, and daily spend cap; there is no Drive HTTP trigger) are
    # not limited here. These limiters bound request bursts; the
    # daily spend budget checked in _prepare_review_job (and shared
    # with Drive sync) remains the spend guard.
    review_rate_limiter = SlidingWindowRateLimiter(
        cfg.rate_limit_reviews, cfg.rate_limit_window_seconds
    )
    onboarding_rate_limiter = SlidingWindowRateLimiter(
        cfg.rate_limit_onboarding, cfg.rate_limit_window_seconds
    )

    def _enforce_rate_limit(
        limiter: SlidingWindowRateLimiter,
        *,
        category: str,
        label: str,
        limit: int,
        client_id: str,
    ) -> None:
        retry_after = limiter.check(client_id)
        if retry_after is None:
            return
        retry_seconds = max(1, math.ceil(retry_after))
        # Counts and category only (WC-34): no client address, payload,
        # or filename reaches the logs.
        logger.warning(
            "rate limit exceeded",
            extra={
                "event": "rate_limit_exceeded",
                "category": category,
                "retry_after_seconds": retry_seconds,
            },
        )
        window = cfg.rate_limit_window_seconds
        window_label = (
            "hour" if window == 3600 else f"{window} second" if window == 1 else f"{window} seconds"
        )
        raise HTTPException(
            status_code=429,
            detail=(
                f"Too many {label} requests. Please wait about "
                f"{_format_wait(retry_after)} before trying again. "
                f"The limit is {limit} {label} request(s) per {window_label} "
                "from each client. This limit is separate from the daily "
                "spend budget, which also applies to reviews."
            ),
            headers={"Retry-After": str(retry_seconds)},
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

    @api.get("/healthz")
    def healthz() -> dict[str, str]:
        """Liveness only (WC-34): no playbook, database, or disk access.

        Cheap enough for the Compose healthcheck to poll every few
        seconds, and exempt from the shared API key because the
        response carries no data (see ``_require_api_key``).
        """
        return {"status": "ok", "version": __version__}

    @api.get("/api/overview")
    def get_overview() -> dict[str, Any]:
        playbook = _load_or_default_playbook(pb_path)
        with _open_db() as db:
            templates = db.list_templates()
            manifests = db.list_manifests()
            all_prs = db.list_prs()
            budget = _budget_snapshot(db, cfg)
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
                "playbook_path": str(pb_path),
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
                "provider": cfg.provider,
                "model": cfg.model,
                "triage_model": cfg.triage_model,
            },
        }

    @api.post("/api/budget/add")
    def post_add_budget(payload: AddBudgetRequest) -> dict[str, Any]:
        with _open_db() as db:
            add_today_budget_bonus(db, payload.add_usd)
            budget = _budget_snapshot(db, cfg)
        return {"added_usd": payload.add_usd, "budget": budget}

    @api.get("/api/reviews")
    def list_reviews() -> list[dict[str, Any]]:
        with _open_db() as db:
            manifests = db.list_manifests()
            return [_serialize_review_summary(m, db, uploads_root) for m in manifests]

    @api.get("/api/reviews/{run_id}")
    def get_review_detail(run_id: str) -> dict[str, Any]:
        playbook = _load_or_default_playbook(pb_path)
        with _open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")
            return _serialize_review_detail(manifest, db, uploads_root, playbook)

    @api.post("/api/reviews/estimate")
    async def estimate_review(
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
    ) -> dict[str, Any]:
        filename = _safe_filename(file.filename)
        if Path(filename).suffix.lower() != ".docx":
            raise HTTPException(
                status_code=400, detail="Only .docx files are supported for surgical redlining."
            )
        parsed_value = _parse_optional_float(deal_value)
        fname_value, customer_stem = parse_deal_value_from_filename(filename)
        resolved_value = parsed_value if parsed_value is not None else fname_value
        parsed_max_clauses = _parse_optional_int(max_clauses)

        playbook = _load_or_default_playbook(pb_path)
        raw_bytes = await _read_upload_capped(file, filename, cfg.max_upload_bytes)
        with tempfile.TemporaryDirectory() as td:
            tmp_docx = Path(td) / filename
            tmp_docx.write_bytes(raw_bytes)
            doc = parse_docx(tmp_docx)

        with _open_db() as db:
            templates = db.list_templates()
            budget = _budget_snapshot(db, cfg)

        matched_tpl, tpl_sim = match_document_to_templates(doc, templates)
        if paper_type == "auto":
            detected_paper = (
                "our_paper"
                if (matched_tpl is not None or len(doc.tracked_changes) > 0)
                else "customer_paper"
            )
        else:
            detected_paper = paper_type

        matched_clauses = 0
        unmatched_substantive = 0
        matched_by_topic: dict[str, int] = {}
        if detected_paper == "our_paper":
            marked = [
                p
                for p in doc.paragraphs
                if (p.tracked_changes or p.comments)
                and len((p.text_accepted or p.text_original).strip()) >= 25
                and not TOC_LINE_RE.search(p.text_accepted or p.text_original)
            ]
            if not marked and matched_tpl is not None:
                silent = detect_silent_template_edits(doc, matched_tpl)
                matched_clauses = len(silent)
            else:
                matched_clauses = len(marked)
        else:
            for p in doc.paragraphs:
                txt = p.text_accepted.strip()
                if len(txt) < 60 or TOC_LINE_RE.search(txt):
                    continue
                matched_rule = _match_rule_for_paragraph(
                    txt, p.heading, playbook, parent_heading=p.parent_heading
                )
                if matched_rule is not None:
                    matched_clauses += 1
                    matched_by_topic[matched_rule.clause_id] = (
                        matched_by_topic.get(matched_rule.clause_id, 0) + 1
                    )
                else:
                    unmatched_substantive += 1

        if matched_clauses == 0 and unmatched_substantive > 0:
            est_clauses = min(unmatched_substantive, 40)
        else:
            est_clauses = matched_clauses + min(unmatched_substantive, 25)
        if parsed_max_clauses is not None and parsed_max_clauses > 0:
            est_clauses = min(est_clauses, parsed_max_clauses)

        # Realistic pre-flight estimate: PartyRoleMap (1) + triage chunks + topic batches + Gate 5 Readability QA
        triage_calls = (
            (unmatched_substantive + 34) // 35
            if detected_paper == "customer_paper" and unmatched_substantive
            else 0
        )
        if detected_paper == "customer_paper":
            if parsed_max_clauses is not None and parsed_max_clauses > 0:
                eval_calls = min(
                    est_clauses,
                    max(1, len(matched_by_topic) if matched_by_topic else min(est_clauses, 6)),
                )
            else:
                topic_batches = sum((cnt + 7) // 8 for cnt in matched_by_topic.values())
                rescued_batches = (
                    (min(unmatched_substantive, 25) + 7) // 8 if unmatched_substantive > 0 else 0
                )
                eval_calls = max(1, topic_batches + rescued_batches)
        else:
            if parsed_max_clauses is not None and parsed_max_clauses > 0 and est_clauses <= 8:
                eval_calls = min(est_clauses, 6)
            else:
                eval_calls = max(1, (est_clauses + 7) // 8) if est_clauses > 0 else 1

        qa_calls = max(1, (max(1, est_clauses // 3) + 14) // 15) if est_clauses > 0 else 0
        cross_calls = 1 if est_clauses >= 2 else 0
        est_calls = 1 + triage_calls + eval_calls + qa_calls + cross_calls
        est_prompt_tokens = est_calls * 3400
        est_completion_tokens = est_calls * 1200
        est_cost, cost_source = estimate_cost_usd(
            cfg.provider, cfg.model, est_prompt_tokens, est_completion_tokens
        )
        if cost_source == "unknown" and est_cost == 0.0:
            # Conservative fallback estimate when model is not in pricing table
            est_cost = round(est_calls * 0.015, 4)

        est_sec_min, est_sec_max = _estimate_review_seconds(
            triage_calls,
            eval_calls,
            qa_calls,
            cross_calls,
            has_audit=(detected_paper == "customer_paper" and len(doc.paragraphs) >= 6),
        )

        return {
            "filename": filename,
            "customer_ready_filename": f"{customer_stem}_Customer_Ready.docx",
            "deal_value": resolved_value,
            "detected_paper_type": detected_paper,
            "matched_template": matched_tpl.name if matched_tpl else "",
            "template_similarity": tpl_sim,
            "paragraph_count": len(doc.paragraphs),
            "estimated_clauses": est_clauses,
            "estimated_calls": est_calls,
            "estimated_cost_usd": round(est_cost, 4),
            "estimated_seconds_min": est_sec_min,
            "estimated_seconds_max": est_sec_max,
            "budget": budget,
        }

    async def _prepare_review_job(
        file: UploadFile,
        deal_value: str,
        max_clauses: str,
        override_budget: str,
        client_id: str,
    ) -> tuple[Playbook, Path, Path, Path, float | None, int | None] | JSONResponse:
        filename = _safe_filename(file.filename)
        if Path(filename).suffix.lower() != ".docx":
            raise HTTPException(
                status_code=400, detail="Only .docx files are supported for surgical redlining."
            )

        playbook = _load_or_default_playbook(pb_path)
        if not playbook.rules:
            raise HTTPException(
                status_code=400,
                detail="Playbook has 0 rules. Add rules or upload/mine a playbook before reviewing.",
            )

        parsed_value = _parse_optional_float(deal_value)
        fname_value, customer_stem = parse_deal_value_from_filename(filename)
        resolved_value = parsed_value if parsed_value is not None else fname_value
        parsed_max_clauses = _parse_optional_int(max_clauses)
        force_budget = _parse_bool(override_budget)

        with _open_db() as db:
            budget = _budget_snapshot(db, cfg)
            if budget["exceeded"] and not force_budget:
                return JSONResponse(
                    status_code=402,
                    content={
                        "detail": (
                            f"Daily review budget reached (${budget['today_spend_usd']:.4f} / "
                            f"${budget['daily_budget_usd']:.2f}). Add daily budget or confirm override."
                        ),
                        "budget_exceeded": True,
                        "budget": budget,
                    },
                )

        # Rate limit (WC-35) after the budget gate: requests rejected
        # above for validation or budget reasons never reach the
        # expensive review pipeline, so they do not consume quota.
        # Counting here, before the upload is streamed to disk, bounds
        # how many review jobs one client can start per window across
        # both the async (/start) and sync (/upload) entry points.
        _enforce_rate_limit(
            review_rate_limiter,
            category="review",
            label="review",
            limit=cfg.rate_limit_reviews,
            client_id=client_id,
        )

        run_folder = uploads_root / f"run_{uuid.uuid4().hex[:10]}"
        run_folder.mkdir(parents=True, exist_ok=True)
        in_path = run_folder / filename
        try:
            await _stream_upload_capped(file, in_path, filename, cfg.max_upload_bytes)
        except HTTPException:
            shutil.rmtree(run_folder, ignore_errors=True)
            raise

        stem = Path(filename).stem
        out_path = run_folder / f"{stem}_AI_v1.docx"
        ready_path = run_folder / f"{customer_stem}_Customer_Ready.docx"
        return playbook, in_path, out_path, ready_path, resolved_value, parsed_max_clauses

    def _run_review_pipeline(
        playbook: Playbook,
        in_path: Path,
        out_path: Path,
        ready_path: Path,
        llm: LLMClient,
        triage_llm: LLMClient | None,
        resolved_value: float | None,
        paper_type: Literal["auto", "customer_paper", "our_paper"],
        parsed_max_clauses: int | None,
        progress_callback: Any | None = None,
        on_batch_edits: Any | None = None,
    ) -> dict[str, Any]:
        with _open_db() as db:
            company_profile = db.get_company_profile()
            manifest = review_document(
                str(in_path),
                str(out_path),
                playbook,
                llm,
                db=db,
                company_profile=company_profile,
                deal_value=resolved_value,
                paper_type=paper_type,
                triage_llm_client=triage_llm,
                max_diff_ratio=cfg.max_diff_ratio,
                author=cfg.agent_author,
                max_clauses=parsed_max_clauses,
                progress_callback=progress_callback,
                on_batch_edits=on_batch_edits,
            )
            if progress_callback is not None:
                with suppress(Exception):
                    progress_callback(98, "Preparing clean customer copy…")
            sanitize_docx(
                out_path,
                ready_path,
                agent_author=cfg.agent_author,
                target_author=cfg.company_author,
            )
            out_path.with_suffix(".manifest.json").write_text(
                manifest.model_dump_json(indent=2), encoding="utf-8"
            )
            db.set_sync_meta(f"ready_docx:{manifest.run_id}", str(ready_path))
            if manifest.usage.estimated_cost_usd > 0:
                add_today_spend(db, manifest.usage.estimated_cost_usd)
            detail = _serialize_review_detail(manifest, db, uploads_root, playbook)
            detail["budget"] = _budget_snapshot(db, cfg)
            return detail

    @api.post("/api/reviews/upload")
    async def upload_and_review(
        request: Request,
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
        override_budget: str = Form("false"),
    ) -> Any:
        prepared = await _prepare_review_job(
            file, deal_value, max_clauses, override_budget, _client_id(request)
        )
        if isinstance(prepared, JSONResponse):
            return prepared
        playbook, in_path, out_path, ready_path, resolved_value, parsed_max_clauses = prepared

        try:
            llm = _make_llm()
            triage_llm = _make_triage_llm()
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"LLM client configuration error: {exc}"
            ) from exc

        try:
            return await run_in_threadpool(
                _run_review_pipeline,
                playbook,
                in_path,
                out_path,
                ready_path,
                llm,
                triage_llm,
                resolved_value,
                paper_type,
                parsed_max_clauses,
            )
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Contract review failed: {exc}") from exc

    @api.post("/api/reviews/start", status_code=202)
    async def start_review_job(
        request: Request,
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
        override_budget: str = Form("false"),
    ) -> Any:
        prepared = await _prepare_review_job(
            file, deal_value, max_clauses, override_budget, _client_id(request)
        )
        if isinstance(prepared, JSONResponse):
            return prepared
        playbook, in_path, out_path, ready_path, resolved_value, parsed_max_clauses = prepared

        try:
            llm = _make_llm()
            triage_llm = _make_triage_llm()
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"LLM client configuration error: {exc}"
            ) from exc

        job_id = f"job-{uuid.uuid4().hex[:10]}"
        started_at = _utc_now()
        initial_steps = _build_review_steps(2, "Starting review…")
        with jobs_lock:
            jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "filename": in_path.name,
                "stage": "Starting review…",
                "progress_pct": 2,
                "steps": initial_steps,
                "live_edits": [],
                "live_edit_count": 0,
                "started_at": started_at,
                "completed_at": "",
                "run_id": "",
                "detail": None,
                "error": "",
            }

        # Counts and IDs only (WC-34): the uploaded filename can carry
        # real deal or party names and must never reach the logs.
        logger.info(
            "review job started",
            extra={"job_id": job_id, "event": "review_job_started"},
        )

        def _on_progress(pct: int, stage: str) -> None:
            with jobs_lock:
                job = jobs.get(job_id)
                if job is None:
                    return
                cur = int(job.get("progress_pct", 0))
                job["progress_pct"] = max(cur, min(99, int(pct)))
                if stage:
                    job["stage"] = stage
                job["steps"] = _build_review_steps(
                    int(job["progress_pct"]),
                    str(job["stage"]),
                    live_edit_count=int(job.get("live_edit_count", 0)),
                )

        def _on_batch_edits(batch_edits: list[Any]) -> None:
            previews = [
                {
                    "paragraph_index": int(e.paragraph_index),
                    "section": str(e.section or ""),
                    "clause_id": str(e.clause_id or ""),
                    "risk_level": str(e.risk_level),
                    "target_span": str(e.target_span or ""),
                    "replacement_span": str(e.replacement_span or ""),
                    "rationale": str(e.rationale or ""),
                    "external_comment": str(e.external_comment or ""),
                    "internal_comment": str(e.internal_comment or ""),
                }
                for e in batch_edits
            ]
            with jobs_lock:
                job = jobs.get(job_id)
                if job is None:
                    return
                merged = list(job.get("live_edits", [])) + previews
                merged.sort(key=lambda item: int(item.get("paragraph_index", 0)))
                job["live_edits"] = merged
                job["live_edit_count"] = len(merged)
                job["steps"] = _build_review_steps(
                    int(job.get("progress_pct", 0)),
                    str(job.get("stage", "")),
                    live_edit_count=len(merged),
                )

        def _worker_body() -> None:
            try:
                detail = _run_review_pipeline(
                    playbook,
                    in_path,
                    out_path,
                    ready_path,
                    llm,
                    triage_llm,
                    resolved_value,
                    paper_type,
                    parsed_max_clauses,
                    progress_callback=_on_progress,
                    on_batch_edits=_on_batch_edits,
                )
                is_incomplete = (
                    detail.get("review_status") == "incomplete"
                    or int(detail.get("failed_batch_count") or 0) > 0
                )
                edit_cnt = int(detail.get("edit_count") or 0)
                with jobs_lock:
                    if is_incomplete:
                        completed_b = int(detail.get("completed_batches") or 0)
                        total_b = int(detail.get("total_batches") or 0)
                        pct = round(100 * completed_b / total_b) if total_b > 0 else 99
                        jobs[job_id]["status"] = "incomplete"
                        jobs[job_id]["stage"] = (
                            f"Incomplete ({completed_b} of {total_b} clause groups reviewed)"
                        )
                        jobs[job_id]["progress_pct"] = min(99, max(1, pct))
                        jobs[job_id]["steps"] = _build_review_steps(
                            100,
                            jobs[job_id]["stage"],
                            completed=True,
                            live_edit_count=edit_cnt,
                        )
                    else:
                        jobs[job_id]["status"] = "completed"
                        jobs[job_id]["stage"] = "Completed"
                        jobs[job_id]["progress_pct"] = 100
                        jobs[job_id]["steps"] = _build_review_steps(
                            100,
                            "Completed",
                            completed=True,
                            live_edit_count=edit_cnt,
                        )
                    jobs[job_id]["completed_at"] = _utc_now()
                    jobs[job_id]["run_id"] = str(detail.get("run_id", ""))
                    jobs[job_id]["detail"] = detail
                logger.info(
                    "review job incomplete" if is_incomplete else "review job completed",
                    extra={
                        "job_id": job_id,
                        "run_id": str(detail.get("run_id", "")),
                        "event": "review_job_completed",
                        "status": "incomplete" if is_incomplete else "completed",
                        "edit_count": edit_cnt,
                        "failed_batches": int(detail.get("failed_batch_count") or 0),
                    },
                )
            except Exception as exc:  # noqa: BLE001 - job thread must record the failure in job state instead of propagating
                with jobs_lock:
                    cur_pct = int(jobs[job_id].get("progress_pct", 0))
                    jobs[job_id]["status"] = "failed"
                    jobs[job_id]["stage"] = "Failed"
                    jobs[job_id]["steps"] = _build_review_steps(
                        cur_pct,
                        str(exc)[:120] or "Review failed",
                        failed=True,
                        live_edit_count=int(jobs[job_id].get("live_edit_count", 0)),
                    )
                    jobs[job_id]["completed_at"] = _utc_now()
                    jobs[job_id]["error"] = str(exc)
                # Error type only (WC-34): exception text can embed
                # provider or prompt fragments and stays out of logs.
                logger.warning(
                    "review job failed",
                    extra={
                        "job_id": job_id,
                        "event": "review_job_failed",
                        "error_type": type(exc).__name__,
                    },
                )

        def _worker() -> None:
            with bind_correlation(job_id=job_id):
                _worker_body()

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

        return {
            "job_id": job_id,
            "status": "running",
            "filename": in_path.name,
            "stage": "Starting review…",
            "progress_pct": 2,
            "steps": initial_steps,
            "live_edits": [],
            "live_edit_count": 0,
            "started_at": started_at,
        }

    @api.get("/api/reviews/jobs/{job_id}")
    def get_review_job(job_id: str) -> dict[str, Any]:
        with jobs_lock:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail=f"Review job not found: {job_id}")
            snap = dict(job)
            snap["steps"] = [dict(s) for s in job.get("steps", [])]
            snap["live_edits"] = [dict(e) for e in job.get("live_edits", [])]
            return snap

    @api.get("/api/reviews/{run_id}/download/{kind}")
    def download_review_artifact(
        run_id: str,
        kind: Literal["ai_v1", "customer_ready", "manifest"],
    ) -> FileResponse:
        with _open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")

            ai_path = Path(manifest.output_docx)
            if kind == "ai_v1":
                if not ai_path.exists():
                    raise HTTPException(status_code=404, detail="AI_v1.docx file missing on disk.")
                return FileResponse(
                    path=ai_path,
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    filename=ai_path.name,
                )

            if kind == "manifest":
                m_path = ai_path.with_suffix(".manifest.json")
                if not m_path.exists():
                    m_path.parent.mkdir(parents=True, exist_ok=True)
                    m_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
                return FileResponse(
                    path=m_path,
                    media_type="application/json",
                    filename=m_path.name,
                )

            ready_path = _resolve_ready_path(manifest, db, uploads_root)
            if ready_path is None:
                if not ai_path.exists():
                    raise HTTPException(
                        status_code=404, detail="Cannot sanitize: AI_v1.docx file missing on disk."
                    )
                _, customer_stem = parse_deal_value_from_filename(Path(manifest.source_docx).name)
                ready_path = ai_path.parent / f"{customer_stem}_Customer_Ready.docx"
                sanitize_docx(
                    ai_path,
                    ready_path,
                    agent_author=cfg.agent_author,
                    target_author=cfg.company_author,
                )
                db.set_sync_meta(f"ready_docx:{run_id}", str(ready_path))

            return FileResponse(
                path=ready_path,
                media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                filename=ready_path.name,
            )

    def _resolve_manifest_docx(raw_path: str, run_id: str) -> Path | None:
        cand = Path(raw_path)
        if cand.exists():
            return cand
        name = cand.name
        if not name:
            return None
        for p in [
            uploads_root / run_id / name,
            uploads_root / name,
            *uploads_root.glob(f"*/{name}"),
        ]:
            if p.exists():
                return p
        return None

    @api.post("/api/reviews/{run_id}/feedback")
    async def upload_lawyer_feedback(
        run_id: str,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        filename = _safe_filename(file.filename, "Lawyer_v2.docx")
        if Path(filename).suffix.lower() != ".docx":
            raise HTTPException(status_code=400, detail="Lawyer_v2 must be a .docx file.")

        raw_bytes = await _read_upload_capped(file, filename, cfg.max_upload_bytes)
        with _open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")
            # Server-generated run ids are 12-char uuid prefixes and never
            # contain path separators; reject any crafted stored id before it
            # reaches path construction below (WC-16, WC-14 CodeQL triage).
            if "/" in run_id or "\\" in run_id or ".." in run_id:
                raise HTTPException(status_code=400, detail="Invalid review run id.")
            orig_path = _resolve_manifest_docx(manifest.source_docx, run_id)
            ai_path = _resolve_manifest_docx(manifest.output_docx, run_id)
            if orig_path is None or ai_path is None:
                raise HTTPException(
                    status_code=400,
                    detail="Original or AI_v1 .docx file is missing on disk for this run.",
                )

            # Containment check (WC-16, deferred from WC-14 CodeQL triage): the
            # manifest lookup above already rejects unknown run ids, and this
            # resolved-path guard keeps even a crafted stored run id from
            # writing the feedback upload outside the uploads folder.
            fb_dir = (uploads_root / f"feedback_{run_id}").resolve()
            if not fb_dir.is_relative_to(uploads_root.resolve()):
                raise HTTPException(status_code=400, detail="Invalid review run id.")
            fb_dir.mkdir(parents=True, exist_ok=True)
            lawyer_path = fb_dir / filename
            lawyer_path.write_bytes(raw_bytes)

            with playbook_lock:
                playbook = _load_or_default_playbook(pb_path)
                items, prs = analyze_feedback(
                    orig_path,
                    ai_path,
                    manifest,
                    lawyer_path,
                    playbook,
                    db=db,
                    deal_name=Path(manifest.source_docx).stem,
                    deal_value=manifest.deal_value,
                    repeat_threshold=cfg.pr_repeat_threshold,
                    run_id=run_id,
                )
                _, auto_accepted = maybe_auto_accept_prs(
                    playbook,
                    prs,
                    db,
                    playbook_path=pb_path if pb_path.exists() or playbook.rules else None,
                    threshold=cfg.pr_auto_accept_threshold,
                )
            logger.info(
                "lawyer feedback processed",
                extra={
                    "run_id": run_id,
                    "event": "feedback_processed",
                    "feedback_count": len(items),
                    "prs_generated": len(prs),
                },
            )
            return {
                "run_id": run_id,
                "feedback_count": len(items),
                "prs_generated": len(prs),
                "auto_accepted_count": len(auto_accepted),
                "pending_count": sum(1 for p in prs if p.status == "pending"),
                "prs": [p.model_dump(mode="json") for p in prs],
            }

    @api.post("/api/reviews/{run_id}/word-feedback")
    def submit_word_inline_feedback(
        run_id: str,
        payload: WordInlineFeedbackRequest,
    ) -> dict[str, Any]:
        with _open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")
            with playbook_lock:
                playbook = _load_or_default_playbook(pb_path)
                items, prs = analyze_inline_feedback(
                    manifest,
                    [e.model_dump() for e in payload.edits],
                    playbook,
                    db=db,
                    deal_name=payload.deal_name or Path(manifest.source_docx).stem,
                    deal_value=manifest.deal_value,
                    repeat_threshold=cfg.pr_repeat_threshold,
                    run_id=run_id,
                )
                _, auto_accepted = maybe_auto_accept_prs(
                    playbook,
                    prs,
                    db,
                    playbook_path=pb_path if pb_path.exists() or playbook.rules else None,
                    threshold=cfg.pr_auto_accept_threshold,
                )
            logger.info(
                "word feedback captured",
                extra={
                    "run_id": run_id,
                    "event": "word_feedback_captured",
                    "feedback_count": len(items),
                    "prs_generated": len(prs),
                },
            )
            return {
                "run_id": run_id,
                "captured_count": len(items),
                "prs_generated": len(prs),
                "auto_accepted_count": len(auto_accepted),
                "pending_count": sum(1 for p in prs if p.status == "pending"),
                "prs": [p.model_dump(mode="json") for p in prs],
            }

    @api.get("/api/playbook")
    def get_playbook() -> dict[str, Any]:
        return _load_or_default_playbook(pb_path).model_dump(mode="json")

    @api.post("/api/playbook/rules")
    def create_playbook_rule(rule: PlaybookRule) -> dict[str, Any]:
        playbook = _load_or_default_playbook(pb_path)
        if any(r.clause_id == rule.clause_id for r in playbook.rules):
            raise HTTPException(
                status_code=409, detail=f"Rule '{rule.clause_id}' already exists in playbook."
            )
        playbook.rules.append(rule)
        playbook.updated_at = _utc_now()
        save_playbook(playbook, pb_path)
        with _open_db() as db:
            db.index_playbook_precedents(playbook)
        return playbook.model_dump(mode="json")

    @api.put("/api/playbook/rules/{clause_id}")
    def update_playbook_rule(
        clause_id: str,
        payload: RuleUpdateRequest,
        force: bool = Query(False),
    ) -> dict[str, Any]:
        playbook = _load_or_default_playbook(pb_path)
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
        save_playbook(playbook, pb_path)
        with _open_db() as db:
            db.index_playbook_precedents(playbook)
        return updated_rule.model_dump(mode="json")

    @api.patch("/api/playbook/rules/{clause_id}/lock")
    def patch_rule_lock(clause_id: str, payload: LockStateRequest) -> dict[str, Any]:
        playbook = _load_or_default_playbook(pb_path)
        rule = next((r for r in playbook.rules if r.clause_id == clause_id), None)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"Rule not found: {clause_id}")
        rule.lock_state = payload.lock_state
        playbook.updated_at = _utc_now()
        save_playbook(playbook, pb_path)
        return rule.model_dump(mode="json")

    @api.delete("/api/playbook/rules/{clause_id}")
    def delete_playbook_rule(clause_id: str, force: bool = Query(False)) -> dict[str, Any]:
        playbook = _load_or_default_playbook(pb_path)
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
        save_playbook(playbook, pb_path)
        with _open_db() as db:
            db.index_playbook_precedents(playbook)
        return {"deleted": clause_id, "rule_count": len(playbook.rules)}

    @api.get("/api/templates")
    def list_templates() -> list[dict[str, Any]]:
        with _open_db() as db:
            templates = db.list_templates()
        return [
            {
                "template_id": t.template_id,
                "name": t.name,
                "agreement_type": t.agreement_type,
                "our_role": t.our_role,
                "source_path": t.source_path,
                "created_at": t.created_at,
                "paragraph_count": t.paragraph_count,
                "clause_count": len(t.clauses),
                "shingle_count": len(t.shingles),
            }
            for t in templates
        ]

    @api.post("/api/templates/upload")
    async def upload_template(
        file: UploadFile = File(...),
        name: str = Form(""),
        our_role: Literal["vendor", "customer"] = Form("vendor"),
        agreement_type: str = Form("B2B SaaS Agreement"),
    ) -> dict[str, Any]:
        filename = _safe_filename(file.filename, "template.docx")
        ext = Path(filename).suffix.lower()
        if ext not in {".docx", ".pdf"}:
            raise HTTPException(status_code=400, detail="Templates must be .docx or .pdf files.")

        tpl_dir = uploads_root / "templates"
        tpl_dir.mkdir(parents=True, exist_ok=True)
        local_path = tpl_dir / f"{uuid.uuid4().hex[:8]}_{filename}"
        await _stream_upload_capped(file, local_path, filename, cfg.max_upload_bytes)

        profile = build_template_profile(
            local_path,
            name=name.strip() or Path(filename).stem,
            our_role=our_role,
            agreement_type=agreement_type.strip() or "B2B SaaS Agreement",
        )
        with _open_db() as db:
            db.save_template(profile)

        enriched_count = 0
        if pb_path.exists():
            playbook = load_playbook(pb_path)
            enriched = enrich_playbook_with_template(playbook, profile)
            if enriched != playbook:
                save_playbook(enriched, pb_path)
            enriched_count = sum(1 for r in enriched.rules if r.standard_language.strip())

        return {
            "template_id": profile.template_id,
            "name": profile.name,
            "agreement_type": profile.agreement_type,
            "our_role": profile.our_role,
            "source_path": profile.source_path,
            "created_at": profile.created_at,
            "paragraph_count": profile.paragraph_count,
            "clause_count": len(profile.clauses),
            "shingle_count": len(profile.shingles),
            "enriched_rules": enriched_count,
        }

    @api.delete("/api/templates/{template_id}")
    def delete_template(template_id: str) -> dict[str, Any]:
        with _open_db() as db:
            deleted = db.delete_template(template_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Template not found: {template_id}")
        return {"deleted": template_id}

    @api.get("/api/prs")
    def list_prs(
        status: OptionalLiteral | str | None = Query(None),
        rule_id: str | None = Query(None),
    ) -> list[dict[str, Any]]:
        with _open_db() as db:
            if db.get_sync_meta("prs_semantic_migrated_v1") != "1":
                pending = db.list_prs(status="pending")
                has_legacy = any(
                    (not p.theme) or ("surgical exemplar" in p.summary.lower()) for p in pending
                )
                if has_legacy:
                    with playbook_lock:
                        playbook = _load_or_default_playbook(pb_path)
                        consolidate_prs(
                            db,
                            playbook,
                            playbook_path=pb_path if pb_path.exists() else None,
                            auto_accept_threshold=cfg.pr_auto_accept_threshold,
                        )
                db.set_sync_meta("prs_semantic_migrated_v1", "1")
            prs = db.list_prs(
                status=status if status else None,
                rule_id=rule_id if rule_id else None,
            )
        return [p.model_dump(mode="json") for p in prs]

    @api.post("/api/prs/consolidate")
    def post_consolidate_prs(payload: ConsolidatePRsRequest | None = None) -> dict[str, Any]:
        use_llm = bool(payload and payload.use_llm)
        llm = _make_llm() if use_llm else None
        with _open_db() as db:
            with playbook_lock:
                playbook = _load_or_default_playbook(pb_path)
                res = consolidate_prs(
                    db,
                    playbook,
                    playbook_path=pb_path if pb_path.exists() else None,
                    auto_accept_threshold=cfg.pr_auto_accept_threshold,
                    llm_client=llm,
                )
            db.set_sync_meta("prs_semantic_migrated_v1", "1")
        return res

    @api.post("/api/prs/{pr_id}/approve")
    def approve_pr(pr_id: str, payload: ApprovePRRequest) -> dict[str, Any]:
        with _open_db() as db, playbook_lock:
            playbook = _load_or_default_playbook(pb_path)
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

            save_playbook(updated_pb, pb_path)
            db.save_pr(pr)
            db.index_playbook_precedents(updated_pb)
            return {
                "pr": pr.model_dump(mode="json"),
                "playbook_updated_at": updated_pb.updated_at,
                "rule_count": len(updated_pb.rules),
            }

    @api.post("/api/prs/{pr_id}/revert")
    def revert_pr(pr_id: str, payload: RevertPRRequest | None = None) -> dict[str, Any]:
        force = bool(payload and payload.force)
        with _open_db() as db, playbook_lock:
            playbook = _load_or_default_playbook(pb_path)
            pr = db.get_pr(pr_id)
            if pr is None:
                raise HTTPException(status_code=404, detail=f"Playbook PR not found: {pr_id}")
            try:
                updated_pb = revert_playbook_pr(playbook, pr, force=force)
            except LockedRuleError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

            save_playbook(updated_pb, pb_path)
            db.save_pr(pr)
            db.index_playbook_precedents(updated_pb)
            return {
                "pr": pr.model_dump(mode="json"),
                "playbook_updated_at": updated_pb.updated_at,
                "rule_count": len(updated_pb.rules),
            }

    @api.post("/api/prs/{pr_id}/dismiss")
    def dismiss_pr(pr_id: str, payload: DismissPRRequest) -> dict[str, Any]:
        with _open_db() as db:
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

    def _parse_onboarding_inputs(
        profile_json: str,
        file_kinds_json: str,
    ) -> tuple[CompanyProfile, dict[str, Literal["template", "deal"]]]:
        with _open_db() as db:
            existing_profile = db.get_company_profile()
        if profile_json.strip():
            try:
                raw_obj = json.loads(profile_json)
                profile = CompanyProfile.model_validate(raw_obj)
            except Exception as exc:
                raise HTTPException(
                    status_code=400, detail=f"Invalid company profile payload: {exc}"
                ) from exc
        else:
            profile = existing_profile or CompanyProfile()

        parsed_kinds: dict[str, Literal["template", "deal"]] = {}
        if file_kinds_json.strip():
            try:
                raw_kinds = json.loads(file_kinds_json)
                if isinstance(raw_kinds, dict):
                    for k, v in raw_kinds.items():
                        if v in {"template", "deal"}:
                            parsed_kinds[str(k)] = v
            except Exception as exc:
                raise HTTPException(
                    status_code=400, detail=f"Invalid file_kinds_json payload: {exc}"
                ) from exc
        return profile, parsed_kinds

    async def _stage_onboarding_files(
        files: list[UploadFile],
        file_kinds: dict[str, Literal["template", "deal"]],
        client_id: str,
    ) -> list[tuple[Path, str, Literal["template", "deal"]]]:
        staged: list[tuple[Path, str, Literal["template", "deal"]]] = []
        if not files:
            return staged
        if len(files) > cfg.max_upload_files:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Too many files in one upload ({len(files)}). "
                    f"The maximum is {cfg.max_upload_files} files per request. "
                    "Please split the upload into smaller batches."
                ),
            )
        # Rate limit (WC-35) once a batch is actually staged: the
        # count cap above runs first, and a profile-only onboarding
        # (no files) stages nothing and is not limited. Counting here
        # covers both onboarding entry points (async /start and sync
        # /complete) before any file is read from the request.
        _enforce_rate_limit(
            onboarding_rate_limiter,
            category="onboarding",
            label="onboarding",
            limit=cfg.rate_limit_onboarding,
            client_id=client_id,
        )

        ob_dir = uploads_root / "onboarding" / f"batch_{uuid.uuid4().hex[:8]}"
        ob_dir.mkdir(parents=True, exist_ok=True)
        try:
            for uf in files:
                orig_name = _safe_filename(uf.filename, "")
                if not orig_name:
                    continue
                ext = Path(orig_name).suffix.lower()
                if ext not in {".docx", ".pdf"}:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Unsupported file '{orig_name}'. "
                            "Only .docx and .pdf files are supported."
                        ),
                    )
                content = await _read_upload_capped(uf, orig_name, cfg.max_upload_bytes)
                if not content:
                    continue
                dest = ob_dir / f"{uuid.uuid4().hex[:6]}_{orig_name}"
                dest.write_bytes(content)
                kind = file_kinds.get(orig_name) or guess_doc_kind(orig_name)
                staged.append((dest, orig_name, kind))
        except HTTPException:
            shutil.rmtree(ob_dir, ignore_errors=True)
            raise
        return staged

    def _run_onboarding_pipeline(
        profile: CompanyProfile,
        staged_files: list[tuple[Path, str, Literal["template", "deal"]]],
        playbook_mode: Literal["merge", "replace"],
        use_ai_mining: bool,
        llm: LLMClient | None,
        progress_callback: Callable[[int, str], None] | None = None,
    ) -> dict[str, Any]:
        existing_pb = _load_or_default_playbook(pb_path)
        base_pb, apply_stats = apply_profile_to_playbook(
            existing_pb if existing_pb.rules else None,
            profile,
            mode=playbook_mode,
        )
        with _open_db() as db:
            final_pb, ingest_stats = ingest_onboarding_documents(
                staged_files,
                base_pb,
                profile,
                db,
                use_ai_mining=use_ai_mining,
                llm_client=llm,
                progress_callback=progress_callback,
            )
            save_playbook(final_pb, pb_path)
            saved_profile = db.get_company_profile() or profile
            all_docs = db.list_onboarding_docs()
        return {
            "profile": saved_profile.model_dump(mode="json"),
            "tier": saved_profile.onboarding_tier,
            "playbook_name": final_pb.name,
            "playbook_rule_count": len(final_pb.rules),
            "stats": {**apply_stats, **ingest_stats},
            "docs": [d.model_dump(mode="json") for d in all_docs],
            "preview_rules": [
                {
                    "clause_id": r.clause_id,
                    "title": r.title,
                    "lock_state": r.lock_state,
                    "preferred_position": r.preferred_position,
                    "standard_language": r.standard_language,
                    "precedents_count": len(r.precedents),
                    "exemplars_count": len(r.surgical_exemplars),
                    "fallbacks_count": len(r.acceptable_range),
                }
                for r in final_pb.rules
            ],
        }

    @api.get("/api/onboarding/profile")
    def get_onboarding_profile() -> dict[str, Any]:
        playbook = _load_or_default_playbook(pb_path)
        with _open_db() as db:
            stored = db.get_company_profile()
            docs = db.list_onboarding_docs()
        profile = stored or CompanyProfile(our_role=playbook.our_role)
        return {
            "configured": stored is not None,
            "profile": profile.model_dump(mode="json"),
            "docs": [d.model_dump(mode="json") for d in docs],
            "playbook_rule_count": len(playbook.rules),
        }

    @api.put("/api/onboarding/profile")
    def put_onboarding_profile(payload: ProfileUpdateRequest) -> dict[str, Any]:
        profile_data = payload.model_dump(exclude={"apply_to_playbook", "playbook_mode"})
        profile = CompanyProfile.model_validate(
            {
                **profile_data,
                "updated_at": _utc_now(),
            }
        )
        with _open_db() as db:
            existing_stored = db.get_company_profile()
            docs = db.list_onboarding_docs()
            if not profile.onboarding_completed and existing_stored is not None:
                profile.onboarding_completed = existing_stored.onboarding_completed
            if profile.onboarding_tier == "none":
                profile.onboarding_tier = (
                    existing_stored.onboarding_tier
                    if existing_stored and existing_stored.onboarding_tier != "none"
                    else determine_onboarding_tier(len(docs))
                )
            profile.uploaded_docs_count = len(docs)
            db.save_company_profile(profile)

            playbook_summary: dict[str, int] = {}
            if payload.apply_to_playbook:
                existing_pb = _load_or_default_playbook(pb_path)
                updated_pb, playbook_summary = apply_profile_to_playbook(
                    existing_pb if existing_pb.rules else None,
                    profile,
                    mode=payload.playbook_mode,
                )
                save_playbook(updated_pb, pb_path)
                db.index_playbook_precedents(updated_pb)
                if not profile.onboarding_completed:
                    profile.onboarding_completed = True
                    db.save_company_profile(profile)
            else:
                updated_pb = _load_or_default_playbook(pb_path)

        return {
            "profile": profile.model_dump(mode="json"),
            "playbook_rule_count": len(updated_pb.rules),
            "playbook_summary": playbook_summary,
        }

    @api.post("/api/onboarding/complete")
    async def post_onboarding_complete(
        request: Request,
        profile_json: str = Form(""),
        files: list[UploadFile] = File(default=[]),
        file_kinds_json: str = Form("{}"),
        playbook_mode: Literal["merge", "replace"] = Form("merge"),
        use_ai_mining: str = Form("false"),
    ) -> dict[str, Any]:
        profile, file_kinds = _parse_onboarding_inputs(profile_json, file_kinds_json)
        staged = await _stage_onboarding_files(files, file_kinds, _client_id(request))
        want_ai = _parse_bool(use_ai_mining)
        llm: LLMClient | None = None
        if want_ai and staged:
            try:
                llm = _make_llm()
            except Exception as exc:
                raise HTTPException(
                    status_code=400, detail=f"LLM client configuration error: {exc}"
                ) from exc

        return cast(
            dict[str, Any],
            await run_in_threadpool(
                _run_onboarding_pipeline,
                profile,
                staged,
                playbook_mode,
                want_ai,
                llm,
            ),
        )

    @api.post("/api/onboarding/start", status_code=202)
    async def post_onboarding_start(
        request: Request,
        profile_json: str = Form(""),
        files: list[UploadFile] = File(default=[]),
        file_kinds_json: str = Form("{}"),
        playbook_mode: Literal["merge", "replace"] = Form("merge"),
        use_ai_mining: str = Form("false"),
    ) -> dict[str, Any]:
        profile, file_kinds = _parse_onboarding_inputs(profile_json, file_kinds_json)
        staged = await _stage_onboarding_files(files, file_kinds, _client_id(request))
        want_ai = _parse_bool(use_ai_mining)
        llm: LLMClient | None = None
        if want_ai and staged:
            try:
                llm = _make_llm()
            except Exception as exc:
                raise HTTPException(
                    status_code=400, detail=f"LLM client configuration error: {exc}"
                ) from exc

        job_id = f"ob-{uuid.uuid4().hex[:10]}"
        started_at = _utc_now()
        with jobs_lock:
            jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "stage": "Starting Playbook setup…",
                "progress_pct": 5,
                "started_at": started_at,
                "completed_at": "",
                "result": None,
                "error": "",
            }

        logger.info(
            "onboarding job started",
            extra={"job_id": job_id, "event": "onboarding_job_started"},
        )

        def _on_progress(pct: int, stage: str) -> None:
            with jobs_lock:
                job = jobs.get(job_id)
                if job is None:
                    return
                job["progress_pct"] = max(int(job.get("progress_pct", 0)), min(99, int(pct)))
                if stage:
                    job["stage"] = stage

        def _worker_body() -> None:
            try:
                res = _run_onboarding_pipeline(
                    profile,
                    staged,
                    playbook_mode,
                    want_ai,
                    llm,
                    progress_callback=_on_progress,
                )
                with jobs_lock:
                    jobs[job_id]["status"] = "completed"
                    jobs[job_id]["stage"] = "Playbook ready"
                    jobs[job_id]["progress_pct"] = 100
                    jobs[job_id]["completed_at"] = _utc_now()
                    jobs[job_id]["result"] = res
                logger.info(
                    "onboarding job completed",
                    extra={"job_id": job_id, "event": "onboarding_job_completed"},
                )
            except Exception as exc:  # noqa: BLE001 - job thread must record the failure in job state instead of propagating
                with jobs_lock:
                    jobs[job_id]["status"] = "failed"
                    jobs[job_id]["stage"] = "Failed"
                    jobs[job_id]["completed_at"] = _utc_now()
                    jobs[job_id]["error"] = str(exc)
                logger.warning(
                    "onboarding job failed",
                    extra={
                        "job_id": job_id,
                        "event": "onboarding_job_failed",
                        "error_type": type(exc).__name__,
                    },
                )

        def _worker() -> None:
            with bind_correlation(job_id=job_id):
                _worker_body()

        threading.Thread(target=_worker, daemon=True).start()
        return {
            "job_id": job_id,
            "status": "running",
            "stage": "Starting Playbook setup…",
            "progress_pct": 5,
            "started_at": started_at,
        }

    @api.get("/api/onboarding/jobs/{job_id}")
    def get_onboarding_job(job_id: str) -> dict[str, Any]:
        with jobs_lock:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail=f"Onboarding job not found: {job_id}")
            return dict(job)

    @api.get("/api/onboarding/docs")
    def list_onboarding_docs() -> list[dict[str, Any]]:
        with _open_db() as db:
            return [d.model_dump(mode="json") for d in db.list_onboarding_docs()]

    @api.delete("/api/onboarding/docs/{doc_id}")
    def delete_onboarding_doc(doc_id: str) -> dict[str, Any]:
        with _open_db() as db:
            deleted = db.delete_onboarding_doc(doc_id)
            if not deleted:
                raise HTTPException(
                    status_code=404, detail=f"Onboarding document not found: {doc_id}"
                )
            remaining = db.list_onboarding_docs()
            profile = db.get_company_profile()
            if profile is not None:
                profile.uploaded_docs_count = len(remaining)
                profile.onboarding_tier = determine_onboarding_tier(len(remaining))
                db.save_company_profile(profile)
        return {"deleted": doc_id, "remaining_count": len(remaining)}

    return api


OptionalLiteral = Literal["pending", "auto_accepted", "approved", "dismissed"]
