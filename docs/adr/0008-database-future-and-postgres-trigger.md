# ADR-0008: Database future and the Postgres trigger

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0001](0001-sqlite-store-and-scaling-ceiling.md),
  [ADR-0002](0002-in-memory-review-jobs.md),
  [ADR-0003](0003-thread-locked-playbook-writes.md),
  [ADR-0009](0009-versioned-sqlite-schema-migrations.md),
  [Deployment](../deployment.md)

## Context

ADR-0001 chose SQLite with a one-process-per-database ceiling, and
ADR-0002 and ADR-0003 record the two in-process mechanisms (memory
job registry, thread-locked Playbook writes) that only hold inside
that ceiling. WC-44 asks for two things now: schema versioning on the
SQLite store (a version table, migration functions, and tests that
migrate an old-version fixture), and a decided, documented trigger
for Postgres without building it prematurely. As of this record the
schema versioning half was WC-44 implementation work, still pending;
this ADR decides the trigger side. WC-44 has since landed (see
[ADR-0009](0009-versioned-sqlite-schema-migrations.md)); this ADR's
trigger decision is unchanged.

## Decision

Stay on SQLite as the only supported store now, and open the Postgres
decision only when a named trigger fires. The triggers are:

1. A deployment needs more than one API process or writer against one
   deployment (multi-instance hosting), which breaks the ADR-0002 job
   registry and the ADR-0003 per-process lock together, not just the
   file format.
2. Sustained concurrent write load on one instance makes SQLite
   contention or the Playbook lock measurable in a pilot, rather than
   a theoretical concern.
3. An operation the product needs cannot be expressed safely on a
   single SQLite file (for example transactional coordination across
   the job registry, Playbook writes, and feedback capture).

Until a trigger fires, multi-instance hosting is documented as out of
shape ([Deployment](../deployment.md)), and effort goes to WC-44
schema versioning on SQLite, which any future migration needs anyway.

## Consequences

- No Postgres dependency, provisioning step, or second deployment
  shape enters the quickstart or CI until a trigger fires; the
  local-first and Docker shapes stay one file and one volume.
- The ceiling is explicit to evaluators: single-instance today,
  honestly stated in [Architecture](../architecture.md) known limits,
  instead of an implied horizontal story the code cannot back.
- When a trigger fires, the migration decision must cover the whole
  single-instance cluster at once: store (this record), job registry
  (ADR-0002), Playbook write serialization (ADR-0003), and hardening
  the WC-35 rate-limit identity and WC-33 auth shape for multiple
  processes. Picking only the database would strand the other three.
- WC-44 schema versioning is the prerequisite investment: versioned,
  tested migrations on SQLite make a later Postgres port a data move
  instead of a schema archaeology project.

## Alternatives considered

- Adopting Postgres now for headroom: rejected because it taxes every
  local and pilot deployment today for a multi-instance requirement
  nobody has yet, and it would still leave ADR-0002 and ADR-0003 to
  redesign.
- A hosted SQLite-compatible service (for example a managed embedded
  store): deferred with the same trigger; it changes operations and
  data-residency answers (ADR-0006) without removing the
  single-writer ceiling that matters.
- Staying on SQLite forever: rejected as a decision. The ceiling is
  accepted, named, and tied to observable triggers, which is a
  decision; an unconditional forever claim would not be.

## Revisit trigger

Any one of the three triggers above, or the WC-44 implementation
landing schema versioning and proposing the following step. The
migration itself is decided by a new ADR superseding this one's
trigger section, with ADR-0001, ADR-0002, and ADR-0003 revisited in
the same change.
