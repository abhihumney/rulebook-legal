"""WC-44: versioned SQLite schema migrations (ADR-0009).

Covers fresh databases, legacy pre-versioning databases (no
``schema_migrations`` table, tables missing later columns and whole later
tables), reopening an already-migrated database, rejection of databases
stamped newer than this build, and rollback of a failed migration. All
fixtures are synthetic and built in pytest temp directories.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from rulebook.playbook import store as store_module
from rulebook.playbook.store import SCHEMA_VERSION, RulebookDB

LEGACY_TABLES = ("precedents", "feedback_items", "playbook_prs", "review_runs")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _user_version(db_path: Path) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("PRAGMA user_version").fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def _build_legacy_db(db_path: Path) -> None:
    """A pre-versioning database: old table shapes, no version table.

    ``precedents`` lacks clause_heading/source_file/summary,
    ``feedback_items`` lacks run_id/content_hash, ``playbook_prs`` lacks
    theme/auto_accepted/applied_at/revert_meta_json, and later tables
    (templates, drive_sync_items, onboarding_docs, ...) do not exist yet.
    """
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE precedents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            clause_id TEXT NOT NULL,
            deal_id TEXT NOT NULL,
            section TEXT DEFAULT '',
            date TEXT DEFAULT '',
            deal_tier TEXT DEFAULT 'standard',
            outcome TEXT DEFAULT 'held_preferred',
            quote TEXT NOT NULL
        );

        CREATE TABLE review_runs (
            run_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            source_docx TEXT NOT NULL,
            output_docx TEXT NOT NULL,
            manifest_json TEXT NOT NULL
        );

        CREATE TABLE feedback_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            deal_name TEXT NOT NULL,
            deal_value REAL,
            rule_id TEXT NOT NULL,
            paragraph_index INTEGER NOT NULL,
            classification TEXT NOT NULL,
            ai_target_span TEXT DEFAULT '',
            ai_replacement_span TEXT DEFAULT '',
            lawyer_final_text TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE playbook_prs (
            pr_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            change_type TEXT NOT NULL,
            summary TEXT NOT NULL,
            proposed_patch_json TEXT NOT NULL,
            supporting_deals_json TEXT NOT NULL,
            evidence_count INTEGER NOT NULL,
            dismiss_reason TEXT DEFAULT ''
        );
        """
    )
    conn.execute(
        "INSERT INTO precedents (clause_id, deal_id, section, quote) VALUES (?, ?, ?, ?)",
        ("liability_cap", "synthetic-deal-1", "5", "Synthetic legacy precedent quote."),
    )
    conn.execute(
        """
        INSERT INTO feedback_items
            (deal_name, deal_value, rule_id, paragraph_index, classification,
             ai_target_span, ai_replacement_span, lawyer_final_text)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Synthetic Deal One",
            250000.0,
            "liability_cap",
            3,
            "ACCEPTED_MODIFIED",
            "old synthetic span",
            "new synthetic span",
            "new synthetic span",
        ),
    )
    conn.execute(
        """
        INSERT INTO playbook_prs
            (pr_id, created_at, status, rule_id, change_type, summary,
             proposed_patch_json, supporting_deals_json, evidence_count, dismiss_reason)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "pr-synthetic-1",
            "2026-01-01T00:00:00Z",
            "pending",
            "liability_cap",
            "update_preferred",
            "Synthetic legacy PR.",
            "{}",
            "[]",
            1,
            "",
        ),
    )
    conn.commit()
    conn.close()


def test_fresh_database_is_stamped_at_current_schema_version(tmp_path: Path) -> None:
    db_path = tmp_path / "fresh.db"
    db = RulebookDB(db_path)
    try:
        assert SCHEMA_VERSION == 2
        assert db.schema_version == SCHEMA_VERSION
        rows = db.conn.execute(
            "SELECT version, description, applied_at FROM schema_migrations ORDER BY version"
        ).fetchall()
        assert [(int(r[0]), r[1]) for r in rows] == [
            (1, "baseline schema, versioned"),
            (2, "add comment_count to onboarding_docs"),
        ]
        assert str(rows[0][2]).endswith("Z")
        for table in (
            *LEGACY_TABLES,
            "templates",
            "drive_sync_items",
            "drive_sync_meta",
            "company_profile",
            "onboarding_docs",
            "precedents_fts",
            "schema_migrations",
        ):
            exists = db.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name = ?", (table,)
            ).fetchone()
            assert exists is not None, table
    finally:
        db.close()
    assert _user_version(db_path) == SCHEMA_VERSION


def test_reopening_a_migrated_database_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "reopen.db"
    db = RulebookDB(db_path)
    db.save_pr(_synthetic_pr())
    db.close()

    reopened = RulebookDB(db_path)
    try:
        assert reopened.schema_version == SCHEMA_VERSION
        rows = reopened.conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
        assert [int(r[0]) for r in rows] == [1, 2]
        pr = reopened.get_pr("pr-synthetic-1")
        assert pr is not None
        assert pr.summary == "Synthetic migrated PR."
    finally:
        reopened.close()
    assert _user_version(db_path) == SCHEMA_VERSION


def test_legacy_database_migrates_preserving_rows_and_adding_defaults(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy.db"
    _build_legacy_db(db_path)
    assert _user_version(db_path) == 0

    db = RulebookDB(db_path)
    try:
        assert db.schema_version == SCHEMA_VERSION

        # Later columns arrive with their historical defaults.
        assert "theme" in _columns(db.conn, "playbook_prs")
        assert "auto_accepted" in _columns(db.conn, "playbook_prs")
        assert "applied_at" in _columns(db.conn, "playbook_prs")
        assert "revert_meta_json" in _columns(db.conn, "playbook_prs")
        assert "run_id" in _columns(db.conn, "feedback_items")
        assert "content_hash" in _columns(db.conn, "feedback_items")
        assert "clause_heading" in _columns(db.conn, "precedents")
        assert "source_file" in _columns(db.conn, "precedents")
        assert "summary" in _columns(db.conn, "precedents")

        # Later tables are created empty.
        assert db.list_templates() == []
        assert db.list_onboarding_docs() == []
        assert db.list_drive_items() == []

        # Pre-existing rows survive with the new columns at their defaults.
        pr = db.get_pr("pr-synthetic-1")
        assert pr is not None
        assert pr.summary == "Synthetic legacy PR."
        assert pr.theme == ""
        assert pr.auto_accepted is False
        assert pr.applied_at == ""
        assert pr.revert_meta == {}

        feedback = db.get_feedback_for_rule("liability_cap")
        assert len(feedback) == 1
        assert feedback[0].lawyer_final_text == "new synthetic span"
        fb_row = db.conn.execute("SELECT run_id, content_hash FROM feedback_items").fetchone()
        assert fb_row is not None
        assert (fb_row[0], fb_row[1]) == ("", "")

        precedents = db.search_precedents("liability_cap", "Synthetic legacy precedent")
        assert len(precedents) == 1
        assert precedents[0].quote == "Synthetic legacy precedent quote."
        assert precedents[0].clause_heading == ""
        assert precedents[0].summary == ""
    finally:
        db.close()
    assert _user_version(db_path) == SCHEMA_VERSION

    # Migrating an already-migrated legacy database changes nothing further.
    reopened = RulebookDB(db_path)
    try:
        assert reopened.schema_version == SCHEMA_VERSION
        assert reopened.get_pr("pr-synthetic-1") is not None
    finally:
        reopened.close()


def test_database_newer_than_this_build_is_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "newer.db"
    RulebookDB(db_path).close()
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
        (SCHEMA_VERSION + 1, "future synthetic migration", "2026-01-01T00:00:00Z"),
    )
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()

    with pytest.raises(RuntimeError, match="newer than this build supports"):
        RulebookDB(db_path)


def test_newer_user_version_alone_is_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "newer-pragma.db"
    RulebookDB(db_path).close()
    conn = sqlite3.connect(str(db_path))
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 7}")
    conn.commit()
    conn.close()

    with pytest.raises(RuntimeError, match="newer than this build supports"):
        RulebookDB(db_path)


def test_failed_migration_rolls_back_without_stamping(tmp_path: Path, monkeypatch) -> None:
    def _failing_migration(conn: sqlite3.Connection) -> None:
        conn.execute("CREATE TABLE should_not_survive (id INTEGER PRIMARY KEY)")
        raise RuntimeError("synthetic migration failure")

    monkeypatch.setattr(store_module, "SCHEMA_VERSION", 1)
    monkeypatch.setattr(
        store_module,
        "_MIGRATIONS",
        ((1, "synthetic failing migration", _failing_migration),),
    )
    db_path = tmp_path / "failing.db"
    with pytest.raises(RuntimeError, match="synthetic migration failure"):
        RulebookDB(db_path)

    conn = sqlite3.connect(str(db_path))
    try:
        assert _columns(conn, "should_not_survive") == set()
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        assert rows == []
        pragma_row = conn.execute("PRAGMA user_version").fetchone()
        assert pragma_row is not None
        assert int(pragma_row[0]) == 0
    finally:
        conn.close()

    # With the real registry restored, the same file migrates cleanly.
    monkeypatch.undo()
    db = RulebookDB(db_path)
    try:
        assert db.schema_version == SCHEMA_VERSION
        assert db.list_templates() == []
    finally:
        db.close()


def test_sqlite_uses_wal_mode_and_busy_timeout(tmp_path: Path) -> None:
    db_path = tmp_path / "wal.db"
    db = RulebookDB(db_path)
    try:
        assert db.conn.row_factory is sqlite3.Row
        journal = db.conn.execute("PRAGMA journal_mode").fetchone()
        timeout = db.conn.execute("PRAGMA busy_timeout").fetchone()
        assert journal is not None
        assert str(journal[0]).lower() == "wal"
        assert timeout is not None
        assert int(timeout[0]) == 5000
        assert db.schema_version == SCHEMA_VERSION
    finally:
        db.close()
    assert not db_path.with_name(db_path.name + "-wal").exists()
    assert not db_path.with_name(db_path.name + "-shm").exists()

    reopened = RulebookDB(db_path)
    try:
        assert reopened.schema_version == SCHEMA_VERSION
    finally:
        reopened.close()


def test_v1_database_migrates_to_v2_adding_comment_count(tmp_path: Path) -> None:
    """Explicit v1 fixture without onboarding_docs.comment_count upgrades cleanly to v2."""
    from rulebook.models import OnboardingDocument

    db_path = tmp_path / "v1.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                description TEXT NOT NULL DEFAULT '',
                applied_at TEXT NOT NULL
            )
            """
        )
        store_module._migrate_to_v1(conn)
        conn.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
            (1, "baseline schema, versioned", "2026-01-01T00:00:00Z"),
        )
        conn.execute(
            """
            INSERT INTO onboarding_docs (
                doc_id, filename, doc_kind, local_path, deal_name,
                parsed_date, clause_count, tracked_changes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "ob-v1",
                "Synthetic_Deal_v1.docx",
                "deal",
                "",
                "Synthetic Deal",
                "2026-01-01",
                5,
                2,
                "2026-01-01T00:00:00Z",
            ),
        )
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
        assert "comment_count" not in _columns(conn, "onboarding_docs")
    finally:
        conn.close()

    db = RulebookDB(db_path)
    try:
        assert db.schema_version == 2
        assert "comment_count" in _columns(db.conn, "onboarding_docs")
        existing = db.get_onboarding_doc("ob-v1")
        assert existing is not None
        assert existing.tracked_changes == 2
        assert existing.comment_count == 0

        db.save_onboarding_doc(
            OnboardingDocument(
                doc_id="ob-v2",
                filename="Synthetic_Deal_Comments.docx",
                doc_kind="deal",
                deal_name="Synthetic Deal",
                parsed_date="2026-02-01",
                clause_count=5,
                tracked_changes=1,
                comment_count=3,
                created_at="2026-02-01T00:00:00Z",
            )
        )
        saved = db.get_onboarding_doc("ob-v2")
        assert saved is not None
        assert saved.comment_count == 3
    finally:
        db.close()
    assert _user_version(db_path) == 2


def _synthetic_pr():
    from rulebook.models import PlaybookPR

    return PlaybookPR(
        pr_id="pr-synthetic-1",
        created_at="2026-01-01T00:00:00Z",
        status="pending",
        rule_id="liability_cap",
        change_type="update_preferred",
        summary="Synthetic migrated PR.",
        proposed_patch={},
        supporting_deals=[],
        evidence_count=1,
    )
