"""Living Playbook YAML persistence and SQLite + FTS5 precedent/PR database."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

try:  # pragma: no cover - Windows falls back to the in-process lock below
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

from rulebook.models import (
    CompanyProfile,
    FeedbackItem,
    OnboardingDocument,
    Playbook,
    PlaybookPR,
    PrecedentRef,
    ReviewManifest,
    TemplateProfile,
)


def load_playbook(path: str | Path) -> Playbook:
    """Load a Playbook from a YAML file."""
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Playbook.model_validate(raw or {})


def save_playbook(playbook: Playbook, path: str | Path) -> Path:
    """Save a Playbook atomically as clean, human-diffable YAML."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = playbook.model_dump(mode="json")
    rendered = yaml.safe_dump(
        data,
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(rendered)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return path


class PlaybookWriteLock:
    """Serialize a Playbook load -> modify -> save -> index sequence.

    The in-process mutex serializes threads using the same path, and the
    adjacent ``<playbook>.yaml.lock`` file is held with ``flock`` so a
    Drive-watch process and the API process cannot both load an old copy
    and overwrite one another. Re-entering from the same thread is allowed
    (``maybe_auto_accept_prs`` saves while the caller already holds it).
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self._mutex = threading.Lock()
        self._owner: int | None = None
        self._depth = 0

    @contextmanager
    def hold(self) -> Iterator[None]:
        thread_id = threading.get_ident()
        if self._owner == thread_id:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self._mutex.acquire()
        try:
            self._owner = thread_id
            self._depth = 1
            self.lock_path.parent.mkdir(parents=True, exist_ok=True)
            with self.lock_path.open("a+", encoding="utf-8") as lock_file:
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    if fcntl is not None:
                        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        finally:
            self._owner = None
            self._depth = 0
            self._mutex.release()


_WRITE_LOCKS: dict[Path, PlaybookWriteLock] = {}
_WRITE_LOCKS_GUARD = threading.Lock()


def playbook_write_lock(path: str | Path) -> PlaybookWriteLock:
    """Return the process-wide lock object for one Playbook path."""
    key = Path(path).expanduser().resolve()
    with _WRITE_LOCKS_GUARD:
        lock = _WRITE_LOCKS.get(key)
        if lock is None:
            lock = PlaybookWriteLock(key)
            _WRITE_LOCKS[key] = lock
    return lock


SCHEMA_VERSION = 2
"""Current SQLite schema version written by this build (WC-44, ADR-0009)."""

SchemaMigration = Callable[[sqlite3.Connection], None]

_BASELINE_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS precedents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        clause_id TEXT NOT NULL,
        deal_id TEXT NOT NULL,
        section TEXT DEFAULT '',
        clause_heading TEXT DEFAULT '',
        date TEXT DEFAULT '',
        source_file TEXT DEFAULT '',
        deal_tier TEXT DEFAULT 'standard',
        outcome TEXT DEFAULT 'held_preferred',
        summary TEXT DEFAULT '',
        quote TEXT NOT NULL
    )
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS precedents_fts USING fts5(
        clause_id,
        deal_id,
        quote,
        content='precedents',
        content_rowid='id'
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS precedents_ai AFTER INSERT ON precedents BEGIN
        INSERT INTO precedents_fts(rowid, clause_id, deal_id, quote)
        VALUES (new.id, new.clause_id, new.deal_id, new.quote);
    END
    """,
    """
    CREATE TABLE IF NOT EXISTS review_runs (
        run_id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        source_docx TEXT NOT NULL,
        output_docx TEXT NOT NULL,
        manifest_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS feedback_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        deal_name TEXT NOT NULL,
        deal_value REAL,
        rule_id TEXT NOT NULL,
        paragraph_index INTEGER NOT NULL,
        classification TEXT NOT NULL,
        ai_target_span TEXT DEFAULT '',
        ai_replacement_span TEXT DEFAULT '',
        lawyer_final_text TEXT DEFAULT '',
        run_id TEXT DEFAULT '',
        content_hash TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS playbook_prs (
        pr_id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        status TEXT NOT NULL,
        rule_id TEXT NOT NULL,
        theme TEXT DEFAULT '',
        change_type TEXT NOT NULL,
        summary TEXT NOT NULL,
        proposed_patch_json TEXT NOT NULL,
        supporting_deals_json TEXT NOT NULL,
        evidence_count INTEGER NOT NULL,
        dismiss_reason TEXT DEFAULT '',
        auto_accepted INTEGER DEFAULT 0,
        applied_at TEXT DEFAULT '',
        revert_meta_json TEXT DEFAULT '{}'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS templates (
        template_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        agreement_type TEXT DEFAULT 'B2B SaaS Agreement',
        our_role TEXT DEFAULT 'vendor',
        source_path TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        profile_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS drive_sync_items (
        file_id TEXT PRIMARY KEY,
        folder_role TEXT NOT NULL,
        name TEXT NOT NULL,
        relative_path TEXT DEFAULT '',
        web_view_link TEXT DEFAULT '',
        modified_time TEXT DEFAULT '',
        md5_checksum TEXT DEFAULT '',
        local_path TEXT DEFAULT '',
        status TEXT DEFAULT 'synced',
        linked_id TEXT DEFAULT '',
        meta_json TEXT DEFAULT '{}',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS drive_sync_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS company_profile (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        profile_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS onboarding_docs (
        doc_id TEXT PRIMARY KEY,
        filename TEXT NOT NULL,
        doc_kind TEXT NOT NULL DEFAULT 'deal',
        local_path TEXT DEFAULT '',
        deal_name TEXT DEFAULT '',
        parsed_date TEXT DEFAULT '',
        clause_count INTEGER DEFAULT 0,
        tracked_changes INTEGER DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """,
)


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column_if_missing(
    conn: sqlite3.Connection, table: str, column: str, definition: str
) -> None:
    # Table, column, and definition are internal migration constants, never
    # caller input; SQLite cannot bind identifiers as query parameters.
    if column not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _migrate_to_v1(conn: sqlite3.Connection) -> None:
    """Baseline schema (WC-44): every current table plus legacy columns.

    Idempotent by construction (`CREATE TABLE IF NOT EXISTS` plus guarded
    column additions), so it serves fresh databases and legacy pre-versioning
    databases that lack the columns added after their tables were created.
    """
    for statement in _BASELINE_SCHEMA_STATEMENTS:
        conn.execute(statement)
    _add_column_if_missing(conn, "playbook_prs", "theme", "TEXT DEFAULT ''")
    _add_column_if_missing(conn, "playbook_prs", "auto_accepted", "INTEGER DEFAULT 0")
    _add_column_if_missing(conn, "playbook_prs", "applied_at", "TEXT DEFAULT ''")
    _add_column_if_missing(conn, "playbook_prs", "revert_meta_json", "TEXT DEFAULT '{}'")
    _add_column_if_missing(conn, "feedback_items", "run_id", "TEXT DEFAULT ''")
    _add_column_if_missing(conn, "feedback_items", "content_hash", "TEXT DEFAULT ''")
    _add_column_if_missing(conn, "precedents", "clause_heading", "TEXT DEFAULT ''")
    _add_column_if_missing(conn, "precedents", "source_file", "TEXT DEFAULT ''")
    _add_column_if_missing(conn, "precedents", "summary", "TEXT DEFAULT ''")


def _migrate_to_v2(conn: sqlite3.Connection) -> None:
    """Record detected Word comment counts on uploaded onboarding documents."""
    _add_column_if_missing(conn, "onboarding_docs", "comment_count", "INTEGER DEFAULT 0")


# Append-only registry (ADR-0009): never edit a migration after it ships;
# add the next version, bump SCHEMA_VERSION, and test it against an
# old-version fixture.
_MIGRATIONS: tuple[tuple[int, str, SchemaMigration], ...] = (
    (1, "baseline schema, versioned", _migrate_to_v1),
    (2, "add comment_count to onboarding_docs", _migrate_to_v2),
)


class RulebookDB:
    """Local SQLite + FTS5 store for precedents, review manifests, feedback, and Playbook PRs."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        # WAL allows readers to proceed during a write, and busy_timeout waits
        # up to 5s for a competing writer instead of failing immediately. On
        # ':memory:' databases the journal_mode pragma harmlessly returns
        # 'memory'.
        self.conn.execute("PRAGMA busy_timeout = 5000")
        self.conn.execute("PRAGMA journal_mode = WAL").fetchone()
        self._init_schema()

    def close(self) -> None:
        self.conn.close()

    @property
    def schema_version(self) -> int:
        """The recorded SQLite schema version (0 only before the first migration)."""
        row = self.conn.execute(
            "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
        ).fetchone()
        return int(row[0]) if row else 0

    def _init_schema(self) -> None:
        self._migrate_schema()

    def _migrate_schema(self) -> None:
        """Apply pending versioned migrations in order (WC-44, ADR-0009).

        The ``schema_migrations`` table is the source of truth, mirrored to
        ``PRAGMA user_version`` inside the same transaction as each migration.
        A database without the table is a legacy (version 0) database. A
        database stamped newer than this build supports is rejected before
        any migration runs, so an older binary never rewrites a newer schema.
        """
        reported_row = self.conn.execute("PRAGMA user_version").fetchone()
        reported = int(reported_row[0]) if reported_row else 0
        if reported > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema version {reported} is newer than this build "
                f"supports ({SCHEMA_VERSION}); upgrade Rulebook to open this database."
            )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                description TEXT NOT NULL DEFAULT '',
                applied_at TEXT NOT NULL
            )
            """
        )
        self.conn.commit()
        applied = {
            int(r[0]) for r in self.conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        highest_applied = max(applied, default=0)
        if highest_applied > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema version {highest_applied} is newer than this build "
                f"supports ({SCHEMA_VERSION}); upgrade Rulebook to open this database."
            )
        versions = [version for version, _, _ in _MIGRATIONS]
        if versions != list(range(1, SCHEMA_VERSION + 1)):
            raise RuntimeError(
                "Schema migration registry is out of sync with SCHEMA_VERSION "
                f"({versions} vs {SCHEMA_VERSION})."
            )
        for version, description, migrate in _MIGRATIONS:
            if version in applied:
                continue
            applied_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            try:
                # Concurrent first requests can open fresh connections and
                # try to migrate at the same time. Take the write lock up
                # front, then re-check the ledger inside the transaction so
                # only one connection applies each migration.
                if self.conn.in_transaction:
                    self.conn.commit()
                self.conn.execute("BEGIN IMMEDIATE")
                already = self.conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
                ).fetchone()
                if already is not None:
                    self.conn.rollback()
                    applied.add(version)
                    continue
                migrate(self.conn)
                self.conn.execute(
                    "INSERT INTO schema_migrations (version, description, applied_at) "
                    "VALUES (?, ?, ?)",
                    (version, description, applied_at),
                )
                self.conn.execute(f"PRAGMA user_version = {version}")
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise
            applied.add(version)
        if reported != SCHEMA_VERSION:
            self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self.conn.commit()

    def index_playbook_precedents(self, playbook: Playbook) -> int:
        """Rebuild the FTS5 precedent index from a Living Playbook."""
        cur = self.conn.cursor()
        cur.execute("DELETE FROM precedents;")
        cur.execute("INSERT INTO precedents_fts(precedents_fts) VALUES('rebuild');")
        count = 0
        for rule in playbook.rules:
            for prec in rule.precedents:
                cur.execute(
                    """
                    INSERT INTO precedents (
                        clause_id, deal_id, section, clause_heading, date,
                        source_file, deal_tier, outcome, summary, quote
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rule.clause_id,
                        prec.deal_id,
                        prec.section,
                        prec.clause_heading,
                        prec.date,
                        prec.source_file,
                        prec.deal_tier,
                        prec.outcome,
                        prec.summary,
                        prec.quote,
                    ),
                )
                count += 1
        self.conn.commit()
        return count

    def search_precedents(
        self, clause_id: str, query_text: str = "", limit: int = 5
    ) -> list[PrecedentRef]:
        """Search indexed precedents by clause_id and optional FTS5 keywords."""
        cur = self.conn.cursor()
        rows: list[sqlite3.Row] = []
        tokens = [
            t
            for t in "".join(ch if ch.isalnum() else " " for ch in query_text).split()
            if len(t) > 3
        ]
        if tokens:
            fts_query = " OR ".join(tokens[:6])
            try:
                rows = cur.execute(
                    """
                    SELECT p.* FROM precedents p
                    JOIN precedents_fts f ON p.id = f.rowid
                    WHERE precedents_fts MATCH ? AND p.clause_id = ?
                    LIMIT ?
                    """,
                    (fts_query, clause_id, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []

        if not rows:
            rows = cur.execute(
                "SELECT * FROM precedents WHERE clause_id = ? LIMIT ?",
                (clause_id, limit),
            ).fetchall()

        results: list[PrecedentRef] = []
        for r in rows:
            keys = set(r.keys())
            results.append(
                PrecedentRef(
                    deal_id=r["deal_id"],
                    section=r["section"],
                    clause_heading=r["clause_heading"] if "clause_heading" in keys else "",
                    date=r["date"],
                    source_file=r["source_file"] if "source_file" in keys else "",
                    deal_tier=r["deal_tier"],
                    outcome=r["outcome"],
                    summary=r["summary"] if "summary" in keys else "",
                    quote=r["quote"],
                )
            )
        return results

    def save_manifest(self, manifest: ReviewManifest) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            INSERT OR REPLACE INTO review_runs (run_id, created_at, source_docx, output_docx, manifest_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                manifest.run_id,
                manifest.created_at,
                manifest.source_docx,
                manifest.output_docx,
                manifest.model_dump_json(),
            ),
        )
        self.conn.commit()

    def get_manifest(self, run_id: str) -> ReviewManifest | None:
        cur = self.conn.cursor()
        r = cur.execute(
            "SELECT manifest_json FROM review_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        return ReviewManifest.model_validate_json(r["manifest_json"]) if r else None

    def list_manifests(self) -> list[ReviewManifest]:
        cur = self.conn.cursor()
        rows = cur.execute(
            "SELECT manifest_json FROM review_runs ORDER BY created_at DESC"
        ).fetchall()
        return [ReviewManifest.model_validate_json(r["manifest_json"]) for r in rows]

    def delete_manifest(self, run_id: str) -> bool:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM review_runs WHERE run_id = ?", (run_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def record_feedback(self, items: list[FeedbackItem], *, run_id: str = "") -> list[FeedbackItem]:
        cur = self.conn.cursor()
        inserted: list[FeedbackItem] = []
        clean_run = run_id.strip()
        for item in items:
            norm_final = re.sub(r"\s+", " ", item.lawyer_final_text).strip()
            digest_src = (
                f"{item.rule_id}|{item.paragraph_index}|{item.classification.value}|{norm_final}"
            )
            content_hash = hashlib.sha256(digest_src.encode("utf-8")).hexdigest()[:24]
            if clean_run:
                existing = cur.execute(
                    """
                    SELECT 1 FROM feedback_items
                    WHERE run_id = ? AND paragraph_index = ? AND content_hash = ?
                    LIMIT 1
                    """,
                    (clean_run, item.paragraph_index, content_hash),
                ).fetchone()
                if existing is not None:
                    continue
            cur.execute(
                """
                INSERT INTO feedback_items (
                    deal_name, deal_value, rule_id, paragraph_index, classification,
                    ai_target_span, ai_replacement_span, lawyer_final_text,
                    run_id, content_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.deal_name,
                    item.deal_value,
                    item.rule_id,
                    item.paragraph_index,
                    item.classification.value,
                    item.ai_target_span,
                    item.ai_replacement_span,
                    item.lawyer_final_text,
                    clean_run,
                    content_hash,
                ),
            )
            inserted.append(item)
        self.conn.commit()
        return inserted

    def get_feedback_for_rule(
        self, rule_id: str, classification: str | None = None
    ) -> list[FeedbackItem]:
        cur = self.conn.cursor()
        if classification:
            rows = cur.execute(
                "SELECT * FROM feedback_items WHERE rule_id = ? AND classification = ? ORDER BY id",
                (rule_id, classification),
            ).fetchall()
        else:
            rows = cur.execute(
                "SELECT * FROM feedback_items WHERE rule_id = ? ORDER BY id",
                (rule_id,),
            ).fetchall()
        return [
            FeedbackItem(
                rule_id=r["rule_id"],
                paragraph_index=r["paragraph_index"],
                classification=r["classification"],
                ai_target_span=r["ai_target_span"],
                ai_replacement_span=r["ai_replacement_span"],
                lawyer_final_text=r["lawyer_final_text"],
                deal_name=r["deal_name"],
                deal_value=r["deal_value"],
            )
            for r in rows
        ]

    def save_pr(self, pr: PlaybookPR) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            INSERT OR REPLACE INTO playbook_prs (
                pr_id, created_at, status, rule_id, theme, change_type, summary,
                proposed_patch_json, supporting_deals_json, evidence_count, dismiss_reason,
                auto_accepted, applied_at, revert_meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pr.pr_id,
                pr.created_at,
                pr.status,
                pr.rule_id,
                pr.theme,
                pr.change_type,
                pr.summary,
                json.dumps(pr.proposed_patch),
                json.dumps(pr.supporting_deals),
                pr.evidence_count,
                pr.dismiss_reason,
                1 if pr.auto_accepted else 0,
                pr.applied_at,
                json.dumps(pr.revert_meta),
            ),
        )
        self.conn.commit()

    def delete_pr(self, pr_id: str) -> bool:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM playbook_prs WHERE pr_id = ?", (pr_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def _row_to_pr(self, r: sqlite3.Row) -> PlaybookPR:
        keys = set(r.keys())
        revert_raw = r["revert_meta_json"] if "revert_meta_json" in keys else "{}"
        return PlaybookPR(
            pr_id=r["pr_id"],
            created_at=r["created_at"],
            status=r["status"],
            rule_id=r["rule_id"],
            theme=r["theme"] if "theme" in keys else "",
            change_type=r["change_type"],
            summary=r["summary"],
            proposed_patch=json.loads(r["proposed_patch_json"]),
            supporting_deals=json.loads(r["supporting_deals_json"]),
            evidence_count=r["evidence_count"],
            dismiss_reason=r["dismiss_reason"],
            auto_accepted=bool(r["auto_accepted"]) if "auto_accepted" in keys else False,
            applied_at=r["applied_at"] if "applied_at" in keys else "",
            revert_meta=json.loads(revert_raw or "{}"),
        )

    def find_pending_pr(self, rule_id: str, change_type: str, theme: str) -> PlaybookPR | None:
        cur = self.conn.cursor()
        r = cur.execute(
            """
            SELECT * FROM playbook_prs
            WHERE status = 'pending' AND rule_id = ? AND change_type = ? AND theme = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (rule_id, change_type, theme),
        ).fetchone()
        return self._row_to_pr(r) if r else None

    def find_pending_prs_for_rule(
        self, rule_id: str, change_type: str | None = None
    ) -> list[PlaybookPR]:
        cur = self.conn.cursor()
        if change_type:
            rows = cur.execute(
                """
                SELECT * FROM playbook_prs
                WHERE status = 'pending' AND rule_id = ? AND change_type = ?
                ORDER BY evidence_count DESC, created_at DESC
                """,
                (rule_id, change_type),
            ).fetchall()
        else:
            rows = cur.execute(
                """
                SELECT * FROM playbook_prs
                WHERE status = 'pending' AND rule_id = ?
                ORDER BY evidence_count DESC, created_at DESC
                """,
                (rule_id,),
            ).fetchall()
        return [self._row_to_pr(r) for r in rows]

    def list_dismissed_prs(self, rule_id: str | None = None) -> list[PlaybookPR]:
        cur = self.conn.cursor()
        if rule_id:
            rows = cur.execute(
                """
                SELECT * FROM playbook_prs
                WHERE status = 'dismissed' AND rule_id = ?
                ORDER BY created_at DESC
                """,
                (rule_id,),
            ).fetchall()
        else:
            rows = cur.execute(
                "SELECT * FROM playbook_prs WHERE status = 'dismissed' ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_pr(r) for r in rows]

    def list_prs(self, status: str | None = None, rule_id: str | None = None) -> list[PlaybookPR]:
        cur = self.conn.cursor()
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if rule_id:
            clauses.append("rule_id = ?")
            params.append(rule_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = cur.execute(
            f"SELECT * FROM playbook_prs {where} ORDER BY evidence_count DESC, created_at DESC",
            tuple(params),
        ).fetchall()
        return [self._row_to_pr(r) for r in rows]

    def get_pr(self, pr_id: str) -> PlaybookPR | None:
        cur = self.conn.cursor()
        r = cur.execute("SELECT * FROM playbook_prs WHERE pr_id = ?", (pr_id,)).fetchone()
        if not r:
            return None
        return self._row_to_pr(r)

    def save_template(self, profile: TemplateProfile) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            INSERT OR REPLACE INTO templates (
                template_id, name, agreement_type, our_role, source_path, created_at, profile_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile.template_id,
                profile.name,
                profile.agreement_type,
                profile.our_role,
                profile.source_path,
                profile.created_at,
                profile.model_dump_json(),
            ),
        )
        self.conn.commit()

    def list_templates(self) -> list[TemplateProfile]:
        cur = self.conn.cursor()
        rows = cur.execute("SELECT profile_json FROM templates ORDER BY created_at DESC").fetchall()
        return [TemplateProfile.model_validate_json(r["profile_json"]) for r in rows]

    def get_template(self, template_id: str) -> TemplateProfile | None:
        cur = self.conn.cursor()
        r = cur.execute(
            "SELECT profile_json FROM templates WHERE template_id = ?",
            (template_id,),
        ).fetchone()
        return TemplateProfile.model_validate_json(r["profile_json"]) if r else None

    def delete_template(self, template_id: str) -> bool:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM templates WHERE template_id = ?", (template_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def upsert_drive_item(
        self,
        *,
        file_id: str,
        folder_role: str,
        name: str,
        relative_path: str = "",
        web_view_link: str = "",
        modified_time: str = "",
        md5_checksum: str = "",
        local_path: str = "",
        status: str = "synced",
        linked_id: str = "",
        meta: dict[str, Any] | None = None,
    ) -> None:
        cur = self.conn.cursor()
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        cur.execute(
            """
            INSERT OR REPLACE INTO drive_sync_items (
                file_id, folder_role, name, relative_path, web_view_link,
                modified_time, md5_checksum, local_path, status, linked_id,
                meta_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                folder_role,
                name,
                relative_path,
                web_view_link,
                modified_time,
                md5_checksum,
                local_path,
                status,
                linked_id,
                json.dumps(meta or {}),
                now,
            ),
        )
        self.conn.commit()

    def _row_to_drive_item(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "file_id": r["file_id"],
            "folder_role": r["folder_role"],
            "name": r["name"],
            "relative_path": r["relative_path"],
            "web_view_link": r["web_view_link"],
            "modified_time": r["modified_time"],
            "md5_checksum": r["md5_checksum"],
            "local_path": r["local_path"],
            "status": r["status"],
            "linked_id": r["linked_id"],
            "meta": json.loads(r["meta_json"] or "{}"),
            "updated_at": r["updated_at"],
        }

    def get_drive_item(self, file_id: str) -> dict[str, Any] | None:
        cur = self.conn.cursor()
        r = cur.execute(
            "SELECT * FROM drive_sync_items WHERE file_id = ?",
            (file_id,),
        ).fetchone()
        return self._row_to_drive_item(r) if r else None

    def list_drive_items(
        self,
        folder_role: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        cur = self.conn.cursor()
        clauses: list[str] = []
        params: list[Any] = []
        if folder_role is not None:
            clauses.append("folder_role = ?")
            params.append(folder_role)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = cur.execute(
            f"SELECT * FROM drive_sync_items {where} ORDER BY updated_at DESC",
            tuple(params),
        ).fetchall()
        return [self._row_to_drive_item(r) for r in rows]

    def mark_drive_item_deleted(self, file_id: str) -> None:
        cur = self.conn.cursor()
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        cur.execute(
            "UPDATE drive_sync_items SET status = 'deleted', updated_at = ? WHERE file_id = ?",
            (now, file_id),
        )
        self.conn.commit()

    def set_sync_meta(self, key: str, value: str) -> None:
        cur = self.conn.cursor()
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        cur.execute(
            "INSERT OR REPLACE INTO drive_sync_meta (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, now),
        )
        self.conn.commit()

    def get_sync_meta(self, key: str, default: str = "") -> str:
        cur = self.conn.cursor()
        r = cur.execute(
            "SELECT value FROM drive_sync_meta WHERE key = ?",
            (key,),
        ).fetchone()
        return str(r["value"]) if r else default

    def delete_sync_meta(self, key: str) -> bool:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM drive_sync_meta WHERE key = ?", (key,))
        self.conn.commit()
        return cur.rowcount > 0

    def save_company_profile(self, profile: CompanyProfile) -> None:
        cur = self.conn.cursor()
        now = profile.updated_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        stored = profile.model_copy(update={"updated_at": now})
        cur.execute(
            """
            INSERT OR REPLACE INTO company_profile (id, profile_json, updated_at)
            VALUES (1, ?, ?)
            """,
            (stored.model_dump_json(), now),
        )
        self.conn.commit()

    def get_company_profile(self) -> CompanyProfile | None:
        cur = self.conn.cursor()
        r = cur.execute("SELECT profile_json FROM company_profile WHERE id = 1").fetchone()
        return CompanyProfile.model_validate_json(r["profile_json"]) if r else None

    def save_onboarding_doc(self, doc: OnboardingDocument) -> None:
        cur = self.conn.cursor()
        now = doc.created_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        cur.execute(
            """
            INSERT OR REPLACE INTO onboarding_docs (
                doc_id, filename, doc_kind, local_path, deal_name,
                parsed_date, clause_count, tracked_changes, comment_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                doc.doc_id,
                doc.filename,
                doc.doc_kind,
                doc.local_path,
                doc.deal_name,
                doc.parsed_date,
                doc.clause_count,
                doc.tracked_changes,
                doc.comment_count,
                now,
            ),
        )
        self.conn.commit()

    def list_onboarding_docs(self) -> list[OnboardingDocument]:
        cur = self.conn.cursor()
        rows = cur.execute(
            "SELECT * FROM onboarding_docs ORDER BY parsed_date DESC, created_at DESC"
        ).fetchall()
        return [
            OnboardingDocument(
                doc_id=r["doc_id"],
                filename=r["filename"],
                doc_kind=r["doc_kind"],
                local_path=r["local_path"],
                deal_name=r["deal_name"],
                parsed_date=r["parsed_date"],
                clause_count=r["clause_count"],
                tracked_changes=r["tracked_changes"],
                comment_count=r["comment_count"] if "comment_count" in set(r.keys()) else 0,
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def get_onboarding_doc(self, doc_id: str) -> OnboardingDocument | None:
        cur = self.conn.cursor()
        r = cur.execute("SELECT * FROM onboarding_docs WHERE doc_id = ?", (doc_id,)).fetchone()
        if r is None:
            return None
        return OnboardingDocument(
            doc_id=r["doc_id"],
            filename=r["filename"],
            doc_kind=r["doc_kind"],
            local_path=r["local_path"],
            deal_name=r["deal_name"],
            parsed_date=r["parsed_date"],
            clause_count=r["clause_count"],
            tracked_changes=r["tracked_changes"],
            comment_count=r["comment_count"] if "comment_count" in set(r.keys()) else 0,
            created_at=r["created_at"],
        )

    def delete_onboarding_doc(self, doc_id: str) -> bool:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM onboarding_docs WHERE doc_id = ?", (doc_id,))
        self.conn.commit()
        return cur.rowcount > 0
