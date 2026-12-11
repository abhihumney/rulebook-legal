"""WC-53: hosted pilot deployment path (auth, health, Word manifest).

WC-33 added the optional shared API key, WC-34 the `/healthz` endpoint,
WC-35 the rate limits, and WC-31 the parameterized production Word
manifest. This guard file covers what WC-53 adds on top: the shipped
Compose stack passes the same server-side key value to the API and to
the web server, the Next.js `/api/*` route handler injects it upstream
(rewrites cannot add headers) without ever exposing it to the browser,
and the live docs no longer describe the dashboard, Word taskpane, or
download flows as unable to present the key. All key values referenced
here are synthetic.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

STALE_PHRASES = [
    "does not yet inject",
    "do not yet present",
    "do not present it yet",
    "until WC-53 wires",
    "that wiring is WC-53",
    "wiring the shipped web and Compose stack (key on by default there",
    "key on by default there, proxy header injection",
]

LIVE_DOCS = [
    "SECURITY.md",
    "README.md",
    "docs/deployment.md",
    "docs/PRIVACY_AND_SECURITY.md",
    "docs/api.md",
    "docs/architecture.md",
    "docs/word-addin.md",
    "docs/quickstart.md",
    "docs/faq.md",
    "word-addin/README.md",
]


def _read(relpath: str) -> str:
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


def _service_env(compose: dict, service: str) -> dict[str, str]:
    env = compose["services"][service].get("environment") or []
    parsed: dict[str, str] = {}
    if isinstance(env, dict):
        return {str(k): str(v) for k, v in env.items()}
    for entry in env:
        name, _, value = str(entry).partition("=")
        parsed[name] = value
    return parsed


def test_compose_passes_same_api_key_to_api_and_web() -> None:
    compose = yaml.safe_load(_read("docker-compose.yml"))
    api_env = _service_env(compose, "api")
    web_env = _service_env(compose, "web")
    assert api_env["RULEBOOK_API_KEY"] == "${RULEBOOK_API_KEY:-}"
    assert web_env["RULEBOOK_API_KEY"] == "${RULEBOOK_API_KEY:-}"
    assert web_env["RULEBOOK_API_URL"] == "http://api:8000"
    # The key reaches the web server only as a server-side variable.
    assert not any(name.startswith("NEXT_PUBLIC_") for name in web_env)
    assert not any(name.startswith("NEXT_PUBLIC_") for name in api_env)


def test_compose_healthcheck_uses_healthz() -> None:
    compose = yaml.safe_load(_read("docker-compose.yml"))
    healthcheck = " ".join(str(part) for part in compose["services"]["api"]["healthcheck"]["test"])
    assert "/healthz" in healthcheck
    assert "/api/overview" not in healthcheck


def test_env_example_documents_compose_key_wiring() -> None:
    lines = _read(".env.example").splitlines()
    # The shipped default stays empty (local no-key behaviour, drift gate).
    assert "RULEBOOK_API_KEY=" in lines
    text = "\n".join(lines)
    assert "same value is passed to both" in text
    assert "injects it server-side" in text
    assert "NEXT_PUBLIC_" in text
    assert "Never commit a" in text


def test_web_proxy_is_a_route_handler_that_injects_the_server_key() -> None:
    route = _read("web/src/app/api/[...path]/route.ts")
    assert 'export const runtime = "nodejs"' in route
    assert "process.env.RULEBOOK_API_KEY" in route
    assert "process.env.RULEBOOK_API_URL" in route
    assert "proxyApiRequest" in route

    proxy = _read("web/src/lib/apiProxy.ts")
    assert 'headers.set("x-api-key", key)' in proxy
    # Client-supplied credentials are stripped before the server key goes on.
    assert '"authorization"' in proxy
    assert '"x-api-key"' in proxy
    assert "STRIPPED_REQUEST_HEADERS" in proxy
    assert "process.env.NEXT_PUBLIC" not in proxy
    assert "NEXT_PUBLIC_RULEBOOK_API_KEY" not in proxy

    config = _read("web/next.config.ts")
    assert "async rewrites" not in config
    assert "destination:" not in config
    assert "/api/:path*" not in config


def test_no_public_api_key_variable_anywhere_in_web() -> None:
    checked = list((REPO_ROOT / "web/src").rglob("*")) + [REPO_ROOT / "web/next.config.ts"]
    for path in checked:
        if path.is_file() and path.suffix in {".ts", ".tsx", ".js", ".mjs", ".css"}:
            text = path.read_text(encoding="utf-8")
            assert "NEXT_PUBLIC_RULEBOOK_API_KEY" not in text, str(path)
            assert "NEXT_PUBLIC_API_KEY" not in text, str(path)


def test_proxy_unit_tests_cover_injection_and_stripping() -> None:
    tests = _read("web/src/lib/apiProxy.test.ts")
    assert "buildProxyRequestHeaders" in tests
    assert "proxyApiRequest" in tests
    assert "client-supplied" in tests
    assert "wc53-synthetic-proxy-key" in tests


def test_live_docs_describe_the_wired_key_and_drop_stale_gaps() -> None:
    deployment = _read("docs/deployment.md")
    assert "route handler" in deployment
    assert "same value" in deployment
    assert "WC-53" in deployment

    privacy = _read("docs/PRIVACY_AND_SECURITY.md")
    assert "injects" in privacy

    for relpath in LIVE_DOCS:
        text = _read(relpath)
        for phrase in STALE_PHRASES:
            assert phrase not in text, f"{relpath}: stale phrase {phrase!r}"


def test_new_web_files_have_no_em_dash() -> None:
    em_dash = chr(0x2014)
    for relpath in (
        "web/src/lib/apiProxy.ts",
        "web/src/lib/apiProxy.test.ts",
        "web/src/app/api/[...path]/route.ts",
    ):
        assert em_dash not in _read(relpath), relpath
