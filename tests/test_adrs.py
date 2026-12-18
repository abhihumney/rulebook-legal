"""WC-43: architecture decision records stay complete and in sync.

Each ADR names real modules and settings, so these guards cross-check
the prose against the sources of truth it describes (``store.py``,
``api/context.py``, ``llm/client.py``, and ``config.py`` defaults) and
pin the docs-site wiring (nav entries, index links, home page entry).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from rulebook.config import RulebookSettings

REPO_ROOT = Path(__file__).resolve().parent.parent
ADR_DIR = REPO_ROOT / "docs" / "adr"

ADRS = {
    "0001-sqlite-store-and-scaling-ceiling.md": (
        "ADR-0001",
        "src/rulebook/playbook/store.py",
        "runs/rulebook.db",
        "FTS5",
        "WC-44",
    ),
    "0002-in-memory-review-jobs.md": (
        "ADR-0002",
        "src/rulebook/api/context.py",
        "jobs",
        "review_runs",
    ),
    "0003-thread-locked-playbook-writes.md": (
        "ADR-0003",
        "playbook_lock",
        "threading.Lock",
        "save_playbook",
        "os.replace",
    ),
    "0004-byo-llm-provider-abstraction.md": (
        "ADR-0004",
        "LLMClient",
        "MockLLMClient",
        "openrouter",
        "anthropic",
        "openai",
        "gemini",
        "ollama",
        "RULEBOOK_PROVIDER",
        "RULEBOOK_TRIAGE_MODEL",
    ),
    "0005-openrouter-zdr-default.md": (
        "ADR-0005",
        "OPENROUTER_ZDR",
        "data_collection",
        "deny",
    ),
    "0006-privacy-boundary-local-corpora.md": (
        "ADR-0006",
        "AGENTS.md",
        "synthetic",
        "WC-34",
        "WC-51",
    ),
    "0007-shared-api-key-authentication.md": (
        "ADR-0007",
        "RULEBOOK_API_KEY",
        "SecretStr",
        "X-API-Key",
        "Authorization: Bearer",
        "WC-33",
        "WC-53",
        "/healthz",
        "/openapi.json",
    ),
    "0008-database-future-and-postgres-trigger.md": (
        "ADR-0008",
        "Postgres",
        "WC-44",
        "multi-instance",
    ),
    "0009-versioned-sqlite-schema-migrations.md": (
        "ADR-0009",
        "SCHEMA_VERSION",
        "schema_migrations",
        "user_version",
        "WC-44",
    ),
}


def _adr(name: str) -> str:
    return (ADR_DIR / name).read_text(encoding="utf-8")


class _DocsSafeLoader(yaml.SafeLoader):
    """Reads the MkDocs python/name Mermaid tag as a plain string."""


def _construct_python_name(loader: yaml.SafeLoader, suffix: str, node: Any) -> str:
    return suffix


_DocsSafeLoader.add_multi_constructor("tag:yaml.org,2002:python/name:", _construct_python_name)


def _nav_files(nav: Any) -> list[str]:
    files: list[str] = []
    if isinstance(nav, list):
        for item in nav:
            files.extend(_nav_files(item))
    elif isinstance(nav, dict):
        for value in nav.values():
            if isinstance(value, str):
                files.append(value)
            else:
                files.extend(_nav_files(value))
    return files


def test_adr_index_lists_every_record_with_metadata() -> None:
    index = (ADR_DIR / "README.md").read_text(encoding="utf-8")
    for name in ADRS:
        assert name in index, name
        text = _adr(name)
        for needle in (name.replace(".md", "").split("-", 1)[0].upper(), "Status: Accepted"):
            assert needle in index or needle in text, (name, needle)
        assert "Date: 2026-12-11" in text, name
        for heading in ("## Context", "## Decision", "## Consequences", "## Revisit trigger"):
            assert heading in text, (name, heading)
        assert "\u2014" not in text, name


def test_adr_subjects_are_named_in_each_record() -> None:
    for name, needles in ADRS.items():
        text = _adr(name)
        for needle in needles:
            assert needle in text, (name, needle)


def test_sqlite_adr_matches_the_store_schema() -> None:
    store = (REPO_ROOT / "src" / "rulebook" / "playbook" / "store.py").read_text(encoding="utf-8")
    for table in (
        "precedents",
        "review_runs",
        "feedback_items",
        "playbook_prs",
        "templates",
        "drive_sync_items",
        "onboarding_docs",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in store, table
        assert table in _adr("0001-sqlite-store-and-scaling-ceiling.md"), table
    assert "USING fts5" in store
    assert "os.replace" in store


def test_migration_adr_matches_the_store_implementation() -> None:
    from rulebook.playbook.store import SCHEMA_VERSION

    store = (REPO_ROOT / "src/rulebook/playbook/store.py").read_text(encoding="utf-8")
    text = _adr("0009-versioned-sqlite-schema-migrations.md")
    for needle in (
        f"SCHEMA_VERSION = {SCHEMA_VERSION}",
        "_MIGRATIONS",
        "schema_migrations",
        "PRAGMA user_version",
        "_migrate_to_v1",
        "_add_column_if_missing",
        "def schema_version",
    ):
        assert needle in store, needle
    for needle in (
        "SCHEMA_VERSION",
        "_MIGRATIONS",
        "schema_migrations",
        "PRAGMA user_version",
        "_add_column_if_missing",
        "schema_version",
    ):
        assert needle in text, needle
    for needle in ("transaction", "newer than", "legacy"):
        assert needle in text, needle


def test_jobs_and_lock_adrs_match_api_context() -> None:
    context = (REPO_ROOT / "src" / "rulebook" / "api" / "context.py").read_text(encoding="utf-8")
    assert "jobs: dict[str, dict[str, Any]]" in context
    assert "playbook_lock: threading.Lock" in context
    assert "jobs_lock: threading.Lock" in context


def test_provider_and_zdr_adrs_match_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for env_var in ("RULEBOOK_PROVIDER", "OPENROUTER_ZDR", "RULEBOOK_API_KEY"):
        monkeypatch.delenv(env_var, raising=False)
    settings = RulebookSettings(_env_file=None)
    assert settings.provider == "openrouter"
    assert settings.openrouter_zdr is True
    assert settings.api_key.get_secret_value() == ""
    client = (REPO_ROOT / "src" / "rulebook" / "llm" / "client.py").read_text(encoding="utf-8")
    assert "class LLMClient(Protocol)" in client
    assert "class MockLLMClient" in client
    assert '"data_collection": "deny"' in client


def test_postgres_trigger_is_decided_but_not_built() -> None:
    text = _adr("0008-database-future-and-postgres-trigger.md")
    for needle in ("Stay on SQLite", "triggers are", "more than one API process", "WC-44"):
        assert needle in text, needle


def test_adr_relative_links_resolve() -> None:
    for path in sorted(ADR_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)]+)\)", text):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            file_part = target.split("#", 1)[0]
            if file_part:
                assert (path.parent / file_part).exists(), (path.name, target)


def test_docs_site_nav_and_home_link_the_adrs() -> None:
    config = yaml.load(
        (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8"), Loader=_DocsSafeLoader
    )
    files = _nav_files(config["nav"])
    assert "adr/README.md" in files
    for name in ADRS:
        assert f"adr/{name}" in files, name
    home = (REPO_ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    assert "(adr/README.md)" in home
    architecture = (REPO_ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    assert "(adr/README.md)" in architecture
