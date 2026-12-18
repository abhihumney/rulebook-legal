"""P1-5: cross-site mutation guard on the local API.

All fixtures are synthetic and no live LLM calls happen. The guard blocks
browser state-changing requests that carry cross-site fetch metadata or an
Origin outside the dashboard, Word taskpane, configured web origins, and the
API's own origin, while non-browser clients without either header still work.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings

BLOCKED_DETAIL = (
    "Cross-site state-changing requests are blocked. Use the Rulebook dashboard or "
    "send the request directly from a trusted client."
)
TEST_KEY = "p15-synthetic-api-key"


def _make_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    web_origins: str = "",
    api_key: str = "",
    base_url: str = "http://testserver",
) -> TestClient:
    monkeypatch.setenv("RULEBOOK_WEB_ORIGINS", web_origins)
    settings = RulebookSettings(_env_file=None, api_key=api_key)
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
    )
    return TestClient(api, base_url=base_url)


@pytest.mark.parametrize(
    ("origin", "web_origins"),
    [
        ("http://localhost:3000", ""),
        ("http://127.0.0.1:3000", ""),
        ("https://localhost:3443", ""),
        ("https://127.0.0.1:3443", ""),
        ("https://web.example", "https://web.example"),
        ("HTTP://LOCALHOST:3000/", ""),
        ("https://web.example", "https://other.example, https://WEB.EXAMPLE/"),
    ],
)
def test_allowed_origins_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    origin: str,
    web_origins: str,
) -> None:
    client = _make_client(tmp_path, monkeypatch, web_origins=web_origins)
    res = client.post("/api/onboarding/complete", headers={"Origin": origin})
    assert res.status_code == 200, res.text


def test_api_own_origin_allowed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _make_client(tmp_path, monkeypatch, base_url="http://127.0.0.1:8000")
    res = client.post(
        "/api/onboarding/complete",
        headers={"Origin": "http://127.0.0.1:8000"},
    )
    assert res.status_code == 200, res.text


def test_mutation_without_origin_or_fetch_metadata_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _make_client(tmp_path, monkeypatch)
    res = client.post("/api/onboarding/complete")
    assert res.status_code == 200, res.text


def test_evil_origin_is_rejected_without_echoing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sentinel_origin = "https://evil-sentinel.example"
    client = _make_client(tmp_path, monkeypatch)
    res = client.post("/api/onboarding/complete", headers={"Origin": sentinel_origin})
    assert res.status_code == 403
    assert res.json() == {"detail": BLOCKED_DETAIL}
    assert sentinel_origin not in res.text
    assert "evil-sentinel" not in res.text


@pytest.mark.parametrize("fetch_site", ["cross-site", "Cross-Site", "CROSS-SITE"])
def test_cross_site_fetch_metadata_is_rejected_without_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fetch_site: str
) -> None:
    client = _make_client(tmp_path, monkeypatch)
    res = client.post(
        "/api/onboarding/complete",
        headers={"Sec-Fetch-Site": fetch_site},
    )
    assert res.status_code == 403
    assert res.json() == {"detail": BLOCKED_DETAIL}


def test_cross_site_fetch_metadata_wins_even_for_allowed_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _make_client(tmp_path, monkeypatch)
    res = client.post(
        "/api/onboarding/complete",
        headers={"Origin": "http://localhost:3000", "Sec-Fetch-Site": "cross-site"},
    )
    assert res.status_code == 403
    assert res.json() == {"detail": BLOCKED_DETAIL}


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_all_state_changing_methods_under_api_are_guarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    client = _make_client(tmp_path, monkeypatch)
    res = client.request(
        method,
        "/api/onboarding/complete",
        headers={"Origin": "https://evil.example"},
    )
    assert res.status_code == 403
    assert res.json() == {"detail": BLOCKED_DETAIL}


def test_get_with_evil_origin_still_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _make_client(tmp_path, monkeypatch)
    res = client.get("/api/overview", headers={"Origin": "https://evil.example"})
    assert res.status_code == 200, res.text


def test_options_preflight_passes_through_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _make_client(tmp_path, monkeypatch)
    res = client.options(
        "/api/onboarding/complete",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert res.status_code == 200, res.text
    assert res.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_valid_api_key_with_evil_origin_is_still_blocked_and_no_origin_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _make_client(tmp_path, monkeypatch, api_key=TEST_KEY)
    sentinel_origin = "https://evil-sentinel.example"
    blocked = client.post(
        "/api/onboarding/complete",
        headers={"X-API-Key": TEST_KEY, "Origin": sentinel_origin},
    )
    assert blocked.status_code == 403
    assert blocked.json() == {"detail": BLOCKED_DETAIL}
    assert sentinel_origin not in blocked.text
    assert TEST_KEY not in blocked.text

    allowed = client.post(
        "/api/onboarding/complete",
        headers={"X-API-Key": TEST_KEY},
    )
    assert allowed.status_code == 200, allowed.text
    assert TEST_KEY not in allowed.text
