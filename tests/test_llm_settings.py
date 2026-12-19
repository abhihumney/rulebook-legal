"""Tests for runtime LLM settings persistence, redaction, hot-reload, and live test route."""

from __future__ import annotations

import json
import logging
import stat
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.llm.settings_store import (
    PersistedLLMSettings,
    load_llm_settings,
    mask_api_key,
    validate_model_id,
    validate_ollama_base_url,
)
from rulebook.models import Playbook, PlaybookRule
from rulebook.playbook.store import save_playbook
from tests.conftest import build_synthetic_docx

SYNTHETIC_OPENROUTER_KEY = "sk-or-v1-synthetic-test-value-998877551"
SYNTHETIC_ANTHROPIC_KEY = "sk-ant-synthetic-test-value-112233445"
SYNTHETIC_OPENAI_KEY = "sk-proj-synthetic-test-value-556677889"
SYNTHETIC_GEMINI_KEY = "AIzaSyntheticTestValueForUnitTests123"
SYNTHETIC_META_KEY = "meta_synthetic_test_value_443322110"
SHARED_API_KEY = "synthetic-shared-api-key-123"

_REAL_HTTPX_CLIENT = httpx.Client


def _make_client(
    tmp_path: Path,
    *,
    env_overrides: dict[str, Any] | None = None,
) -> tuple[TestClient, Any]:
    kwargs: dict[str, Any] = {
        "_env_file": None,
        "provider": "openrouter",
        "model": "google/gemini-3.5-flash-lite",
        "openrouter_api_key": None,
        "anthropic_api_key": None,
        "openai_api_key": None,
        "gemini_api_key": None,
        "meta_api_key": None,
        "api_key": "",
    }
    if env_overrides:
        kwargs.update(env_overrides)
    settings = RulebookSettings(**kwargs)
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
    )
    return TestClient(api), api


def _install_mock_transport(monkeypatch: pytest.MonkeyPatch, handler: Any) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    def _recording_handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    def _factory(timeout: Any = None, **kwargs: Any) -> httpx.Client:
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(
            transport=httpx.MockTransport(_recording_handler),
            timeout=timeout,
            **kwargs,
        )

    monkeypatch.setattr(httpx, "Client", _factory)
    return requests


def test_mask_api_key_variants() -> None:
    assert mask_api_key("") == ""
    assert mask_api_key(None) == ""
    assert mask_api_key("   ") == ""
    assert mask_api_key("short12345") == "•••"
    assert mask_api_key(SYNTHETIC_OPENROUTER_KEY) == "sk-or-•••551"
    assert mask_api_key(SYNTHETIC_ANTHROPIC_KEY) == "sk-ant-•••445"
    assert mask_api_key(SYNTHETIC_OPENAI_KEY) == "sk-proj-•••889"
    assert mask_api_key(SYNTHETIC_GEMINI_KEY) == "AIza•••123"
    assert mask_api_key(SYNTHETIC_META_KEY) == "met•••110"


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("openrouter", "meta/muse-ember-1.1"),
        ("gemini", "gemini-2.5-pro/../../secret"),
        ("openai", "gpt-6-luna?foo=bar"),
        ("openai", "gpt-6-luna#frag"),
        ("openai", "gpt-6..luna"),
        ("openai", "bad model"),
    ],
)
def test_validate_model_id_blocks_injection_except_valid_openrouter_slash(
    provider: str, model: str
) -> None:
    if provider == "openrouter" and model == "meta/muse-ember-1.1":
        assert validate_model_id(provider, model) == "meta/muse-ember-1.1"
    else:
        with pytest.raises(ValueError):
            validate_model_id(provider, model)


@pytest.mark.parametrize(
    "bad_url",
    [
        "ftp://localhost:11434",
        "http://user:pass@localhost:11434",
        "http://localhost:11434?x=1",
        "http://localhost:11434#frag",
        "http://localhost:11434/admin",
        "http://169.254.169.254",
        "http://[fe80::1]:11434",
        "http://localhost:11434\nX-Injected: 1",
    ],
)
def test_validate_ollama_base_url_blocks_unsafe_urls(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_ollama_base_url(bad_url)


def test_validate_ollama_base_url_accepts_and_normalizes_valid_urls() -> None:
    assert validate_ollama_base_url("http://localhost:11434/") == "http://localhost:11434"
    assert (
        validate_ollama_base_url("http://host.docker.internal:11434///")
        == "http://host.docker.internal:11434"
    )
    assert (
        validate_ollama_base_url("https://ollama.internal:11434") == "https://ollama.internal:11434"
    )


def test_get_settings_default_unconfigured(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    res = client.get("/api/settings/llm")
    assert res.status_code == 200
    body = res.json()
    assert body["provider"] == "openrouter"
    assert body["has_key"] is False
    assert body["key_hint"] == ""
    assert body["configured"] is False
    assert body["requires_key"] is True
    assert body["openrouter_zdr"] is True
    assert body["source"] == "env"


def test_put_persists_0600_redacts_key_preserves_and_clears(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    client, _ = _make_client(tmp_path)

    with caplog.at_level(logging.INFO, logger="rulebook.api.server"):
        put_res = client.put(
            "/api/settings/llm",
            json={
                "provider": "openrouter",
                "model": "meta/muse-ember-1.1",
                "api_key": SYNTHETIC_OPENROUTER_KEY,
                "openrouter_zdr": True,
                "reasoning_effort": "max",
                "ollama_base_url": "http://localhost:11434",
            },
        )
    assert put_res.status_code == 200, put_res.text
    assert SYNTHETIC_OPENROUTER_KEY not in put_res.text
    assert SYNTHETIC_OPENROUTER_KEY not in caplog.text

    settings_file = tmp_path / "llm_settings.json"
    assert settings_file.exists()
    assert stat.S_IMODE(settings_file.stat().st_mode) == 0o600

    body = put_res.json()
    assert body["provider"] == "openrouter"
    assert body["model"] == "meta/muse-ember-1.1"
    assert body["has_key"] is True
    assert body["key_hint"] == "sk-or-•••551"
    assert body["key_source"] == "ui"
    assert body["configured"] is True
    assert body["openrouter_zdr"] is True
    assert body["reasoning_effort"] == "max"
    assert body["source"] == "ui"

    # GET never leaks the raw key
    get_res = client.get("/api/settings/llm")
    assert get_res.status_code == 200
    assert SYNTHETIC_OPENROUTER_KEY not in get_res.text
    assert get_res.json()["key_hint"] == "sk-or-•••551"

    # Blank api_key preserves saved key
    update_res = client.put(
        "/api/settings/llm",
        json={
            "provider": "openrouter",
            "model": "google/gemini-3.5-flash-lite",
            "api_key": "   ",
            "openrouter_zdr": False,
            "reasoning_effort": "medium",
            "ollama_base_url": "http://localhost:11434",
        },
    )
    assert update_res.status_code == 200
    assert update_res.json()["has_key"] is True
    assert update_res.json()["key_hint"] == "sk-or-•••551"
    assert update_res.json()["openrouter_zdr"] is False
    assert update_res.json()["reasoning_effort"] == "medium"

    # clear_api_key removes UI-saved key
    clear_res = client.put(
        "/api/settings/llm",
        json={
            "provider": "openrouter",
            "model": "google/gemini-3.5-flash-lite",
            "clear_api_key": True,
            "openrouter_zdr": True,
            "reasoning_effort": "low",
            "ollama_base_url": "http://localhost:11434",
        },
    )
    assert clear_res.status_code == 200
    assert clear_res.json()["has_key"] is False
    assert clear_res.json()["configured"] is False


def test_invalid_api_key_is_rejected_without_echoing_secret(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    bad_secret = "sk-or-bad secret with spaces-999"
    res = client.put(
        "/api/settings/llm",
        json={
            "provider": "openrouter",
            "model": "meta/muse-ember-1.1",
            "api_key": bad_secret,
        },
    )
    assert res.status_code == 400
    assert bad_secret not in res.text
    assert "llm_invalid_key" in res.text


def test_hot_reload_updates_overview_estimate_and_clears_stale_triage_model(
    tmp_path: Path,
) -> None:
    save_playbook(
        Playbook(
            name="Test PB",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    lock_state="approved",
                    preferred_position="Net 30",
                )
            ],
        ),
        tmp_path / "playbook.yaml",
    )
    docx_path = tmp_path / "sample.docx"
    build_synthetic_docx(
        docx_path,
        [{"text": "Payment Terms. Customer shall pay within 60 days of invoice."}],
    )

    client, _ = _make_client(
        tmp_path,
        env_overrides={
            "provider": "openrouter",
            "model": "google/gemini-3.5-flash-lite",
            "triage_model": "openrouter/stale-triage",
            "openrouter_api_key": SYNTHETIC_OPENROUTER_KEY,
        },
    )

    ov_before = client.get("/api/overview").json()
    assert ov_before["llm"]["provider"] == "openrouter"
    assert ov_before["llm"]["triage_model"] == "openrouter/stale-triage"
    assert ov_before["llm"]["configured"] is True

    # Switch live to local Ollama (no key required, stale triage_model cleared!)
    put_res = client.put(
        "/api/settings/llm",
        json={
            "provider": "ollama",
            "model": "llama3.1:8b",
            "openrouter_zdr": True,
            "reasoning_effort": "low",
            "ollama_base_url": "http://host.docker.internal:11434",
        },
    )
    assert put_res.status_code == 200
    assert put_res.json()["configured"] is True
    assert put_res.json()["requires_key"] is False

    ov_after = client.get("/api/overview").json()
    assert ov_after["llm"]["provider"] == "ollama"
    assert ov_after["llm"]["model"] == "llama3.1:8b"
    assert ov_after["llm"]["triage_model"] == ""
    assert ov_after["llm"]["configured"] is True

    # Estimate immediately uses Ollama ($0)
    with docx_path.open("rb") as fh:
        est = client.post(
            "/api/reviews/estimate",
            files={
                "file": (
                    docx_path.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
    assert est.status_code == 200
    assert est.json()["estimated_cost_usd"] == 0.0

    # Persisted file survives a simulated container restart (new create_app instance)
    client2, _ = _make_client(
        tmp_path,
        env_overrides={
            "provider": "openrouter",
            "model": "google/gemini-3.5-flash-lite",
            "triage_model": "openrouter/stale-triage",
            "openrouter_api_key": SYNTHETIC_OPENROUTER_KEY,
        },
    )
    ov_restarted = client2.get("/api/overview").json()
    assert ov_restarted["llm"]["provider"] == "ollama"
    assert ov_restarted["llm"]["model"] == "llama3.1:8b"
    assert ov_restarted["llm"]["triage_model"] == ""


def test_corrupt_settings_file_falls_back_gracefully(tmp_path: Path) -> None:
    (tmp_path / "llm_settings.json").write_text("[not-an-object", encoding="utf-8")
    assert load_llm_settings(tmp_path / "llm_settings.json") is None
    client, _ = _make_client(
        tmp_path,
        env_overrides={"openrouter_api_key": SYNTHETIC_OPENROUTER_KEY},
    )
    res = client.get("/api/settings/llm")
    assert res.status_code == 200
    assert res.json()["source"] == "env"
    assert res.json()["key_source"] == "env"
    assert res.json()["has_key"] is True


def test_ui_falls_back_to_env_key_when_ui_key_unset(tmp_path: Path) -> None:
    client, _ = _make_client(
        tmp_path,
        env_overrides={
            "provider": "openrouter",
            "openrouter_api_key": SYNTHETIC_OPENROUTER_KEY,
        },
    )
    res = client.put(
        "/api/settings/llm",
        json={
            "provider": "openrouter",
            "model": "meta/muse-ember-1.1",
            "openrouter_zdr": True,
            "reasoning_effort": "max",
            "ollama_base_url": "http://localhost:11434",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "ui"
    assert body["key_source"] == "env"
    assert body["has_key"] is True
    assert body["key_hint"] == "sk-or-•••551"


def test_connection_test_openrouter_zdr_on_and_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = _install_mock_transport(
        monkeypatch,
        lambda req: httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "OK"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            },
        ),
    )
    client, _ = _make_client(tmp_path)

    res_zdr = client.post(
        "/api/settings/llm/test",
        json={
            "provider": "openrouter",
            "model": "meta/muse-ember-1.1",
            "api_key": SYNTHETIC_OPENROUTER_KEY,
            "openrouter_zdr": True,
            "reasoning_effort": "max",
        },
    )
    assert res_zdr.status_code == 200
    body_zdr = res_zdr.json()
    assert body_zdr["ok"] is True
    assert body_zdr["zdr_active"] is True
    assert "Zero Data Retention (ZDR) routing is active" in body_zdr["message"]
    assert SYNTHETIC_OPENROUTER_KEY not in res_zdr.text
    sent_body = json.loads(recorded[-1].content)
    assert sent_body["provider"] == {"data_collection": "deny"}
    assert sent_body["max_tokens"] == 64

    res_no_zdr = client.post(
        "/api/settings/llm/test",
        json={
            "provider": "openrouter",
            "model": "meta/muse-ember-1.1",
            "api_key": SYNTHETIC_OPENROUTER_KEY,
            "openrouter_zdr": False,
        },
    )
    assert res_no_zdr.status_code == 200
    assert res_no_zdr.json()["zdr_active"] is False
    assert "off" in res_no_zdr.json()["message"].lower()
    assert "provider" not in json.loads(recorded[-1].content)


def test_connection_test_direct_providers_use_compatible_payloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "anthropic.com" in url:
            body = json.loads(req.content)
            assert "reasoning_effort" not in body
            return httpx.Response(
                200, json={"content": [{"type": "text", "text": "OK"}], "usage": {}}
            )
        if "generativelanguage.googleapis.com" in url:
            body = json.loads(req.content)
            assert "reasoning_effort" not in body
            assert "max_tokens" not in body
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                    "usageMetadata": {},
                },
            )
        if "api.openai.com" in url:
            body = json.loads(req.content)
            assert "max_tokens" not in body
            assert body["reasoning_effort"] == "low"
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "OK"}}], "usage": {}}
            )
        if "api.meta.ai" in url:
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "OK"}}], "usage": {}}
            )
        raise AssertionError(f"Unexpected URL: {url}")

    _install_mock_transport(monkeypatch, _handler)
    client, _ = _make_client(tmp_path)

    for provider, model, key in (
        ("anthropic", "claude-sonnet-4-6", SYNTHETIC_ANTHROPIC_KEY),
        ("gemini", "gemini-3.5-flash-lite", SYNTHETIC_GEMINI_KEY),
        ("openai", "gpt-6-luna", SYNTHETIC_OPENAI_KEY),
        ("meta", "muse-ember-1.1", SYNTHETIC_META_KEY),
    ):
        res = client.post(
            "/api/settings/llm/test",
            json={"provider": provider, "model": model, "api_key": key},
        )
        assert res.status_code == 200, (provider, res.text)
        assert res.json()["ok"] is True
        assert key not in res.text


def test_connection_test_ollama_tags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _handler(req: httpx.Request) -> httpx.Response:
        assert str(req.url) == "http://host.docker.internal:11434/api/tags"
        return httpx.Response(200, json={"models": [{"name": "llama3.1:8b"}]})

    _install_mock_transport(monkeypatch, _handler)
    client, _ = _make_client(tmp_path)

    ok_res = client.post(
        "/api/settings/llm/test",
        json={
            "provider": "ollama",
            "model": "llama3.1:8b",
            "ollama_base_url": "http://host.docker.internal:11434",
        },
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["ok"] is True
    assert "offline" in ok_res.json()["message"].lower()

    missing_res = client.post(
        "/api/settings/llm/test",
        json={
            "provider": "ollama",
            "model": "qwen2.5:14b",
            "ollama_base_url": "http://host.docker.internal:11434",
        },
    )
    assert missing_res.status_code == 200
    assert missing_res.json()["ok"] is False
    assert missing_res.json()["error_code"] == "llm_model_not_found"


def test_connection_test_error_mapping_hides_body_and_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    statuses = [401, 402, 404, 429]
    index = 0

    def _handler(req: httpx.Request) -> httpx.Response:
        nonlocal index
        status = statuses[index]
        index += 1
        return httpx.Response(
            status, json={"error": f"SENSITIVE_UPSTREAM_BODY {SYNTHETIC_OPENROUTER_KEY}"}
        )

    _install_mock_transport(monkeypatch, _handler)
    client, _ = _make_client(tmp_path)

    expected_codes = [
        "llm_auth_failed",
        "llm_insufficient_credits",
        "llm_model_not_found",
        "llm_rate_limited",
    ]
    for code in expected_codes:
        res = client.post(
            "/api/settings/llm/test",
            json={
                "provider": "openrouter",
                "model": "meta/muse-ember-1.1",
                "api_key": SYNTHETIC_OPENROUTER_KEY,
                "openrouter_zdr": True,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is False
        assert body["error_code"] == code
        assert "SENSITIVE_UPSTREAM_BODY" not in res.text
        assert SYNTHETIC_OPENROUTER_KEY not in res.text
        if code == "llm_model_not_found":
            assert "ZDR" in body["message"]


def test_settings_endpoints_enforce_api_key_and_csrf_guard(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path, env_overrides={"api_key": SHARED_API_KEY})

    assert client.get("/api/settings/llm").status_code == 401
    assert (
        client.put(
            "/api/settings/llm", json={"provider": "ollama", "model": "llama3.1:8b"}
        ).status_code
        == 401
    )
    assert client.post("/api/settings/llm/test", json={}).status_code == 401

    headers = {"X-API-Key": SHARED_API_KEY}
    assert client.get("/api/settings/llm", headers=headers).status_code == 200

    evil_headers = {**headers, "Origin": "https://evil.example"}
    assert (
        client.put(
            "/api/settings/llm",
            headers=evil_headers,
            json={"provider": "ollama", "model": "llama3.1:8b"},
        ).status_code
        == 403
    )
    cross_site_headers = {**headers, "Sec-Fetch-Site": "cross-site"}
    assert (
        client.post("/api/settings/llm/test", headers=cross_site_headers, json={}).status_code
        == 403
    )


def test_persisted_model_rejects_empty_model() -> None:
    with pytest.raises(ValueError):
        PersistedLLMSettings(provider="openrouter", model="   ")


def test_connection_test_rate_limited(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from rulebook.api import server as server_module
    from rulebook.api.routers import settings as settings_router

    monkeypatch.setattr(server_module, "LLM_TEST_RATE_LIMIT", 2)
    monkeypatch.setattr(settings_router, "LLM_TEST_RATE_LIMIT", 2)
    _install_mock_transport(
        monkeypatch,
        lambda req: httpx.Response(200, json={"models": [{"name": "llama3.1:8b"}]}),
    )
    client, _ = _make_client(tmp_path)
    payload = {
        "provider": "ollama",
        "model": "llama3.1:8b",
        "ollama_base_url": "http://localhost:11434",
    }
    assert client.post("/api/settings/llm/test", json=payload).status_code == 200
    assert client.post("/api/settings/llm/test", json=payload).status_code == 200
    limited = client.post("/api/settings/llm/test", json=payload)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
