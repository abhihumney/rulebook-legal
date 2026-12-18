"""Offline tests for Microsoft Word Add-in manifest, icons, FastAPI CORS, and live job progress."""

from __future__ import annotations

import json
import struct
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition, Playbook, PlaybookRule
from rulebook.playbook.store import save_playbook
from tests.conftest import build_synthetic_docx

REPO_ROOT = Path(__file__).resolve().parent.parent


def _png_dimensions(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack("!II", raw[16:24])
    return w, h


def test_word_addin_manifest_and_icons_valid() -> None:
    manifest_path = REPO_ROOT / "word-addin" / "manifest.xml"
    assert manifest_path.exists()

    root = ET.fromstring(manifest_path.read_text(encoding="utf-8"))
    ns = {
        "o": "http://schemas.microsoft.com/office/appforoffice/1.1",
        "bt": "http://schemas.microsoft.com/office/officeappbasictypes/1.0",
        "ov": "http://schemas.microsoft.com/office/taskpaneappversionoverrides",
    }

    app_id = root.findtext("o:Id", default="", namespaces=ns).strip()
    assert str(uuid.UUID(app_id)) == app_id

    perms = root.findtext("o:Permissions", default="", namespaces=ns).strip()
    assert perms == "ReadWriteDocument"

    src_loc = root.find("o:DefaultSettings/o:SourceLocation", namespaces=ns)
    assert src_loc is not None
    assert src_loc.attrib.get("DefaultValue") == "https://localhost:3443/word"

    icon_urls = [
        el.attrib.get("DefaultValue", "")
        for el in root.findall(".//bt:Images/bt:Image", namespaces=ns)
    ]
    assert len(icon_urls) == 3
    assert all(url.startswith("https://localhost:3443/word-icons/") for url in icon_urls)
    for size in (16, 32, 64, 80):
        icon_file = REPO_ROOT / "web" / "public" / "word-icons" / f"icon-{size}.png"
        assert icon_file.exists(), f"Missing Word icon: {icon_file}"
        assert _png_dimensions(icon_file) == (size, size)


def test_fastapi_allows_word_https_proxy_cors_origin(tmp_path: Path) -> None:
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=RulebookSettings(_env_file=None),
    )
    client = TestClient(api)
    res = client.options(
        "/api/overview",
        headers={
            "Origin": "https://localhost:3443",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "https://localhost:3443"


def test_word_estimate_returns_time_bounds_and_job_streams_steps_and_live_edits(
    tmp_path: Path,
) -> None:
    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads_dir = tmp_path / "uploads"

    save_playbook(
        Playbook(
            name="Word Add-in Test Playbook",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    lock_state="approved",
                    preferred_position="Net 30 from invoice date.",
                )
            ],
        ),
        pb_path,
    )

    def handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "ninety (90) days",
                        "replacement_span": "thirty (30) days",
                        "risk_level": "high",
                        "internal_why": "Net 90 exceeds standard Net 30 window.",
                        "internal_precedent": "Synthetic (Payment Terms) - held Net 30.",
                        "external_rationale": "Standard payment window is Net 30.",
                    }
                ]
            }
        )

    mock_llm = MockLLMClient(handler=handler)
    api = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
        settings=RulebookSettings(_env_file=None),
        llm_factory=lambda: mock_llm,
        triage_llm_factory=lambda: mock_llm,
    )
    client = TestClient(api)

    docx_path = tmp_path / "Synthetic_MSA.docx"
    build_synthetic_docx(
        docx_path,
        [
            {"text": "MASTER SAAS AGREEMENT", "style": "Heading1"},
            {
                "text": "1. Payment Terms. Customer shall pay undisputed invoices within ninety (90) days of receipt."
            },
        ],
    )
    docx_bytes = docx_path.read_bytes()

    est_res = client.post(
        "/api/reviews/estimate",
        files={
            "file": (
                "Synthetic_MSA.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"deal_value": "150000", "paper_type": "customer_paper"},
    )
    assert est_res.status_code == 200
    est_data = est_res.json()
    assert est_data["estimated_seconds_min"] >= 10
    assert est_data["estimated_seconds_max"] > est_data["estimated_seconds_min"]

    start_res = client.post(
        "/api/reviews/start",
        files={
            "file": (
                "Synthetic_MSA.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"deal_value": "150000", "paper_type": "customer_paper"},
    )
    assert start_res.status_code == 202
    start_data = start_res.json()
    assert len(start_data["steps"]) == 6
    assert start_data["live_edits"] == []
    assert start_data["live_edit_count"] == 0

    job_id = start_data["job_id"]
    final_data = start_data
    for _ in range(50):
        poll = client.get(f"/api/reviews/jobs/{job_id}")
        assert poll.status_code == 200
        final_data = poll.json()
        if final_data["status"] in {"completed", "incomplete", "failed"}:
            break
        time.sleep(0.05)

    assert final_data["status"] == "completed"
    assert len(final_data["steps"]) == 6
    assert all(s["status"] == "done" for s in final_data["steps"])
    assert final_data["live_edit_count"] >= 1
    assert final_data["live_edits"][0]["target_span"] == "ninety (90) days"
    assert final_data["live_edits"][0]["replacement_span"] == "thirty (30) days"


def test_stage_reasoning_effort_resolution() -> None:
    from rulebook.llm.client import resolve_stage_reasoning_effort

    assert resolve_stage_reasoning_effort("high", "semantic_triage") == "low"
    assert resolve_stage_reasoning_effort("high", "readability_qa") == "low"
    assert resolve_stage_reasoning_effort("high", "tighten_diff") == "low"
    assert (
        resolve_stage_reasoning_effort("high", "batch_eval", clause_id="payment_terms") == "medium"
    )
    assert (
        resolve_stage_reasoning_effort("high", "batch_eval", clause_id="limitation_of_liability")
        == "high"
    )
    assert resolve_stage_reasoning_effort("high", "partner_audit") == "high"
    assert (
        resolve_stage_reasoning_effort("low", "batch_eval", clause_id="limitation_of_liability")
        == "low"
    )
    assert resolve_stage_reasoning_effort("", "partner_audit") == ""
    assert resolve_stage_reasoning_effort("max", "party_map") == "low"
    assert resolve_stage_reasoning_effort("max", "semantic_triage") == "low"
    assert resolve_stage_reasoning_effort("max", "readability_qa") == "low"
    assert resolve_stage_reasoning_effort("max", "tighten_diff") == "low"
    assert (
        resolve_stage_reasoning_effort("max", "batch_eval", clause_id="payment_terms") == "medium"
    )
    assert (
        resolve_stage_reasoning_effort("max", "batch_eval", clause_id="limitation_of_liability")
        == "max"
    )
    assert resolve_stage_reasoning_effort("max", "cross_section_qa") == "max"
    assert resolve_stage_reasoning_effort("max", "partner_audit") == "max"
    assert (
        resolve_stage_reasoning_effort("xhigh", "batch_eval", clause_id="indemnification")
        == "xhigh"
    )


def test_openrouter_cache_control_blocks_and_cached_tokens_telemetry(monkeypatch) -> None:
    import httpx

    from rulebook.llm.client import HTTPXLLMClient

    captured: dict[str, object] = {}

    class _DummyResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {
                "choices": [{"message": {"content": "ok"}}],
                "usage": {
                    "prompt_tokens": 1800,
                    "completion_tokens": 120,
                    "total_tokens": 1920,
                    "prompt_tokens_details": {"cached_tokens": 1400},
                    "completion_tokens_details": {"reasoning_tokens": 60},
                    "cost": 0.0012,
                },
            }

    class _DummyClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, *, headers=None, json=None):
            captured["json"] = json
            return _DummyResp()

    monkeypatch.setattr(httpx, "Client", _DummyClient)
    cfg = RulebookSettings(
        _env_file=None,
        provider="openrouter",
        model="meta/muse-spark-1.3-contributor",
        openrouter_api_key="or-test-key",
        reasoning_effort="high",
    )
    client = HTTPXLLMClient(cfg)
    out = client.complete_text(
        "sys prompt",
        "batch clause text",
        cache_prefix="shared agreement prefix",
        reasoning_effort="medium",
    )
    assert out == "ok"
    payload = captured["json"]
    assert isinstance(payload, dict)
    assert payload["reasoning"] == {"effort": "medium"}
    msgs = payload["messages"]
    assert msgs[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert msgs[1]["content"][0]["text"] == "shared agreement prefix"
    assert msgs[1]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert msgs[1]["content"][1]["text"] == "batch clause text"

    usage = client.get_usage()
    assert usage.cached_tokens == 1400
    assert usage.reasoning_tokens == 60


def test_parser_table_index_table_group_and_spacing_cleanup(tmp_path: Path) -> None:
    from rulebook.ooxml.parser import parse_docx
    from rulebook.review.redline_agent import (
        _clean_replacement_spacing,
        _table_group_for_paragraph,
    )

    assert (
        _clean_replacement_spacing("12 months , provided ; void ab initio .")
        == "12 months, provided; void ab initio."
    )

    docx_path = tmp_path / "table_group.docx"
    build_synthetic_docx(
        docx_path,
        [
            {"text": "EXHIBIT B - SERVICE LEVEL SCHEDULE", "style": "Heading1"},
            {"text": "2.1 Support Commitments. See table below."},
        ],
        include_table=True,
    )
    doc = parse_docx(docx_path)
    table_cells = [p for p in doc.paragraphs if p.is_table_cell]
    assert len(table_cells) >= 1
    assert all(p.table_index == 1 for p in table_cells)
    grp = _table_group_for_paragraph(table_cells[0])
    assert "(Table 1)" in grp


def test_parser_exhibit_table_grid_and_label(tmp_path: Path) -> None:
    import zipfile

    from lxml import etree

    from rulebook.ooxml.parser import parse_docx
    from rulebook.review.redline_agent import _adjacent_table_cells, _table_group_for_paragraph

    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    w = f"{{{w_ns}}}"
    doc_el = etree.Element(f"{w}document", nsmap={"w": w_ns})
    body = etree.SubElement(doc_el, f"{w}body")

    p_hdr = etree.SubElement(body, f"{w}p")
    ppr = etree.SubElement(p_hdr, f"{w}pPr")
    etree.SubElement(ppr, f"{w}pStyle", {f"{w}val": "Heading2"})
    r_hdr = etree.SubElement(p_hdr, f"{w}r")
    etree.SubElement(
        r_hdr, f"{w}t"
    ).text = "EXHIBIT C - ENTERPRISE SECURITY, PRIVACY & INSURANCE SCHEDULE"

    p_body = etree.SubElement(body, f"{w}p")
    r_body = etree.SubElement(p_body, f"{w}r")
    etree.SubElement(r_body, f"{w}t").text = (
        "1. Certifications & Penetration Testing: Supplier shall maintain SOC 2 Type II certification and "
        "conduct annual penetration tests. 2. Data Residency: All Customer Data shall remain in the United States."
    )

    tbl = etree.SubElement(body, f"{w}tbl")
    for row_vals in [
        ["Coverage Line", "Minimum Limit"],
        ["Commercial General Liability", "$10,000,000 per occurrence"],
        ["Cyber Liability", "$25,000,000 aggregate"],
    ]:
        tr = etree.SubElement(tbl, f"{w}tr")
        for cell_val in row_vals:
            tc = etree.SubElement(tr, f"{w}tc")
            cp = etree.SubElement(tc, f"{w}p")
            cr = etree.SubElement(cp, f"{w}r")
            etree.SubElement(cr, f"{w}t").text = cell_val

    docx_path = tmp_path / "exhibit_c_table.docx"
    ct = (
        "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(docx_path, "w") as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", rels)
        zf.writestr(
            "word/document.xml",
            etree.tostring(doc_el, xml_declaration=True, encoding="UTF-8", standalone="yes"),
        )

    parsed = parse_docx(docx_path)
    cells = [p for p in parsed.paragraphs if p.is_table_cell]
    assert len(cells) == 6
    assert cells[0].table_row == 0 and cells[0].table_col == 0
    assert cells[-1].table_row == 2 and cells[-1].table_col == 1
    assert all(p.section_number == "Exhibit C" for p in cells)
    assert _table_group_for_paragraph(cells[-1]) == "Exhibit C (Table 1)"

    adj = _adjacent_table_cells(parsed, 1)
    assert len(adj) == 6
    assert adj[-1]["row"] == 2
    assert adj[-1]["col"] == 1
    assert adj[-1]["row_header"] == "Cyber Liability"
    assert adj[-1]["col_header"] == "Minimum Limit"


def test_polish_edit_boundaries_hygiene_and_risk_calibration(tmp_path: Path) -> None:
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import (
        _calibrate_edit_risk_levels,
        _polish_edit_boundaries_and_hygiene,
    )

    p0 = ParagraphNode(
        index=2, path="body/p[2]", section_number="", text_accepted="Governing Law: Massachusetts"
    )
    p1 = ParagraphNode(
        index=10,
        path="body/p[10]",
        section_number="2.3",
        text_accepted="Customer shall not distribute the Services to unrelated third parties; (b) reverse engineer.",
    )
    p2 = ParagraphNode(
        index=20,
        path="body/p[20]",
        section_number="10.1",
        text_accepted="Except for the Excluded Claims set forth in Section 10.3, Supplier's liability is capped.",
    )
    p3 = ParagraphNode(
        index=30,
        path="body/p[30]",
        section_number="Exhibit C",
        parent_heading="EXHIBIT C - ENTERPRISE SECURITY, PRIVACY & INSURANCE SCHEDULE",
        text_accepted="All Customer Data shall be encrypted using Customer-managed BYOK keys.",
    )
    p4 = ParagraphNode(
        index=40,
        path="body/p[40]",
        section_number="14.1",
        text_accepted="This Agreement shall be governed by Massachusetts law.",
    )
    p5 = ParagraphNode(
        index=41,
        path="body/p[41]",
        section_number="Exhibit C",
        is_table_cell=True,
        table_index=3,
        text_accepted="$25,000,000 aggregate",
    )
    p6 = ParagraphNode(
        index=50,
        path="body/p[50]",
        section_number="8.3",
        text_accepted="Services contain no disabling code or remote kill-switches, and no open-source software.",
    )

    doc = DocumentTree(
        source_path=str(tmp_path / "d.docx"), paragraphs=[p0, p1, p2, p3, p4, p5, p6]
    )
    para_texts = {p.index: p.text_accepted for p in doc.paragraphs}

    edits = [
        SurgicalEdit(
            paragraph_index=2,
            section="",
            clause_id="governing_law",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Massachusetts",
            replacement_span="Delaware",
            risk_level="high",
        ),
        SurgicalEdit(
            paragraph_index=10,
            section="2.3",
            clause_id="ip_ownership",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="to unrelated third parties;",
            replacement_span=";",
            risk_level="high",
        ),
        SurgicalEdit(
            paragraph_index=20,
            section="10.1",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.WALK_AWAY_ESCALATION,
            target_span="Supplier's liability is capped",
            replacement_span="Each Party's liability is capped",
            risk_level="critical",
        ),
        SurgicalEdit(
            paragraph_index=30,
            section="Exhibit C",
            clause_id="data_privacy_security",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Customer-managed BYOK keys.",
            replacement_span="Supplier's platform AES-256 encryption, which supersedes any conflicting key-management terms in Exhibit C.",
            risk_level="critical",
        ),
        SurgicalEdit(
            paragraph_index=40,
            section="14.1",
            clause_id="governing_law",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Massachusetts law.",
            replacement_span="Delaware law.",
            risk_level="high",
        ),
        SurgicalEdit(
            paragraph_index=41,
            section="Exhibit C",
            clause_id="insurance",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="$25,000,000 aggregate",
            replacement_span="$5,000,000 aggregate",
            is_table_cell=True,
            table_group="Exhibit C (Table 3)",
            risk_level="high",
        ),
        SurgicalEdit(
            paragraph_index=50,
            section="8.3",
            clause_id="warranties",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span=", and no open-source software.",
            replacement_span="knowingly introduced by Provider, and any open-source software is disclosed.",
            risk_level="high",
        ),
    ]

    _polish_edit_boundaries_and_hygiene(edits, para_texts, doc)
    _calibrate_edit_risk_levels(edits, doc)

    # 1. Punctuation spacing: target expanded left to "Services" so accepted text is "Services;"
    assert edits[1].target_span == "Services to unrelated third parties;"
    assert edits[1].replacement_span == "Services;"
    # 2. Mid-sentence capitalization fixed
    assert edits[2].replacement_span.startswith("each Party's")
    # 3. Self-referential "in Exhibit C" stripped when inside Exhibit C
    assert "in Exhibit C" not in edits[3].replacement_span
    assert edits[3].replacement_span.endswith("encryption.")
    # 4. Calibrated severity levels
    assert edits[0].risk_level == "low"
    assert edits[2].risk_level == "critical"
    assert edits[4].risk_level == "medium"
    assert edits[5].risk_level == "medium"
    # 5. Alphanumeric word-jam guard
    assert edits[6].target_span == "kill-switches, and no open-source software."
    assert edits[6].replacement_span.startswith("kill-switches knowingly introduced")


def test_readability_qa_and_wave1_multi_tier_cache_prefix(tmp_path: Path) -> None:
    from rulebook.review.redline_agent import review_document

    pb_path = tmp_path / "pb.yaml"
    save_playbook(
        Playbook(
            name="Multi-Tier Test",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    lock_state="approved",
                    preferred_position="Net 30.",
                ),
                PlaybookRule(
                    clause_id="limitation_of_liability",
                    title="Limitation of Liability",
                    lock_state="approved",
                    preferred_position="Mutual 2x fees cap.",
                ),
            ],
        ),
        pb_path,
    )
    from rulebook.playbook.store import load_playbook

    pb = load_playbook(pb_path)
    docx_path = tmp_path / "multi_tier.docx"
    build_synthetic_docx(
        docx_path,
        [
            {"text": "SECTION 1. PAYMENT TERMS", "style": "Heading1"},
            {"text": "1.1 Fees. Customer shall pay invoices within ninety (90) days of receipt."},
            {"text": "SECTION 2. LIMITATION OF LIABILITY", "style": "Heading1"},
            {
                "text": "2.1 Cap. Supplier's aggregate liability shall not exceed five times (5x) total contract value."
            },
        ],
    )

    seen_efforts: list[str | None] = []
    qa_cache_prefixes: list[str | None] = []

    class _TrackingMockLLM(MockLLMClient):
        def complete_json(self, system_prompt: str, user_prompt: str, response_model, **kwargs):
            return super().complete_json(system_prompt, user_prompt, response_model)

    def handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Supplier"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "five times (5x) total contract value",
                    "replacement_span": "two times (2x) annual fees",
                }
            )
        if "cross-document consistency audit" in system_prompt or "Pre-Send Audit" in system_prompt:
            return json.dumps({"revisions": [], "new_edits": []})
        if "legal contract triage router" in system_prompt:
            return json.dumps({"assignments": []})
        if "payment_terms" in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "ninety (90) days",
                            "replacement_span": "thirty (30) days",
                            "risk_level": "high",
                            "internal_why": "Net 90 exceeds Net 30 standard.",
                            "external_rationale": "Standard payment is Net 30.",
                        }
                    ]
                }
            )
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 3,
                        "disposition": ClauseDisposition.WALK_AWAY_ESCALATION.value,
                        "target_span": "five times (5x) total contract value",
                        "replacement_span": "two times (2x) annual fees",
                        "risk_level": "critical",
                        "internal_why": "5x TCV is walk-away.",
                        "external_rationale": "Cap at 2x annual fees.",
                    }
                ]
            }
        )

    base_mock = _TrackingMockLLM(handler=handler)
    base_mock.settings = RulebookSettings(_env_file=None, reasoning_effort="high")

    orig_complete_json = base_mock.complete_json

    def wrapped_complete_json(
        system_prompt, user_prompt, response_model, *, cache_prefix=None, reasoning_effort=None
    ):
        if "Accept-All readability review" in system_prompt:
            qa_cache_prefixes.append(cache_prefix)
        elif "surgical first-pass redline" in system_prompt:
            seen_efforts.append(reasoning_effort)
        return orig_complete_json(system_prompt, user_prompt, response_model)

    base_mock.complete_json = wrapped_complete_json  # type: ignore[method-assign]

    out_path = tmp_path / "out.docx"
    manifest = review_document(
        docx_path,
        out_path,
        pb,
        base_mock,
        paper_type="customer_paper",
        semantic_triage=False,
        readability_qa=True,
        full_document_audit=False,
    )
    assert manifest.completed_batches == 2
    assert len(manifest.records) == 2
    assert set(seen_efforts) == {"medium", "high"}
    assert qa_cache_prefixes and all(bool(cp) for cp in qa_cache_prefixes)


def test_detect_section_preserves_lowercase_continuation() -> None:
    from rulebook.ooxml.parser import _detect_section_and_heading

    sec, hdg = _detect_section_and_heading(
        "provisions of this Section may be enforced by any court of competent jurisdiction.",
        "",
        False,
        "17.4",
        "Continued Services; Enforcement",
    )
    assert sec == "17.4"
    assert hdg == "Continued Services; Enforcement"

    # Even if a lowercase continuation begins with a word matching a letter prefix like "a. ..."
    sec2, hdg2 = _detect_section_and_heading(
        "a. continuation under prior obligation regarding deliverables.",
        "",
        False,
        "17.4",
        "Continued Services; Enforcement",
    )
    assert sec2 == "17.4"
    assert hdg2 == "Continued Services; Enforcement"


def test_attach_split_continuations_pairs_page_break_orphans() -> None:
    from rulebook.models import DocumentTree, ParagraphNode
    from rulebook.review.redline_agent import _attach_split_continuations

    p240 = ParagraphNode(
        index=240,
        path="body/p[240]",
        section_number="17.4",
        heading="Continued Services; Enforcement",
        text_accepted="17.4 Continued Services. VendorCo shall continue timely performance. The",
        text_original="17.4 Continued Services. VendorCo shall continue timely performance. The",
        text_hash="h240",
    )
    p241 = ParagraphNode(
        index=241,
        path="body/p[241]",
        section_number="17.4",
        heading="Continued Services; Enforcement",
        text_accepted=(
            "provisions of this Section may be enforced and the prevailing Party shall recover attorneys' fees."
        ),
        text_original=(
            "provisions of this Section may be enforced and the prevailing Party shall recover attorneys' fees."
        ),
        text_hash="h241",
    )
    p242 = ParagraphNode(
        index=242,
        path="body/p[242]",
        section_number="18.1",
        heading="Assignment",
        text_accepted="18.1 Assignment. Neither Party may assign without prior written consent.",
        text_original="18.1 Assignment. Neither Party may assign without prior written consent.",
        text_hash="h242",
    )
    doc = DocumentTree(source_path="test.docx", paragraphs=[p240, p241, p242])
    rule = PlaybookRule(
        clause_id="dispute_resolution",
        title="Dispute Resolution",
        lock_state="approved",
        preferred_position="No prevailing-party attorneys' fees.",
    )
    grouped = {"dispute_resolution": (rule, [(p240, p240.text_accepted)])}

    _attach_split_continuations(grouped, doc, attached_table_cell_indices=set())
    paired = [p.index for p, _ in grouped["dispute_resolution"][1]]
    assert paired == [240, 241]


def test_collect_unedited_related_clauses_prioritizes_high_risk_contradictions() -> None:
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import _collect_unedited_related_clauses

    paras: list[ParagraphNode] = []
    # Flood Section 1 with 50 unedited definitions that previously starved downstream contradictions
    for i in range(50):
        paras.append(
            ParagraphNode(
                index=i,
                path=f"body/p[{i}]",
                section_number=f"1.{i + 1}",
                heading="Definitions",
                parent_heading="GENERAL",
                text_accepted=(
                    f"1.{i + 1} Defined Term {i}. Means standard healthcare plan term number {i} used throughout this Agreement."
                ),
                text_original=(
                    f"1.{i + 1} Defined Term {i}. Means standard healthcare plan term number {i} used throughout this Agreement."
                ),
                text_hash=f"d{i}",
            )
        )

    edited_927 = ParagraphNode(
        index=50,
        path="body/p[50]",
        section_number="9.2.7",
        heading="Return of Data",
        parent_heading="CONFIDENTIALITY",
        text_accepted="9.2.7 Receiving Party shall delete active production copies within 30 days.",
        text_original="9.2.7 Receiving Party shall delete active production copies within 30 days.",
        text_hash="p50",
    )
    unedited_929 = ParagraphNode(
        index=51,
        path="body/p[51]",
        section_number="9.2.9",
        heading="Destruction",
        parent_heading="CONFIDENTIALITY",
        text_accepted=(
            "9.2.9 Destruction of Confidential Information. Receiving Party shall destroy within 45 days "
            "(135 days for backup media) all Confidential Information."
        ),
        text_original=(
            "9.2.9 Destruction of Confidential Information. Receiving Party shall destroy within 45 days "
            "(135 days for backup media) all Confidential Information."
        ),
        text_hash="p51",
    )
    unedited_1122 = ParagraphNode(
        index=52,
        path="body/p[52]",
        section_number="11.2.2",
        heading="All Rights; No Infringement",
        parent_heading="WARRANTIES",
        text_accepted=(
            "11.2.2 All Rights; No infringement. VendorCo warrants the Subscription Service will not violate or infringe any third-party intellectual property right."
        ),
        text_original=(
            "11.2.2 All Rights; No infringement. VendorCo warrants the Subscription Service will not violate or infringe any third-party intellectual property right."
        ),
        text_hash="p52",
    )
    unedited_11210 = ParagraphNode(
        index=53,
        path="body/p[53]",
        section_number="11.2.10",
        heading="Warranty against Harmful Code",
        parent_heading="WARRANTIES",
        text_accepted=(
            "11.2.10 Warranty against Harmful Code. VendorCo shall reimburse Customer for all personnel costs from harmful code in addition to any other remedies."
        ),
        text_original=(
            "11.2.10 Warranty against Harmful Code. VendorCo shall reimburse Customer for all personnel costs from harmful code in addition to any other remedies."
        ),
        text_hash="p53",
    )
    edited_174 = ParagraphNode(
        index=54,
        path="body/p[54]",
        section_number="17.4",
        heading="Continued Services",
        parent_heading="DISPUTE RESOLUTION",
        text_accepted="17.4 Continued Services. The",
        text_original="17.4 Continued Services. The",
        text_hash="p54",
    )
    unedited_174_cont = ParagraphNode(
        index=55,
        path="body/p[55]",
        section_number="17.4",
        heading="Continued Services",
        parent_heading="DISPUTE RESOLUTION",
        text_accepted=(
            "provisions of this Section may be enforced and the prevailing party shall be entitled to attorneys' fees; "
            "nothing prohibits suspending Services for amounts outstanding more than ninety (90) days."
        ),
        text_original=(
            "provisions of this Section may be enforced and the prevailing party shall be entitled to attorneys' fees; "
            "nothing prohibits suspending Services for amounts outstanding more than ninety (90) days."
        ),
        text_hash="p55",
    )
    paras.extend(
        [edited_927, unedited_929, unedited_1122, unedited_11210, edited_174, unedited_174_cont]
    )
    doc = DocumentTree(source_path="test.docx", paragraphs=paras)

    candidate_edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="1.1",
            clause_id="general_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Defined Term 0",
            replacement_span="Updated Term 0",
            diff_ratio=0.1,
            internal_comment="Internal",
            external_comment="External",
            risk_level="medium",
            rationale="Align definition",
        ),
        SurgicalEdit(
            paragraph_index=50,
            section="9.2.7",
            clause_id="data_privacy_security",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="delete active production copies",
            replacement_span="delete active production copies excluding routine backups",
            diff_ratio=0.1,
            internal_comment="Internal",
            external_comment="External",
            risk_level="high",
            rationale="Protect backups",
        ),
        SurgicalEdit(
            paragraph_index=54,
            section="17.4",
            clause_id="dispute_resolution",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Continued Services.",
            replacement_span="Continued Services (subject to suspension rights).",
            diff_ratio=0.1,
            internal_comment="Internal",
            external_comment="External",
            risk_level="high",
            rationale="Protect suspension right",
        ),
    ]

    picked = _collect_unedited_related_clauses(candidate_edits, None, doc, None, None)
    picked_indices = [p.index for p, _, _ in picked]
    assert {51, 52, 53, 55}.issubset(set(picked_indices))
    assert [idx for idx in picked_indices[:4]] == [51, 52, 53, 55]


def test_substitute_company_placeholders_extracts_doc_notice_email_and_enforces_party_labels() -> (
    None
):
    from rulebook.models import DocumentTree, ParagraphNode, PartyRoleMap, SurgicalEdit
    from rulebook.review.redline_agent import (
        _enforce_party_labels,
        _substitute_company_placeholders,
    )

    paras = [
        ParagraphNode(
            index=0,
            path="body/p[0]",
            section_number="19.5",
            heading="Notices",
            text_accepted="In the case of Meridian Bank: Meridian Bank Corp. notices@meridianbank.example",
            text_original="In the case of Meridian Bank: Meridian Bank Corp. notices@meridianbank.example",
            text_hash="n0",
        ),
        ParagraphNode(
            index=1,
            path="body/p[1]",
            section_number="19.5",
            heading="Notices",
            text_accepted="In the case of Service Provider: CloudSuite LLC Attn: LEGAL legal@cloudsuite.example",
            text_original="In the case of Service Provider: CloudSuite LLC Attn: LEGAL legal@cloudsuite.example",
            text_hash="n1",
        ),
        ParagraphNode(
            index=2,
            path="body/p[2]",
            section_number="17.3",
            heading="Exceptions",
            text_accepted="(i) fraud or gross negligence of Service Provider",
            text_original="(i) fraud or gross negligence of Service Provider",
            text_hash="n2",
        ),
    ]
    doc = DocumentTree(source_path="meridian.docx", paragraphs=paras)
    para_texts = {p.index: p.text_original for p in paras}
    party_map = PartyRoleMap(
        us_labels=["Service Provider", "CloudSuite"],
        counterparty_labels=["Meridian Bank"],
        agreement_type="Master Services Agreement",
        our_role="vendor",
    )

    edits = [
        SurgicalEdit(
            paragraph_index=1,
            section="19.5",
            clause_id="governing_law",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Attn: LEGAL",
            replacement_span="Attn: Legal Department with a required email copy to [Vendor Legal Email]",
            internal_comment="Why: Route legal notices.",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="17.3",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="(i) fraud or gross negligence of Service Provider",
            replacement_span="(i) fraud by either Party and breach of Customer's payment obligations",
            internal_comment="Why: Keep payment uncapped.",
        ),
    ]

    substituted = _substitute_company_placeholders(
        edits, None, para_texts, doc=doc, party_map=party_map
    )
    assert substituted == 1
    assert "legal@cloudsuite.example" in edits[0].replacement_span
    assert "[Vendor Legal Email]" not in edits[0].replacement_span

    enforced = _enforce_party_labels(edits, para_texts, party_map)
    assert enforced == 1
    assert "Meridian Bank's payment obligations" in edits[1].replacement_span
    assert "Customer" not in edits[1].replacement_span


def test_verify_numeric_and_logical_invariants_catches_cap_merger_suspension_and_split() -> None:
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import _verify_numeric_and_logical_invariants

    paras = [
        ParagraphNode(
            index=0,
            path="body/p[0]",
            section_number="17.2",
            heading="Direct Cap",
            text_accepted="17.2 Aggregate liability shall not exceed Two Million Dollars ($2,000,000).",
            text_original="17.2 Aggregate liability shall not exceed Two Million Dollars ($2,000,000).",
            text_hash="c0",
        ),
        ParagraphNode(
            index=1,
            path="body/p[1]",
            section_number="17.3",
            heading="Exceptions",
            text_accepted=(
                "17.3 Exceptions. Sections 17.1 and 17.2 shall not apply to indemnification, "
                "which shall remain subject to a cap of Five Million Dollars ($5,000,000)."
            ),
            text_original=(
                "17.3 Exceptions. Sections 17.1 and 17.2 shall not apply to indemnification, "
                "which shall remain subject to a cap of Five Million Dollars ($5,000,000)."
            ),
            text_hash="c1",
        ),
        ParagraphNode(
            index=2,
            path="body/p[2]",
            section_number="19.4",
            heading="Assignment",
            text_accepted=(
                "19.4 Neither Party may assign without consent. Any assignment pursuant to any plan "
                "of merger, consolidation, or liquidation, will be deemed an assignment for which prior "
                "consent is required, and any assignment made without consent will be void."
            ),
            text_original=(
                "19.4 Neither Party may assign without consent. Any assignment pursuant to any plan "
                "of merger, consolidation, or liquidation, will be deemed an assignment for which prior "
                "consent is required, and any assignment made without consent will be void."
            ),
            text_hash="c2",
        ),
        ParagraphNode(
            index=3,
            path="body/p[3]",
            section_number="11.4",
            heading="Disputed Charges",
            text_accepted="11.4 Services may be suspended for undisputed amounts more than thirty (30) days overdue.",
            text_original="11.4 Services may be suspended for undisputed amounts more than thirty (30) days overdue.",
            text_hash="c3",
        ),
        ParagraphNode(
            index=4,
            path="body/p[4]",
            section_number="19.1",
            heading="Continued Performance",
            text_accepted="19.1 Nothing prohibits suspending Services for amounts outstanding more than ninety (90) days.",
            text_original="19.1 Nothing prohibits suspending Services for amounts outstanding more than ninety (90) days.",
            text_hash="c4",
        ),
        ParagraphNode(
            index=5,
            path="body/p[5]",
            section_number="5.1",
            heading="Rights",
            text_accepted="Service Provider grants Meridian Bank and its",
            text_original="Service Provider grants Meridian Bank and its",
            text_hash="c5",
        ),
        ParagraphNode(
            index=6,
            path="body/p[6]",
            section_number="5.1",
            heading="Rights",
            text_accepted="Affiliates a limited, non-exclusive license to use the Services.",
            text_original="Affiliates a limited, non-exclusive license to use the Services.",
            text_hash="c6",
        ),
    ]
    doc = DocumentTree(source_path="invariants.docx", paragraphs=paras)
    para_texts = {p.index: p.text_original for p in paras}
    edits = [
        SurgicalEdit(
            paragraph_index=1,
            section="17.3",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Five Million Dollars ($5,000,000)",
            replacement_span="One Million Dollars ($1,000,000)",
            internal_comment="Why: Cap indemnity.",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="19.4",
            clause_id="assignment",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Neither Party may assign without consent.",
            replacement_span=(
                "Neither Party may assign without consent, except that either Party may assign "
                "the Agreement in its entirety to an acquirer in a merger or asset sale."
            ),
            internal_comment="Why: M&A carve-out.",
        ),
        SurgicalEdit(
            paragraph_index=3,
            section="11.4",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="more than thirty (30) days overdue",
            replacement_span="more than thirty (30) days past due",
            internal_comment="Why: 30d suspension.",
        ),
        SurgicalEdit(
            paragraph_index=5,
            section="5.1",
            clause_id="ip_ownership",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Service Provider grants Meridian Bank and its",
            replacement_span="Service Provider grants Meridian Bank a limited, revocable license.",
            internal_comment="Why: Scope license.",
        ),
    ]

    violations = _verify_numeric_and_logical_invariants(edits, para_texts, doc)
    kinds = {v["kind"] for v in violations}
    assert {
        "inverted_super_cap",
        "assignment_merger_contradiction",
        "suspension_days_mismatch",
        "split_boundary_orphan",
    }.issubset(kinds)


def test_verify_flags_protected_exception_capping_removal_and_negation_flip() -> None:
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import _verify_numeric_and_logical_invariants

    def _para(idx: int, section: str, text: str) -> ParagraphNode:
        return ParagraphNode(
            index=idx,
            path=f"body/p[{idx}]",
            section_number=section,
            heading="Liability",
            text_accepted=text,
            text_original=text,
            text_hash=f"p{idx}",
        )

    paras = [
        _para(
            0,
            "8.1",
            "8.1 The limitations shall not apply to (a) death or personal injury, "
            "(b) fraud or willful misconduct, (c) indemnification obligations.",
        ),
        _para(
            1,
            "8.2",
            "8.2 The limitations will not apply in cases of intentional misconduct "
            "or gross negligence by either party.",
        ),
        _para(
            2,
            "8.3",
            "8.3 The limitation shall not apply to personal injury caused by Provider.",
        ),
        _para(
            3,
            "8.4",
            "8.4 Indemnification obligations shall remain subject to a cap of "
            "Five Million Dollars ($5,000,000).",
        ),
    ]
    doc = DocumentTree(source_path="protected.docx", paragraphs=paras)
    para_texts = {p.index: p.text_original for p in paras}
    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="8.1",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="(b) fraud or willful misconduct,",
            replacement_span="(b) fraud or willful misconduct, subject to a super-cap of $1,000,000,",
            internal_comment="Why: bound exceptions.",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="8.2",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="will not apply",
            replacement_span="will apply",
            internal_comment="Why: flip.",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="8.3",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="personal injury",
            replacement_span="property damage",
            internal_comment="Why: swap.",
        ),
        SurgicalEdit(
            paragraph_index=3,
            section="8.4",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Five Million Dollars ($5,000,000)",
            replacement_span="Two Million Dollars ($2,000,000)",
            internal_comment="Why: lower indemnity cap (allowed).",
        ),
    ]

    violations = _verify_numeric_and_logical_invariants(edits, para_texts, doc)
    flagged = {(v["kind"], tuple(v["paragraph_indices"])) for v in violations}  # type: ignore[arg-type]
    assert ("protected_exception_capped", (0,)) in flagged
    assert ("protected_exception_capped", (1,)) in flagged
    assert ("protected_exception_removed", (2,)) in flagged
    # Indemnity super-caps are legitimate and must not be flagged protected.
    assert not any(3 in idxs for _, idxs in flagged)


def test_is_mid_sentence_split_handles_uppercase_continuation() -> None:
    from rulebook.models import ParagraphNode
    from rulebook.review.redline_agent import _is_mid_sentence_split

    p87 = ParagraphNode(
        index=87,
        path="body/p[87]",
        section_number="5.1",
        text_accepted="Service Provider grants to Meridian Bank and its",
        text_original="Service Provider grants to Meridian Bank and its",
        text_hash="p87",
    )
    p88 = ParagraphNode(
        index=88,
        path="body/p[88]",
        section_number="5.1",
        text_accepted="Affiliates a limited, non-transferable license during the Term.",
        text_original="Affiliates a limited, non-transferable license during the Term.",
        text_hash="p88",
    )
    assert _is_mid_sentence_split(p87, p88) is True


def test_invariants_do_not_flag_list_items_or_repeated_page_furniture() -> None:
    """WC-49: enumeration items and repeated SEC page furniture are not splits.

    On the live Anthem/Castlight exhibit, 11 of 19 split-boundary flags had
    the repeated SEC confidentiality banner as the previous paragraph, 2 had
    a page footer as the next paragraph, and 6 were list items (a./b.,
    ii./iii.) whose lowercase labels mimic continuation fragments.
    """
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import _verify_numeric_and_logical_invariants

    banner = (
        "CERTAIN CONFIDENTIAL INFORMATION CONTAINED IN THIS DOCUMENT, MARKED BY [***], "
        "HAS BEEN OMITTED BECAUSE IT IS NOT MATERIAL AND WOULD LIKELY CAUSE COMPETITIVE "
        "HARM TO THE COMPANY IF PUBLICLY DISCLOSED."
    )

    def para(index: int, section: str, text: str) -> ParagraphNode:
        return ParagraphNode(
            index=index,
            path=f"body/p[{index}]",
            section_number=section,
            text_accepted=text,
            text_original=text,
            text_hash=f"h{index}",
        )

    paras = [
        para(0, "9.4", "a. Performance Guarantee Penalty for Severity 1 shall apply."),
        para(1, "9.4", "b. Performance Guarantee Penalty for Severity 2 shall apply."),
        para(2, "9.5", "ii. Exclusivity. The product shall be made available only to Anthem."),
        para(3, "9.5", "iii. Revenue Share. Anthem shall receive a share of revenue."),
        para(4, "5.1", banner),
        para(5, "5.1", banner),
        para(6, "5.1", banner),
        para(7, "5.1", "compliance is Provider responsibility under the applicable terms."),
    ]
    doc = DocumentTree(source_path="false-positives.docx", paragraphs=paras)
    para_texts = {p.index: p.text_original for p in paras}
    edits = [
        SurgicalEdit(
            paragraph_index=1,
            section="9.4",
            clause_id="sla_support",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="shall apply",
            replacement_span="shall apply strictly",
        ),
        SurgicalEdit(
            paragraph_index=3,
            section="9.5",
            clause_id="ip_ownership",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="shall receive",
            replacement_span="shall receive promptly",
        ),
        SurgicalEdit(
            paragraph_index=7,
            section="5.1",
            clause_id="data_privacy_security",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="compliance is Provider responsibility",
            replacement_span="compliance remains Provider responsibility",
        ),
    ]
    violations = _verify_numeric_and_logical_invariants(edits, para_texts, doc)
    assert [v for v in violations if v["kind"] == "split_boundary_orphan"] == []


def test_invariants_ignore_paren_lists_short_banners_folio_and_prior_notice_days() -> None:
    """Right-paren/pipe list labels, short repeated banners, folio lines, and notice days are not false positives."""
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import _verify_numeric_and_logical_invariants

    short_banner = "ACME AND VENDOR CONFIDENTIAL INFORMATION"

    def para(index: int, section: str, text: str) -> ParagraphNode:
        return ParagraphNode(
            index=index,
            path=f"body/p[{index}]",
            section_number=section,
            text_accepted=text,
            text_original=text,
            text_hash=f"fp{index}",
        )

    paras = [
        para(0, "4.1", "a) | Incident Management: Vendor will resolve incidents promptly."),
        para(1, "4.1", "b) | SLA Improvement: Client and Vendor expect SLAs to improve."),
        para(2, "5.9", "Subject to Section 4.1(c), for each Service Level Failure."),
        para(3, "5.9", "a) Service Level Credits"),
        para(4, "5.9", "iii) | No Earn Back obligation applies to Client."),
        para(
            5, "5.9", "iv) | The Parties agree that Service Level Credits are liquidated remedies."
        ),
        para(
            6,
            "18.6",
            "Within 9 months prior to expiration, Vendor shall provide termination assistance.",
        ),
        para(7, "18.6", short_banner),
        para(8, "19.1", short_banner),
        para(9, "20.4", short_banner),
        para(10, "12.5", "Client consent shall be required for subcontracting with any person."),
        para(11, "12.5", "Folio 32 /Folio"),
        para(12, "12.5", "PAGEBREAK"),
        para(13, "12.5", "Page 12 of 45"),
        para(
            14,
            "6.4",
            "6.4 Suspension of Service. If any charge owing by Customer is 30 days or more overdue, "
            "Vendor may suspend Services until paid in full, provided Vendor has given Customer at "
            "least 10 days' prior notice that its account is overdue.",
        ),
    ]
    doc = DocumentTree(source_path="retest-false-positives.docx", paragraphs=paras)
    para_texts = {p.index: p.text_original for p in paras}
    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="4.1",
            clause_id="sla_support",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="promptly",
            replacement_span="within committed SLA timeframes",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="5.9",
            clause_id="sla_support",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Service Level Failure.",
            replacement_span="Service Level Failure, credits apply.",
        ),
        SurgicalEdit(
            paragraph_index=4,
            section="5.9",
            clause_id="sla_support",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Client.",
            replacement_span="Customer.",
        ),
        SurgicalEdit(
            paragraph_index=6,
            section="18.6",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="termination assistance.",
            replacement_span="termination assistance for up to 12 months.",
        ),
        SurgicalEdit(
            paragraph_index=10,
            section="12.5",
            clause_id="subcontracting",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="any person.",
            replacement_span="any material third-party subcontractor.",
        ),
        SurgicalEdit(
            paragraph_index=14,
            section="6.4",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="at least 10 days' prior notice that its account is overdue",
            replacement_span="at least 10 days' prior notice (running concurrently with the 30-day overdue period)",
        ),
    ]
    violations = _verify_numeric_and_logical_invariants(edits, para_texts, doc)
    assert [
        v for v in violations if v["kind"] in {"split_boundary_orphan", "suspension_days_mismatch"}
    ] == []

    # True-positive conflicting overdue thresholds across clauses must still trigger.
    paras_conflict = [
        para(
            0,
            "6.4",
            "6.4 Vendor may suspend Services if charges are more than 30 days past due.",
        ),
        para(
            1,
            "19.1",
            "19.1 Nothing prohibits suspending Services for amounts outstanding more than ninety (90) days.",
        ),
    ]
    doc_conflict = DocumentTree(source_path="suspension-conflict.docx", paragraphs=paras_conflict)
    edits_conflict = [
        SurgicalEdit(
            paragraph_index=0,
            section="6.4",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="30 days past due",
            replacement_span="30 days overdue",
        ),
    ]
    conflict_violations = _verify_numeric_and_logical_invariants(
        edits_conflict, {p.index: p.text_original for p in paras_conflict}, doc_conflict
    )
    assert [v for v in conflict_violations if v["kind"] == "suspension_days_mismatch"]


def test_verify_flags_breach_refund_stripped_and_allows_convenience_or_carveout() -> None:
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import _verify_numeric_and_logical_invariants

    def _para(idx: int, section: str, text: str) -> ParagraphNode:
        return ParagraphNode(
            index=idx,
            path=f"body/p[{idx}]",
            section_number=section,
            heading="Term and Termination",
            text_accepted=text,
            text_original=text,
            text_hash=f"p{idx}",
        )

    paras = [
        _para(
            0,
            "6.1",
            "6.1 Termination for Cause. Either party may terminate for uncured material breach, "
            "and Provider shall provide a pro-rata refund of prepaid unused fees.",
        ),
        _para(
            1,
            "6.2",
            "6.2 Effect of Breach Termination. Upon termination by Customer for Provider's uncured "
            "material breach, Provider will refund any prepaid fees for the remainder of the term.",
        ),
        _para(
            2,
            "6.3",
            "6.3 Cure Period. Either party may terminate upon thirty (30) days written notice of "
            "an uncured material breach.",
        ),
        _para(
            3,
            "6.4",
            "6.4 Termination for Convenience. Customer may terminate for convenience upon "
            "thirty (30) days notice and receive a pro-rata refund of prepaid fees.",
        ),
        _para(
            4,
            "6.5",
            "6.5 Fees. Customer may terminate for uncured material breach upon thirty (30) days "
            "notice, and fees paid are due under the Order Form.",
        ),
    ]
    doc = DocumentTree(source_path="refunds.docx", paragraphs=paras)
    para_texts = {p.index: p.text_original for p in paras}
    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="6.1",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Provider shall provide a pro-rata refund of prepaid unused fees.",
            replacement_span="all prepaid fees are non-refundable.",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="6.2",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Provider will refund any prepaid fees for the remainder of the term.",
            replacement_span="all payment obligations accelerate immediately.",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="6.3",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="an uncured material breach.",
            replacement_span="an uncured material breach. All fees are non-refundable under any circumstances.",
        ),
        SurgicalEdit(
            paragraph_index=3,
            section="6.4",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span=(
                "may terminate for convenience upon thirty (30) days notice and receive a "
                "pro-rata refund of prepaid fees."
            ),
            replacement_span="may not terminate for convenience and all prepaid fees are non-refundable.",
        ),
        SurgicalEdit(
            paragraph_index=4,
            section="6.5",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="and fees paid are due under the Order Form.",
            replacement_span=(
                "and all fees are non-refundable except upon termination by Customer for "
                "Provider's uncured material breach."
            ),
        ),
    ]
    violations = _verify_numeric_and_logical_invariants(edits, para_texts, doc)
    flagged_idxs = {
        idx
        for v in violations
        if v["kind"] == "breach_refund_stripped"
        for idx in v["paragraph_indices"]  # type: ignore[attr-defined]
    }
    assert flagged_idxs == {0, 1, 2}


def test_verify_flags_redacted_span_replaced_and_allows_preserved_or_bracketed() -> None:
    from rulebook.models import DocumentTree, ParagraphNode, SurgicalEdit
    from rulebook.review.redline_agent import _verify_numeric_and_logical_invariants

    def _para(idx: int, section: str, text: str) -> ParagraphNode:
        return ParagraphNode(
            index=idx,
            path=f"body/p[{idx}]",
            section_number=section,
            heading="General",
            text_accepted=text,
            text_original=text,
            text_hash=f"p{idx}",
        )

    paras = [
        _para(0, "8.1", "8.1 Aggregate liability shall not exceed $[***] under this Agreement."),
        _para(1, "8.2", "8.2 Cure period shall be [REDACTED] days after written notice."),
        _para(2, "8.3", "8.3 Super-cap shall not exceed $______ in aggregate."),
        _para(3, "8.4", "8.4 Aggregate liability shall not exceed [***] for all claims."),
        _para(4, "8.5", "8.5 Provider aggregate liability is unlimited and capped at $[***]."),
        _para(5, "8.6", "8.6 Liability is unlimited. Cure period is [***] days."),
        _para(6, "8.7", "8.7 Wind-down support period shall be [***] months."),
        _para(
            7,
            "8.8",
            "8.8 Client may, at its sole option, extend the Term for *** on the terms set forth herein.",
        ),
        _para(
            8,
            "8.9",
            "8.9 Client may terminate without cause for its convenience at any time after *** following the Effective Date.",
        ),
        _para(9, "8.10", "8.10 Crime insurance that [***] with a limit of not less than [***]."),
    ]
    doc = DocumentTree(source_path="redacted.docx", paragraphs=paras)
    para_texts = {p.index: p.text_original for p in paras}
    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="8.1",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="$[***]",
            replacement_span="$1,000,000",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="8.2",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="[REDACTED] days",
            replacement_span="thirty (30) days",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="8.3",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="$______",
            replacement_span="$5,000,000",
        ),
        SurgicalEdit(
            paragraph_index=3,
            section="8.4",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="[***]",
            replacement_span="[amount to be confirmed]",
        ),
        SurgicalEdit(
            paragraph_index=4,
            section="8.5",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Provider aggregate liability is unlimited and capped at $[***]",
            replacement_span="Each party's aggregate liability is capped at $[***]",
        ),
        SurgicalEdit(
            paragraph_index=5,
            section="8.6",
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Liability is unlimited.",
            replacement_span="Liability is capped at twelve months of fees.",
        ),
        SurgicalEdit(
            paragraph_index=6,
            section="8.7",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="[***] months",
            replacement_span="three (3) months",
        ),
        SurgicalEdit(
            paragraph_index=7,
            section="8.8",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span=(
                "Client may, at its sole option, extend the Term for *** on the terms set forth herein."
            ),
            replacement_span="the Term will expire unless the Parties agree in writing to a Renewal Term.",
        ),
        SurgicalEdit(
            paragraph_index=8,
            section="8.9",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span=(
                "Client may terminate without cause for its convenience at any time after *** "
                "following the Effective Date."
            ),
            replacement_span=(
                "Client may terminate only for a material breach that remains uncured thirty (30) "
                "days after written notice."
            ),
        ),
        SurgicalEdit(
            paragraph_index=9,
            section="8.10",
            clause_id="insurance",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Crime insurance that [***] with a limit of not less than [***].",
            replacement_span=(
                "Crime insurance that [***], subject to Provider's active Certificate of Insurance limits."
            ),
        ),
    ]
    violations = _verify_numeric_and_logical_invariants(edits, para_texts, doc)
    flagged_idxs = {
        idx
        for v in violations
        if v["kind"] == "redacted_span_replaced"
        for idx in v["paragraph_indices"]  # type: ignore[attr-defined]
    }
    assert flagged_idxs == {0, 1, 2, 6}
