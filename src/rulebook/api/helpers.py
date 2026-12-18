"""Shared request models, upload guards, and serializers for the API routes (WC-42 split)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import shutil
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from rulebook.drive.sync import parse_deal_value_from_filename
from rulebook.models import (
    CompanyProfile,
    FallbackBand,
    Playbook,
    ReviewManifest,
    SurgicalExemplar,
)
from rulebook.playbook.store import RulebookDB, load_playbook
from rulebook.review.redline_agent import (
    precedent_source_url,
)

_URL_RE = re.compile(r"https?://[^\s<>)\]]+")

logger = logging.getLogger(__name__)


class LockStateRequest(BaseModel):
    lock_state: Literal["draft", "approved", "locked"]
    expected_revision: str | None = None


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
    expected_revision: str | None = None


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


def _playbook_revision(playbook: Playbook) -> str:
    """Content-derived Playbook revision used for optimistic concurrency."""
    canonical = json.dumps(
        playbook.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def _normalize_revision(raw: str | None) -> str:
    value = (raw or "").strip()
    if value.startswith("W/"):
        value = value[2:].strip()
    return value.strip('"')


def _check_playbook_revision(playbook: Playbook, *candidates: str | None) -> str:
    """Return the current revision or raise 409 for any stale candidate.

    Clients may send ``If-Match`` (quoted or bare) or an
    ``expected_revision`` field. With no candidate the request stays
    unconditional for backward-compatible API clients; the shipped web UI
    always sends the revision it loaded.
    """
    current = _playbook_revision(playbook)
    for raw in candidates:
        supplied = _normalize_revision(raw)
        if supplied and supplied != current:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The Playbook changed since this edit was loaded. "
                    "Reload the Playbook and reapply your changes."
                ),
            )
    return current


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


def _unlink_contained_upload(raw_path: str, uploads_root: Path) -> bool:
    """Delete one stored upload only when it resolves inside ``uploads_root``.

    Returns True when a file was removed. Empty paths, missing files, and
    paths that resolve outside the uploads directory (including symlink
    escapes) are refused without touching the filesystem; the caller can
    still remove the metadata row. ``Path.resolve`` follows symlinks before
    the containment comparison so a link inside the root cannot delete an
    outside target.
    """
    if not raw_path or not str(raw_path).strip():
        return False
    root = uploads_root.resolve()
    candidate = Path(raw_path)
    try:
        resolved = candidate.resolve()
    except OSError:
        return False
    if resolved == root or not resolved.is_relative_to(root):
        logger.warning(
            "refused to delete a stored upload outside the uploads root",
            extra={"event": "upload_delete_refused_outside_root"},
        )
        return False
    try:
        resolved.unlink()
        return True
    except FileNotFoundError:
        return False


def _remove_contained_dir(raw_path: str | Path, uploads_root: Path) -> bool:
    """Delete one stored directory only when it resolves inside ``uploads_root``.

    Returns True when a directory was removed. The uploads root itself and
    paths that resolve outside the uploads directory (including symlink
    escapes) are refused without touching the filesystem.
    """
    root = uploads_root.resolve()
    candidate = Path(raw_path)
    try:
        resolved = candidate.resolve()
    except OSError:
        return False
    if resolved == root or not resolved.is_relative_to(root):
        logger.warning(
            "refused to delete a stored directory outside the uploads root",
            extra={"event": "upload_dir_delete_refused_outside_root"},
        )
        return False
    if not resolved.is_dir():
        return False
    try:
        shutil.rmtree(resolved)
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.warning(
            "failed to delete a stored directory inside the uploads root",
            extra={"event": "upload_dir_delete_failed", "error_type": type(exc).__name__},
        )
        return False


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
        "dropped_edit_count": len(manifest.dropped_edits),
        "dropped_edits": [de.model_dump(mode="json") for de in manifest.dropped_edits],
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


OptionalLiteral = Literal["pending", "auto_accepted", "approved", "dismissed"]
