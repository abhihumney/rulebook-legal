"""Guard tests for the sustainability statement (WC-47).

``.github/FUNDING.yml`` lists the maintainer handle for voluntary
GitHub Sponsors support, and ``docs/sustainability.md`` states what
community support covers, that no paid support, hosting, SLA, or
price is offered today, and the Apache-2.0 no-warranty position.
Sponsors enrollment itself is a maintainer account action; these
guards keep the recorded wording from drifting into an implied
commercial offering (packaging and pricing stay with WC-54).
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _normalized(path: str) -> str:
    return " ".join(_read(path).split())


def test_funding_file_lists_the_maintainer_handle() -> None:
    data = yaml.safe_load(_read(".github/FUNDING.yml"))
    assert data == {"github": "abhihumney"}


def test_sustainability_page_states_license_and_no_warranty() -> None:
    text = _normalized("docs/sustainability.md")
    assert "Apache License 2.0" in text
    assert '"AS IS"' in text
    assert "without warranties of any kind" in text.lower()
    # The warranty wording on the page matches the shipped license.
    license_text = _read("LICENSE")
    assert '"AS IS" BASIS' in license_text
    assert "WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND" in license_text
    assert "abhihumney/rulebook-legal/blob/main/LICENSE" in text


def test_sustainability_page_states_community_support_limits() -> None:
    text = _normalized("docs/sustainability.md")
    assert "Community-supported today" in text
    assert "best-effort" in text.lower()
    assert "no response-time guarantee" in text.lower()
    assert "bring-your-own-key" in text.lower()
    for needle in ("GitHub issues", "GitHub Discussions", "SECURITY"):
        assert needle in text, needle


def test_sustainability_page_offers_no_paid_support_or_hosting() -> None:
    text = _normalized("docs/sustainability.md")
    assert "No paid support contract, hosted service, or SLA is offered for sale today" in text
    assert "no price for support or hosting is published" in text.lower()
    # Packaging and pricing remain the separate WC-54 decision.
    assert "WC-54" in text
    assert "has not been decided" in text


def test_sustainability_page_records_sponsors_enrollment_as_pending() -> None:
    text = _normalized("docs/sustainability.md")
    assert ".github/FUNDING.yml" in text
    assert "GitHub Sponsors" in text
    assert "enrollment is not complete" in text
    assert "maintainer account action" in text
    assert "does not buy support, hosting, license rights" in text


def test_sustainability_page_is_wired_into_the_docs() -> None:
    assert "sustainability.md" in _read("mkdocs.yml")
    assert "(sustainability.md)" in _read("docs/index.md")
    assert "(sustainability.md)" in _read("docs/faq.md")
    assert "docs/sustainability.md" in _read("README.md")
    assert "WC-47" in _read("CHANGELOG.md")


def test_sustainability_files_have_no_em_dash_or_personal_email() -> None:
    for path in (
        ".github/FUNDING.yml",
        "docs/sustainability.md",
        "docs/index.md",
        "docs/faq.md",
        "README.md",
        "CHANGELOG.md",
    ):
        assert "\u2014" not in _read(path), path
    for path in (".github/FUNDING.yml", "docs/sustainability.md"):
        assert not EMAIL_RE.search(_read(path)), path
