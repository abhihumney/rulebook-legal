"""WC-21: release notes generation, tag validation, and release workflow.

All fixtures are synthetic changelogs and version strings; the workflow
tests parse ``.github/workflows/release.yml`` as data. No network access
and no live GitHub or GHCR calls, so the suite stays $0.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

_SYNTHETIC_CHANGELOG = """\
# Changelog

## [Unreleased]

- Work in progress.

## [0.2.0-beta.1] - 2026-12-12

Package version `0.2.0b1`.

### Added

- Something new.

## [0.2.0-beta.0] - 2026-12-09

Package version `0.2.0b0`.

### Added

- First public tag.

## Pre-GitHub-release history

Old entries.
"""


def _load_release_notes_module():
    spec = importlib.util.spec_from_file_location(
        "release_notes", REPO_ROOT / "scripts" / "release_notes.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_fixture_root(root: Path, version: str) -> None:
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "rulebook-legal"\nversion = "{version}"\n', encoding="utf-8"
    )
    (root / "CHANGELOG.md").write_text(_SYNTHETIC_CHANGELOG, encoding="utf-8")


def test_extract_changelog_section_stops_at_next_heading() -> None:
    module = _load_release_notes_module()
    section = module.extract_changelog_section(_SYNTHETIC_CHANGELOG, "0.2.0-beta.1")
    assert section.startswith("## [0.2.0-beta.1] - 2026-12-12")
    assert "Something new." in section
    assert "0.2.0b0" not in section
    assert "Pre-GitHub-release history" not in section


def test_extract_changelog_section_missing_version_raises() -> None:
    module = _load_release_notes_module()
    with pytest.raises(ValueError, match="No changelog section"):
        module.extract_changelog_section(_SYNTHETIC_CHANGELOG, "9.9.9")


def test_build_release_notes_includes_section_and_limitations() -> None:
    module = _load_release_notes_module()
    notes = module.build_release_notes("v0.2.0-beta.1", "0.2.0b1", _SYNTHETIC_CHANGELOG)
    assert notes.startswith("# Rulebook v0.2.0-beta.1")
    assert "## [0.2.0-beta.1]" in notes
    assert "Something new." in notes
    assert "no built-in authentication" in notes
    assert "checksums-sha256.txt" in notes


def test_tag_acceptance_follows_releasing_rules() -> None:
    module = _load_release_notes_module()
    # Canonical tag is v + npm form; the grandfathered published tag for
    # 0.2.0b0 (v0.2.0-beta, no trailing .0) is also accepted for that
    # version only.
    assert module.accepted_tags("0.2.0b0") == {"v0.2.0-beta.0", "v0.2.0-beta"}
    assert module.accepted_tags("0.2.0b1") == {"v0.2.0-beta.1"}
    assert module.accepted_tags("0.2.0") == {"v0.2.0"}
    assert module.expected_tag("0.3.0a1") == "v0.3.0-alpha.1"


def test_is_prerelease_by_pep440_version() -> None:
    module = _load_release_notes_module()
    assert module.is_prerelease("0.2.0b1") is True
    assert module.is_prerelease("0.2.0rc1") is True
    assert module.is_prerelease("0.3.0a1") is True
    assert module.is_prerelease("0.2.0") is False


def test_cli_writes_notes_and_reports_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    module = _load_release_notes_module()
    _write_fixture_root(tmp_path, "0.2.0b1")
    out = tmp_path / "release-notes.md"
    exit_code = module.main(
        [
            "--root",
            str(tmp_path),
            "--changelog",
            str(tmp_path / "CHANGELOG.md"),
            "--tag",
            "v0.2.0-beta.1",
            "--out",
            str(out),
        ]
    )
    assert exit_code == 0
    assert "pep440=0.2.0b1" in capsys.readouterr().out
    notes = out.read_text(encoding="utf-8")
    assert "## [0.2.0-beta.1]" in notes
    assert "Something new." in notes


def test_cli_rejects_mismatched_tag(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    module = _load_release_notes_module()
    _write_fixture_root(tmp_path, "0.2.0b1")
    out = tmp_path / "release-notes.md"
    exit_code = module.main(
        [
            "--root",
            str(tmp_path),
            "--changelog",
            str(tmp_path / "CHANGELOG.md"),
            "--tag",
            "v0.2.0-beta.2",
            "--out",
            str(out),
        ]
    )
    assert exit_code == 1
    assert not out.exists()
    assert "does not match package version" in capsys.readouterr().err


def test_cli_expected_tag_from_pyproject(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    module = _load_release_notes_module()
    _write_fixture_root(tmp_path, "0.2.0b1")
    assert module.main(["--root", str(tmp_path), "--expected-tag"]) == 0
    assert capsys.readouterr().out.strip() == "v0.2.0-beta.1"


def test_real_changelog_has_section_for_current_version() -> None:
    module = _load_release_notes_module()
    changelog_text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    # Current package version is 0.2.0b1 (npm form 0.2.0-beta.1).
    section = module.extract_changelog_section(changelog_text, "0.2.0-beta.1")
    assert "rulebook-legal" in section
    assert "Unreleased" not in section.splitlines()[0]


def test_release_workflow_shape_and_pins() -> None:
    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    )
    # PyYAML parses the bare `on:` key as boolean True.
    triggers = workflow.get("on") or workflow.get(True)
    assert triggers["push"]["tags"] == ["v*"]
    assert "workflow_dispatch" in triggers
    # WC-29: the manual dispatch defaults to a dry run and only uploads
    # to TestPyPI when the testpypi target is chosen explicitly.
    dispatch_inputs = triggers["workflow_dispatch"]["inputs"]
    assert dispatch_inputs["publish_target"]["default"] == "dry-run"
    assert dispatch_inputs["publish_target"]["options"] == ["dry-run", "testpypi"]
    assert workflow["permissions"] == {"contents": "read"}

    jobs = workflow["jobs"]
    assert list(jobs) == ["release", "publish-pypi", "publish-testpypi"]
    job = jobs["release"]
    # WC-41 adds id-token: write for SLSA attestations and keyless
    # cosign; contents/packages write stay for the Release and GHCR.
    assert job["permissions"] == {
        "contents": "write",
        "packages": "write",
        "id-token": "write",
        "attestations": "write",
    }

    # WC-29 trusted publishing: each publish job runs in the GitHub
    # environment matching its registered pending publisher, needs the
    # release job's exact artifacts, and carries id-token: write with
    # no stored PyPI credential inputs.
    for job_name, environment_name, index_url in [
        ("publish-pypi", "pypi", "https://pypi.org/p/rulebook-legal/"),
        ("publish-testpypi", "testpypi", "https://test.pypi.org/p/rulebook-legal/"),
    ]:
        publish_job = jobs[job_name]
        assert publish_job["needs"] == "release"
        assert publish_job["environment"] == {"name": environment_name, "url": index_url}
        assert publish_job["permissions"] == {"contents": "read", "id-token": "write"}
        publish_steps = [
            step
            for step in publish_job["steps"]
            if "gh-action-pypi-publish" in step.get("uses", "")
        ]
        assert len(publish_steps) == 1
        publish_with = publish_steps[0].get("with", {})
        assert "password" not in publish_with
        assert "user" not in publish_with
        # Distributions are staged without checksums-sha256.txt: the
        # publish action metadata-checks every file in packages-dir.
        assert publish_with["packages-dir"] == "publish-dist/"
        staging_steps = [
            step for step in publish_job["steps"] if "cp dist/*.whl" in str(step.get("run", ""))
        ]
        assert len(staging_steps) == 1
        assert "publish-dist/" in staging_steps[0]["run"]
        # WC-41: PEP 740 attestations are on for both indexes.
        assert publish_with["attestations"] is True
    assert jobs["publish-pypi"]["if"] == "github.event_name == 'push'"
    testpypi_with = jobs["publish-testpypi"]["steps"][-1]["with"]
    assert testpypi_with["repository-url"] == "https://test.pypi.org/legacy/"
    assert "testpypi" in jobs["publish-testpypi"]["if"]

    uses = []
    for any_job in jobs.values():
        uses.extend(
            step["uses"] for step in any_job["steps"] if isinstance(step, dict) and "uses" in step
        )
    assert uses, "expected pinned action steps"
    for action in uses:
        name, _, ref = action.partition("@")
        assert re.fullmatch(r"[0-9a-f]{40}", ref), f"{name} is not pinned by full SHA: {action}"
