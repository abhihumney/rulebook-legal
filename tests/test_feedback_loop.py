"""Tests for Closed-Loop Feedback Analyzer and Human-Approved Playbook PR Engine."""

from __future__ import annotations

from pathlib import Path

import pytest

from rulebook.models import ClauseDisposition, FeedbackClassification, SurgicalEdit
from rulebook.ooxml.redliner import apply_surgical_redlines
from rulebook.playbook.pr_engine import LockedRuleError, apply_playbook_pr
from rulebook.playbook.store import RulebookDB, load_playbook, save_playbook
from rulebook.review.feedback import analyze_feedback
from tests.conftest import build_synthetic_docx


def test_closed_loop_feedback_generates_and_applies_human_approved_prs(tmp_path: Path) -> None:
    playbook_path = tmp_path / "playbook.yaml"
    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    pb = load_playbook(sample)
    save_playbook(pb, playbook_path)

    db = RulebookDB(tmp_path / "rulebook.db")

    # Deal 1 & Deal 2: AI suggests Net-30 over Net-45, lawyer rejects twice -> triggers PR!
    # Also on Deal 2, lawyer refines liability wording (ACCEPTED_MODIFIED) and adds a missed governing law edit.
    for deal_idx, (deal_name, modify_extra) in enumerate(
        [("DealOne", False), ("DealTwo", True)], start=1
    ):
        v0 = tmp_path / f"{deal_name}_v0.docx"
        ai_v1 = tmp_path / f"{deal_name}_AI_v1.docx"
        lawyer_v2 = tmp_path / f"{deal_name}_Lawyer_v2.docx"

        build_synthetic_docx(
            v0,
            [
                {
                    "text": "2. Payment Terms. Customer shall pay invoices within forty-five (45) days of receipt."
                },
                {
                    "text": "9. Liability. Provider's liability under this Agreement shall be unlimited."
                },
                {"text": "11. Governing Law. This Agreement is governed by the laws of France."},
            ],
        )

        edits = [
            SurgicalEdit(
                paragraph_index=0,
                clause_id="payment_terms",
                disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                target_span="forty-five (45) days",
                replacement_span="thirty (30) days",
                internal_comment="[INTERNAL] Standard is Net-30.",
            ),
            SurgicalEdit(
                paragraph_index=1,
                clause_id="limitation_of_liability",
                disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                target_span="shall be unlimited",
                replacement_span="shall not exceed 12 months fees",
                internal_comment="[INTERNAL] Cap at 12 months.",
            ),
        ]
        manifest = apply_surgical_redlines(v0, ai_v1, edits)

        if not modify_extra:
            build_synthetic_docx(
                lawyer_v2,
                [
                    # Rejected payment edit (kept 45 days)
                    {
                        "text": "2. Payment Terms. Customer shall pay invoices within forty-five (45) days of receipt."
                    },
                    # Accepted liability edit as-is
                    {
                        "text": "9. Liability. Provider's liability under this Agreement shall not exceed 12 months fees."
                    },
                    {
                        "text": "11. Governing Law. This Agreement is governed by the laws of France."
                    },
                ],
            )
        else:
            build_synthetic_docx(
                lawyer_v2,
                [
                    # Rejected payment edit a 2nd time
                    {
                        "text": "2. Payment Terms. Customer shall pay invoices within forty-five (45) days of receipt."
                    },
                    # Accepted with tighter lawyer modification
                    {
                        "text": "9. Liability. Provider's liability under this Agreement shall not exceed fees paid in the prior twelve (12) months."
                    },
                    # Missed clause fixed by lawyer
                    {
                        "text": "11. Governing Law. This Agreement is governed by the laws of the State of Delaware."
                    },
                ],
            )

        items, prs = analyze_feedback(
            v0,
            ai_v1,
            manifest,
            lawyer_v2,
            pb,
            db=db,
            deal_name=deal_name,
            deal_value=150000,
            repeat_threshold=2,
        )

        if deal_idx == 1:
            assert any(
                i.classification.value == "REJECTED" and i.rule_id == "payment_terms" for i in items
            )
            assert any(
                i.classification.value == "ACCEPTED_AS_IS"
                and i.rule_id == "limitation_of_liability"
                for i in items
            )
            # Single rejection must NOT trigger fallback PR (anti-poisoning)
            assert not any(pr.change_type == "add_acceptable_fallback" for pr in prs)
        else:
            assert any(
                i.classification.value == "ACCEPTED_MODIFIED"
                and i.rule_id == "limitation_of_liability"
                for i in items
            )
            assert any(
                i.classification.value == "LAWYER_ADDED_MISSED" and i.rule_id == "governing_law"
                for i in items
            )
            fallback_prs = [pr for pr in prs if pr.change_type == "add_acceptable_fallback"]
            assert len(fallback_prs) == 1
            assert fallback_prs[0].rule_id == "payment_terms"
            assert fallback_prs[0].status == "pending"

            # Playbook file on disk is still untouched until human approval!
            disk_pb = load_playbook(playbook_path)
            pay_rule_before = next(r for r in disk_pb.rules if r.clause_id == "payment_terms")
            bands_before = len(pay_rule_before.acceptable_range)

            # Approve the PR
            updated_pb = apply_playbook_pr(disk_pb, fallback_prs[0])
            save_playbook(updated_pb, playbook_path)
            pay_rule_after = next(
                r for r in load_playbook(playbook_path).rules if r.clause_id == "payment_terms"
            )
            assert len(pay_rule_after.acceptable_range) == bands_before + 1

    # Verify locked rule guard (`ip_ownership` has lock_state: locked in sample_playbook.yaml)
    from rulebook.models import PlaybookPR

    locked_pr = PlaybookPR(
        pr_id="pr-locked-test",
        created_at="2026-12-04T00:00:00Z",
        rule_id="ip_ownership",
        change_type="add_acceptable_fallback",
        summary="Attempt to alter locked rule",
        proposed_patch={"condition": "any", "position": "Assign IP"},
    )
    with pytest.raises(LockedRuleError):
        apply_playbook_pr(pb, locked_pr)

    db.close()


def test_feedback_clusters_prs_by_rule_and_theme_and_deduplicates(tmp_path: Path) -> None:
    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    pb = load_playbook(sample)
    db = RulebookDB(tmp_path / "cluster.db")

    v0 = tmp_path / "v0.docx"
    ai_v1 = tmp_path / "ai_v1.docx"
    lawyer_v2 = tmp_path / "lawyer_v2.docx"

    paras_v0 = [
        {"text": "2.1. Customer shall pay invoices within sixty (60) days of receipt."},
        {"text": "2.2. Customer shall pay undisputed invoice amounts within forty-five (45) days."},
        {"text": "2.3. Payment is due within ninety (90) days after invoice delivery."},
        {"text": "2.4. All fees exclude applicable sales taxes and withholding taxes."},
        {"text": "2.5. Provider is responsible for reasonable travel expenses and taxes."},
        {"text": '1.1. "Affiliate" means any entity controlling or controlled by a party.'},
        {"text": '1.2. "Authorized User" means employees authorized to access the platform.'},
        {"text": '1.3. "Documentation" means user guides provided with the service.'},
    ]
    paras_lawyer = [
        {"text": "2.1. Customer shall pay invoices within thirty (30) days of receipt."},
        {"text": "2.2. Customer shall pay undisputed invoice amounts within thirty (30) days."},
        {"text": "2.3. Payment is due within thirty (30) days after invoice delivery."},
        {"text": "2.4. Customer shall pay all applicable sales taxes and VAT withholding."},
        {"text": "2.5. Customer reimburses pre-approved travel expenses and applicable taxes."},
        {
            "text": '1.1. "Affiliate" means any entity directly controlling or controlled by a party.'
        },
        {
            "text": '1.2. "Authorized User" means employees and contractors authorized to access the platform.'
        },
        {"text": '1.3. "Documentation" means written user guides provided with the service.'},
    ]
    build_synthetic_docx(v0, paras_v0)
    build_synthetic_docx(lawyer_v2, paras_lawyer)
    manifest = apply_surgical_redlines(v0, ai_v1, [])

    items, prs = analyze_feedback(
        v0,
        ai_v1,
        manifest,
        lawyer_v2,
        pb,
        db=db,
        deal_name="ClusterDeal",
    )
    assert len(items) == 8
    # 8 missed paragraphs collapse into 3 (rule_id, theme) clusters:
    # (payment_terms, payment_window)=3, (definitions, definitions)=3, (payment_terms, taxes_and_expenses)=2
    assert len(prs) == 3
    counts = sorted((pr.rule_id, pr.theme, pr.evidence_count) for pr in prs)
    assert counts == [
        ("definitions", "definitions", 3),
        ("payment_terms", "payment_window", 3),
        ("payment_terms", "taxes_and_expenses", 2),
    ]
    # Sorted descending by evidence_count
    assert prs[0].evidence_count == 3
    assert prs[-1].evidence_count == 2

    # Approving a clustered add_new_rule PR (definitions) succeeds cleanly
    updated = apply_playbook_pr(pb, next(p for p in prs if p.rule_id == "definitions"))
    assert any(r.clause_id == "definitions" for r in updated.rules)
    db.close()


def test_llm_client_usage_telemetry_across_providers() -> None:
    from rulebook.config import RulebookSettings
    from rulebook.llm.client import HTTPXLLMClient, estimate_cost_usd

    assert estimate_cost_usd("openrouter", "google/gemini-4-hydrogen", 1_000_000, 1_000_000) == (
        9.0,
        "estimated_table",
    )

    or_settings = RulebookSettings.model_construct(
        provider="openrouter", model="google/gemini-4-hydrogen"
    )
    or_client = HTTPXLLMClient(or_settings)
    or_client._record_usage(
        {
            "usage": {
                "prompt_tokens": 1200,
                "completion_tokens": 300,
                "total_tokens": 1500,
                "cost": 0.00075,
                "completion_tokens_details": {"reasoning_tokens": 50},
            }
        },
        "openrouter",
    )
    u1 = or_client.get_usage()
    assert u1.calls == 1
    assert u1.prompt_tokens == 1200
    assert u1.completion_tokens == 300
    assert u1.reasoning_tokens == 50
    assert u1.estimated_cost_usd == 0.00075
    assert u1.cost_source == "provider_reported"

    gem_settings = RulebookSettings.model_construct(provider="gemini", model="gemini-2.5-flash")
    gem_client = HTTPXLLMClient(gem_settings)
    gem_client._record_usage(
        {
            "usageMetadata": {
                "promptTokenCount": 1_000_000,
                "candidatesTokenCount": 1_000_000,
                "totalTokenCount": 2_000_000,
            }
        },
        "gemini",
    )
    u2 = gem_client.get_usage()
    assert u2.cost_source == "estimated_table"
    assert u2.estimated_cost_usd == 0.75  # 0.15 in + 0.60 out

    ollama_settings = RulebookSettings.model_construct(provider="ollama", model="llama3.1")
    ollama_client = HTTPXLLMClient(ollama_settings)
    ollama_client._record_usage(
        {"usage": {"prompt_tokens": 500, "completion_tokens": 100}}, "ollama"
    )
    u3 = ollama_client.get_usage()
    assert u3.estimated_cost_usd == 0.0
    assert u3.cost_source == "estimated_table"


def test_semantic_similarity_noise_detection_and_plain_english_summaries() -> None:
    from rulebook.playbook.pr_similarity import (
        are_semantically_similar,
        build_plain_english_summary,
        build_proposed_change_description,
        is_degenerate_pr_noise,
    )

    assert are_semantically_similar(
        "Provider shall notify Customer within 24 hours of any suspected security incident.",
        "Provider shall notify Customer within 72 hours after confirming a security breach.",
        "Vendor must give notice within 12 hours of any suspected unauthorized access.",
        "Vendor must give notice within seventy-two (72) hours upon confirming a Security Incident.",
        theme_a="breach_notification",
        theme_b="breach_notification",
        rule_id="data_privacy_security",
    )
    assert not are_semantically_similar(
        "Customer shall pay invoices within 60 days.",
        "Customer shall pay invoices within 30 days.",
        "Provider shall notify Customer within 24 hours of any breach.",
        "Provider shall notify Customer within 72 hours after confirming a breach.",
        theme_a="payment_window",
        theme_b="breach_notification",
        rule_id="general",
    )

    assert is_degenerate_pr_noise("6. Confidentiality.", "", "add_surgical_exemplar") is True
    assert (
        is_degenerate_pr_noise(
            "Supplier maintains SOC 2 Type II safeguards.",
            "8. Indemnities.",
            "add_surgical_exemplar",
        )
        is True
    )
    assert (
        is_degenerate_pr_noise(
            "3. Technical Support, Maintenance.",
            "1.11 Use Restrictions. Customer will not reverse engineer.",
            "add_surgical_exemplar",
        )
        is True
    )
    assert (
        is_degenerate_pr_noise(
            "are fit",
            "5.3. Customer shall pay within thirty (30) days of invoice.",
            "add_surgical_exemplar",
        )
        is True
    )
    assert (
        is_degenerate_pr_noise(
            "14.14. In the event Customer seeks injunctive relief.",
            "Example Corp.",
            "add_surgical_exemplar",
        )
        is True
    )
    assert (
        is_degenerate_pr_noise(
            "b) Problem Severity Levels...",
            "IN WITNESS WHEREOF, the Parties hereto...",
            "add_surgical_exemplar",
        )
        is True
    )
    assert (
        is_degenerate_pr_noise(
            "invoices within ninety (90) days",
            "invoices within thirty (30) days",
            "add_surgical_exemplar",
        )
        is False
    )

    # Word-boundary theme matching: "Services-related" must NOT trigger "late"
    from rulebook.models import FeedbackItem
    from rulebook.playbook.pr_similarity import truncate_on_word_boundary
    from rulebook.review.feedback import _extract_feedback_theme

    svc_item = FeedbackItem(
        rule_id="payment_terms",
        paragraph_index=0,
        classification=FeedbackClassification.ACCEPTED_MODIFIED,
        ai_target_span="Supplier shall provide Services-related maintenance and support.",
        lawyer_final_text="Supplier shall provide SaaS maintenance and support.",
    )
    assert _extract_feedback_theme(svc_item) != "late_fees_interest"

    trunc = truncate_on_word_boundary("alpha beta gamma delta epsilon", 18)
    assert trunc.endswith("...")
    assert "eps" not in trunc

    summary = build_plain_english_summary(
        "data_privacy_security",
        "breach_notification",
        "add_surgical_exemplar",
        3,
        ["Northstar", "Apex", "Beacon"],
    )
    assert "data_privacy_security" not in summary
    assert "breach_notification" not in summary
    assert "surgical exemplar" not in summary.lower()
    assert "Data Privacy & Security" in summary

    desc = build_proposed_change_description(
        "payment_terms",
        "payment_window",
        "add_acceptable_fallback",
        {"condition": "deal_value >= 150000", "position": "Net 45"},
    )
    assert "payment_terms" not in desc
    assert "$150,000+" in desc


def test_auto_accept_three_distinct_deals_locked_guard_and_surgical_revert(
    tmp_path: Path,
) -> None:
    from rulebook.models import FallbackBand, PlaybookPR
    from rulebook.playbook.pr_engine import maybe_auto_accept_prs, revert_playbook_pr

    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    pb = load_playbook(sample)
    pb_path = tmp_path / "playbook.yaml"
    save_playbook(pb, pb_path)
    db = RulebookDB(tmp_path / "auto.db")

    # 1. Single deal with evidence_count=4 must NOT auto-accept
    single_deal_pr = PlaybookPR(
        pr_id="pr-single-deal",
        created_at="2026-12-08T00:00:00Z",
        rule_id="payment_terms",
        theme="payment_window",
        change_type="add_surgical_exemplar",
        summary="Single deal repeated edits",
        proposed_patch={
            "before_span": "ninety (90) days",
            "after_span": "forty-five (45) days",
            "source_deal": "Northstar",
        },
        supporting_deals=["Northstar"],
        evidence_count=4,
    )
    db.save_pr(single_deal_pr)
    pb, auto_1 = maybe_auto_accept_prs(pb, [single_deal_pr], db, playbook_path=pb_path, threshold=3)
    assert auto_1 == []
    assert single_deal_pr.status == "pending"

    # 2. Locked rule (`ip_ownership`) seen >= 3 distinct deals must NOT auto-accept
    locked_pr = PlaybookPR(
        pr_id="pr-locked-3x",
        created_at="2026-12-08T00:01:00Z",
        rule_id="ip_ownership",
        theme="license_scope",
        change_type="add_acceptable_fallback",
        summary="Locked rule fallback",
        proposed_patch={"condition": "any", "position": "Escrow source code"},
        supporting_deals=["DealA", "DealB", "DealC"],
        evidence_count=3,
    )
    db.save_pr(locked_pr)
    pb, auto_2 = maybe_auto_accept_prs(pb, [locked_pr], db, playbook_path=pb_path, threshold=3)
    assert auto_2 == []
    assert locked_pr.status == "pending"

    # 3. Unlocked rule seen >= 3 distinct deals auto-accepts and persists to playbook.yaml
    multi_deal_pr = PlaybookPR(
        pr_id="pr-auto-3x",
        created_at="2026-12-08T00:02:00Z",
        rule_id="payment_terms",
        theme="payment_window",
        change_type="add_acceptable_fallback",
        summary="Net 45 fallback",
        proposed_patch={
            "condition": "deal_value >= 150000",
            "position": "Net 45 from invoice date",
            "max_limit": "Net 45",
        },
        supporting_deals=["DealA", "DealB", "DealC"],
        evidence_count=3,
    )
    db.save_pr(multi_deal_pr)
    pb, auto_3 = maybe_auto_accept_prs(pb, [multi_deal_pr], db, playbook_path=pb_path, threshold=3)
    assert len(auto_3) == 1
    assert multi_deal_pr.status == "auto_accepted"
    assert multi_deal_pr.auto_accepted is True

    disk_pb = load_playbook(pb_path)
    pay_rule = next(r for r in disk_pb.rules if r.clause_id == "payment_terms")
    assert any(b.position == "Net 45 from invoice date" for b in pay_rule.acceptable_range)

    # Simulate counsel manually adding another fallback AFTER auto-accept; revert must remove ONLY the PR's item
    pay_rule.acceptable_range.append(FallbackBand(condition="any", position="Manual Counsel Band"))
    reverted_pb = revert_playbook_pr(disk_pb, multi_deal_pr)
    db.save_pr(multi_deal_pr)
    save_playbook(reverted_pb, pb_path)
    pay_after = next(r for r in load_playbook(pb_path).rules if r.clause_id == "payment_terms")
    assert not any(b.position == "Net 45 from invoice date" for b in pay_after.acceptable_range)
    assert any(b.position == "Manual Counsel Band" for b in pay_after.acceptable_range)
    assert multi_deal_pr.status == "dismissed"
    assert multi_deal_pr.dismiss_reason == "Reverted by counsel"

    # 4. Anti-zombie guard: same pattern must NOT re-auto-accept after revert
    zombie_pr = PlaybookPR(
        pr_id="pr-zombie",
        created_at="2026-12-08T00:05:00Z",
        rule_id="payment_terms",
        theme="payment_window",
        change_type="add_acceptable_fallback",
        summary="Net 45 fallback again",
        proposed_patch={
            "condition": "deal_value >= 150000",
            "position": "Net 45 from invoice date",
            "max_limit": "Net 45",
        },
        supporting_deals=["DealA", "DealB", "DealC", "DealD"],
        evidence_count=4,
    )
    db.save_pr(zombie_pr)
    pb, auto_4 = maybe_auto_accept_prs(
        reverted_pb, [zombie_pr], db, playbook_path=pb_path, threshold=3
    )
    assert auto_4 == []
    assert zombie_pr.status == "pending"
    db.close()


def test_consolidate_prs_merges_paraphrased_duplicates_and_cleans_noise(tmp_path: Path) -> None:
    from rulebook.models import PlaybookPR
    from rulebook.review.feedback import consolidate_prs

    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    pb = load_playbook(sample)
    pb_path = tmp_path / "playbook.yaml"
    save_playbook(pb, pb_path)
    db = RulebookDB(tmp_path / "consolidate.db")

    for i, (deal, before, after) in enumerate(
        [
            (
                "Alpha_MSA",
                "Provider shall notify Customer within 24 hours of any suspected security incident.",
                "Provider shall notify Customer within 72 hours after confirming a Security Incident.",
            ),
            (
                "Beta_MSA",
                "Vendor shall notify Client within twelve (12) hours of any suspected security breach.",
                "Vendor shall notify Client within seventy-two (72) hours upon confirming a breach.",
            ),
            (
                "Gamma_MSA",
                "Supplier must give notice within 24 hours of suspected unauthorized access.",
                "Supplier must give notice within 72 hours after confirming unauthorized access.",
            ),
        ]
    ):
        db.save_pr(
            PlaybookPR(
                pr_id=f"pr-dup-{i}",
                created_at=f"2026-12-08T00:0{i}:00Z",
                rule_id="data_privacy_security",
                theme="",
                change_type="add_surgical_exemplar",
                summary=f"Counsel refined AI wording on 'data_privacy_security' in '{deal}'. Propose adding lawyer phrasing as a surgical exemplar.",
                proposed_patch={"before_span": before, "after_span": after, "source_deal": deal},
                supporting_deals=[deal],
                evidence_count=1,
            )
        )

    db.save_pr(
        PlaybookPR(
            pr_id="pr-noise-1",
            created_at="2026-12-08T00:04:00Z",
            rule_id="general",
            theme="",
            change_type="add_surgical_exemplar",
            summary="Noisy heading",
            proposed_patch={"before_span": "6. Confidentiality.", "after_span": ""},
            supporting_deals=["Alpha_MSA"],
            evidence_count=1,
        )
    )

    res = consolidate_prs(db, pb, playbook_path=pb_path, auto_accept_threshold=3)
    assert res["before_count"] == 4
    assert res["cleaned_noise_count"] == 1
    assert res["merged_count"] == 2
    assert res["auto_accepted_count"] == 1
    assert res["after_count"] == 0

    auto_list = db.list_prs(status="auto_accepted")
    assert len(auto_list) == 1
    assert auto_list[0].evidence_count == 3
    assert len(auto_list[0].supporting_deals) == 3
    assert "surgical exemplar" not in auto_list[0].summary.lower()
    assert "data_privacy_security" not in auto_list[0].summary
    assert (
        len(
            next(
                r for r in load_playbook(pb_path).rules if r.clause_id == "data_privacy_security"
            ).surgical_exemplars
        )
        >= 1
    )
    db.close()


def test_analyze_feedback_monotonic_alignment_handles_shifted_paragraphs(tmp_path: Path) -> None:
    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
    pb = load_playbook(sample)

    v0 = tmp_path / "v0.docx"
    ai_v1 = tmp_path / "ai_v1.docx"
    lawyer_v2 = tmp_path / "lawyer_v2.docx"

    build_synthetic_docx(
        v0,
        [
            {"text": "1. Scope. Provider shall deliver the hosted SaaS platform."},
            {
                "text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days of receipt."
            },
            {"text": "3. Confidentiality. Each party shall protect Confidential Information."},
        ],
    )
    edits = [
        SurgicalEdit(
            paragraph_index=1,
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="ninety (90) days",
            replacement_span="thirty (30) days",
        )
    ]
    manifest = apply_surgical_redlines(v0, ai_v1, edits)

    # Lawyer inserts an extra recital/paragraph at the top, shifting Payment Terms from index 1 -> 2
    build_synthetic_docx(
        lawyer_v2,
        [
            {"text": "RECITALS: The parties enter into this Agreement as of the Effective Date."},
            {"text": "1. Scope. Provider shall deliver the hosted SaaS platform."},
            {
                "text": "2. Payment Terms. Customer shall pay invoices within forty-five (45) days of receipt."
            },
            {"text": "3. Confidentiality. Each party shall protect Confidential Information."},
        ],
    )

    items, prs = analyze_feedback(
        v0,
        ai_v1,
        manifest,
        lawyer_v2,
        pb,
        deal_name="ShiftedDeal",
    )
    pay_items = [i for i in items if i.rule_id == "payment_terms"]
    assert len(pay_items) == 1
    assert pay_items[0].classification == FeedbackClassification.ACCEPTED_MODIFIED
    assert "forty-five (45)" in pay_items[0].lawyer_final_text
    assert "ninety (90)" in pay_items[0].ai_target_span
    assert not any("RECITALS" in p.summary or "RECITALS" in str(p.proposed_patch) for p in prs)
