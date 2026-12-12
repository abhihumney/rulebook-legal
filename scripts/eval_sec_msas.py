"""WC-26: reproducible SEC EDGAR MSA benchmark for Rulebook.

The README publishes a benchmark table for three public MSAs filed as
SEC EDGAR exhibits (Anthem/Castlight, Capital One/Inspirato, and JPMorgan
Chase/CompoSecure) with edit counts, average diff ratios, favorable
clauses left untouched, batch completion, run costs, and zero Word Track
Changes corruptions. This script makes that table reproducible from a
fresh clone:

1. It downloads the three pinned EDGAR exhibits by CIK, accession number,
   and filename, and records the source URL, retrieval date, and SHA-256
   of the downloaded HTML in the report.
2. It converts each exhibit HTML file to a .docx (one paragraph per HTML
   block, table rows joined with `` | ``) and runs the standard
   ``review_document`` pipeline with a pinned playbook (the 20-clause
   cold-start baseline from ``build_cold_start_playbook``, or a playbook
   passed with ``--playbook``). The model name and settings are recorded
   in the report. The default mode is the $0 ``MockLLMClient`` smoke path:
   it exercises download, conversion, review, and reporting without any
   paid provider call and produces zero edits by design, so its numbers
   are not comparable to the README table.
3. It asserts the four universal invariants already claimed for these
   runs: no corruptions (the output .docx parses and keeps the input
   paragraph count), no remaining cross-section invariant violations on
   the final edits, favorable clauses untouched (the untouched list is
   disjoint from edited paragraphs, with its count reported), and batch
   completion (all batches completed, none failed).
4. It writes a JSON report and a Markdown report with cost taken from
   ``LLMUsage`` telemetry on the manifest.

Live mode (``--live``) uses the providers configured in ``.env`` /
``RulebookSettings`` and spends real API credits. It refuses to run
unless ``--i-approve-spend`` is also given, and prints the historical
README cost estimate (about $0.10 to $0.15 per agreement, $0.37 total)
before doing any work. Actual live cost depends on the configured model
and current provider pricing. Live numbers are only compared against the
README table as a drift report (see ``DRIFT_TOLERANCES``); this script
never edits the README. If a live run drifts outside tolerance, update
the README table with a dated footnote that keeps the historical numbers
and records the new model, date, and playbook, per WC-26.

SEC EDGAR fair-access rules require a declared User-Agent. Set
``RULEBOOK_SEC_USER_AGENT`` (or ``--sec-user-agent``) to a value like
``Company Name AdminContact@example.com``; the default is the SEC
documentation example format. The user agent is never written to a
report.

Usage:
    # $0 smoke path (downloads the three exhibits, MockLLM review):
    uv run python scripts/eval_sec_msas.py --mock
    # $0 smoke path against already-downloaded HTML in a directory:
    uv run python scripts/eval_sec_msas.py --mock --offline-dir runs/sec_html
    # Live path (spends credits; needs the spend approval flag):
    uv run python scripts/eval_sec_msas.py --live --i-approve-spend

Reports and converted/redlined documents are written under ``--out-dir``
(default ``runs/sec_eval``, which is gitignored). Downloaded HTML is kept
under ``<out-dir>/sources/<slug>.htm`` so a later run can use
``--offline-dir <out-dir>/sources``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx
from lxml import etree

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from typing import Any  # noqa: E402

from rulebook.config import RulebookSettings  # noqa: E402
from rulebook.llm.client import (  # noqa: E402
    LLMClient,
    MockLLMClient,
    create_llm_client,
    create_triage_llm_client,
)
from rulebook.logging_config import configure_logging  # noqa: E402
from rulebook.models import CompanyProfile, Playbook, ReviewManifest  # noqa: E402
from rulebook.ooxml.parser import parse_docx  # noqa: E402
from rulebook.playbook.baseline import build_cold_start_playbook  # noqa: E402
from rulebook.playbook.store import load_playbook  # noqa: E402
from rulebook.review.redline_agent import (  # noqa: E402
    _verify_numeric_and_logical_invariants,
    review_document,
)

MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024
DEFAULT_SEC_USER_AGENT = "Rulebook-Legal admin@example.com"

# Drift tolerances for the live comparison against the README table. The
# historical runs behind the README table used an unrecorded playbook and
# model, so these bands are a stated tripwire for updating the table with
# a footnote, not a claim of exact reproduction. Batch counts and word
# counts are reported for information only: they depend on playbook
# chunking and on how exhibit HTML is converted to paragraphs.
# Launch evidence capture rule (see docs/EVALUATION.md): every report
# carries this schema version, a playbook content hash, and per-source
# launch_metrics, so any number published on the GitHub launch page can
# be traced to a pinned model, playbook, date, and corpus hash. Reports
# missing these fields must not be quoted as launch evidence.
LAUNCH_CAPTURE_SCHEMA_VERSION = 1

DRIFT_TOLERANCES: dict[str, float] = {
    "edits_relative": 0.30,
    "avg_diff_absolute": 0.15,
    "favorable_relative": 0.50,
    "favorable_min_absolute": 5.0,
    "cost_multiple": 3.0,
    "cost_allowance_usd": 0.30,
}


class EvalError(RuntimeError):
    """Raised for a benchmark failure that should stop the run with a message."""


@dataclass(frozen=True)
class ReadmeClaim:
    word_count: int
    edits: int
    avg_diff_ratio: float
    favorable_untouched: int
    batches_completed: int
    batches_total: int
    cost_usd: float


@dataclass(frozen=True)
class SecSource:
    slug: str
    label: str
    cik: int
    accession_number: str
    exhibit_filename: str
    readme: ReadmeClaim

    @property
    def accession_nodash(self) -> str:
        return self.accession_number.replace("-", "")

    @property
    def source_url(self) -> str:
        return (
            f"https://www.sec.gov/Archives/edgar/data/{self.cik}/"
            f"{self.accession_nodash}/{self.exhibit_filename}"
        )


# The three exhibits behind the README benchmark table, pinned by CIK,
# accession number, and filename so a reader can fetch the exact bytes
# the table was measured on. tests/test_eval_sec_msas.py checks these
# claims against the README table itself.
SEC_SOURCES: tuple[SecSource, ...] = (
    SecSource(
        slug="anthem-castlight",
        label="Anthem, Inc. / Castlight Health SaaS Agreement",
        cik=1433714,
        accession_number="0001433714-19-000036",
        exhibit_filename="ex101softwareasaservic.htm",
        readme=ReadmeClaim(
            word_count=19058,
            edits=81,
            avg_diff_ratio=0.280,
            favorable_untouched=16,
            batches_completed=29,
            batches_total=29,
            cost_usd=0.124,
        ),
    ),
    SecSource(
        slug="capital-one-inspirato",
        label="Capital One Services, LLC / Inspirato LLC Master Services Agreement",
        cik=1820566,
        accession_number="0001820566-25-000031",
        exhibit_filename="ispo-20241231x10kxexx1015.htm",
        readme=ReadmeClaim(
            word_count=17302,
            edits=77,
            avg_diff_ratio=0.436,
            favorable_untouched=33,
            batches_completed=36,
            batches_total=36,
            cost_usd=0.147,
        ),
    ),
    SecSource(
        slug="jpmorgan-composecure",
        label="JPMorgan Chase Bank, N.A. / CompoSecure, L.L.C. Master Services Agreement",
        cik=1823144,
        accession_number="0001104659-21-154308",
        exhibit_filename="tm2135648d1_ex10-30.htm",
        readme=ReadmeClaim(
            word_count=12730,
            edits=59,
            avg_diff_ratio=0.371,
            favorable_untouched=22,
            batches_completed=24,
            batches_total=24,
            cost_usd=0.101,
        ),
    ),
)

FetchCallable = Callable[[str, str], bytes]


def fetch_bytes(url: str, user_agent: str) -> bytes:
    """Fetch one SEC exhibit over HTTPS with a declared User-Agent."""
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        response = client.get(
            url,
            headers={"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml"},
        )
        response.raise_for_status()
        data = response.content
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise EvalError(f"Download from {url} exceeds {MAX_DOWNLOAD_BYTES} bytes; refusing.")
    return data


def download_source(
    source: SecSource,
    dest: Path,
    user_agent: str,
    *,
    fetcher: FetchCallable = fetch_bytes,
    retrieved_on: str | None = None,
) -> dict[str, Any]:
    """Download one exhibit to ``dest`` and return its provenance record."""
    try:
        data = fetcher(source.source_url, user_agent)
    except EvalError:
        raise
    except Exception as exc:  # noqa: BLE001 - re-raised as a benchmark error with the URL
        raise EvalError(f"Failed to download {source.source_url}: {exc}") from exc
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return {
        "source_url": source.source_url,
        "retrieved_on": retrieved_on or datetime.now(UTC).date().isoformat(),
        "downloaded_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


_SKIP_TAGS = frozenset({"script", "style", "noscript", "head"})
_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "pre",
        "section",
        "article",
    }
)
_WS_RE = re.compile(r"\s+")


def _localname(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower()


def _node_text(node: etree._Element) -> str:
    parts: list[str] = []

    def _walk(element: etree._Element, *, include_tail: bool) -> None:
        if _localname(element.tag) in _SKIP_TAGS:
            return
        if element.text:
            parts.append(element.text)
        for child in element.iterchildren():
            _walk(child, include_tail=True)
        if include_tail and element.tail:
            parts.append(element.tail)

    _walk(node, include_tail=False)
    return _WS_RE.sub(" ", " ".join(parts)).strip()


def _collect_paragraphs(node: etree._Element, out: list[str]) -> None:
    tag = _localname(node.tag)
    if tag in _SKIP_TAGS:
        return
    if tag == "tr":
        cells = [
            _node_text(cell) for cell in node.iterchildren() if _localname(cell.tag) in {"td", "th"}
        ]
        row = " | ".join(cell for cell in cells if cell)
        if row:
            out.append(row)
        return
    child_blocks = [child for child in node.iterchildren() if _localname(child.tag) in _BLOCK_TAGS]
    container_tags = {"table", "tbody", "thead", "tfoot", "ul", "ol", "html", "body"}
    if tag in _BLOCK_TAGS and not child_blocks:
        text = _node_text(node)
        if len(text) >= 2:
            out.append(text)
        return
    if tag in container_tags or child_blocks:
        for child in node.iterchildren():
            _collect_paragraphs(child, out)
        return
    # Leaf inline/container element without block children (span, font, a):
    # its own text is one paragraph fragment.
    text = _node_text(node)
    if len(text) >= 2:
        out.append(text)


def html_to_paragraphs(html_bytes: bytes) -> list[str]:
    """Convert one SEC exhibit HTML document to an ordered paragraph list.

    Block elements (paragraphs, headings, list items, divs without nested
    blocks) become one paragraph each; table rows become one paragraph
    with cells joined by `` | ``. SGML preamble lines that SEC prepends
    to some exhibits (``<DOCUMENT>`` / ``<TYPE>`` headers before the HTML)
    are dropped with the surrounding non-body text.
    """
    lowered = html_bytes.lower()
    start = lowered.find(b"<html")
    if start > 0:
        html_bytes = html_bytes[start:]
        lowered = html_bytes.lower()
    end = lowered.rfind(b"</html>")
    if end >= 0:
        html_bytes = html_bytes[: end + len(b"</html>")]
    parser = etree.HTMLParser(recover=True, no_network=True)
    tree = etree.fromstring(html_bytes, parser=parser)
    if tree is None:
        raise EvalError("SEC exhibit HTML parsed to an empty document.")
    body = tree.find("body")
    root = body if body is not None else tree
    paragraphs: list[str] = []
    _collect_paragraphs(root, paragraphs)
    cleaned = [p for p in paragraphs if len(p) >= 2]
    # Drop SEC page furniture flattened into the body by conversion (WC-49):
    # the confidentiality banner repeated verbatim on every page (exact
    # duplicates of 80+ chars seen 5+ times) and short page footers ending
    # in "Page N". These blocks sat between split sentence halves and
    # produced false split-boundary invariant flags on the Anthem exhibit.
    counts: dict[str, int] = {}
    for paragraph in cleaned:
        counts[paragraph] = counts.get(paragraph, 0) + 1
    cleaned = [
        paragraph
        for paragraph in cleaned
        if not (len(paragraph) >= 80 and counts[paragraph] >= 5)
        and not (
            len(paragraph.split()) <= 12
            and re.search(r"\bPage\s+\d+(?:\s+of\s+\d+)?\s*$", paragraph)
        )
    ]
    if not cleaned:
        raise EvalError("SEC exhibit HTML produced no paragraphs.")
    return cleaned


_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = f"{{{_W_NS}}}"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def build_docx(paragraphs: list[str], dest: Path) -> Path:
    """Write paragraphs as a minimal valid .docx (one run per paragraph)."""
    document = etree.Element(f"{_W}document", nsmap={"w": _W_NS})
    body = etree.SubElement(document, f"{_W}body")
    for text in paragraphs:
        para = etree.SubElement(body, f"{_W}p")
        run = etree.SubElement(para, f"{_W}r")
        node = etree.SubElement(run, f"{_W}t")
        node.set(_XML_SPACE, "preserve")
        node.text = text
    document_xml = etree.tostring(
        document, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    package_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    empty_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        "</Relationships>"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", package_rels)
        zf.writestr("word/_rels/document.xml.rels", empty_rels)
        zf.writestr("word/document.xml", document_xml)
    return dest


def html_to_docx(html_bytes: bytes, dest: Path) -> list[str]:
    """Convert exhibit HTML to a .docx at ``dest``; returns the paragraphs."""
    paragraphs = html_to_paragraphs(html_bytes)
    build_docx(paragraphs, dest)
    return paragraphs


def check_invariants(
    input_docx: Path,
    output_docx: Path,
    manifest: ReviewManifest,
) -> dict[str, Any]:
    """Assert the four universal invariants on one finished review run."""
    input_doc = parse_docx(input_docx)
    corruptions: list[str] = []
    output_paragraphs = 0
    with zipfile.ZipFile(output_docx) as zf:
        bad = zf.testzip()
        if bad is not None:
            corruptions.append(f"output zip entry {bad!r} fails its CRC check")
    try:
        output_doc = parse_docx(output_docx)
        output_paragraphs = len(output_doc.paragraphs)
    except Exception as exc:  # noqa: BLE001 - recorded as a corruption, not hidden
        corruptions.append(f"output docx does not parse: {exc}")
    if output_docx.exists() and not corruptions and output_paragraphs != len(input_doc.paragraphs):
        corruptions.append(
            f"paragraph count changed: {len(input_doc.paragraphs)} input "
            f"vs {output_paragraphs} output"
        )

    edits = [record.edit for record in manifest.records]
    para_texts = {p.index: (p.text_accepted or p.text_original) for p in input_doc.paragraphs}
    violations = _verify_numeric_and_logical_invariants(edits, para_texts, input_doc)

    edited_indices = {edit.paragraph_index for edit in edits}
    untouched_indices = {note.paragraph_index for note in manifest.untouched_favorable}
    overlap = sorted(edited_indices & untouched_indices)

    batch_ok = (
        manifest.review_status == "completed"
        and manifest.completed_batches == manifest.total_batches
        and not manifest.failed_batches
    )
    return {
        "no_corruptions": {
            "passed": not corruptions,
            "corruptions": corruptions,
            "input_paragraphs": len(input_doc.paragraphs),
            "output_paragraphs": output_paragraphs,
        },
        "batch_completion": {
            "passed": batch_ok,
            "review_status": manifest.review_status,
            "batches_completed": manifest.completed_batches,
            "batches_total": manifest.total_batches,
            "failed_batches": [note.model_dump(mode="json") for note in manifest.failed_batches],
        },
        "favorable_untouched": {
            "passed": not overlap,
            "count": len(manifest.untouched_favorable),
            "edited_overlap_paragraphs": overlap,
        },
        "cross_section_contradictions": {
            "passed": not violations,
            "violations": [
                {
                    "kind": str(v.get("kind", "")),
                    "paragraph_indices": v.get("paragraph_indices", []),
                    "detail": str(v.get("detail", "")),
                }
                for v in violations
            ],
        },
    }


def _within_relative(actual: float, claim: float, relative: float) -> bool:
    if claim == 0:
        return actual == 0
    return abs(actual - claim) <= relative * claim


def compare_to_readme(claim: ReadmeClaim, metrics: dict[str, float]) -> dict[str, Any]:
    """Compare live-run metrics with the README claim under stated tolerances."""
    favorable_band = max(
        DRIFT_TOLERANCES["favorable_relative"] * claim.favorable_untouched,
        DRIFT_TOLERANCES["favorable_min_absolute"],
    )
    cost_ceiling = max(
        DRIFT_TOLERANCES["cost_multiple"] * claim.cost_usd,
        claim.cost_usd + DRIFT_TOLERANCES["cost_allowance_usd"],
    )

    def field(status: bool, actual: object, claimed: object, tolerance: object) -> dict[str, Any]:
        return {
            "status": "within_tolerance" if status else "outside_tolerance",
            "actual": actual,
            "readme": claimed,
            "tolerance": tolerance,
        }

    fields = {
        "edits": field(
            _within_relative(metrics["edits"], claim.edits, DRIFT_TOLERANCES["edits_relative"]),
            int(metrics["edits"]),
            claim.edits,
            f"within {DRIFT_TOLERANCES['edits_relative']:.0%} of README edits",
        ),
        "avg_diff_ratio": field(
            abs(metrics["avg_diff_ratio"] - claim.avg_diff_ratio)
            <= DRIFT_TOLERANCES["avg_diff_absolute"],
            round(metrics["avg_diff_ratio"], 4),
            claim.avg_diff_ratio,
            f"within {DRIFT_TOLERANCES['avg_diff_absolute']:.2f} absolute",
        ),
        "favorable_untouched": field(
            abs(metrics["favorable_untouched"] - claim.favorable_untouched) <= favorable_band,
            int(metrics["favorable_untouched"]),
            claim.favorable_untouched,
            f"within {favorable_band:.1f}",
        ),
        "cost_usd": field(
            metrics["cost_usd"] <= cost_ceiling,
            round(metrics["cost_usd"], 6),
            claim.cost_usd,
            f"at most {cost_ceiling:.3f}",
        ),
        "word_count": {
            "status": "informational",
            "actual": int(metrics["word_count"]),
            "readme": claim.word_count,
            "tolerance": "informational only (HTML-to-docx conversion counting)",
        },
        "batches": {
            "status": "informational",
            "actual": f"{int(metrics['batches_completed'])}/{int(metrics['batches_total'])}",
            "readme": f"{claim.batches_completed}/{claim.batches_total}",
            "tolerance": "informational only (playbook chunking differs)",
        },
    }
    gated = ("edits", "avg_diff_ratio", "favorable_untouched", "cost_usd")
    overall = (
        "within_tolerance"
        if all(fields[name]["status"] == "within_tolerance" for name in gated)
        else "outside_tolerance"
    )
    return {"overall": overall, "fields": fields}


def default_playbook() -> Playbook:
    """The pinned playbook for this benchmark: the cold-start baseline."""
    return build_cold_start_playbook(CompanyProfile())


def load_benchmark_playbook(path: Path | None) -> tuple[Playbook, str]:
    if path is not None:
        playbook = load_playbook(path)
        return playbook, f"playbook file: {path.name}"
    playbook = default_playbook()
    return playbook, "cold-start baseline (build_cold_start_playbook, default CompanyProfile)"


@dataclass
class EvalConfig:
    mode: str = "mock"
    out_dir: Path = Path("runs/sec_eval")
    offline_dir: Path | None = None
    playbook_path: Path | None = None
    sec_user_agent: str = DEFAULT_SEC_USER_AGENT
    slugs: tuple[str, ...] = ()
    approve_spend: bool = False


@dataclass
class _RunContext:
    playbook: Playbook
    playbook_description: str
    llm_client: LLMClient
    triage_client: LLMClient | None
    model_summary: dict[str, Any] = field(default_factory=dict)


def _select_sources(slugs: tuple[str, ...]) -> list[SecSource]:
    if not slugs:
        return list(SEC_SOURCES)
    known = {source.slug for source in SEC_SOURCES}
    unknown = [slug for slug in slugs if slug not in known]
    if unknown:
        raise EvalError(f"Unknown SEC source slug(s): {', '.join(unknown)}")
    wanted = set(slugs)
    return [source for source in SEC_SOURCES if source.slug in wanted]


def _read_offline(source: SecSource, offline_dir: Path) -> tuple[bytes, dict[str, Any]]:
    for name in (f"{source.slug}.htm", source.exhibit_filename):
        candidate = offline_dir / name
        if candidate.exists():
            data = candidate.read_bytes()
            return data, {
                "source_url": source.source_url,
                "retrieved_on": None,
                "retrieval_note": f"offline file {candidate.name} (--offline-dir)",
                "downloaded_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
    raise EvalError(
        f"No offline HTML for {source.slug} in {offline_dir} "
        f"(expected {source.slug}.htm or {source.exhibit_filename})."
    )


def evaluate_source(
    source: SecSource,
    html_bytes: bytes,
    provenance: dict[str, Any],
    ctx: _RunContext,
    config: EvalConfig,
) -> dict[str, Any]:
    """Convert, review, and invariant-check one SEC exhibit."""
    started = time.monotonic()
    sources_dir = config.out_dir / "sources"
    outputs_dir = config.out_dir / "outputs"
    input_docx = sources_dir / f"{source.slug}.docx"
    output_docx = outputs_dir / f"{source.slug}.redlined.docx"
    paragraphs = html_to_docx(html_bytes, input_docx)
    input_doc = parse_docx(input_docx)
    word_count = sum(
        len((p.text_accepted or p.text_original).split()) for p in input_doc.paragraphs
    )

    manifest = review_document(
        str(input_docx),
        str(output_docx),
        ctx.playbook,
        ctx.llm_client,
        triage_llm_client=ctx.triage_client,
    )
    invariants = check_invariants(input_docx, output_docx, manifest)
    ratios = [rec.edit.diff_ratio for rec in manifest.records if rec.edit.diff_ratio > 0]
    avg_diff = round(sum(ratios) / len(ratios), 4) if ratios else 0.0
    metrics: dict[str, float] = {
        "word_count": float(word_count),
        "edits": float(len(manifest.records)),
        "avg_diff_ratio": float(avg_diff),
        "favorable_untouched": float(len(manifest.untouched_favorable)),
        "batches_completed": float(manifest.completed_batches),
        "batches_total": float(manifest.total_batches),
        "cost_usd": float(manifest.usage.estimated_cost_usd),
    }
    result: dict[str, Any] = {
        "slug": source.slug,
        "label": source.label,
        "cik": source.cik,
        "accession_number": source.accession_number,
        "exhibit_filename": source.exhibit_filename,
        **provenance,
        "input_docx": f"sources/{input_docx.name}",
        "output_docx": f"outputs/{output_docx.name}",
        "paragraph_count": len(paragraphs),
        "word_count": word_count,
        "edits": len(manifest.records),
        "avg_diff_ratio": avg_diff,
        "favorable_untouched_count": len(manifest.untouched_favorable),
        "batches_completed": manifest.completed_batches,
        "batches_total": manifest.total_batches,
        "failed_batches": len(manifest.failed_batches),
        "usage": manifest.usage.model_dump(mode="json"),
        "invariants": invariants,
        "launch_metrics": {
            "edits_per_10k_words": round(len(manifest.records) * 10000 / word_count, 4)
            if word_count
            else 0.0,
            "cost_per_10k_words_usd": round(
                float(manifest.usage.estimated_cost_usd) * 10000 / word_count, 6
            )
            if word_count
            else 0.0,
            "prompt_tokens_per_word": round(manifest.usage.prompt_tokens / word_count, 4)
            if word_count
            else 0.0,
            "completion_tokens_per_word": round(manifest.usage.completion_tokens / word_count, 4)
            if word_count
            else 0.0,
            "seconds_per_10k_words": round((time.monotonic() - started) * 10000 / word_count, 3)
            if word_count
            else 0.0,
            "remaining_violation_count": len(
                invariants["cross_section_contradictions"]["violations"]
            ),
            "favorable_touch_count": len(
                invariants["favorable_untouched"]["edited_overlap_paragraphs"]
            ),
            "failed_batch_count": len(manifest.failed_batches),
        },
        "readme_claim": asdict(source.readme),
        "drift": compare_to_readme(source.readme, metrics) if config.mode == "live" else None,
        "duration_seconds": round(time.monotonic() - started, 3),
    }
    return result


def build_report(
    results: list[dict[str, Any]],
    config: EvalConfig,
    ctx: _RunContext,
) -> dict[str, Any]:
    all_passed = all(
        invariant["passed"] for result in results for invariant in (result["invariants"].values())
    )
    drift_ok = config.mode != "live" or all(
        (result.get("drift") or {}).get("overall") == "within_tolerance" for result in results
    )
    total_cost = round(
        sum(float(result["usage"]["estimated_cost_usd"]) for result in results),
        6,
    )
    total_words = sum(int(result.get("word_count", 0)) for result in results)
    total_edits = sum(int(result["edits"]) for result in results)
    launch_summary = {
        "corpus_docs": len(results),
        "total_words": total_words,
        "total_edits": total_edits,
        "edits_per_10k_words": round(total_edits * 10000 / total_words, 4) if total_words else 0.0,
        "cost_per_10k_words_usd": round(total_cost * 10000 / total_words, 6)
        if total_words
        else 0.0,
        "total_calls": sum(int(result["usage"].get("calls", 0)) for result in results),
        "total_prompt_tokens": sum(
            int(result["usage"].get("prompt_tokens", 0)) for result in results
        ),
        "total_completion_tokens": sum(
            int(result["usage"].get("completion_tokens", 0)) for result in results
        ),
        "total_reasoning_tokens": sum(
            int(result["usage"].get("reasoning_tokens", 0)) for result in results
        ),
        "total_cached_tokens": sum(
            int(result["usage"].get("cached_tokens", 0)) for result in results
        ),
        "total_seconds": round(
            sum(float(result.get("duration_seconds", 0.0)) for result in results), 3
        ),
        "docs_with_remaining_violations": sum(
            1
            for result in results
            if not result["invariants"]["cross_section_contradictions"]["passed"]
        ),
        "total_remaining_violations": sum(
            len(result["invariants"]["cross_section_contradictions"]["violations"])
            for result in results
        ),
        "total_favorable_touches": sum(
            len(result["invariants"]["favorable_untouched"]["edited_overlap_paragraphs"])
            for result in results
        ),
        "total_failed_batches": sum(
            len(result["invariants"]["batch_completion"]["failed_batches"]) for result in results
        ),
    }
    return {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": config.mode,
        "launch_capture_schema_version": LAUNCH_CAPTURE_SCHEMA_VERSION,
        "model": ctx.model_summary,
        "playbook": {
            "description": ctx.playbook_description,
            "name": ctx.playbook.name,
            "version": ctx.playbook.version,
            "our_role": ctx.playbook.our_role,
            "rule_count": len(ctx.playbook.rules),
            "clause_ids": [rule.clause_id for rule in ctx.playbook.rules],
            "content_sha256": hashlib.sha256(
                ctx.playbook.model_dump_json().encode("utf-8")
            ).hexdigest(),
        },
        "settings": {
            "max_diff_ratio": 0.35,
            "paper_type": "auto",
            "drift_tolerances": DRIFT_TOLERANCES,
        },
        "sources": results,
        "summary": {
            "all_invariants_passed": all_passed,
            "live_drift_within_tolerance": drift_ok if config.mode == "live" else None,
            "total_cost_usd": total_cost,
            "total_edits": total_edits,
            "launch": launch_summary,
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    mode = str(report["mode"])
    model = report["model"]
    playbook = report["playbook"]
    lines = [
        "# SEC EDGAR MSA benchmark (WC-26)",
        "",
        f"Generated: `{report['generated_at']}`",
        f"Mode: `{mode}`"
        + (
            " (MockLLMClient smoke path at $0; edit counts are zero by design "
            "and are not comparable to the README table)"
            if mode == "mock"
            else " (live provider run; costs are provider-reported or estimated in `usage`)"
        ),
        f"Playbook: {playbook['name']} (version `{playbook['version']}`, "
        f"{playbook['rule_count']} rules, source: {playbook['description']})",
        f"Model: provider `{model.get('provider', '')}`, model "
        f"`{model.get('model', '')}`"
        + (f", triage model `{model['triage_model']}`" if model.get("triage_model") else "")
        + (
            f", reasoning effort `{model['reasoning_effort']}`"
            if model.get("reasoning_effort")
            else ""
        ),
        "",
        "| Agreement | Words (converted) | Edits | Avg diff | Favorable untouched | "
        "Batches | Run cost (USD) | Corruptions |",
        "| :--- | ---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ]
    for result in report["sources"]:
        invariants = result["invariants"]
        lines.append(
            f"| {result['label']} | {result['word_count']} | {result['edits']} | "
            f"{result['avg_diff_ratio']:.3f} | {result['favorable_untouched_count']} | "
            f"{result['batches_completed']}/{result['batches_total']} | "
            f"${result['usage']['estimated_cost_usd']:.3f} | "
            f"{len(invariants['no_corruptions']['corruptions'])} |"
        )
    lines += ["", "## Sources and invariants", ""]
    for result in report["sources"]:
        lines.append(f"### {result['label']}")
        lines.append("")
        lines.append(f"- Source: {result['source_url']}")
        lines.append(
            f"- CIK `{result['cik']}`, accession `{result['accession_number']}`, "
            f"exhibit `{result['exhibit_filename']}`"
        )
        lines.append(
            f"- Retrieved on: {result.get('retrieved_on') or result.get('retrieval_note', 'see JSON report')}"
        )
        lines.append(f"- SHA-256 (downloaded HTML): `{result['sha256']}`")
        for name, invariant in result["invariants"].items():
            status = "PASS" if invariant["passed"] else "FAIL"
            detail = ""
            if name == "favorable_untouched":
                detail = f" (count {invariant['count']})"
            if name == "batch_completion":
                detail = (
                    f" ({invariant['batches_completed']}/{invariant['batches_total']} batches, "
                    f"status {invariant['review_status']})"
                )
            lines.append(f"- Invariant `{name}`: {status}{detail}")
        if result.get("drift") is not None:
            drift = result["drift"]
            lines.append(f"- README drift overall: `{drift['overall']}`")
            for field_name, field_data in drift["fields"].items():
                lines.append(
                    f"  - {field_name}: {field_data['status']} "
                    f"(actual {field_data['actual']}, README {field_data['readme']})"
                )
        lines.append("")
    launch = report.get("summary", {}).get("launch")
    if launch:
        lines += [
            "## Launch metrics (schema v1)",
            "",
            f"- Corpus: {launch['corpus_docs']} agreements, {launch['total_words']} words, "
            f"{launch['total_edits']} edits ({launch['edits_per_10k_words']} per 10k words)",
            f"- Cost: ${report['summary']['total_cost_usd']:.6f} total "
            f"(${launch['cost_per_10k_words_usd']} per 10k words, estimated from usage)",
            f"- Tokens: {launch['total_calls']} calls, "
            f"{launch['total_prompt_tokens']} prompt "
            f"({launch['total_cached_tokens']} cached), "
            f"{launch['total_completion_tokens']} completion "
            f"({launch['total_reasoning_tokens']} reasoning)",
            f"- Time: {launch['total_seconds']} seconds sequential",
            f"- Remaining invariant violations: {launch['total_remaining_violations']} "
            f"across {launch['docs_with_remaining_violations']} agreement(s); "
            f"favorable clause touches: {launch['total_favorable_touches']}; "
            f"failed batches: {launch['total_failed_batches']}",
            f"- Playbook content SHA-256: `{playbook.get('content_sha256', 'see JSON report')}`",
            "",
        ]
    lines += [
        "## Reading this report",
        "",
        "- Invariants are hard gates: any FAIL exits non-zero. Word counts and "
        "batch counts are informational because they depend on HTML-to-docx "
        "conversion and playbook chunking.",
        "- The README table numbers are historical maintainer results. This "
        "script never edits the README; if a live run drifts outside the "
        "stated tolerances, update the README with a dated footnote that "
        "keeps the historical numbers and records the new model, date, and "
        "playbook (WC-26).",
        "- Reports contain counts, hashes, and usage telemetry only, never contract text excerpts.",
        "",
    ]
    return "\n".join(lines)


def _live_estimate_text(slugs: tuple[str, ...]) -> str:
    sources = _select_sources(slugs)
    total = sum(source.readme.cost_usd for source in sources)
    per = ", ".join(f"{source.slug} ${source.readme.cost_usd:.3f}" for source in sources)
    return (
        f"Historical README costs for the selected agreement(s): {per} "
        f"(total ${total:.3f}). Actual live cost depends on the configured "
        f"model, prompt sizes, and current provider pricing, and may differ. "
        f"Re-run with --live --i-approve-spend to approve the spend."
    )


def run_eval(
    config: EvalConfig,
    *,
    fetcher: FetchCallable = fetch_bytes,
    llm_client: LLMClient | None = None,
    triage_client: LLMClient | None = None,
    model_summary: dict[str, Any] | None = None,
    playbook: Playbook | None = None,
    playbook_description: str | None = None,
) -> dict[str, Any]:
    """Run the benchmark for the selected sources and return the report dict."""
    if playbook is None:
        playbook, playbook_description = load_benchmark_playbook(config.playbook_path)
    if llm_client is None:
        if config.mode == "live":
            settings = RulebookSettings()
            llm_client = create_llm_client(settings)
            triage_client = create_triage_llm_client(settings)
            model_summary = {
                "provider": settings.provider,
                "model": settings.model,
                "triage_model": settings.triage_model or None,
                "reasoning_effort": settings.reasoning_effort,
                "openrouter_max_tokens": settings.openrouter_max_tokens,
                "openrouter_zdr": settings.openrouter_zdr
                if settings.provider == "openrouter"
                else None,
            }
        else:
            llm_client = MockLLMClient()
            model_summary = {"provider": "mock", "model": "mock-llm", "triage_model": None}
    ctx = _RunContext(
        playbook=playbook,
        playbook_description=playbook_description or "injected playbook (tests)",
        llm_client=llm_client,
        triage_client=triage_client,
        model_summary=model_summary or {},
    )
    results: list[dict[str, Any]] = []
    for source in _select_sources(config.slugs):
        if config.offline_dir is not None:
            html_bytes, provenance = _read_offline(source, config.offline_dir)
        else:
            dest = config.out_dir / "sources" / f"{source.slug}.htm"
            provenance = download_source(source, dest, config.sec_user_agent, fetcher=fetcher)
            html_bytes = dest.read_bytes()
        results.append(evaluate_source(source, html_bytes, provenance, ctx, config))
    return build_report(results, config, ctx)


def write_reports(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "sec_eval_report.json"
    md_path = out_dir / "sec_eval_report.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--mock",
        action="store_true",
        help="MockLLMClient smoke path at $0 (the default when neither flag is given).",
    )
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Live provider run using .env settings. Spends API credits; "
        "requires --i-approve-spend.",
    )
    parser.add_argument(
        "--i-approve-spend",
        action="store_true",
        help="Approve the estimated live spend printed by --live without this flag.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "runs" / "sec_eval",
        help="Report and document output directory (default runs/sec_eval).",
    )
    parser.add_argument(
        "--offline-dir",
        type=Path,
        default=None,
        help="Directory with <slug>.htm files to review without downloading.",
    )
    parser.add_argument(
        "--playbook",
        type=Path,
        default=None,
        help="Playbook YAML to use instead of the cold-start baseline.",
    )
    parser.add_argument(
        "--sec-user-agent",
        default=os.environ.get("RULEBOOK_SEC_USER_AGENT", DEFAULT_SEC_USER_AGENT),
        help="Declared User-Agent for SEC EDGAR (default: $RULEBOOK_SEC_USER_AGENT).",
    )
    parser.add_argument(
        "--source",
        dest="slugs",
        action="append",
        default=[],
        metavar="SLUG",
        help="Limit the run to one source slug (repeatable): "
        + ", ".join(source.slug for source in SEC_SOURCES),
    )
    args = parser.parse_args(argv)

    # Batch progress from review_document now arrives as structured
    # log lines (WC-34) instead of stderr prints.
    configure_logging(RulebookSettings().log_level)

    config = EvalConfig(
        mode="live" if args.live else "mock",
        out_dir=args.out_dir,
        offline_dir=args.offline_dir,
        playbook_path=args.playbook,
        sec_user_agent=args.sec_user_agent,
        slugs=tuple(args.slugs),
        approve_spend=args.i_approve_spend,
    )

    if config.mode == "live" and not config.approve_spend:
        print(
            "Live SEC benchmark not run: paid LLM/API spend needs approval first.\n"
            + _live_estimate_text(config.slugs),
            file=sys.stderr,
        )
        return 2

    try:
        report = run_eval(config)
    except EvalError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    json_path, md_path = write_reports(report, config.out_dir)
    summary = report["summary"]
    print(f"mode={config.mode}")
    print(f"json_report={json_path}")
    print(f"markdown_report={md_path}")
    print(f"total_cost_usd={summary['total_cost_usd']}")
    print(f"all_invariants_passed={str(summary['all_invariants_passed']).lower()}")
    if config.mode == "live":
        print("live_drift_within_tolerance=" + str(summary["live_drift_within_tolerance"]).lower())
    if not summary["all_invariants_passed"]:
        print("Invariant failure: see the JSON and Markdown reports.", file=sys.stderr)
        return 1
    if config.mode == "live" and not summary["live_drift_within_tolerance"]:
        print(
            "Live results drift outside the stated README tolerances: update the "
            "README with a dated footnote (keep the historical numbers) instead "
            "of silently editing them. See docs/WORLD_CLASS_PLAN.md WC-26.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
