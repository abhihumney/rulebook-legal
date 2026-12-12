"""WC-26: SEC EDGAR benchmark script (``scripts/eval_sec_msas.py``).

All fixtures are tiny synthetic HTML exhibits built in this file. The
SEC download is exercised through an injected fetcher, and the review
runs through the $0 ``MockLLMClient`` path, so the suite makes no network
calls and spends no API credits. One guard test checks the script's
pinned README claims against the numbers actually printed in README.md.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from rulebook.models import (
    ClauseDisposition,
    ReviewManifest,
    ReviewRevisionRecord,
    SurgicalEdit,
    UntouchedClauseNote,
)
from rulebook.ooxml.parser import parse_docx

REPO_ROOT = Path(__file__).resolve().parent.parent

_SYNTHETIC_HTML = b"""<DOCUMENT><TYPE>EX-10.1</TYPE><TEXT><html><head><title>Synthetic</title>
<script>ignored()</script></head><body>
<p>This Master Services Agreement is between Provider and Customer.</p>
<p>1. Payment Terms. Customer shall pay invoices within ninety (90) days &amp; taxes.</p>
<div><p>2. Limitation of Liability. Provider aggregate liability shall not exceed $1,000,000.</p>
<p>Second para with <b>bold</b> tail.</p></div>
<table><tr><td>SLA uptime</td><td>99.9%</td></tr><tr><td>Service credits</td><td>3%</td></tr></table>
</body></html></TEXT></DOCUMENT>"""

_SYNTHETIC_DOC_PARAS = [
    "This Master Services Agreement is between Provider and Customer.",
    "1. Payment Terms. Customer shall pay invoices within ninety (90) days of receipt.",
    "2. Limitation of Liability. Provider aggregate liability shall not exceed $1,000,000.",
    "3. Confidentiality. Each party shall protect Confidential Information with reasonable care.",
]


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "eval_sec_msas", REPO_ROOT / "scripts" / "eval_sec_msas.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _synthetic_html_bytes() -> bytes:
    body = "\n".join(f"<p>{text}</p>" for text in _SYNTHETIC_DOC_PARAS)
    return f"<html><body>{body}</body></html>".encode()


def test_html_to_paragraphs_extracts_blocks_and_table_rows() -> None:
    module = _load_module()
    paragraphs = module.html_to_paragraphs(_SYNTHETIC_HTML)
    assert paragraphs == [
        "This Master Services Agreement is between Provider and Customer.",
        "1. Payment Terms. Customer shall pay invoices within ninety (90) days & taxes.",
        "2. Limitation of Liability. Provider aggregate liability shall not exceed $1,000,000.",
        "Second para with bold tail.",
        "SLA uptime | 99.9%",
        "Service credits | 3%",
    ]


def test_html_to_paragraphs_strips_sec_page_furniture() -> None:
    module = _load_module()
    banner = (
        "CERTAIN CONFIDENTIAL INFORMATION CONTAINED IN THIS DOCUMENT, MARKED BY [***], "
        "HAS BEEN OMITTED BECAUSE IT IS NOT MATERIAL AND WOULD LIKELY CAUSE COMPETITIVE "
        "HARM TO THE COMPANY."
    )
    blocks = [f"<p>{banner}</p>"] * 6
    html = (
        "<html><body>"
        + "".join(blocks)
        + "<p>1. Payment Terms. Customer shall pay invoices within ninety (90) days.</p>"
        + "<p>Software as a Service (SaaS) Agreement REV. December 2014 Page 23</p>"
        + "<p>2. Confidentiality. Each party shall protect Confidential Information.</p>"
        + "</body></html>"
    ).encode()
    assert module.html_to_paragraphs(html) == [
        "1. Payment Terms. Customer shall pay invoices within ninety (90) days.",
        "2. Confidentiality. Each party shall protect Confidential Information.",
    ]


def test_build_docx_round_trips_through_parse_docx(tmp_path: Path) -> None:
    module = _load_module()
    dest = tmp_path / "converted.docx"
    module.build_docx(["Alpha paragraph.", "Beta paragraph."], dest)
    doc = parse_docx(dest)
    assert [p.text_accepted for p in doc.paragraphs] == ["Alpha paragraph.", "Beta paragraph."]


def test_sec_sources_are_pinned_sec_urls() -> None:
    module = _load_module()
    assert [s.slug for s in module.SEC_SOURCES] == [
        "anthem-castlight",
        "capital-one-inspirato",
        "jpmorgan-composecure",
    ]
    for source in module.SEC_SOURCES:
        assert source.source_url == (
            f"https://www.sec.gov/Archives/edgar/data/{source.cik}/"
            f"{source.accession_number.replace('-', '')}/{source.exhibit_filename}"
        )
        assert re.fullmatch(r"\d{10}-\d{2}-\d{6}", source.accession_number)


def test_readme_claims_match_readme_table() -> None:
    module = _load_module()
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    rows = {}
    for line in readme.splitlines():
        if "**$" in line and "|" in line:
            cost = re.search(r"\*\*\$(\d+\.\d{3})\*\*", line)
            edits = re.search(r"\|\s*(\d+)\s*\|\s*0\.\d{3}\s*\|", line)
            if cost and edits:
                rows[line] = (int(edits.group(1)), float(cost.group(1)))
    claimed = {(s.readme.edits, s.readme.cost_usd) for s in module.SEC_SOURCES}
    assert claimed == set(rows.values())
    assert len(rows) == 3


def test_download_source_records_provenance_with_injected_fetcher(tmp_path: Path) -> None:
    module = _load_module()
    seen: list[tuple[str, str]] = []

    def fake_fetch(url: str, user_agent: str) -> bytes:
        seen.append((url, user_agent))
        return b"<html><body><p>Synthetic exhibit text.</p></body></html>"

    source = module.SEC_SOURCES[0]
    dest = tmp_path / "sources" / f"{source.slug}.htm"
    record = module.download_source(
        source, dest, "Test Agent admin@example.com", fetcher=fake_fetch, retrieved_on="2026-12-11"
    )
    assert seen == [(source.source_url, "Test Agent admin@example.com")]
    assert record["source_url"] == source.source_url
    assert record["retrieved_on"] == "2026-12-11"
    assert record["downloaded_bytes"] == dest.stat().st_size
    assert record["sha256"] == hashlib.sha256(dest.read_bytes()).hexdigest()
    assert b"Synthetic exhibit" in dest.read_bytes()


def test_download_source_wraps_fetch_failure(tmp_path: Path) -> None:
    module = _load_module()

    def failing_fetch(url: str, user_agent: str) -> bytes:
        raise RuntimeError("connection refused")

    with pytest.raises(module.EvalError, match="Failed to download"):
        module.download_source(
            module.SEC_SOURCES[0],
            tmp_path / "x.htm",
            "Test Agent admin@example.com",
            fetcher=failing_fetch,
        )


def _fabricated_manifest(**overrides: object) -> ReviewManifest:
    edit = SurgicalEdit(
        paragraph_index=1,
        section="9",
        clause_id="limitation_of_liability",
        disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        target_span="$1,000,000",
        replacement_span="$1,000,000",
    )
    base: dict[str, object] = {
        "run_id": "synthetic-sec-eval-run",
        "created_at": "2026-12-11T00:00:00Z",
        "source_docx": "in.docx",
        "output_docx": "out.docx",
        "playbook_version": "0.2.0b0",
        "total_batches": 1,
        "completed_batches": 1,
        "records": [ReviewRevisionRecord(edit=edit)],
        "untouched_favorable": [
            UntouchedClauseNote(
                paragraph_index=1,
                clause_id="limitation_of_liability",
                disposition=ClauseDisposition.FAVORABLE_TO_US,
            )
        ],
    }
    base.update(overrides)
    return ReviewManifest(**base)  # type: ignore[arg-type]


def test_check_invariants_flags_overlap_and_inverted_super_cap(tmp_path: Path) -> None:
    module = _load_module()
    input_docx = tmp_path / "in.docx"
    output_docx = tmp_path / "out.docx"
    module.build_docx(
        [
            "9.1 Limitation of Liability. Provider aggregate liability shall not exceed $2,000,000.",
            "9.2 Exceptions to Limitation. The cap shall not apply to the $1,000,000 super-cap amount.",
        ],
        input_docx,
    )
    output_docx.write_bytes(input_docx.read_bytes())

    invariants = module.check_invariants(input_docx, output_docx, _fabricated_manifest())
    assert invariants["no_corruptions"]["passed"] is True  # type: ignore[index]
    assert invariants["batch_completion"]["passed"] is True  # type: ignore[index]
    favorable = invariants["favorable_untouched"]
    assert favorable["passed"] is False  # type: ignore[index]
    assert favorable["edited_overlap_paragraphs"] == [1]  # type: ignore[index]
    cross = invariants["cross_section_contradictions"]
    assert cross["passed"] is False  # type: ignore[index]
    assert cross["violations"][0]["kind"] == "inverted_super_cap"  # type: ignore[index]


def test_compare_to_readme_tolerances() -> None:
    module = _load_module()
    claim = module.SEC_SOURCES[0].readme
    within = module.compare_to_readme(
        claim,
        {
            "word_count": float(claim.word_count),
            "edits": claim.edits * 1.1,
            "avg_diff_ratio": claim.avg_diff_ratio + 0.05,
            "favorable_untouched": claim.favorable_untouched + 2,
            "batches_completed": 8.0,
            "batches_total": 8.0,
            "cost_usd": claim.cost_usd * 1.5,
        },
    )
    assert within["overall"] == "within_tolerance"
    outside = module.compare_to_readme(
        claim,
        {
            "word_count": float(claim.word_count),
            "edits": claim.edits * 3,
            "avg_diff_ratio": claim.avg_diff_ratio,
            "favorable_untouched": claim.favorable_untouched,
            "batches_completed": 8.0,
            "batches_total": 8.0,
            "cost_usd": claim.cost_usd * 20,
        },
    )
    assert outside["overall"] == "outside_tolerance"
    assert outside["fields"]["edits"]["status"] == "outside_tolerance"  # type: ignore[index]
    assert outside["fields"]["cost_usd"]["status"] == "outside_tolerance"  # type: ignore[index]
    assert outside["fields"]["word_count"]["status"] == "informational"  # type: ignore[index]


def test_mock_offline_run_writes_reports_and_passes_invariants(tmp_path: Path) -> None:
    module = _load_module()
    offline = tmp_path / "offline"
    offline.mkdir()
    (offline / "anthem-castlight.htm").write_bytes(_synthetic_html_bytes())
    config = module.EvalConfig(
        mode="mock",
        out_dir=tmp_path / "out",
        offline_dir=offline,
        slugs=("anthem-castlight",),
    )
    report = module.run_eval(config)
    json_path, md_path = module.write_reports(report, config.out_dir)
    on_disk = json.loads(json_path.read_text(encoding="utf-8"))
    markdown = md_path.read_text(encoding="utf-8")

    assert on_disk["mode"] == "mock"
    assert on_disk["summary"]["all_invariants_passed"] is True
    assert on_disk["summary"]["total_cost_usd"] == 0.0
    assert on_disk["model"]["provider"] == "mock"
    source = on_disk["sources"][0]
    assert source["source_url"].startswith("https://www.sec.gov/Archives/edgar/data/1433714/")
    assert source["retrieved_on"] is None
    assert source["sha256"] == hashlib.sha256(_synthetic_html_bytes()).hexdigest()
    assert source["word_count"] > 0
    assert source["batches_completed"] == source["batches_total"] >= 1
    assert source["drift"] is None
    assert all(inv["passed"] for inv in source["invariants"].values())
    assert ("https://www.sec.gov/Archives/edgar/data/1433714/") in markdown
    assert "MockLLMClient smoke path" in markdown
    assert "\u2014" not in markdown
    # Launch evidence capture rule (docs/EVALUATION.md): schema version,
    # playbook content hash, and per-source launch metrics are mandatory.
    assert on_disk["launch_capture_schema_version"] == module.LAUNCH_CAPTURE_SCHEMA_VERSION
    assert len(on_disk["playbook"]["content_sha256"]) == 64
    launch = on_disk["summary"]["launch"]
    assert launch["corpus_docs"] == 1
    assert launch["total_words"] == source["word_count"]
    assert launch["total_remaining_violations"] == 0
    assert launch["total_favorable_touches"] == 0
    source_launch = source["launch_metrics"]
    assert source_launch["remaining_violation_count"] == 0
    assert source_launch["favorable_touch_count"] == 0
    assert source_launch["failed_batch_count"] == 0
    assert "Launch metrics (schema v1)" in markdown


def test_live_without_approval_exits_2_and_spends_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    module = _load_module()
    out_dir = tmp_path / "should_not_be_created"
    exit_code = module.main(
        ["--live", "--offline-dir", str(tmp_path / "missing"), "--out-dir", str(out_dir)]
    )
    captured = capsys.readouterr()
    assert exit_code == 2
    assert "needs approval first" in captured.err
    assert "$0.372" in captured.err
    assert not out_dir.exists()


def test_unknown_source_slug_is_a_clean_error(tmp_path: Path) -> None:
    module = _load_module()
    exit_code = module.main(
        [
            "--mock",
            "--offline-dir",
            str(tmp_path),
            "--out-dir",
            str(tmp_path / "out"),
            "--source",
            "no-such-source",
        ]
    )
    assert exit_code == 1
