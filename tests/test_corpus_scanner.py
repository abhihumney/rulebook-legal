"""Tests for corpus date parsing, file role classification, and triplet grouping."""

from __future__ import annotations

import json
from pathlib import Path

from rulebook.corpus.scanner import parse_date_from_filename, scan_corpus
from rulebook.corpus.trajectory import (
    auto_detect_internal_authors,
    extract_trajectories,
    mine_playbook,
)
from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition, DealFile, DealFileRole, DealTriplet, SurgicalEdit
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.redliner import apply_surgical_redlines
from rulebook.review.benchmark import benchmark_against_ground_truth
from tests.conftest import build_synthetic_docx


def test_parse_date_from_filename_formats() -> None:
    assert parse_date_from_filename("2026.03.17 - Vendor Agreement.docx") == "2026-03-17"
    assert parse_date_from_filename("Agreement DB Redline 10.31.2024.docx") == "2024-10-31"
    assert parse_date_from_filename("Agreement Edits 02.May.25.docx") == "2025-05-02"
    assert parse_date_from_filename("Agreement (00B) 11-14-2024.docx") == "2024-11-14"


def test_scan_corpus_groups_customer_and_our_paper_triplets(tmp_path: Path) -> None:
    cust_deal = tmp_path / "Customer Paper" / "AcmeCorp"
    build_synthetic_docx(cust_deal / "Acme SaaS Agreement 04.24.25.docx", [{"text": "1. Scope."}])
    build_synthetic_docx(
        cust_deal / "Acme SaaS Agreement (Vendor Redline 10-22-25).docx",
        [{"text": "1. Scope revised."}],
    )
    build_synthetic_docx(
        cust_deal / "Acme SaaS Agreement FINAL.docx", [{"text": "1. Scope final."}]
    )

    triplets = scan_corpus(tmp_path)
    assert len(triplets) == 1
    t = triplets[0]
    assert t.deal_name == "AcmeCorp"
    assert t.paper_type == "customer_paper"
    assert t.initial_file is not None and t.initial_file.role == DealFileRole.INITIAL_V0
    assert t.final_file is not None and t.final_file.role == DealFileRole.CLEAN_FINAL
    assert len(t.negotiation_rounds) == 1


def test_auto_detect_authors_exclude_deals_and_benchmark(tmp_path: Path) -> None:
    triplets = [
        DealTriplet(
            deal_name="DealA",
            paper_type="customer_paper",
            all_authors=["Alice Counsel", "Counterparty1"],
        ),
        DealTriplet(
            deal_name="DealB",
            paper_type="our_paper",
            all_authors=["Alice Counsel", "Author", "Counterparty2"],
        ),
        DealTriplet(
            deal_name="HoldoutDeal", paper_type="customer_paper", all_authors=["Bob Holdout"]
        ),
    ]
    detected = auto_detect_internal_authors(triplets, min_deals=2)
    assert detected == {"Alice Counsel"}

    # Verify exclude_deals filters out HoldoutDeal before mining
    v0 = tmp_path / "Holdout_v0.docx"
    gt = tmp_path / "Holdout_gt.docx"
    ai_v1 = tmp_path / "Holdout_AI_v1.docx"
    build_synthetic_docx(
        v0,
        [
            {
                "text": "2. Payment Terms. Customer shall pay undisputed invoices within ninety (90) days of receipt."
            },
            {
                "text": "9. Limitation of Liability. Provider's aggregate liability shall be unlimited under this Agreement."
            },
        ],
    )
    apply_surgical_redlines(
        v0,
        gt,
        [
            SurgicalEdit(
                paragraph_index=0,
                section="2",
                clause_id="payment_terms",
                disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                target_span="ninety (90) days",
                replacement_span="thirty (30) days",
            )
        ],
        author="Alice Counsel",
    )
    manifest = apply_surgical_redlines(
        v0,
        ai_v1,
        [
            SurgicalEdit(
                paragraph_index=0,
                section="2",
                clause_id="payment_terms",
                disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                target_span="ninety (90) days",
                replacement_span="thirty (30) days",
                diff_ratio=0.33,
            )
        ],
        author="Rulebook AI",
    )

    seen_prompts: list[str] = []

    def _mock_mine(sys_p: str, usr_p: str) -> str:
        seen_prompts.append(usr_p)
        return json.dumps({"rules": []})

    pb = mine_playbook(
        [
            DealTriplet(deal_name="HoldoutDeal", paper_type="customer_paper"),
            DealTriplet(deal_name="TrainDeal", paper_type="customer_paper"),
        ],
        MockLLMClient(handler=_mock_mine),
        exclude_deals={"HoldoutDeal"},
    )
    assert pb.rules == []
    assert all("HoldoutDeal" not in p for p in seen_prompts)

    bench = benchmark_against_ground_truth(v0, ai_v1, manifest, gt, our_authors={"Alice Counsel"})
    assert bench["topic_recall"] == 1.0
    assert bench["ai_edited_clauses"] == 1
    assert bench["ground_truth_edited_paragraphs"] == 1


def test_final_named_docx_with_comments_is_mined_not_dropped(tmp_path: Path) -> None:
    import zipfile

    from lxml import etree

    deal_dir = tmp_path / "Customer Paper" / "SyntheticCo"
    deal_dir.mkdir(parents=True)
    final_commented = deal_dir / "SyntheticCo MSA FINAL with Comments 2026-02-10.docx"
    build_synthetic_docx(
        final_commented,
        [
            {
                "text": "2. Payment Terms. Customer shall pay undisputed invoices within sixty (60) days of receipt."
            }
        ],
    )
    # Attach a real comment (id=1) from Counterparty Counsel with no tracked changes.
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    w = f"{{{w_ns}}}"
    with zipfile.ZipFile(final_commented, "r") as zin:
        files = {name: zin.read(name) for name in zin.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    p_el = doc_xml.find(f".//{w}body/{w}p")
    assert p_el is not None
    etree.SubElement(p_el, f"{w}commentRangeStart", {f"{w}id": "1"})
    etree.SubElement(p_el, f"{w}commentRangeEnd", {f"{w}id": "1"})
    r_el = etree.SubElement(p_el, f"{w}r")
    etree.SubElement(r_el, f"{w}commentReference", {f"{w}id": "1"})
    files["word/document.xml"] = etree.tostring(doc_xml, xml_declaration=True, encoding="UTF-8")
    comments_xml = etree.Element(f"{w}comments", nsmap={"w": w_ns})
    c_el = etree.SubElement(
        comments_xml,
        f"{w}comment",
        {f"{w}id": "1", f"{w}author": "Counterparty Counsel", f"{w}date": "2026-02-10T10:00:00Z"},
    )
    cp_el = etree.SubElement(c_el, f"{w}p")
    cr_el = etree.SubElement(cp_el, f"{w}r")
    ct_el = etree.SubElement(cr_el, f"{w}t")
    ct_el.text = "Agreed Net 60 only for annual prepay."
    files["word/comments.xml"] = etree.tostring(
        comments_xml, xml_declaration=True, encoding="UTF-8"
    )
    with zipfile.ZipFile(final_commented, "w") as zout:
        for name, data in files.items():
            zout.writestr(name, data)

    triplets = scan_corpus(tmp_path)
    assert len(triplets) == 1
    t = triplets[0]
    assert t.final_file is None
    assert len(t.negotiation_rounds) == 1
    assert t.negotiation_rounds[0].role != DealFileRole.CLEAN_FINAL
    assert t.negotiation_rounds[0].comment_count == 1

    # Default author-filtered mode omits standalone counterparty comment; include_all_comments keeps it.
    assert extract_trajectories(triplets, our_authors={"Alice Counsel"}) == []
    deltas = extract_trajectories(
        triplets, our_authors={"Alice Counsel"}, include_all_comments=True
    )
    assert len(deltas) == 1
    assert deltas[0].delta_type == "comment"
    assert "Agreed Net 60 only for annual prepay." in deltas[0].comment_text

    # Defensive check: even if a DealTriplet places a commented docx in final_file, comments are still mined.
    parsed = parse_docx(final_commented)
    manual_triplet = DealTriplet(
        deal_name="SyntheticCo",
        paper_type="customer_paper",
        final_file=DealFile(
            path=str(final_commented),
            filename=final_commented.name,
            ext=".docx",
            role=DealFileRole.CLEAN_FINAL,
            parsed_date="2026-02-10",
            comment_count=len(parsed.comments),
        ),
    )
    defensive_deltas = extract_trajectories([manual_triplet], include_all_comments=True)
    assert len(defensive_deltas) == 1
    assert defensive_deltas[0].delta_type == "comment"
