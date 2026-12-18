"""Offline tests for backend hygiene fixes (P1-1, P1-7; synthetic fixtures only).

Covers the read-only ``GET /api/prs`` contract, the startup legacy PR
migration helper, startup resilience when migration fails, and the absence of
the server filesystem path from ``GET /api/overview``. No live LLM calls.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rulebook.api import server as server_module
from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.models import Playbook, PlaybookPR, PlaybookRule
from rulebook.playbook.store import RulebookDB, save_playbook

LEGACY_SUMMARY = (
    "Counsel refined AI wording on 'data_privacy_security' in 'Alpha_MSA'. "
    "Propose adding lawyer phrasing as a surgical exemplar."
)


def _settings() -> RulebookSettings:
    return RulebookSettings(_env_file=None, api_key="")


def _save_playbook(tmp_path: Path) -> Path:
    pb_path = tmp_path / "playbook.yaml"
    save_playbook(
        Playbook(
            name="Synthetic Vendor Playbook",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="data_privacy_security",
                    title="Data Privacy and Security",
                    lock_state="approved",
                    preferred_position="Provider shall notify Customer within 72 hours.",
                )
            ],
        ),
        pb_path,
    )
    return pb_path


def _legacy_pr(pr_id: str = "pr-legacy-1") -> PlaybookPR:
    return PlaybookPR(
        pr_id=pr_id,
        created_at="2026-12-08T00:00:00Z",
        rule_id="data_privacy_security",
        theme="",
        change_type="add_surgical_exemplar",
        summary=LEGACY_SUMMARY,
        proposed_patch={
            "before_span": "Provider shall notify Customer within 72 hours of any incident.",
            "after_span": "Provider shall notify Customer within 24 hours of any incident.",
            "source_deal": "Alpha_MSA",
        },
        supporting_deals=["Alpha_MSA"],
        evidence_count=1,
    )


def _seed_prs(db_path: Path, *prs: PlaybookPR) -> None:
    db = RulebookDB(db_path)
    try:
        for pr in prs:
            db.save_pr(pr)
    finally:
        db.close()


def _create_app(tmp_path: Path):
    return create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=_settings(),
        llm_factory=None,
        triage_llm_factory=lambda: None,
    )


def test_get_prs_is_read_only_with_legacy_state(tmp_path: Path) -> None:
    pb_path = _save_playbook(tmp_path)
    db_path = tmp_path / "rulebook.db"
    api = _create_app(tmp_path)

    # Startup migration records the flag on the fresh DB. Reset to the exact
    # unmigrated state (legacy pending PR, flag absent) before the GET.
    legacy = _legacy_pr()
    db = RulebookDB(db_path)
    try:
        db.save_pr(legacy)
        db.delete_sync_meta("prs_semantic_migrated_v1")
    finally:
        db.close()
    playbook_before = pb_path.read_bytes()

    client = TestClient(api)
    response = client.get("/api/prs")
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert body[0]["pr_id"] == "pr-legacy-1"
    assert body[0]["theme"] == ""
    assert body[0]["summary"] == LEGACY_SUMMARY

    db = RulebookDB(db_path)
    try:
        assert db.get_sync_meta("prs_semantic_migrated_v1") == ""
        prs = db.list_prs()
        assert len(prs) == 1
        assert prs[0].theme == ""
        assert prs[0].summary == LEGACY_SUMMARY
        assert prs[0].proposed_patch == legacy.proposed_patch
    finally:
        db.close()
    assert pb_path.read_bytes() == playbook_before


def test_startup_migrates_legacy_prs_once(tmp_path: Path) -> None:
    _save_playbook(tmp_path)
    db_path = tmp_path / "rulebook.db"
    _seed_prs(db_path, _legacy_pr())

    # Creating the app performs the consolidation and records the flag.
    _create_app(tmp_path)

    db = RulebookDB(db_path)
    try:
        assert db.get_sync_meta("prs_semantic_migrated_v1") == "1"
        prs = db.list_prs()
        assert len(prs) == 1
        migrated = prs[0]
        assert migrated.theme != ""
        assert "surgical exemplar" not in migrated.summary.lower()
        assert migrated.proposed_patch.get("proposed_change_text")
    finally:
        db.close()

    # A second app instance sees the flag and leaves a newly seeded legacy PR
    # untouched, proving the migration only runs once per database.
    _seed_prs(db_path, _legacy_pr("pr-legacy-2"))
    _create_app(tmp_path)

    db = RulebookDB(db_path)
    try:
        untouched = db.get_pr("pr-legacy-2")
        assert untouched is not None
        assert untouched.theme == ""
        assert untouched.summary == LEGACY_SUMMARY
        assert db.get_sync_meta("prs_semantic_migrated_v1") == "1"
    finally:
        db.close()


def test_startup_migration_failure_logs_error_type_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sentinel = "SENTINEL_MIGRATION_DETAIL"

    def failing_migration(ctx: object) -> None:
        raise RuntimeError(sentinel)

    monkeypatch.setattr(server_module, "migrate_legacy_prs", failing_migration)
    with caplog.at_level(logging.WARNING, logger="rulebook.api.server"):
        api = _create_app(tmp_path)
    assert api is not None

    records = [
        record
        for record in caplog.records
        if record.getMessage() == "Legacy Playbook PR migration failed"
    ]
    assert len(records) == 1
    record = records[0]
    assert getattr(record, "error_type", "") == "RuntimeError"
    assert getattr(record, "event", "") == "prs_legacy_migration_failed"
    assert sentinel not in record.getMessage()
    assert sentinel not in caplog.text


def test_overview_does_not_expose_playbook_path(tmp_path: Path) -> None:
    _save_playbook(tmp_path)
    client = TestClient(_create_app(tmp_path))

    response = client.get("/api/overview")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["playbook"]["rule_count"] == 1
    assert "playbook_path" not in payload["playbook"]
    assert str(tmp_path) not in response.text
