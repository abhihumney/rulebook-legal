# Architecture decision records

This section records the hard-to-reverse architecture decisions behind
Rulebook, in the form the maintainers will need when they revisit them:
what was decided, why, what it costs, and what evidence would change it.
Day-to-day status and dated verification for the open source readiness
work live in
[`docs/WORLD_CLASS_PLAN.md`](https://github.com/getrulebook/rulebook-legal/blob/main/docs/WORLD_CLASS_PLAN.md);
these records are the durable summary that plan points at.

## How to read and add records

- Records are numbered `ADR-0001`, `ADR-0002`, and so on, in the order
  the decisions were recorded here (not necessarily the order the code
  first shipped). Numbers are never reused.
- Each record carries a status (`Accepted`, `Superseded by ADR-####`, or
  `Proposed`), the recording date, and the same sections: Context,
  Decision, Consequences, Alternatives considered, and Revisit trigger.
- A decision is changed by adding a new ADR that supersedes the old one,
  not by editing the old record's Decision section. Status lines and
  links may be updated to point at the superseding record.
- Reversible tooling choices (lint, format, and test-runner setups) are
  recorded in the World Class Plan decision log rather than as ADRs,
  unless a choice becomes hard to reverse.

## Index

| Record | Decision | Status |
| :--- | :--- | :--- |
| [ADR-0001](0001-sqlite-store-and-scaling-ceiling.md) | SQLite is the store; one file, one instance, with a named ceiling | Accepted |
| [ADR-0002](0002-in-memory-review-jobs.md) | Review job progress lives in memory in the API process | Accepted |
| [ADR-0003](0003-thread-locked-playbook-writes.md) | Playbook writes are serialized by a thread lock plus a cross-process lock file and atomic file replace | Accepted |
| [ADR-0004](0004-byo-llm-provider-abstraction.md) | One LLM protocol over bring-your-own-key providers and a mock client | Accepted |
| [ADR-0005](0005-openrouter-zdr-default.md) | OpenRouter requests ask for zero data retention by default | Accepted |
| [ADR-0006](0006-privacy-boundary-local-corpora.md) | Real contract corpora never enter this repo; local data stays local | Accepted |
| [ADR-0007](0007-shared-api-key-authentication.md) | Optional single shared API key first; SSO and OIDC later | Accepted |
| [ADR-0008](0008-database-future-and-postgres-trigger.md) | Stay on SQLite now; named triggers open the Postgres decision (WC-44) | Accepted |
| [ADR-0009](0009-versioned-sqlite-schema-migrations.md) | Schema changes are ordered, transactional migrations recorded in a version table | Accepted |

## Related records

- The single-instance limits these records describe are drawn in
  [Architecture](../architecture.md) and sized for operators in
  [Deployment](../deployment.md).
- The privacy boundary in ADR-0006 is the architecture-level version of
  the threat model in [Privacy and security](../PRIVACY_AND_SECURITY.md)
  and the contributor rules in `CONTRIBUTING.md` at the repo root.
- Tooling and release decisions taken since the audit (for example the
  MkDocs docs site, mypy, signed releases, and the WC-53 web proxy
  shape) are recorded with rationale in the decision log of
  [`docs/WORLD_CLASS_PLAN.md`](https://github.com/getrulebook/rulebook-legal/blob/main/docs/WORLD_CLASS_PLAN.md),
  and each plan item links the record it produced.
