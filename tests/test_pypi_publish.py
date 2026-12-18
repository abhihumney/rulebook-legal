"""WC-29: PyPI distribution identity and long-description guards.

All checks are static ($0, no network): the distribution name in
``pyproject.toml`` is the decided PyPI name, the import package version
lookup uses that same distribution name, and the PyPI long description
is the short install page (not the whole GitHub README) with the
CLI-first extras story stated honestly.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _pyproject() -> dict:
    with (REPO_ROOT / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


def test_distribution_name_is_rulebook_legal() -> None:
    project = _pyproject()["project"]
    assert project["name"] == "rulebook-legal"
    # The console entry point keeps the short binary name.
    assert project["scripts"]["rulebook"] == "rulebook.cli:app"


def test_import_package_version_lookup_uses_distribution_name() -> None:
    init_text = (REPO_ROOT / "src/rulebook/__init__.py").read_text(encoding="utf-8")
    assert 'version("rulebook-legal")' in init_text


def test_pypi_long_description_is_short_install_page() -> None:
    project = _pyproject()["project"]
    readme_path = REPO_ROOT / project["readme"]
    assert readme_path.name == "PYPI_README.md"
    text = readme_path.read_text(encoding="utf-8")
    # Short page, not the full GitHub README.
    assert len(text.splitlines()) < 80
    assert "pipx install rulebook-legal" in text
    assert "pipx run --spec rulebook-legal rulebook --help" in text
    # CLI-first honesty: web and drive stay optional extras.
    assert '"rulebook-legal[web,drive]"' in text
    assert "base install is CLI-first" in text
    # Legal basics ride along on PyPI too.
    assert "not legal advice" in text
    assert "no built-in" in text
    assert "\u2014" not in text
    # The GitHub README is untouched as the repo front page.
    assert (REPO_ROOT / "README.md").exists()
    github_readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "Tested on real public SEC filings" in github_readme
    assert "Anthem, Inc. / Castlight Health" in github_readme
