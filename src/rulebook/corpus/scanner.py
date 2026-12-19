"""Scan deal folders into chronological Initial -> Negotiation Rounds -> Final triplets."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

from rulebook.models import DealFile, DealFileRole, DealTriplet
from rulebook.ooxml.parser import parse_document

# Date patterns commonly found in legal agreement filenames:
# e.g. 2026.03.17, 10.31.2024, 11-14-2024, 27_11_24, 02.May.25, 9.5.25
MONTH_MAP = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

YMD_RE = re.compile(r"(?<!\d)(20\d{2})[.\-_](\d{1,2})[.\-_](\d{1,2})(?!\d)")
NUMERIC_DMY_MDY_RE = re.compile(r"(?<!\d)(\d{1,2})[.\-_](\d{1,2})[.\-_](20\d{2}|\d{2})(?!\d)")
NAMED_MONTH_RE = re.compile(r"(?<!\d)(\d{1,2})[.\-_]([A-Za-z]{3,9})[.\-_](20\d{2}|\d{2})(?!\d)")


def parse_date_from_filename(filename: str) -> str | None:
    """Extract an ISO-8601 YYYY-MM-DD date hint from a contract filename, if present."""
    m = YMD_RE.search(filename)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"

    m_named = NAMED_MONTH_RE.search(filename)
    if m_named:
        d = int(m_named.group(1))
        mo_named = MONTH_MAP.get(m_named.group(2)[:3].lower())
        y_raw = int(m_named.group(3))
        y = y_raw if y_raw >= 100 else 2000 + y_raw
        if mo_named and 1 <= d <= 31:
            return f"{y:04d}-{mo_named:02d}-{d:02d}"

    matches = list(NUMERIC_DMY_MDY_RE.finditer(filename))
    for match in reversed(matches):
        a, b, y_raw = int(match.group(1)), int(match.group(2)), int(match.group(3))
        y = y_raw if y_raw >= 100 else 2000 + y_raw
        if not (2015 <= y <= 2035):
            continue
        # Disambiguate MM.DD vs DD.MM
        if a > 12 and 1 <= b <= 12:
            mo, d = b, a
        elif b > 12 and 1 <= a <= 12 or 1 <= a <= 12 and 1 <= b <= 31:
            mo, d = a, b
        else:
            continue
        return f"{y:04d}-{mo:02d}-{d:02d}"

    return None


def _classify_file(
    filename: str,
    ext: str,
    paper_type: Literal["customer_paper", "our_paper", "template", "unknown"],
    tracked_count: int,
    comment_count: int,
    extra_our_markers: tuple[str, ...] = (),
) -> DealFileRole:
    low = filename.lower()
    if ext == ".pdf":
        if any(k in low for k in ("comparison", "vs.")):
            return DealFileRole.ADDENDUM
        return DealFileRole.EXECUTED_PDF

    if (
        any(k in low for k in ("redundant", "annex", "baa ", "dpa", "addendum"))
        and "saas agreement" not in low
    ):
        return DealFileRole.ADDENDUM

    if (
        ("final" in low or ("clean" in low and "6.9.25" not in low))
        and tracked_count == 0
        and comment_count == 0
    ):
        return DealFileRole.CLEAN_FINAL

    if "internal" in low:
        return DealFileRole.INTERNAL_REVIEW

    our_markers = (
        "vendor redline",
        "vendor edits",
        "our redline",
        "our edits",
        "redline response",
        "accepted",
    ) + extra_our_markers
    if any(k in low for k in our_markers):
        return DealFileRole.OUR_REDLINE

    if (
        tracked_count == 0
        and comment_count == 0
        and not any(k in low for k in ("redline", "edit", "comment", "rh "))
    ):
        return DealFileRole.INITIAL_V0

    if paper_type == "our_paper" and ("redlined by" in low or "comments" in low or "edits)" in low):
        return DealFileRole.COUNTERPARTY_REDLINE

    if tracked_count > 0 or comment_count > 0 or "redline" in low or "edit" in low:
        return (
            DealFileRole.OUR_REDLINE
            if paper_type == "customer_paper"
            else DealFileRole.COUNTERPARTY_REDLINE
        )

    return DealFileRole.UNKNOWN


def _detect_paper_type(
    rel_parts: tuple[str, ...],
) -> tuple[Literal["customer_paper", "our_paper", "template", "unknown"], str]:
    lower_parts = [p.lower() for p in rel_parts]
    if "customer paper" in lower_parts:
        idx = lower_parts.index("customer paper")
        deal_name = rel_parts[idx + 1] if idx + 1 < len(rel_parts) - 1 else "Customer Deal"
        return "customer_paper", deal_name
    if "our paper" in lower_parts:
        idx = lower_parts.index("our paper")
        deal_name = rel_parts[idx + 1] if idx + 1 < len(rel_parts) - 1 else "Our Paper Deal"
        return "our_paper", deal_name
    if len(rel_parts) == 1:
        return "template", Path(rel_parts[0]).stem
    return "unknown", rel_parts[-2] if len(rel_parts) >= 2 else Path(rel_parts[0]).stem


def scan_corpus(
    root_dir: str | Path,
    *,
    file_url_map: dict[str, str] | None = None,
    file_id_map: dict[str, str] | None = None,
) -> list[DealTriplet]:
    """Scan a local folder of historical agreements and organize them into DealTriplets."""
    root = Path(root_dir)
    if not root.exists():
        raise FileNotFoundError(f"Corpus directory not found: {root}")

    grouped: dict[str, list[DealFile]] = {}
    paper_types: dict[str, Literal["customer_paper", "our_paper", "template", "unknown"]] = {}

    raw_markers = os.environ.get("RULEBOOK_FILE_MARKERS", "")
    extra_markers = tuple(m.strip().lower() for m in raw_markers.split(",") if m.strip())

    url_map = file_url_map or {}
    id_map = file_id_map or {}

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext not in {".docx", ".pdf"} or path.name.startswith("~$"):
            continue

        rel = path.relative_to(root)
        paper_type, deal_name = _detect_paper_type(rel.parts)

        lookup_keys = (rel.as_posix(), str(path), str(path.resolve()))
        source_url = next((url_map[k] for k in lookup_keys if url_map.get(k)), "")
        drive_file_id = next((id_map[k] for k in lookup_keys if id_map.get(k)), "")

        doc_tree = parse_document(path)
        role = _classify_file(
            path.name,
            ext,
            paper_type,
            len(doc_tree.tracked_changes),
            len(doc_tree.comments),
            extra_our_markers=extra_markers,
        )
        deal_file = DealFile(
            path=str(path),
            filename=path.name,
            ext=ext,
            role=role,
            parsed_date=parse_date_from_filename(path.name),
            paper_type=paper_type,
            tracked_change_count=len(doc_tree.tracked_changes),
            comment_count=len(doc_tree.comments),
            authors=doc_tree.all_authors,
            source_url=source_url,
            drive_file_id=drive_file_id,
        )
        grouped.setdefault(deal_name, []).append(deal_file)
        paper_types[deal_name] = paper_type

    triplets: list[DealTriplet] = []
    for deal_name, files in grouped.items():
        # Sort chronologically when dates are present, falling back to filename.
        ordered = sorted(
            files,
            key=lambda f: (f.parsed_date or "9999-99-99", f.filename.lower()),
        )

        initial_candidates = [f for f in ordered if f.role == DealFileRole.INITIAL_V0]
        final_docx = [f for f in ordered if f.role == DealFileRole.CLEAN_FINAL]
        final_pdf = [f for f in ordered if f.role == DealFileRole.EXECUTED_PDF]
        addenda = [f for f in ordered if f.role == DealFileRole.ADDENDUM]

        initial_file = initial_candidates[0] if initial_candidates else None
        final_file = final_docx[-1] if final_docx else (final_pdf[-1] if final_pdf else None)

        excluded = {f.path for f in ([initial_file, final_file] + addenda) if f is not None}
        rounds = [f for f in ordered if f.path not in excluded]

        authors = sorted({a for f in files for a in f.authors if a})
        triplets.append(
            DealTriplet(
                deal_name=deal_name,
                paper_type=paper_types[deal_name],
                initial_file=initial_file,
                negotiation_rounds=rounds,
                final_file=final_file,
                addenda=addenda,
                all_authors=authors,
            )
        )

    return triplets
