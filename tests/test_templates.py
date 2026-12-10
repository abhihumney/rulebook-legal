"""Tests for Template Onboarding, 5-gram fingerprinting, silent-edit detection, and Day-1 seeding."""

from __future__ import annotations

import json
from pathlib import Path

from rulebook.corpus.templates import (
    build_template_profile,
    detect_silent_template_edits,
    enrich_playbook_with_template,
    match_document_to_templates,
    seed_playbook_from_template,
)
from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition
from rulebook.ooxml.parser import parse_docx
from rulebook.playbook.store import RulebookDB, load_playbook
from rulebook.review.redline_agent import review_document
from tests.conftest import build_synthetic_docx


def test_template_fingerprinting_distinguishes_our_paper_vs_customer_paper(
    tmp_path: Path,
) -> None:
    tpl_path = tmp_path / "our_template.docx"
    our_clean = tmp_path / "our_clean_modified.docx"
    cust_paper = tmp_path / "customer_paper.docx"

    tpl_paras = [
        {
            "text": 'This Software as a Service Agreement is entered into by Alpha Software ("Provider") and Customer.'
        },
        {
            "text": "2. Payment Terms. Customer shall pay all undisputed invoices within thirty (30) days of invoice date."
        },
        {
            "text": "5. Confidentiality. Each party shall keep Confidential Information strictly confidential and use reasonable care."
        },
        {
            "text": "9. Limitation of Liability. Neither party shall be liable for consequential damages and aggregate liability shall not exceed twelve (12) months of fees."
        },
    ]
    build_synthetic_docx(tpl_path, tpl_paras)

    # Counterparty modified only Payment Terms (thirty -> ninety) with Track Changes OFF.
    our_modified_paras = list(tpl_paras)
    our_modified_paras[1] = {
        "text": "2. Payment Terms. Customer shall pay all undisputed invoices within ninety (90) days of invoice date."
    }
    build_synthetic_docx(our_clean, our_modified_paras)

    # Completely different Customer Paper draft.
    build_synthetic_docx(
        cust_paper,
        [
            {"text": "Master Services Agreement between Beta Corp and Vendor Inc."},
            {"text": "Billing is Net 60 from acceptance of deliverables on a quarterly basis."},
            {"text": "Vendor carries full uncapped liability for all direct and indirect losses."},
        ],
    )

    profile = build_template_profile(tpl_path, name="Standard SaaS Template")
    assert len(profile.clauses) == 4
    assert len(profile.shingles) > 20

    matched_our, sim_our = match_document_to_templates(parse_docx(our_clean), [profile])
    assert matched_our is not None
    assert matched_our.name == "Standard SaaS Template"
    assert sim_our > 0.7

    matched_cust, sim_cust = match_document_to_templates(parse_docx(cust_paper), [profile])
    assert matched_cust is None
    assert sim_cust < 0.2


def test_silent_edit_detection_and_review_without_track_changes(
    tmp_path: Path,
) -> None:
    tpl_path = tmp_path / "our_template.docx"
    incoming_silent = tmp_path / "counterparty_silent_edits.docx"
    ai_out = tmp_path / "AI_v1.docx"

    tpl_paras = [
        {
            "text": 'This Agreement is entered into by Alpha Software ("Provider") and Client Co. ("Customer").'
        },
        {
            "text": "2. Payment Terms. Customer shall pay all undisputed invoices within thirty (30) days of receipt."
        },
        {
            "text": "9. Limitation of Liability. Provider's aggregate liability shall not exceed twelve (12) months of fees paid."
        },
    ]
    build_synthetic_docx(tpl_path, tpl_paras)

    # Counterparty turned OFF Track Changes and silently changed Net 30 -> Net 90!
    silent_paras = list(tpl_paras)
    silent_paras[1] = {
        "text": "2. Payment Terms. Customer shall pay all undisputed invoices within ninety (90) days of receipt."
    }
    build_synthetic_docx(incoming_silent, silent_paras)

    profile = build_template_profile(tpl_path, name="Standard SaaS Template")
    silent_map = detect_silent_template_edits(parse_docx(incoming_silent), profile)
    assert list(silent_map.keys()) == [1]
    assert "thirty (30) days" in silent_map[1][0]

    db = RulebookDB(tmp_path / "rulebook.db")
    db.save_template(profile)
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
                    "target_span": "ninety (90) days",
                    "replacement_span": "thirty (30) days",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        # Untouched Liability paragraph must NOT be sent for evaluation
        assert "aggregate liability" not in user_prompt
        assert "thirty (30) days" in user_prompt
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "ninety (90) days",
                        "replacement_span": "thirty (30) days",
                        "risk_level": "high",
                        "internal_why": "Counterparty silently extended Net-30 to Net-90 without Track Changes.",
                        "internal_precedent": "Standard SaaS Template - baseline Net-30.",
                        "external_rationale": "Restoring our standard Net-30 payment window.",
                    }
                ]
            }
        )

    manifest = review_document(
        str(incoming_silent),
        str(ai_out),
        playbook,
        MockLLMClient(handler=mock_handler),
        db=db,
        paper_type="auto",
    )
    assert manifest.paper_type == "our_paper"
    assert manifest.matched_template == "Standard SaaS Template"
    assert manifest.template_similarity > 0.7
    assert len(manifest.records) == 1
    assert "thirty (30) days" in parse_docx(ai_out).paragraphs[1].text_accepted
    db.close()


def test_enrich_playbook_with_template_and_day1_cold_start_seeding(
    tmp_path: Path,
) -> None:
    tpl_path = tmp_path / "our_template.docx"
    build_synthetic_docx(
        tpl_path,
        [
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within thirty (30) days."
            },
            {
                "text": "9. Limitation of Liability. Provider's aggregate liability shall not exceed twelve (12) months of fees."
            },
        ],
    )
    profile = build_template_profile(tpl_path, name="Day-1 SaaS Template", our_role="vendor")

    # 1. Deterministic enrichment of an existing playbook
    pb = load_playbook(Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml")
    enriched = enrich_playbook_with_template(pb, profile)
    pay_rule = next(r for r in enriched.rules if r.clause_id == "payment_terms")
    assert "thirty (30) days" in pay_rule.standard_language

    # 2. Day-1 cold-start seeding from template with zero historical deals
    def mock_seed(system_prompt: str, user_prompt: str) -> str:
        return json.dumps(
            {
                "rules": [
                    {
                        "clause_id": "payment_terms",
                        "title": "Payment Terms",
                        "preferred_position": "Net 30 days on undisputed invoices.",
                        "favorable_direction": "Shorter payment windows (< 30 days).",
                        "walk_away_red_lines": ["Net 90+ without approval"],
                    },
                    {
                        "clause_id": "limitation_of_liability",
                        "title": "Limitation of Liability",
                        "preferred_position": "Cap aggregate liability at 12 months of fees.",
                        "favorable_direction": "Lower cap (< 12 months).",
                        "walk_away_red_lines": ["Unlimited liability"],
                    },
                ]
            }
        )

    seeded = seed_playbook_from_template(profile, MockLLMClient(handler=mock_seed))
    assert len(seeded.rules) == 2
    assert all(r.lock_state == "draft" for r in seeded.rules)
    assert "thirty (30) days" in seeded.rules[0].standard_language


def test_template_sqlite_crud_roundtrip(tmp_path: Path) -> None:
    tpl_path = tmp_path / "tpl.docx"
    build_synthetic_docx(
        tpl_path,
        [{"text": "2. Payment Terms. Customer shall pay invoices within thirty (30) days."}],
    )
    profile = build_template_profile(tpl_path, name="SaaS Master Template")
    db = RulebookDB(tmp_path / "db.sqlite")
    db.save_template(profile)

    listed = db.list_templates()
    assert len(listed) == 1
    assert listed[0].template_id == profile.template_id
    assert listed[0].name == "SaaS Master Template"

    fetched = db.get_template(profile.template_id)
    assert fetched is not None
    assert fetched.shingles == profile.shingles

    assert db.delete_template(profile.template_id) is True
    assert db.list_templates() == []
    db.close()
