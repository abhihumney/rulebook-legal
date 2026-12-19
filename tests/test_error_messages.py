"""Client-facing error sanitisation tests (P1-4, synthetic fixtures only)."""

from __future__ import annotations

import json
import logging
import time
import warnings
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from lxml import etree

from rulebook.api.errors import (
    DOCX_PARSE_MESSAGE,
    MISSING_KEY_MESSAGE,
    TIMEOUT_MESSAGE,
    detail_with_code,
    friendly_error,
)
from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.llm.client import HTTPXLLMClient, MockLLMClient
from rulebook.models import ClauseDisposition, Playbook, PlaybookRule
from rulebook.playbook.store import save_playbook
from tests.conftest import build_synthetic_docx

SENTINEL = "SENTINEL_PROMPT_TEXT"
KEY_ENV_NAMES = (
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "META_API_KEY",
    "MODEL_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
)
SENTINEL_KEY = "SENTINEL_KEY_TEXT"


def _no_key_settings(**overrides: object) -> RulebookSettings:
    values: dict[str, object] = {
        "_env_file": None,
        "provider": "openrouter",
        "model": "google/gemini-3.5-flash-lite",
        "openrouter_api_key": None,
        "openai_api_key": None,
        "meta_api_key": None,
        "anthropic_api_key": None,
        "gemini_api_key": None,
    }
    values.update(overrides)
    return RulebookSettings(**values)  # type: ignore[arg-type]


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


def _save_playbook(tmp_path: Path) -> Path:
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
    return pb_path


def _client(
    tmp_path: Path,
    *,
    llm_factory: object = _build_mock_llm,
    triage_llm_factory: object = lambda: None,
    settings: RulebookSettings | None = None,
) -> TestClient:
    pb_path = _save_playbook(tmp_path)
    api = create_app(
        playbook_path=pb_path,
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings or _no_key_settings(),
        llm_factory=llm_factory,  # type: ignore[arg-type]
        triage_llm_factory=triage_llm_factory,  # type: ignore[arg-type]
    )
    return TestClient(api)


def _synthetic_docx(tmp_path: Path, name: str = "Synthetic_MSA.docx") -> Path:
    path = tmp_path / name
    build_synthetic_docx(
        path,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )
    return path


def _upload_review(client: TestClient, docx: Path, endpoint: str = "/api/reviews/upload"):
    with docx.open("rb") as fh:
        return client.post(
            endpoint,
            files={
                "file": (
                    docx.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )


def _poll_review_job(client: TestClient, job_id: str) -> dict:
    for _ in range(100):
        poll = client.get(f"/api/reviews/jobs/{job_id}")
        assert poll.status_code == 200
        body = poll.json()
        if body["status"] in ("completed", "incomplete", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError("review job did not finish")


def _poll_onboarding_job(client: TestClient, job_id: str) -> dict:
    for _ in range(100):
        poll = client.get(f"/api/onboarding/jobs/{job_id}")
        assert poll.status_code == 200
        body = poll.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError("onboarding job did not finish")


def _wait_no_run_folders(uploads: Path, timeout: float = 2.0) -> list[Path]:
    """Wait for the background worker's post-failure cleanup to finish."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        leftovers = list(uploads.glob("run_*"))
        if not leftovers:
            return []
        time.sleep(0.02)
    return list(uploads.glob("run_*"))


# ---------------------------------------------------------------------------
# Unit tests for friendly_error and detail_with_code
# ---------------------------------------------------------------------------


def test_friendly_error_timeout_hides_sentinel() -> None:
    exc = httpx.TimeoutException(f"{SENTINEL} timeout detail")
    message, code = friendly_error(exc, fallback="fallback", fallback_code="fallback_code")
    assert message == TIMEOUT_MESSAGE
    assert code == "llm_timeout"
    assert SENTINEL not in message


def test_friendly_error_http_status_error_includes_numeric_status_only() -> None:
    request = httpx.Request("POST", "https://provider.example/v1/chat/completions")
    response = httpx.Response(429, json={"error": f"{SENTINEL} provider body"}, request=request)
    exc = httpx.HTTPStatusError(f"{SENTINEL} status detail", request=request, response=response)

    message, code = friendly_error(exc, fallback="fallback", fallback_code="fallback_code")

    assert code == "llm_provider_error"
    assert "HTTP 429" in message
    assert message == (
        "The model provider rejected the request (HTTP 429). Check provider status, "
        "model name, and API key limits, then try again."
    )
    assert SENTINEL not in message
    assert "provider body" not in message


@pytest.mark.parametrize("env_name", KEY_ENV_NAMES)
def test_friendly_error_missing_api_key_matches_known_env_names_only(env_name: str) -> None:
    exc = RuntimeError(
        f"Missing API key '{env_name}' for provider 'openrouter'. "
        f"Set {env_name} in your environment or .env file. {SENTINEL_KEY}"
    )
    message, code = friendly_error(exc, fallback="fallback", fallback_code="fallback_code")
    assert message == MISSING_KEY_MESSAGE
    assert code == "llm_not_configured"
    assert SENTINEL_KEY not in message
    assert "Missing API key" not in message


def test_friendly_error_real_require_key_runtime_error_is_not_configured() -> None:
    llm = HTTPXLLMClient(_no_key_settings(provider="openai"))
    with pytest.raises(RuntimeError) as exc_info:
        llm.complete_text("system prompt", "user prompt")
    message, code = friendly_error(exc_info.value, fallback="fallback")
    assert message == MISSING_KEY_MESSAGE
    assert code == "llm_not_configured"


def test_friendly_error_unrecognised_runtime_error_falls_back_without_sentinel() -> None:
    for text in (
        SENTINEL,
        f"Missing API key 'UNKNOWN_KEY' for provider 'openrouter'. {SENTINEL}",
    ):
        exc = RuntimeError(text)
        message, code = friendly_error(
            exc, fallback="Safe fallback message.", fallback_code="review_failed"
        )
        assert (message, code) == ("Safe fallback message.", "review_failed")
        assert SENTINEL not in message


def test_friendly_error_matches_wrapped_missing_key_runtime_error() -> None:
    exc = RuntimeError(
        "Contract review failed: 0 of 1 clause groups completed. "
        "Missing API key 'ANTHROPIC_API_KEY' for provider 'anthropic'. "
        f"Set ANTHROPIC_API_KEY in your environment or .env file. {SENTINEL_KEY}"
    )
    message, code = friendly_error(exc, fallback="fallback", fallback_code="fallback_code")
    assert message == MISSING_KEY_MESSAGE
    assert code == "llm_not_configured"
    assert SENTINEL_KEY not in message


def test_friendly_error_parse_zip_and_xml_errors_map_to_invalid_document() -> None:
    errors = [
        zipfile.BadZipFile(f"{SENTINEL} zip"),
        ValueError(f"{SENTINEL} parse"),
        etree.XMLSyntaxError(f"{SENTINEL} xml", 0, 0, 0),
    ]
    for exc in errors:
        message, code = friendly_error(exc, fallback="fallback", fallback_code="fallback_code")
        assert message == DOCX_PARSE_MESSAGE
        assert code == "invalid_document"
        assert SENTINEL not in message


def test_friendly_error_generic_exception_uses_fallback_and_default_code() -> None:
    message, code = friendly_error(RuntimeError(f"{SENTINEL} generic"), fallback="Plain fallback.")
    assert (message, code) == ("Plain fallback.", "internal_error")
    assert SENTINEL not in message


def test_detail_with_code_appends_stable_code() -> None:
    assert (
        detail_with_code("Plain message.", "review_failed")
        == "Plain message. (error code: review_failed)"
    )


# ---------------------------------------------------------------------------
# Integration tests through the API
# ---------------------------------------------------------------------------


def test_sync_review_upload_sanitises_pipeline_exception(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def failing_handler(system_prompt: str, user_prompt: str) -> str:
        raise RuntimeError(SENTINEL)

    def failing_llm() -> MockLLMClient:
        return MockLLMClient(handler=failing_handler)

    client = _client(tmp_path, llm_factory=failing_llm)
    incoming = _synthetic_docx(tmp_path)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with caplog.at_level(logging.WARNING, logger="rulebook.api.server"):
            response = _upload_review(client, incoming)

    assert response.status_code == 500, response.text
    detail = response.json()["detail"]
    assert isinstance(detail, str)
    assert SENTINEL not in detail
    assert "RuntimeError" not in detail
    assert "(error code: review_failed)" in detail
    assert "Contract review failed" in detail
    assert list((tmp_path / "uploads").glob("run_*")) == []

    failed_records = [
        record for record in caplog.records if getattr(record, "event", "") == "review_failed"
    ]
    assert failed_records
    record = failed_records[-1]
    assert getattr(record, "error_type", "") == "RuntimeError"
    assert getattr(record, "error_code", "") == "review_failed"
    assert SENTINEL not in record.getMessage()
    assert all(SENTINEL not in str(value) for value in record.__dict__.values())


def test_async_review_job_failure_sanitises_error_and_sets_code(tmp_path: Path) -> None:
    def failing_handler(system_prompt: str, user_prompt: str) -> str:
        raise RuntimeError(SENTINEL)

    def failing_llm() -> MockLLMClient:
        return MockLLMClient(handler=failing_handler)

    client = _client(tmp_path, llm_factory=failing_llm)
    incoming = _synthetic_docx(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        start_resp = _upload_review(client, incoming, endpoint="/api/reviews/start")
        assert start_resp.status_code == 202, start_resp.text
        final_job = _poll_review_job(client, start_resp.json()["job_id"])

    assert final_job["status"] == "failed", final_job
    assert final_job["error_code"] == "review_failed"
    error = final_job["error"]
    assert isinstance(error, str)
    assert "(error code: review_failed)" in error
    assert SENTINEL not in error
    assert "RuntimeError" not in error
    assert SENTINEL not in json.dumps(final_job.get("steps", []))
    assert _wait_no_run_folders(tmp_path / "uploads") == []


def test_review_factory_error_is_sanitised_for_upload_and_start(tmp_path: Path) -> None:
    def failing_factory() -> MockLLMClient:
        raise RuntimeError(f"{SENTINEL} factory detail")

    client = _client(tmp_path, llm_factory=failing_factory)
    incoming = _synthetic_docx(tmp_path)

    for endpoint in ("/api/reviews/upload", "/api/reviews/start"):
        response = _upload_review(client, incoming, endpoint=endpoint)
        assert response.status_code == 400, (endpoint, response.text)
        detail = response.json()["detail"]
        assert SENTINEL not in detail
        assert "RuntimeError" not in detail
        assert "(error code: llm_config_error)" in detail
        assert "Could not configure the model provider" in detail
        assert list((tmp_path / "uploads").glob("run_*")) == []


def test_missing_provider_key_review_factory_returns_llm_not_configured(tmp_path: Path) -> None:
    def missing_key_factory() -> MockLLMClient:
        raise RuntimeError(
            "Missing API key 'OPENROUTER_API_KEY' for provider 'openrouter'. "
            f"Set OPENROUTER_API_KEY in your environment or .env file. {SENTINEL_KEY}"
        )

    client = _client(tmp_path, llm_factory=missing_key_factory)
    incoming = _synthetic_docx(tmp_path)

    for endpoint in ("/api/reviews/upload", "/api/reviews/start"):
        response = _upload_review(client, incoming, endpoint=endpoint)
        assert response.status_code == 400, (endpoint, response.text)
        detail = response.json()["detail"]
        assert detail == detail_with_code(MISSING_KEY_MESSAGE, "llm_not_configured")
        assert SENTINEL_KEY not in detail
        assert "Missing API key" not in detail


def test_sync_review_missing_provider_key_returns_friendly_400_without_live_call(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path, llm_factory=None, triage_llm_factory=None)
    incoming = _synthetic_docx(tmp_path)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        response = _upload_review(client, incoming)

    assert response.status_code == 400, response.text
    detail = response.json()["detail"]
    assert detail == detail_with_code(MISSING_KEY_MESSAGE, "llm_not_configured")
    assert "Missing API key" not in detail
    assert list((tmp_path / "uploads").glob("run_*")) == []


def test_onboarding_job_failure_sanitises_error_and_sets_code(tmp_path: Path) -> None:
    def failing_handler(system_prompt: str, user_prompt: str) -> str:
        raise RuntimeError(f"{SENTINEL} onboarding")

    def failing_llm() -> MockLLMClient:
        return MockLLMClient(handler=failing_handler)

    client = _client(tmp_path, llm_factory=failing_llm)
    template = _synthetic_docx(tmp_path, "Synthetic_Template.docx")
    with template.open("rb") as fh:
        start_resp = client.post(
            "/api/onboarding/start",
            data={
                "file_kinds_json": json.dumps({template.name: "template"}),
                "use_ai_mining": "true",
            },
            files=[
                (
                    "files",
                    (
                        template.name,
                        fh,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ),
                )
            ],
        )
    assert start_resp.status_code == 202, start_resp.text
    final_job = _poll_onboarding_job(client, start_resp.json()["job_id"])

    assert final_job["status"] == "failed", final_job
    assert final_job["error_code"] == "onboarding_failed"
    error = final_job["error"]
    assert isinstance(error, str)
    assert "(error code: onboarding_failed)" in error
    assert "Playbook setup failed" in error
    assert SENTINEL not in error
    assert "RuntimeError" not in error


def test_onboarding_factory_error_is_sanitised_for_complete_and_start(tmp_path: Path) -> None:
    def failing_factory() -> MockLLMClient:
        raise RuntimeError(f"{SENTINEL} onboarding factory")

    client = _client(tmp_path, llm_factory=failing_factory)
    doc = _synthetic_docx(tmp_path, "Synthetic_Template.docx")

    for endpoint in ("/api/onboarding/complete", "/api/onboarding/start"):
        with doc.open("rb") as fh:
            response = client.post(
                endpoint,
                data={
                    "file_kinds_json": json.dumps({doc.name: "template"}),
                    "use_ai_mining": "true",
                },
                files=[
                    (
                        "files",
                        (
                            doc.name,
                            fh,
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        ),
                    )
                ],
            )
        assert response.status_code == 400, (endpoint, response.text)
        detail = response.json()["detail"]
        assert SENTINEL not in detail
        assert "RuntimeError" not in detail
        assert "(error code: llm_config_error)" in detail
        assert "Could not configure the model provider" in detail


def test_consolidate_with_use_llm_and_no_provider_key_returns_400(tmp_path: Path) -> None:
    client = _client(tmp_path, llm_factory=None, triage_llm_factory=None)

    response = client.post("/api/prs/consolidate", json={"use_llm": True})

    assert response.status_code == 400, response.text
    detail = response.json()["detail"]
    assert detail == detail_with_code(MISSING_KEY_MESSAGE, "llm_not_configured")
    assert "Traceback" not in response.text
    assert "Missing API key" not in detail

    # The same call without LLM tie-breaking still succeeds without a key.
    ok = client.post("/api/prs/consolidate", json={"use_llm": False})
    assert ok.status_code == 200, ok.text
    assert ok.json()["before_count"] == 0


def test_consolidate_provider_failure_is_sanitised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from rulebook.api.routers import prs as prs_router

    def timeout_consolidate(*args: object, **kwargs: object) -> dict:
        raise httpx.TimeoutException(f"{SENTINEL} consolidation timeout")

    monkeypatch.setattr(prs_router, "consolidate_prs", timeout_consolidate)
    client = _client(tmp_path)

    response = client.post("/api/prs/consolidate", json={"use_llm": False})

    assert response.status_code == 500, response.text
    detail = response.json()["detail"]
    assert detail == detail_with_code(TIMEOUT_MESSAGE, "llm_timeout")
    assert SENTINEL not in detail
    assert "TimeoutException" not in detail
