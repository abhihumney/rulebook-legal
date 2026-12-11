"""Tests for the 4-Gate Surgical Redlining Agent using MockLLMClient."""

from __future__ import annotations

import json
from pathlib import Path

from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition
from rulebook.ooxml.parser import parse_docx
from rulebook.playbook.store import load_playbook
from rulebook.review.redline_agent import review_document
from tests.conftest import build_synthetic_docx


def test_four_gate_redliner_respects_favorability_and_tightens_verbose_diffs(
    tmp_path: Path,
) -> None:
    incoming = tmp_path / "incoming.docx"
    redlined = tmp_path / "AI_v1.docx"

    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'This Agreement is entered into by Alpha Software ("Provider") and Client Co. ("Customer").'
            },
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within fifteen (15) days of invoice date."
            },
            {
                "text": "9. Limitation of Liability. Provider's aggregate liability under this Agreement shall be unlimited for all claims."
            },
        ],
    )

    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        # PartyRoleMap enrichment call
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        # Tighten-diff call when diff ratio exceeded 0.35
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "shall be unlimited for all claims",
                    "replacement_span": "shall not exceed twelve (12) months of fees paid",
                }
            )
        # Batched clause evaluations
        evals = []
        if "fifteen (15) days" in user_prompt:
            evals.append(
                {
                    "paragraph_index": 1,
                    "disposition": ClauseDisposition.FAVORABLE_TO_US.value,
                    "rationale": "Net-15 is faster than our Net-30 standard; favorable to Provider.",
                }
            )
        if "unlimited for all claims" in user_prompt:
            # Deliberately return an overly broad rewrite (> 0.35 diff_ratio) to trigger Gate 2 tighten pass.
            evals.append(
                {
                    "paragraph_index": 2,
                    "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                    "target_span": "Provider's aggregate liability under this Agreement shall be unlimited for all claims.",
                    "replacement_span": "In no event shall Vendor owe Customer anything beyond fees paid over the past year regardless of legal theory.",
                    "risk_level": "critical",
                    "internal_why": "Uncapped liability breaches our walk-away line; standard cap is 12 months of fees.",
                    "internal_precedent": "SyntheticDeal (Limitation of Liability) - capped aggregate liability at 12 months of fees.",
                    "external_rationale": "Capping liability at 12 months of fees aligns with market SaaS standards.",
                    "rationale": "Replace uncapped liability with 12-month fee cap.",
                }
            )
        return json.dumps({"evaluations": evals})

    mock_llm = MockLLMClient(handler=mock_handler)
    manifest = review_document(
        str(incoming),
        str(redlined),
        playbook,
        mock_llm,
        deal_value=50000,
        max_diff_ratio=0.35,
    )

    # Gate 1: Net-15 clause was favorable -> left untouched and logged
    assert len(manifest.untouched_favorable) == 1
    assert manifest.untouched_favorable[0].clause_id == "payment_terms"

    # Gate 2: Only Liability clause was redlined, and tighten pass ran
    assert len(manifest.records) == 1
    rec = manifest.records[0]
    assert rec.edit.clause_id == "limitation_of_liability"
    assert rec.edit.target_span == "shall be unlimited for all claims"

    parsed = parse_docx(redlined)
    # Payment paragraph untouched (0 tracked changes)
    assert len(parsed.paragraphs[1].tracked_changes) == 0
    assert "fifteen (15) days" in parsed.paragraphs[1].text_accepted
    # Liability paragraph surgically redlined with ONE unified bubble & plain-English notes
    assert "twelve (12) months of fees paid" in parsed.paragraphs[2].text_accepted
    assert len(parsed.comments) == 1
    ctext = parsed.comments[0].text
    assert "--- INTERNAL (auto-removed before sending) ---" in ctext
    assert "Why:" in ctext
    assert "Past deals:" in ctext
    assert "\u00a7" not in ctext
    assert "\u2014" not in ctext
    assert "limitation_of_liability" not in ctext


def test_semantic_triage_rescues_non_keyword_clauses_and_tracks_usage(
    tmp_path: Path,
) -> None:
    incoming = tmp_path / "non_keyword.docx"
    redlined = tmp_path / "non_keyword_AI_v1.docx"

    # Deliberately omit keyword triggers ("warrant", "security", "privacy", "breach", etc.)
    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'This Agreement is entered into by Alpha Software ("Provider") and Client Co. ("Customer").'
            },
            {
                "text": "6.3. Supplier agrees the Services do not and will not contain any restrictive devices, key locks, or disabling routines."
            },
        ],
    )
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if "legal contract triage router" in system_prompt:
            return json.dumps(
                {
                    "assignments": [
                        {
                            "paragraph_index": 1,
                            "clause_id": "limitation_of_liability",
                            "reason": "Disabling routine / software risk commitment.",
                        }
                    ]
                }
            )
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "do not and will not contain",
                    "replacement_span": "use commercially reasonable scanning to prevent",
                }
            )
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "Supplier agrees the Services do not and will not contain any restrictive devices",
                        "replacement_span": "Supplier agrees the Services use commercially reasonable scanning to prevent any restrictive devices",
                        "risk_level": "medium",
                        "internal_why": "Absolute no-disabling-routine representation should be commercially reasonable.",
                        "internal_precedent": "SyntheticDeal - qualified malware warranty with commercial scanning.",
                        "external_rationale": "Adding standard commercially reasonable screening language.",
                    }
                ]
            }
        )

    mock_llm = MockLLMClient(handler=mock_handler)
    manifest = review_document(
        str(incoming),
        str(redlined),
        playbook,
        mock_llm,
        semantic_triage=True,
    )

    assert manifest.paper_type == "customer_paper"
    assert manifest.triage_matched_count == 1
    assert len(manifest.records) == 1
    assert manifest.usage.calls >= 3
    assert manifest.usage.prompt_tokens > 0
    assert manifest.usage.completion_tokens > 0
    assert (
        manifest.usage.total_tokens
        == manifest.usage.prompt_tokens + manifest.usage.completion_tokens
    )
    assert "commercially reasonable scanning" in parse_docx(redlined).paragraphs[1].text_accepted


def test_our_paper_counterparty_markup_review_and_benchmark(tmp_path: Path) -> None:
    import zipfile

    from lxml import etree

    from rulebook.ooxml.parser import W
    from rulebook.review.benchmark import benchmark_against_ground_truth

    incoming = tmp_path / "our_template_redlined_by_cp.docx"
    ai_out = tmp_path / "our_template_AI_v1.docx"
    gt_doc = tmp_path / "our_template_lawyer_gt.docx"

    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'This Agreement is between Alpha Software ("Provider") and Client Co. ("Customer").'
            },
            {"text": "2. Payment Terms. Customer shall pay invoices within thirty (30) days."},
            {
                "text": "5. Confidentiality. Each party shall protect Confidential Information with reasonable care."
            },
        ],
    )
    # Turn paragraph 1 into a counterparty redline: 30 days -> 90 days
    with zipfile.ZipFile(incoming, "r") as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    p1 = doc_xml.findall(f".//{W}body//{W}p")[1]
    for child in list(p1):
        p1.remove(child)

    def _run(txt: str, deleted: bool = False) -> etree._Element:
        r = etree.Element(f"{W}r")
        t = etree.SubElement(r, f"{W}delText" if deleted else f"{W}t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = txt
        return r

    p1.append(_run("2. Payment Terms. Customer shall pay invoices within "))
    d_el = etree.SubElement(p1, f"{W}del")
    d_el.set(f"{W}id", "1")
    d_el.set(f"{W}author", "Counterparty Counsel")
    d_el.set(f"{W}date", "2026-12-01T00:00:00Z")
    d_el.append(_run("thirty (30)", deleted=True))
    i_el = etree.SubElement(p1, f"{W}ins")
    i_el.set(f"{W}id", "2")
    i_el.set(f"{W}author", "Counterparty Counsel")
    i_el.set(f"{W}date", "2026-12-01T00:00:00Z")
    i_el.append(_run("ninety (90)"))
    p1.append(_run(" days."))

    files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    with zipfile.ZipFile(incoming, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for n, data in files.items():
            zf.writestr(n, data)

    # Lawyer ground truth reverted ninety (90) back to thirty (30)
    build_synthetic_docx(
        gt_doc,
        [
            {
                "text": 'This Agreement is between Alpha Software ("Provider") and Client Co. ("Customer").'
            },
            {"text": "2. Payment Terms. Customer shall pay invoices within thirty (30) days."},
            {
                "text": "5. Confidentiality. Each party shall protect Confidential Information with reasonable care."
            },
        ],
    )

    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "ninety (90)",
                    "replacement_span": "thirty (30)",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        # Ensure untouched paragraph 2 (Confidentiality) was never sent for evaluation
        assert "Confidential Information" not in user_prompt
        assert "our_template_text" in user_prompt
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "Customer shall pay invoices within ninety (90) days.",
                        "replacement_span": "Customer shall pay invoices within thirty (30) days.",
                        "risk_level": "high",
                        "internal_why": "Counterparty extended Net-30 to Net-90; restore standard Net-30.",
                        "internal_precedent": "SyntheticDeal - held Net-30 payment window.",
                        "external_rationale": "Our standard terms require Net-30 payment.",
                    }
                ]
            }
        )

    mock_llm = MockLLMClient(handler=mock_handler)
    manifest = review_document(str(incoming), str(ai_out), playbook, mock_llm, paper_type="auto")
    assert manifest.paper_type == "our_paper"
    assert len(manifest.records) == 1
    assert "thirty (30)" in parse_docx(ai_out).paragraphs[1].text_accepted

    bench = benchmark_against_ground_truth(incoming, ai_out, manifest, gt_doc, paper_type="auto")
    assert bench["paper_type"] == "our_paper"
    assert bench["counterparty_marked_paragraphs"] == 1
    assert bench["ground_truth_edited_paragraphs"] == 1
    assert bench["paragraph_recall"] == 1.0
    assert bench["topic_recall"] == 1.0


def test_paragraph_level_diff_ratio_does_not_overtrigger_tighten_on_narrow_span(
    tmp_path: Path,
) -> None:
    incoming = tmp_path / "payment.docx"
    redlined = tmp_path / "payment_AI_v1.docx"

    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'This Agreement is entered into by Alpha Software ("Provider") and Client Co. ("Customer").'
            },
            {
                "text": "1.1 Payment Schedule. Customer shall pay all undisputed invoices in full within ninety (90) days of invoice date in US Dollars, without deduction or setoff."
            },
        ],
    )
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )
    tighten_calls = 0

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal tighten_calls
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if "Compress a legal redline" in system_prompt:
            tighten_calls += 1
            return json.dumps(
                {
                    "target_span": "ninety (90)",
                    "replacement_span": "thirty (30)",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "ninety (90)",
                        "replacement_span": "thirty (30)",
                        "risk_level": "medium",
                        "internal_why": "Net 90 exceeds our standard Net 30 payment window.",
                        "internal_precedent": "SyntheticDeal - held Net 30.",
                        "external_rationale": "Our standard payment term is Net 30.",
                    }
                ]
            }
        )

    mock_llm = MockLLMClient(handler=mock_handler)
    manifest = review_document(
        str(incoming),
        str(redlined),
        playbook,
        mock_llm,
        max_diff_ratio=0.35,
    )

    assert tighten_calls == 0
    assert len(manifest.records) == 1
    assert 0 < manifest.records[0].edit.diff_ratio < 0.25
    assert "thirty (30) days" in parse_docx(redlined).paragraphs[1].text_accepted


def test_accept_all_readability_qa_fixes_contradictory_fragments_and_headings(
    tmp_path: Path,
) -> None:
    incoming = tmp_path / "acme_like.docx"
    redlined = tmp_path / "acme_like_AI_v1.docx"

    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'This Agreement is entered into by VendorCo, Inc. ("Provider") and Acme Logistics Corp. ("Customer").'
            },
            {
                "text": "2.1 Unlimited Liability. Provider's aggregate liability arising out of or relating to this Agreement shall be unlimited for all claims, including indirect and consequential damages."
            },
            {
                "text": "6.1 Termination for Convenience. Customer may terminate this Agreement for convenience at any time upon ten (10) days prior written notice and receive a full pro-rata refund of all prepaid annual fees."
            },
        ],
    )
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )
    qa_saw_buggy_text = False

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal qa_saw_buggy_text
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if "Compress a legal redline" in system_prompt:
            return json.dumps({"target_span": "", "replacement_span": ""})
        if "Accept-All readability review" in system_prompt:
            if (
                "may not terminate this Agreement for convenience at any time upon ten (10) days prior written notice, and all prepaid annual fees are non-refundable"
                in user_prompt
                and "2.1 Unlimited Liability. Neither Party shall be liable" in user_prompt
            ):
                qa_saw_buggy_text = True
            return json.dumps(
                {
                    "revisions": [
                        {
                            "paragraph_index": 1,
                            "target_span": "2.1 Unlimited Liability. Provider's aggregate liability arising out of or relating to this Agreement shall be unlimited for all claims, including indirect and consequential damages.",
                            "replacement_span": "2.1 Limitation of Liability. Neither Party shall be liable for any indirect or consequential damages, and each Party's aggregate liability for direct damages arising out of or relating to this Agreement shall not exceed two times (2x) the fees paid or payable by Customer in the twelve (12) months preceding the claim.",
                            "fix_reason": "Align paragraph title with capped liability.",
                        },
                        {
                            "paragraph_index": 2,
                            "target_span": "6.1 Termination for Convenience. Customer may terminate this Agreement for convenience at any time upon ten (10) days prior written notice and receive a full pro-rata refund of all prepaid annual fees.",
                            "replacement_span": "6.1 No Termination for Convenience. Customer may not terminate this Agreement for convenience during the Subscription Term, and all prepaid annual fees are non-refundable.",
                            "fix_reason": "Remove contradictory 10-day notice period and update lead-in heading.",
                        },
                    ]
                }
            )
        if "2.1 Unlimited Liability" in user_prompt and "limitation_of_liability" in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.WALK_AWAY_ESCALATION.value,
                            "target_span": "Provider's aggregate liability arising out of or relating to this Agreement shall be unlimited for all claims, including indirect and consequential damages.",
                            "replacement_span": "Neither Party shall be liable for any indirect or consequential damages, and each Party's aggregate liability for direct damages arising out of or relating to this Agreement shall not exceed two times (2x) the fees paid or payable by Customer in the twelve (12) months preceding the claim.",
                            "risk_level": "critical",
                            "internal_why": "Cap direct damages at 2x 12-month fees and exclude consequential damages.",
                            "internal_precedent": "Meridian Global (Limitation of Liability) - held 2x fee cap.",
                            "external_rationale": "Capping liability at 2x 12-month fees aligns with market SaaS terms.",
                        }
                    ]
                }
            )
        if "6.1 Termination for Convenience" in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 2,
                            "disposition": ClauseDisposition.WALK_AWAY_ESCALATION.value,
                            "target_span": "may terminate this Agreement for convenience at any time upon ten (10) days prior written notice and receive a full pro-rata refund of all prepaid annual fees",
                            "replacement_span": "may not terminate this Agreement for convenience at any time upon ten (10) days prior written notice, and all prepaid annual fees are non-refundable",
                            "risk_level": "critical",
                            "internal_why": "No convenience termination during committed subscription term.",
                            "internal_precedent": "Cobalt Energy (Term and Termination) - held firm against convenience termination.",
                            "external_rationale": "Pricing reflects a committed term without convenience termination or refunds.",
                        }
                    ]
                }
            )
        return json.dumps({"evaluations": []})

    mock_llm = MockLLMClient(handler=mock_handler)
    manifest = review_document(
        str(incoming),
        str(redlined),
        playbook,
        mock_llm,
        max_diff_ratio=0.35,
    )

    assert qa_saw_buggy_text
    assert len(manifest.records) == 2

    parsed = parse_docx(redlined)
    liab_accepted = parsed.paragraphs[1].text_accepted
    term_accepted = parsed.paragraphs[2].text_accepted

    assert liab_accepted.startswith("2.1 Limitation of Liability. Neither Party shall be liable")
    assert "Unlimited Liability." not in liab_accepted

    assert (
        term_accepted
        == "6.1 No Termination for Convenience. Customer may not terminate this Agreement for convenience during the Subscription Term, and all prepaid annual fees are non-refundable."
    )
    assert (
        "may not terminate this Agreement for convenience at any time upon ten (10) days"
        not in term_accepted
    )


def test_heading_weighted_and_word_boundary_topic_routing() -> None:
    from rulebook.corpus.trajectory import classify_clause_topic, classify_clause_topics

    c_10_3 = (
        "10.3 Broad Super-Caps and Unlimited Carve-Outs. Notwithstanding anything to the contrary in Section 10.1 "
        "or Section 10.2, nothing in this Agreement shall cap, exclude, or limit Supplier's liability arising out of "
        "Confidentiality, Data Privacy, Security Incidents, or Personal Data breaches."
    )
    assert classify_clause_topic(c_10_3) == "limitation_of_liability"

    c_10_5 = (
        "10.5 Characterization of Recoverable Direct Damages. The Parties agree that forensic investigation, "
        "breach notification, and Security Incident mitigation expenses constitute recoverable direct damages."
    )
    assert classify_clause_topic(c_10_5) == "limitation_of_liability"

    c_5_5 = (
        "5.5 Prohibition on Usage Data Monetization and Benchmarking. Supplier shall not collect or aggregate "
        "Usage Data or terminate tenant logs before expiration of the Term except per Section 11.7."
    )
    assert classify_clause_topic(c_5_5) == "ip_ownership"

    c_8_2 = (
        "8.2 Performance, Highest Professional Standards, and Fitness Warranty. Supplier represents that the "
        "Software and Intellectual Property Rights licensed hereunder are fit for particular purpose."
    )
    assert classify_clause_topic(c_8_2) == "warranties"

    c_8_3 = (
        "8.3 Malicious Code, Restrictive Devices, and Time of the Essence. Supplier warrants the Services do "
        "not contain disabling routines affecting Customer Data or security controls."
    )
    assert classify_clause_topic(c_8_3) == "warranties"

    c_3_5 = (
        "3.5 Renewal Price Protection. For any mutually agreed renewal Subscription Term, Supplier guarantees "
        "Fees remain fixed with zero percent price increase."
    )
    assert classify_clause_topic(c_3_5) == "payment_terms"

    c_7_3 = (
        "7.3 AI Output Accuracy, Ownership, and Regulatory Compliance. All AI Outputs comply with the EU AI Act "
        "and NIST AI Risk Management Framework. Supplier shall indemnify Customer for any third-party copyright, "
        "privacy, or intellectual property infringement claim arising from Supplier's AI models or AI Outputs."
    )
    assert classify_clause_topics(c_7_3) == ["ai_data_usage", "indemnification"]

    # Word-boundary protection: "has issued" must NOT match "as is"
    notice_para = "The regulator has issued updated operational guidance regarding this schedule."
    assert classify_clause_topic(notice_para, heading="") != "warranties"

    # Sticky parent heading alone must NOT trigger secondary rule (secondary requires >= 2 body hits)
    sub_para = (
        "Each party shall promptly deliver routine scheduling reports each quarter without delay."
    )
    assert classify_clause_topics(sub_para, heading="Indemnification and Liability") == [
        "indemnification"
    ]


def test_heading_only_edit_blocked_retried_and_walk_away_preserved(tmp_path: Path) -> None:
    from rulebook.review.redline_agent import _is_heading_only_edit

    p_indem = "9.1 Broad Supplier General Indemnification. Supplier shall indemnify Customer for any breach of this Agreement."
    assert _is_heading_only_edit(
        p_indem,
        "9.1 Broad Supplier General Indemnification.",
        "9.1 Supplier General Indemnification.",
    )
    # 1-word anchor bleed into body must still be caught as heading-only
    assert _is_heading_only_edit(
        p_indem,
        "9.1 Broad Supplier General Indemnification. Supplier",
        "9.1 Supplier General Indemnification. Supplier",
    )
    # Unnumbered (<w:numPr>) inline lead-in heading
    assert _is_heading_only_edit(
        "Unlimited Liability. Supplier shall remain unlimited for all direct and indirect claims.",
        "Unlimited Liability.",
        "Limitation of Liability.",
    )
    # Short metadata line without long operative body must NOT be rejected
    assert not _is_heading_only_edit(
        "Agreement Reference: MGH-01 | Governing Law: State of Illinois",
        "State of Illinois",
        "State of Delaware",
    )

    incoming = tmp_path / "heading_only.docx"
    redlined = tmp_path / "heading_only_AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between Alpha ("Provider") and Client ("Customer").'},
            {
                "text": "9.1 Broad Supplier General Indemnification. Supplier shall indemnify Customer for any breach of this Agreement or Customer's own use of the Services."
            },
            {
                "text": "10.3 Broad Super-Caps. Notwithstanding Section 10.2, Supplier's aggregate liability shall be unlimited for all security or confidentiality claims."
            },
        ],
    )
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )
    # Ensure indemnification and limitation_of_liability exist
    retried_body = False

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal retried_body
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS",
                    "our_role": "vendor",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        if "Redline operative clause body" in system_prompt:
            retried_body = True
            if "9.1 Broad Supplier General Indemnification" in user_prompt:
                return json.dumps(
                    {
                        "target_span": "9.1 Broad Supplier General Indemnification. Supplier shall indemnify Customer for any breach of this Agreement or Customer's own use of the Services.",
                        "replacement_span": "9.1 Supplier IP Indemnification. Supplier shall indemnify Customer solely for third-party IP infringement claims.",
                    }
                )
            # Simulate failed retry still changing only heading on 10.3 walk-away -> becomes comment-only escalation
            return json.dumps(
                {
                    "target_span": "10.3 Broad Super-Caps.",
                    "replacement_span": "10.3 Liability Super-Caps.",
                }
            )
        if '"clause_id": "indemnification"' in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "9.1 Broad Supplier General Indemnification.",
                            "replacement_span": "9.1 Supplier General Indemnification.",
                            "risk_level": "high",
                            "internal_why": "Must narrow indemnity to third-party IP claims.",
                            "external_rationale": "Narrowing indemnity scope.",
                        }
                    ]
                }
            )
        if '"clause_id": "limitation_of_liability"' in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 2,
                            "disposition": ClauseDisposition.WALK_AWAY_ESCALATION.value,
                            "target_span": "10.3 Broad Super-Caps.",
                            "replacement_span": "10.3 Limited Super-Caps.",
                            "risk_level": "critical",
                            "internal_why": "Unlimited liability super-cap is a walk-away issue.",
                            "external_rationale": "We cannot accept unlimited liability.",
                        }
                    ]
                }
            )
        return json.dumps({"evaluations": []})

    manifest = review_document(
        str(incoming), str(redlined), playbook, MockLLMClient(handler=mock_handler)
    )
    assert retried_body
    assert len(manifest.records) == 2

    rec_indem = next(r for r in manifest.records if r.edit.paragraph_index == 1)
    assert "third-party IP infringement claims" in rec_indem.edit.replacement_span

    rec_liab = next(r for r in manifest.records if r.edit.paragraph_index == 2)
    assert rec_liab.edit.target_span == ""  # Preserved as comment-only walk-away escalation
    assert "comment-only" in rec_liab.edit.internal_comment


def test_adjacent_table_excerpt_and_foreign_email_warning(tmp_path: Path) -> None:
    import zipfile

    from lxml import etree

    from rulebook.ooxml.parser import W

    incoming = tmp_path / "sla_table.docx"
    redlined = tmp_path / "sla_table_AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'Between Vanguard Cloud Systems, Inc. ("Supplier") and Meridian Corp. ("Customer").'
            },
            {
                "text": "15.3 Notices. Legal notices shall be sent to legal@vanguardcloud.example for Supplier."
            },
            {
                "text": "A.4 Support Tiers. Supplier shall provide 24x7 live support adhering strictly to the resolution table below."
            },
            {"text": ""},
        ],
    )
    # Append an OOXML table immediately after paragraph 3 (after blank spacer)
    with zipfile.ZipFile(incoming, "r") as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    body = doc_xml.find(f"{W}body")
    tbl = etree.Element(f"{W}tbl")
    for row_vals in [("Severity", "Target Response"), ("Priority 1", "15 minutes")]:
        tr = etree.SubElement(tbl, f"{W}tr")
        for cell_txt in row_vals:
            tc = etree.SubElement(tr, f"{W}tc")
            p = etree.SubElement(tc, f"{W}p")
            r = etree.SubElement(p, f"{W}r")
            t = etree.SubElement(r, f"{W}t")
            t.text = cell_txt
    body.append(tbl)
    files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    with zipfile.ZipFile(incoming, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for n, data in files.items():
            zf.writestr(n, data)

    from rulebook.models import Playbook, PlaybookRule

    pb = Playbook(
        name="Test SLA & Law Playbook",
        our_role="vendor",
        rules=[
            PlaybookRule(
                clause_id="governing_law",
                title="Governing Law & Notices",
                preferred_position="Notices routed to Vendor Legal.",
            ),
            PlaybookRule(
                clause_id="sla_support",
                title="SLA & Support",
                preferred_position="4 Business Hours standard support.",
            ),
        ],
    )
    saw_table_excerpt = False

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal saw_table_excerpt
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Supplier"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS",
                    "our_role": "vendor",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        if "adjacent_table_excerpt" in user_prompt and "Priority 1 | 15 minutes" in user_prompt:
            saw_table_excerpt = True
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 2,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "adhering strictly to the resolution table below.",
                            "replacement_span": "subject to 4 Business Hours initial response (superseding conflicting response targets in the table below).",
                            "risk_level": "high",
                            "internal_why": "Table requires 15-min P1 response; prose supersedes with 4 Business Hours.",
                            "external_rationale": "Updating response SLA.",
                        }
                    ]
                }
            )
        if "15.3 Notices" in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "legal@vanguardcloud.example for Supplier.",
                            "replacement_span": "legal@vanguardcloud.example with copy to legal@wrongthirdparty.example for Supplier.",
                            "risk_level": "low",
                            "internal_why": "Copy Vendor legal.",
                            "external_rationale": "",
                        }
                    ]
                }
            )
        return json.dumps({"evaluations": []})

    manifest = review_document(
        str(incoming), str(redlined), pb, MockLLMClient(handler=mock_handler), max_diff_ratio=0.9
    )
    assert saw_table_excerpt
    notice_rec = next(r for r in manifest.records if r.edit.paragraph_index == 1)
    assert "legal@wrongthirdparty.example" in notice_rec.edit.internal_comment
    assert "Warning:" in notice_rec.edit.internal_comment


def test_multi_rule_overlapping_reconciliation_and_favorable_dedup(tmp_path: Path) -> None:
    from rulebook.models import Playbook, PlaybookRule

    incoming = tmp_path / "multi_rule.docx"
    redlined = tmp_path / "multi_rule_AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between Vanguard ("Supplier") and Meridian ("Customer").'},
            {
                "text": (
                    "7.3 AI Output Accuracy, Ownership, and Regulatory Compliance. All AI Outputs belong to Customer. "
                    "Supplier shall indemnify Customer without limitation of liability for any third-party intellectual "
                    "property claim arising from Supplier's AI models or AI Outputs."
                )
            },
        ],
    )
    pb = Playbook(
        name="Multi-Rule Playbook",
        our_role="vendor",
        rules=[
            PlaybookRule(
                clause_id="ai_data_usage",
                title="AI Governance",
                preferred_position="AI terms subject to standard terms.",
            ),
            PlaybookRule(
                clause_id="indemnification",
                title="Indemnification",
                preferred_position="Indemnity is subject to overall liability cap.",
            ),
        ],
    )
    reconciled_called = False

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal reconciled_called
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Supplier"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS",
                    "our_role": "vendor",
                }
            )
        if "Synthesize overlapping legal redlines" in system_prompt:
            reconciled_called = True
            return json.dumps(
                {
                    "target_span": "Supplier shall indemnify Customer without limitation of liability for any third-party intellectual property claim",
                    "replacement_span": "Subject to Article 10, Supplier shall indemnify Customer for any third-party copyright infringement claim",
                    "external_rationale": "Aligned AI IP indemnity with overall Agreement liability cap.",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        if '"clause_id": "ai_data_usage"' in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "without limitation of liability for any third-party intellectual property claim",
                            "replacement_span": "for third-party claims arising from Supplier's generative AI models",
                            "risk_level": "medium",
                            "internal_why": "Scope AI indemnity.",
                            "external_rationale": "Scope AI indemnity.",
                        }
                    ]
                }
            )
        if '"clause_id": "indemnification"' in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.WALK_AWAY_ESCALATION.value,
                            "target_span": "Supplier shall indemnify Customer without limitation of liability",
                            "replacement_span": "Subject to the liability cap in Article 10, Supplier shall indemnify Customer",
                            "risk_level": "critical",
                            "internal_why": "Remove uncapped indemnity exception.",
                            "external_rationale": "Subject indemnity to Article 10.",
                        }
                    ]
                }
            )
        return json.dumps({"evaluations": []})

    manifest = review_document(
        str(incoming), str(redlined), pb, MockLLMClient(handler=mock_handler), max_diff_ratio=0.9
    )
    assert reconciled_called
    assert len(manifest.records) == 1
    rec = manifest.records[0]
    assert "Subject to Article 10" in rec.edit.replacement_span
    assert "Scope AI indemnity." in rec.edit.internal_comment
    assert len(manifest.untouched_favorable) == 0


def test_openrouter_payload_includes_explicit_max_tokens(monkeypatch) -> None:
    import httpx

    from rulebook.config import RulebookSettings
    from rulebook.llm.client import HTTPXLLMClient

    captured: dict[str, object] = {}

    class _DummyResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            }

    class _DummyClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, *, headers=None, json=None):
            captured["url"] = url
            captured["json"] = json
            return _DummyResp()

    monkeypatch.setattr(httpx, "Client", _DummyClient)
    cfg = RulebookSettings(
        _env_file=None,
        provider="openrouter",
        model="google/gemini-4-hydrogen",
        openrouter_api_key="or-test-key",
    )
    client = HTTPXLLMClient(cfg)
    out = client.complete_text("sys", "usr")
    assert out == "ok"
    assert isinstance(captured.get("json"), dict)
    assert captured["json"]["max_tokens"] == 8192


def test_partial_batch_402_marks_manifest_incomplete_and_aborts_remaining(
    tmp_path: Path,
) -> None:
    import httpx
    import pytest

    incoming = tmp_path / "incoming.docx"
    redlined = tmp_path / "AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'MASTER SERVICES AGREEMENT between VendorCo ("Provider") and ClientCo ("Customer").'
            },
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within ninety (90) days."
            },
            {
                "text": "9. Limitation of Liability. Provider liability under this Agreement shall be unlimited for all claims."
            },
            {
                "text": "10. Indemnification. Provider shall indemnify Customer without any liability cap or notice requirement."
            },
        ],
    )
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )
    batch_calls = 0

    def handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal batch_calls
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if '"clause_text"' in user_prompt:
            batch_calls += 1
            if batch_calls >= 2:
                req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
                resp = httpx.Response(
                    402,
                    request=req,
                    json={"error": {"message": "Insufficient credits"}},
                )
                raise httpx.HTTPStatusError("402 Payment Required", request=req, response=resp)
            if "ninety (90) days" in user_prompt:
                return json.dumps(
                    {
                        "evaluations": [
                            {
                                "paragraph_index": 1,
                                "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                                "target_span": "ninety (90) days",
                                "replacement_span": "thirty (30) days",
                                "risk_level": "high",
                                "internal_why": "Standard Net-30 terms.",
                                "external_rationale": "Standard Net-30 terms.",
                            }
                        ]
                    }
                )
            return json.dumps({"evaluations": []})
        return json.dumps({"revisions": []})

    with pytest.warns(UserWarning, match="Skipping batch"):
        manifest = review_document(
            incoming,
            redlined,
            playbook,
            MockLLMClient(handler=handler),
            readability_qa=False,
        )

    assert manifest.review_status == "incomplete"
    assert manifest.total_batches >= 2
    assert manifest.completed_batches == 1
    assert len(manifest.failed_batches) == manifest.total_batches - 1
    assert any(fb.error_code == "402" for fb in manifest.failed_batches)
    assert any("Insufficient credits" in fb.error_message for fb in manifest.failed_batches)
    assert redlined.exists()


def test_all_batches_fail_raises_runtime_error(tmp_path: Path) -> None:
    import httpx
    import pytest

    incoming = tmp_path / "incoming.docx"
    redlined = tmp_path / "AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'MASTER SERVICES AGREEMENT between VendorCo ("Provider") and ClientCo ("Customer").'
            },
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within ninety (90) days."
            },
        ],
    )
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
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
        req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        resp = httpx.Response(
            402,
            request=req,
            json={"error": {"message": "Insufficient credits"}},
        )
        raise httpx.HTTPStatusError("402 Payment Required", request=req, response=resp)

    with (
        pytest.warns(UserWarning, match="Skipping batch"),
        pytest.raises(RuntimeError, match="0 of .* clause groups completed"),
    ):
        review_document(
            incoming,
            redlined,
            playbook,
            MockLLMClient(handler=handler),
            readability_qa=False,
        )


def test_insurance_topic_routing_and_playbook_loads_cleanly() -> None:
    from rulebook.corpus.trajectory import classify_clause_topics

    clause = (
        "12.1 Mandatory Insurance Policies and Minimum Coverage Limits. "
        "Licensor shall maintain Commercial General Liability of $5,000,000 and "
        "Cyber Network Security Liability of $25,000,000 with Additional Insured status."
    )
    topics = classify_clause_topics(clause, "Mandatory Insurance Policies")
    assert "insurance" in topics

    pb_path = Path(__file__).resolve().parents[1] / "runs" / "playbook_mined.yaml"
    if pb_path.exists():
        pb = load_playbook(pb_path)
        by_id = {r.clause_id: r for r in pb.rules}
        assert "insurance" in by_id
        assert "Additional Insured" in by_id["insurance"].preferred_position
        assert "45-day" in " ".join(by_id["payment_terms"].walk_away_red_lines)
        assert "sole control of defense" in by_id["indemnification"].preferred_position
        assert "sole and exclusive monetary remedy" in by_id["sla_support"].preferred_position
        assert "archival backup" in " ".join(by_id["confidentiality"].walk_away_red_lines)


def test_cross_section_contradiction_pass_resolves_conflicts(tmp_path: Path) -> None:
    from rulebook.models import PartyRoleMap, SurgicalEdit
    from rulebook.review.redline_agent import _resolve_cross_section_contradictions

    doc_path = tmp_path / "contract.docx"
    build_synthetic_docx(
        doc_path,
        [
            {
                "text": "2.7 Strict Prohibition on Unilateral Platform Suspension. Licensor may suspend access upon 15 days notice for overdue fees."
            },
            {
                "text": "11.4 Security Audits. Licensor shall remediate Critical findings within 24 hours and High findings within 72 hours."
            },
            {
                "text": "S3.2 Vulnerability SLAs. Licensor uses commercially reasonable efforts to remediate Critical flaws within 72 hours and High flaws within 15 days."
            },
        ],
    )
    doc = parse_docx(doc_path)
    para_texts = {p.index: p.text_original for p in doc.paragraphs}

    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="2.7",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Licensor may suspend access upon 15 days notice for overdue fees.",
            replacement_span="Licensor may suspend access upon 15 days' prior written notice for overdue undisputed fees.",
            internal_comment="Why: Restore suspension right.",
            risk_level="critical",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="11.4",
            clause_id="data_privacy_security",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="11.4 Security Audits.",
            replacement_span="11.4 Security Assessments.",
            internal_comment="Why: Softened audit language.",
            risk_level="high",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="S3.2",
            clause_id="data_privacy_security",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Licensor uses commercially reasonable efforts to remediate Critical flaws within 72 hours and High flaws within 15 days.",
            replacement_span="Licensor uses commercially reasonable efforts to remediate Critical flaws within 72 hours and High flaws within 15 days.",
            internal_comment="Why: Relaxed patching windows.",
            risk_level="medium",
        ),
    ]

    def handler(system_prompt: str, user_prompt: str) -> str:
        assert "cross-document consistency audit" in system_prompt
        return json.dumps(
            {
                "revisions": [
                    {
                        "edit_index": 0,
                        "paragraph_index": 0,
                        "target_span": "2.7 Strict Prohibition on Unilateral Platform Suspension. Licensor may suspend access upon 15 days notice for overdue fees.",
                        "replacement_span": "2.7 Limitation on Platform Suspension. Licensor may suspend access upon 15 days' prior written notice for overdue undisputed fees.",
                        "external_comment": "Updated heading to match non-payment suspension right.",
                        "fix_reason": "Aligned 2.7 heading with body edit.",
                    },
                    {
                        "edit_index": 1,
                        "paragraph_index": 1,
                        "target_span": "within 24 hours and High findings within 72 hours.",
                        "replacement_span": "within 72 hours and High findings within 15 days.",
                        "fix_reason": "Aligned 11.4 patching SLA with S3.2.",
                    },
                    {
                        "edit_index": 2,
                        "paragraph_index": 2,
                        "target_span": "NONEXISTENT SPAN",
                        "replacement_span": "Ignored",
                        "fix_reason": "Should be skipped safely.",
                    },
                ]
            }
        )

    resolved = _resolve_cross_section_contradictions(
        edits,
        para_texts,
        doc,
        MockLLMClient(handler=handler),
        party_map=PartyRoleMap(us_labels=["Licensor"], counterparty_labels=["Client"]),
    )
    assert resolved == 2
    assert "2.7 Limitation on Platform Suspension." in edits[0].replacement_span
    assert (
        "Cross-section consistency fix: Aligned 2.7 heading with body edit."
        in edits[0].internal_comment
    )
    assert "11.4 Security Assessments." in edits[1].replacement_span
    assert "within 72 hours and High findings within 15 days." in edits[1].replacement_span
    assert (
        "Cross-section consistency fix: Aligned 11.4 patching SLA with S3.2."
        in edits[1].internal_comment
    )
    assert edits[2].target_span != "NONEXISTENT SPAN"


def test_cross_section_pass_catches_unedited_sibling_and_schedule_contradictions(
    tmp_path: Path,
) -> None:
    from rulebook.models import PartyRoleMap, PlaybookRule, SurgicalEdit, UntouchedClauseNote
    from rulebook.review.graph import build_contract_graph
    from rulebook.review.redline_agent import _resolve_cross_section_contradictions

    doc_path = tmp_path / "vanguard_like.docx"
    build_synthetic_docx(
        doc_path,
        [
            {
                "text": "5.4 Clinical Feedback License. Company grants Supplier a perpetual royalty-free license to Feedback."
            },
            {
                "text": "9.3 Indemnification Procedures. Supplier shall have sole control over the defense and settlement of indemnified claims."
            },
            {
                "text": "9.4 Advancement of Defense Costs. Supplier shall reimburse Company external legal defense fees quarterly before final judgment."
            },
            {
                "text": "11.2 Information Security Program. Supplier shall implement standard AES-256 encryption at rest and TLS 1.3 in transit."
            },
            {
                "text": "S3.2 Cryptographic Custody. All PHI shall be encrypted at rest utilizing Company-held BYOK KMS keys enabling instant access revocation."
            },
        ],
    )
    doc = parse_docx(doc_path)
    para_texts = {p.index: p.text_original for p in doc.paragraphs}
    graph = build_contract_graph(doc)

    edits = [
        SurgicalEdit(
            paragraph_index=1,
            section="9.3",
            clause_id="indemnification",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Company may assume sole control",
            replacement_span="Supplier shall have sole control",
            internal_comment="Why: Vendor must control defense.",
            risk_level="critical",
        ),
        SurgicalEdit(
            paragraph_index=3,
            section="11.2",
            clause_id="data_privacy_security",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="utilizing Company BYOK KMS keys",
            replacement_span="standard AES-256 encryption at rest",
            internal_comment="Why: Standard key management.",
            risk_level="medium",
        ),
    ]
    untouched = [
        UntouchedClauseNote(
            paragraph_index=0,
            section="5.4",
            clause_id="ip_ownership",
            disposition=ClauseDisposition.FAVORABLE_TO_US,
            reason="Favorable to our side.",
        )
    ]
    privacy_rule = PlaybookRule(
        clause_id="data_privacy_security",
        title="Data Privacy & Security",
        preferred_position="Standard AES-256 key management.",
    )
    grouped = {"data_privacy_security": (privacy_rule, [(doc.paragraphs[4], para_texts[4])])}

    def handler(system_prompt: str, user_prompt: str) -> str:
        payload = json.loads(user_prompt)
        unedited_indices = {
            u["paragraph_index"] for u in payload.get("unedited_related_clauses", [])
        }
        # Should include 9.4 (idx 2, sibling of 9.3) and S3.2 (idx 4, schedule matching privacy topic)
        assert 2 in unedited_indices
        assert 4 in unedited_indices
        # Must NEVER include untouched favorable clause 5.4 (idx 0)
        assert 0 not in unedited_indices
        return json.dumps(
            {
                "revisions": [],
                "new_edits": [
                    {
                        "paragraph_index": 2,
                        "clause_id": "indemnification",
                        "target_span": "Supplier shall reimburse Company external legal defense fees quarterly before final judgment.",
                        "replacement_span": "Company may participate in defense at Company's sole expense without quarterly fee advancement.",
                        "risk_level": "critical",
                        "external_comment": "Aligning with Supplier defense control in Section 9.3.",
                        "fix_reason": "Eliminated fee advancement in 9.4 contradicting Section 9.3.",
                    },
                    {
                        "paragraph_index": 4,
                        "clause_id": "data_privacy_security",
                        "target_span": "utilizing Company-held BYOK KMS keys enabling instant access revocation.",
                        "replacement_span": "utilizing Supplier's standard enterprise key management controls.",
                        "risk_level": "high",
                        "external_comment": "Aligning Schedule S3.2 with Section 11.2.",
                        "fix_reason": "Aligned S3.2 key custody with edited Section 11.2.",
                    },
                    {
                        # Should be ignored safely since idx 0 is untouched_favorable
                        "paragraph_index": 0,
                        "clause_id": "ip_ownership",
                        "target_span": "perpetual",
                        "replacement_span": "limited",
                        "fix_reason": "Should not touch favorable.",
                    },
                ],
            }
        )

    resolved = _resolve_cross_section_contradictions(
        edits,
        para_texts,
        doc,
        MockLLMClient(handler=handler),
        party_map=PartyRoleMap(us_labels=["Supplier"], counterparty_labels=["Company"]),
        graph=graph,
        untouched_favorable=untouched,
        grouped_paragraphs=grouped,
    )
    assert resolved == 2
    assert len(edits) == 4
    assert [e.paragraph_index for e in edits] == [1, 2, 3, 4]
    assert "Cross-section consistency fix" in edits[1].internal_comment
    assert edits[1].section == "9.4"
    assert edits[3].section == "S3.2"


def test_cross_section_pass_empty_accepted_banner_deleted_but_body_skipped(
    tmp_path: Path,
) -> None:
    """WC-11 regression: empty accepted text in cross-section new_edits must not crash.

    The partner-audit path defines ``is_standalone_banner`` before checking for an
    empty accepted paragraph; the cross-section path used the name without defining
    it (F821), raising NameError whenever a new edit deleted the whole paragraph.
    A standalone banner (short exhibit header) may be deleted outright, while
    deleting a full body paragraph must be skipped.
    """
    from rulebook.models import PartyRoleMap, SurgicalEdit
    from rulebook.review.redline_agent import _resolve_cross_section_contradictions

    banner_text = "EXHIBIT D SOURCE CODE ESCROW GOVERNANCE RIDER FOR REGULATED CUSTOMER SERVICES"
    body_text = (
        "9.4 Escrow Deposit Terms. Supplier shall maintain source code escrow "
        "deposits with a third party escrow agent and release criteria that "
        "conflict with the edited escrow removal in Section 9.3."
    )
    doc_path = tmp_path / "cross_section_empty_accepted.docx"
    build_synthetic_docx(
        doc_path,
        [
            {
                "text": "9.3 Indemnification Procedures. Supplier shall have sole control over the defense and settlement of indemnified claims."
            },
            {
                "text": "11.2 Information Security Program. Supplier shall implement standard AES-256 encryption at rest and TLS 1.3 in transit."
            },
            {"text": banner_text},
            {"text": body_text},
        ],
    )
    doc = parse_docx(doc_path)
    para_texts = {p.index: p.text_original for p in doc.paragraphs}
    assert para_texts[2] == banner_text
    assert para_texts[3] == body_text

    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="9.3",
            clause_id="indemnification",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="sole control over the defense",
            replacement_span="sole control over the defense and settlement",
            internal_comment="Why: Vendor must control defense.",
            risk_level="critical",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="11.2",
            clause_id="data_privacy_security",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="standard AES-256 encryption",
            replacement_span="standard AES-256 encryption at rest",
            internal_comment="Why: Standard key management.",
            risk_level="medium",
        ),
    ]

    def handler(system_prompt: str, user_prompt: str) -> str:
        payload = json.loads(user_prompt)
        unedited_indices = {
            u["paragraph_index"] for u in payload.get("unedited_related_clauses", [])
        }
        assert 2 in unedited_indices
        assert 3 in unedited_indices
        return json.dumps(
            {
                "revisions": [],
                "new_edits": [
                    {
                        "paragraph_index": 2,
                        "clause_id": "general",
                        "target_span": banner_text,
                        "replacement_span": "",
                        "risk_level": "high",
                        "external_comment": "Removed orphaned exhibit banner.",
                        "fix_reason": "Deleted orphaned banner after removing its clauses.",
                    },
                    {
                        "paragraph_index": 3,
                        "clause_id": "indemnification",
                        "target_span": body_text,
                        "replacement_span": "",
                        "risk_level": "high",
                        "external_comment": "Should be skipped: deletes a body paragraph.",
                        "fix_reason": "Deleting the whole body paragraph must be skipped.",
                    },
                ],
            }
        )

    resolved = _resolve_cross_section_contradictions(
        edits,
        para_texts,
        doc,
        MockLLMClient(handler=handler),
        party_map=PartyRoleMap(us_labels=["Supplier"], counterparty_labels=["Company"]),
    )
    # Banner deletion kept (1), body-paragraph deletion skipped, no NameError.
    assert resolved == 1
    assert [e.paragraph_index for e in edits] == [0, 1, 2]
    assert edits[-1].replacement_span == ""


def test_first_pass_prompt_enforces_preferred_first_and_batch_size_8(
    tmp_path: Path,
) -> None:
    incoming = tmp_path / "ten_payment_clauses.docx"
    redlined = tmp_path / "AI_v1.docx"
    paras = [{"text": 'MASTER AGREEMENT between VendorCo ("Supplier") and BuyerCo ("Company").'}]
    for i in range(1, 11):
        paras.append(
            {
                "text": f"3.{i} Payment Clause {i}. Company shall pay undisputed invoices within ninety (90) days of invoice receipt."
            }
        )
    build_synthetic_docx(incoming, paras)
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )

    eval_batch_sizes: list[int] = []
    saw_preferred_instruction = False

    def handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal saw_preferred_instruction
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Supplier"],
                    "counterparty_labels": ["Company"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if '"clause_text"' in user_prompt:
            if "ALWAYS open with `preferred_position`" in system_prompt:
                saw_preferred_instruction = True
            payload = json.loads(user_prompt)
            eval_batch_sizes.append(len(payload.get("clauses", [])))
            return json.dumps({"evaluations": []})
        return json.dumps({"revisions": []})

    review_document(
        incoming,
        redlined,
        playbook,
        MockLLMClient(handler=handler),
        readability_qa=False,
    )
    assert saw_preferred_instruction is True
    # 10 payment clauses split by chunk_size=8 -> batches of 8 and 2
    assert sorted(eval_batch_sizes) == [2, 8]


def test_qa_revision_preserves_existing_edits_and_rejects_partial_or_revert(
    tmp_path: Path,
) -> None:
    from rulebook.models import PartyRoleMap, SurgicalEdit
    from rulebook.review.redline_agent import (
        _resolve_cross_section_contradictions,
        _review_accepted_readability,
        _simulate_accepted_paragraph,
    )

    p_4_4 = (
        "4.4 Mandatory Post-Termination Refunds and Transition Assistance. "
        "Upon any termination by Subscriber for cause, Provider shall refund all Fees paid "
        "under the affected Order Schedule from the Effective Date within fifteen (15) Business Days. "
        "Following any expiration or termination, Provider shall deliver up to one hundred fifty (150) days "
        "of dedicated engineering migration and Transition Assistance at Provider's sole expense."
    )
    doc_path = tmp_path / "atlas_4_4.docx"
    paras = [{"text": p_4_4}] + [
        {
            "text": f"16.{i} Administrative Clause {i}. Standard boilerplate administrative clause text for testing."
        }
        for i in range(1, 65)
    ]
    build_synthetic_docx(doc_path, paras)
    doc = parse_docx(doc_path)
    para_texts = {p.index: p.text_original for p in doc.paragraphs}

    orig_s1_target = (
        "refund all Fees paid under the affected Order Schedule from the Effective Date "
        "within fifteen (15) Business Days."
    )
    orig_s1_repl = (
        "provide a pro-rata refund of prepaid, unused Fees for the remaining unperformed period "
        "within thirty (30) days."
    )

    def _fresh_edits() -> list[SurgicalEdit]:
        out = [
            SurgicalEdit(
                paragraph_index=0,
                section="4.4",
                clause_id="term_and_termination",
                disposition=ClauseDisposition.WALK_AWAY_ESCALATION,
                target_span=orig_s1_target,
                replacement_span=orig_s1_repl,
                internal_comment="Why: Eliminate Day-1 full refund trap.",
                risk_level="critical",
            )
        ]
        # >60 edits so we also verify cross-section audit does not truncate past index 60
        for i in range(1, 65):
            out.append(
                SurgicalEdit(
                    paragraph_index=i,
                    section=f"16.{i}",
                    clause_id="governing_law",
                    disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                    target_span="Standard boilerplate administrative clause text for testing.",
                    replacement_span="Standard governing law clause text for testing.",
                    internal_comment="Why: Placeholder.",
                    risk_level="low",
                )
            )
        return out

    # 1. Disjoint sentence-2 QA revision in _resolve_cross_section_contradictions auto-merges cleanly
    edits_disjoint = _fresh_edits()
    saw_payload_details: dict[str, object] = {}

    def disjoint_handler(system_prompt: str, user_prompt: str) -> str:
        payload = json.loads(user_prompt)
        edited_list = payload.get("edited_clauses", [])
        saw_payload_details["count"] = len(edited_list)
        saw_payload_details["has_current_spans"] = (
            "current_target_span" in edited_list[0] and "current_replacement_span" in edited_list[0]
        )
        return json.dumps(
            {
                "revisions": [
                    {
                        "edit_index": 0,
                        "paragraph_index": 0,
                        "target_span": (
                            "one hundred fifty (150) days of dedicated engineering migration "
                            "and Transition Assistance at Provider's sole expense."
                        ),
                        "replacement_span": (
                            "thirty (30) days of reasonable Transition Assistance at Provider's "
                            "standard time-and-materials rates."
                        ),
                        "fix_reason": "Aligned 4.4 Transition Assistance with Section 4.6.",
                    }
                ]
            }
        )

    resolved = _resolve_cross_section_contradictions(
        edits_disjoint,
        para_texts,
        doc,
        MockLLMClient(handler=disjoint_handler),
        party_map=PartyRoleMap(us_labels=["Provider"], counterparty_labels=["Subscriber"]),
    )
    assert resolved == 1
    assert saw_payload_details["count"] == 65
    assert saw_payload_details["has_current_spans"] is True
    merged_accepted = _simulate_accepted_paragraph(
        p_4_4, edits_disjoint[0].target_span, edits_disjoint[0].replacement_span
    )
    assert "pro-rata refund of prepaid, unused Fees" in merged_accepted
    assert (
        "refund all Fees paid under the affected Order Schedule from the Effective Date"
        not in merged_accepted
    )
    assert (
        "thirty (30) days of reasonable Transition Assistance at Provider's standard time-and-materials rates."
        in merged_accepted
    )

    # 2. Disjoint sentence-2 revision in _review_accepted_readability also preserves sentence 1
    edits_readability = _fresh_edits()[:2]
    polished = _review_accepted_readability(
        edits_readability,
        para_texts,
        MockLLMClient(
            handler=lambda _sys, _usr: json.dumps(
                {
                    "revisions": [
                        {
                            "edit_index": 0,
                            "paragraph_index": 0,
                            "target_span": "at Provider's sole expense.",
                            "replacement_span": "at Subscriber's sole expense.",
                            "fix_reason": "Preserve fee recovery.",
                        }
                    ]
                }
            )
        ),
    )
    assert polished == 1
    acc_read = _simulate_accepted_paragraph(
        p_4_4, edits_readability[0].target_span, edits_readability[0].replacement_span
    )
    assert "pro-rata refund of prepaid, unused Fees" in acc_read
    assert "at Subscriber's sole expense." in acc_read

    # 3. Partial-overlap / strict-subset revision is rejected cleanly
    edits_partial = _fresh_edits()[:2]
    rejected_partial = _resolve_cross_section_contradictions(
        edits_partial,
        para_texts,
        doc,
        MockLLMClient(
            handler=lambda _sys, _usr: json.dumps(
                {
                    "revisions": [
                        {
                            "edit_index": 0,
                            "paragraph_index": 0,
                            "target_span": "from the Effective Date within fifteen (15) Business Days.",
                            "replacement_span": "within thirty (30) days.",
                            "fix_reason": "Partial subset would corrupt prior edit.",
                        }
                    ]
                }
            )
        ),
    )
    assert rejected_partial == 0
    assert edits_partial[0].target_span == orig_s1_target
    assert edits_partial[0].replacement_span == orig_s1_repl

    # 4. Enclosing revision that silently reverts sentence 1 back to Day-1 refund is rejected
    edits_revert = _fresh_edits()[:2]
    rejected_revert = _resolve_cross_section_contradictions(
        edits_revert,
        para_texts,
        doc,
        MockLLMClient(
            handler=lambda _sys, _usr: json.dumps(
                {
                    "revisions": [
                        {
                            "edit_index": 0,
                            "paragraph_index": 0,
                            "target_span": (
                                "Upon any termination by Subscriber for cause, Provider shall "
                                + orig_s1_target
                                + " Following any expiration or termination, Provider shall deliver up to "
                                "one hundred fifty (150) days of dedicated engineering migration and Transition Assistance "
                                "at Provider's sole expense."
                            ),
                            "replacement_span": (
                                "Upon any termination by Subscriber for cause, Provider shall "
                                + orig_s1_target
                                + " Following any expiration or termination, Provider shall deliver up to "
                                "thirty (30) days of Transition Assistance."
                            ),
                            "fix_reason": "Accidental revert of sentence 1.",
                        }
                    ]
                }
            )
        ),
    )
    assert rejected_revert == 0
    assert edits_revert[0].target_span == orig_s1_target
    assert edits_revert[0].replacement_span == orig_s1_repl


def test_parent_heading_and_keywords_route_9_4_10_4_and_4_5_correctly() -> None:
    from rulebook.corpus.trajectory import classify_clause_topics

    c_9_4 = (
        "9.4 Advancement of Defense Costs and No Contribution Offset. Provider shall reimburse "
        "Subscriber's external legal defense fees, forensic expert fees, and court costs under "
        "Section 9 on a current quarterly basis within thirty (30) days after receipt of summary "
        "invoices without waiting for final judgment."
    )
    assert classify_clause_topics(
        c_9_4, "Advancement of Defense Costs and No Contribution Offset"
    ) == ["indemnification"]
    assert classify_clause_topics(
        c_9_4,
        "Advancement of Defense Costs and No Contribution Offset",
        parent_heading="INDEMNIFICATION AND DEFENSE PROCEDURES",
    ) == ["indemnification"]

    c_10_4 = (
        "10.4 Waiver of Provider Mitigation Defenses. Provider acknowledges that global freight "
        "telemetry outages require coordinated carrier hardware cutovers precluding instant system "
        "switching, and waives any defense alleging failure by Subscriber to mitigate damages prior "
        "to completion of Transition Assistance under Section 4.6."
    )
    assert classify_clause_topics(c_10_4, "Waiver of Provider Mitigation Defenses") == [
        "limitation_of_liability"
    ]
    assert classify_clause_topics(
        c_10_4,
        "Waiver of Provider Mitigation Defenses",
        parent_heading="LIMITATION OF LIABILITY",
    ) == ["limitation_of_liability"]

    c_4_5 = (
        "4.5 Survival, Force Majeure, and Source Code Escrow. Sections 1, 3.4, 3.8, 4.4-4.6, and 5 "
        "through 16 survive expiration or termination. Within thirty (30) days after the Effective Date, "
        "Provider shall deposit complete buildable source code with a mutually approved national escrow agent."
    )
    assert classify_clause_topics(
        c_4_5,
        "Survival, Force Majeure, and Source Code Escrow",
        parent_heading="TERM, RENEWAL, TERMINATION, AND TRANSITION ASSISTANCE",
    ) == ["term_and_termination", "ip_ownership"]

    # Explicit subsection lead-in must beat capped parent-article boost
    c_4_8_meridian = (
        "4.8 Source Code and Configuration Escrow. Within thirty (30) days after the Effective Date, "
        "Supplier shall deposit a complete copy of the Source Code with a national escrow agent."
    )
    assert (
        classify_clause_topics(
            c_4_8_meridian,
            "Source Code and Configuration Escrow",
            parent_heading="TERM, RENEWAL, TERMINATION, AND TRANSITION ASSISTANCE",
        )[0]
        == "ip_ownership"
    )

    # DDoS mitigation in security schedule must NOT falsely route to limitation_of_liability
    s_3_4 = (
        "S3.4 Zero-Trust Network Segmentation, API Security, and DDoS Protection. "
        "Provider shall isolate Subscriber's production tenant using strict VPC micro-segmentation "
        "and enterprise volumetric DDoS mitigation."
    )
    assert "limitation_of_liability" not in classify_clause_topics(
        s_3_4,
        "Zero-Trust Network Segmentation, API Security, and DDoS Protection",
        parent_heading="SCHEDULE 3 \u2014 INFORMATION SECURITY TECHNICAL CONTROLS",
    )


def test_insurance_concrete_limit_and_escrow_harmonization(tmp_path: Path) -> None:
    from rulebook.models import PartyRoleMap, SurgicalEdit
    from rulebook.review.redline_agent import (
        _collect_unedited_related_clauses,
        _resolve_cross_section_contradictions,
    )

    pb_path = Path(__file__).resolve().parents[1] / "runs" / "playbook_mined.yaml"
    if pb_path.exists():
        pb = load_playbook(pb_path)
        by_id = {r.clause_id: r for r in pb.rules}
        ins = by_id["insurance"]
        assert "$5,000,000" in ins.preferred_position
        assert "$2M-$5M" not in ins.preferred_position
        assert "$1M-$2M" not in ins.preferred_position
        assert "single concrete" in ins.preferred_position.lower()
        assert "active coi" in ins.preferred_position.lower()
        assert "source code escrow" in by_id["ip_ownership"].preferred_position.lower()
        assert any("escrow" in r.lower() for r in by_id["ip_ownership"].walk_away_red_lines)
        assert any("escrow" in r.lower() for r in by_id["term_and_termination"].walk_away_red_lines)

    doc_path = tmp_path / "escrow_sync.docx"
    build_synthetic_docx(
        doc_path,
        [
            {
                "text": (
                    "4.5 Survival, Force Majeure, and Source Code Escrow. Sections 1 through 16 survive "
                    "termination. Within thirty (30) days after the Effective Date, Provider shall deposit "
                    "complete buildable source code with a national escrow agent at Provider's sole expense."
                )
            },
            {
                "text": (
                    "S5.3 Quarterly Source Code Escrow Verification. Under Section 4.5, Provider's quarterly "
                    "escrow deposits shall include all source code repositories and Terraform manifests."
                )
            },
        ],
    )
    doc = parse_docx(doc_path)
    para_texts = {p.index: p.text_original for p in doc.paragraphs}
    edits = [
        SurgicalEdit(
            paragraph_index=1,
            section="S5.3",
            clause_id="ip_ownership",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="S5.3 Quarterly Source Code Escrow Verification. Under Section 4.5, Provider's quarterly escrow deposits shall include all source code repositories and Terraform manifests.",
            replacement_span="S5.3 No Source Code Escrow. Provider does not provide source code escrow for its multi-tenant SaaS Platform.",
            internal_comment="Why: No source code escrow.",
            risk_level="high",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="S5.3",
            clause_id="ip_ownership",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="S5.3 Quarterly Source Code Escrow Verification.",
            replacement_span="S5.3 No Source Code Escrow.",
            internal_comment="Why: Dummy second item so len >= 2.",
            risk_level="low",
        ),
    ]
    # Test _collect_unedited_related_clauses pulls unedited 4.5 (idx 0) even with no ContractGraph
    related = _collect_unedited_related_clauses([edits[0]], None, doc, None, None)
    assert any(p.index == 0 for p, _, _ in related)

    # Also verify _resolve_cross_section_contradictions prompt mentions source code escrow harmonization
    captured_sys: list[str] = []

    def handler(sys_prompt: str, _usr: str) -> str:
        captured_sys.append(sys_prompt)
        return json.dumps({"revisions": [], "new_edits": []})

    _resolve_cross_section_contradictions(
        edits,
        para_texts,
        doc,
        MockLLMClient(handler=handler),
        party_map=PartyRoleMap(us_labels=["Provider"], counterparty_labels=["Subscriber"]),
    )
    assert captured_sys
    assert "source code escrow" in captured_sys[0].lower()


def test_data_privacy_security_keywords_route_byok_and_workstations() -> None:
    from rulebook.corpus.trajectory import classify_clause_topics

    c_11_2 = (
        "11.2 Utility-Held BYOK Cryptographic Keys and Customer Workstation Security Controls. "
        "All Utility Data, snapshots, and BCSI at rest shall be encrypted solely using Utility-held "
        "Bring-Your-Own-Key (BYOK) hardware KMS keys managed exclusively inside Utility's HSM, enabling "
        "Utility to revoke Vendor's decryption access instantaneously. Vendor further warrants that all "
        "workstations\u2014including Utility-managed corporate endpoints\u2014shall enforce screen locks."
    )
    topics = classify_clause_topics(
        c_11_2,
        "Utility-Held BYOK Cryptographic Keys and Customer Workstation Security Controls",
        parent_heading="DATA PRIVACY, NERC CIP CYBERSECURITY, AND AUDIT RIGHTS",
    )
    assert topics[0] == "data_privacy_security"
    assert "warranties" not in topics


def test_whole_document_semantic_router_corrects_misroutes_and_rescues_general_risk(
    tmp_path: Path,
) -> None:
    from rulebook.models import Playbook, PlaybookRule

    incoming = tmp_path / "semantic_routing.docx"
    redlined = tmp_path / "semantic_routing_AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between Alpha SaaS ("Vendor") and Cobalt Grid ("Utility").'},
            {
                "text": (
                    "2.1 Warranty Covenant on Endpoint Controls. Vendor warrants that all corporate "
                    "laptops and endpoints maintain continuous compliance and automated patching."
                )
            },
            {
                "text": (
                    "4.8 Operational Freeze Mandate. During any seasonal storm designation, Vendor "
                    "shall suspend all infrastructure deployments and dedicate two full-time standby "
                    "engineers at zero extra charge."
                )
            },
            {
                "text": (
                    "12.1 Insurance. Vendor maintains Commercial General Liability of $10,000,000 and "
                    "Cyber Liability of $25,000,000."
                )
            },
        ],
    )
    pb = Playbook(
        name="Router Test Playbook",
        our_role="vendor",
        rules=[
            PlaybookRule(
                clause_id="warranties",
                title="Warranties",
                preferred_position="Standard documentation warranty.",
            ),
            PlaybookRule(
                clause_id="data_privacy_security",
                title="Data Privacy & Security",
                preferred_position="Security applies strictly to Vendor infrastructure and Vendor workstations.",
            ),
            PlaybookRule(
                clause_id="insurance",
                title="Insurance",
                preferred_position="$5,000,000 aggregate Cyber/E&O.",
            ),
        ],
    )

    saw_misrouted_in_warranties = False
    saw_general_saas_risk_batch = False

    def handler(system_prompt: str, user_prompt: str) -> str:
        nonlocal saw_misrouted_in_warranties, saw_general_saas_risk_batch
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Vendor"],
                    "counterparty_labels": ["Utility"],
                    "agreement_type": "SaaS MSA",
                    "our_role": "vendor",
                }
            )
        if "legal contract triage router" in system_prompt:
            payload = json.loads(user_prompt)
            by_idx = {p["paragraph_index"]: p for p in payload["paragraphs"]}
            assert by_idx[1]["current_rules"] == ["warranties"]
            assert by_idx[2]["current_rules"] == []
            return json.dumps(
                {
                    "assignments": [
                        {
                            "paragraph_index": 1,
                            "clause_id": "data_privacy_security",
                            "override_existing": True,
                            "reason": "Endpoint security clause misrouted to warranties.",
                        },
                        {
                            "paragraph_index": 2,
                            "clause_id": "general_saas_risk",
                            "reason": "Uncompensated 24x7 staffing & freeze mandate.",
                        },
                    ]
                }
            )
        if '"clause_id": "warranties"' in user_prompt and "2.1 Warranty Covenant" in user_prompt:
            saw_misrouted_in_warranties = True
            return json.dumps({"evaluations": []})
        if '"clause_id": "data_privacy_security"' in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "all corporate laptops and endpoints",
                            "replacement_span": "Vendor-managed workstations",
                            "risk_level": "high",
                            "internal_why": "Limit endpoint controls to Vendor workstations.",
                        }
                    ]
                }
            )
        if '"clause_id": "general_saas_risk"' in user_prompt:
            saw_general_saas_risk_batch = True
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 2,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "dedicate two full-time standby engineers at zero extra charge.",
                            "replacement_span": "provide standard Support per Schedule 2.",
                            "risk_level": "high",
                            "internal_why": "Reject uncompensated dedicated staffing.",
                        }
                    ]
                }
            )
        return json.dumps({"evaluations": [], "revisions": [], "new_edits": []})

    manifest = review_document(
        str(incoming),
        str(redlined),
        pb,
        MockLLMClient(handler=handler),
        readability_qa=False,
        max_diff_ratio=0.9,
    )
    assert not saw_misrouted_in_warranties
    assert saw_general_saas_risk_batch
    assert manifest.triage_matched_count == 2
    by_p = {r.edit.paragraph_index: r.edit for r in manifest.records}
    assert by_p[1].clause_id == "data_privacy_security"
    assert by_p[2].clause_id == "general_saas_risk"


def test_first_class_table_cell_redlining_in_ooxml(tmp_path: Path) -> None:
    import zipfile

    from lxml import etree

    from rulebook.models import Playbook, PlaybookRule
    from rulebook.ooxml.parser import W

    incoming = tmp_path / "table_redline.docx"
    redlined = tmp_path / "table_redline_AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between Alpha SaaS ("Vendor") and Cobalt Grid ("Utility").'},
            {
                "text": (
                    "S1.1 Commercial Order Scope and License Grant. Utility is granted an enterprise license grant "
                    "to access the StrataPulse platform strictly subject to the Entitlements set forth in the table below."
                )
            },
        ],
    )
    with zipfile.ZipFile(incoming, "r") as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    body = doc_xml.find(f"{W}body")
    tbl = etree.Element(f"{W}tbl")
    for row_vals in [
        ("SKU", "Entitlement Scope"),
        ("SP-GRID-ENT", "Unlimited Authorized Users & Affiliates"),
    ]:
        tr = etree.SubElement(tbl, f"{W}tr")
        for cell_txt in row_vals:
            tc = etree.SubElement(tr, f"{W}tc")
            p = etree.SubElement(tc, f"{W}p")
            r = etree.SubElement(p, f"{W}r")
            t = etree.SubElement(r, f"{W}t")
            t.text = cell_txt
    body.append(tbl)
    files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    with zipfile.ZipFile(incoming, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for n, data in files.items():
            zf.writestr(n, data)

    pb = Playbook(
        name="Table Test Playbook",
        our_role="vendor",
        rules=[
            PlaybookRule(
                clause_id="ip_ownership",
                title="IP Ownership & License Scope",
                preferred_position="License limited to purchased Entitlements and Authorized Users.",
            )
        ],
    )

    captured_cells: list[dict[str, object]] = []

    def handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Vendor"],
                    "counterparty_labels": ["Utility"],
                    "agreement_type": "SaaS MSA",
                    "our_role": "vendor",
                }
            )
        if '"clause_text"' in user_prompt:
            payload = json.loads(user_prompt)
            for cl in payload["clauses"]:
                if "adjacent_table_cells" in cl:
                    captured_cells.extend(cl["adjacent_table_cells"])
            target_cell = next(
                c for c in captured_cells if "Unlimited Authorized Users" in str(c["text"])
            )
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": int(target_cell["paragraph_index"]),
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "Unlimited Authorized Users & Affiliates",
                            "replacement_span": "Up to 100 Authorized Users per Order Schedule",
                            "risk_level": "high",
                            "internal_why": "Cap enterprise license to purchased user Entitlements.",
                            "external_rationale": "Aligning SKU scope with licensed user seats.",
                        }
                    ]
                }
            )
        return json.dumps({"assignments": [], "revisions": [], "new_edits": []})

    manifest = review_document(
        str(incoming),
        str(redlined),
        pb,
        MockLLMClient(handler=handler),
        semantic_triage=False,
        readability_qa=False,
        max_diff_ratio=0.9,
    )
    assert len(captured_cells) == 4
    assert len(manifest.records) == 1
    reparsed = parse_docx(redlined)
    cell_p = reparsed.paragraphs[manifest.records[0].edit.paragraph_index]
    assert cell_p.is_table_cell is True
    assert cell_p.text_accepted == "Up to 100 Authorized Users per Order Schedule"
    assert len(cell_p.tracked_changes) >= 1


def test_full_document_partner_audit_catches_missed_traps_table_cells_and_banners_while_protecting_favorable(
    tmp_path: Path,
) -> None:
    import zipfile

    from lxml import etree

    from rulebook.models import (
        PartyRoleMap,
        Playbook,
        PlaybookRule,
        SurgicalEdit,
        UntouchedClauseNote,
    )
    from rulebook.ooxml.parser import W
    from rulebook.review.redline_agent import (
        _full_document_partner_audit,
        _simulate_accepted_paragraph,
    )

    doc_path = tmp_path / "partner_audit.docx"
    build_synthetic_docx(
        doc_path,
        [
            {"text": 'Between Cobalt Grid ("Utility") and StrataPulse ("Vendor").'},
            {"text": "SECTION 3. FEES, ACCEPTANCE-GATED INVOICING, PAYMENT, AND TAXES"},
            {
                "text": '"Initial Term" means thirty-six (36) months commencing on the Production Acceptance Date.'
            },
            {
                "text": (
                    "4.4 Refunds and Transition. Vendor shall refund all Fees paid from the Effective Date "
                    "within ten (10) Business Days. Following termination, Vendor shall provide escrow verification "
                    "and export data."
                )
            },
            {
                "text": "5.4 Feedback License. Utility grants Vendor a perpetual, royalty-free license to Feedback."
            },
            {
                "text": (
                    "11.2 BYOK KMS Keys. Utility Data shall be encrypted using Utility-held BYOK hardware KMS "
                    "keys enabling instant revocation by Utility."
                )
            },
            {
                "text": "S1.1 Commercial Order Scope. Subscription entitlements are summarized below."
            },
        ],
    )
    with zipfile.ZipFile(doc_path, "r") as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    doc_xml = etree.fromstring(files["word/document.xml"])
    body = doc_xml.find(f"{W}body")
    tbl = etree.Element(f"{W}tbl")
    for row_vals in [("SKU", "Scope"), ("SP-GRID-ENT", "Unlimited Authorized Users")]:
        tr = etree.SubElement(tbl, f"{W}tr")
        for cell_txt in row_vals:
            tc = etree.SubElement(tr, f"{W}tc")
            p = etree.SubElement(tc, f"{W}p")
            r = etree.SubElement(p, f"{W}r")
            t = etree.SubElement(r, f"{W}t")
            t.text = cell_txt
    body.append(tbl)
    files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    with zipfile.ZipFile(doc_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for n, data in files.items():
            zf.writestr(n, data)

    doc = parse_docx(doc_path)
    para_texts = {p.index: (p.text_accepted or p.text_original).strip() for p in doc.paragraphs}
    table_cell_idx = next(
        p.index for p in doc.paragraphs if p.text_accepted == "Unlimited Authorized Users"
    )

    pb = Playbook(
        name="Partner Audit Playbook",
        our_role="vendor",
        rules=[
            PlaybookRule(
                clause_id="data_privacy_security",
                title="Data Privacy & Security",
                preferred_position="Standard platform-managed AES-256 encryption; no customer BYOK kill-switch.",
            ),
            PlaybookRule(
                clause_id="term_and_termination",
                title="Term & Termination",
                preferred_position="Term starts on Effective Date; pro-rata unused refund only.",
            ),
        ],
    )

    edits = [
        SurgicalEdit(
            paragraph_index=3,
            section="4.4",
            clause_id="term_and_termination",
            disposition=ClauseDisposition.WALK_AWAY_ESCALATION,
            target_span="refund all Fees paid from the Effective Date within ten (10) Business Days.",
            replacement_span="provide a pro-rata refund of prepaid, unused Fees within thirty (30) days.",
            internal_comment="Why: Eliminate Day-1 refund trap.",
            risk_level="critical",
        )
    ]
    untouched = [
        UntouchedClauseNote(
            paragraph_index=4,
            section="5.4",
            clause_id="ip_ownership",
            disposition=ClauseDisposition.FAVORABLE_TO_US,
            reason="Favorable to Vendor.",
        )
    ]

    def handler(system_prompt: str, user_prompt: str) -> str:
        assert "Pre-Send Audit" in system_prompt
        payload = json.loads(user_prompt)
        full_txt = payload["full_accepted_document"]
        assert "EDITED e=0" in full_txt
        assert "FAVORABLE - DO NOT EDIT" in full_txt
        assert "TABLE_CELL" in full_txt
        assert "UNEDITED" in full_txt
        return json.dumps(
            {
                "revisions": [
                    {
                        "edit_index": 0,
                        "paragraph_index": 3,
                        "target_span": "escrow verification and export data.",
                        "replacement_span": "data export in open formats.",
                        "fix_reason": "Removed stale escrow verification reference in 4.4.",
                    }
                ],
                "new_edits": [
                    {
                        "paragraph_index": 1,
                        "clause_id": "payment_terms",
                        "target_span": "SECTION 3. FEES, ACCEPTANCE-GATED INVOICING, PAYMENT, AND TAXES",
                        "replacement_span": "SECTION 3. FEES, INVOICING, PAYMENT, AND TAXES",
                        "risk_level": "low",
                        "fix_reason": "Aligned Section 3 banner with upfront invoicing.",
                    },
                    {
                        "paragraph_index": 5,
                        "clause_id": "data_privacy_security",
                        "target_span": "Utility-held BYOK hardware KMS keys enabling instant revocation by Utility.",
                        "replacement_span": "Vendor-managed AES-256 encryption keys.",
                        "risk_level": "critical",
                        "fix_reason": "Removed customer-held BYOK decryption kill-switch in 11.2.",
                    },
                    {
                        "paragraph_index": table_cell_idx,
                        "clause_id": "ip_ownership",
                        "target_span": "Unlimited Authorized Users",
                        "replacement_span": "Up to 100 Authorized Users",
                        "risk_level": "high",
                        "fix_reason": "Aligned S1.1 table cell with Section 2.2 seat cap.",
                    },
                    {
                        # Attempted edit on FAVORABLE 5.4 must be blocked
                        "paragraph_index": 4,
                        "clause_id": "ip_ownership",
                        "target_span": "perpetual, royalty-free",
                        "replacement_span": "limited",
                        "risk_level": "low",
                        "fix_reason": "Should never touch favorable 5.4.",
                    },
                ],
            }
        )

    fixes = _full_document_partner_audit(
        edits,
        para_texts,
        doc,
        pb,
        MockLLMClient(handler=handler),
        party_map=PartyRoleMap(us_labels=["Vendor"], counterparty_labels=["Utility"]),
        untouched_favorable=untouched,
    )
    assert fixes == 4
    by_p = {e.paragraph_index: e for e in edits}
    # 4.4 preserved BOTH prior sentence-1 pro-rata refund AND sentence-2 stale escrow fix
    acc_4_4 = _simulate_accepted_paragraph(
        para_texts[3], by_p[3].target_span, by_p[3].replacement_span
    )
    assert "pro-rata refund of prepaid, unused Fees" in acc_4_4
    assert "escrow verification" not in acc_4_4
    assert "data export in open formats." in acc_4_4
    assert "Partner pre-send audit fix" in by_p[3].internal_comment
    # Caught banner (1), missed 11.2 (5), and table cell
    assert by_p[1].replacement_span == "SECTION 3. FEES, INVOICING, PAYMENT, AND TAXES"
    assert by_p[5].replacement_span == "Vendor-managed AES-256 encryption keys."
    assert by_p[table_cell_idx].replacement_span == "Up to 100 Authorized Users"
    # Never touched favorable 5.4
    assert 4 not in by_p


def test_bracket_placeholder_warning_and_playbook_byok_term_updates() -> None:
    from rulebook.models import SurgicalEdit
    from rulebook.review.redline_agent import _flag_bracket_placeholders

    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="15.2",
            clause_id="governing_law",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Vendor's street address",
            replacement_span="Vendor's Legal Department with email copy to [Vendor Legal Email]",
            internal_comment="Why: Route legal notices to Legal.",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="3.2",
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="Net 90",
            replacement_span="Net 30",
            internal_comment="Why: Standard Net 30.",
        ),
    ]
    _flag_bracket_placeholders(edits)
    assert "[Vendor Legal Email]" in edits[0].internal_comment
    assert "Action needed:" in edits[0].internal_comment
    assert "Action needed:" not in edits[1].internal_comment

    pb_path = Path(__file__).resolve().parents[1] / "runs" / "playbook_mined.yaml"
    if pb_path.exists():
        pb = load_playbook(pb_path)
        by_id = {r.clause_id: r for r in pb.rules}
        priv = by_id["data_privacy_security"]
        term = by_id["term_and_termination"]
        assert "byok" in priv.preferred_position.lower()
        assert any("byok" in w.lower() for w in priv.walk_away_red_lines)
        assert "effective date" in term.preferred_position.lower()
        assert any("production acceptance" in w.lower() for w in term.walk_away_red_lines)
        assert any("discourages" in w.lower() for w in term.walk_away_red_lines)


def test_cleanup_pass_drafting_brackets_orphan_banners_and_playbook_rules(
    tmp_path: Path,
) -> None:
    from rulebook.models import PartyRoleMap, Playbook, PlaybookRule, SurgicalEdit
    from rulebook.review.redline_agent import (
        _flag_bracket_placeholders,
        _full_document_partner_audit,
    )

    edits = [
        SurgicalEdit(
            paragraph_index=0,
            section="D.1",
            clause_id="ai_data_usage",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="D.1 AI Warranty",
            replacement_span="[Deleted]",
            internal_comment="Why: Removed.",
        ),
        SurgicalEdit(
            paragraph_index=1,
            section="D.2",
            clause_id="ai_data_usage",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="D.2 Model Notice",
            replacement_span="[Intentionally Omitted] and [Reserved]",
            internal_comment="Why: Omitted.",
        ),
        SurgicalEdit(
            paragraph_index=2,
            section="15.2",
            clause_id="governing_law",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="notices",
            replacement_span="notices to [Vendor Legal Email]",
            internal_comment="Why: Route notices.",
        ),
    ]
    _flag_bracket_placeholders(edits)
    assert "Action needed:" not in edits[0].internal_comment
    assert "Action needed:" not in edits[1].internal_comment
    assert "[Vendor Legal Email]" in edits[2].internal_comment

    doc_path = tmp_path / "orphan_exhibit.docx"
    build_synthetic_docx(
        doc_path,
        [
            {"text": "EXHIBIT D \u2014 GENERATIVE AI GOVERNANCE RIDER"},
            {"text": "D.1 AI System Designation. The Services are a High-Risk AI System."},
        ],
    )
    doc = parse_docx(doc_path)
    para_texts = {p.index: p.text_original for p in doc.paragraphs}
    existing_edits = [
        SurgicalEdit(
            paragraph_index=1,
            section="D.1",
            clause_id="ai_data_usage",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span=para_texts[1],
            replacement_span="[Deleted]",
            internal_comment="Why: Removed inappropriate AI addendum.",
            risk_level="high",
        )
    ]

    pb = Playbook(
        name="Cleanup Test",
        our_role="vendor",
        rules=[
            PlaybookRule(
                clause_id="ai_data_usage",
                title="Generative AI Governance",
                preferred_position="No customer AI addendum.",
            )
        ],
    )

    def handler(system_prompt: str, user_prompt: str) -> str:
        assert "orphaned standalone Exhibit/Schedule header banner" in system_prompt
        return json.dumps(
            {
                "revisions": [],
                "new_edits": [
                    {
                        "paragraph_index": 0,
                        "clause_id": "ai_data_usage",
                        "target_span": "EXHIBIT D \u2014 GENERATIVE AI GOVERNANCE RIDER",
                        "replacement_span": "",
                        "risk_level": "medium",
                        "external_comment": "Removed Exhibit D header as all clauses in Exhibit D were deleted.",
                        "fix_reason": "Deleted orphaned Exhibit D header after removing all Exhibit D clauses.",
                    }
                ],
            }
        )

    fixes = _full_document_partner_audit(
        existing_edits,
        para_texts,
        doc,
        pb,
        MockLLMClient(handler=handler),
        party_map=PartyRoleMap(us_labels=["Supplier"], counterparty_labels=["Customer"]),
    )
    assert fixes == 1
    by_p = {e.paragraph_index: e for e in existing_edits}
    assert by_p[0].replacement_span == ""

    pb_path = Path(__file__).resolve().parents[1] / "runs" / "playbook_mined.yaml"
    if pb_path.exists():
        mined = load_playbook(pb_path)
        by_id = {r.clause_id: r for r in mined.rules}
        lol = by_id["limitation_of_liability"]
        priv = by_id["data_privacy_security"]
        gov = by_id["governing_law"]
        assert "bounded super-cap" in " ".join(a.max_limit for a in lol.acceptable_range).lower()
        assert "super-cap" in lol.surgical_exemplars[-1].after_span.lower()
        assert "reasonable, documented data-protection grounds" in priv.preferred_position.lower()
        assert any(
            "reasonable, documented data-protection grounds" in a.position.lower()
            for a in priv.acceptable_range
        )
        assert any(
            "california" in a.position.lower() and "cisg" in a.position.lower()
            for a in gov.acceptable_range
        )


def test_review_manifest_surfaces_remaining_invariant_violations(tmp_path: Path) -> None:
    """WC-50: a remaining inverted super-cap lands on the manifest as a hard gate.

    Mirrors the Capital One live-test finding: an edit capping the
    exceptions paragraph at $1M under an existing $2M general cap must
    surface in ``manifest.invariant_violations`` (and keep its Word
    comment warning), not only in comment text.
    """
    incoming = tmp_path / "caps.docx"
    redlined = tmp_path / "caps_AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [
            {
                "text": 'This Agreement is entered into by Alpha Software ("Provider") and Client Co. ("Customer").'
            },
            {"text": "17.2 Aggregate liability shall not exceed Two Million Dollars ($2,000,000)."},
            {
                "text": (
                    "17.3 Limitation of Liability Exceptions. The limitations in Sections 17.1 and 17.2 "
                    "shall not apply to willful misconduct, subject to a super-cap of Five Million "
                    "Dollars ($5,000,000)."
                )
            },
        ],
    )
    playbook = load_playbook(
        Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    )

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        evals = []
        if "$5,000,000" in user_prompt:
            evals.append(
                {
                    "paragraph_index": 2,
                    "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                    "target_span": "$5,000,000",
                    "replacement_span": "$1,000,000",
                    "risk_level": "critical",
                    "internal_why": "Cap the indemnification exceptions.",
                    "internal_precedent": "SyntheticDeal (Limitation of Liability) - bounded super-cap.",
                    "external_rationale": "A defined super-cap keeps exposure predictable.",
                    "rationale": "Bound the exceptions cap.",
                }
            )
        return json.dumps({"evaluations": evals})

    manifest = review_document(
        str(incoming),
        str(redlined),
        playbook,
        MockLLMClient(handler=mock_handler),
    )
    kinds = {v.kind for v in manifest.invariant_violations}
    assert "inverted_super_cap" in kinds
    violation = next(v for v in manifest.invariant_violations if v.kind == "inverted_super_cap")
    assert violation.paragraph_indices == [1, 2]
    assert "$2,000,000" in violation.detail
    assert "$1,000,000" in violation.detail
    # The Word comment warning is preserved alongside the structured field.
    assert any(
        "Warning:" in rec.edit.internal_comment
        and "Inverted liability cap" in rec.edit.internal_comment
        for rec in manifest.records
    )
