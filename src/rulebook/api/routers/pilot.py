"""Guided lawyer shadow-mode pilot workspace and counts-only scorecard export.

Stores only deal codes, paper types, links to existing local review runs, and
lawyer grading counts under ``pilot_workspace:v1`` in ``drive_sync_meta`` (no
SQLite schema migration, and no contract text, party names, filenames, or deal
values cached in the pilot record). Exports strictly match the v1 counts-only
allowlist enforced by ``scripts/pilot_scorecard.py``, while gating the UI
verdict across all 8 deterministic safety and formatting checks (including
withheld edits from block mode) so a pilot can never show a false PASS.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal, TypeGuard

from fastapi import APIRouter, HTTPException, Request
from lxml import etree
from pydantic import BaseModel, ConfigDict, Field, field_validator

from rulebook.api.context import ApiContext
from rulebook.api.helpers import (
    _load_or_default_playbook,
    _playbook_revision,
    _resolve_ready_path,
    _utc_now,
)
from rulebook.models import ReviewManifest
from rulebook.ooxml.parser import (
    W,
    check_zip_limits,
    resolve_zip_limits,
    safe_xml_parser,
)

PILOT_META_KEY = "pilot_workspace:v1"
MAX_WORKSPACE_BYTES = 256 * 1024
MAX_WORD_CACHE_ENTRIES = 256
MAX_DEALS = 5
MAX_EDIT_GRADES = 500
MAX_FLAG_TRIAGE = 200

V1_INVARIANT_KINDS: tuple[str, ...] = (
    "inverted_super_cap",
    "assignment_merger_contradiction",
    "suspension_days_mismatch",
    "split_boundary_orphan",
)

EXTENDED_INVARIANT_KINDS: tuple[str, ...] = (
    "protected_exception_removed",
    "protected_exception_capped",
    "breach_refund_stripped",
    "redacted_span_replaced",
)

ALL_INVARIANT_KINDS: tuple[str, ...] = V1_INVARIANT_KINDS + EXTENDED_INVARIANT_KINDS
DEFERRED_BUDGET_KIND = "deferred_over_edit_budget"

PLAIN_FLAG_LABELS: dict[str, dict[str, str]] = {
    "inverted_super_cap": {
        "title": "Liability cap mismatch",
        "description": "A special super-cap may be lower than or inconsistent with the general cap.",
    },
    "assignment_merger_contradiction": {
        "title": "Assignment / merger conflict",
        "description": "One sentence allows a merger transfer while another requires consent.",
    },
    "suspension_days_mismatch": {
        "title": "Notice period mismatch",
        "description": "The suspension or cure period does not line up across related clauses.",
    },
    "split_boundary_orphan": {
        "title": "Sentence split / formatting check",
        "description": "An edit touches a paragraph or page break; verify the accepted text reads cleanly.",
    },
    "protected_exception_removed": {
        "title": "Protected carve-out removed",
        "description": "A carve-out that should stay protected appears to have been deleted.",
    },
    "protected_exception_capped": {
        "title": "Protected carve-out capped",
        "description": "A term meant to remain uncapped may have been pulled under a liability cap.",
    },
    "breach_refund_stripped": {
        "title": "Breach refund removed",
        "description": "Language granting a pro-rata refund after termination for breach may be missing.",
    },
    "redacted_span_replaced": {
        "title": "Redacted text replaced",
        "description": "An edit touches a placeholder or redacted blank; confirm the intended wording.",
    },
}

PAPER_TYPES = ("customer_paper", "our_paper")
_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/:#+\-]{0,79}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_TOP_KEYS = {
    "schema_version",
    "pilot_code",
    "synthetic_example",
    "recorded_on",
    "thresholds_recorded_on",
    "provider",
    "model",
    "playbook_version",
    "thresholds",
    "deals",
}
_TOP_REQUIRED = _TOP_KEYS - {"synthetic_example"}
_DEAL_KEYS = {
    "deal_code",
    "paper_type",
    "word_count",
    "edit_count",
    "dispositions",
    "missed_traps",
    "invariant_violations",
    "readability_spot_checks",
    "minutes_saved_reported",
    "model_cost_usd",
}
_DISPOSITION_KEYS = {"accept_as_is", "accept_modified", "reject"}
_MISSED_TRAP_KEYS = {"critical", "non_critical"}
_INVARIANT_KEYS = {"raised", "confirmed", "false_alarm", "unresolved", "by_kind"}
_INVARIANT_COUNT_KEYS = {"raised", "confirmed", "false_alarm", "unresolved"}
_READABILITY_KEYS = {"checked", "unreadable"}
_THRESHOLD_KEYS = {
    "min_acceptance_rate",
    "max_missed_critical_traps",
    "max_unresolved_invariant_violations",
}

DEFAULT_THRESHOLDS: dict[str, Any] = {
    "min_acceptance_rate": 0.7,
    "max_missed_critical_traps": 0,
    "max_unresolved_invariant_violations": 0,
}

_word_cache_lock = threading.Lock()
_word_cache: dict[tuple[str, int, int], int] = {}


def _is_int(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> TypeGuard[int | float]:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return False


def _today_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _sanitize_label(raw: str, fallback: str) -> str:
    """Normalize freeform provider/model/version strings for v1 scorecard labels."""
    cleaned = re.sub(r"[^A-Za-z0-9 ._/:#+\-]+", " ", (raw or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._/:#+-")
    if not cleaned:
        return fallback
    cleaned = cleaned[:80].rstrip()
    if not _LABEL_RE.match(cleaned):
        return fallback
    return cleaned


def _count_docx_words(
    run_id: str,
    raw_path: str,
    uploads_root: Path,
    *,
    max_uncompressed_bytes: int | None = None,
    max_zip_entries: int | None = None,
) -> int | None:
    """Count non-deleted body words in ``word/document.xml`` safely and cheaply.

    Refuses any file outside ``uploads_root`` (including symlink escapes),
    checks zip-bomb limits before decompression, and uses the hardened XML
    parser. Cached per ``(run_id, mtime_ns, size)`` so listing reviews stays
    fast. Returns ``None`` if the file is unavailable, outside the uploads
    root, or unreadable.
    """
    if not raw_path or not str(raw_path).strip():
        return None
    root = uploads_root.resolve()
    try:
        resolved = Path(raw_path).resolve()
    except OSError:
        return None
    if resolved == root or not resolved.is_relative_to(root):
        return None
    if not resolved.is_file():
        return None
    try:
        stat = resolved.stat()
    except OSError:
        return None
    cache_key = (run_id, stat.st_mtime_ns, stat.st_size)
    with _word_cache_lock:
        if cache_key in _word_cache:
            return _word_cache[cache_key]

    resolved_bytes, resolved_entries = resolve_zip_limits(max_uncompressed_bytes, max_zip_entries)
    try:
        with zipfile.ZipFile(resolved, "r") as zf:
            infos = zf.infolist()
            check_zip_limits(infos, resolved_bytes, resolved_entries)
            if "word/document.xml" not in zf.namelist():
                return None
            xml_bytes = zf.read("word/document.xml")
        root_el = etree.fromstring(xml_bytes, parser=safe_xml_parser())
    except (OSError, ValueError, zipfile.BadZipFile, etree.XMLSyntaxError):
        return None

    # Count current (non-deleted) <w:t> nodes only; skip <w:delText> so tracked
    # deletions do not inflate agreement length on our-paper markups.
    words = 0
    for node in root_el.iter(f"{W}t"):
        if node.text:
            words += len(node.text.split())

    with _word_cache_lock:
        if len(_word_cache) >= MAX_WORD_CACHE_ENTRIES:
            oldest = next(iter(_word_cache))
            del _word_cache[oldest]
        _word_cache[cache_key] = words
    return words


def _revision_for_payload(payload_json: str) -> str:
    return hashlib.sha256(payload_json.encode("utf-8")).hexdigest()[:16]


def _extract_flags(manifest: ReviewManifest) -> list[dict[str, Any]]:
    """Return every triageable safety/formatting flag on a review manifest.

    Includes remaining ``invariant_violations`` AND withheld blocking edits in
    ``dropped_edits`` so block-mode reviews never silently report zero flags.
    """
    flags: list[dict[str, Any]] = []
    for idx, inv in enumerate(manifest.invariant_violations):
        kind = str(inv.kind or "").strip()
        meta = PLAIN_FLAG_LABELS.get(kind, {"title": "Safety check flag", "description": ""})
        flags.append(
            {
                "key": f"inv:{idx}",
                "kind": kind,
                "source": "remaining_flag",
                "title": meta["title"],
                "description": meta["description"],
                "paragraph_indices": list(inv.paragraph_indices),
                "detail": inv.detail,
                "in_v1_scorecard": kind in V1_INVARIANT_KINDS,
            }
        )
    for idx, drop in enumerate(manifest.dropped_edits):
        kind = str(drop.kind or "").strip()
        if kind in ALL_INVARIANT_KINDS:
            meta = PLAIN_FLAG_LABELS.get(kind, {"title": "Withheld safety flag", "description": ""})
            flags.append(
                {
                    "key": f"drop:{idx}",
                    "kind": kind,
                    "source": "withheld_edit",
                    "title": meta["title"],
                    "description": meta["description"],
                    "paragraph_indices": [drop.paragraph_index],
                    "detail": drop.detail,
                    "section": drop.section,
                    "in_v1_scorecard": kind in V1_INVARIANT_KINDS,
                }
            )
    return flags


def _deferred_budget_count(manifest: ReviewManifest) -> int:
    return sum(1 for d in manifest.dropped_edits if str(d.kind or "") == DEFERRED_BUDGET_KIND)


# ---------------------------------------------------------------------------
# Pydantic workspace schema (counts & codes only - zero contract text cached)
# ---------------------------------------------------------------------------


class PilotThresholdsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_acceptance_rate: float = 0.7
    max_missed_critical_traps: int = 0
    max_unresolved_invariant_violations: int = 0

    @field_validator("min_acceptance_rate")
    @classmethod
    def _check_rate(cls, v: float) -> float:
        if not math.isfinite(v) or not 0.0 <= v <= 1.0:
            raise ValueError("Acceptance rate target must be between 0% and 100%.")
        return v

    @field_validator("max_missed_critical_traps", "max_unresolved_invariant_violations")
    @classmethod
    def _check_non_neg_int(cls, v: int) -> int:
        if v < 0:
            raise ValueError("Threshold counts cannot be negative.")
        return v


class ManualFlagCountsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: int = Field(default=0, ge=0, le=1000)
    false_alarm: int = Field(default=0, ge=0, le=1000)
    unresolved: int = Field(default=0, ge=0, le=1000)


class PilotDealInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    deal_code: str = Field(min_length=1, max_length=32)
    run_id: str | None = Field(default=None, max_length=128)
    manual_mode: bool = False
    paper_type: Literal["customer_paper", "our_paper"] = "customer_paper"
    word_count: int = Field(default=0, ge=0, le=5_000_000)
    pass_a_completed: bool = False
    edit_grades: dict[str, Literal["accept_as_is", "accept_modified", "reject"]] = Field(
        default_factory=dict
    )
    manual_edit_count: int = Field(default=0, ge=0, le=5000)
    manual_accept_as_is: int = Field(default=0, ge=0, le=5000)
    manual_accept_modified: int = Field(default=0, ge=0, le=5000)
    manual_reject: int = Field(default=0, ge=0, le=5000)
    missed_critical: int = Field(default=0, ge=0, le=1000)
    missed_non_critical: int = Field(default=0, ge=0, le=1000)
    flag_triage: dict[str, Literal["confirmed", "false_alarm", "unresolved"]] = Field(
        default_factory=dict
    )
    manual_flag_counts: dict[str, ManualFlagCountsInput] = Field(default_factory=dict)
    readability_checked: int = Field(default=0, ge=0, le=5000)
    readability_unreadable: int = Field(default=0, ge=0, le=5000)
    minutes_saved_reported: float = Field(default=0.0, ge=0.0, le=100_000.0)
    model_cost_usd_override: float | None = Field(default=None, ge=0.0, le=100_000.0)

    @field_validator("edit_grades")
    @classmethod
    def _cap_edit_grades(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(v) > MAX_EDIT_GRADES:
            raise ValueError(f"At most {MAX_EDIT_GRADES} edit grades are supported per deal.")
        return v

    @field_validator("flag_triage")
    @classmethod
    def _cap_flag_triage(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(v) > MAX_FLAG_TRIAGE:
            raise ValueError(f"At most {MAX_FLAG_TRIAGE} flag triage entries are supported.")
        return v

    @field_validator("manual_flag_counts")
    @classmethod
    def _check_flag_kinds(
        cls, v: dict[str, ManualFlagCountsInput]
    ) -> dict[str, ManualFlagCountsInput]:
        for kind in v:
            if kind not in ALL_INVARIANT_KINDS:
                raise ValueError(f"Unknown flag kind: {kind}")
        return v

    @field_validator("minutes_saved_reported")
    @classmethod
    def _finite_minutes(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("Minutes saved must be a finite number.")
        return v

    @field_validator("model_cost_usd_override")
    @classmethod
    def _finite_cost(cls, v: float | None) -> float | None:
        if v is not None and not math.isfinite(v):
            raise ValueError("Model cost must be a finite number.")
        return v


class PilotWorkspaceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pilot_code: str = Field(default="PILOT-1", min_length=1, max_length=32)
    locked: bool = False
    locked_on: str | None = Field(default=None, max_length=10)
    provider: str = Field(default="", max_length=80)
    model: str = Field(default="", max_length=80)
    playbook_version: str = Field(default="", max_length=80)
    playbook_revision: str = Field(default="", max_length=64)
    thresholds: PilotThresholdsInput = Field(default_factory=PilotThresholdsInput)
    word_check_done: bool = False
    deals: list[PilotDealInput] = Field(default_factory=list)
    expected_revision: str | None = Field(default=None, max_length=64)

    @field_validator("deals")
    @classmethod
    def _cap_deals(cls, v: list[PilotDealInput]) -> list[PilotDealInput]:
        if len(v) > MAX_DEALS:
            raise ValueError("A pilot supports between 3 and 5 deals.")
        return v

    @field_validator("locked_on")
    @classmethod
    def _check_date(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if not _DATE_RE.match(v):
            raise ValueError("Start date must use YYYY-MM-DD format.")
        date.fromisoformat(v)
        return v


def _default_workspace(ctx: ApiContext, playbook_version: str, playbook_rev: str) -> dict[str, Any]:
    eff = ctx.effective_settings()
    return {
        "pilot_code": "PILOT-1",
        "locked": False,
        "locked_on": None,
        "provider": _sanitize_label(eff.provider, "unknown"),
        "model": _sanitize_label(eff.model, "unknown"),
        "playbook_version": _sanitize_label(playbook_version, "v1"),
        "playbook_revision": playbook_rev,
        "thresholds": dict(DEFAULT_THRESHOLDS),
        "word_check_done": False,
        "deals": [],
    }


def _load_workspace_envelope(db: Any) -> tuple[dict[str, Any] | None, str, str]:
    raw = db.get_sync_meta(PILOT_META_KEY, "")
    if not raw:
        return None, "", ""
    try:
        envelope = json.loads(raw)
    except json.JSONDecodeError:
        return None, "", ""
    if not isinstance(envelope, dict) or not isinstance(envelope.get("workspace"), dict):
        return None, "", ""
    revision = str(envelope.get("revision") or _revision_for_payload(raw))
    updated_at = str(envelope.get("updated_at") or "")
    return envelope["workspace"], revision, updated_at


# ---------------------------------------------------------------------------
# Strict v1 scorecard validator (parity-tested with scripts/pilot_scorecard.py)
# ---------------------------------------------------------------------------


def _check_keys(
    obj: dict[str, Any], allowed: set[str], required: set[str], label: str, errors: list[str]
) -> None:
    keys = set(obj)
    for key in sorted(keys - allowed):
        errors.append(f"{label}: unknown field {key!r} is not allowed in a counts-only scorecard")
    for key in sorted(required - keys):
        errors.append(f"{label}: missing required field {key!r}")


def _check_count(obj: dict[str, Any], key: str, label: str, errors: list[str]) -> int:
    value = obj.get(key)
    if not _is_int(value) or value < 0:
        errors.append(f"{label}.{key} must be a non-negative integer count")
        return 0
    return int(value)


def _parse_iso_date(value: Any, label: str, errors: list[str]) -> date | None:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        errors.append(f"{label} must be an ISO date string (YYYY-MM-DD)")
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors.append(f"{label} must be an ISO date string (YYYY-MM-DD)")
        return None


def _validate_v1_invariant_block(
    block: Any, label: str, errors: list[str], allow_by_kind: bool
) -> dict[str, int]:
    counts = {key: 0 for key in _INVARIANT_COUNT_KEYS}
    if not isinstance(block, dict):
        errors.append(f"{label} must be an object")
        return counts
    allowed = _INVARIANT_KEYS if allow_by_kind else _INVARIANT_COUNT_KEYS
    _check_keys(
        block, allowed, set(allowed) - ({"by_kind"} if allow_by_kind else set()), label, errors
    )
    for key in sorted(_INVARIANT_COUNT_KEYS):
        if key in block:
            counts[key] = _check_count(block, key, label, errors)
    if counts["raised"] != counts["confirmed"] + counts["false_alarm"] + counts["unresolved"]:
        errors.append(
            f"{label}: raised must equal confirmed + false_alarm + unresolved "
            f"({counts['raised']} != {counts['confirmed']} + {counts['false_alarm']} "
            f"+ {counts['unresolved']})"
        )
    if allow_by_kind:
        by_kind = block.get("by_kind")
        if not isinstance(by_kind, dict):
            errors.append(f"{label}.by_kind must be an object keyed by invariant kind")
        else:
            kind_counts = {key: 0 for key in _INVARIANT_COUNT_KEYS}
            for kind, kind_block in sorted(by_kind.items()):
                if kind not in V1_INVARIANT_KINDS:
                    errors.append(f"{label}.by_kind: unknown invariant kind {kind!r}")
                    continue
                sub = _validate_v1_invariant_block(
                    kind_block, f"{label}.by_kind.{kind}", errors, allow_by_kind=False
                )
                for key in kind_counts:
                    kind_counts[key] += sub[key]
            if by_kind:
                for key in sorted(_INVARIANT_COUNT_KEYS):
                    if kind_counts[key] != counts[key]:
                        errors.append(
                            f"{label}.by_kind: {key} sums to {kind_counts[key]} across "
                            f"kinds but the block total is {counts[key]}"
                        )
            elif counts["raised"] != 0:
                errors.append(f"{label}.by_kind is empty but raised is {counts['raised']}")
    return counts


def validate_v1_scorecard(data: Any) -> list[str]:
    """Validate a counts-only v1 scorecard dict (matches scripts/pilot_scorecard.py)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["scorecard must be a JSON object"]

    _check_keys(data, _TOP_KEYS, _TOP_REQUIRED, "scorecard", errors)
    if data.get("schema_version") != 1:
        errors.append("scorecard.schema_version must be 1")
    pilot_code = data.get("pilot_code")
    if not isinstance(pilot_code, str) or not _CODE_RE.match(pilot_code):
        errors.append(
            "Pilot code must start with a letter or number (letters, numbers, _ or - only, max 32 chars)."
        )
    if "synthetic_example" in data and not isinstance(data["synthetic_example"], bool):
        errors.append("scorecard.synthetic_example must be a boolean when present")
    for key, label in (
        ("provider", "Provider"),
        ("model", "Model"),
        ("playbook_version", "Playbook version"),
    ):
        value = data.get(key)
        if not isinstance(value, str) or not _LABEL_RE.match(value):
            errors.append(
                f"{label} must be a short label (letters, digits, spaces, . _ / : # + -, max 80 chars)."
            )
    recorded_on = _parse_iso_date(data.get("recorded_on"), "scorecard.recorded_on", errors)
    thresholds_on = _parse_iso_date(
        data.get("thresholds_recorded_on"), "scorecard.thresholds_recorded_on", errors
    )
    if recorded_on is not None and thresholds_on is not None and thresholds_on > recorded_on:
        errors.append("Test start date cannot be after today's report date.")

    thresholds = data.get("thresholds")
    if not isinstance(thresholds, dict):
        errors.append("scorecard.thresholds must be an object")
    else:
        _check_keys(thresholds, _THRESHOLD_KEYS, _THRESHOLD_KEYS, "scorecard.thresholds", errors)
        rate = thresholds.get("min_acceptance_rate")
        if not _is_finite_number(rate) or not 0 <= float(rate) <= 1:
            errors.append("Acceptance rate target must be between 0 and 1.")
        for key in ("max_missed_critical_traps", "max_unresolved_invariant_violations"):
            if key in thresholds:
                _check_count(thresholds, key, "scorecard.thresholds", errors)

    deals = data.get("deals")
    if not isinstance(deals, list):
        errors.append("scorecard.deals must be a list")
        return errors
    if not 3 <= len(deals) <= 5:
        errors.append(f"Add 3 to 5 deals to complete a pilot (currently {len(deals)}).")
    seen_codes: set[str] = set()
    paper_types: set[str] = set()
    total_edits = 0
    for index, deal in enumerate(deals):
        label = f"Deal {index + 1}"
        if not isinstance(deal, dict):
            errors.append(f"{label} must be an object")
            continue
        _check_keys(deal, _DEAL_KEYS, _DEAL_KEYS, f"scorecard.deals[{index}]", errors)
        code = deal.get("deal_code")
        if not isinstance(code, str) or not _CODE_RE.match(code):
            errors.append(
                f"{label}: nickname must use letters, numbers, _ or - only (max 32 chars, e.g., D1)."
            )
        elif code in seen_codes:
            errors.append(f"{label}: nickname {code!r} is used more than once.")
        else:
            seen_codes.add(code)
            label = code
        paper = deal.get("paper_type")
        if paper not in PAPER_TYPES:
            errors.append(f"{label}: paper type must be customer_paper or our_paper.")
        else:
            paper_types.add(str(paper))
        _check_count(deal, "word_count", label, errors)
        edit_count = _check_count(deal, "edit_count", label, errors)
        total_edits += edit_count

        dispositions = deal.get("dispositions")
        if not isinstance(dispositions, dict):
            errors.append(f"{label}: edit grades are missing.")
        else:
            _check_keys(
                dispositions, _DISPOSITION_KEYS, _DISPOSITION_KEYS, f"{label}.dispositions", errors
            )
            disp_total = sum(
                _check_count(dispositions, key, f"{label}.dispositions", errors)
                for key in sorted(_DISPOSITION_KEYS)
                if key in dispositions
            )
            if disp_total != edit_count:
                errors.append(f"{label}: {disp_total} of {edit_count} edits graded.")

        missed = deal.get("missed_traps")
        if not isinstance(missed, dict):
            errors.append(f"{label}: missed risk counts are missing.")
        else:
            _check_keys(
                missed, _MISSED_TRAP_KEYS, _MISSED_TRAP_KEYS, f"{label}.missed_traps", errors
            )
            for key in sorted(_MISSED_TRAP_KEYS & set(missed)):
                _check_count(missed, key, f"{label}.missed_traps", errors)

        _validate_v1_invariant_block(
            deal.get("invariant_violations"),
            f"{label}.invariant_violations",
            errors,
            allow_by_kind=True,
        )

        readability = deal.get("readability_spot_checks")
        if not isinstance(readability, dict):
            errors.append(f"{label}: formatting check counts are missing.")
        else:
            _check_keys(
                readability,
                _READABILITY_KEYS,
                _READABILITY_KEYS,
                f"{label}.readability_spot_checks",
                errors,
            )
            checked = _check_count(
                readability, "checked", f"{label}.readability_spot_checks", errors
            )
            unreadable = _check_count(
                readability, "unreadable", f"{label}.readability_spot_checks", errors
            )
            if unreadable > checked:
                errors.append(
                    f"{label}: formatting spots reading awkwardly ({unreadable}) cannot exceed spots checked ({checked})."
                )

        minutes = deal.get("minutes_saved_reported")
        if not _is_finite_number(minutes) or float(minutes) < 0:
            errors.append(f"{label}: estimated minutes saved must be a non-negative number.")
        cost = deal.get("model_cost_usd")
        if not _is_finite_number(cost) or float(cost) < 0:
            errors.append(f"{label}: AI cost must be a non-negative number.")

    if len(deals) >= 3 and paper_types != set(PAPER_TYPES):
        errors.append(
            "Include at least one deal on their template and at least one on our template."
        )
    if isinstance(deals, list) and deals and total_edits == 0:
        errors.append("No proposed edits were found across the selected deals.")
    return errors


def _build_export_payload(
    workspace: dict[str, Any],
    manifests_by_id: dict[str, ReviewManifest],
    current_playbook_revision: str,
) -> dict[str, Any]:
    today = _today_iso()
    locked_on = workspace.get("locked_on") or today
    thresholds = workspace.get("thresholds") or dict(DEFAULT_THRESHOLDS)

    readiness_issues: list[str] = []
    warnings: list[str] = []
    mock_deals: list[str] = []
    incomplete_deals: list[str] = []
    mismatched_deals: list[str] = []
    missing_word_count_deals: list[str] = []
    missing_run_deals: list[str] = []
    ungraded_deal_notes: list[str] = []
    unresolved_all_kinds = 0
    extended_totals = {
        kind: {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
        for kind in EXTENDED_INVARIANT_KINDS
    }
    extended_total_counts = {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
    total_deferred_budget = 0

    if not workspace.get("locked"):
        readiness_issues.append("Lock your test rules in Step 1 before finalizing the report.")
    if not workspace.get("word_check_done"):
        readiness_issues.append(
            "Confirm in Step 2 that you opened one redlined copy and one customer-ready copy in Microsoft Word."
        )
    if (
        workspace.get("locked")
        and workspace.get("playbook_revision")
        and current_playbook_revision
        and workspace["playbook_revision"] != current_playbook_revision
    ):
        warnings.append(
            "Your Playbook changed after you locked the test rules. Treat results as exploratory or start a new pilot."
        )

    scorecard_deals: list[dict[str, Any]] = []
    all_flag_totals = {
        kind: {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
        for kind in ALL_INVARIANT_KINDS
    }
    v1_flag_totals = {
        kind: {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
        for kind in V1_INVARIANT_KINDS
    }
    v1_totals = {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
    deal_rows_for_ui: list[dict[str, Any]] = []

    raw_deals = workspace.get("deals") or []
    for raw_deal in raw_deals:
        code = str(raw_deal.get("deal_code") or "").strip() or "D?"
        paper_type = str(raw_deal.get("paper_type") or "customer_paper")
        word_count = int(raw_deal.get("word_count") or 0)
        if word_count <= 0:
            missing_word_count_deals.append(code)

        run_id = raw_deal.get("run_id")
        manual_mode = bool(raw_deal.get("manual_mode")) or not run_id
        manifest = manifests_by_id.get(run_id) if (run_id and not manual_mode) else None

        if not manual_mode and manifest is None:
            missing_run_deals.append(code)
            readiness_issues.append(
                f"{code}: the linked review was deleted from Contracts. Re-link it or switch to manual counts."
            )
            continue

        if manifest is not None:
            run_provider = (manifest.usage.provider or "").lower()
            run_model = _sanitize_label(manifest.usage.model or "", "unknown")
            run_pb_ver = _sanitize_label(manifest.playbook_version or "", "v1")
            if run_provider == "mock" or "mock" in run_model.lower():
                mock_deals.append(code)
            if manifest.review_status == "incomplete" or len(manifest.failed_batches) > 0:
                incomplete_deals.append(code)
            ws_provider = _sanitize_label(workspace.get("provider") or "", "").lower()
            ws_model = _sanitize_label(workspace.get("model") or "", "")
            ws_pb_ver = _sanitize_label(workspace.get("playbook_version") or "", "")
            if workspace.get("locked") and (
                (ws_provider and run_provider and run_provider != ws_provider)
                or (ws_model and run_model and run_model != ws_model)
                or (ws_pb_ver and run_pb_ver and run_pb_ver != ws_pb_ver)
            ):
                mismatched_deals.append(code)

            edit_count = len(manifest.records)
            grades = raw_deal.get("edit_grades") or {}
            accept_as_is = 0
            accept_modified = 0
            reject = 0
            ungraded = 0
            for idx in range(edit_count):
                g = grades.get(str(idx))
                if g == "accept_as_is":
                    accept_as_is += 1
                elif g == "accept_modified":
                    accept_modified += 1
                elif g == "reject":
                    reject += 1
                else:
                    ungraded += 1
            if ungraded > 0:
                ungraded_deal_notes.append(f"{code} ({ungraded} of {edit_count} edits left)")
            if not raw_deal.get("pass_a_completed"):
                readiness_issues.append(
                    f"{code}: finish Step 3's blind first pass before finalizing."
                )

            flags = _extract_flags(manifest)
            triage_map = raw_deal.get("flag_triage") or {}
            deal_v1_by_kind: dict[str, dict[str, int]] = {}
            deal_v1_sum = {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
            deal_ext_unresolved = 0
            for fl in flags:
                kind = fl["kind"]
                if kind not in ALL_INVARIANT_KINDS:
                    continue
                status = triage_map.get(fl["key"], "unresolved")
                if status not in ("confirmed", "false_alarm", "unresolved"):
                    status = "unresolved"
                all_flag_totals[kind]["raised"] += 1
                all_flag_totals[kind][status] += 1
                if status == "unresolved":
                    unresolved_all_kinds += 1
                if kind in V1_INVARIANT_KINDS:
                    entry = deal_v1_by_kind.setdefault(
                        kind, {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
                    )
                    entry["raised"] += 1
                    entry[status] += 1
                    deal_v1_sum["raised"] += 1
                    deal_v1_sum[status] += 1
                    v1_flag_totals[kind]["raised"] += 1
                    v1_flag_totals[kind][status] += 1
                    v1_totals["raised"] += 1
                    v1_totals[status] += 1
                else:
                    extended_totals[kind]["raised"] += 1
                    extended_totals[kind][status] += 1
                    extended_total_counts["raised"] += 1
                    extended_total_counts[status] += 1
                    if status == "unresolved":
                        deal_ext_unresolved += 1

            total_deferred_budget += _deferred_budget_count(manifest)
            cost_override = raw_deal.get("model_cost_usd_override")
            cost_usd = (
                float(cost_override)
                if cost_override is not None
                else float(manifest.usage.estimated_cost_usd or 0.0)
            )
            if (
                cost_override is None
                and getattr(manifest.usage, "cost_source", "unknown") == "unknown"
                and cost_usd == 0.0
            ):
                warnings.append(
                    f"{code}: AI cost is unknown from this run. Enter the actual bill amount in Step 3 if you want exact spend."
                )
        else:
            edit_count = int(raw_deal.get("manual_edit_count") or 0)
            accept_as_is = int(raw_deal.get("manual_accept_as_is") or 0)
            accept_modified = int(raw_deal.get("manual_accept_modified") or 0)
            reject = int(raw_deal.get("manual_reject") or 0)
            deal_v1_by_kind = {}
            deal_v1_sum = {"raised": 0, "confirmed": 0, "false_alarm": 0, "unresolved": 0}
            deal_ext_unresolved = 0
            manual_flags = raw_deal.get("manual_flag_counts") or {}
            for kind, fc in sorted(manual_flags.items()):
                if kind not in ALL_INVARIANT_KINDS:
                    continue
                conf = int(fc.get("confirmed") or 0)
                fa = int(fc.get("false_alarm") or 0)
                unr = int(fc.get("unresolved") or 0)
                raised = conf + fa + unr
                if raised == 0:
                    continue
                all_flag_totals[kind]["raised"] += raised
                all_flag_totals[kind]["confirmed"] += conf
                all_flag_totals[kind]["false_alarm"] += fa
                all_flag_totals[kind]["unresolved"] += unr
                unresolved_all_kinds += unr
                if kind in V1_INVARIANT_KINDS:
                    deal_v1_by_kind[kind] = {
                        "raised": raised,
                        "confirmed": conf,
                        "false_alarm": fa,
                        "unresolved": unr,
                    }
                    deal_v1_sum["raised"] += raised
                    deal_v1_sum["confirmed"] += conf
                    deal_v1_sum["false_alarm"] += fa
                    deal_v1_sum["unresolved"] += unr
                    v1_flag_totals[kind]["raised"] += raised
                    v1_flag_totals[kind]["confirmed"] += conf
                    v1_flag_totals[kind]["false_alarm"] += fa
                    v1_flag_totals[kind]["unresolved"] += unr
                    v1_totals["raised"] += raised
                    v1_totals["confirmed"] += conf
                    v1_totals["false_alarm"] += fa
                    v1_totals["unresolved"] += unr
                else:
                    extended_totals[kind]["raised"] += raised
                    extended_totals[kind]["confirmed"] += conf
                    extended_totals[kind]["false_alarm"] += fa
                    extended_totals[kind]["unresolved"] += unr
                    extended_total_counts["raised"] += raised
                    extended_total_counts["confirmed"] += conf
                    extended_total_counts["false_alarm"] += fa
                    extended_total_counts["unresolved"] += unr
                    deal_ext_unresolved += unr
            cost_usd = float(raw_deal.get("model_cost_usd_override") or 0.0)

        missed_crit = int(raw_deal.get("missed_critical") or 0)
        missed_non_crit = int(raw_deal.get("missed_non_critical") or 0)
        read_checked = int(raw_deal.get("readability_checked") or 0)
        read_unreadable = int(raw_deal.get("readability_unreadable") or 0)
        minutes_saved = float(raw_deal.get("minutes_saved_reported") or 0.0)

        deal_entry = {
            "deal_code": code,
            "paper_type": paper_type,
            "word_count": word_count,
            "edit_count": edit_count,
            "dispositions": {
                "accept_as_is": accept_as_is,
                "accept_modified": accept_modified,
                "reject": reject,
            },
            "missed_traps": {
                "critical": missed_crit,
                "non_critical": missed_non_crit,
            },
            "invariant_violations": {
                "raised": deal_v1_sum["raised"],
                "confirmed": deal_v1_sum["confirmed"],
                "false_alarm": deal_v1_sum["false_alarm"],
                "unresolved": deal_v1_sum["unresolved"],
                "by_kind": deal_v1_by_kind,
            },
            "readability_spot_checks": {
                "checked": read_checked,
                "unreadable": read_unreadable,
            },
            "minutes_saved_reported": round(minutes_saved, 2),
            "model_cost_usd": round(cost_usd, 4),
        }
        scorecard_deals.append(deal_entry)
        accepted = accept_as_is + accept_modified
        deal_rows_for_ui.append(
            {
                "deal_code": code,
                "paper_type": paper_type,
                "word_count": word_count,
                "edit_count": edit_count,
                "accept_as_is": accept_as_is,
                "accept_modified": accept_modified,
                "reject": reject,
                "accepted_rate": accepted / edit_count if edit_count else 0.0,
                "missed_critical": missed_crit,
                "missed_non_critical": missed_non_crit,
                "flags_unresolved": deal_v1_sum["unresolved"] + deal_ext_unresolved,
                "minutes_saved_reported": round(minutes_saved, 2),
                "model_cost_usd": round(cost_usd, 4),
            }
        )

    if ungraded_deal_notes:
        readiness_issues.append("Finish grading edits on: " + ", ".join(ungraded_deal_notes) + ".")
    if missing_word_count_deals:
        readiness_issues.append(
            "Enter word counts (greater than 0) for: " + ", ".join(missing_word_count_deals) + "."
        )
    if mock_deals:
        readiness_issues.append(
            "Simulated rehearsal runs cannot count as real pilot evidence: "
            + ", ".join(mock_deals)
            + "."
        )
    if incomplete_deals:
        readiness_issues.append(
            "Incomplete reviews with failed batches cannot be scored: "
            + ", ".join(incomplete_deals)
            + "."
        )
    if mismatched_deals:
        warnings.append(
            "These deals used a different AI model or Playbook version than Step 1's locked setup: "
            + ", ".join(mismatched_deals)
            + "."
        )
    if extended_total_counts["unresolved"] > 0:
        readiness_issues.append(
            f"Resolve {extended_total_counts['unresolved']} additional safety check flag(s) in Step 3 before finalizing."
        )
    if total_deferred_budget > 0:
        warnings.append(
            f"{total_deferred_budget} proposed edit(s) were held back automatically by the document-length limit and are not counted in missed risks."
        )

    scorecard: dict[str, Any] = {
        "schema_version": 1,
        "pilot_code": str(workspace.get("pilot_code") or "PILOT-1").strip(),
        "recorded_on": today,
        "thresholds_recorded_on": str(locked_on),
        "provider": _sanitize_label(str(workspace.get("provider") or ""), "unknown"),
        "model": _sanitize_label(str(workspace.get("model") or ""), "unknown"),
        "playbook_version": _sanitize_label(str(workspace.get("playbook_version") or ""), "v1"),
        "thresholds": {
            "min_acceptance_rate": float(thresholds.get("min_acceptance_rate", 0.7)),
            "max_missed_critical_traps": int(thresholds.get("max_missed_critical_traps", 0)),
            "max_unresolved_invariant_violations": int(
                thresholds.get("max_unresolved_invariant_violations", 0)
            ),
        },
        "deals": scorecard_deals,
    }

    errors = validate_v1_scorecard(scorecard)
    v1_valid = len(errors) == 0

    total_edits = sum(int(d["edit_count"]) for d in scorecard_deals)
    accept_as_is_total = sum(int(d["dispositions"]["accept_as_is"]) for d in scorecard_deals)
    accept_modified_total = sum(int(d["dispositions"]["accept_modified"]) for d in scorecard_deals)
    reject_total = sum(int(d["dispositions"]["reject"]) for d in scorecard_deals)
    accepted_total = accept_as_is_total + accept_modified_total
    acceptance_rate = accepted_total / total_edits if total_edits else 0.0
    missed_critical_total = sum(int(d["missed_traps"]["critical"]) for d in scorecard_deals)
    missed_non_critical_total = sum(int(d["missed_traps"]["non_critical"]) for d in scorecard_deals)
    read_checked_total = sum(int(d["readability_spot_checks"]["checked"]) for d in scorecard_deals)
    read_unreadable_total = sum(
        int(d["readability_spot_checks"]["unreadable"]) for d in scorecard_deals
    )
    minutes_total = round(sum(float(d["minutes_saved_reported"]) for d in scorecard_deals), 2)
    cost_total = round(sum(float(d["model_cost_usd"]) for d in scorecard_deals), 4)
    total_words = sum(int(d["word_count"]) for d in scorecard_deals)

    all_raised = v1_totals["raised"] + extended_total_counts["raised"]
    all_false_alarm = v1_totals["false_alarm"] + extended_total_counts["false_alarm"]
    gate_acceptance = acceptance_rate >= float(scorecard["thresholds"]["min_acceptance_rate"])
    gate_missed = missed_critical_total <= int(scorecard["thresholds"]["max_missed_critical_traps"])
    gate_unresolved = unresolved_all_kinds <= int(
        scorecard["thresholds"]["max_unresolved_invariant_violations"]
    )
    all_gates_pass = gate_acceptance and gate_missed and gate_unresolved

    if not v1_valid or readiness_issues:
        verdict = "NOT_YET_READY"
    elif all_gates_pass:
        verdict = "PASS"
    else:
        verdict = "NEEDS_WORK"

    # Build strictly counts-only notes for the 4 newer safety-check kinds.
    additional_flag_notes: list[dict[str, Any]] = []
    for kind in EXTENDED_INVARIANT_KINDS:
        row = extended_totals[kind]
        if row["raised"] > 0:
            additional_flag_notes.append(
                {
                    "kind": kind,
                    "label": PLAIN_FLAG_LABELS[kind]["title"],
                    "raised": row["raised"],
                    "confirmed": row["confirmed"],
                    "false_alarm": row["false_alarm"],
                    "unresolved": row["unresolved"],
                }
            )

    verdict_label = (
        "PASS"
        if verdict == "PASS"
        else "NEEDS WORK"
        if verdict == "NEEDS_WORK"
        else "NOT YET READY"
    )
    hours_saved = minutes_total / 60.0

    # Plain-English Executive Summary (counts only - zero text/names/filenames/values)
    exec_lines = [
        f"Rulebook Pilot Summary ({scorecard['pilot_code']}) - {verdict_label}",
        f"Tested on {len(scorecard_deals)} closed deal(s) ({total_words:,} words total), locked {scorecard['thresholds_recorded_on']}.",
        f"AI setup: {scorecard['provider']} / {scorecard['model']} (Playbook {scorecard['playbook_version']}).",
        "",
        f"- Edits accepted (as-is or minor tweak): {acceptance_rate:.1%} ({accepted_total} of {total_edits}) [target: {scorecard['thresholds']['min_acceptance_rate']:.0%}+]",
        f"- Critical risks missed: {missed_critical_total} [target: {scorecard['thresholds']['max_missed_critical_traps']} max]",
        f"- Unresolved safety/formatting flags (all 8 checks): {unresolved_all_kinds} [target: {scorecard['thresholds']['max_unresolved_invariant_violations']} max]",
        f"- Estimated lawyer time saved (self-reported): {minutes_total:g} min (~{hours_saved:.1f} hrs)",
        f"- Total AI model spend: ${cost_total:.2f}",
    ]
    if additional_flag_notes:
        exec_lines += [
            "",
            f"Note: {extended_total_counts['raised']} additional safety check flag(s) were reviewed and counted in the verdict above. "
            "The standard JSON scorecard format excludes those newer check categories, so keep this summary alongside the JSON file.",
        ]
    if warnings:
        exec_lines += ["", "Notes:"] + [f"- {w}" for w in warnings]
    exec_lines += [
        "",
        "Privacy check: counts only. No contract text, party names, filenames, or deal values are included.",
    ]
    executive_summary = "\n".join(exec_lines)

    # Lawyer-friendly Markdown summary (also counts-only, never embeds detail strings)
    md_lines = [
        f"# Rulebook Pilot Summary: {scorecard['pilot_code']}",
        "",
        f"**Overall result: {verdict_label}**",
        "",
        "| Setting | Value |",
        "| :--- | :--- |",
        f"| Report date | {scorecard['recorded_on']} |",
        f"| Rules locked on | {scorecard['thresholds_recorded_on']} |",
        f"| AI provider & model | {scorecard['provider']} / {scorecard['model']} |",
        f"| Playbook version | {scorecard['playbook_version']} |",
        f"| Closed deals tested | {len(scorecard_deals)} |",
        "",
        "## Pass / fail summary",
        "",
        "| Check | Actual | Target | Result |",
        "| :--- | :--- | :--- | :--- |",
        f"| Edits accepted | {acceptance_rate:.1%} ({accepted_total} of {total_edits}) | At least {scorecard['thresholds']['min_acceptance_rate']:.0%} | {'PASS' if gate_acceptance else 'FAIL'} |",
        f"| Critical risks missed | {missed_critical_total} | At most {scorecard['thresholds']['max_missed_critical_traps']} | {'PASS' if gate_missed else 'FAIL'} |",
        f"| Unresolved flags (all 8 checks) | {unresolved_all_kinds} | At most {scorecard['thresholds']['max_unresolved_invariant_violations']} | {'PASS' if gate_unresolved else 'FAIL'} |",
        "",
    ]
    if additional_flag_notes:
        md_lines += [
            "> **Important:** This pilot included "
            f"{extended_total_counts['raised']} additional safety check flag(s) "
            f"({extended_total_counts['unresolved']} unresolved). Those are included in the "
            "verdict above, but omitted from the legacy v1 JSON scorecard schema.",
            "",
        ]
    md_lines += [
        "## Deal-by-deal counts",
        "",
        "| Deal | Template side | Words | Edits | Keep as-is | Keep w/ tweak | Reject | Missed critical | Missed minor | Min saved (reported) | AI cost |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for d in scorecard_deals:
        side = "Their template" if d["paper_type"] == "customer_paper" else "Our template"
        disp = d["dispositions"]
        mt = d["missed_traps"]
        md_lines.append(
            f"| {d['deal_code']} | {side} | {int(d['word_count']):,} | {int(d['edit_count'])} "
            f"| {int(disp['accept_as_is'])} | {int(disp['accept_modified'])} | {int(disp['reject'])} "
            f"| {int(mt['critical'])} | {int(mt['non_critical'])} "
            f"| {float(d['minutes_saved_reported']):g} | ${float(d['model_cost_usd']):.2f} |"
        )
    md_lines += [
        f"| **Total** | | **{total_words:,}** | **{total_edits}** "
        f"| **{accept_as_is_total}** | **{accept_modified_total}** | **{reject_total}** "
        f"| **{missed_critical_total}** | **{missed_non_critical_total}** "
        f"| **{minutes_total:g}** | **${cost_total:.2f}** |",
        "",
        f"Word formatting spot checks: {read_unreadable_total} read awkwardly of {read_checked_total} checked.",
        "",
        "## Safety & formatting flags",
        "",
        "| Check | Raised | Real issue | False alarm | Still unsure |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for kind in ALL_INVARIANT_KINDS:
        row = all_flag_totals[kind]
        if row["raised"] > 0 or kind in V1_INVARIANT_KINDS:
            md_lines.append(
                f"| {PLAIN_FLAG_LABELS[kind]['title']} | {row['raised']} "
                f"| {row['confirmed']} | {row['false_alarm']} | {row['unresolved']} |"
            )
    md_lines += [
        "",
        f"False-alarm rate across all raised flags: "
        f"{(all_false_alarm / all_raised):.1%} ({all_false_alarm} of {all_raised})."
        if all_raised
        else "False-alarm rate across all raised flags: no flags raised.",
        "",
        "Counts only: no contract text, party names, filenames, or deal values appear in this report.",
        "",
    ]

    totals = {
        "deals": len(scorecard_deals),
        "word_count": total_words,
        "edit_count": total_edits,
        "accept_as_is": accept_as_is_total,
        "accept_modified": accept_modified_total,
        "reject": reject_total,
        "accepted_count": accepted_total,
        "acceptance_rate": acceptance_rate,
        "missed_critical": missed_critical_total,
        "missed_non_critical": missed_non_critical_total,
        "unresolved_all_flags": unresolved_all_kinds,
        "v1_flags": v1_totals,
        "extended_flags": extended_total_counts,
        "all_flags_raised": all_raised,
        "all_flags_false_alarm": all_false_alarm,
        "readability_checked": read_checked_total,
        "readability_unreadable": read_unreadable_total,
        "minutes_saved_reported": minutes_total,
        "model_cost_usd": cost_total,
        "deferred_budget_edits": total_deferred_budget,
        "verdicts": {
            "acceptance_rate": gate_acceptance,
            "missed_critical_traps": gate_missed,
            "unresolved_invariant_violations": gate_unresolved,
        },
        "deal_rows": deal_rows_for_ui,
    }

    return {
        "valid": v1_valid and len(readiness_issues) == 0,
        "v1_scorecard_valid": v1_valid,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "errors": errors,
        "readiness_issues": readiness_issues,
        "warnings": warnings,
        "scorecard": scorecard,
        "totals": totals,
        "extended_flags": extended_totals,
        "additional_flag_notes": additional_flag_notes,
        "markdown": "\n".join(md_lines),
        "executive_summary": executive_summary,
    }


def build_pilot_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/pilot")
    def get_pilot() -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        pb_rev = _playbook_revision(playbook)
        with ctx.open_db() as db:
            stored, revision, updated_at = _load_workspace_envelope(db)
            manifests = db.list_manifests()
            reviews_out: list[dict[str, Any]] = []
            for m in manifests:
                word_count = _count_docx_words(
                    m.run_id,
                    m.source_docx,
                    ctx.uploads_root,
                    max_uncompressed_bytes=ctx.cfg.max_docx_uncompressed_bytes,
                    max_zip_entries=ctx.cfg.max_docx_zip_entries,
                )
                flags = _extract_flags(m)
                ai_exists = Path(m.output_docx).exists()
                ready_path = _resolve_ready_path(m, db, ctx.uploads_root)
                reviews_out.append(
                    {
                        "run_id": m.run_id,
                        "created_at": m.created_at,
                        "source_name": Path(m.source_docx).name,
                        "paper_type": m.paper_type,
                        "word_count": word_count,
                        "edit_count": len(m.records),
                        "provider": m.usage.provider or "",
                        "model": m.usage.model or "",
                        "playbook_version": m.playbook_version or "",
                        "review_status": m.review_status,
                        "failed_batch_count": len(m.failed_batches),
                        "estimated_cost_usd": float(m.usage.estimated_cost_usd or 0.0),
                        "cost_source": m.usage.cost_source or "unknown",
                        "flag_count": len(flags),
                        "flags": flags,
                        "deferred_budget_count": _deferred_budget_count(m),
                        "has_ai_docx": ai_exists,
                        "has_ready_docx": ready_path is not None or ai_exists,
                        "is_mock": (m.usage.provider or "").lower() == "mock"
                        or "mock" in (m.usage.model or "").lower(),
                    }
                )

        workspace = stored or _default_workspace(ctx, playbook.version, pb_rev)
        playbook_changed = bool(
            workspace.get("locked")
            and workspace.get("playbook_revision")
            and workspace["playbook_revision"] != pb_rev
        )
        eff = ctx.effective_settings()
        return {
            "workspace": workspace,
            "revision": revision,
            "updated_at": updated_at,
            "playbook_changed": playbook_changed,
            "defaults": {
                "provider": _sanitize_label(eff.provider, "unknown"),
                "model": _sanitize_label(eff.model, "unknown"),
                "playbook_version": _sanitize_label(playbook.version, "v1"),
                "playbook_revision": pb_rev,
                "rule_count": len(playbook.rules),
                "today": _today_iso(),
            },
            "reviews": reviews_out,
            "flag_labels": PLAIN_FLAG_LABELS,
        }

    @router.put("/api/pilot")
    async def save_pilot(request: Request, payload: PilotWorkspaceInput) -> dict[str, Any]:
        raw_body = await request.body()
        if len(raw_body) > MAX_WORKSPACE_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Pilot workspace data is too large. Keep only deal codes and counts.",
            )
        if_match = (request.headers.get("if-match") or "").strip().strip('"')
        if if_match.startswith("W/"):
            if_match = if_match[2:].strip().strip('"')
        expected = payload.expected_revision or if_match

        workspace_dict = payload.model_dump(mode="json", exclude={"expected_revision"})
        encoded_ws = json.dumps(
            workspace_dict, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        now = _utc_now()
        new_rev = _revision_for_payload(f"{now}:{encoded_ws}")
        envelope = {"revision": new_rev, "updated_at": now, "workspace": workspace_dict}
        envelope_json = json.dumps(envelope, separators=(",", ":"), allow_nan=False)

        with ctx.playbook_lock, ctx.open_db() as db:
            existing, current_rev, _ = _load_workspace_envelope(db)
            if existing is not None and expected and current_rev != expected:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Another browser tab or teammate updated this pilot. "
                        "Reload the page to get the latest grading before saving."
                    ),
                )
            db.set_sync_meta(PILOT_META_KEY, envelope_json)

        return {"revision": new_rev, "updated_at": now, "workspace": workspace_dict}

    @router.delete("/api/pilot")
    def reset_pilot() -> dict[str, Any]:
        with ctx.playbook_lock, ctx.open_db() as db:
            db.delete_sync_meta(PILOT_META_KEY)
        return {"deleted": True}

    @router.post("/api/pilot/export")
    def export_pilot() -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        pb_rev = _playbook_revision(playbook)
        with ctx.open_db() as db:
            stored, _, _ = _load_workspace_envelope(db)
            manifests = db.list_manifests()
        workspace = stored or _default_workspace(ctx, playbook.version, pb_rev)
        manifests_by_id = {m.run_id: m for m in manifests}
        return _build_export_payload(workspace, manifests_by_id, pb_rev)

    return router
