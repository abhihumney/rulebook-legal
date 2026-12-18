# Changelog

All notable changes to Rulebook are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Version numbers follow the single source of truth in `pyproject.toml`
(`[project] version`, PEP 440), with derived forms explained in
`docs/RELEASING.md`. Pre-1.0, minor and patch numbers may both carry
breaking changes, so read the entries below rather than assuming
semantic-versioning stability.

Update the `Unreleased` section in the same pull request as any
user-visible change. On release, move those entries under the new
version heading with the release date. See `docs/RELEASING.md`.

## [Unreleased]

### Added

- Added a static `/legal/` legal and trust page with Privacy Notice, Terms of Use, Cookies and Analytics Notice, Security and Contact sections, plus a machine-readable `/.well-known/security.txt`. The page discloses cookieless Cloudflare Web Analytics/RUM, publishes only the verified `abhishek@getrulebook.com` contact, routes vulnerability reports to GitHub private vulnerability reporting or that email, and states India governing law with venue in Bengaluru, Karnataka. Footer Legal links and the mobile menu Legal links point to each anchor, the home page JSON-LD Organization `contactPoint` carries the verified email, and the sitemap includes `/legal/`.
- Python 3.14 is now a CI-verified runtime alongside 3.12 and 3.13: the
  Python matrix runs the full test suite and coverage floor on 3.14, and the
  package classifiers and compatibility page list it. The Docker image,
  Ruff, format, and mypy remain on Python 3.12.
- `DELETE /api/reviews/{run_id}` and a dashboard Delete review button with a
  confirmation dialog remove a review's uploaded contract, generated files,
  manifest, ready-doc copies, and feedback upload folder inside the uploads
  root, while learned Playbook updates stay.
- Added `scripts/check_links.py` and a weekly/manual `Link check` workflow
  for `README.md` and public docs. 404, 410, and connection errors fail;
  403, 429, and 5xx warn (bot protection or transient) unless `--strict` is
  passed; GitHub `user-attachments` and localhost URLs are skipped. The
  check is optional locally (`python3 scripts/check_links.py`) and is not a
  required PR status check.
- Landed the recovered getrulebook.com marketing site source (`website/`,
  Vite 8) and brand assets (`brand/`) in the main repository, plus a
  self-contained branded `website/public/404.html` and a path-filtered
  `Website` workflow that builds the site, checks the built nav
  `backdrop-filter`, and uploads `website/dist` as an artifact (no deploy).
- Added the tracked `site-edge/` Cloudflare Worker package and launch pipeline
  for getrulebook.com: Worker with a `www` 301 for every route, HSTS,
  `X-Frame-Options: DENY`, CSP Report-Only, branded 404 handling, byte-range
  media with a 1-day `must-revalidate` cache, hardened `/api/waitlist` (4 KB
  body cap, honeypot, `Retry-After: 60`, no raw IP logging), the D1 migration,
  `sync-dist.mjs`, the `_headers` sync check, the `Site CI` pull-request
  workflow, the `Site deploy` workflow with protected `production` environment
  setup docs, and updated website deployment docs.
- Added the getrulebook.com lawyer on-ramp in the Start section: an
  "Evaluating Rulebook for a legal team?" pilot block with secondary links
  (pilot protocol, verified `abhishek@getrulebook.com` email, sideload guide),
  and a pilot request form posting `{ email, company, website }` JSON to
  `/api/waitlist` (Cloudflare D1) with a consent checkbox linked to
  `/legal/#privacy`, an offscreen honeypot, a polite status region, a button
  disabled while submitting, and client states for 200 new/already registered,
  400, 429 and network errors. Added the 16-cue speaker-labelled demo transcript
  disclosure ("Read the demo transcript (1:45)", no `<track>`) linked from the
  video via `aria-describedby` and the play overlay, a fullscreen button with
  inline expand icon, prefixed and native video fallbacks, label toggle and
  `hidden` when unsupported, and a 10-term "Plain-English glossary" disclosure.

### Changed

- Updated the Privacy Notice on `/legal/` to describe the live pilot request
  form in present tense (work email and optional firm or company, purpose,
  consent lawful basis, Cloudflare D1, retention and deletion contact) and
  changed the page and footer `Last updated` date to 2026-12-19. Polished
  Method 03 copy ("Playbook PR (proposal)", "When the same edit is seen across
  three distinct deals, it auto-applies (with one-click undo). Locked rules
  never auto-apply."), added the governance line under the auto-apply chips
  ("Auto-applied patterns can be reverted with one-click undo; keep the
  Playbook on a machine your firm controls."), and made the OpenRouter flow
  note plainer.

- Added the hero disclaimer "Draft assistance, not legal advice. A qualified lawyer reviews every redline." at 13px in `--on-ink-soft`, linked Known limits to `/legal/#security` alongside the threat model, added a fourth footer Legal column at desktop (two columns at mobile) with the mobile menu Legal row, and increased `.footer-legal` to 14px, `.footer-bottom` to 12px and `.f-head` to 11px.
- Updated `docs/EVALUATION_RESULTS.md` to list all six agreements failing a benchmark gate with each failed gate name matching `charts/data/expanded-20msa-2026-12-12.json` (adding EveMeta and CoreWeave), added the NACR Harmful grade note (the counts-only dataset has no edit text or grader rationale), and added a "Counts used on this page" footnote with 8 invariant check kinds in code, 5 blocking kinds in block mode, 4 published benchmark gates, and the v0.3.0-beta.1 demo's "7 Blocking Invariants" overlay explained as historical.
- Aligned the getrulebook.com marketing site claims with the verified 2026-12-12 dataset and code: the hero CTA and Start heading say four commands, the hero spec says "$0.18 model cost / agreement", Method 02 and the deterministic gates bullet state eight invariant check kinds in code with five blocking kinds in block mode (default warn mode flags them on the manifest), the Proof section lists all six failing agreements and the single Harmful edit in NACR against four published benchmark gates, Local first describes in-app review deletion plus manual full purge, a Known limits disclosure covers accounts, encryption at rest, Drive sync, sideloading and simulated grading, Start links to the Word add-in sideload guide and manifest.xml, and the provider notes qualify Ollama's local or private-network requirement and say ZDR is requested from OpenRouter, not guaranteed by Rulebook. The video aria-label and docs home caption explain that the v0.3.0-beta.1 demo's "7 Blocking Invariants" overlay is historical and state the current counts.
- Rewrote `README.md` for legal readers: the demo video stays at the top,
  followed by a plain-English pitch, five outcome bullets, D3 editorial plates
  for the three-agreement Fortune 500 SEC benchmark and the paid-suite
  comparison, the expanded 20-agreement benchmark chart with its caption, a
  short legal and privacy section, one Docker quickstart with a link table,
  and a docs/community footer. Detailed provider, storage, deletion, and
  invariant-policy notes moved to `docs/providers-and-privacy.md`, container
  upgrade notes to `docs/deployment.md`, and the full paid legal-AI
  comparison table to `docs/EVALUATION.md`.
- Added two D3 README plates generated from tracked datasets in
  `charts/data/`: the Fortune 500 SEC benchmark (the three historical MSAs,
  with the numbers table kept under a collapsible table view) and
  `How it compares` (Rulebook vs paid legal-AI suites). `charts/build.mjs`
  now builds and checks all six SVG/PNG outputs, and
  `tests/test_readme_charts.py` guards the datasets, captions and assets.
- The Next.js app now sends `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: strict-origin-when-cross-origin`, and
  `Permissions-Policy: camera=(), microphone=(), geolocation=()` on every
  route. `X-Frame-Options` and a `Content-Security-Policy` `frame-ancestors`
  rule are deliberately not set yet because the Word taskpane is framed by
  Office hosts and needs a tested allowlist; HSTS belongs at the TLS
  terminator.
- Replaced the expanded 20-agreement benchmark chart with a deterministic
  offline D3 editorial plate generated from a tracked counts-only dataset in
  `charts/`, with `README.md` and `docs/EVALUATION_RESULTS.md` pointing at the
  new PNG and captions describing the edit-quality dot field and the
  per-agreement ledger. A `Charts` CI job runs `pnpm run check` to catch asset
  drift.
- Extended the Security scan workflow with a `Charts dependency audit` job
  that runs `pnpm audit` against `charts/pnpm-lock.yaml` and applies the same
  fail-on-critical policy through `scripts/security_audit.py`.
- Removed the non-functional GitHub Sponsors entry (`.github/FUNDING.yml`)
  and the pending-enrollment wording from the sustainability and FAQ pages
  until maintainer GitHub Sponsors enrollment completes; the docs now state
  that sponsorship is not enabled today.
- The withheld-edit warning in the dashboard and Word taskpane now separates
  the violation kind and detail with a plain hyphen.

- Website accessibility and polish: the model provider selector is now a
  toggle-button group with `aria-pressed` (all buttons stay in the tab order),
  the terminal install tabs use a complete tablist/tabpanel pattern with
  `aria-controls` and dynamic `aria-labelledby`, and the mobile menu button
  label switches between Menu and Close. The type floor raises micro-labels
  to at least 10px and content-bearing labels (hero specs 11.5px, chapter
  times, method chips, terminal footer and document metadata 11px) to 11px+,
  inactive method steps use 0.42 opacity (0.4 on mobile), and
  `website/scripts/check.mjs` runs in Site CI to guard the built nav blur,
  banned claim strings, required launch files, `_headers`/Worker header sync,
  ARIA contracts and the font floor.

### Fixed

- Fixed the marketing site nav backdrop-filter by authoring only the
  standard property so Vite/Lightning CSS emits both the prefixed and
  standard forms, raised the pinned nav background alpha fallbacks to 0.92
  (paper) and 0.88 (ink), shortened the chapter strip label to "Word add-in"
  with single-line labels at 1598, 1280, 1024 and 390 px, added
  `og:image:alt` and `twitter:image:alt`, and updated the Open Graph
  description to drop the numeric price claim.
- The Next.js web and Docker builds no longer fetch Google Fonts at build
  time: `web/src/app/layout.tsx` now loads tracked Latin-subset Inter (weights
  100 to 900) and Newsreader (weights 400, 500, and 600) WOFF2 assets from
  `web/src/app/fonts/` with `next/font/local`, preserving the existing
  `--font-sans` and `--font-serif` CSS variables and `display: "swap"`, and
  removing the known `next/font/google` loader flake in Docker builds. SIL
  OFL 1.1 license texts and provenance are tracked beside the assets, and a
  guard test keeps `web/` free of `next/font/google` and remote font
  references.
- `docs/PRIVACY_AND_SECURITY.md` now documents per-review deletion through
  `DELETE /api/reviews/{run_id}` and the dashboard Delete review button
  instead of the stale manual-purge wording, and keeps the full local-data
  purge steps (including SQLite `-wal`/`-shm` sidecars and
  `docker compose down -v`) as the manual path for everything else.
- Cross-site state-changing browser requests (`POST`, `PUT`, `PATCH`, `DELETE`)
  under `/api/` now return HTTP 403 when `Sec-Fetch-Site` is `cross-site` or
  the `Origin` is outside the allowed dashboard/Word origins and the API's own
  origin; `GET`, `HEAD`, `OPTIONS`, and non-browser clients that send neither
  header pass unchanged. `rulebook serve` also prints a yellow warning when
  binding to a non-loopback host without `RULEBOOK_API_KEY`.
- SQLite now opens in WAL mode with a 5 second `busy_timeout` so brief
  concurrent reads and writes wait instead of failing immediately; recent
  writes may remain in `rulebook.db-wal` until checkpointed.
- `GET /api/prs` is now read-only (legacy backlog consolidation runs once at
  server startup) and `GET /api/overview` no longer exposes the server
  filesystem path `playbook_path`. The Gemini provider sends its API key in
  the `x-goog-api-key` header instead of the URL query string, and the
  OpenRouter `HTTP-Referer` points at
  `https://github.com/abhihumney/rulebook-legal`.
- Client-facing API errors and background job failures now return plain-English
  messages with a stable error code (such as `llm_timeout`,
  `llm_provider_error`, `llm_not_configured`, `invalid_document`, or
  `review_failed`) instead of raw exception text, while server logs record
  `error_type` and `error_code` only. Missing provider keys fail fast with
  HTTP 400, including `POST /api/prs/consolidate` with `use_llm: true`.
- Finished in-memory API jobs are now evicted after 30 minutes or when the
  registry exceeds 200 entries (oldest terminal jobs first; running jobs are
  never removed), and the dashboard and onboarding pollers stop with a clear
  message when a job returns 404 instead of retrying forever.
- Malformed `.docx` uploads to `/api/reviews/estimate` and `/api/reviews/upload`
  and unreadable `.docx` or `.pdf` template uploads now return plain-English
  HTTP 400 errors instead of HTTP 500, and failed template uploads (parse
  failure or a stale `expected_revision` HTTP 409) remove the stored file.
- Failed review starts, failed sync reviews, and failed async review jobs now
  clean up their staged `runs/web_uploads/run_*` folder unless a saved manifest
  still references it, so failures no longer leave orphaned contract files.

## [0.3.0-beta.1] - 2026-12-16

Package version `0.3.0b1`, web version `0.3.0-beta.1`, Word manifest
version `0.3.0.1`. Tagged as `v0.3.0-beta.1`. Carries all work merged
to `main` since `v0.3.0-beta.0` (PR #91, PR #92, PR #93, and PR #94).

### Added

- Atheris OOXML fuzz target (`fuzz/fuzz_ooxml.py`) targeting untrusted XML
  and `.docx` parsing/sanitization (`parse_xml_bytes`, `parse_docx`,
  `sanitize_docx`), backed by deterministic CI fuzz smoke tests in
  `tests/test_fuzz_ooxml.py`.
- Deterministic invariant checks 6 and 7 (`breach_refund_stripped` and
  `redacted_span_replaced` in `redline_invariants.py`, also enforced in
  `RULEBOOK_INVARIANT_POLICY=block`) closing the two remaining 20-MSA
  defect classes: stripping prepaid-fee refunds on termination for the
  vendor's uncured material breach, and replacing redacted/blank spans
  (`[***]`, `[REDACTED]`, `____`) with invented concrete figures instead
  of preserving the marker or using a bracketed confirmation placeholder.

### Fixed

- Updated the cold-start baseline Playbook (`baseline.py`) and redline
  system prompts (extracted into `redline_constants.py` to keep
  `redline_agent.py` under the size limit) to preserve vendor-breach
  refund carve-outs and prohibit inventing figures over redacted spans.
  Updated `docs/EVALUATION_RESULTS.md` defect status accordingly.
- Tightened `redacted_span_replaced` in `redline_invariants.py` to require
  a newly invented concrete figure so structural deletions (such as
  striking Termination for Convenience) are not falsely blocked, and
  clarified in `baseline.py` and `redline_constants.py` that
  vendor-favorable non-refundable payment clauses without breach-refund
  carve-outs should be accepted rather than volunteered a refund carve-out.
- Eliminated the remaining 11 false-positive invariant alerts observed in
  the 7-MSA spot retest (`split_boundary_orphan` and
  `suspension_days_mismatch`): `_LIST_LABEL_RE` now recognizes right-paren
  and table-pipe enumeration items (`a)`, `b) | ...`, `iv) | ...`),
  `_PAGE_FURNITURE_RE` excludes `Folio ...` and `PAGEBREAK` markers from
  split-boundary detection, repeated verbatim page-furniture detection
  lowers its length threshold from 80 to 20 characters, and
  `suspension_days_mismatch` skips prior-notice periods preceding `notice`.
- Guarded `sanitize_docx` against `.docx` archives missing
  `word/document.xml`, raising a clear `ValueError` instead of `KeyError`.

## [0.3.0-beta.0] - 2026-12-16

Package version `0.3.0b0`, web version `0.3.0-beta.0`, Word manifest
version `0.3.0.0`. Tagged as `v0.3.0-beta.0`. Carries all work merged
to `main` since `v0.2.0-beta.1` (2026-12-11 to 2026-12-16).

### Security

- Disabled Uvicorn proxy-header trust in `rulebook serve` and stripped
  client-supplied forwarding headers in the Next.js API proxy, so a
  spoofed `X-Forwarded-For` cannot reset the in-process rate-limit bucket
  (verified through a real Uvicorn server).
- Serialized every Playbook load-modify-save-index path with the API lock
  plus a cross-process lock file, and added a Playbook revision/ETag check
  so stale browser edits get HTTP 409 instead of overwriting a newer file.
- Deleting an onboarding document or template now unlinks its stored file
  inside the uploads root (after a resolution containment check).
- `RULEBOOK_INVARIANT_POLICY=block` now retains the proposed target and
  replacement wording plus rationale in the dropped-edit audit record and
  shows a persistent dashboard and Word-taskpane warning.

### Removed

- Removed the in-app daily spend budget, reservation ledger, budget API
  and UI, `RULEBOOK_DRIVE_MAX_SPEND_USD` / `--max-spend-usd` guard, and
  the budget-only unknown-model pricing settings. There is no in-app
  spend cap; set a spend limit on your provider key. The request rate
  limits and the large-document edit budget remain.

### Added

- Expanded public-MSA evaluation (WC-63 in progress): 20 additional SEC
  EDGAR agreements (476,953 words) run on Meta `muse-ember-1.1` at max
  reasoning; counts-only results, per-document verdicts, recurring
  defect patterns, and fixes shipped during the run are published in
  `docs/EVALUATION_RESULTS.md` and summarized in the README. Grading is
  labelled simulated single-agent grading, not lawyer verdicts.
- Meta Model API provider (`RULEBOOK_PROVIDER=meta`): chat completions
  against `https://api.meta.ai/v1/chat/completions` with Bearer auth
  (`META_API_KEY`, also accepted as `MODEL_API_KEY`), top-level
  `reasoning_effort` passthrough (including `max`), and OpenAI-shaped
  usage accounting. Guarded by tests in `tests/test_llm_client.py`.
- Internationalization readiness assessment (WC-48, assess only): the new
  `docs/internationalization.md` page inventories the hardcoded UI
  strings under `web/src` per surface (19 non-test files, 9,667 lines;
  247 JSX text runs and 342 multi-word copy literals by the documented
  probe), records the English-only status (`lang="en"`, no i18n library,
  no message catalogs, Latin-only font subsets), and names `next-intl`
  as the later lightweight pick if localization becomes a goal. No i18n
  code is implemented. Guarded by `tests/test_i18n_readiness.py`.
- Sustainability statement (WC-47): `.github/FUNDING.yml` lists the
  maintainer's GitHub handle for voluntary GitHub Sponsors support
  (enrollment is a pending maintainer account action; sponsorship
  does not change the Apache-2.0 terms), and the new
  `docs/sustainability.md` page states what community support covers
  today, that no paid support contract, hosted service, SLA, or price
  is offered in this repository (packaging and pricing stay with the
  WC-54 maintainer decision), and the license "AS IS" no-warranty
  position. Guarded by `tests/test_sustainability.py`.
- Community cadence (WC-46): `MAINTAINERS.md` names the sole maintainer,
  review responsibilities per area, and how the team grows (handle row,
  `CODEOWNERS`, branch-protection revisit, announcement); monthly
  project updates are formalized in the Discussions Announcements
  category (after every release per `docs/RELEASING.md`, and monthly
  otherwise, template in `MAINTAINERS.md`), the `good first issue` queue
  is groomed monthly to stay small and $0, and contributors are
  recognized in a README Contributors section driven by the new
  `.all-contributorsrc` (bot optional). Guarded by
  `tests/test_community_cadence.py`.
- Coverage ratchet (WC-45): the CI total coverage floor rises from 80%
  to 85% on Python 3.12 and 3.13, and per-file floors join it through
  `scripts/check_coverage.py` against the JSON coverage report (CLI
  surface `cli.py` plus `commands/` at 85%, `review/benchmark.py` at
  80%, `llm/client.py` at 85%). The live LLM adapters are now covered
  by recorded provider-fixture tests (`tests/test_llm_client.py`, output
  replayed through an httpx mock transport at $0 with synthetic keys
  only): request shapes including the OpenRouter ZDR restriction,
  response parsing for all five providers, retry behavior, and usage
  and cost accounting. `llm/client.py` coverage rises from 69% (209 of
  303 statements) to 99% (301 of 303). Guarded by
  `tests/test_coverage_ratchet.py`.
- Versioned SQLite schema migrations (WC-44): `RulebookDB` now records
  the schema version in a `schema_migrations` table (mirrored to
  `PRAGMA user_version`) and applies ordered, transactional migrations
  on open. Migration 1 is an idempotent baseline, so fresh databases
  and legacy pre-versioning files (missing later columns or tables)
  migrate in place with rows preserved; a database stamped newer than
  the build supports is refused with a plain-English error. The
  mechanism and the append-only rules for future migrations are
  recorded in ADR-0009; the Postgres/multi-instance trigger from
  ADR-0008 is unchanged and no Postgres support is built. Guarded by
  `tests/test_db_schema_migrations.py`.
- Architecture decision records (WC-43): `docs/adr/` records the
  hard-to-reverse choices with context, consequences, alternatives,
  and revisit triggers: SQLite and its scaling ceiling (ADR-0001),
  in-memory review jobs (ADR-0002), thread-locked Playbook writes
  (ADR-0003), the bring-your-own-LLM provider abstraction (ADR-0004),
  the OpenRouter zero-retention default (ADR-0005), the privacy
  boundary around local contract corpora (ADR-0006), optional shared
  API key authentication (ADR-0007), and the database future with its
  Postgres trigger, decided ahead of WC-44 schema versioning
  (ADR-0008). The records are published in the docs site nav and
  guarded by `tests/test_adrs.py`.
- Signed releases and provenance (WC-41): the release workflow now
  requires an annotated, signed git tag on a tag push (`git tag -s`;
  an unsigned or lightweight tag fails before anything publishes),
  generates SLSA provenance with `actions/attest-build-provenance`
  for the wheel/sdist (bundle attached to the Release as
  `provenance.bundle.json`) and for both GHCR images (attestations
  pushed to the registry), signs both image digests keylessly with
  cosign, enables PEP 740 attestations on the PyPI and TestPyPI
  publish jobs, and attaches CycloneDX SBOMs to each Release (the
  shipped Python dependency set from `uv export`, plus Syft SBOMs
  for both container images). Manual dry runs generate the SBOMs
  and distribution provenance too; the tag gate, registry image
  provenance, and cosign steps first run on the next tagged
  release. Verification commands are in `docs/RELEASING.md`
  section 6, guarded by `tests/test_signed_releases.py`.
- OpenSSF Scorecard (WC-40): a weekly (plus push-to-`main` and
  branch-protection-change) Scorecard workflow
  (`.github/workflows/scorecard.yml`, `ossf/scorecard-action` pinned
  by SHA) publishes SARIF results to the code-scanning dashboard and
  to `api.scorecard.dev`, backing the badge at the top of the README.
  The run reuses this repo's existing SHA pins and is deliberately
  not a WC-10 required status check. First-run per-check findings
  are recorded in `docs/WORLD_CLASS_PLAN.md`; signed releases and
  provenance (WC-41) remain the lever for the Signed-Releases check.
- Hosted pilot deployment path (WC-53): Docker Compose passes the
  same server-side `RULEBOOK_API_KEY` value (WC-33) to the API and web
  services, and the Next.js `/api/*` server route handler (replacing
  the rewrite proxy, which could not add headers) injects it upstream
  for dashboard, Word taskpane, and download requests while stripping
  client-supplied credential headers, so a keyed pilot stack works
  without exposing the key to the browser. Unset stays the local
  no-key default on both services. The Compose healthcheck already
  polls the WC-34 `/healthz` endpoint and the WC-35 rate limits apply
  unchanged; a real domain, certificates, Partner Center enrollment,
  and the human Word inspection remain deployment-time maintainer
  actions under WC-31.
- Shadow-mode pilot protocol (WC-51): `docs/PILOT_PROTOCOL.md` defines
  deal selection (3 to 5 closed deals spanning customer and our
  paper, all kept outside the repo), drafts that are graded but never
  sent, the per-edit rubric (accept as-is, accept modified, reject,
  missed trap), invariant false-alarm tracking by kind, split-boundary
  readability spot checks, and pre-recorded decision thresholds (at
  least 70% acceptance, zero missed critical traps, zero unresolved
  invariant violations). `scripts/pilot_scorecard.py` validates and
  renders the counts-only scorecard against a strict allowlist schema
  (unknown fields rejected) at $0; the tracked synthetic example
  (`examples/pilot-scorecard.synthetic.json`) renders a passing
  scorecard and is not pilot evidence. Live pilot spend still needs
  the usual estimate and approval (historical anchor $0.10 to $0.85
  per agreement).
- Accessibility pass (WC-38): an axe-core Playwright spec
  (`web/e2e/accessibility.spec.ts`, WCAG 2.1 AA tags) audits the five
  web routes in the CI Web job (contrast fix for the muted text token,
  a `[hidden]` display guard for onboarding steps, a visible focus
  outline on the onboarding file-picker label, and an `h1` on the Word
  taskpane), with the measured target and its limits published in
  `docs/accessibility.md`.
- Web formatting gate (WC-36a): Prettier at print-width 100
  (`cd web && pnpm run format:check`, fix with `pnpm run format`) and
  `eslint-config-prettier` in the ESLint flat config. The CI Web job
  runs the format check after lint on every PR. The one-time reformat
  in this change is formatting only, with no behavior change.
- Frontend tests and browser smoke test (WC-37): Vitest unit tests for
  the pure web logic (`web/src/lib/wordDiff.ts`, the `wordBridge.ts`
  helpers, `format.ts`, and the `api.ts` client helpers) run as
  `cd web && pnpm run test`, and one Playwright Chromium smoke spec
  (`web/e2e/smoke.spec.ts`) renders the dashboard with the API mocked
  at the network layer (onboarding redirect on an empty database,
  synthetic-sample upload with a responding estimate endpoint, and
  playbook rule rendering), so CI stays $0 and LLM-free. Both run in
  the CI Web job; Office.js behavior stays unit-tested plus the
  human Word inspection gate.
- Web lint gate (WC-36): `cd web && pnpm run lint` now runs ESLint 9
  with the flat config in `web/eslint.config.mjs`
  (`next/core-web-vitals` plus `next/typescript`; `eslint-config-next`
  pinned to the locked Next version), replacing the deprecated
  `next lint`. The CI Web job runs the lint step on every PR. The
  Prettier formatting gate followed in WC-36a.
- Rate limiting on expensive API starts (WC-35): review starts
  (`/api/reviews/start` and `/api/reviews/upload`, one bucket) and
  onboarding starts that stage files (`/api/onboarding/start` and
  `/api/onboarding/complete`, one bucket) are limited in-process by
  sliding window per client address as seen by the API
  (`RULEBOOK_RATE_LIMIT_REVIEWS` default 60,
  `RULEBOOK_RATE_LIMIT_ONBOARDING` default 10, per
  `RULEBOOK_RATE_LIMIT_WINDOW_SECONDS` default 3600; 0 disables a
  category). Over-limit requests get HTTP 429 with a plain-English
  message (shown in the web UI error banner) and a `Retry-After`
  header. This burst guard is separate from the daily spend budget
  (HTTP 402 for reviews once exceeded); Drive watch keeps its own
  poll-interval, per-cycle file cap, and spend cap guards.
- Health endpoint and structured logging (WC-34): `GET /healthz`
  returns liveness only (`status` and `version`, no Playbook or
  database access), is exempt from the optional API key, and
  replaces `/api/overview` in the Compose healthcheck. The API,
  review batches, and Drive sync emit structured JSON logs
  (`RULEBOOK_LOG_LEVEL`, default `INFO`) with run/job/clause IDs and
  counts only, never contract text, payload content, real
  filenames, or secret values.
- Optional shared API key (WC-33): set `RULEBOOK_API_KEY` on the server
  and every `/api/*` request must present it as an `X-API-Key` or
  `Authorization: Bearer` header (HTTP 401 otherwise). Unset or blank
  disables the check, preserving the local default. One shared secret,
  not per-user authentication; dashboard, Word, and download
  presentation through the shipped web stack followed in WC-53.
- Compatibility matrix (WC-32b): a docs page stating, per Word surface
  (Word for the Web, Word for Mac, Windows Microsoft 365, Office
  2021/2024), browser, and runtime (Python 3.12/3.13, Node 22, pnpm
  11.24.0), what is CI-verified, what is only a documented path, and
  what is untested or not supported (LibreOffice, Google Docs taskpane,
  PDF redlining output).
- Architecture page (WC-32a): one Mermaid diagram mapping the user
  surfaces (web dashboard, Word taskpane, CLI, Drive watch) through
  the FastAPI and CLI core (parser, redline agent gates, LLM client,
  Playbook store and SQLite) to the outputs (Track Changes,
  sanitizer, Playbook PRs), plus an honest known-limits note
  (single-instance SQLite, in-memory job registry, thread-locked
  Playbook writes).
- Documentation site (WC-32): MkDocs Material pages under `docs/`
  (quickstart, concepts, CLI reference, HTTP API, Playbook schema,
  providers and privacy, Google Drive sync, Word add-in, deployment,
  troubleshooting, FAQ) built strict in `.github/workflows/docs.yml`
  and deployed to GitHub Pages from `main`. The internal tracker,
  handover, and historical plan are excluded from the published site.
  `[project.urls]` Documentation and the repo homepage point at
  https://abhihumney.github.io/rulebook-legal/.
- Production Word add-in path (WC-31): `word-addin/manifest.production.xml.template`
  plus `scripts/build_word_manifest.py`, which renders a hosted-origin
  manifest (version derived from `pyproject.toml`, add-in ID unchanged)
  while the checked-in localhost manifest stays the development path.
  `word-addin/README.md` gains the production build steps, Microsoft 365
  admin-center deployment steps, and the tracked AppSource/Microsoft
  Marketplace submission checklist (domain and Partner Center enrollment
  remain maintainer actions).

### Changed

- Improved fresh-clone `$0` offline demo, `pytest` extras, sample
  path-quoting, and SEC MockLLM smoke documentation in `README.md`
  (PR #68), and added `@flaviomartil` to `.all-contributorsrc` and
  the README Contributors table (PR #89).
- Relaxed `tests/test_i18n_readiness.py` so unrelated UI edits do not
  fail exact line/string count assertions while preserving the
  English-only boundary checks, and marked Roadmap Pillar 4 complete
  (PR #89).
- Updated dependencies via Dependabot: `pypdf` 7.3.1 (security limits),
  `fastapi` 0.167.0, `google-api-python-client` 2.204.1, `google-auth`
  2.63.5, `@playwright/test` 1.66.0, and GitHub Actions workflow pins.

## [0.2.0-beta.1] - 2026-12-11

Package version `0.2.0b1`, web version `0.2.0-beta.1`, Word manifest
version `0.2.0.1`. Tagged as `v0.2.0-beta.1`. This release carries the
work merged to `main` since the `v0.2.0-beta` tag (2026-12-10 to
2026-12-11), and is the first release published to PyPI as
`rulebook-legal` (WC-29).

### Added

- Community health files: `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`,
  `SECURITY.md`, issue templates, and a pull request template (WC-04
  to WC-07).
- Dependabot configuration for the `uv`, `npm` (pnpm), `docker`, and
  `github-actions` ecosystems (WC-08).
- CodeQL analysis for Python and JavaScript/TypeScript, and a
  dependency review workflow for pull requests (WC-14).
- A dependency security scan workflow: a Python audit of the frozen
  lockfile export and a `pnpm audit` of `web/`, failing on critical
  findings and warning on lower severities (WC-18).
- Expanded CI: a Python 3.12 and 3.13 matrix with an 80% total
  coverage floor, Ruff check and format check, mypy, web typecheck
  and build, and Docker builds for both images (WC-13, floor raised
  in WC-15).
- CLI integration tests covering every Typer command group at $0,
  and benchmark alignment tests (`tests/test_cli.py`,
  `tests/test_benchmark.py`) (WC-15).
- Upload caps: a configurable per-file limit (default 25 MB) and a
  per-request file count limit (default 50), enforced while streaming
  reads, with HTTP 413 responses (WC-16).
- Hardened OOXML parsing (entities never resolved, no network access,
  bounded tree depth) and zip limits checked from archive metadata
  before any entry is read: 100 MiB total uncompressed size and 1000
  entries by default (WC-17).
- Repository metadata, topics, Discussions, and a custom social
  preview image (WC-09).
- Automated release workflow (WC-21): a version tag push builds the
  wheel and sdist with `uv build`, attaches SHA-256 checksums, pushes
  both Docker images to GHCR, and creates the GitHub Release from the
  changelog section via `scripts/release_notes.py`; manual runs are
  dry runs that upload artifacts without publishing to GitHub or
  GHCR (the manual TestPyPI upload target was added under WC-29).
- Legal and privacy trust block near the top of the README (not legal
  advice, per-provider document destinations, local storage and
  deletion, no-auth localhost warning) linking to a new
  `docs/PRIVACY_AND_SECURITY.md` threat model (WC-23, ride-along WC-25).
- Reproducible SEC EDGAR benchmark script (`scripts/eval_sec_msas.py`):
  pins the three README exhibits by CIK, accession number, and URL,
  converts the exhibit HTML to `.docx`, defaults to the $0 MockLLM smoke
  path, gates live runs behind `--i-approve-spend`, asserts the four
  universal invariants, and writes JSON plus Markdown reports with
  `LLMUsage` costs (WC-26).
- Offline trap rubric (`tests/test_trap_rubric.py`, WC-27): six named
  synthetic MSA cases in `tests/conftest.py` (unlimited liability,
  asymmetric indemnity, merger assignment contradiction, SLA table
  mismatch, inverted super-cap, plus a favorable control) that run at
  $0 with MockLLM in CI and assert topic routing, dispositions, and
  invariant-gate violations.
- Pilot-readiness invariant gate (Phase 2.6): split-boundary detection
  no longer flags enumeration items or repeated page furniture, the
  SEC converter strips EDGAR page banners/footers, and remaining
  invariant violations (inverted super-caps and kin) are surfaced as a
  hard gate on the review manifest, the API, and a dashboard alert
  banner instead of Word-comment warnings only (WC-49, WC-50).
- PyPI publishing (WC-29): the distribution is `rulebook-legal` with a
  short PyPI long description (`PYPI_README.md`), and the release
  workflow publishes the wheel and sdist to PyPI (tag push) and
  TestPyPI (manual test upload) through trusted publishing with no
  stored credentials. Install with
  `pipx install rulebook-legal` (CLI-first; add `[web,drive]` extras
  for the web API and Drive sync).

### Changed

- `LICENSE` replaced with the verbatim Apache-2.0 text and a `NOTICE`
  file added, so GitHub detects the license as `Apache-2.0` (WC-01).
- Versions unified on `[project] version` in `pyproject.toml` as the
  single source of truth, with `scripts/check_versions.py` syncing
  and checking every derived static version in CI (WC-02).
- `[project.urls]` added to `pyproject.toml` (Homepage, Repository,
  Bug Tracker, Documentation) (WC-03).
- `main` branch protection: pull requests required, the five CI jobs
  required and up to date, squash-merge only, delete branch on merge,
  no force pushes or deletions (WC-10, applied after WC-13).
- Demo asset: the 7.5 MB in-repo `docs/demo.gif` was replaced by a
  compressed hosted MP4/WebM (release assets on `v0.2.0-beta`) linked
  from the README, with only a small poster frame kept in the repo;
  git history was not rewritten (WC-22).
- Internal docs truthfulness: `docs/HANDOVER.md` rewritten as a
  current-state doc on the public history (`bbb6b8c`, tag `v0.2.0-beta`)
  with no pre-public hashes, `docs/IMPLEMENTATION_PLAN.md` kept as a
  historical record under a pre-public-history banner, and the
  `AGENTS.md` read-first order aligned to those roles (WC-24).
- Container images pinned by digest and run as non-root users (API uid
  10001 with a writable `/data` volume, web as `node`), with a
  `web/.dockerignore` keeping host build artifacts out of the web image;
  existing root-created data volumes need a one-time `chown` on upgrade
  (WC-30).
- God files split with no behavior change (WC-42): the redline agent
  gates moved into `redline_*` modules beside a `review_document`
  facade, the API into `ApiContext`, shared helpers, and per-resource
  routers behind `create_app`, the CLI into per-group command modules
  behind the Typer assembly, and the Word taskpane into a
  `useWordTaskpane` hook, a `WordWorkbenchNode` component, and pure
  `wordWorkbench` helpers. Existing import paths keep working through
  the facades, total coverage rose to 86.29%, and no source file is
  now 1,500 lines or longer.

### Fixed

- Latent crash in the cross-section new-edits path: an undefined
  `is_standalone_banner` name, with a regression test (WC-11).
- Drive workflow-suffix filename handling rewritten to remove a
  regular-expression denial-of-service shape, validated against
  58,338 generated filename combinations (WC-14 triage).
- A `postcss` override in `web/pnpm-workspace.yaml` clearing four
  Dependabot alerts fixed in the patched release range, without a
  Next.js major upgrade (WC-14 triage).

### Security

- GitHub secret scanning, push protection, Dependabot alerts,
  Dependabot security updates, and private vulnerability reporting
  enabled (WC-05, WC-08).
- Lawyer-feedback endpoint hardened: run IDs containing path
  separators are rejected, and the resolved feedback directory must
  stay inside the uploads root (WC-16).

## [0.2.0-beta.0] - 2026-12-09

Package version `0.2.0b0`, web version `0.2.0-beta.0`, Word manifest
version `0.2.0.0`. Tagged as `v0.2.0-beta` (the existing tag omits the
trailing `.0`; see `docs/RELEASING.md`). This is the first public
tag. Its GitHub Release page is published under WC-21 (see the
Session Log in `docs/WORLD_CLASS_PLAN.md`).

### Added

- Microsoft Word add-in: `word-addin/manifest.xml`, the local HTTPS
  proxy on port 3443, the `/word` taskpane, and the Office.js bridge
  (`web/src/lib/wordBridge.ts`).
- Word-level track changes applied inside Word, with paragraph-scoped
  resolution for long text, monotonic range checks, and
  punctuation-spacing cleanup (`web/src/lib/wordDiff.ts`).
- Two-bucket review queue (Needs Lawyer Decision and Standard
  Playbook Cleanup), single-click table cards, a live progress and
  checklist flow, inline Edit and Apply, Apply All, and Ready for
  Customer stripping of internal notes.
- Workflow-native in-Word learning: a non-blocking capture prompt
  after inline edits, and Learn from Final Doc to diff a final
  document against an earlier review.
- Smart Playbook Updates: semantic similarity clustering of rule
  proposals, backlog consolidation, `Seen Nx` ranking, auto-accept at
  `Seen >= 3` across distinct deals (respecting locked rules), and
  one-click undo through surgical revert.
- Plain-English What Changed and Proposed Playbook Change cards, and
  clause-topic filters on the `/prs` page.
- Hybrid stage-capped reasoning with OpenRouter prompt caching and
  cached-token telemetry.
- Dockerfiles, a Docker Compose setup binding ports to `127.0.0.1`,
  an empty-database redirect to `/onboarding`, a synthetic sample
  MSA under `examples/`, and a refreshed `README.md`.

## Pre-GitHub-release history

The versions below were developed before the repository was public.
No GitHub Release pages, public tags, or release dates exist for
them. Entries were reconstructed retrospectively on 2026-12-11 from
`docs/IMPLEMENTATION_PLAN.md` (WC-20) and are marked as pre-public
history rather than presented as published releases. Commit hashes
from that period predate the public squashed history and are not
linked here.

## [0.1.4] (pre-GitHub-release history)

### Added

- FastAPI backend and `rulebook serve` CLI, with a $0 pre-flight cost
  and time estimator, a shared daily budget cap, and Playbook,
  Template, and Playbook-PR endpoints.
- Web UI: Deal Review Queue with drag-and-drop upload, quick
  deal-size pills, async progress tracking, risk summary, and
  precedent links.
- Visual Living Playbook editor and Playbook PR review inbox.
- Five-minute onboarding wizard, a parameterized 20-clause default
  SaaS playbook, and company-profile injection into review prompts.
- Cross-section contradiction pass, a whole-document partner
  pre-send audit, and first-class table-cell redlining.

## [0.1.3] (pre-GitHub-release history)

### Added

- Google Drive connector (OAuth and service account, plus a local
  backend) across six watched workflow folders: templates,
  precedents, inbox, for-legal-review, ready-to-send, and
  reviewed-by-legal.
- Incremental Drive sync.
- Unattended watch and sync guardrails: a per-cycle file cap and a
  daily spend budget cap persisted in SQLite.
- Clickable precedent citations in Word comments, pruned when a
  document is sanitized.

## [0.1.2] (pre-GitHub-release history)

### Added

- Template onboarding CLI and SQLite store, with 5-gram shingle
  fingerprints and categorized template clauses.
- Automatic fingerprinting that distinguishes Our Paper from
  Customer Paper even when track changes are off.
- Silent counterparty-edit detection, reviewing only modified or
  added clauses when track changes are off.
- Day-one cold-start seeding into a new playbook and baseline
  language (`standard_language`) on playbook rules.

## [0.1.1] (pre-GitHub-release history)

### Added

- Semantic clause triage beyond keyword matching, with
  whole-document semantic routing for unmatched paragraphs.
- First-class Our Paper workflow: a `paper_type` option
  (`auto`, `customer_paper`, `our_paper`), counterparty markup
  splicing in the redliner, and Our Paper alignment and recall in
  the benchmark.
- Deduplicated and clustered Playbook PRs grouped by rule and theme,
  with theme persistence in SQLite and evidence-count aggregation.
- Token and cost telemetry (`LLMUsage`) across all providers,
  including the mock client.
- An optional separate triage model (`RULEBOOK_TRIAGE_MODEL`).

## [0.1.0] (pre-GitHub-release history)

Covers the core engine milestone and the real-corpus validation
milestone, which the implementation plan records under the same
version.

### Added

- Apache-2.0 repository scaffold, `.gitignore`, `.env.example`, and
  `uv`-managed Python 3.12 packaging.
- Typed Pydantic v2 schema for playbooks, deals, and review results.
- Native OOXML `.docx` parser preserving tracked insertions and
  deletions, numbering, tables, formatting, and comments.
- Surgical OOXML track-changes writer with automatic comments and
  relationship wiring, and a one-click sanitizer that strips
  internal notes.
- Corpus scanner grouping Customer Paper and Our Paper documents
  into chronological deal triplets, a trajectory miner, a Living
  Playbook YAML store, and a SQLite FTS5 precedent index.
- Playbook PR engine with locked-rule protection.
- Provider-agnostic BYO-LLM client: OpenRouter (with Zero Data
  Retention), Anthropic, OpenAI, Gemini, Ollama, and a mock client
  for offline tests.
- Contract dependency graph covering party roles, defined terms,
  and cross-references.
- Four-gate surgical redline agent, closed-loop feedback analyzer,
  and the Typer CLI (`inspect-corpus`, `mine`, `graph`, `review`,
  `sanitize`, `benchmark`, `feedback`, `pr`).
- An anonymized synthetic example playbook and an offline pytest
  suite.
- Real-corpus validation: automatic detection of internal authors
  across a multi-deal corpus, playbook mining from training deals,
  and topic- and rule-batched document evaluation.
- A benchmark command reporting topic recall on held-out
  Customer Paper deals.
- Unified comment UX: one comment bubble per edit, internal
  auto-notes stripped before sending, plain-English rationale and
  past-deal notes, and bogus section-number filtering.
- A `--max-clauses` fast spot-check mode, and Word inspection of
  generated and sanitized `.docx` output.
- Initial GitHub Actions CI.
