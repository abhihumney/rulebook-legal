"""L-20: web fonts are local Latin-subset assets, never Google Fonts.

The Next.js layout loads tracked Inter and Newsreader WOFF2 files with
``next/font/local`` so ``pnpm build`` and the Docker web build make no
font network request. These guards pin the local layout wiring, the
font provenance and SIL OFL 1.1 license files, and the absence of
``next/font/google`` or remote font references anywhere under ``web/``.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB = REPO_ROOT / "web"
FONTS = WEB / "src" / "app" / "fonts"

IGNORED_WEB_DIRS = {
    "node_modules",
    ".next",
    ".next-demo",
    "out",
    "test-results",
    "playwright-report",
}
GOOGLE_FONT_RE = re.compile(
    r"next/font/google|fonts\.googleapis\.com|fonts\.gstatic\.com|googleapis\.com/css",
    re.IGNORECASE,
)

EXPECTED_FONTS = {
    "Inter-latin-variable.woff2": (
        "b7d69bafd0704aab5f420a560e89d7d1d9794670d298c0f9c643313cc15fbe38",
        48260,
    ),
    "Newsreader-latin-400.woff2": (
        "b939c8c01e6f4d05997bac7a540170162b0e72aa367b2727eeb983df1d8a7eea",
        22624,
    ),
    "Newsreader-latin-500.woff2": (
        "294c6bb22370479e5d319c225d8b1a8fd2bc687b15bdf3db7462ecbcd7649239",
        23932,
    ),
    "Newsreader-latin-600.woff2": (
        "a047d250758107b1298f5da437c7ab8fea5a72c6fcd59eb57ffad056db4feebc",
        24108,
    ),
}


def _read(relpath: str) -> str:
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


def test_web_has_no_next_font_google_import_or_remote_font_reference() -> None:
    offenders: list[str] = []
    for path in sorted(WEB.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(WEB)
        if any(part in IGNORED_WEB_DIRS for part in rel.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # WOFF2 binaries and other non-text assets are skipped here.
            continue
        if GOOGLE_FONT_RE.search(text):
            offenders.append(rel.as_posix())
    assert offenders == []


def test_layout_uses_local_fonts_with_existing_variables_and_swap() -> None:
    layout = _read("web/src/app/layout.tsx")
    assert 'from "next/font/local"' in layout
    assert "localFont({" in layout
    assert "--font-sans" in layout
    assert "--font-serif" in layout
    assert layout.count('display: "swap"') == 2
    assert 'weight: "100 900"' in layout
    for weight in ("400", "500", "600"):
        assert f'weight: "{weight}"' in layout
    for relpath in (
        "./fonts/Inter-latin-variable.woff2",
        "./fonts/Newsreader-latin-400.woff2",
        "./fonts/Newsreader-latin-500.woff2",
        "./fonts/Newsreader-latin-600.woff2",
    ):
        assert relpath in layout
        assert (WEB / "src" / "app" / relpath.removeprefix("./")).is_file()


def test_globals_css_still_consumes_the_font_variables() -> None:
    css = _read("web/src/app/globals.css")
    assert "var(--font-sans)" in css
    assert "var(--font-serif)" in css


def test_tracked_fonts_match_provenance_hashes_and_ofl_licenses() -> None:
    provenance = _read("web/src/app/fonts/README.md")
    for filename, (digest, size) in EXPECTED_FONTS.items():
        data = (FONTS / filename).read_bytes()
        assert data[:4] == b"wOF2", filename
        assert len(data) == size, filename
        assert hashlib.sha256(data).hexdigest() == digest, filename
        assert filename in provenance
        assert digest in provenance
        assert str(size) in provenance

    assert "SIL Open Font License, Version 1.1" in provenance
    assert "next/font/local" in provenance
    assert "docs/internationalization.md" in provenance
    assert "no font network request" in provenance.lower() or "never fetch" in provenance.lower()

    inter_license = _read("web/src/app/fonts/OFL-Inter.txt")
    newsreader_license = _read("web/src/app/fonts/OFL-Newsreader.txt")
    assert "SIL Open Font License, Version 1.1" in inter_license
    assert "SIL Open Font License, Version 1.1" in newsreader_license
    assert "Inter Project Authors" in inter_license
    assert "Newsreader Project Authors" in newsreader_license


def test_docs_and_changelog_record_the_local_font_change() -> None:
    contributing = _read("CONTRIBUTING.md")
    assert "next/font/local" in contributing
    assert "web/src/app/fonts/" in contributing
    assert "next/font/google" in contributing

    releasing = _read("docs/RELEASING.md")
    assert "next/font/local" in releasing
    assert "web/src/app/fonts/" in releasing

    internationalization = _read("docs/internationalization.md")
    assert "next/font/local" in internationalization
    assert "web/src/app/fonts/" in internationalization
    assert 'subsets: ["latin"]' not in internationalization

    changelog = _read("CHANGELOG.md")
    unreleased = changelog.split("## [Unreleased]", 1)[1].split("## [", 1)[0]
    assert "next/font/local" in unreleased
    assert "next/font/google" in unreleased
    assert "web/src/app/fonts/" in unreleased


def test_local_font_files_have_no_em_dash() -> None:
    for path in (
        "web/src/app/layout.tsx",
        "web/src/app/fonts/README.md",
        "tests/test_local_fonts.py",
    ):
        assert "\u2014" not in _read(path), path
