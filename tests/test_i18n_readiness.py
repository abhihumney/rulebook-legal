"""Guard tests for the i18n readiness assessment (WC-48, assess only).

``docs/internationalization.md`` records a dated baseline inventory
(2026-12-12) of the hardcoded UI strings under ``web/src`` per surface
and states the English-only status until localization becomes a real
goal (``next-intl`` later, no library wired here). These tests guard
surface coverage, probe discoverability, and the no-i18n-dependency
boundary without pinning exact per-commit line or string counts.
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


def test_inventory_probe_covers_all_surfaces_and_doc_table_exists() -> None:
    inventory = _inventory()
    expected_surfaces = {
        "dashboard",
        "onboarding",
        "playbook",
        "prs_updates",
        "word_taskpane",
        "shared_shell_lib",
        "api_route_handler",
    }
    assert set(inventory.keys()) == expected_surfaces
    ui_surfaces = expected_surfaces - {"api_route_handler"}
    for surface in ui_surfaces:
        entry = inventory[surface]
        assert entry["files"] >= 1, surface
        assert entry["lines"] > 0, surface
        assert entry["copy_literals"] > 0, surface

    page = _read("docs/internationalization.md")
    assert (
        "| Surface | Files | Lines | JSX text runs | Multi-word copy literals | Accessible-name attributes |"
        in page
    )
    for label in ("Dashboard", "Onboarding", "Playbook", "Updates", "Word taskpane", "Total"):
        assert f"| {label}" in page, label


def test_no_i18n_library_catalog_or_locale_routing_exists_yet() -> None:
    package = json.loads(_read("web/package.json"))
    deps = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    for name in I18N_DEPENDENCIES:
        assert name not in deps, name
    assert not (REPO_ROOT / "web" / "messages").exists()
    assert not list(WEB_SRC.rglob("messages"))
    assert not list(WEB_SRC.rglob("locales"))
    # The shipped declaration is generic English with tracked Latin-only fonts.
    layout = _read("web/src/app/layout.tsx")
    assert '<html lang="en"' in layout
    assert 'from "next/font/local"' in layout
    assert "fonts/Inter-latin-variable.woff2" in layout
    # The centralized label maps in format.ts remain the first
    # extraction candidate named on the assessment page.
    assert _copy_literal_count(_read("web/src/lib/format.ts")) >= 20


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
