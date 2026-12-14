"""Atomic daily-budget reservation and settlement (review #2).

These tests reproduce the check-then-charge race at the ledger and API
layers, cover atomic spend increments, and pin the fail-closed unknown
pricing path. All LLM clients are MockLLMClient instances: $0.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from conftest import build_synthetic_docx
from fastapi.testclient import TestClient

from rulebook.api.routers.reviews import estimate_review_reservation_usd
from rulebook.api.server import create_app
from rulebook.budget import (
    add_today_spend,
    budget_snapshot,
    get_today_spend,
    release_reservation,
    reserve_budget,
    settle_reservation,
    usage_cost_usd,
)
from rulebook.config import RulebookSettings
from rulebook.drive.sync import today_spend_key
from rulebook.llm.client import MockLLMClient
from rulebook.models import LLMUsage, Playbook, PlaybookPR, PlaybookRule
from rulebook.playbook.store import RulebookDB, save_playbook


def _playbook() -> Playbook:
    return Playbook(
        name="Synthetic Budget Playbook",
        our_role="vendor",
        rules=[
            PlaybookRule(
                clause_id="payment_terms",
                title="Payment Terms",
                lock_state="approved",
                preferred_position="Net 30 from invoice date.",
            )
        ],
    )


def _docx(tmp_path: Path) -> Path:
    doc = tmp_path / "Acme_MSA_$250k.docx"
    build_synthetic_docx(
        doc,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )
    return doc


def _mock_llm() -> MockLLMClient:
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
        return json.dumps({"evaluations": []})

    return MockLLMClient(handler=handler)


def _app(tmp_path: Path, settings: RulebookSettings, llm: MockLLMClient) -> TestClient:
    pb_path = tmp_path / "playbook.yaml"
    save_playbook(_playbook(), pb_path)
    api = create_app(
        playbook_path=pb_path,
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
        llm_factory=lambda: llm,
        triage_llm_factory=lambda: None,
    )
    return TestClient(api)


def _upload_review(client: TestClient, doc: Path):
    with doc.open("rb") as fh:
        return client.post(
            "/api/reviews/upload",
            files={
                "file": (
                    doc.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )


def test_concurrent_reservations_cannot_all_pass_the_same_cap(tmp_path: Path) -> None:
    db_path = tmp_path / "budget.db"
    RulebookDB(db_path).close()
    barrier = threading.Barrier(8)
    results: list[str | None] = []
    lock = threading.Lock()

    def worker() -> None:
        db = RulebookDB(db_path)
        try:
            barrier.wait(timeout=10)
            reservation_id = reserve_budget(
                db, estimate_usd=0.4, base_cap=1.0, kind="synthetic-concurrency-test"
            )
            with lock:
                results.append(reservation_id)
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert all(not thread.is_alive() for thread in threads)

    granted = [r for r in results if r]
    # At most two 0.40 reservations fit inside 1.00; the old check-then-charge
    # flow let every thread pass the check before any charge was recorded.
    assert len(granted) == 2

    db = RulebookDB(db_path)
    try:
        snapshot = budget_snapshot(db, 1.0)
        assert snapshot["today_spend_usd"] == 0.0
        assert snapshot["reserved_usd"] == pytest.approx(0.8)
        assert snapshot["remaining_usd"] == pytest.approx(0.2)
        assert snapshot["exceeded"] is False
        assert reserve_budget(db, estimate_usd=0.2, base_cap=1.0) is not None
        assert reserve_budget(db, estimate_usd=0.01, base_cap=1.0) is None
    finally:
        db.close()


def test_settlement_records_actual_and_releases_unused_reservation(tmp_path: Path) -> None:
    db = RulebookDB(tmp_path / "budget.db")
    try:
        first = reserve_budget(db, estimate_usd=0.4, base_cap=1.0)
        second = reserve_budget(db, estimate_usd=0.4, base_cap=1.0)
        assert first is not None and second is not None
        assert settle_reservation(db, first, 0.25) == 0.25
        snapshot = budget_snapshot(db, 1.0)
        assert snapshot["today_spend_usd"] == pytest.approx(0.25)
        assert snapshot["reserved_usd"] == pytest.approx(0.4)
        assert snapshot["remaining_usd"] == pytest.approx(0.35)
        # Actual cost above the estimate is still charged in full.
        assert settle_reservation(db, second, 0.6) == 0.6
        assert get_today_spend(db) == pytest.approx(0.85)
        assert budget_snapshot(db, 1.0)["reserved_usd"] == 0.0
        # Settling twice is idempotent and does not double-charge.
        assert settle_reservation(db, second, 0.6) == 0.6
        assert get_today_spend(db) == pytest.approx(0.85)

        failed = reserve_budget(db, estimate_usd=0.1, base_cap=1.0)
        assert failed is not None
        assert release_reservation(db, failed) is True
        assert release_reservation(db, failed) is False
        assert get_today_spend(db) == pytest.approx(0.85)
        assert budget_snapshot(db, 1.0)["reserved_usd"] == 0.0
    finally:
        db.close()


def test_add_today_spend_loses_no_increments_under_concurrency(tmp_path: Path) -> None:
    db_path = tmp_path / "budget.db"
    RulebookDB(db_path).close()
    barrier = threading.Barrier(8)

    def worker() -> None:
        db = RulebookDB(db_path)
        try:
            barrier.wait(timeout=10)
            for _ in range(25):
                add_today_spend(db, 0.001)
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    db = RulebookDB(db_path)
    try:
        assert get_today_spend(db) == pytest.approx(8 * 25 * 0.001, abs=1e-6)
    finally:
        db.close()


def test_concurrent_review_uploads_reserve_before_running_the_pipeline(
    tmp_path: Path,
) -> None:
    """Only one of several simultaneous starts can hold the remaining budget.

    A blocking MockLLM keeps the first review's reservation open while the
    other requests hit the same cap. The old route only checked the snapshot;
    every request got through and then charged after the pipeline finished.
    """
    doc = _docx(tmp_path)
    settings = RulebookSettings(_env_file=None, drive_max_spend_usd=5.0, rate_limit_reviews=20)
    estimate, source = estimate_review_reservation_usd(doc, settings, None)
    assert source != "unknown"
    assert estimate > 0
    settings = settings.model_copy(update={"drive_max_spend_usd": round(estimate * 1.5, 6)})

    started = threading.Event()
    release = threading.Event()

    def handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            started.set()
            release.wait(timeout=15)
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        return json.dumps({"evaluations": []})

    llm = MockLLMClient(handler=handler)
    client = _app(tmp_path, settings, llm)
    barrier = threading.Barrier(4)
    responses: list[object] = []
    responses_lock = threading.Lock()

    def worker() -> None:
        with TestClient(client.app) as thread_client:
            barrier.wait(timeout=10)
            response = _upload_review(thread_client, doc)
            with responses_lock:
                responses.append(response)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    assert started.wait(timeout=15), "the winning review did not reach the pipeline"
    deadline = time.monotonic() + 15
    while len(responses) < 3 and time.monotonic() < deadline:
        time.sleep(0.02)
    release.set()
    for thread in threads:
        thread.join(timeout=20)
    assert all(not thread.is_alive() for thread in threads)
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 402, 402, 402], statuses
    for response in responses:
        if response.status_code == 402:
            assert response.json()["budget_exceeded"] is True


def test_unknown_model_pricing_fails_closed_before_any_llm_call(tmp_path: Path) -> None:
    doc = _docx(tmp_path)
    settings = RulebookSettings(
        _env_file=None,
        provider="openai",
        model="synthetic-unlisted-model-xyz",
        drive_max_spend_usd=5.0,
    )
    llm = _mock_llm()
    client = _app(tmp_path, settings, llm)
    response = _upload_review(client, doc)
    assert response.status_code == 402, response.text
    body = response.json()
    assert body.get("pricing_unknown") is True
    assert "pricing" in body["detail"].lower()
    assert len(llm.calls) == 0


def test_unknown_model_uses_explicitly_configured_price(tmp_path: Path) -> None:
    doc = _docx(tmp_path)
    settings = RulebookSettings(
        _env_file=None,
        provider="openai",
        model="synthetic-unlisted-model-xyz",
        drive_max_spend_usd=5.0,
        unknown_model_input_cost_per_1m_usd=1.0,
        unknown_model_output_cost_per_1m_usd=2.0,
    )
    llm = _mock_llm()
    client = _app(tmp_path, settings, llm)
    response = _upload_review(client, doc)
    assert response.status_code == 200, response.text


def test_onboarding_ai_mining_is_blocked_by_the_same_budget(tmp_path: Path) -> None:
    settings = RulebookSettings(_env_file=None, drive_max_spend_usd=0.0001)
    llm = _mock_llm()
    client = _app(tmp_path, settings, llm)
    doc = _docx(tmp_path)
    with doc.open("rb") as fh:
        response = client.post(
            "/api/onboarding/complete",
            files=[("files", (doc.name, fh, "application/octet-stream"))],
            data={"use_ai_mining": "true"},
        )
    assert response.status_code == 402, response.text
    assert response.json()["budget_exceeded"] is True
    assert len(llm.calls) == 0


def test_llm_pr_consolidation_is_blocked_by_the_same_budget(tmp_path: Path) -> None:
    settings = RulebookSettings(_env_file=None, drive_max_spend_usd=0.0001)
    llm = _mock_llm()
    client = _app(tmp_path, settings, llm)
    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        db.save_pr(
            PlaybookPR(
                pr_id="pr-synthetic-budget",
                created_at="2026-12-13T00:00:00Z",
                status="pending",
                rule_id="payment_terms",
                theme="payment_terms",
                change_type="update_preferred",
                summary="Synthetic pending update",
                proposed_patch={"preferred_position": "Net 30 from invoice date."},
                supporting_deals=["Synthetic Deal"],
                evidence_count=1,
            )
        )
    finally:
        db.close()
    response = client.post("/api/prs/consolidate", json={"use_llm": True})
    assert response.status_code == 402, response.text
    assert response.json()["budget_exceeded"] is True
    assert len(llm.calls) == 0


def test_existing_exceeded_snapshot_still_writes_spend_key(tmp_path: Path) -> None:
    """The legacy spend metadata key remains the committed-spend source."""
    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        db.set_sync_meta(today_spend_key(), "1.250000")
        snapshot = budget_snapshot(db, 1.0)
        assert snapshot["today_spend_usd"] == pytest.approx(1.25)
        assert snapshot["exceeded"] is True
    finally:
        db.close()


def test_unknown_model_usage_is_repriced_with_configured_rates() -> None:
    priced = RulebookSettings(
        _env_file=None,
        provider="openai",
        model="synthetic-unlisted-model-xyz",
        unknown_model_input_cost_per_1m_usd=1.0,
        unknown_model_output_cost_per_1m_usd=2.0,
    )
    usage = LLMUsage(
        provider="openai",
        model="synthetic-unlisted-model-xyz",
        prompt_tokens=1_000_000,
        completion_tokens=1_000_000,
        cost_source="unknown",
        estimated_cost_usd=0.0,
    )
    assert usage_cost_usd(usage, priced) == pytest.approx(3.0)
    with pytest.raises(ValueError, match="Unknown model pricing"):
        usage_cost_usd(usage, RulebookSettings(_env_file=None))
