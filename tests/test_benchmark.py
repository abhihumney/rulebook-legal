"""WC-15: benchmark alignment helpers and ground-truth extraction branches."""

from __future__ import annotations

import zipfile
from pathlib import Path

from lxml import etree

from rulebook.models import (
    ClauseDisposition,
    DocumentTree,
    ParagraphNode,
    ReviewManifest,
    ReviewRevisionRecord,
    SurgicalEdit,
)
from rulebook.ooxml.parser import W, hash_text
from rulebook.ooxml.redliner import apply_surgical_redlines
from rulebook.review.benchmark import _align_our_paper_paragraphs, benchmark_against_ground_truth
from tests.conftest import build_synthetic_docx

PAYMENT_90 = "2. Payment Terms. Customer shall pay invoices within ninety (90) days of receipt."
PAYMENT_30 = "2. Payment Terms. Customer shall pay invoices within thirty (30) days of receipt."
LIABILITY_UNLIMITED = (
    "9. Limitation of Liability. Provider aggregate liability under this Agreement "
    "shall be unlimited for all claims arising hereunder."
)
INTRO = 'This Agreement is between Sample Software ("Provider") and Client Co. ("Customer").'


def _para(index: int, text: str, *, text_hash: str = "") -> ParagraphNode:
    return ParagraphNode(
        index=index,
        path=f"body/p[{index}]",
        text_accepted=text,
        text_original=text,
        text_hash=text_hash or hash_text(text),
    )


def test_align_our_paper_fuzzy_fallback_matches_exact_then_fuzzy_and_skips_rest() -> None:
    exact_text = (
        "5. Confidentiality. Each party shall protect Confidential Information "
        "with reasonable care at all times."
    )
    # Coded reference text shares almost no characters with the gt candidates,
    # so its best fuzzy ratio stays below the 0.5 alignment threshold.
    unrelated = "9876543210 !!!! ???? #### $$$$ %%%% ^^^^ &&&& ****"
    v0 = DocumentTree(
        source_path="v0.docx",
        paragraphs=[
            _para(0, "Short intro."),
            _para(1, exact_text, text_hash="exact-hash"),
            _para(2, PAYMENT_90),
            _para(3, unrelated),
        ],
    )
    gt = DocumentTree(
        source_path="gt.docx",
        paragraphs=[
            _para(0, exact_text, text_hash="exact-hash"),
            _para(1, PAYMENT_30),
            _para(2, "Tiny note."),
        ],
    )

    aligned = _align_our_paper_paragraphs(v0, gt)

    # Exact hash match wins first, the ninety/thirty payment pair fuzzy-matches,
    # the under-20-char paragraph is skipped, and the coded paragraph matches
    # no candidate above the threshold.
    assert [(p0.index, pg.index) for p0, pg in aligned] == [(1, 0), (2, 1)]


def _add_comment(docx_path: Path, paragraph_index: int, author: str, text: str) -> None:
    """Inject a single anchored comment into a synthetic docx paragraph."""
    with zipfile.ZipFile(docx_path, "r") as zf:
        files = {name: zf.read(name) for name in zf.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    target = doc_xml.findall(f".//{W}body//{W}p")[paragraph_index]
    start = etree.Element(f"{W}commentRangeStart")
    start.set(f"{W}id", "0")
    target.insert(0, start)
    end = etree.Element(f"{W}commentRangeEnd")
    end.set(f"{W}id", "0")
    target.append(end)

    comments_xml = etree.Element(
        f"{W}comments", nsmap={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    )
    comment = etree.SubElement(comments_xml, f"{W}comment")
    comment.set(f"{W}id", "0")
    comment.set(f"{W}author", author)
    comment.set(f"{W}date", "2026-12-01T00:00:00Z")
    para = etree.SubElement(comment, f"{W}p")
    run = etree.SubElement(para, f"{W}r")
    node = etree.SubElement(run, f"{W}t")
    node.text = text
    files["word/comments.xml"] = etree.tostring(
        comments_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    with zipfile.ZipFile(docx_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def _empty_manifest(paper_type: str = "customer_paper") -> ReviewManifest:
    return ReviewManifest(
        run_id="synthetic-benchmark-run",
        created_at="2026-12-11T00:00:00Z",
        source_docx="v0.docx",
        output_docx="AI_v1.docx",
        playbook_version="0.2.0b0",
        paper_type=paper_type,  # type: ignore[arg-type]
    )


def test_benchmark_customer_paper_comment_only_ground_truth_edit(tmp_path: Path) -> None:
    v0 = tmp_path / "v0.docx"
    ai_v1 = tmp_path / "AI_v1.docx"
    gt = tmp_path / "gt.docx"
    paras = [{"text": INTRO}, {"text": PAYMENT_90}, {"text": LIABILITY_UNLIMITED}]
    build_synthetic_docx(v0, paras)
    build_synthetic_docx(ai_v1, paras)
    build_synthetic_docx(gt, [*paras, {"text": "End."}])
    _add_comment(gt, 2, "Alice Counsel", "Cap this liability before signing.")

    bench = benchmark_against_ground_truth(
        v0,
        ai_v1,
        _empty_manifest(),
        gt,
        our_authors={"Alice Counsel"},
        paper_type="customer_paper",
    )

    assert bench["paper_type"] == "customer_paper"
    assert bench["ground_truth_edited_paragraphs"] == 1
    assert bench["ground_truth_topics"] == ["limitation_of_liability"]
    assert bench["missed_examples"][0]["topic"] == "limitation_of_liability"


def test_benchmark_customer_paper_clean_copy_fallback(tmp_path: Path) -> None:
    v0 = tmp_path / "v0.docx"
    ai_v1 = tmp_path / "AI_v1.docx"
    gt = tmp_path / "gt.docx"
    build_synthetic_docx(v0, [{"text": INTRO}, {"text": PAYMENT_90}])
    build_synthetic_docx(gt, [{"text": INTRO}, {"text": PAYMENT_30}])
    manifest = apply_surgical_redlines(
        v0,
        ai_v1,
        [
            SurgicalEdit(
                paragraph_index=1,
                section="2",
                clause_id="payment_terms",
                disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                target_span="ninety (90) days",
                replacement_span="thirty (30) days",
                diff_ratio=0.2,
            )
        ],
        author="Rulebook AI",
    )

    bench = benchmark_against_ground_truth(v0, ai_v1, manifest, gt, paper_type="customer_paper")

    assert bench["ground_truth_edited_paragraphs"] == 1
    assert bench["ground_truth_topics"] == ["payment_terms"]
    assert bench["paragraph_recall"] == 1.0
    assert bench["topic_recall"] == 1.0


def _make_counterparty_marked(path: Path) -> None:
    """Turn paragraph 1 of a synthetic docx into a counterparty ins/del redline."""
    with zipfile.ZipFile(path, "r") as zf:
        files = {name: zf.read(name) for name in zf.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    target = doc_xml.findall(f".//{W}body//{W}p")[1]
    for child in list(target):
        target.remove(child)

    def _run(text: str, *, deleted: bool = False) -> etree._Element:
        run = etree.Element(f"{W}r")
        node = etree.SubElement(run, f"{W}delText" if deleted else f"{W}t")
        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        node.text = text
        return run

    target.append(_run("2. Payment Terms. Customer shall pay invoices within "))
    deletion = etree.SubElement(target, f"{W}del")
    deletion.set(f"{W}id", "1")
    deletion.set(f"{W}author", "Counterparty Counsel")
    deletion.set(f"{W}date", "2026-12-01T00:00:00Z")
    deletion.append(_run("thirty (30)", deleted=True))
    insertion = etree.SubElement(target, f"{W}ins")
    insertion.set(f"{W}id", "2")
    insertion.set(f"{W}author", "Counterparty Counsel")
    insertion.set(f"{W}date", "2026-12-01T00:00:00Z")
    insertion.append(_run("ninety (90)"))
    target.append(_run(" days of receipt."))
    files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def test_benchmark_our_paper_filters_gt_comments_by_author_and_skips_short(tmp_path: Path) -> None:
    v0 = tmp_path / "our_paper_v0.docx"
    ai_v1 = tmp_path / "AI_v1.docx"
    gt = tmp_path / "gt.docx"
    paras = [
        {"text": INTRO},
        {"text": PAYMENT_30},
        {"text": LIABILITY_UNLIMITED},
        {"text": "Short."},
    ]
    build_synthetic_docx(v0, paras)
    _make_counterparty_marked(v0)
    build_synthetic_docx(ai_v1, paras)
    build_synthetic_docx(gt, paras)
    _add_comment(gt, 2, "Alice Counsel", "Please cap aggregate liability here.")

    record = ReviewRevisionRecord(
        edit=SurgicalEdit(
            paragraph_index=1,
            section="2",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="ninety (90)",
            replacement_span="thirty (30)",
        )
    )
    manifest = _empty_manifest().model_copy(update={"records": [record]})

    explicit = benchmark_against_ground_truth(
        v0, ai_v1, manifest, gt, paper_type="our_paper", our_authors={"Alice Counsel"}
    )
    assert explicit["paper_type"] == "our_paper"
    assert explicit["counterparty_marked_paragraphs"] == 1
    # Payment text reverted by the lawyer plus the kept liability comment.
    assert explicit["ground_truth_edited_paragraphs"] == 2

    filtered = benchmark_against_ground_truth(
        v0, ai_v1, manifest, gt, paper_type="our_paper", our_authors={"Bob Other"}
    )
    # The comment is authored by someone outside the filter, so only the
    # payment text change remains as a ground-truth edit.
    assert filtered["ground_truth_edited_paragraphs"] == 1

    auto_manifest = manifest.model_copy(update={"paper_type": "customer_paper"})
    resolved = benchmark_against_ground_truth(
        v0, ai_v1, auto_manifest, gt, paper_type="auto", our_authors={"Alice Counsel"}
    )
    # Auto mode resolves to our_paper from the tracked changes in v0 even
    # though the manifest itself says customer_paper.
    assert resolved["paper_type"] == "our_paper"
    assert resolved["ground_truth_edited_paragraphs"] == 2
