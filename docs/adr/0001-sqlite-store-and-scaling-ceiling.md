# ADR-0001: SQLite store and its scaling ceiling

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0002](0002-in-memory-review-jobs.md),
  [ADR-0008](0008-database-future-and-postgres-trigger.md),
  [ADR-0009](0009-versioned-sqlite-schema-migrations.md),
  [Architecture](../architecture.md), [Deployment](../deployment.md)

## Context

Rulebook persists precedents, review manifests, lawyer feedback,
Playbook PRs, templates, Drive sync state, the company profile, and
onboarding documents. It runs today as a local-first, single-instance
tool: one operator machine or one Docker volume is the whole
deployment, and the CLI and the API open the same database file.

`RulebookDB` in `src/rulebook/playbook/store.py` owns the schema: plain
tables (`precedents`, `review_runs`, `feedback_items`, `playbook_prs`,
`templates`, `drive_sync_items`, `drive_sync_meta`, `company_profile`,
`onboarding_docs`) plus an FTS5 full-text index over precedent quotes.
The store is sqlite3 from the standard library. Schema evolution was
additive (`CREATE TABLE IF NOT EXISTS` plus guarded `ALTER TABLE`
column additions in `_init_schema`) until WC-44 added a version table
and ordered migrations, recorded in
[ADR-0009](0009-versioned-sqlite-schema-migrations.md); the baseline
migration reuses that additive shape, so legacy files migrate in place.

## Decision

SQLite, in one local file (default `runs/rulebook.db`, Docker
`/data/rulebook.db`), is the system of record. The Playbook YAML file
stays the human-diffable source for rules; SQLite holds the operational
state around it.

The accepted scaling ceiling of this choice is one API process (or one
CLI user) per database file. There is no multi-instance write sharing,
no network database, and no hosted database in this shape.

## Consequences

- Deployment stays trivial: no database server to provision, back up,
  or secure separately. Backup and deletion are file operations on the
  database file (see [Deployment](../deployment.md) operations
  checklist, including sidecar files if they exist).
- The same file is also the sensitivity boundary: anyone who can read
  it can read precedent quotes, manifests, and feedback text. Disk and
  volume encryption remain the operator's job (ADR-0006).
- Concurrent writers are bounded by the process-local mechanisms in
  ADR-0002 and ADR-0003, not by the database. A second API replica
  against the same file is not a supported shape.
- Schema changes follow the versioned migration registry (ADR-0009,
  WC-44): an old database file keeps opening in a new build because its
  migrations run on open, and a file stamped newer than the build is
  refused rather than rewritten.

## Alternatives considered

- A client-server database (Postgres) from the start: rejected for now
  because it would make the local and Docker quickstarts heavier for a
  single-instance tool, with no multi-instance requirement yet. The
  trigger to reopen this is recorded in ADR-0008.
- JSON or YAML files for operational state: rejected because precedent
  search needs indexed queries (FTS5) and feedback/PR state needs
  transactional updates; flat files would push that logic into every
  caller.

## Revisit trigger

Revisit when a deployment needs more than one API process or writer
per database, when SQLite write contention shows up in practice, or
when WC-44 (schema versioning and the Postgres trigger decision)
opens the database-future item. See ADR-0008.
