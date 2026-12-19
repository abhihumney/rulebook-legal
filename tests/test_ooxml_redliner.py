"""Tests for native OOXML Track Changes, comment wiring, formatting preservation, and sanitization."""

from __future__ import annotations

import zipfile
from pathlib import Path

from lxml import etree

from rulebook.models import ClauseDisposition, FailedBatchNote, SurgicalEdit
from rulebook.ooxml.parser import W, parse_docx
from rulebook.ooxml.redliner import (
    apply_surgical_redlines,
    compute_word_diff_ratio,
    normalize_span_boundaries,
)
from rulebook.ooxml.sanitizer import sanitize_docx
from tests.conftest import build_synthetic_docx


def test_surgical_ooxml_track_changes_preserves_runs_numbering_and_wires_comments(
    tmp_path: Path,
) -> None:
    src = tmp_path / "incoming.docx"
    out = tmp_path / "redlined.docx"
    clean = tmp_path / "clean_for_customer.docx"

    # Deliberately fragment the sentence across 4 runs with bold formatting on "unlimited".
    build_synthetic_docx(
        src,
        [
            {"text": "1. Payment Terms", "style": "Heading1", "numbering": True},
            {
                "runs": [
                    ("Customer shall pay invoices within ", False, False),
                    ("ninety (90) days", True, False),
                    (" of receipt.", False, False),
                ],
                "numbering": True,
            },
        ],
        include_table=True,
    )

    edit = SurgicalEdit(
        paragraph_index=1,
        section="1",
        clause_id="payment_terms",
        disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        target_span="within ninety (90) days of receipt",
        replacement_span="within thirty (30) days of receipt",
        diff_ratio=compute_word_diff_ratio(
            "within ninety (90) days of receipt",
            "within thirty (30) days of receipt",
        ),
        internal_comment="Why: Standard is Net-30.\nPast deals: SyntheticDeal (Payment Terms) - settled on Net-30.",
        external_comment="Aligning with our standard Net-30 payment window.",
        risk_level="medium",
    )

    manifest = apply_surgical_redlines(src, out, [edit], author="Rulebook AI")
    assert len(manifest.records) == 1
    assert len(manifest.records[0].comment_ids) == 1

    parsed = parse_docx(out)
    assert parsed.has_numbering is True
    assert parsed.tables_count == 1
    p1 = parsed.paragraphs[1]
    assert p1.has_numbering is True
    assert p1.text_original == "Customer shall pay invoices within ninety (90) days of receipt."
    assert p1.text_accepted == "Customer shall pay invoices within thirty (30) days of receipt."

    # Verify word-level surgical diff: only "ninety (90)" deleted and "thirty (30)" inserted!
    dels = [tc for tc in p1.tracked_changes if tc.change_type == "del"]
    ins = [tc for tc in p1.tracked_changes if tc.change_type == "ins"]
    assert "".join(d.text for d in dels) == "ninety (90)"
    assert "".join(i.text for i in ins) == "thirty (30)"

    # Verify strict OOXML rules: <w:delText> inside <w:del>, <w:t> inside <w:ins>, bold <w:b/> preserved,
    # comments.xml wired into [Content_Types].xml and word/_rels/document.xml.rels.
    with zipfile.ZipFile(out, "r") as zf:
        names = set(zf.namelist())
        assert "word/comments.xml" in names
        assert "word/numbering.xml" in names
        assert "comments.xml" in zf.read("word/_rels/document.xml.rels").decode("utf-8")
        assert "/word/comments.xml" in zf.read("[Content_Types].xml").decode("utf-8")

        doc_xml = etree.fromstring(zf.read("word/document.xml"))
        del_nodes = doc_xml.findall(f".//{W}del")
        assert len(del_nodes) >= 1
        for dn in del_nodes:
            assert dn.findall(f".//{W}delText"), "Expected <w:delText> inside <w:del>"
            assert not dn.findall(f".//{W}t"), "Must not emit <w:t> inside <w:del>"
            assert dn.findall(f".//{W}rPr/{W}b"), (
                "Bold formatting should be preserved on deleted run"
            )

    # Verify ONE unified comment bubble with divider
    assert len(parsed.comments) == 1
    assert "Aligning with our standard Net-30 payment window." in parsed.comments[0].text
    assert "--- INTERNAL (auto-removed before sending) ---" in parsed.comments[0].text
    assert "Past deals: SyntheticDeal" in parsed.comments[0].text

    # Verify Sanitizer strips internal footer cleanly while preserving customer text & re-attributing author
    stats = sanitize_docx(out, clean, agent_author="Rulebook AI", target_author="Legal Team")
    assert stats["internal_comments_removed"] == 1
    assert stats["internal_sections_stripped"] == 1
    assert stats["revisions_reattributed"] >= 2

    sanitized_doc = parse_docx(clean)
    assert len(sanitized_doc.comments) == 1
    assert sanitized_doc.comments[0].text == "Aligning with our standard Net-30 payment window."
    assert "--- INTERNAL" not in sanitized_doc.comments[0].text
    assert sanitized_doc.comments[0].author == "Legal Team"
    assert all(tc.author == "Legal Team" for tc in sanitized_doc.tracked_changes)


def test_internal_only_comment_deleted_cleanly_and_bogus_section_numbers_ignored(
    tmp_path: Path,
) -> None:
    src = tmp_path / "src_internal_only.docx"
    out = tmp_path / "out_internal_only.docx"
    clean = tmp_path / "clean_internal_only.docx"

    build_synthetic_docx(
        src,
        [
            {"text": "2. Payment Terms. Invoices are sent to 7700 Corporate Blvd, Suite 200."},
            {"text": "B. Customer must pay within 30 days."},
        ],
    )
    parsed_src = parse_docx(src)
    # 7700 and bare "B." should not become bogus section numbers
    assert parsed_src.paragraphs[0].section_number == "2"
    assert parsed_src.paragraphs[1].section_number == "2"

    edit = SurgicalEdit(
        paragraph_index=1,
        section="2",
        clause_id="payment_terms",
        disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        target_span="30 days",
        replacement_span="15 days",
        internal_comment="Why: Internal note only.",
        external_comment="",
    )
    apply_surgical_redlines(src, out, [edit], author="Rulebook AI")
    assert parse_docx(out).comments[0].is_internal is True

    stats = sanitize_docx(out, clean, agent_author="Rulebook AI", target_author="Legal Team")
    assert stats["internal_bubbles_deleted"] == 1
    sanitized = parse_docx(clean)
    assert len(sanitized.comments) == 0
    with zipfile.ZipFile(clean, "r") as zf:
        doc_xml = etree.fromstring(zf.read("word/document.xml"))
        assert not doc_xml.findall(f".//{W}commentRangeStart")
        assert not doc_xml.findall(f".//{W}commentReference")


def test_redlining_over_existing_counterparty_insertions_preserves_valid_ooxml(
    tmp_path: Path,
) -> None:
    src = tmp_path / "our_paper_marked.docx"
    out = tmp_path / "our_paper_response.docx"
    clean = tmp_path / "our_paper_clean.docx"

    build_synthetic_docx(
        src,
        [
            {"text": "1. Payment Terms. Customer shall pay invoices within thirty (30) days."},
        ],
    )
    # Inject native counterparty <w:del> and <w:ins> into paragraph 0:
    # Original: "... within thirty (30) days." -> Counterparty: "... within ninety (90) calendar days."
    with zipfile.ZipFile(src, "r") as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    p_el = doc_xml.find(f".//{W}body//{W}p")
    assert p_el is not None
    for child in list(p_el):
        p_el.remove(child)

    def _r(txt: str, deleted: bool = False) -> etree._Element:
        r = etree.Element(f"{W}r")
        t = etree.SubElement(r, f"{W}delText" if deleted else f"{W}t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = txt
        return r

    p_el.append(_r("1. Payment Terms. Customer shall pay invoices within "))
    del_cp = etree.SubElement(p_el, f"{W}del")
    del_cp.set(f"{W}id", "1")
    del_cp.set(f"{W}author", "Counterparty Counsel")
    del_cp.set(f"{W}date", "2026-12-01T00:00:00Z")
    del_cp.append(_r("thirty (30)", deleted=True))

    ins_cp = etree.SubElement(p_el, f"{W}ins")
    ins_cp.set(f"{W}id", "2")
    ins_cp.set(f"{W}author", "Counterparty Counsel")
    ins_cp.set(f"{W}date", "2026-12-01T00:00:00Z")
    ins_cp.append(_r("ninety (90) calendar"))
    p_el.append(_r(" days."))

    files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    with zipfile.ZipFile(src, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for n, data in files.items():
            zf.writestr(n, data)

    edit = SurgicalEdit(
        paragraph_index=0,
        section="1",
        clause_id="payment_terms",
        disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        target_span="within ninety (90) calendar",
        replacement_span="within forty-five (45) calendar",
        internal_comment="Why: Cap payment window at Net-45.",
        external_comment="We can meet halfway at Net-45.",
    )
    manifest = apply_surgical_redlines(
        src, out, [edit], author="Rulebook AI", paper_type="our_paper"
    )
    assert manifest.paper_type == "our_paper"
    assert len(manifest.records) == 1

    parsed = parse_docx(out)
    assert (
        parsed.paragraphs[0].text_accepted
        == "1. Payment Terms. Customer shall pay invoices within forty-five (45) calendar days."
    )
    # Verify NO nested <w:del> inside <w:ins>, and counterparty's " calendar" insertion remains attributed to Counterparty Counsel
    with zipfile.ZipFile(out, "r") as zf:
        out_xml = etree.fromstring(zf.read("word/document.xml"))
        assert not out_xml.findall(f".//{W}ins//{W}del")
        assert not out_xml.findall(f".//{W}del//{W}ins")
        cp_ins_texts = [
            "".join(t.text or "" for t in ins.findall(f".//{W}t"))
            for ins in out_xml.findall(f".//{W}ins")
            if ins.attrib.get(f"{W}author") == "Counterparty Counsel"
        ]
        assert any("calendar" in txt for txt in cp_ins_texts)

    sanitize_docx(out, clean, agent_author="Rulebook AI", target_author="Legal Team")
    sanitized = parse_docx(clean)
    assert sanitized.comments[0].text == "We can meet halfway at Net-45."
    assert any(tc.author == "Counterparty Counsel" for tc in sanitized.tracked_changes)
    assert any(tc.author == "Legal Team" for tc in sanitized.tracked_changes)


def test_clickable_precedent_hyperlink_in_comments_and_sanitizer_pruning(
    tmp_path: Path,
) -> None:
    from rulebook.ooxml.redliner import REL_NS, R

    src = tmp_path / "incoming.docx"
    out = tmp_path / "ai_v1.docx"
    clean = tmp_path / "customer_ready.docx"

    build_synthetic_docx(
        src,
        [
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )

    drive_url = "https://drive.google.com/file/d/synthetic_abc123/view"
    edit = SurgicalEdit(
        paragraph_index=0,
        section="2",
        clause_id="payment_terms",
        disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        target_span="ninety (90) days",
        replacement_span="thirty (30) days",
        internal_comment=(
            "Why: Standard payment window is Net-30.\n"
            f"Past deals: [SyntheticCorp]({drive_url}) (Payment Terms) - settled on Net-30."
        ),
        external_comment="Aligning with our standard Net-30 payment terms.",
    )
    apply_surgical_redlines(src, out, [edit], author="Rulebook AI")

    with zipfile.ZipFile(out, "r") as zf:
        names = set(zf.namelist())
        assert "word/_rels/comments.xml.rels" in names
        comments_xml = etree.fromstring(zf.read("word/comments.xml"))
        assert "r" in (comments_xml.nsmap or {})
        hyperlinks = comments_xml.findall(f".//{W}hyperlink")
        assert len(hyperlinks) == 1
        rid = hyperlinks[0].attrib.get(f"{R}id", "")
        assert rid
        hl_text = "".join(t.text or "" for t in hyperlinks[0].findall(f".//{W}t"))
        assert hl_text == "SyntheticCorp"

        rels_xml = etree.fromstring(zf.read("word/_rels/comments.xml.rels"))
        rel_targets = {
            el.attrib.get("Id"): el.attrib.get("Target")
            for el in rels_xml.findall(f"{{{REL_NS}}}Relationship")
        }
        assert rel_targets.get(rid) == drive_url

    stats = sanitize_docx(out, clean, agent_author="Rulebook AI", target_author="Legal Team")
    assert stats["internal_sections_stripped"] == 1
    assert stats["hyperlinks_pruned"] == 1

    with zipfile.ZipFile(clean, "r") as zf:
        assert "word/_rels/comments.xml.rels" not in zf.namelist()
        clean_comments = zf.read("word/comments.xml").decode("utf-8")
        assert drive_url not in clean_comments
        assert "Aligning with our standard Net-30 payment terms." in clean_comments


def test_normalize_span_boundaries_no_space_before_comma(tmp_path: Path) -> None:
    src = tmp_path / "incoming.docx"
    out = tmp_path / "redlined.docx"
    build_synthetic_docx(
        src,
        [
            {
                "text": "3.3 Payment Terms. Upon conforming invoice and satisfaction of Section 3.2, Client shall pay within Net 75."
            },
            {"text": "3.4 Setoff. Client may deduct disputed amounts at any time from fees owed."},
        ],
    )

    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="3.3",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="and satisfaction of Section 3.2, Client shall pay within Net 75.",
            replacement_span=", Client shall pay within Net 60.",
            external_comment="Removing acceptance condition.",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="3.4",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="disputed amounts",
            replacement_span="",
            external_comment="Narrowing setoff language.",
        ),
    ]
    apply_surgical_redlines(src, out, edits, author="Rulebook AI")
    parsed = parse_docx(out)
    assert (
        parsed.paragraphs[0].text_accepted
        == "3.3 Payment Terms. Upon conforming invoice, Client shall pay within Net 60."
    )
    assert " , " not in parsed.paragraphs[0].text_accepted
    assert (
        parsed.paragraphs[1].text_accepted
        == "3.4 Setoff. Client may deduct at any time from fees owed."
    )
    assert "  " not in parsed.paragraphs[1].text_accepted

    # Also verify direct boundary helper normalization inside replacement spans.
    _, _, cleaned = normalize_span_boundaries(
        "Pay upon invoice .", 9, 16, "conforming invoice , please"
    )
    assert cleaned == "conforming invoice, please"


def test_incomplete_review_injects_internal_warning_comment_stripped_by_sanitizer(
    tmp_path: Path,
) -> None:
    src = tmp_path / "incoming.docx"
    out = tmp_path / "AI_v1.docx"
    clean = tmp_path / "Customer_Ready.docx"
    build_synthetic_docx(
        src,
        [
            {
                "text": 'MASTER SERVICES AGREEMENT between VendorCo ("Licensor") and ClientCo ("Client").'
            },
            {"text": "2. Payment Terms. Client shall pay invoices within ninety (90) days."},
        ],
    )

    manifest = apply_surgical_redlines(
        src,
        out,
        [],
        author="Rulebook AI",
        review_status="incomplete",
        total_batches=4,
        completed_batches=2,
        failed_batches=[
            FailedBatchNote(
                clause_id="limitation_of_liability",
                clause_count=3,
                error_code="402",
                error_message="Provider credit/payment limit reached (HTTP 402)",
            ),
            FailedBatchNote(
                clause_id="indemnification",
                clause_count=2,
                error_code="402",
                error_message="Provider credit/payment limit reached (HTTP 402)",
            ),
        ],
    )
    assert manifest.review_status == "incomplete"
    assert len(manifest.failed_batches) == 2

    parsed_ai = parse_docx(out)
    ai_comment_texts = "\n".join(c.text for c in parsed_ai.comments)
    assert "WARNING: INCOMPLETE AI REVIEW" in ai_comment_texts
    assert "Only 2 of 4 clause group(s) were reviewed." in ai_comment_texts
    assert "Limitation Of Liability" in ai_comment_texts
    assert "Indemnification" in ai_comment_texts

    stats = sanitize_docx(out, clean, agent_author="Rulebook AI", target_author="Legal Team")
    assert stats["internal_bubbles_deleted"] == 1
    parsed_clean = parse_docx(clean)
    assert len(parsed_clean.comments) == 0


def test_parser_schedule_sections_and_table_isolation(tmp_path: Path) -> None:
    from tests.conftest import CONTENT_TYPES, DOC_RELS, NUMBERING_XML, PKG_RELS, W_NS

    src = tmp_path / "schedules_and_tables.docx"
    doc = etree.Element(f"{W}document", nsmap={"w": W_NS})
    body = etree.SubElement(doc, f"{W}body")

    def _add_p(parent: etree._Element, text: str, style: str | None = None) -> None:
        p = etree.SubElement(parent, f"{W}p")
        if style:
            p_pr = etree.SubElement(p, f"{W}pPr")
            ps = etree.SubElement(p_pr, f"{W}pStyle")
            ps.set(f"{W}val", style)
        r = etree.SubElement(p, f"{W}r")
        t = etree.SubElement(r, f"{W}t")
        t.text = text

    _add_p(body, "SECTION 3. FEES AND PAYMENT", style="Heading1")
    _add_p(body, "3.3 Payment Terms. Client shall pay within Net 60.")

    tbl = etree.SubElement(body, f"{W}tbl")
    tr = etree.SubElement(tbl, f"{W}tr")
    for cell_txt in ("36 Months", "15 minutes"):
        tc = etree.SubElement(tr, f"{W}tc")
        _add_p(tc, cell_txt)

    _add_p(body, "SCHEDULE 1 \u2014 COMMERCIAL ORDER SCHEDULE", style="Heading1")
    _add_p(body, "S1.1 Commercial Invoicing. Fees are invoiced annually.")
    _add_p(body, "SCHEDULE 2 \u2014 SERVICE LEVEL AGREEMENT", style="Heading1")
    _add_p(body, "S2.4 Enterprise Support. Standard response is 4 Business Hours.")
    _add_p(body, "36 months commitment applies to the Order Schedule.")

    with zipfile.ZipFile(src, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)
        zf.writestr("_rels/.rels", PKG_RELS)
        zf.writestr("word/_rels/document.xml.rels", DOC_RELS)
        zf.writestr("word/numbering.xml", NUMBERING_XML)
        zf.writestr(
            "word/document.xml",
            etree.tostring(doc, xml_declaration=True, encoding="UTF-8", standalone="yes"),
        )

    parsed = parse_docx(src)
    by_prefix = {p.text_original[:15]: p for p in parsed.paragraphs}
    assert by_prefix["36 Months"].section_number == "3.3"
    assert by_prefix["15 minutes"].section_number == "3.3"
    assert by_prefix["SCHEDULE 1 \u2014 CO"].section_number == "Schedule 1"
    assert by_prefix["S1.1 Commercial"].section_number == "S1.1"
    assert by_prefix["SCHEDULE 2 \u2014 SE"].section_number == "Schedule 2"
    assert by_prefix["S2.4 Enterprise"].section_number == "S2.4"
    assert by_prefix["36 months commi"].section_number == "S2.4"


def test_normalize_span_boundaries_word_boundary_spacing_guards(tmp_path: Path) -> None:
    # Exact S6.9 bug: replacing punctuation-prefixed span after "cure" with "and termination"
    s69 = (
        "S6.9 Execution Hierarchy. Any breach triggers Subscriber's cure, termination, "
        "refund, setoff, and indemnification rights under this Agreement."
    )
    target = ", termination, refund, setoff, and indemnification"
    start = s69.index(target)
    end = start + len(target)
    ns, ne, norm_repl = normalize_span_boundaries(s69, start, end, "and termination")
    assert f"{s69[:ns]}{norm_repl}{s69[ne:]}" == (
        "S6.9 Execution Hierarchy. Any breach triggers Subscriber's cure "
        "and termination rights under this Agreement."
    )

    # Full OOXML round-trip for S6.9 + symmetric trailing space guard
    src = tmp_path / "boundary_guards.docx"
    out = tmp_path / "boundary_guards_out.docx"
    build_synthetic_docx(
        src,
        [
            {"text": s69},
            {"text": "3.1 Payment. Customer shall pay within thirty (30) days."},
            {"text": "3.2 Remedies. Customer has cure, termination rights."},
        ],
    )
    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="S6.9",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span=target,
            replacement_span="and termination",
            external_comment="Narrowing schedule remedies.",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="3.1",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="thirty ",
            replacement_span="sixty",
            external_comment="Adjusting payment days.",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="3.2",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="cure, ",
            replacement_span="remedy,",
            external_comment="Clarifying remedy.",
        ),
    ]
    apply_surgical_redlines(src, out, edits, author="Rulebook AI")
    parsed = parse_docx(out)
    assert (
        parsed.paragraphs[0].text_accepted
        == "S6.9 Execution Hierarchy. Any breach triggers Subscriber's cure and termination rights under this Agreement."
    )
    assert (
        parsed.paragraphs[1].text_accepted
        == "3.1 Payment. Customer shall pay within sixty (30) days."
    )
    assert (
        parsed.paragraphs[2].text_accepted
        == "3.2 Remedies. Customer has remedy, termination rights."
    )

    # Trailing replacement colliding with adjacent word ("ninety (90)" -> "thirty (30)" before "days")
    txt_tight = "Pay within ninety (90)days."
    ts = txt_tight.index("ninety (90)")
    te = ts + len("ninety (90)")
    ns2, ne2, nr2 = normalize_span_boundaries(txt_tight, ts, te, "thirty (30)")
    assert f"{txt_tight[:ns2]}{nr2}{txt_tight[ne2:]}" == "Pay within thirty (30) days."

    # Negative/safe cases: intra-word edits, decimal section numbers, and tight parens stay intact
    intra = "non-transferrable rights"
    is_, ie = intra.index("rrable"), intra.index("rrable") + len("rrable")
    _, _, intra_r = normalize_span_boundaries(intra, is_, ie, "rable")
    assert intra_r == "rable"

    sec_txt = "See Section 4.4 below."
    ss, se = sec_txt.index("4."), sec_txt.index("4.") + 2
    _, _, sec_r = normalize_span_boundaries(sec_txt, ss, se, "5.")
    assert sec_r == "5."

    paren_txt = "Section 4(a) applies."
    ps, pe = paren_txt.index("4"), paren_txt.index("4") + 1
    _, _, paren_r = normalize_span_boundaries(paren_txt, ps, pe, "5")
    assert paren_r == "5"


def test_parser_preserves_parent_article_heading_across_subsections_and_schedules(
    tmp_path: Path,
) -> None:
    src = tmp_path / "parent_headings.docx"
    build_synthetic_docx(
        src,
        [
            {
                "text": "SECTION 4. TERM, RENEWAL, TERMINATION, AND TRANSITION ASSISTANCE",
                "style": "Heading1",
            },
            {
                "text": "4.5 Survival, Force Majeure, and Source Code Escrow. Provider shall deposit source code."
            },
            {"text": "SECTION 9. INDEMNIFICATION AND DEFENSE PROCEDURES", "style": "Heading1"},
            {
                "text": "9.4 Advancement of Defense Costs and No Contribution Offset. Provider shall reimburse defense fees."
            },
            {"text": "SECTION 10. LIMITATION OF LIABILITY", "style": "Heading1"},
            {
                "text": "10.4 Waiver of Provider Mitigation Defenses. Provider waives any mitigation defense."
            },
            {
                "text": "SCHEDULE 5 \u2014 OPERATIONAL RESILIENCE, BCDR, AND ESCROW GOVERNANCE",
                "style": "Heading1",
            },
            {
                "text": "S5.3 Quarterly Source Code Escrow Verification. Provider shall verify deposits."
            },
        ],
    )
    parsed = parse_docx(src)
    by_sec = {p.section_number: p for p in parsed.paragraphs}
    assert by_sec["4.5"].parent_heading == "TERM, RENEWAL, TERMINATION, AND TRANSITION ASSISTANCE"
    assert by_sec["9.4"].parent_heading == "INDEMNIFICATION AND DEFENSE PROCEDURES"
    assert by_sec["10.4"].parent_heading == "LIMITATION OF LIABILITY"
    assert (
        by_sec["S5.3"].parent_heading
        == "SCHEDULE 5 \u2014 OPERATIONAL RESILIENCE, BCDR, AND ESCROW GOVERNANCE"
    )


def test_redliner_normalizes_malformed_rels_namespace_and_styles_content_type(
    tmp_path: Path,
) -> None:
    src = tmp_path / "malformed_opc.docx"
    out = tmp_path / "repaired_redlined.docx"
    build_synthetic_docx(
        src,
        [
            {"text": "1. Payment Terms", "style": "Heading1"},
            {"text": "Customer shall pay within ninety (90) days of receipt."},
        ],
    )

    # Inject the malformed .rels namespace, bad styles ContentType, and omit <w:sectPr>.
    with zipfile.ZipFile(src, "r") as zin:
        files = {name: zin.read(name) for name in zin.namelist()}

    files["word/_rels/document.xml.rels"] = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<Relationships xmlns="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        b"</Relationships>"
    )
    files["[Content_Types].xml"] = (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        b'<Default Extension="xml" ContentType="application/xml"/>'
        b'<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        b'<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-package.styles+xml"/>'
        b"</Types>"
    )
    with zipfile.ZipFile(src, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for k, v in files.items():
            zout.writestr(k, v)

    edit = SurgicalEdit(
        paragraph_index=1,
        section="1",
        clause_id="payment_terms",
        disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        target_span="within ninety (90) days",
        replacement_span="within thirty (30) days",
        external_comment="Aligning with Net-30 standard.",
        risk_level="medium",
    )
    apply_surgical_redlines(src, out, [edit], author="Rulebook AI")

    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    ct_ns = "http://schemas.openxmlformats.org/package/2006/content-types"
    with zipfile.ZipFile(out, "r") as zf:
        rels_root = etree.fromstring(zf.read("word/_rels/document.xml.rels"))
        assert rels_root.tag == f"{{{rel_ns}}}Relationships"
        rel_children = list(rels_root)
        assert len(rel_children) == 2
        assert all(el.tag == f"{{{rel_ns}}}Relationship" for el in rel_children)
        ids = [el.attrib["Id"] for el in rel_children]
        assert ids == ["rId1", "rId2"]
        assert len(set(ids)) == 2
        by_target = {el.attrib["Target"]: el.attrib["Id"] for el in rel_children}
        assert by_target == {"styles.xml": "rId1", "comments.xml": "rId2"}

        ct_root = etree.fromstring(zf.read("[Content_Types].xml"))
        styles_ct = next(
            el.attrib["ContentType"]
            for el in ct_root.findall(f"{{{ct_ns}}}Override")
            if el.attrib.get("PartName") == "/word/styles.xml"
        )
        assert (
            styles_ct == "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"
        )

        doc_root = etree.fromstring(zf.read("word/document.xml"))
        body = doc_root.find(f"{W}body")
        assert body is not None
        assert body[-1].tag == f"{W}sectPr"

    parsed = parse_docx(out)
    assert (
        parsed.paragraphs[1].text_accepted
        == "Customer shall pay within thirty (30) days of receipt."
    )
    assert len(parsed.comments) == 1


def test_parse_docx_reads_comments_extended_threading_and_resolved_state(tmp_path: Path) -> None:
    from rulebook.corpus.trajectory import _format_paragraph_comments
    from rulebook.ooxml.parser import W14_NS, W15_NS, W_NS

    docx_path = tmp_path / "threaded_comments.docx"
    build_synthetic_docx(
        docx_path,
        [
            {"text": "9. Limitation of Liability. Cap is 1x 12-month fees."},
        ],
    )
    w14 = f"{{{W14_NS}}}"
    w15 = f"{{{W15_NS}}}"
    with zipfile.ZipFile(docx_path, "r") as zin:
        files = {name: zin.read(name) for name in zin.namelist()}

    # Anchor only the root comment (id=10) in document.xml; reply (id=11) links via paraIdParent.
    doc_xml = etree.fromstring(files["word/document.xml"])
    p_el = doc_xml.find(f".//{W}body/{W}p")
    assert p_el is not None
    etree.SubElement(p_el, f"{W}commentRangeStart", {f"{W}id": "10"})
    etree.SubElement(p_el, f"{W}commentRangeEnd", {f"{W}id": "10"})
    r_el = etree.SubElement(p_el, f"{W}r")
    etree.SubElement(r_el, f"{W}commentReference", {f"{W}id": "10"})
    files["word/document.xml"] = etree.tostring(doc_xml, xml_declaration=True, encoding="UTF-8")

    comments_xml = etree.Element(f"{W}comments", nsmap={"w": W_NS, "w14": W14_NS})
    c1 = etree.SubElement(
        comments_xml, f"{W}comment", {f"{W}id": "10", f"{W}author": "Buyer Counsel"}
    )
    c1p = etree.SubElement(c1, f"{W}p", {f"{w14}paraId": "11111111"})
    etree.SubElement(etree.SubElement(c1p, f"{W}r"), f"{W}t").text = "Please raise cap to 2x fees."

    c2 = etree.SubElement(
        comments_xml, f"{W}comment", {f"{W}id": "11", f"{W}author": "Alice Counsel"}
    )
    c2p = etree.SubElement(c2, f"{W}p", {f"{w14}paraId": "22222222"})
    etree.SubElement(
        etree.SubElement(c2p, f"{W}r"), f"{W}t"
    ).text = "2x super-cap applies to security only; general cap stays 1x."

    files["word/comments.xml"] = etree.tostring(
        comments_xml, xml_declaration=True, encoding="UTF-8"
    )

    comments_ex = etree.Element(f"{w15}commentsEx", nsmap={"w15": W15_NS})
    etree.SubElement(
        comments_ex, f"{w15}commentEx", {f"{w15}paraId": "11111111", f"{w15}done": "1"}
    )
    etree.SubElement(
        comments_ex,
        f"{w15}commentEx",
        {f"{w15}paraId": "22222222", f"{w15}paraIdParent": "11111111", f"{w15}done": "0"},
    )
    files["word/commentsExtended.xml"] = etree.tostring(
        comments_ex, xml_declaration=True, encoding="UTF-8"
    )

    with zipfile.ZipFile(docx_path, "w") as zout:
        for name, data in files.items():
            zout.writestr(name, data)

    parsed = parse_docx(docx_path)
    assert len(parsed.comments) == 2
    by_id = {c.id: c for c in parsed.comments}
    assert by_id["10"].resolved is True
    assert by_id["10"].parent_comment_id is None
    assert by_id["10"].paragraph_index == 0
    assert by_id["11"].resolved is False
    assert by_id["11"].parent_comment_id == "10"
    assert by_id["11"].paragraph_index == 0
    assert len(parsed.paragraphs[0].comments) == 2

    formatted = _format_paragraph_comments(parsed.paragraphs[0].comments)
    assert "Buyer Counsel: Please raise cap to 2x fees. [resolved]" in formatted
    assert (
        "Reply (Alice Counsel): 2x super-cap applies to security only; general cap stays 1x."
        in formatted
    )
