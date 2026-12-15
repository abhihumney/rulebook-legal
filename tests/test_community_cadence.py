"""Guard tests for the community cadence setup (WC-46).

``MAINTAINERS.md`` records who reviews what, the monthly Discussions
update, the ``good first issue`` grooming checklist, and contributor
recognition through ``.all-contributorsrc`` plus the README table. The
recurring cadence itself is maintainer work; these guards keep the
recorded shape from drifting out of the docs that point at it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def test_maintainers_file_names_sole_maintainer_and_review_areas() -> None:
    text = _read("MAINTAINERS.md")
    assert "abhihumney" in text
    assert "sole" in text.lower()
    for area in (
        "Core engine",
        "API and CLI",
        "Web UI and Word add-in",
        "CI, releases, and security",
        "Documentation and community",
    ):
        assert area in text, area
    assert "No personal email address is published" in text


def test_maintainers_file_records_how_the_team_grows() -> None:
    text = _read("MAINTAINERS.md")
    assert "Growing the team" in text
    assert ".github/CODEOWNERS" in text
    assert "branch-protection" in text.lower()


def test_maintainers_file_formalizes_monthly_cadence_and_grooming() -> None:
    text = _read("MAINTAINERS.md")
    assert "Monthly project update" in text
    assert "Discussions Announcements" in text
    assert "good first issue" in text.lower()
    assert "groom" in text.lower()
    assert "Shipped since the last update" in text


def test_all_contributors_config_matches_the_repo() -> None:
    config = json.loads(_read(".all-contributorsrc"))
    assert config["projectName"] == "rulebook-legal"
    assert config["projectOwner"] == "abhihumney"
    assert config["repoType"] == "github"
    assert "README.md" in config["files"]
    contributors = config["contributors"]
    assert len(contributors) >= 1
    by_login = {c["login"]: c for c in contributors}
    assert "abhihumney" in by_login
    maintainer = by_login["abhihumney"]
    assert maintainer["login"] == "abhihumney"
    assert maintainer["profile"] == "https://github.com/abhihumney"
    assert maintainer["avatar_url"].startswith("https://avatars.githubusercontent.com/u/215119530")
    assert "maintenance" in maintainer["contributions"]


def test_readme_recognizes_contributors_and_links_maintainers() -> None:
    readme = _read("README.md")
    assert "<!-- ALL-CONTRIBUTORS-LIST:START" in readme
    assert "<!-- ALL-CONTRIBUTORS-LIST:END -->" in readme
    assert "215119530" in readme
    assert "abhihumney" in readme
    assert "[`MAINTAINERS.md`](MAINTAINERS.md)" in readme
    assert (REPO_ROOT / "MAINTAINERS.md").exists()
    assert (REPO_ROOT / ".all-contributorsrc").exists()


def test_releasing_formalizes_the_announcement_step() -> None:
    releasing = _read("docs/RELEASING.md")
    assert "Monthly community cadence (WC-46)" in releasing
    assert "Discussions Announcements" in releasing
    assert "Optional but customary" not in releasing


def test_contributing_describes_community_cadence() -> None:
    contributing = _read("CONTRIBUTING.md")
    assert "## 7. Community cadence and recognition" in contributing
    assert "`good first issue`" in contributing
    assert ".all-contributorsrc" in contributing
    assert "MAINTAINERS.md" in contributing


def test_community_files_have_no_em_dash_or_personal_email() -> None:
    for path in (
        "MAINTAINERS.md",
        ".all-contributorsrc",
        "README.md",
        "CONTRIBUTING.md",
        "docs/RELEASING.md",
        "CHANGELOG.md",
    ):
        text = _read(path)
        assert "\u2014" not in text, path
    # The email check scopes to the new files: README and the other
    # touched docs carry pre-existing synthetic example addresses.
    for path in ("MAINTAINERS.md", ".all-contributorsrc"):
        assert not EMAIL_RE.search(_read(path)), path
