"""Link liveness checker for README.md and public docs (P1-10).

Stdlib only so it runs with system ``python3`` and in the scheduled
GitHub Actions workflow without installing project dependencies.

Usage:
    python3 scripts/check_links.py                  # default targets
    python3 scripts/check_links.py README.md docs/faq.md
    python3 scripts/check_links.py --strict         # warnings fail too

The default targets are ``README.md`` plus ``docs/**/*.md``, excluding the
internal maintainer docs (``docs/WORLD_CLASS_PLAN.md``, ``docs/HANDOVER.md``,
and ``docs/IMPLEMENTATION_PLAN.md``). Relative links, anchors, ``mailto:``
links, and the skip list below are never fetched. Classification follows
the P1-10 contract: 2xx/3xx are OK; 404/410 and connection errors are
failures; 403/429/5xx are warnings (bot protection or transient) unless
``--strict`` is passed.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
TIMEOUT_SECONDS = 15

# Skip list (not checked): GitHub user-attachments are browser-only and
# return 404 to unauthenticated non-browser clients, and local addresses
# are not live endpoints. Kept as a constant so tests can assert it.
SKIP_URL_PARTS = (
    "github.com/user-attachments/",
    "localhost",
    "127.0.0.1",
    "[::1]",
)

# Internal maintainer docs excluded from the default target set.
INTERNAL_DOCS = (
    "docs/WORLD_CLASS_PLAN.md",
    "docs/HANDOVER.md",
    "docs/IMPLEMENTATION_PLAN.md",
)

OK = "ok"
WARN = "warn"
FAIL = "fail"

_TRAILING_PUNCTUATION = ".,;:)"

# Inline markdown links [text](url) and bare http(s) URLs in one pass so
# document order and deduplication stay stable. Nested badge links like
# [![alt](image)](target) yield the image URL from the inline match and
# the target URL from the bare-URL branch.
_LINK_RE = re.compile(
    r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^\"']*[\"'])?\s*\)"
    r"|https?://[^\s<>\"']+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CheckResult:
    """Outcome of checking a single URL."""

    url: str
    status: int | None
    outcome: str
    detail: str = ""


_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_INLINE_CODE_RE = re.compile(r"(`+)([^`]*?)\1")


def _strip_code(markdown: str) -> str:
    """Drop fenced code blocks and inline code spans before link extraction.

    Code samples such as API endpoints or shell commands are not Markdown
    links and often only answer POST or are placeholder domains, so
    checking them would produce false failures.
    """
    kept: list[str] = []
    fence: str | None = None
    for line in markdown.splitlines():
        match = _FENCE_RE.match(line)
        if fence is None:
            if match:
                fence = match.group(1)
                continue
            kept.append(line)
        elif match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
            fence = None
    return _INLINE_CODE_RE.sub("", "\n".join(kept))


def _clean_target(target: str) -> str:
    cleaned = target.strip()
    if cleaned.startswith("<") and cleaned.endswith(">"):
        cleaned = cleaned[1:-1]
    return cleaned.rstrip(_TRAILING_PUNCTUATION)


def extract_links(markdown: str) -> list[str]:
    """Return unique absolute http(s) URLs in first-seen order.

    Collects inline Markdown links and bare http(s) URLs, trims trailing
    punctuation ``.,;:)``, and skips relative links, anchors, ``mailto:``
    links, and duplicates.
    """
    links: list[str] = []
    seen: set[str] = set()
    for match in _LINK_RE.finditer(_strip_code(markdown)):
        target = _clean_target(match.group(1) or match.group(0))
        if not target.lower().startswith(("http://", "https://")):
            continue
        if target in seen:
            continue
        seen.add(target)
        links.append(target)
    return links


def is_skipped(url: str) -> bool:
    """Return True when the URL matches the skip list."""
    lowered = url.lower()
    return any(part in lowered for part in SKIP_URL_PARTS)


def classify_status(status: int) -> str:
    """Classify an HTTP status code as OK, WARN, or FAIL."""
    if 200 <= status < 400:
        return OK
    if status in (404, 410):
        return FAIL
    if status in (403, 429) or 500 <= status < 600:
        return WARN
    return FAIL


def default_fetch(
    url: str,
    *,
    opener: Any = None,
    timeout: float = TIMEOUT_SECONDS,
) -> int:
    """Return the final HTTP status for ``url``.

    Follows redirects with urllib's default opener, sends a browser-like
    User-Agent, and tries HEAD first with a GET fallback on 403, 405, or
    501. HTTP error statuses are returned as codes; connection errors
    propagate so the caller can classify them as failures.
    """
    client = opener if opener is not None else urllib.request.build_opener()
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}

    def _request(method: str) -> int:
        request = urllib.request.Request(url, method=method, headers=headers)
        with client.open(request, timeout=timeout) as response:
            status = getattr(response, "status", None)
            if status is None:
                status = response.getcode()
            return int(status)

    try:
        return _request("HEAD")
    except urllib.error.HTTPError as exc:
        if exc.code not in (403, 405, 501):
            return int(exc.code)
    try:
        return _request("GET")
    except urllib.error.HTTPError as exc:
        return int(exc.code)


def check_url(url: str, *, fetch: Callable[[str], int] | None = None) -> CheckResult:
    """Check one URL with an injectable fetcher (defaults to ``default_fetch``)."""
    fetcher = fetch if fetch is not None else default_fetch
    try:
        status = int(fetcher(url))
    except Exception as exc:  # noqa: BLE001 - any connection failure is a failed link
        return CheckResult(
            url=url,
            status=None,
            outcome=FAIL,
            detail=f"connection error: {type(exc).__name__}",
        )
    return CheckResult(
        url=url, status=status, outcome=classify_status(status), detail=f"HTTP {status}"
    )


def run_checks(
    urls: Sequence[str], *, fetch: Callable[[str], int] | None = None
) -> list[CheckResult]:
    """Check every URL in order and return the results."""
    return [check_url(url, fetch=fetch) for url in urls]


def format_summary(results: Sequence[CheckResult], *, strict: bool = False) -> tuple[str, int]:
    """Format the concise report and return ``(text, exit_code)``."""
    ok = sum(1 for result in results if result.outcome == OK)
    warnings = sum(1 for result in results if result.outcome == WARN)
    failures = sum(1 for result in results if result.outcome == FAIL)
    lines = [
        f"Link check: checked {len(results)}, ok {ok}, warnings {warnings}, failures {failures}"
    ]
    if strict and warnings:
        lines.append("Strict mode: treating warnings as failures.")
    for result in results:
        if result.outcome == OK:
            continue
        lines.append(f"{result.outcome.upper()} {result.url} ({result.detail})")
    exit_code = 1 if failures or (strict and warnings) else 0
    return "\n".join(lines), exit_code


def default_targets(root: Path = REPO_ROOT) -> list[Path]:
    """Return README.md and public docs/**/*.md, excluding internal docs."""
    excluded = {(root / rel).resolve() for rel in INTERNAL_DOCS}
    targets: list[Path] = []
    readme = root / "README.md"
    if readme.exists():
        targets.append(readme)
    docs_dir = root / "docs"
    if docs_dir.exists():
        for path in sorted(docs_dir.rglob("*.md")):
            if path.resolve() in excluded:
                continue
            targets.append(path)
    return targets


def collect_links(paths: Iterable[Path]) -> list[str]:
    """Read Markdown files and return unique checkable URLs in order."""
    urls: list[str] = []
    seen: set[str] = set()
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for url in extract_links(text):
            if is_skipped(url) or url in seen:
                continue
            seen.add(url)
            urls.append(url)
    return urls


def _resolve_targets(raw_paths: Sequence[str], root: Path) -> list[Path]:
    if not raw_paths:
        return default_targets(root)
    targets: list[Path] = []
    for raw in raw_paths:
        path = Path(raw)
        if path.is_dir():
            targets.extend(sorted(path.rglob("*.md")))
        else:
            targets.append(path)
    return targets


def main(
    argv: Sequence[str] | None = None,
    *,
    fetch: Callable[[str], int] | None = None,
    root: Path = REPO_ROOT,
) -> int:
    """CLI entry point: check targets, print the summary, return exit code."""
    parser = argparse.ArgumentParser(
        description="Check Markdown links in README.md and public docs."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Markdown files or directories to check (default: README.md and public docs/**/*.md)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings (403, 429, 5xx) as failures.",
    )
    args = parser.parse_args(argv)
    targets = _resolve_targets(args.paths, root)
    missing = [str(path) for path in targets if not path.exists()]
    if missing:
        print("Missing target: " + ", ".join(missing), file=sys.stderr)
        return 2
    urls = collect_links(targets)
    results = run_checks(urls, fetch=fetch)
    output, exit_code = format_summary(results, strict=args.strict)
    print(output)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
