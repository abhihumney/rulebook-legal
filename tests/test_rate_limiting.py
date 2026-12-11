"""WC-35: in-process rate limits on the expensive API endpoints.

Review starts (async ``/api/reviews/start`` and sync
``/api/reviews/upload``, sharing one bucket) and onboarding starts
that stage files (async ``/api/onboarding/start`` and sync
``/api/onboarding/complete``, sharing one bucket) are limited by a
sliding window per client address as seen by the API. Over-limit
requests get HTTP 429 with a plain-English detail and a
``Retry-After`` header. All documents here are synthetic fixtures
run at $0 through ``MockLLMClient``.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from conftest import build_synthetic_docx
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rulebook.api.server import SlidingWindowRateLimiter, create_app
from rulebook.config import RulebookSettings
from rulebook.drive.sync import today_spend_key
from rulebook.llm.client import MockLLMClient
from rulebook.logging_config import JsonFormatter
from rulebook.models import Playbook, PlaybookRule
from rulebook.playbook.store import RulebookDB, save_playbook

REPO_ROOT = Path(__file__).resolve().parent.parent
MARKER = "SYNTHETICRATEMARKER"


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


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


def _make_client(tmp_path: Path, **setting_overrides: object) -> TestClient:
    pb_path = tmp_path / "playbook.yaml"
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
    settings = RulebookSettings(_env_file=None, **setting_overrides)
    api = create_app(
        playbook_path=pb_path,
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
        llm_factory=_mock_llm,
        triage_llm_factory=lambda: None,
    )
    return TestClient(api)


def _synthetic_docx(tmp_path: Path, name: str = "Acme_MSA_$250k.docx") -> Path:
    doc = tmp_path / name
    build_synthetic_docx(
        doc,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )
    return doc


def _post_review_start(client: TestClient, doc: Path, **kwargs: object) -> object:
    with doc.open("rb") as fh:
        return client.post(
            "/api/reviews/start",
            files={
                "file": (
                    doc.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
            **kwargs,
        )


def _post_review_upload(client: TestClient, doc: Path) -> object:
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


def _post_onboarding_complete(client: TestClient, doc: Path) -> object:
    with doc.open("rb") as fh:
        return client.post(
            "/api/onboarding/complete",
            files=[("files", (doc.name, fh, "application/octet-stream"))],
        )


# ---------------------------------------------------------------------------
# Limiter unit behavior (fake clock: no sleeping, no wall-clock dependence)
# ---------------------------------------------------------------------------


def test_limiter_allows_up_to_limit_then_reports_retry_after() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(2, 100, clock=clock)
    assert limiter.check("client-a") is None
    clock.now += 10
    assert limiter.check("client-a") is None
    retry_after = limiter.check("client-a")
    assert retry_after is not None
    assert retry_after == pytest.approx(90.0)


def test_limiter_keys_are_independent() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(1, 100, clock=clock)
    assert limiter.check("client-a") is None
    assert limiter.check("client-a") is not None
    assert limiter.check("client-b") is None
    assert limiter.check("client-b") is not None


def test_limiter_window_expiry_boundary_and_rejections_do_not_consume() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(1, 100, clock=clock)
    assert limiter.check("client-a") is None
    clock.now += 50
    # Rejected hits are not recorded: the wait still counts down to the
    # original hit expiring at t=1100, not to this rejection.
    assert limiter.check("client-a") == pytest.approx(50.0)
    clock.now = 1099.0
    assert limiter.check("client-a") == pytest.approx(1.0)
    clock.now = 1100.0
    assert limiter.check("client-a") is None


def test_limiter_zero_limit_disables() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(0, 100, clock=clock)
    for _ in range(5):
        assert limiter.check("client-a") is None


def test_rate_limit_settings_defaults_env_and_validation(monkeypatch) -> None:
    defaults = RulebookSettings(_env_file=None)
    assert defaults.rate_limit_window_seconds == 3600
    assert defaults.rate_limit_reviews == 60
    assert defaults.rate_limit_onboarding == 10
    monkeypatch.setenv("RULEBOOK_RATE_LIMIT_WINDOW_SECONDS", "600")
    monkeypatch.setenv("RULEBOOK_RATE_LIMIT_REVIEWS", "3")
    monkeypatch.setenv("RULEBOOK_RATE_LIMIT_ONBOARDING", "0")
    loaded = RulebookSettings(_env_file=None)
    assert loaded.rate_limit_window_seconds == 600
    assert loaded.rate_limit_reviews == 3
    assert loaded.rate_limit_onboarding == 0
    with pytest.raises(ValidationError):
        RulebookSettings(_env_file=None, rate_limit_reviews=-1)
    with pytest.raises(ValidationError):
        RulebookSettings(_env_file=None, rate_limit_window_seconds=0)


# ---------------------------------------------------------------------------
# API integration: reviews
# ---------------------------------------------------------------------------


def test_review_start_rate_limited_with_429_retry_after_and_no_forwarded_for_bypass(
    tmp_path: Path,
) -> None:
    client = _make_client(tmp_path, rate_limit_reviews=2)
    doc = _synthetic_docx(tmp_path)
    assert _post_review_start(client, doc).status_code == 202
    assert _post_review_start(client, doc).status_code == 202
    blocked = _post_review_start(client, doc)
    assert blocked.status_code == 429, blocked.text
    detail = blocked.json()["detail"]
    assert "Too many review requests" in detail
    assert "wait" in detail
    assert "daily spend budget" in detail
    retry_after = int(blocked.headers["retry-after"])
    assert 0 < retry_after <= 3600
    # X-Forwarded-For is not trusted (no trusted-proxy chain exists):
    # rotating it does not reset the bucket.
    spoofed = _post_review_start(client, doc, headers={"X-Forwarded-For": "203.0.113.7"})
    assert spoofed.status_code == 429


def test_review_upload_shares_bucket_with_review_start(tmp_path: Path) -> None:
    client = _make_client(tmp_path, rate_limit_reviews=1)
    doc = _synthetic_docx(tmp_path)
    assert _post_review_start(client, doc).status_code == 202
    blocked = _post_review_upload(client, doc)
    assert blocked.status_code == 429, blocked.text
    assert "Too many review requests" in blocked.json()["detail"]


def test_budget_blocked_attempt_does_not_consume_review_quota(tmp_path: Path) -> None:
    client = _make_client(tmp_path, rate_limit_reviews=1, drive_max_spend_usd=1.0)
    doc = _synthetic_docx(tmp_path)
    db = RulebookDB(tmp_path / "rulebook.db")
    db.set_sync_meta(today_spend_key(), "1.250000")
    db.close()
    blocked_budget = _post_review_upload(client, doc)
    assert blocked_budget.status_code == 402, blocked_budget.text
    assert blocked_budget.json()["budget_exceeded"] is True
    assert client.post("/api/budget/add", json={"add_usd": 10.0}).status_code == 200
    # The 402 attempt above must not have consumed the single slot.
    assert _post_review_upload(client, doc).status_code == 200
    assert _post_review_upload(client, doc).status_code == 429


def test_cheap_endpoints_stay_available_when_review_limit_hit(tmp_path: Path) -> None:
    client = _make_client(tmp_path, rate_limit_reviews=1)
    doc = _synthetic_docx(tmp_path)
    assert _post_review_start(client, doc).status_code == 202
    assert _post_review_start(client, doc).status_code == 429
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/overview").status_code == 200
    # The $0 estimate parses the upload locally and starts no job, so
    # it is not part of the limited expensive categories.
    with doc.open("rb") as fh:
        est = client.post(
            "/api/reviews/estimate",
            files={"file": (doc.name, fh, "application/octet-stream")},
            data={"paper_type": "auto"},
        )
    assert est.status_code == 200, est.text


def test_rate_limit_disabled_allows_repeated_review_starts(tmp_path: Path) -> None:
    client = _make_client(tmp_path, rate_limit_reviews=0)
    doc = _synthetic_docx(tmp_path)
    for _ in range(3):
        assert _post_review_start(client, doc).status_code == 202


def test_rate_limit_log_carries_category_only(tmp_path: Path, caplog) -> None:
    client = _make_client(tmp_path, rate_limit_reviews=1)
    doc = _synthetic_docx(tmp_path, name=f"{MARKER}_MSA_$250k.docx")
    assert _post_review_start(client, doc).status_code == 202
    with caplog.at_level(logging.WARNING, logger="rulebook.api.server"):
        assert _post_review_start(client, doc).status_code == 429
    record = next(r for r in caplog.records if getattr(r, "event", "") == "rate_limit_exceeded")
    assert record.category == "review"  # type: ignore[attr-defined]
    formatted = JsonFormatter().format(record)
    assert MARKER not in formatted
    assert "testclient" not in formatted


# ---------------------------------------------------------------------------
# API integration: onboarding
# ---------------------------------------------------------------------------


def test_onboarding_complete_rate_limited_after_first_staged_batch(tmp_path: Path) -> None:
    client = _make_client(tmp_path, rate_limit_onboarding=1)
    doc = _synthetic_docx(tmp_path, name="Vendor_Template.docx")
    assert _post_onboarding_complete(client, doc).status_code == 200
    blocked = _post_onboarding_complete(client, doc)
    assert blocked.status_code == 429, blocked.text
    assert "Too many onboarding requests" in blocked.json()["detail"]
    assert int(blocked.headers["retry-after"]) > 0


def test_onboarding_start_shares_bucket_with_complete(tmp_path: Path) -> None:
    client = _make_client(tmp_path, rate_limit_onboarding=1)
    doc = _synthetic_docx(tmp_path, name="Vendor_Template.docx")
    with doc.open("rb") as fh:
        started = client.post(
            "/api/onboarding/start",
            files=[("files", (doc.name, fh, "application/octet-stream"))],
        )
    assert started.status_code == 202, started.text
    assert _post_onboarding_complete(client, doc).status_code == 429


def test_profile_only_onboarding_is_not_rate_limited(tmp_path: Path) -> None:
    client = _make_client(tmp_path, rate_limit_onboarding=1)
    doc = _synthetic_docx(tmp_path, name="Vendor_Template.docx")
    assert _post_onboarding_complete(client, doc).status_code == 200
    # No files staged: the cheap profile-only path stages nothing and
    # does not consume the onboarding bucket.
    res = client.post("/api/onboarding/complete")
    assert res.status_code == 200, res.text


# ---------------------------------------------------------------------------
# Docs stay in sync with the behavior above
# ---------------------------------------------------------------------------


def test_docs_describe_rate_limits_settings_and_budget_guard() -> None:
    deployment = (REPO_ROOT / "docs" / "deployment.md").read_text(encoding="utf-8")
    api_page = (REPO_ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    privacy = (REPO_ROOT / "docs" / "PRIVACY_AND_SECURITY.md").read_text(encoding="utf-8")
    architecture = (REPO_ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    for text in (deployment, api_page, privacy):
        assert "RULEBOOK_RATE_LIMIT_REVIEWS" in text
        assert "429" in text
        assert "No rate limiting yet" not in text
    assert "RULEBOOK_RATE_LIMIT_ONBOARDING" in deployment
    assert "RULEBOOK_RATE_LIMIT_WINDOW_SECONDS" in deployment
    assert "daily spend" in deployment.lower()
    assert "WC-35" in deployment
    assert "WC-35" in privacy
    assert "no rate limiting beyond" not in architecture.lower()
