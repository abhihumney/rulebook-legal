"""P1-10: link checker script and scheduled workflow (scripts/check_links.py).

Every fetch here uses an injected fake fetcher or fake opener, so these
tests run offline at $0 with no network access.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import urllib.error
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_check_links_module():
    spec = importlib.util.spec_from_file_location(
        "check_links", REPO_ROOT / "scripts" / "check_links.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolve annotations through sys.modules[cls.__module__].
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class _FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class _FakeOpener:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = list(outcomes)
        self.methods: list[str] = []

    def open(self, request, timeout=None):
        self.methods.append(request.get_method())
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return _FakeResponse(int(outcome))


def test_extract_links_collects_inline_and_bare_urls() -> None:
    module = _load_check_links_module()
    markdown = (
        "See [Quickstart](https://example.com/quickstart) and "
        "the bare URL https://example.com/bare for details."
    )
    assert module.extract_links(markdown) == [
        "https://example.com/quickstart",
        "https://example.com/bare",
    ]


def test_extract_links_trims_trailing_punctuation() -> None:
    module = _load_check_links_module()
    markdown = (
        "Period (https://example.com/period). Comma https://example.com/comma, "
        "semicolon https://example.com/semicolon; colon https://example.com/colon: "
        "paren https://example.com/paren)"
    )
    assert module.extract_links(markdown) == [
        "https://example.com/period",
        "https://example.com/comma",
        "https://example.com/semicolon",
        "https://example.com/colon",
        "https://example.com/paren",
    ]


def test_extract_links_skips_relative_anchor_and_mailto_links() -> None:
    module = _load_check_links_module()
    markdown = "\n".join(
        [
            "[docs](docs/quickstart.md)",
            "[top](#top)",
            "[email](mailto:legal@example.com)",
            "plain mailto:legal@example.com",
            "[ok](https://example.com/ok)",
        ]
    )
    assert module.extract_links(markdown) == ["https://example.com/ok"]


def test_extract_links_removes_duplicates_and_preserves_order() -> None:
    module = _load_check_links_module()
    markdown = (
        "[a](https://example.com/a)\n"
        "https://example.com/b\n"
        "[again](https://example.com/a)\n"
        "https://example.com/b"
    )
    assert module.extract_links(markdown) == [
        "https://example.com/a",
        "https://example.com/b",
    ]


def test_extract_links_handles_nested_badge_link() -> None:
    module = _load_check_links_module()
    markdown = "[![Badge](https://img.example/badge)](https://link.example/view)"
    assert module.extract_links(markdown) == [
        "https://img.example/badge",
        "https://link.example/view",
    ]


def test_extract_links_skips_inline_code_and_fenced_blocks() -> None:
    module = _load_check_links_module()
    markdown = "\n".join(
        [
            "Sent to `https://api.example.com/post-only` in prose.",
            "```bash",
            "curl https://example.com/from-fence",
            "```",
            "[real](https://example.com/real)",
        ]
    )
    assert module.extract_links(markdown) == ["https://example.com/real"]


def test_skip_list_constant_covers_browser_only_and_local_urls() -> None:
    module = _load_check_links_module()
    assert "github.com/user-attachments/" in module.SKIP_URL_PARTS
    assert "localhost" in module.SKIP_URL_PARTS
    assert "127.0.0.1" in module.SKIP_URL_PARTS
    assert "[::1]" in module.SKIP_URL_PARTS


def test_skip_list_skips_user_attachments_and_local_addresses() -> None:
    module = _load_check_links_module()
    assert module.is_skipped("https://github.com/user-attachments/assets/abc123")
    assert module.is_skipped("http://localhost:3000/api/overview")
    assert module.is_skipped("http://127.0.0.1:8000/healthz")
    assert module.is_skipped("http://[::1]:8000/")
    assert not module.is_skipped("https://example.com/docs")


def test_classification_ok_for_2xx_and_3xx() -> None:
    module = _load_check_links_module()
    for status in (200, 204, 301, 302, 399):
        assert module.classify_status(status) == module.OK, status


def test_classification_fails_404_and_410() -> None:
    module = _load_check_links_module()
    for status in (404, 410):
        assert module.classify_status(status) == module.FAIL, status


def test_classification_warns_403_429_and_5xx() -> None:
    module = _load_check_links_module()
    for status in (403, 429, 500, 502, 503):
        assert module.classify_status(status) == module.WARN, status


def test_check_url_classifies_statuses_with_injected_fetcher() -> None:
    module = _load_check_links_module()
    statuses = {
        "https://example.com/ok": 200,
        "https://example.com/redirect": 301,
        "https://example.com/missing": 404,
        "https://example.com/gone": 410,
        "https://example.com/blocked": 403,
        "https://example.com/ratelimited": 429,
        "https://example.com/error": 500,
    }

    def fake_fetch(url: str) -> int:
        return statuses[url]

    for url, expected in (
        ("https://example.com/ok", module.OK),
        ("https://example.com/redirect", module.OK),
        ("https://example.com/missing", module.FAIL),
        ("https://example.com/gone", module.FAIL),
        ("https://example.com/blocked", module.WARN),
        ("https://example.com/ratelimited", module.WARN),
        ("https://example.com/error", module.WARN),
    ):
        result = module.check_url(url, fetch=fake_fetch)
        assert result.outcome == expected, url
        assert result.status == statuses[url]
        assert result.detail == f"HTTP {statuses[url]}"


def test_check_url_classifies_connection_error_as_failure() -> None:
    module = _load_check_links_module()

    def failing_fetch(url: str) -> int:
        raise OSError("synthetic connection error")

    result = module.check_url("https://example.com/unreachable", fetch=failing_fetch)
    assert result.outcome == module.FAIL
    assert result.status is None
    assert result.detail == "connection error: OSError"


def test_main_exit_codes_and_strict_warning_handling(tmp_path, capsys) -> None:
    module = _load_check_links_module()
    page = tmp_path / "links.md"
    page.write_text(
        "[warn](https://example.com/warn)\n[ok](https://example.com/ok)\n",
        encoding="utf-8",
    )
    statuses = {"https://example.com/warn": 403, "https://example.com/ok": 200}

    def fake_fetch(url: str) -> int:
        return statuses[url]

    assert module.main([str(page)], fetch=fake_fetch) == 0
    output = capsys.readouterr().out
    assert "Link check: checked 2, ok 1, warnings 1, failures 0" in output
    assert "WARN https://example.com/warn (HTTP 403)" in output
    assert "Strict mode" not in output

    assert module.main(["--strict", str(page)], fetch=fake_fetch) == 1
    output = capsys.readouterr().out
    assert "Strict mode: treating warnings as failures." in output
    assert "WARN https://example.com/warn (HTTP 403)" in output


def test_main_exits_1_on_failure_and_lists_url(tmp_path, capsys) -> None:
    module = _load_check_links_module()
    page = tmp_path / "broken.md"
    page.write_text("[missing](https://example.com/missing)\n", encoding="utf-8")

    def fake_fetch(url: str) -> int:
        return 404

    assert module.main([str(page)], fetch=fake_fetch) == 1
    output = capsys.readouterr().out
    assert "Link check: checked 1, ok 0, warnings 0, failures 1" in output
    assert "FAIL https://example.com/missing (HTTP 404)" in output


def test_main_skips_listed_urls_without_fetching(tmp_path, capsys) -> None:
    module = _load_check_links_module()
    page = tmp_path / "links.md"
    page.write_text(
        "https://github.com/user-attachments/assets/abc123\n"
        "http://localhost:3000/\n"
        "https://example.com/ok\n",
        encoding="utf-8",
    )
    fetched: list[str] = []

    def fake_fetch(url: str) -> int:
        fetched.append(url)
        return 200

    assert module.main([str(page)], fetch=fake_fetch) == 0
    assert fetched == ["https://example.com/ok"]
    assert "Link check: checked 1, ok 1, warnings 0, failures 0" in capsys.readouterr().out


def test_default_targets_include_readme_and_public_docs_only() -> None:
    module = _load_check_links_module()
    targets = module.default_targets(REPO_ROOT)
    relative = {path.relative_to(REPO_ROOT).as_posix() for path in targets}
    assert "README.md" in relative
    assert "docs/quickstart.md" in relative
    for internal in (
        "docs/WORLD_CLASS_PLAN.md",
        "docs/HANDOVER.md",
        "docs/IMPLEMENTATION_PLAN.md",
    ):
        assert internal not in relative


def test_default_fetch_falls_back_to_get_on_403_405_501() -> None:
    module = _load_check_links_module()
    for code in (403, 405, 501):
        opener = _FakeOpener(
            [
                urllib.error.HTTPError(
                    "https://example.com/fallback", code, "synthetic", None, None
                ),
                200,
            ]
        )
        assert module.default_fetch("https://example.com/fallback", opener=opener) == 200
        assert opener.methods == ["HEAD", "GET"]


def test_default_fetch_does_not_retry_get_on_404() -> None:
    module = _load_check_links_module()
    opener = _FakeOpener(
        [urllib.error.HTTPError("https://example.com/missing", 404, "synthetic", None, None)]
    )
    assert module.default_fetch("https://example.com/missing", opener=opener) == 404
    assert opener.methods == ["HEAD"]


def test_default_fetch_sends_browser_like_user_agent_and_timeout() -> None:
    module = _load_check_links_module()
    seen: dict[str, object] = {}

    class _Opener:
        def open(self, request, timeout=None):
            seen["user_agent"] = request.headers.get("User-agent")
            seen["timeout"] = timeout
            return _FakeResponse(200)

    assert module.default_fetch("https://example.com/ok", opener=_Opener()) == 200
    assert isinstance(seen["user_agent"], str) and "Mozilla" in seen["user_agent"]
    assert seen["timeout"] == 15


def test_scheduled_workflow_is_manual_weekly_read_only_and_pinned() -> None:
    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "link-check.yml").read_text(encoding="utf-8")
    )
    # PyYAML parses the `on:` key as boolean True (YAML 1.1).
    triggers = workflow.get(True) or workflow.get("on")
    assert set(triggers) == {"workflow_dispatch", "schedule"}
    assert triggers["schedule"] == [{"cron": "47 6 * * 1"}]
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert len(jobs) == 1
    job = next(iter(jobs.values()))
    assert job["runs-on"] == "ubuntu-latest"
    run_commands = " ".join(step.get("run", "") for step in job["steps"])
    assert "python3 scripts/check_links.py" in run_commands
    ci = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    )
    ci_checkout = next(
        step["uses"]
        for step in ci["jobs"]["python"]["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    )
    uses = [step["uses"] for step in job["steps"] if "uses" in step]
    assert ci_checkout in uses
    for ref in uses:
        assert re.fullmatch(r"actions/checkout@[0-9a-f]{40}", ref), ref


def test_contributing_mentions_optional_local_link_check() -> None:
    text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "python3 scripts/check_links.py" in text
    assert "--strict" in text
