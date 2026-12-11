"""WC-02: version single-source-of-truth tests (pyproject.toml canonical)."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

from typer.testing import CliRunner

from rulebook import __version__
from rulebook.cli import app
from rulebook.config import RulebookSettings
from rulebook.models import Playbook

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_check_versions_module():
    spec = importlib.util.spec_from_file_location(
        "check_versions", REPO_ROOT / "scripts" / "check_versions.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_python_version_matches_pyproject() -> None:
    module = _load_check_versions_module()
    assert __version__ == module.pyproject_version(REPO_ROOT)


def test_cli_version_flag_prints_package_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0, result.output
    assert f"rulebook {__version__}" in result.output


def test_derived_version_formats() -> None:
    module = _load_check_versions_module()
    assert module.to_npm_version("0.2.0b0") == "0.2.0-beta.0"
    assert module.to_npm_version("1.2.3") == "1.2.3"
    assert module.to_npm_version("0.3.0a1") == "0.3.0-alpha.1"
    assert module.to_npm_version("1.0.0rc2") == "1.0.0-rc.2"
    assert module.to_office_version("0.2.0b0") == "0.2.0.0"
    assert module.to_office_version("0.2.0b1") == "0.2.0.1"
    assert module.to_office_version("1.2.3") == "1.2.3.0"


def test_repo_static_versions_in_sync() -> None:
    module = _load_check_versions_module()
    assert module.check_versions(REPO_ROOT) == []


def test_sync_rewrites_static_files_in_tmp_root(tmp_path: Path) -> None:
    module = _load_check_versions_module()
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "rulebook"\nversion = "1.2.3b2"\n', encoding="utf-8"
    )
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text(
        '{"name": "rulebook-web", "version": "0.0.0"}\n', encoding="utf-8"
    )
    (tmp_path / "word-addin").mkdir()
    (tmp_path / "word-addin" / "manifest.xml").write_text(
        "<OfficeApp><Version>0.0.0.0</Version></OfficeApp>\n", encoding="utf-8"
    )
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples" / "sample_playbook.yaml").write_text(
        'version: "0.0.0"\nname: "Example"\n', encoding="utf-8"
    )

    changed = module.sync_versions(tmp_path)

    assert module.read_web_version(tmp_path) == "1.2.3-beta.2"
    assert module.read_manifest_version(tmp_path) == "1.2.3.2"
    assert module.read_sample_playbook_version(tmp_path) == "1.2.3b2"
    assert len(changed) == 3


def test_env_example_matches_config_defaults() -> None:
    module = _load_check_versions_module()
    env_values = module._parse_env_example(REPO_ROOT)
    settings = RulebookSettings(_env_file=None)
    assert env_values["RULEBOOK_REASONING_EFFORT"] == settings.reasoning_effort
    assert env_values["RULEBOOK_OPENROUTER_MAX_TOKENS"] == str(settings.openrouter_max_tokens)
    assert env_values["RULEBOOK_MAX_UPLOAD_BYTES"] == str(settings.max_upload_bytes)
    assert env_values["RULEBOOK_MAX_UPLOAD_FILES"] == str(settings.max_upload_files)
    assert env_values["RULEBOOK_MAX_DOCX_UNCOMPRESSED_BYTES"] == str(
        settings.max_docx_uncompressed_bytes
    )
    assert env_values["RULEBOOK_MAX_DOCX_ZIP_ENTRIES"] == str(settings.max_docx_zip_entries)
    default_key = RulebookSettings(_env_file=None, api_key="")
    assert env_values["RULEBOOK_API_KEY"] == default_key.api_key.get_secret_value()
    assert env_values["RULEBOOK_LOG_LEVEL"] == settings.log_level
    assert env_values["RULEBOOK_RATE_LIMIT_WINDOW_SECONDS"] == str(
        settings.rate_limit_window_seconds
    )
    assert env_values["RULEBOOK_RATE_LIMIT_REVIEWS"] == str(settings.rate_limit_reviews)
    assert env_values["RULEBOOK_RATE_LIMIT_ONBOARDING"] == str(settings.rate_limit_onboarding)


def test_api_key_drift_mismatch_does_not_print_values(tmp_path: Path) -> None:
    module = _load_check_versions_module()
    for rel in (
        "pyproject.toml",
        "web/package.json",
        "word-addin/manifest.xml",
        "examples/sample_playbook.yaml",
        ".env.example",
    ):
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / rel, dest)
    env_example = tmp_path / ".env.example"
    env_example.write_text(
        env_example.read_text(encoding="utf-8").replace(
            "RULEBOOK_API_KEY=\n", "RULEBOOK_API_KEY=synthetic-wrong-value\n", 1
        ),
        encoding="utf-8",
    )
    mismatches = module.check_versions(tmp_path)
    assert any("RULEBOOK_API_KEY" in m for m in mismatches), mismatches
    assert "synthetic-wrong-value" not in "\n".join(mismatches)


def test_new_playbook_defaults_to_package_version() -> None:
    assert Playbook().version == __version__


def test_fastapi_version_matches_package_version(tmp_path: Path) -> None:
    from rulebook.api.server import create_app

    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=RulebookSettings(_env_file=None),
    )
    assert api.version == __version__
