"""Offline tests for Option A: 5-Minute Customer Onboarding & 20-Clause Cold-Start SaaS Playbook."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.corpus.onboarding import (
    determine_onboarding_tier,
    ingest_onboarding_documents,
    normalize_deal_stem,
)
from rulebook.corpus.trajectory import classify_clause_topic, merge_playbooks
from rulebook.llm.client import MockLLMClient
from rulebook.models import (
    ClauseDisposition,
    CompanyProfile,
    FallbackBand,
    OnboardingDocument,
    Playbook,
    PlaybookRule,
    PrecedentRef,
    SurgicalEdit,
)
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.redliner import apply_surgical_redlines
from rulebook.playbook.baseline import (
    COLD_START_CLAUSE_IDS,
    apply_profile_to_playbook,
    build_cold_start_playbook,
)
from rulebook.playbook.store import RulebookDB, load_playbook
from rulebook.review.redline_agent import BRACKET_PLACEHOLDER_RE, review_document
from tests.conftest import build_synthetic_docx


def _sample_profile(role: str = "vendor") -> CompanyProfile:
    return CompanyProfile(
        company_legal_name="Northstar Cloud, Inc.",
        our_role="customer" if role == "customer" else "vendor",
        legal_notice_email="legal@northstar-example.com",
        preferred_governing_law="Delaware",
        acceptable_venues=["California", "New York"],
        exclude_un_cisg=True,
        liability_cap="1x 12-month fees",
        super_cap="3x 12-month fees (max $1M) for security/indemnity",
        insurance_cgl_limit="$1M per occurrence / $2M aggregate",
        insurance_cyber_eo_limit="$5M Cyber & Tech E&O",
        payment_terms_preferred="Net 30",
        payment_terms_fallback="Net 60",
        billing_cadence="Annual in advance",
        security_certifications=["SOC 2 Type II", "ISO 27001"],
        no_llm_training_on_customer_data=True,
        retain_anonymized_telemetry=True,
        sla_uptime="99.95%",
        support_response_standard="4 business hours",
        support_response_paid="1 hour (Paid Platinum)",
        sla_credit_cap="10%–25% of monthly subscription fees",
    )


def test_company_profile_and_onboarding_docs_sqlite_roundtrip(tmp_path: Path) -> None:
    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        assert db.get_company_profile() is None
        profile = _sample_profile()
        db.save_company_profile(profile)
        loaded = db.get_company_profile()
        assert loaded is not None
        assert loaded.company_legal_name == "Northstar Cloud, Inc."
        assert loaded.legal_notice_email == "legal@northstar-example.com"
        assert loaded.acceptable_venues == ["California", "New York"]

        db.save_onboarding_doc(
            OnboardingDocument(
                doc_id="ob-old",
                filename="BetaCorp_MSA_2024-03-10.docx",
                doc_kind="deal",
                deal_name="Betacorp",
                parsed_date="2024-03-10",
                clause_count=12,
                created_at="2026-01-01T00:00:00Z",
            )
        )
        db.save_onboarding_doc(
            OnboardingDocument(
                doc_id="ob-new",
                filename="GammaCorp_MSA_2026-02-15.docx",
                doc_kind="deal",
                deal_name="Gammacorp",
                parsed_date="2026-02-15",
                clause_count=15,
                comment_count=4,
                created_at="2026-01-01T00:00:00Z",
            )
        )
        docs = db.list_onboarding_docs()
        assert [d.doc_id for d in docs] == ["ob-new", "ob-old"]
        assert docs[0].comment_count == 4
        assert docs[1].comment_count == 0
        assert db.delete_onboarding_doc("ob-old") is True
        assert [d.doc_id for d in db.list_onboarding_docs()] == ["ob-new"]
    finally:
        db.close()


def test_cold_start_20_clause_playbook_parameterized_and_placeholder_free() -> None:
    for role in ("vendor", "customer"):
        profile = _sample_profile(role=role)
        pb = build_cold_start_playbook(profile)
        assert pb.our_role == role
        assert len(pb.rules) == 20
        assert tuple(r.clause_id for r in pb.rules) == COLD_START_CLAUSE_IDS

        by_id = {r.clause_id: r for r in pb.rules}
        assert "legal@northstar-example.com" in by_id["governing_law"].standard_language
        assert "Delaware" in by_id["governing_law"].standard_language
        assert "$5M Cyber & Tech E&O" in by_id["insurance"].standard_language
        assert "Net 30" in by_id["payment_terms"].standard_language
        assert "99.95%" in by_id["sla_support"].standard_language
        assert "SOC 2 Type II" in by_id["audit_rights"].standard_language

        # Assert zero bracket placeholders anywhere across all 20 rules
        for rule in pb.rules:
            for text in (
                rule.preferred_position,
                rule.standard_language,
                rule.favorable_direction,
                *rule.walk_away_red_lines,
                *(b.position for b in rule.acceptable_range),
                *(b.max_limit for b in rule.acceptable_range),
            ):
                matches = [
                    m.group(0)
                    for m in BRACKET_PLACEHOLDER_RE.finditer(text)
                    if m.group(0).lower() not in {"[deleted]", "[intentionally omitted]"}
                ]
                assert not matches, f"Unexpected placeholder {matches} in {rule.clause_id} ({role})"


def test_apply_profile_merge_preserves_locked_rules_and_precedents() -> None:
    p1 = _sample_profile()
    base = build_cold_start_playbook(p1)
    by_id = {r.clause_id: r for r in base.rules}
    by_id["ip_ownership"].lock_state = "locked"
    by_id["ip_ownership"].preferred_position = "Custom locked IP position."
    by_id["governing_law"].precedents.append(
        PrecedentRef(deal_id="ExistingDeal", quote="Delaware law applies.")
    )
    # Remove one clause to confirm merge re-adds missing baseline clauses
    base.rules = [r for r in base.rules if r.clause_id != "bcdr"]

    p2 = p1.model_copy(update={"legal_notice_email": "counsel@northstar-example.com"})
    merged, stats = apply_profile_to_playbook(base, p2, mode="merge")
    merged_by_id = {r.clause_id: r for r in merged.rules}

    assert len(merged.rules) == 20
    assert stats["added"] == 1
    assert merged_by_id["ip_ownership"].preferred_position == "Custom locked IP position."
    assert merged_by_id["ip_ownership"].lock_state == "locked"
    assert "counsel@northstar-example.com" in merged_by_id["governing_law"].standard_language
    assert merged_by_id["governing_law"].precedents[0].deal_id == "ExistingDeal"

    # Verify merge_playbooks also merges FallbackBands on unlocked rules
    inc = Playbook(
        rules=[
            PlaybookRule(
                clause_id="payment_terms",
                title="Payment Terms",
                preferred_position="Net 30",
                acceptable_range=[
                    FallbackBand(
                        condition="deal_value >= 500000", position="Net 75", max_limit="Net 75"
                    )
                ],
            )
        ]
    )
    after_merge = merge_playbooks(merged, inc)
    pay_rule = next(r for r in after_merge.rules if r.clause_id == "payment_terms")
    assert any(b.max_limit == "Net 75" for b in pay_rule.acceptable_range)


def test_new_6_clause_topic_routing() -> None:
    assert (
        classify_clause_topic(
            "Neither party shall be liable for delay due to acts of God or causes beyond its reasonable control.",
            "Force Majeure",
        )
        == "force_majeure"
    )
    assert (
        classify_clause_topic(
            "Customer may conduct an annual records audit and compliance audit upon 30 days written notice.",
            "Audit Rights",
        )
        == "audit_rights"
    )
    assert (
        classify_clause_topic(
            "Each party shall comply with US export administration regulations and OFAC economic sanctions.",
            "Export Controls and Sanctions",
        )
        == "export_controls"
    )
    assert (
        classify_clause_topic(
            "During the Term and for 12 months thereafter, neither party shall solicit for employment any assigned personnel.",
            "Non-Solicitation",
        )
        == "non_solicitation"
    )
    assert (
        classify_clause_topic(
            "Provider maintains an enterprise business continuity and disaster recovery plan with 24-hour RTO.",
            "Business Continuity and Disaster Recovery",
        )
        == "bcdr"
    )
    assert (
        classify_clause_topic(
            "Beta features are provided as is; in any conflict, the Order of Precedence is Order Form then MSA.",
            "Beta Services and Order of Precedence",
        )
        == "beta_and_precedence"
    )


def test_flexible_onboarding_tiers_0_1_3_and_12_recency_prioritization(tmp_path: Path) -> None:
    assert determine_onboarding_tier(0) == "profile_only"
    assert determine_onboarding_tier(1) == "single_doc"
    assert determine_onboarding_tier(3) == "recommended_deals"
    assert determine_onboarding_tier(12) == "corpus"
    assert normalize_deal_stem("Acme_MSA_v2_2025-04-01_$150k.docx") == "Acme"

    profile = _sample_profile()
    base_pb = build_cold_start_playbook(profile)

    # Tier 1: 1 template overwrites cold-start baseline standard_language
    tpl_path = tmp_path / "Northstar_Standard_Template.docx"
    build_synthetic_docx(
        tpl_path,
        [
            {
                "text": "1. Payment Terms. House standard: Customer pays all Northstar invoices within thirty (30) days."
            },
        ],
    )
    db = RulebookDB(tmp_path / "ob.db")
    try:
        pb1, stats1 = ingest_onboarding_documents(
            [(tpl_path, "Northstar_Standard_Template.docx", "template")],
            base_pb,
            profile,
            db,
        )
        assert stats1["tier"] == "single_doc"
        assert stats1["templates_registered"] == 1
        pay1 = next(r for r in pb1.rules if r.clause_id == "payment_terms")
        assert "House standard: Customer pays all Northstar invoices" in pay1.standard_language

        # Tier 3: Redlined deal round adds surgical exemplar + precedent at $0
        v0_path = tmp_path / "DeltaDeal_v0.docx"
        build_synthetic_docx(
            v0_path,
            [
                {
                    "text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days of receipt."
                },
            ],
        )
        redline_path = tmp_path / "DeltaDeal_Redline_2026-01-10.docx"
        apply_surgical_redlines(
            v0_path,
            redline_path,
            [
                SurgicalEdit(
                    paragraph_index=0,
                    section="2",
                    clause_id="payment_terms",
                    disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                    target_span="ninety (90) days",
                    replacement_span="thirty (30) days",
                    external_comment="Standard Net 30.",
                )
            ],
        )
        pb3, stats3 = ingest_onboarding_documents(
            [(redline_path, "DeltaDeal_Redline_2026-01-10.docx", "deal")],
            pb1,
            profile,
            db,
        )
        assert stats3["exemplars_added"] >= 1
        assert stats3["precedents_added"] >= 1
        pay3 = next(r for r in pb3.rules if r.clause_id == "payment_terms")
        assert any(ex.after_span.find("thirty (30) days") != -1 for ex in pay3.surgical_exemplars)

        # Tier 4 (10+ docs): Upload 10 dated clean agreements -> recency prioritization keeps newest first & caps <= 8
        batch_10 = []
        for idx in range(1, 11):
            year = 2016 + idx  # 2017 .. 2026
            p = tmp_path / f"Customer{idx:02d}_Final_{year}-06-15.docx"
            build_synthetic_docx(
                p,
                [
                    {
                        "text": f"2. Payment Terms. Customer{idx:02d} agrees to pay undisputed invoices Net 30 under {year} terms."
                    }
                ],
            )
            batch_10.append((p, p.name, "deal"))

        pb12, stats12 = ingest_onboarding_documents(batch_10, pb3, profile, db)
        assert stats12["tier"] == "corpus"
        pay12 = next(r for r in pb12.rules if r.clause_id == "payment_terms")
        assert len(pay12.precedents) <= 8
        dates = [pr.date for pr in pay12.precedents if pr.date]
        assert dates == sorted(dates, reverse=True)
        assert dates[0].startswith("2026-")
    finally:
        db.close()


def test_review_substitutes_legal_email_placeholder_without_false_warning(tmp_path: Path) -> None:
    profile = _sample_profile()
    pb = build_cold_start_playbook(profile)
    db = RulebookDB(tmp_path / "review.db")
    db.save_company_profile(profile)

    incoming = tmp_path / "Incoming_Notice_MSA.docx"
    out_docx = tmp_path / "Reviewed_Notice_MSA.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between Northstar Cloud, Inc. ("Provider") and Horizon Corp ("Customer").'},
            {
                "text": "12. Governing Law and Notices. This Agreement is governed by Texas law. Notices to Provider go to notice@horizon.invalid."
            },
        ],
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
        if "zero-context Senior Commercial Contracts Partner" in system_prompt:
            return json.dumps({"revisions": [], "new_edits": []})
        if "Accept-All readability" in system_prompt:
            return json.dumps({"revisions": []})
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "Texas law. Notices to Provider go to notice@horizon.invalid.",
                        "replacement_span": "Delaware law. Notices to Provider go to [Vendor Legal Email].",
                        "risk_level": "medium",
                        "internal_why": "Align governing law and legal notice email.",
                        "external_rationale": "Updated governing law to Delaware and legal notice contact.",
                    }
                ]
            }
        )

    try:
        manifest = review_document(
            str(incoming),
            str(out_docx),
            pb,
            MockLLMClient(handler=handler),
            db=db,
            semantic_triage=False,
        )
    finally:
        db.close()

    assert len(manifest.records) == 1
    edit = manifest.records[0].edit
    assert "legal@northstar-example.com" in edit.replacement_span
    assert "[Vendor Legal Email]" not in edit.replacement_span
    assert "Action needed: Fill in bracketed placeholder" not in edit.internal_comment
    assert "external email" not in edit.internal_comment

    parsed_out = parse_docx(out_docx)
    assert "legal@northstar-example.com" in parsed_out.paragraphs[1].text_accepted


def test_web_api_onboarding_end_to_end(tmp_path: Path) -> None:
    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads_dir = tmp_path / "uploads"

    def mock_llm_factory() -> MockLLMClient:
        def handler(system_prompt: str, user_prompt: str) -> str:
            return json.dumps(
                {
                    "rules": [
                        {
                            "clause_id": "payment_terms",
                            "title": "Payment Terms, Taxes & Renewals",
                            "our_role": "vendor",
                            "preferred_position": "Net 30 preferred.",
                            "acceptable_range": [
                                {
                                    "condition": "deal_value >= 250000",
                                    "position": "Net 60 fallback mined from deals",
                                    "max_limit": "Net 60",
                                }
                            ],
                        }
                    ]
                }
            )

        return MockLLMClient(handler=handler)

    api = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
        settings=RulebookSettings(_env_file=None),
        llm_factory=mock_llm_factory,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(api)

    # Initial overview shows onboarding not completed
    ov0 = client.get("/api/overview").json()
    assert ov0["onboarding"]["completed"] is False
    assert ov0["onboarding"]["tier"] == "none"

    # GET default profile
    prof_res = client.get("/api/onboarding/profile")
    assert prof_res.status_code == 200
    assert prof_res.json()["configured"] is False

    # Step 1+2 with 0 docs -> $0 instant 20-clause playbook
    profile_payload = _sample_profile().model_dump(mode="json")
    comp0 = client.post(
        "/api/onboarding/complete",
        data={
            "profile_json": json.dumps(profile_payload),
            "playbook_mode": "replace",
            "use_ai_mining": "false",
        },
    )
    assert comp0.status_code == 200, comp0.text
    c0_data = comp0.json()
    assert c0_data["tier"] == "profile_only"
    assert c0_data["playbook_rule_count"] == 20
    assert pb_path.exists()
    assert len(load_playbook(pb_path).rules) == 20

    ov1 = client.get("/api/overview").json()
    assert ov1["onboarding"]["completed"] is True
    assert ov1["onboarding"]["tier"] == "profile_only"
    assert ov1["onboarding"]["company_legal_name"] == "Northstar Cloud, Inc."

    # PUT profile update persists & refreshes baseline rules
    put_res = client.put(
        "/api/onboarding/profile",
        json={
            **profile_payload,
            "legal_notice_email": "notices@northstar-example.com",
            "apply_to_playbook": True,
            "playbook_mode": "merge",
        },
    )
    assert put_res.status_code == 200
    assert put_res.json()["playbook_rule_count"] == 20
    gov_rule = next(r for r in load_playbook(pb_path).rules if r.clause_id == "governing_law")
    assert "notices@northstar-example.com" in gov_rule.standard_language

    # Async onboarding start with MockLLMClient AI mining + 1 redlined deal
    v0 = tmp_path / "DealA_v0.docx"
    build_synthetic_docx(
        v0,
        [{"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."}],
    )
    redline = tmp_path / "DealA_Redline_2026-03-01.docx"
    apply_surgical_redlines(
        v0,
        redline,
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
    )
    with redline.open("rb") as fh:
        start_res = client.post(
            "/api/onboarding/start",
            data={
                "profile_json": json.dumps(
                    {**profile_payload, "legal_notice_email": "notices@northstar-example.com"}
                ),
                "file_kinds_json": json.dumps({redline.name: "deal"}),
                "playbook_mode": "merge",
                "use_ai_mining": "true",
            },
            files=[
                (
                    "files",
                    (
                        redline.name,
                        fh,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ),
                )
            ],
        )
    assert start_res.status_code == 202
    job_id = start_res.json()["job_id"]

    job_data = None
    for _ in range(30):
        poll = client.get(f"/api/onboarding/jobs/{job_id}").json()
        if poll["status"] == "completed":
            job_data = poll
            break
        time.sleep(0.05)
    assert job_data is not None
    assert job_data["result"]["stats"]["ai_mined_rules"] == 1

    docs_list = client.get("/api/onboarding/docs").json()
    assert len(docs_list) == 1
    doc_id = docs_list[0]["doc_id"]

    del_res = client.delete(f"/api/onboarding/docs/{doc_id}")
    assert del_res.status_code == 200
    assert del_res.json()["remaining_count"] == 0


def test_single_commented_final_doc_preserves_baseline_and_labels_comment_note(
    tmp_path: Path,
) -> None:
    import zipfile

    from lxml import etree

    profile = _sample_profile()
    base_pb = build_cold_start_playbook(profile)
    original_pay_lang = next(
        r.standard_language for r in base_pb.rules if r.clause_id == "payment_terms"
    )

    doc_path = tmp_path / "SyntheticCo_MSA_FINAL_with_Comments_2026-04-01.docx"
    build_synthetic_docx(
        doc_path,
        [
            {
                "text": "2. Payment Terms. Customer agreed to Net 75 only because this deal exceeded $500k ACV."
            }
        ],
    )
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    w = f"{{{w_ns}}}"
    with zipfile.ZipFile(doc_path, "r") as zin:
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
        {f"{w}id": "1", f"{w}author": "Counterparty Counsel", f"{w}date": "2026-04-01T12:00:00Z"},
    )
    cp_el = etree.SubElement(c_el, f"{w}p")
    cr_el = etree.SubElement(cp_el, f"{w}r")
    ct_el = etree.SubElement(cr_el, f"{w}t")
    ct_el.text = "Exception approved for Net 75 only above $500k ACV."
    files["word/comments.xml"] = etree.tostring(
        comments_xml, xml_declaration=True, encoding="UTF-8"
    )
    with zipfile.ZipFile(doc_path, "w") as zout:
        for name, data in files.items():
            zout.writestr(name, data)

    db = RulebookDB(tmp_path / "comment_ob.db")
    try:
        pb, stats = ingest_onboarding_documents(
            [(doc_path, doc_path.name, "deal")],
            base_pb,
            profile,
            db,
        )
        assert stats["comments_detected"] == 1
        assert stats["house_style_updated"] == 0
        docs = db.list_onboarding_docs()
        assert len(docs) == 1
        assert docs[0].comment_count == 1

        pay_rule = next(r for r in pb.rules if r.clause_id == "payment_terms")
        # Baseline standard language must not be overwritten by a negotiated/commented deal.
        assert pay_rule.standard_language == original_pay_lang
        comment_precs = [p for p in pay_rule.precedents if p.outcome == "comment_note"]
        assert len(comment_precs) == 1
        assert "Exception approved for Net 75" in comment_precs[0].summary
        assert all(p.outcome != "held_preferred" for p in pay_rule.precedents)
    finally:
        db.close()


def test_onboarding_ai_mining_receives_template_and_all_comment_authors(tmp_path: Path) -> None:
    import zipfile

    from lxml import etree

    profile = _sample_profile()
    base_pb = build_cold_start_playbook(profile)

    tpl_path = tmp_path / "Our_Standard_Template.docx"
    build_synthetic_docx(
        tpl_path,
        [
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within thirty (30) days."
            }
        ],
    )
    deal_path = tmp_path / "Our_Paper_Deal_2026-05-01.docx"
    build_synthetic_docx(
        deal_path,
        [
            {
                "text": "2. Payment Terms. Customer shall pay all undisputed invoices within sixty (60) days."
            }
        ],
    )
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    w = f"{{{w_ns}}}"
    with zipfile.ZipFile(deal_path, "r") as zin:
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
        {f"{w}id": "1", f"{w}author": "Buyer Counsel", f"{w}date": "2026-05-01T10:00:00Z"},
    )
    cp_el = etree.SubElement(c_el, f"{w}p")
    cr_el = etree.SubElement(cp_el, f"{w}r")
    ct_el = etree.SubElement(cr_el, f"{w}t")
    ct_el.text = "Accounts payable runs Net 60 globally."
    files["word/comments.xml"] = etree.tostring(
        comments_xml, xml_declaration=True, encoding="UTF-8"
    )
    with zipfile.ZipFile(deal_path, "w") as zout:
        for name, data in files.items():
            zout.writestr(name, data)

    seen_prompts: list[str] = []

    def _handler(sys_p: str, usr_p: str) -> str:
        seen_prompts.append(usr_p)
        return json.dumps({"rules": []})

    db = RulebookDB(tmp_path / "ai_ob.db")
    try:
        ingest_onboarding_documents(
            [
                (tpl_path, tpl_path.name, "template"),
                (deal_path, deal_path.name, "deal"),
            ],
            base_pb,
            profile,
            db,
            use_ai_mining=True,
            llm_client=MockLLMClient(handler=_handler),
        )
        assert seen_prompts
        joined = "\n".join(seen_prompts)
        # Both template diff (thirty -> sixty) and counterparty comment reached mine_playbook.
        assert "thirty (30) days" in joined
        assert "Accounts payable runs Net 60 globally." in joined
    finally:
        db.close()
