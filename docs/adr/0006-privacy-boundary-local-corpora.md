# ADR-0006: Privacy boundary around local contract corpora

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0001](0001-sqlite-store-and-scaling-ceiling.md),
  [ADR-0005](0005-openrouter-zdr-default.md),
  [Privacy and security](../PRIVACY_AND_SECURITY.md)

## Context

Rulebook's input is confidential contract text: customer drafts,
lawyer redlines, precedent corpora, and Drive folders of live deals.
The repository is public, the tool is local-first, and the summary
documents users paste into issues are exactly where real names and
contract text would leak first. `AGENTS.md` section 2 already states
the contributor-facing boundary; this record states it as an
architecture constraint so future features are designed inside it.

The mechanisms in force: `.env`, `runs/`, `data/`, `private/`,
databases, and token files are gitignored and never staged; `tests/`
and `examples/` use anonymized synthetic fixtures only; confidential
test agreements live outside the repo; structured logs carry run/job
IDs and counts, never payloads or contract text (WC-34); uploads are
capped and parsed defensively (WC-16, WC-17); and document text leaves
the machine only to the operator-configured LLM provider or, when
enabled, the operator's Drive (ADR-0004, ADR-0005).

## Decision

Real contract corpora, customer and counterparty names, deal
filenames, lawyer names, and provider keys never enter tracked repo
files, test fixtures, documentation, logs, or telemetry. Local data
(SQLite file, Playbook YAML, uploads folder, Drive token and cache)
stays on the operator's machine or volume, unencrypted by Rulebook
itself, and is protected by the operator's disk, volume, and access
controls. Features that need document-derived data for tests,
benchmarks, or pilots use synthetic documents or counts-only records
that validate against an allowlist (the WC-51 scorecard shape) rather
than carrying text.

## Consequences

- Public issues, PRs, fixtures, and docs can be audited by anyone, and
  the privacy/secrets grep over a diff is a release gate, not a hope.
- Rulebook offers no encryption at rest and no in-app purge today:
  deletion is stopping the stack and deleting the local paths (or
  `docker compose down -v`), stated in the README trust block and
  [Providers and privacy](../providers-and-privacy.md).
- The machine and account running Rulebook are inside the trust
  boundary; the threat model in
  [Privacy and security](../PRIVACY_AND_SECURITY.md) owns the full
  control list and the open gaps (shared-key auth limits, provider
  retention outside Rulebook's control, manual deletion).
- New surfaces (telemetry, support bundles, pilot reporting) must
  prove they fit this boundary before they ship; a feature that needs
  real text in the repo is redesigned, not excepted.

## Alternatives considered

- Committed redacted real-world fixtures: rejected because redaction
  of contracts is error-prone and irreversible once published, while
  synthetic trap cases (WC-27) and the SEC script (WC-26) cover the
  regression value without the exposure.
- Encrypting local stores by default: deferred, not rejected forever.
  Key management for a local-first tool is a product decision of its
  own (where keys live, recovery when lost); it is tracked as a gap in
  the threat model rather than half-built here.
- Server-side processing by default: rejected outright; local-first is
  the product premise an evaluator is buying (ADR-0004).

## Revisit trigger

Revisit when encryption at rest becomes a pilot requirement, when a
new surface proposes carrying document-derived data, or when the
threat model gains or closes a gap that changes this boundary. Any
change is a new ADR superseding this one, with the threat model and
`AGENTS.md` updated in the same PR.
