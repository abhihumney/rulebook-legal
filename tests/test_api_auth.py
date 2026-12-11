"""WC-33: optional shared API key for the FastAPI backend.

Modes covered: unset or blank ``RULEBOOK_API_KEY`` is a no-op (local UX
unchanged); a configured key requires ``X-API-Key`` or
``Authorization: Bearer <key>`` on ``/api/*`` and rejects anything else
with a plain-English 401. All key values here are synthetic test values.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings

TEST_KEY = "wc33-synthetic-test-key"


def _make_client(tmp_path: Path, *, api_key: str = "") -> TestClient:
    settings = RulebookSettings(_env_file=None, api_key=api_key)
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
    )
    return TestClient(api)


def test_api_key_unset_is_noop(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.get("/api/overview")
    assert res.status_code == 200
    res = client.post("/api/budget/add", json={"add_usd": 1.0})
    assert res.status_code == 200


def test_api_key_blank_is_noop(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key="   ")
    res = client.get("/api/overview")
    assert res.status_code == 200


def test_api_key_missing_header_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key=TEST_KEY)
    res = client.get("/api/overview")
    assert res.status_code == 401
    detail = res.json()["detail"]
    assert "API key is required" in detail
    assert "X-API-Key" in detail
    assert TEST_KEY not in res.text


def test_api_key_wrong_key_rejected_and_not_echoed(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key=TEST_KEY)
    res = client.get("/api/overview", headers={"X-API-Key": "wrong-synthetic-key"})
    assert res.status_code == 401
    assert "wrong-synthetic-key" not in res.text
    assert TEST_KEY not in res.text


def test_api_key_x_api_key_header_accepted(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key=TEST_KEY)
    res = client.get("/api/overview", headers={"X-API-Key": TEST_KEY})
    assert res.status_code == 200
    assert TEST_KEY not in res.text


def test_api_key_bearer_header_accepted(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key=TEST_KEY)
    res = client.get("/api/overview", headers={"Authorization": f"Bearer {TEST_KEY}"})
    assert res.status_code == 200


def test_api_key_malformed_authorization_rejected(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key=TEST_KEY)
    res = client.get("/api/overview", headers={"Authorization": f"Token {TEST_KEY}"})
    assert res.status_code == 401


def test_api_key_protects_mutating_endpoints(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key=TEST_KEY)
    res = client.post("/api/budget/add", json={"add_usd": 1.0})
    assert res.status_code == 401
    res = client.post(
        "/api/budget/add",
        json={"add_usd": 1.0},
        headers={"X-API-Key": TEST_KEY},
    )
    assert res.status_code == 200
    assert res.json()["added_usd"] == 1.0


def test_api_key_loaded_from_env(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("RULEBOOK_API_KEY", TEST_KEY)
    settings = RulebookSettings(_env_file=None)
    assert settings.api_key.get_secret_value() == TEST_KEY
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
    )
    client = TestClient(api)
    assert client.get("/api/overview").status_code == 401
    res = client.get("/api/overview", headers={"X-API-Key": TEST_KEY})
    assert res.status_code == 200


def test_api_key_not_exposed_in_settings_repr() -> None:
    settings = RulebookSettings(_env_file=None, api_key=TEST_KEY)
    assert TEST_KEY not in repr(settings)
