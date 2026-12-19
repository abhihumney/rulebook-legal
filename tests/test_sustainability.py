"""Guard tests for the sustainability statement (WC-47).

``docs/sustainability.md`` states what community support covers, that no
paid support, hosting, SLA, or price is offered today, and the Apache-2.0
no-warranty position. ``.github/FUNDING.yml`` is removed until GitHub
Sponsors enrollment completes (launch fix P0-5), so no public doc may
advertise a Sponsor link; packaging and pricing stay with WC-54.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

PUBLIC_COMMUNITY_DOCS = (
    "README.md",
    "docs/index.md",
    "docs/sustainability.md",
    "docs/faq.md",
)


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _normalized(path: str) -> str:
    return " ".join(_read(path).split())


def test_funding_file_is_absent_until_enrollment() -> None:
    assert not (REPO_ROOT / ".github/FUNDING.yml").exists()


def test_public_docs_do_not_link_to_sponsors_or_funding_file() -> None:
    for path in PUBLIC_COMMUNITY_DOCS:
        text = _read(path)
        assert "github.com/sponsors/abhihumney" not in text, path
        assert ".github/FUNDING.yml" not in text, path
        assert "enrollment is not complete" not in text, path


def test_sustainability_page_states_license_and_no_warranty() -> None:
    text = _normalized("docs/sustainability.md")
    assert "Apache License 2.0" in text
    assert '"AS IS"' in text
    assert "without warranties of any kind" in text.lower()
    # The warranty wording on the page matches the shipped license.
    license_text = _read("LICENSE")
    assert '"AS IS" BASIS' in license_text
    assert "WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND" in license_text
    assert "getrulebook/rulebook-legal/blob/main/LICENSE" in text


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


def test_sustainability_page_states_sponsorship_is_not_enabled() -> None:
    text = _normalized("docs/sustainability.md")
    assert "Sponsorship is not enabled today" in text
    assert "does not buy support, hosting, license rights" in text
    assert "Apache-2.0 rights" in text


def test_sustainability_page_is_wired_into_the_docs() -> None:
    assert "sustainability.md" in _read("mkdocs.yml")
    assert "(sustainability.md)" in _read("docs/index.md")
    assert "(sustainability.md)" in _read("docs/faq.md")
    assert "docs/sustainability.md" in _read("README.md")
    assert "WC-47" in _read("CHANGELOG.md")


def test_sustainability_files_have_no_em_dash_or_personal_email() -> None:
    for path in (
        "docs/sustainability.md",
        "docs/index.md",
        "docs/faq.md",
        "README.md",
        "CHANGELOG.md",
    ):
        assert "\u2014" not in _read(path), path
    assert not EMAIL_RE.search(_read("docs/sustainability.md"))
