"""Guard tests for the localization readiness assessment (WC-48).

``docs/localization.md`` records that the web UI is en-US only and
inventories the hardcoded user-visible strings per surface. These guards
keep the counts tied to ``web/src`` so the assessment cannot drift into
stale guesses, and they make sure no i18n library, translation files, or
locale routing has been added while localization is still out of scope.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PAGE = "docs/localization.md"

SURFACES: dict[str, tuple[str, ...]] = {
    "Dashboard (contract review)": ("web/src/app/page.tsx",),
    "Onboarding": ("web/src/app/onboarding/page.tsx",),
    "Playbook": ("web/src/app/playbook/page.tsx",),
    "Playbook PRs (Updates)": ("web/src/app/prs/page.tsx",),
    "Word taskpane": (
        "web/src/app/word/page.tsx",
        "web/src/app/word/layout.tsx",
        "web/src/components/word/WordWorkbenchNode.tsx",
        "web/src/components/word/useWordTaskpane.ts",
    ),
    "Shared shell and page metadata": (
        "web/src/components/AppShell.tsx",
        "web/src/app/layout.tsx",
    ),
    "Library labels and messages": (
        "web/src/lib/format.ts",
        "web/src/lib/wordWorkbench.ts",
    ),
}

# Code tokens that are not UI copy even though they contain a letter and a
# space, or that are values compared in logic rather than rendered.
NOISE = {
    "active",
    "DELETE",
    "GET",
    "PATCH",
    "POST",
    "PUT",
    "false",
    "noopener noreferrer",
    "open word document",
    "true",
    "use client",
}
CSS_PREFIXES = (
    "absolute",
    "auto",
    "badge ",
    "banner ",
    "block",
    "brief-",
    "btn",
    "center",
    "column",
    "dropzone",
    "flex",
    "form-",
    "grid",
    "hidden",
    "inline",
    "minmax",
    "none",
    "pointer",
    "rail-",
    "relative",
    "repeat(",
    "row",
    "solid",
    "space-between",
    "surface",
    "tabular",
    "text-",
    "var(",
    "word-",
    "0.",
    "1.",
    "2.",
    "3.",
)


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _is_noise(text: str) -> bool:
    text = text.strip()
    if not text or text in NOISE:
        return True
    if text.startswith(CSS_PREFIXES):
        return True
    if re.match(r"^[0-9.\s]+(?:rem|px)?$", text):
        return True
    if re.fullmatch(r"[a-z][a-z0-9_-]*", text):
        return True
    if re.fullmatch(r"[A-Z][A-Z0-9_]+", text):
        return True
    if text.startswith(("${", "$", "%", "\u00b7", "(", "{")):
        return True
    return bool(re.search(r"\b\d+(?:\.\d+)?(?:rem|px)\b", text))


def _static_prose(value: str) -> str:
    return " ".join(re.sub(r"\$\{[^}]*\}", " ", value).split())


def _visible_strings(path: str) -> list[str]:
    text = _read(path)
    found: list[str] = []
    for line in text.splitlines():
        for match in re.finditer(r">([^<>{}]+)<", line):
            value = " ".join(match.group(1).split())
            value = value.replace("&amp;", "&").replace("&apos;", "'").replace("&quot;", '"')
            if re.search(r"[A-Za-z]", value) and not _is_noise(value):
                found.append(value)
        for match in re.finditer(r'(?:aria-label|placeholder|title|alt)="([^"]+)"', line):
            value = match.group(1)
            if re.search(r"[A-Za-z]", value) and not _is_noise(value):
                found.append(value)
    for match in re.finditer(r'"((?:[^"\\]|\\.)*)"', text):
        value = match.group(1)
        if not re.search(r"[A-Za-z]", value):
            continue
        title_like = value[:1].isupper() and value.replace("'", "").replace("&", "").isalpha()
        if " " not in value and not title_like:
            continue
        if value.startswith(("http", "/", "#", "@")):
            continue
        if _is_noise(value):
            continue
        found.append(value)
    for match in re.finditer(r"`((?:[^`\\]|\\.)*)`", text):
        value = _static_prose(match.group(1))
        if not re.search(r"[A-Za-z]", value) or _is_noise(value):
            continue
        if not re.match(r"[A-Z]", value):
            continue
        words = [word for word in value.split() if re.search(r"[A-Za-z]", word)]
        if len(words) < 2 and not value.endswith((".", "!", "?", "\u2026", ":")):
            continue
        found.append(value)
    for match in re.finditer(r'(?:label|title|desc|range):\s*"([^"]+)"', text):
        value = match.group(1)
        if not _is_noise(value):
            found.append(value)
    return found


def _inventory() -> dict[str, int]:
    counts: dict[str, int] = {}
    for surface, paths in SURFACES.items():
        seen: list[str] = []
        for path in paths:
            for value in _visible_strings(path):
                if value not in seen:
                    seen.append(value)
        counts[surface] = len(seen)
    return counts


def _page_row(text: str, surface: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(f"| {surface} |"))


def test_localization_page_is_wired_into_the_docs() -> None:
    page = REPO_ROOT / PAGE
    assert page.exists()
    nav = _read("mkdocs.yml")
    assert "localization.md" in nav
    index = _read("docs/index.md")
    assert "(localization.md)" in index
    faq = _read("docs/faq.md")
    assert "(localization.md)" in faq
    assert "WC-48" in _read("CHANGELOG.md")


def test_localization_inventory_matches_web_source() -> None:
    text = _read(PAGE)
    counts = _inventory()
    for surface, count in counts.items():
        row = _page_row(text, surface)
        assert f"| {count} |" in row, (surface, count, row)
    total_row = next(line for line in text.splitlines() if line.startswith("| **Total** |"))
    assert f"| **{sum(counts.values())}** |" in total_row
    assert sum(counts.values()) == 397


def test_localization_page_records_en_us_only_status_and_plan() -> None:
    text = " ".join(_read(PAGE).split())
    assert "en-US only" in text
    assert "no translation layer" in text
    assert "next-intl" in text
    assert "No translation files" in text
    layout = _read("web/src/app/layout.tsx")
    assert '<html lang="en"' in layout
    package = json.loads(_read("web/package.json"))
    deps = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    for name in ("next-intl", "react-i18next", "i18next", "react-intl", "@lingui/core"):
        assert name not in deps, name
    for directory in ("web/src/messages", "web/src/locales", "web/public/locales"):
        assert not (REPO_ROOT / directory).exists(), directory


def test_localization_page_has_no_em_dash_or_broken_links() -> None:
    text = _read(PAGE)
    assert "\u2014" not in text
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        file_part = target.split("#", 1)[0]
        if file_part:
            assert ((REPO_ROOT / "docs") / file_part).exists(), target
    plan = _read("docs/WORLD_CLASS_PLAN.md")
    assert "- [x] **WC-48 i18n readiness (assess only).**" in plan
