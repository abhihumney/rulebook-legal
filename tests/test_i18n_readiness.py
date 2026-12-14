"""Guard tests for the i18n readiness assessment (WC-48, assess only).

``docs/internationalization.md`` inventories the hardcoded UI strings
under ``web/src`` per surface and records the English-only status until
localization becomes a real goal (``next-intl`` later, no library wired
here). The inventory probe is recomputed below with the same rules the
page states, so copy added to or removed from ``web/src`` fails until
the page table is updated in the same change. No translation files,
i18n dependencies, or string extraction are part of this item; these
guards keep that boundary true.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_SRC = REPO_ROOT / "web" / "src"

LITERAL_RE = re.compile(r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`""")
JSX_TEXT_RE = re.compile(r">\s*([^<>{}]+?)\s*<")
ATTR_RE = re.compile(
    r'(?:aria-label|title|placeholder|alt)\s*=\s*(?:"[^"]+"|\{\s*"[^"]+"\s*\}|\{\s*\'[^\']+\'\s*\})'
)
INTERPOLATION_RE = re.compile(r"\$\{[^}]*\}")
CLASS_LIKE_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-./%]*")
JSX_CODE_MARKERS = (";", "=>", "&&", "||", "const ", "return ", "function", "import ")
I18N_DEPENDENCIES = ("next-intl", "i18next", "react-i18next", "next-i18next")


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _normalized(path: str) -> str:
    return " ".join(_read(path).split())


def _surface(path: Path) -> str:
    rel = path.relative_to(WEB_SRC).as_posix()
    if rel == "app/api/[...path]/route.ts":
        return "api_route_handler"
    if rel.startswith(("app/word/", "components/word/")) or path.name in (
        "wordBridge.ts",
        "wordDiff.ts",
        "wordWorkbench.ts",
    ):
        return "word_taskpane"
    if rel.startswith("app/onboarding/"):
        return "onboarding"
    if rel == "app/playbook/page.tsx":
        return "playbook"
    if rel.startswith("app/prs/"):
        return "prs_updates"
    if rel == "app/page.tsx":
        return "dashboard"
    return "shared_shell_lib"


def _is_class_like(content: str) -> bool:
    tokens = [t for t in INTERPOLATION_RE.sub(" ", content).split() if t]
    if not tokens:
        return True
    return all(CLASS_LIKE_TOKEN_RE.fullmatch(token) for token in tokens)


def _copy_literal_count(text: str) -> int:
    count = 0
    for match in LITERAL_RE.finditer(text):
        content = match.group(0)[1:-1]
        if " " not in content or not re.search(r"[A-Za-z]{3,}", content):
            continue
        if _is_class_like(content):
            continue
        count += 1
    return count


def _jsx_text_count(path: Path, text: str) -> int:
    if path.suffix != ".tsx":
        return 0
    count = 0
    for run in JSX_TEXT_RE.findall(text):
        run = run.strip()
        if len(run) < 2 or not re.search(r"[A-Za-z]", run):
            continue
        if any(marker in run for marker in JSX_CODE_MARKERS):
            continue
        if run.count("(") != run.count(")"):
            continue
        count += 1
    return count


def _inventory() -> dict[str, dict[str, int]]:
    inventory: dict[str, dict[str, int]] = {}
    for path in sorted(WEB_SRC.rglob("*")):
        if path.suffix not in (".ts", ".tsx") or ".test." in path.name:
            continue
        text = path.read_text(encoding="utf-8")
        entry = inventory.setdefault(
            _surface(path),
            {"files": 0, "lines": 0, "jsx_text": 0, "copy_literals": 0, "attributes": 0},
        )
        entry["files"] += 1
        entry["lines"] += len(text.splitlines())
        entry["jsx_text"] += _jsx_text_count(path, text)
        entry["copy_literals"] += _copy_literal_count(text)
        entry["attributes"] += len(ATTR_RE.findall(text))
    return inventory


def test_inventory_counts_match_the_published_table() -> None:
    inventory = _inventory()
    totals = {"files": 0, "lines": 0, "jsx_text": 0, "copy_literals": 0, "attributes": 0}
    for entry in inventory.values():
        for key in totals:
            totals[key] += entry[key]
    assert inventory == {
        "dashboard": {
            "files": 1,
            "lines": 1136,
            "jsx_text": 50,
            "copy_literals": 52,
            "attributes": 8,
        },
        "onboarding": {
            "files": 1,
            "lines": 1310,
            "jsx_text": 54,
            "copy_literals": 58,
            "attributes": 5,
        },
        "playbook": {
            "files": 1,
            "lines": 944,
            "jsx_text": 38,
            "copy_literals": 36,
            "attributes": 8,
        },
        "prs_updates": {
            "files": 1,
            "lines": 1098,
            "jsx_text": 40,
            "copy_literals": 52,
            "attributes": 3,
        },
        "word_taskpane": {
            "files": 7,
            "lines": 3968,
            "jsx_text": 51,
            "copy_literals": 94,
            "attributes": 14,
        },
        "shared_shell_lib": {
            "files": 7,
            "lines": 1335,
            "jsx_text": 18,
            "copy_literals": 55,
            "attributes": 1,
        },
        "api_route_handler": {
            "files": 1,
            "lines": 30,
            "jsx_text": 0,
            "copy_literals": 0,
            "attributes": 0,
        },
    }
    assert totals == {
        "files": 19,
        "lines": 9821,
        "jsx_text": 251,
        "copy_literals": 347,
        "attributes": 39,
    }
    # The published table carries the recomputed numbers, not stale ones.
    page = _read("docs/internationalization.md")
    for row in (
        "| Dashboard (`web/src/app/page.tsx`) | 1 | 1,136 | 50 | 52 | 8 |",
        "| Onboarding (`web/src/app/onboarding/page.tsx`) | 1 | 1,310 | 54 | 58 | 5 |",
        "| Playbook (`web/src/app/playbook/page.tsx`) | 1 | 944 | 38 | 36 | 8 |",
        "| Updates (`web/src/app/prs/page.tsx`) | 1 | 1,098 | 40 | 52 | 3 |",
        "| Total | 19 | 9,821 | 251 | 347 | 39 |",
    ):
        assert row in page, row


def test_no_i18n_library_catalog_or_locale_routing_exists_yet() -> None:
    package = json.loads(_read("web/package.json"))
    deps = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    for name in I18N_DEPENDENCIES:
        assert name not in deps, name
    assert not (REPO_ROOT / "web" / "messages").exists()
    assert not list(WEB_SRC.rglob("messages"))
    assert not list(WEB_SRC.rglob("locales"))
    # The shipped declaration is generic English with Latin-only fonts.
    layout = _read("web/src/app/layout.tsx")
    assert '<html lang="en"' in layout
    assert 'subsets: ["latin"]' in layout
    # The 44-copy-literal concentration in format.ts is still the
    # centralized label-map seam the page names as the first candidate.
    assert _copy_literal_count(_read("web/src/lib/format.ts")) == 44


def test_page_states_english_only_status_and_later_approach() -> None:
    text = _normalized("docs/internationalization.md")
    assert "English-only web UI today" in text
    assert '`<html lang="en">`' in text
    assert "Treat every other language as not supported for the UI" in text
    assert "No i18n library, message catalog, or string extraction refactor is implemented" in text
    # The lightweight later pick is named, as a future step only.
    assert "`next-intl` later" in text
    assert "Do not build this speculatively" in text
    for surface in ("Dashboard", "Onboarding", "Playbook", "Updates", "Word taskpane"):
        assert surface in text, surface


def test_page_is_wired_into_the_docs() -> None:
    assert "internationalization.md" in _read("mkdocs.yml")
    assert "(internationalization.md)" in _read("docs/index.md")
    assert "(internationalization.md)" in _read("docs/faq.md")
    assert "(internationalization.md)" in _read("docs/compatibility.md")
    assert "WC-48" in _read("CHANGELOG.md")


def test_i18n_files_have_no_em_dash() -> None:
    for path in (
        "docs/internationalization.md",
        "docs/index.md",
        "docs/faq.md",
        "docs/compatibility.md",
        "mkdocs.yml",
        "CHANGELOG.md",
        "tests/test_i18n_readiness.py",
    ):
        assert "\u2014" not in _read(path), path
