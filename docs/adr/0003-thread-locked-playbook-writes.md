# ADR-0003: Thread-locked Playbook writes

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0001](0001-sqlite-store-and-scaling-ceiling.md),
  [ADR-0002](0002-in-memory-review-jobs.md),
  [Architecture](../architecture.md)

## Context

The Living Playbook is a single YAML file that several flows mutate:
Playbook PR approve/dismiss/revert and auto-accept, review completion
feedback capture, template onboarding, and CLI playbook commands.
Concurrent mutations (two PR approvals racing an auto-accept, for
example) must not interleave half-written YAML or lose one another's
updates. This is distinct from rule `locked` state in the Playbook
engine, which protects individual rules from auto-accept; that is a
product rule, not a concurrency mechanism.

Two mechanisms already cooperate. `ApiContext.playbook_lock` (a
`threading.Lock` in `src/rulebook/api/context.py`) serializes Playbook
mutations inside the API process; the routers that mutate Playbook
state take it around the read-modify-write cycle. And `save_playbook`
in `src/rulebook/playbook/store.py` writes atomically: render to a
temporary file in the same directory, flush and fsync, then
`os.replace` over the target, so readers never see a partial file.

## Decision

Serialize Playbook mutations with a per-process `threading.Lock`
inside the API, and keep every Playbook write on the atomic
temp-file-plus-replace path in `save_playbook`. Keep one writer per
Playbook file: one API process (ADR-0001), with CLI mutations
performed while the API is not writing the same Playbook.

## Consequences

- Concurrent API requests cannot corrupt or lose each other's Playbook
  updates, and a crash mid-save leaves either the old or the new file,
  never a torn one.
- The lock is per-process only. It does not coordinate across
  processes or hosts: running the API and a mutating CLI command
  against the same Playbook at the same moment relies on the atomic
  replace to stay uncorrupted, but last-writer-wins can still drop a
  concurrent logical update. Operators keep one writer, as
  [Deployment](../deployment.md) states.
- A future multi-process or multi-host shape must replace this lock
  with a database-backed transaction or an explicit single-writer
  service; it cannot be widened by configuration. That is part of the
  ADR-0008 trigger.

## Alternatives considered

- File locking across processes (for example `flock` on the Playbook
  file): rejected for now because the shipped shapes are
  single-process; it would add platform and stale-lock handling for no
  current second writer. Revisit with ADR-0008.
- Moving Playbook state into SQLite transactions: rejected because the
  Playbook YAML is a deliberate, human-diffable source of truth that
  teams version and review as text.
- Lock-free read-modify-write with retry on change detection: more
  machinery than the traffic profile justifies; the lock is simple,
  observable, and tested through the router flows.

## Amendment (2026-12-14 final-review fixes)

The single-instance shape still holds, but a Drive-watch process and the
API process can now run together. `ApiContext.playbook_write()` therefore
takes the existing `threading.Lock` and also holds an adjacent
`<playbook>.yaml.lock` file with `flock` for the whole load -> modify ->
save -> index sequence (rule CRUD, template enrichment, onboarding,
profile updates, PR actions, and Drive sync). Rule mutations additionally
check a content-derived Playbook revision (`If-Match` / `revision`) and
return HTTP 409 for stale browser edits. The file lock coordinates
processes on one host; other hosts still need one writer.

## Revisit trigger

Revisit when a second long-lived writer process against one Playbook
becomes a supported shape, when lock contention is measured in a
pilot, or when ADR-0008 opens the multi-instance database decision.
