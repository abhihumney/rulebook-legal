"""Regression tests for proxy-header trust on the CLI API server (review #1).

Uvicorn's default ``proxy_headers=True`` trusts ``X-Forwarded-For`` from a
loopback peer. Because the rate limiter keys on ``request.client.host``,
a local caller could rotate that header and bypass the review/onboarding
burst guard. These tests start a real Uvicorn server with the same
options as ``rulebook serve`` rather than relying on TestClient.
"""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from conftest import build_synthetic_docx

from rulebook.api.server import create_app
from rulebook.commands.serve import uvicorn_server_kwargs
from rulebook.config import RulebookSettings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(port: int, server: uvicorn.Server, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started:
            return
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=0.2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.02)
    raise AssertionError("real Uvicorn test server did not start")


def test_serve_uvicorn_options_disable_proxy_header_trust() -> None:
    opts = uvicorn_server_kwargs("127.0.0.1", 8765)
    assert opts["host"] == "127.0.0.1"
    assert opts["port"] == 8765
    assert opts["proxy_headers"] is False
    # With proxy_headers off no peer is allowed to supply forwarding headers;
    # keep the allow-list empty as belt-and-suspenders for older Uvicorn.
    assert opts.get("forwarded_allow_ips", "") == ""


@pytest.mark.parametrize(
    ("header", "value"),
    [
        ("X-Forwarded-For", "203.0.113.99"),
        ("Forwarded", "for=203.0.113.99;proto=https"),
        ("X-Real-IP", "203.0.113.99"),
    ],
)
def test_forwarded_header_cannot_bypass_rate_limit_on_real_uvicorn_server(
    tmp_path: Path, header: str, value: str
) -> None:
    """A spoofed forwarding header must not reset the limiter's client bucket.

    The first onboarding request consumes the single allowed slot from
    127.0.0.1. A second request from the same loopback peer with a spoofed
    forwarding header must still be rejected with 429. With Uvicorn's default
    proxy trust the second request would be attributed to the spoofed
    address and return 200 instead.
    """
    doc = tmp_path / "Synthetic_Deal.docx"
    build_synthetic_docx(
        doc,
        [{"text": "2. Payment Terms. Customer shall pay invoices within thirty (30) days."}],
    )
    settings = RulebookSettings(
        _env_file=None,
        rate_limit_onboarding=1,
        rate_limit_reviews=1,
    )
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
        llm_factory=lambda: None,
        triage_llm_factory=lambda: None,
    )
    port = _free_port()
    config = uvicorn.Config(api, log_level="warning", **uvicorn_server_kwargs("127.0.0.1", port))
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        _wait_for_server(port, server)
        url = f"http://127.0.0.1:{port}/api/onboarding/complete"
        content = doc.read_bytes()
        with httpx.Client(timeout=30.0) as client:
            first = client.post(
                url,
                files={"files": (doc.name, content, "application/octet-stream")},
            )
            assert first.status_code == 200, first.text
            spoofed = client.post(
                url,
                files={"files": (doc.name, content, "application/octet-stream")},
                headers={header: value},
            )
            assert spoofed.status_code == 429, spoofed.text
            assert "Too many onboarding requests" in spoofed.json()["detail"]
    finally:
        server.should_exit = True
        thread.join(timeout=10)
