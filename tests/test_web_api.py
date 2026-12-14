"""Offline integration tests for Milestone 5 FastAPI backend using MockLLMClient."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.drive.client import LocalDriveBackend
from rulebook.drive.sync import DriveSyncEngine, today_spend_key
from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition, Playbook, PlaybookRule, PrecedentRef
from rulebook.ooxml.parser import parse_docx
from rulebook.playbook.store import RulebookDB, load_playbook, save_playbook
from tests.conftest import build_synthetic_docx


def _build_mock_llm() -> MockLLMClient:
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
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "ninety (90) days",
                    "replacement_span": "thirty (30) days",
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
                        "internal_why": "Net 90 exceeds our standard Net 30 payment window.",
                        "internal_precedent": "SyntheticCorp (Payment Terms) - held Net 30.",
                        "external_rationale": "Our standard payment window is Net 30.",
                    }
                ]
            }
        )

    return MockLLMClient(handler=handler)


def test_web_api_end_to_end_review_budget_playbook_templates_and_prs(tmp_path: Path) -> None:
    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads_dir = tmp_path / "uploads"

    save_playbook(
        Playbook(
            name="Synthetic Vendor Playbook",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    lock_state="approved",
                    preferred_position="Net 30 from invoice date.",
                    precedents=[
                        PrecedentRef(
                            deal_id="SyntheticCorp",
                            clause_heading="Payment Terms",
                            date="2026-01-15",
                            source_file="https://drive.google.com/file/d/prec_1/view",
                            outcome="held_preferred",
                            summary="Held Net 30.",
                        )
                    ],
                ),
                PlaybookRule(
                    clause_id="ip_ownership",
                    title="IP Ownership",
                    lock_state="locked",
                    preferred_position="Provider retains all Platform IP.",
                ),
            ],
        ),
        pb_path,
    )

    settings = RulebookSettings(_env_file=None, drive_max_spend_usd=1.0)
    api = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
        settings=settings,
        llm_factory=_build_mock_llm,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(api)

    # 1. Overview
    ov = client.get("/api/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["playbook"]["rule_count"] == 2
    assert ov_data["playbook"]["locked_count"] == 1
    assert ov_data["budget"]["daily_budget_usd"] == 1.0
    assert ov_data["budget"]["exceeded"] is False

    # 2. Pre-flight estimate ($0) with deal_value parsed from filename
    incoming = tmp_path / "Acme_MSA_$250k.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )
    with incoming.open("rb") as fh:
        est_res = client.post(
            "/api/reviews/estimate",
            files={
                "file": (
                    "Acme_MSA_$250k.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert est_res.status_code == 200
    est = est_res.json()
    assert est["deal_value"] == 250000.0
    assert est["customer_ready_filename"] == "Acme_MSA_Customer_Ready.docx"
    assert est["detected_paper_type"] == "customer_paper"

    # 3. Simulate exceeded daily budget -> 402 block, then unblock via /api/budget/add (shared with DriveSyncEngine)
    db = RulebookDB(db_path)
    db.set_sync_meta(today_spend_key(), "1.250000")
    db.close()

    with incoming.open("rb") as fh:
        blocked = client.post(
            "/api/reviews/upload",
            files={
                "file": (
                    "Acme_MSA_$250k.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert blocked.status_code == 402
    assert blocked.json()["budget_exceeded"] is True

    add_res = client.post("/api/budget/add", json={"add_usd": 10.0})
    assert add_res.status_code == 200
    assert add_res.json()["budget"]["daily_budget_usd"] == 11.0
    assert add_res.json()["budget"]["exceeded"] is False

    # Verify DriveSyncEngine shares the same daily budget bonus
    drive_root = tmp_path / "local_drive"
    db = RulebookDB(db_path)
    try:
        engine = DriveSyncEngine(
            LocalDriveBackend(drive_root),
            root_folder_id=".",
            playbook_path=pb_path,
            db=db,
            cache_dir=tmp_path / "drive_cache",
            settings=settings,
            llm_client=_build_mock_llm(),
        )
        engine.init_folders()
        build_synthetic_docx(
            drive_root / "inbox" / "Drive_Deal.docx",
            [
                {"text": 'Between VendorCo ("Provider") and Client ("Customer").'},
                {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
            ],
        )
        drive_rep = engine.sync_once()
        assert drive_rep.inbox_reviewed == 1
    finally:
        db.close()

    # 4. Upload & review via API -> download AI_v1.docx & Customer_Ready.docx
    with incoming.open("rb") as fh:
        up_res = client.post(
            "/api/reviews/upload",
            files={
                "file": (
                    "Acme_MSA_$250k.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert up_res.status_code == 200, up_res.text
    detail = up_res.json()
    run_id = detail["run_id"]
    assert detail["deal_value"] == 250000.0
    assert detail["edit_count"] == 1
    assert (
        detail["records"][0]["resolved_precedents"][0]["url"]
        == "https://drive.google.com/file/d/prec_1/view"
    )

    dl_ai = client.get(f"/api/reviews/{run_id}/download/ai_v1")
    assert dl_ai.status_code == 200
    dl_ready = client.get(f"/api/reviews/{run_id}/download/customer_ready")
    assert dl_ready.status_code == 200
    assert "Acme_MSA_Customer_Ready.docx" in dl_ready.headers.get("content-disposition", "")

    ready_tmp = tmp_path / "downloaded_ready.docx"
    ready_tmp.write_bytes(dl_ready.content)
    with zipfile.ZipFile(ready_tmp, "r") as zf:
        assert "word/_rels/comments.xml.rels" not in zf.namelist()
    assert parse_docx(ready_tmp).comments[0].text == "Our standard payment window is Net 30."

    # 5. Upload Lawyer_v2.docx feedback -> generates Playbook PR
    lawyer_v2 = tmp_path / "Lawyer_v2.docx"
    build_synthetic_docx(
        lawyer_v2,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within forty-five (45) days."},
        ],
    )
    with lawyer_v2.open("rb") as fh:
        fb_res = client.post(
            f"/api/reviews/{run_id}/feedback",
            files={
                "file": (
                    "Lawyer_v2.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
    assert fb_res.status_code == 200
    fb_data = fb_res.json()
    assert fb_data["prs_generated"] >= 1
    pr_id = fb_data["prs"][0]["pr_id"]

    # 6. PR list, edit & approve, and dismiss
    prs_list = client.get("/api/prs?status=pending").json()
    assert any(p["pr_id"] == pr_id for p in prs_list)

    edited_patch = {
        "before_span": "ninety (90) days",
        "after_span": "forty-five (45) days",
        "source_deal": "Acme_MSA",
        "notes": "Approved Net-45 exemplar via Web UI",
    }
    app_res = client.post(
        f"/api/prs/{pr_id}/approve",
        json={"edited_patch": edited_patch},
    )
    assert app_res.status_code == 200
    assert app_res.json()["pr"]["status"] == "approved"

    # Verify locked rule protection on Playbook PUT (409) & PR force approve
    lock_put = client.put(
        "/api/playbook/rules/ip_ownership",
        json={
            "title": "IP Ownership",
            "our_role": "vendor",
            "lock_state": "locked",
            "preferred_position": "Mutated",
        },
    )
    assert lock_put.status_code == 409

    unlock_res = client.patch(
        "/api/playbook/rules/ip_ownership/lock", json={"lock_state": "approved"}
    )
    assert unlock_res.status_code == 200
    ok_put = client.put(
        "/api/playbook/rules/ip_ownership",
        json={
            "title": "IP Ownership",
            "our_role": "vendor",
            "lock_state": "approved",
            "preferred_position": "Provider retains all Platform IP and improvements.",
        },
    )
    assert ok_put.status_code == 200

    # Create & delete a rule
    create_res = client.post(
        "/api/playbook/rules",
        json={
            "clause_id": "publicity",
            "title": "Publicity",
            "our_role": "vendor",
            "lock_state": "draft",
            "preferred_position": "Mutual written consent for logo use.",
        },
    )
    assert create_res.status_code == 200
    assert len(load_playbook(pb_path).rules) == 3

    del_res = client.delete("/api/playbook/rules/publicity")
    assert del_res.status_code == 200
    assert len(load_playbook(pb_path).rules) == 2

    # 7. Template upload, list, delete
    tpl_docx = tmp_path / "Vendor_Template.docx"
    build_synthetic_docx(
        tpl_docx,
        [
            {"text": 'Standard SaaS Agreement between VendorCo ("Provider") and Customer.'},
            {
                "text": "2. Payment Terms. Customer shall pay undisputed invoices within thirty (30) days."
            },
        ],
    )
    with tpl_docx.open("rb") as fh:
        tpl_up = client.post(
            "/api/templates/upload",
            files={
                "file": (
                    "Vendor_Template.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"name": "Vendor Standard v1", "our_role": "vendor"},
        )
    assert tpl_up.status_code == 200
    tpl_id = tpl_up.json()["template_id"]
    assert len(client.get("/api/templates").json()) == 1
    assert client.delete(f"/api/templates/{tpl_id}").status_code == 200
    assert len(client.get("/api/templates").json()) == 0


def test_web_api_async_review_job_flow(tmp_path: Path) -> None:
    import time

    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads_dir = tmp_path / "uploads"

    save_playbook(
        Playbook(
            name="Synthetic Vendor Playbook",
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

    api = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
        settings=RulebookSettings(_env_file=None, drive_max_spend_usd=5.0),
        llm_factory=_build_mock_llm,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(api)

    incoming = tmp_path / "Acme_MSA_$250k.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )

    with incoming.open("rb") as fh:
        start_res = client.post(
            "/api/reviews/start",
            files={
                "file": (
                    "Acme_MSA_$250k.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert start_res.status_code == 202
    start_payload = start_res.json()
    job_id = start_payload["job_id"]
    assert 0 <= start_payload["progress_pct"] <= 100

    final_job = None
    for _ in range(50):
        poll = client.get(f"/api/reviews/jobs/{job_id}")
        assert poll.status_code == 200
        body = poll.json()
        assert 0 <= body["progress_pct"] <= 100
        if body["status"] in ("completed", "failed"):
            final_job = body
            break
        time.sleep(0.05)

    assert final_job is not None
    assert final_job["status"] == "completed", final_job
    assert final_job["progress_pct"] == 100
    detail = final_job["detail"]
    assert detail["edit_count"] == 1
    assert detail["deal_value"] == 250000.0
    run_id = detail["run_id"]
    assert client.get(f"/api/reviews/{run_id}/download/customer_ready").status_code == 200


def test_api_serializes_incomplete_review_status_and_job_state(tmp_path: Path) -> None:
    import time

    import httpx
    import pytest

    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads_dir = tmp_path / "uploads"

    save_playbook(
        Playbook(
            name="Synthetic Vendor Playbook",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    lock_state="approved",
                    preferred_position="Net 30 from invoice date.",
                ),
                PlaybookRule(
                    clause_id="limitation_of_liability",
                    title="Limitation of Liability",
                    lock_state="approved",
                    preferred_position="Cap liability at 12 months fees.",
                ),
            ],
        ),
        pb_path,
    )

    def _partial_fail_llm() -> MockLLMClient:
        batch_seen = 0

        def handler(system_prompt: str, user_prompt: str) -> str:
            nonlocal batch_seen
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
            if "Readability" in system_prompt or "Accept-All readability" in system_prompt:
                return json.dumps({"revisions": []})
            batch_seen += 1
            if batch_seen >= 2:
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
                                "internal_why": "Standard Net 30.",
                                "external_rationale": "Standard Net 30.",
                            }
                        ]
                    }
                )
            return json.dumps({"evaluations": []})

        return MockLLMClient(handler=handler)

    api = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
        settings=RulebookSettings(_env_file=None, drive_max_spend_usd=5.0),
        llm_factory=_partial_fail_llm,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(api)

    incoming = tmp_path / "Acme_MSA_$250k.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
            {
                "text": "9. Limitation of Liability. Provider liability under this Agreement shall be unlimited."
            },
        ],
    )

    def _start_review_and_poll() -> dict | None:
        with incoming.open("rb") as fh:
            start_res = client.post(
                "/api/reviews/start",
                files={
                    "file": (
                        "Acme_MSA_$250k.docx",
                        fh,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                data={"paper_type": "auto"},
            )
        assert start_res.status_code == 202
        job_id = start_res.json()["job_id"]

        polled_job = None
        for _ in range(50):
            poll = client.get(f"/api/reviews/jobs/{job_id}")
            assert poll.status_code == 200
            body = poll.json()
            if body["status"] in ("completed", "incomplete", "failed"):
                polled_job = body
                break
            time.sleep(0.05)
        return polled_job

    # The poll must run inside pytest.warns so the background job's
    # "Skipping batch" warning is captured before the context exits.
    with pytest.warns(UserWarning, match="Skipping batch"):
        final_job = _start_review_and_poll()

    assert final_job is not None
    assert final_job["status"] == "incomplete", final_job
    assert final_job["progress_pct"] < 100
    detail = final_job["detail"]
    assert detail["review_status"] == "incomplete"
    assert detail["failed_batch_count"] >= 1
    assert len(detail["failed_batches"]) >= 1
    assert detail["failed_batches"][0]["error_code"] == "402"

    run_id = detail["run_id"]
    persisted = client.get(f"/api/reviews/{run_id}").json()
    assert persisted["review_status"] == "incomplete"
    assert persisted["failed_batch_count"] >= 1
    listed = client.get("/api/reviews").json()
    assert listed[0]["review_status"] == "incomplete"


def test_word_inline_feedback_revert_endpoint_and_empty_boot_and_artifacts(tmp_path: Path) -> None:
    import yaml

    repo_root = Path(__file__).resolve().parents[1]

    # 1. Clean empty runs/ boot check (no playbook.yaml, fresh SQLite DB)
    empty_api = create_app(
        playbook_path=tmp_path / "missing_playbook.yaml",
        db_path=tmp_path / "empty.db",
        uploads_dir=tmp_path / "empty_uploads",
        settings=RulebookSettings(_env_file=None),
    )
    empty_client = TestClient(empty_api)
    ov = empty_client.get("/api/overview")
    assert ov.status_code == 200
    ov_json = ov.json()
    assert ov_json["onboarding"]["completed"] is False
    assert ov_json["playbook"]["rule_count"] == 0
    assert ov_json["reviews_count"] == 0
    assert ov_json["prs"]["auto_accepted"] == 0

    # 2. Verify synthetic sample MSA & docker-compose.yml exist and parse cleanly
    sample_msa = repo_root / "examples" / "Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx"
    assert sample_msa.exists()
    parsed_sample = parse_docx(sample_msa)
    assert len(parsed_sample.paragraphs) >= 20
    assert parsed_sample.tables_count >= 1

    compose_data = yaml.safe_load((repo_root / "docker-compose.yml").read_text(encoding="utf-8"))
    assert "api" in compose_data["services"]
    assert "web" in compose_data["services"]
    assert "word-proxy" in compose_data["services"]

    # 3. Word inline feedback endpoint: filters comment-only edits, deduplicates, auto-accepts >= 3 deals, and supports revert
    pb_path = tmp_path / "pb.yaml"
    db_path = tmp_path / "word_fb.db"
    save_playbook(
        Playbook(
            name="Word Feedback Test",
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
    api = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=tmp_path / "uploads",
        settings=RulebookSettings(_env_file=None, drive_max_spend_usd=10.0),
        llm_factory=_build_mock_llm,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(api)

    run_ids: list[str] = []
    for deal in ["AlphaCorp_MSA.docx", "BetaCorp_MSA.docx", "GammaCorp_MSA.docx"]:
        docx_p = tmp_path / deal
        build_synthetic_docx(
            docx_p,
            [
                {"text": 'Between VendorCo ("Provider") and Client ("Customer").'},
                {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
            ],
        )
        with docx_p.open("rb") as fh:
            up = client.post(
                "/api/reviews/upload",
                files={
                    "file": (
                        deal,
                        fh,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                data={"paper_type": "customer_paper"},
            )
        assert up.status_code == 200
        run_ids.append(up.json()["run_id"])

    # Comment-only modification (same replacement wording) must produce 0 captured edits
    noop = client.post(
        f"/api/reviews/{run_ids[0]}/word-feedback",
        json={
            "deal_name": "AlphaCorp",
            "edits": [
                {
                    "paragraph_index": 1,
                    "clause_id": "payment_terms",
                    "action": "modified",
                    "target_span": "ninety (90) days",
                    "ai_replacement_span": "thirty (30) days",
                    "lawyer_replacement_span": "thirty (30) days",
                }
            ],
        },
    )
    assert noop.status_code == 200
    assert noop.json()["captured_count"] == 0

    # Real wording edits across 3 distinct deals -> 3rd deal triggers Seen >= 3 auto-accept!
    for i, rid in enumerate(run_ids):
        fb = client.post(
            f"/api/reviews/{rid}/word-feedback",
            json={
                "deal_name": f"Deal_{i}",
                "edits": [
                    {
                        "paragraph_index": 1,
                        "clause_id": "payment_terms",
                        "action": "modified",
                        "target_span": "ninety (90) days",
                        "ai_replacement_span": "thirty (30) days",
                        "lawyer_replacement_span": "forty-five (45) days",
                    }
                ],
            },
        )
        assert fb.status_code == 200
        assert fb.json()["captured_count"] == 1
        if i < 2:
            assert fb.json()["auto_accepted_count"] == 0
        else:
            assert fb.json()["auto_accepted_count"] == 1

    # Re-submitting exact same run_id feedback must deduplicate cleanly (0 double-count)
    dup = client.post(
        f"/api/reviews/{run_ids[0]}/word-feedback",
        json={
            "deal_name": "Deal_0",
            "edits": [
                {
                    "paragraph_index": 1,
                    "clause_id": "payment_terms",
                    "action": "modified",
                    "target_span": "ninety (90) days",
                    "ai_replacement_span": "thirty (30) days",
                    "lawyer_replacement_span": "forty-five (45) days",
                }
            ],
        },
    )
    assert dup.status_code == 200
    assert dup.json()["prs_generated"] == 0

    auto_prs = client.get("/api/prs?status=auto_accepted").json()
    assert len(auto_prs) == 1
    pr_id = auto_prs[0]["pr_id"]
    assert len(load_playbook(pb_path).rules[0].surgical_exemplars) == 1

    # 1-click Undo via /api/prs/{pr_id}/revert
    rev = client.post(f"/api/prs/{pr_id}/revert", json={"force": False})
    assert rev.status_code == 200
    assert rev.json()["pr"]["status"] == "dismissed"
    assert rev.json()["pr"]["dismiss_reason"] == "Reverted by counsel"
    assert len(load_playbook(pb_path).rules[0].surgical_exemplars) == 0


# ---------------------------------------------------------------------------
# WC-16: upload size and count caps (413 on oversized uploads)
# ---------------------------------------------------------------------------


def test_read_upload_capped_accepts_exact_cap_and_rejects_one_byte_over() -> None:
    import asyncio
    import io

    import pytest
    from fastapi import HTTPException as FastAPIHTTPException
    from fastapi import UploadFile

    from rulebook.api.server import _read_upload_capped

    exact = UploadFile(filename="exact.docx", file=io.BytesIO(b"x" * 2048))
    assert asyncio.run(_read_upload_capped(exact, "exact.docx", 2048)) == b"x" * 2048

    over = UploadFile(filename="over.docx", file=io.BytesIO(b"x" * 2049))
    with pytest.raises(FastAPIHTTPException) as excinfo:
        asyncio.run(_read_upload_capped(over, "over.docx", 2048))
    assert excinfo.value.status_code == 413
    assert "too large" in str(excinfo.value.detail)
    assert "over.docx" in str(excinfo.value.detail)


def test_stream_upload_capped_writes_valid_and_removes_partial_on_reject(
    tmp_path: Path,
) -> None:
    import asyncio
    import io

    import pytest
    from fastapi import HTTPException as FastAPIHTTPException
    from fastapi import UploadFile

    from rulebook.api.server import _stream_upload_capped

    ok_dest = tmp_path / "ok.docx"
    ok_file = UploadFile(filename="ok.docx", file=io.BytesIO(b"y" * 100))
    assert asyncio.run(_stream_upload_capped(ok_file, ok_dest, "ok.docx", 2048)) == 100
    assert ok_dest.read_bytes() == b"y" * 100

    big_dest = tmp_path / "big.docx"
    big_file = UploadFile(filename="big.docx", file=io.BytesIO(b"y" * 3000))
    with pytest.raises(FastAPIHTTPException) as excinfo:
        asyncio.run(_stream_upload_capped(big_file, big_dest, "big.docx", 2048))
    assert excinfo.value.status_code == 413
    assert not big_dest.exists()


def test_upload_caps_reject_oversized_estimate_template_and_onboarding(
    tmp_path: Path,
) -> None:
    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads_dir = tmp_path / "uploads"
    save_playbook(
        Playbook(
            name="WC-16 Cap Test",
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
    small = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
        settings=RulebookSettings(_env_file=None, max_upload_bytes=1024),
        llm_factory=_build_mock_llm,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(small)
    oversized = b"x" * 2048

    est = client.post(
        "/api/reviews/estimate",
        files={"file": ("Big_MSA.docx", oversized, "application/octet-stream")},
        data={"paper_type": "auto"},
    )
    assert est.status_code == 413, est.text
    assert "too large" in est.json()["detail"]

    tpl = client.post(
        "/api/templates/upload",
        files={"file": ("Big_Template.docx", oversized, "application/octet-stream")},
        data={"name": "Big Template", "our_role": "vendor"},
    )
    assert tpl.status_code == 413, tpl.text
    assert "too large" in tpl.json()["detail"]
    assert not list((uploads_dir / "templates").glob("*Big_Template*"))

    ob = client.post(
        "/api/onboarding/complete",
        files=[("files", ("Big_Deal.docx", oversized, "application/octet-stream"))],
    )
    assert ob.status_code == 413, ob.text
    assert "too large" in ob.json()["detail"]

    # A valid synthetic sample under the default cap is still accepted.
    default_api = create_app(
        playbook_path=pb_path,
        db_path=tmp_path / "rulebook_default.db",
        uploads_dir=tmp_path / "uploads_default",
        settings=RulebookSettings(_env_file=None),
        llm_factory=_build_mock_llm,
        triage_llm_factory=lambda: None,
    )
    default_client = TestClient(default_api)
    sample = tmp_path / "Sample_MSA.docx"
    build_synthetic_docx(
        sample,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )
    with sample.open("rb") as fh:
        ok_est = default_client.post(
            "/api/reviews/estimate",
            files={
                "file": (
                    "Sample_MSA.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert ok_est.status_code == 200, ok_est.text


def test_onboarding_upload_count_cap_rejects_batch_over_limit(tmp_path: Path) -> None:
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=RulebookSettings(_env_file=None, max_upload_files=2),
        llm_factory=_build_mock_llm,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(api)

    too_many = client.post(
        "/api/onboarding/complete",
        files=[
            ("files", ("Deal_One.docx", b"x" * 16, "application/octet-stream")),
            ("files", ("Deal_Two.docx", b"x" * 16, "application/octet-stream")),
            ("files", ("Deal_Three.docx", b"x" * 16, "application/octet-stream")),
        ],
    )
    assert too_many.status_code == 413, too_many.text
    assert "Too many files" in too_many.json()["detail"]

    # At or under the count limit with a valid synthetic document, onboarding completes.
    sample = tmp_path / "Vendor_Template.docx"
    build_synthetic_docx(
        sample,
        [
            {"text": 'Standard SaaS Agreement between VendorCo ("Provider") and Customer.'},
            {
                "text": "2. Payment Terms. Customer shall pay undisputed invoices within "
                "thirty (30) days."
            },
        ],
    )
    with sample.open("rb") as fh:
        ok = client.post(
            "/api/onboarding/complete",
            files=[
                (
                    "files",
                    (
                        "Vendor_Template.docx",
                        fh,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ),
                )
            ],
        )
    assert ok.status_code == 200, ok.text


def test_feedback_upload_cap_boundary_accepts_at_cap_rejects_over(tmp_path: Path) -> None:
    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads_dir = tmp_path / "uploads"
    save_playbook(
        Playbook(
            name="WC-16 Feedback Cap Test",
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
    incoming = tmp_path / "Acme_MSA_$250k.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )
    lawyer = tmp_path / "Lawyer_v2.docx"
    build_synthetic_docx(
        lawyer,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within forty-five (45) days."},
        ],
    )
    cap = max(incoming.stat().st_size, lawyer.stat().st_size)
    api = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads_dir,
        settings=RulebookSettings(_env_file=None, max_upload_bytes=cap),
        llm_factory=_build_mock_llm,
        triage_llm_factory=lambda: None,
    )
    client = TestClient(api)

    with incoming.open("rb") as fh:
        up = client.post(
            "/api/reviews/upload",
            files={
                "file": (
                    "Acme_MSA_$250k.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert up.status_code == 200, up.text
    run_id = up.json()["run_id"]

    lawyer_bytes = lawyer.read_bytes()
    oversized = lawyer_bytes + b"x" * (cap + 1 - len(lawyer_bytes))
    assert len(oversized) == cap + 1
    fb_over = client.post(
        f"/api/reviews/{run_id}/feedback",
        files={"file": ("Lawyer_v2.docx", oversized, "application/octet-stream")},
    )
    assert fb_over.status_code == 413, fb_over.text
    assert "too large" in fb_over.json()["detail"]

    with lawyer.open("rb") as fh:
        fb_ok = client.post(
            f"/api/reviews/{run_id}/feedback",
            files={
                "file": (
                    "Lawyer_v2.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
    assert fb_ok.status_code == 200, fb_ok.text


def test_review_summary_serializes_invariant_violations(tmp_path: Path) -> None:
    """WC-50: the API summary/detail payload carries the hard-gate violations."""
    from rulebook.api.server import _serialize_review_summary
    from rulebook.models import DroppedEditNote, InvariantViolationNote, ReviewManifest

    manifest = ReviewManifest(
        run_id="synthetic-run",
        created_at="2026-12-11T00:00:00Z",
        source_docx="in.docx",
        output_docx="out.docx",
        playbook_version="0.2.0b0",
        invariant_violations=[
            InvariantViolationNote(
                kind="inverted_super_cap",
                paragraph_indices=[1, 2],
                detail="Inverted liability cap in p=1 and p=2.",
            )
        ],
        dropped_edits=[
            DroppedEditNote(
                paragraph_index=2,
                clause_id="limitation_of_liability",
                section="17.3",
                kind="inverted_super_cap",
                detail="Inverted liability cap in p=1 and p=2.",
                target_span="$5,000,000",
                replacement_span="$1,000,000",
                rationale="Bound the exceptions cap below the general cap.",
            )
        ],
    )
    db = RulebookDB(tmp_path / "rulebook.db")
    summary = _serialize_review_summary(manifest, db, tmp_path / "uploads")
    assert summary["invariant_violation_count"] == 1
    assert summary["invariant_violations"] == [
        {
            "kind": "inverted_super_cap",
            "paragraph_indices": [1, 2],
            "detail": "Inverted liability cap in p=1 and p=2.",
        }
    ]
    assert summary["dropped_edit_count"] == 1
    assert summary["dropped_edits"] == [
        {
            "paragraph_index": 2,
            "clause_id": "limitation_of_liability",
            "section": "17.3",
            "kind": "inverted_super_cap",
            "detail": "Inverted liability cap in p=1 and p=2.",
            "target_span": "$5,000,000",
            "replacement_span": "$1,000,000",
            "rationale": "Bound the exceptions cap below the general cap.",
        }
    ]
