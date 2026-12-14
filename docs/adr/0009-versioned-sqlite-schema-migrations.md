# ADR-0009: Versioned SQLite schema migrations

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0001](0001-sqlite-store-and-scaling-ceiling.md),
  [ADR-0008](0008-database-future-and-postgres-trigger.md),
  [Architecture](../architecture.md), [Deployment](../deployment.md)

## Context

Until WC-44, `RulebookDB` in `src/rulebook/playbook/store.py` evolved its
schema ad hoc on every open: `CREATE TABLE IF NOT EXISTS` for the current
tables plus guarded `ALTER TABLE` additions for columns added after a
table first shipped. That opens any historical database file in a new
build, but nothing in the file records which schema it is at, so an
operator (or a future migration) cannot tell a current database from a
legacy one, and a non-additive future change would have no safe place to
land. ADR-0008 already decided when Postgres is worth opening and named
versioned SQLite migrations as the prerequisite investment either way.

## Decision

SQLite schemas are versioned, in `src/rulebook/playbook/store.py`:

- `SCHEMA_VERSION` is the current version (1 today). An append-only
  `_MIGRATIONS` registry maps each version to a migration function and a
  short description. The registry must stay contiguous from 1 to
  `SCHEMA_VERSION`; a mismatch fails the open loudly instead of guessing.
- A `schema_migrations` table (`version` primary key, `description`,
  `applied_at`) is the source of truth for which migrations a file has
  applied. Each migration also mirrors its version into
  `PRAGMA user_version` inside the same transaction, so external SQLite
  tooling can read the version without opening the application table.
- Every migration runs in its own explicit transaction. If a migration
  fails, its DDL and data changes roll back, no version row is recorded,
  and the database stays at the previous version for a fixed build to
  open again.
- Migration 1 is the baseline: it creates every current table (including
  the FTS5 index and its trigger) with `IF NOT EXISTS` and adds the
  historically later columns (`playbook_prs.theme`, `auto_accepted`,
  `applied_at`, `revert_meta_json`; `feedback_items.run_id`,
  `content_hash`; `precedents.clause_heading`, `source_file`, `summary`)
  only when missing, via `_add_column_if_missing`. It is idempotent, so
  the same function serves fresh files and legacy pre-versioning files.
  A file with no `schema_migrations` table is version 0 by definition.
- A database stamped newer than `SCHEMA_VERSION`, in either the table or
  the pragma, is rejected with a plain-English error before any migration
  runs. An older build must never open and rewrite a newer schema;
  upgrading Rulebook is the fix.
- Future migrations append a new function and version and ship with a
  test that builds an old-version fixture and migrates it. Applied
  migrations are never edited. Non-additive changes (renames, rebuilds)
  copy data inside the migration transaction before swapping tables.

## Consequences

- Opening a database in a newer build migrates it in place, so operators
  back up the SQLite file before upgrading (see
  [Deployment](../deployment.md)); the migration itself is transactional,
  but a backup remains the recovery path for anything else.
- The current version is inspectable three ways: the
  `RulebookDB.schema_version` property, the `schema_migrations` table,
  and `PRAGMA user_version`.
- A future Postgres port (ADR-0008 triggers) becomes a data move between
  named versions instead of schema archaeology: the column history is
  encoded as ordered, tested migrations.
- Downgrading the binary against a database migrated by a newer build
  now fails closed once a migration newer than the binary exists. That is
  deliberate: silently opening a newer schema was how additive drift
  stayed invisible.
- The migration test obligation is permanent: every future schema change
  needs an old-version fixture test in `tests/`, following the legacy
  fixture pattern in `tests/test_db_schema_migrations.py`.

## Alternatives considered

- `PRAGMA user_version` only: rejected because the item asked for a
  version table and an auditable record (which migrations ran, when)
  carries more than one integer; the pragma is kept as a mirror, not the
  source of truth.
- An external migration framework (for example Alembic): rejected as
  disproportionate for one stdlib-sqlite3 store with a single-digit
  version count; the registry here is about 40 lines and every migration
  is a plain function.
- Keeping the ad hoc guarded alters without version stamps: rejected
  because it cannot express a migration that is not a no-op on a current
  database (data backfills, rebuilds) and leaves no way to refuse a
  newer file.

## Revisit trigger

When any ADR-0008 Postgres trigger fires (multi-instance hosting,
measured single-instance contention, or an operation SQLite cannot
express safely), when a schema change needs tooling beyond ordered
per-version functions (for example branching schema histories), or when
the version count grows enough that the registry pattern itself hurts.
