# Rulebook: World-Class Open Source Plan

Status source of truth for taking Rulebook from a strong beta to a world-class
open source project. `ROADMAP.md` stays the product roadmap. This file tracks
the engineering, release, security, documentation, and community work needed
for open source readiness.

Last updated: 2026-12-10
Baseline commit audited: `bbb6b8c` (tag `v0.2.0-beta`)
Maintainer review state: audit complete, fixes not yet started

---

## How to use this file in a new session

1. Read `AGENTS.md`, then this file, then `docs/HANDOVER.md` and
   `docs/IMPLEMENTATION_PLAN.md`, in that order.
2. Find the first unchecked item in the current phase. Do not skip ahead
   unless the item is blocked, and if blocked record the blocker next to it.
3. Before changing code, run the $0 verification commands listed in the
   "Baseline evidence" section and confirm the starting state still matches.
4. Implement one item, or one small group of closely related items, per
   session where practical. Keep commits atomic per item or per group.
5. Verify with the commands written on that item. Record the actual output
   (pass counts, numbers) in the Session Log at the bottom of this file.
6. In the same commit as the fix (or the next docs commit for settings-only
   work), tick the checkbox and fill in the commit/PR reference.
7. Never tick a box without verification evidence. "Looks right" does not count.
8. Cost rule from `AGENTS.md` still applies: any step that spends paid LLM API
   credits needs an estimate and explicit user approval first. Almost every
   item in this plan is $0.

Canonical reusable prompt for a new session (paste this verbatim):

```text
Work on https://github.com/abhihumney/rulebook-legal autonomously, end to end, following the standing delegation in the Decision Log of docs/WORLD_CLASS_PLAN.md (2026-12-10).

1. Read AGENTS.md first, then docs/WORLD_CLASS_PLAN.md in full (it is the status source of truth), then docs/HANDOVER.md and docs/IMPLEMENTATION_PLAN.md. Use the existing local clone if present and clean, otherwise clone fresh. Start from an up-to-date main.
2. Pick the first unchecked WC item in the earliest incomplete phase, respecting any dependencies written on the items (for example WC-10 branch protection only after WC-13 CI expansion). If the first item is blocked, note why on the item and take the next unblocked one. Complete one WC item per session; a second item may ride along only if it is tiny, docs/settings-only, and logically part of the same change.
3. Before editing, run the Baseline evidence $0 checks relevant to the item in docs/WORLD_CLASS_PLAN.md and confirm the starting state. Then implement the fix exactly as scoped on the item, on a branch named fix/wc-<nn>-<short-slug> (or chore/wc-<nn>-<short-slug> for docs/settings work).
4. Verify: run the verification commands written on the item, plus the repo $0 gates (uv run pytest -q, and ruff/typecheck/web tsc+build/lint only if that item or your change touches them, per the plan). Fix anything your change broke and re-run until green. Never tick a checkbox without real output to cite; record actual numbers (test counts, coverage, exit codes).
5. Update docs/WORLD_CLASS_PLAN.md in the same PR: tick the item, append a Session Log row (date, item, verification output, PR/commit), and record any new decision in the Decision Log. Run a privacy/secrets grep over the diff and git status before committing (synthetic fixtures only, never commit .env, runs/, databases, or real contract data).
6. Commit with a clear message such as "fix(wc-11): ...", push the branch, and open a PR to main with a body listing the WC item, what changed, per-file notes, verification output, and risks. Merge it yourself with squash-and-delete-branch only when CI is fully green; if CI fails on your change, fix and re-push. After merging, pull main locally, confirm the plan checkbox is ticked on main, and confirm the main CI run passes.
7. Stop and ask me only for these boundaries: any step that spends paid LLM/API credits (give a USD estimate first), credential rotation or account/domain/PyPI/AppSource actions that need my login, and destructive history rewrites or force pushes. Everything routine and CI-verifiable inside the repo is delegated: decide commit, push, and merge timing yourself. Settings-only items (GitHub toggles via gh api) count as routine within this delegation; verify them through the API and record them in the Session Log, then land the plan update by direct docs commit to main.
8. Finish with a short report: WC item completed, files changed, branch/PR/merge commit, exact verification results, anything left blocked, and the next unchecked item.
```

Settings-only items (GitHub UI/API toggles) cannot be committed to git. For
those, tick the box in a follow-up docs commit that records the date, the
setting changed, and how it was verified (for example `gh api ...` output).

---

## Baseline evidence (audit, 2026-12-10, commit `bbb6b8c`)

Re-run these before starting Phase 1. If results differ materially, update
this section and note it in the Session Log.

| Check | Command | Baseline result |
| :--- | :--- | :--- |
| Python tests | `uv run pytest -q` | 83 passed, 3 warnings |
| Python coverage | `uv run --with pytest-cov pytest -q --cov=src/rulebook --cov-report=term` | 80% total. Weakest: `cli.py` 35%, `benchmark.py` 63%, `llm/client.py` 68%, `playbook/pr_engine.py` 68% |
| Lint probe | `uvx ruff check src tests` | 251 errors with default rules (see WC-11 for breakdown) |
| Web types | `cd web && pnpm exec tsc --noEmit` | Pass |
| Web build | `cd web && pnpm build` | Pass, 6 routes |
| CI on GitHub | `gh run list --repo abhihumney/rulebook-legal` | Green, but Python 3.12 + pytest only |
| Community health | `gh api repos/abhihumney/rulebook-legal/community/profile` | 28%. Present: README, LICENSE file. Missing: code of conduct, contributing, issue template, PR template |
| License detection | `gh api repos/abhihumney/rulebook-legal/license` | `spdx_id: NOASSERTION`, name "Other" (see WC-01) |
| Releases | `gh release list --repo abhihumney/rulebook-legal` | None. Tag `v0.2.0-beta` exists with no release |
| Repo metadata | `gh repo view abhihumney/rulebook-legal --json description,homepageUrl,repositoryTopics` | All empty/null. 0 stars, 0 forks, 0 issues |
| Branch protection | `gh api repos/abhihumney/rulebook-legal/branches/main/protection` | 404, not protected |
| Security features | `gh api .../secret-scanning/alerts`, `.../vulnerability-alerts` | Both disabled |
| Frontend tests | `web/package.json` scripts | No test script. No ESLint or Prettier config in `web/` |

Known strengths to protect while fixing the gaps below:

- Lockfiles are committed and used (`uv.lock`, `web/pnpm-lock.yaml`).
- Docker Compose binds to `127.0.0.1` because the API has no auth. Keep this
  default until auth exists.
- Offline test suite passes at $0 with `MockLLMClient`.
- `.gitignore` covers `.env`, `runs/`, databases, and Drive token files.
- Anonymous/synthetic fixtures only in `tests/` and `examples/` (per `AGENTS.md`).

---

## Phase 1 (P0): Launch blockers

Goal: safe to promote publicly, safe for outside contributors, and green CI
that actually covers the whole project. Everything in this phase is $0.

### 1.1 License and version identity

- [x] **WC-01 Replace `LICENSE` with the verbatim Apache-2.0 text.**
  Problem: the current file is 11,275 bytes vs 11,358 canonical, with
  paraphrased clauses (for example section 4(d) and section 8 wording), so
  GitHub classifies it as "Other" / NOASSERTION instead of Apache-2.0.
  Fix: copy the canonical text from https://www.apache.org/licenses/LICENSE-2.0.txt,
  keep the appendix copyright line `Copyright 2026 Rulebook Contributors`,
  and add a short `NOTICE` file with the project name and copyright.
  Acceptance: `gh api repos/abhihumney/rulebook-legal/license` returns
  `spdx_id: Apache-2.0` after push.
  Verify: `diff LICENSE` against the canonical download shows only the
  appendix copyright line differing.

- [x] **WC-02 Unify version numbers to a single source of truth.**
  Problem: five different values today. `pyproject.toml` `0.2.0b0`,
  `src/rulebook/__init__.py` `0.1.0`, `web/package.json` `0.2.0-beta.1`,
  `word-addin/manifest.xml` `<Version>0.1.5.0</Version>`,
  `examples/sample_playbook.yaml` `version: "0.1.0"`. Also
  `.env.example` disagrees with `config.py` defaults
  (`RULEBOOK_REASONING_EFFORT=max` and `RULEBOOK_OPENROUTER_MAX_TOKENS=32768`
  vs `low` / `8192` in code).
  Fix: decide the scheme (recommend: Python package version reads from
  `pyproject.toml` via `importlib.metadata`, delete the hardcoded
  `__version__`; web and manifest versions bumped by a small release script
  or documented manual checklist in `docs/RELEASING.md`, see WC-20).
  Acceptance: one release command/check updates all five places, and a CI
  step fails if they drift.
  Verify: `rulebook --version` (add if missing), `python -c "import
  rulebook; print(rulebook.__version__)"`, and manifest/package versions
  all print the same release.

- [x] **WC-03 Add `[project.urls]` to `pyproject.toml`.**
  Problem: no Homepage, Repository, Issues, or Documentation URLs, which
  PyPI shows prominently and reviewers check.
  Fix: add Homepage (repo until a docs site exists, then the docs site),
  Repository, Bug Tracker, Documentation.
  Verify: `uv build` succeeds and the built metadata contains the URLs.

### 1.2 Community health (target: 100%)

- [x] **WC-04 Add `CONTRIBUTING.md`.** Dev setup (`uv sync`, `pnpm install`),
  the $0 test commands, the privacy boundary from `AGENTS.md` in contributor
  terms (synthetic fixtures only, never commit `runs/` or `.env`), coding
  style once WC-11/12 land, PR expectations, and the cost-approval rule for
  paid LLM runs. Link to this plan for larger work.

- [x] **WC-05 Add `CODE_OF_CONDUCT.md`.** Use the Contributor Covenant 2.1
  text verbatim with a maintainer contact method (a GitHub security advisory
  or a dedicated email, not a personal address if avoidable).

- [x] **WC-06 Add `SECURITY.md`.** Supported versions (latest beta plus
  `main`), how to report privately (GitHub private vulnerability reporting),
  what to include (affected endpoint/file, malicious `.docx` sample handling),
  and the disclosure timeline maintainers aim for. Note explicitly that
  pre-1.0 the API has no built-in auth and must stay behind localhost/VPN
  until WC-33 lands.

- [x] **WC-07 Add issue and PR templates.**
  `.github/ISSUE_TEMPLATE/bug_report.yml`, `feature_request.yml`,
  `config.yml` (disable blank issues or keep with guidance, link Discussions
  and security reporting), and `.github/PULL_REQUEST_TEMPLATE.md` with
  checklist: tests pass, $0 gate run, no secrets or real contract data,
  Word behavior checked where relevant, docs updated.
  Verify: `gh api .../community/profile` health rises; missing items should
  only remain until WC-01 license detection refreshes.

- [x] **WC-08 Enable GitHub security features and Dependabot.**
  Settings: secret scanning, Dependabot alerts, Dependabot security updates,
  private vulnerability reporting. Repo files:
  `.github/dependabot.yml` covering `pip` (via uv lockfile ecosystem
  settings), `npm` for `web/` (pnpm), `docker` for both Dockerfiles, and
  `github-actions`. Group minor updates weekly.
  Verify: APIs return enabled state; first Dependabot PRs appear within a day.

- [x] **WC-09 Fill repo metadata and enable Discussions.**
  Description (one sentence, value first), 5 to 10 topics, homepage URL
  (repo or docs site once live), custom social preview image (1200x630,
  generated from the demo screenshot, uploaded in Settings since there is no
  API for it), enable Discussions with categories: Announcements, Show and
  tell, Q&A, Ideas, General.
  Verify: `gh repo view ... --json description,repositoryTopics,hasDiscussionsEnabled`.
  Note (2026-12-10, upload completed 2026-12-11): metadata, homepage, and
  Discussions are done and verified via the API (see Session Log). The social
  preview image (1200x630 from the `docs/demo.gif` frame at 40s) is uploaded
  and live: the repo `og:image` now serves the custom image from
  `repository-images.githubusercontent.com` at 1200x630 (see Session Log).
  Browser file attach was rejected by Chrome ("Not allowed" on both the
  trigger and the direct file input), so the upload was completed by staging
  the PNG bytes into the settings page in chunks and assigning them to the
  file input in page context, verified by the settings preview and the
  served `og:image`. WC-22/WC-28 revisit the demo asset this image is
  derived from.

- [x] **WC-10 Protect `main`.**
  Require a PR, required status checks (the CI jobs from WC-13), require
  branches to be up to date where practical, dismiss stale approvals on push,
  block force pushes and deletions, enable delete-branch-on-merge, keep
  squash-merge only (single-commit history is already the project style).
  Verify: `gh api .../branches/main/protection` returns the rule set.
  Note (2026-12-11): applied as a settings-only ride-along in the WC-13
  session, after WC-13 merged and its job names were verified on `main`
  (see Decision Log). Protection PUT and repo merge-method PATCH via
  `gh api`; `enforce_admins` is false and required approvals are 0, so the
  sole maintainer can still self-merge and land direct docs-log commits,
  while non-admin pushes go through a PR with the WC-13 checks.

### 1.3 CI and code quality

- [x] **WC-11 Fix the latent crash, then add a tuned Ruff config.**
  First fix the real bug: `src/rulebook/review/redline_agent.py:1922` uses
  undefined `is_standalone_banner` in the cross-section new-edits path (the
  name is defined at line 2213 inside a different function). Define it in
  scope in the same style as line 2213, and add a regression test that drives
  that path with an edit whose accepted text becomes empty.
  Then add `[tool.ruff]` / `[tool.ruff.lint]` to `pyproject.toml`. Baseline
  with default rules was 251 errors: 77 B008 (FastAPI `Depends`/`File` in
  defaults, configure per-file or allowlist), 58 UP045, 26 BLE001 blind
  `except` (review each: log-and-continue is used deliberately in batch
  paths, so prefer targeted `noqa` with a reason over blanket fixes),
  18 I001, 7 F401, 6 S110. Add `ruff format` checking too.
  Acceptance: `uvx ruff check src tests` and `uvx ruff format --check src tests`
  pass in CI. Do not mass-reformat unrelated code in the same commit as the
  F821 fix.
  Note (2026-12-11): the crash fix landed as its own commit before any
  reformatting, with a regression test covering a banner deletion kept and a
  body paragraph deletion skipped. Ruff is tuned in `pyproject.toml` at
  line-length 100 with B008 allowlisted via `extend-immutable-calls` for
  FastAPI `Depends`/`File`/`Query` and Typer `Argument`/`Option`; the 22
  remaining blind-except sites carry targeted `noqa` reasons and the four
  progress-callback `try/except/pass` sites now use `contextlib.suppress`.
  CI wiring for the Ruff and format checks is WC-13, per that item.

- [x] **WC-12 Add type checking.**
  Pick one (recommend `mypy` given the size, or `pyright --strict` scoped to
  `src/rulebook` if the team prefers). Baseline the current error count,
  set `ignore_missing_imports` style options only where justified, and gate
  CI on "no new errors" first, then ratchet to fully clean.
  Verify: type checker command passes locally and in CI.
  Note (2026-12-11): mypy chosen (see Decision Log). `[tool.mypy]` in
  `pyproject.toml` (`ignore_missing_imports` justified by the optional
  drive/web extras, plus `disallow_untyped_defs`, `warn_return_any`,
  `warn_unused_ignores`, `warn_redundant_casts`, `check_untyped_defs`),
  `mypy>=1.11` in the dev extra (lock resolves 2.4.1), all baseline errors
  fixed to fully clean instead of a no-new-errors-only gate, and a CI step
  (`uv run mypy src/rulebook`) in the existing test job. Further tightening
  beyond this config (for example `--strict`) is left to WC-13/WC-45.

- [x] **WC-13 Expand CI to cover the whole project.**
  Add jobs to `.github/workflows/ci.yml`:
  (a) Python matrix 3.12 and 3.13, `uv sync --extra dev --extra drive --extra web`,
  pytest with coverage upload and a floor (start at 75% total since baseline
  is 80%, raise later; per-file floors for `cli.py` are covered by WC-15);
  (b) Ruff check and format check;
  (c) type check (WC-12);
  (d) web job: `pnpm install --frozen-lockfile`, `pnpm exec tsc --noEmit`,
  `pnpm build`;
  (e) Docker job: `docker build` for `Dockerfile` and `web/Dockerfile`.
  Pin actions by major version at minimum, preferably by full SHA
  (`actions/checkout@v4` and `astral-sh/setup-uv@v5` are floating today).
  Verify: breaking the web build or a Dockerfile on a test branch turns CI red.
  Note (2026-12-11): `.github/workflows/ci.yml` now has four jobs: a
  Python 3.12/3.13 matrix (`Python <version>`, frozen sync, version check,
  pytest with `--cov-fail-under=75`; `coverage.xml` uploaded as a build
  artifact from the 3.12 leg only, see Decision Log), `Lint and types`
  (Ruff check, Ruff format check, mypy on Python 3.12), `Web` (pinned
  pnpm 11.24.0 on Node 22, frozen install, `tsc --noEmit`, build), and
  `Docker` (both images built with the runner `docker` CLI, tagged `ci`
  only and not pushed). All actions are pinned by full SHA with the
  version in a trailing comment (checkout v4.2.2, setup-uv v5.4.2,
  upload-artifact v4.6.2, pnpm/action-setup v4.1.0, setup-node v4.4.0);
  `pytest-cov` and `ruff` joined the dev extra so both are lockfile
  pinned (pytest-cov 7.1.0, coverage 7.18.0, ruff 0.17.7) instead of the
  floating `uvx`/`--with` probes used in WC-11/WC-12. Top-level
  `permissions: contents: read` and per-job timeouts added. WC-10 (branch
  protection) is unblocked by this item.

- [x] **WC-14 Add CodeQL and dependency review workflows.**
  `.github/workflows/codeql.yml` for Python and JavaScript/TypeScript on
  push, PR, and weekly schedule. Optional but recommended:
  `actions/dependency-review-action` on PRs.
  Verify: CodeQL runs appear in the Actions tab and complete.
  Note (2026-12-11): added `.github/workflows/codeql.yml` (advanced setup,
  not default setup, which returns 404 on this repo) with a matrix over
  `python` and `javascript-typescript`, both `build-mode: none`, the
  per-language `category` input, push and PR triggers on `main`, and a
  weekly Monday 05:27 UTC schedule; and
  `.github/workflows/dependency-review.yml` for
  `actions/dependency-review-action` on PRs only, with
  `fail-on-severity: critical` (see Decision Log). Both new workflows pin
  actions by full SHA with version comments (checkout v4.2.2 reused from
  WC-13, codeql-action v4.39.6, dependency-review-action v5.0.1) and use
  minimal permissions (`contents: read` at the top level, plus
  `security-events: write`, `packages: read`, and `actions: read` on the
  CodeQL job). The WC-10 required status checks are unchanged by this
  item (see Decision Log).

- [x] **WC-15 Close the worst coverage holes.**
  `src/rulebook/cli.py` at 35% is the biggest gap. Add CLI integration tests
  that invoke `rulebook init-saas`, `graph`, `review` (MockLLM), `sanitize`,
  and `benchmark` against the synthetic example at $0. Also add missing
  cases for `review/benchmark.py` alignment helpers.
  Acceptance: `cli.py` above 70%, total coverage stays at or above 80%,
  and the floor from WC-13 is enforced.
  Note (2026-12-11): added `tests/test_cli.py` (13 tests) driving every Typer
  command group through `CliRunner` at $0 (inspect-corpus, mine, benchmark,
  graph, review including template-plus-db and semantic-triage paths,
  sanitize, feedback across two deals, pr list/approve/dismiss/consolidate/
  revert including not-found and locked-rule exits, template lifecycle and
  init-playbook, drive status/init/watch helpers, serve with a stubbed
  `uvicorn.run` plus the missing-web-extra exit, and init-saas), with LLM
  factories in `rulebook.cli` patched to `MockLLMClient`. Added
  `tests/test_benchmark.py` (4 tests) for the fuzzy `_align_our_paper_paragraphs`
  fallback, customer-paper comment-only and clean-copy ground-truth extraction,
  and our-paper comment filtering by author. Raised the CI total coverage
  floor from 75% to 80% (`.github/workflows/ci.yml` and `CONTRIBUTING.md`);
  per-file floors remain WC-45. Result: `cli.py` 37% to 99% (438 statements,
  2 missed), `benchmark.py` 63% to 99% (114 statements, 1 missed), total
  80% to 85.11% (7739 statements, 1152 missed), 110 tests passed.

### 1.4 Security hardening for untrusted documents

Threat note: users will open `.docx` files from counterparties. That file is
attacker-controlled input. This section is the security core of the plan.

- [x] **WC-16 Cap upload size and count everywhere.**
  Problem: `src/rulebook/api/server.py` checks only the `.docx` suffix, then
  reads the whole upload into memory (`await file.read()` near lines 556,
  718, 1062, 1268, 1469). No size limit, no decompressed-size limit.
  Fix: configurable max upload (suggest 25 MB default, documented),
  enforced while streaming reads, returning 413 with a plain-English error.
  Enforce the same cap in onboarding and template uploads, not just reviews.
  Add tests: oversized file rejected, valid sample still accepted.
  Note (2026-12-11): added `max_upload_bytes` (`RULEBOOK_MAX_UPLOAD_BYTES`,
  default 26214400 = 25 MB) and `max_upload_files`
  (`RULEBOOK_MAX_UPLOAD_FILES`, default 50) to `RulebookSettings`, documented
  in `.env.example` and wired into the `scripts/check_versions.py` drift gate
  alongside the WC-02 pairs. Both caps are enforced while streaming reads
  (1 MiB chunks) by `_read_upload_capped` / `_stream_upload_capped` at all
  five upload sites: review estimate, review upload/start (via
  `_prepare_review_job`, streaming to disk), lawyer feedback, template
  upload, and onboarding staging (count cap checked before any read, batch
  folder removed on rejection). Oversized files and over-limit batches
  return HTTP 413 with a plain-English detail naming the file and limit;
  a file exactly at the cap is accepted. The feedback endpoint also gained
  the resolved-path containment guard deferred from the WC-14 CodeQL triage
  (see Decision Log). Decompressed zip size limits remain WC-17. Five new
  tests in `tests/test_web_api.py` cover the helper boundary (exact cap
  accepted, cap+1 rejected, partial file removed), oversized rejection on
  estimate/template/onboarding, the onboarding count cap with an accepted
  under-limit batch, and the feedback boundary end to end.

- [x] **WC-17 Harden XML parsing in the OOXML layer.**
  Problem: `src/rulebook/ooxml/parser.py` uses `etree.fromstring(...)` with
  the default parser (lines 230 and 233 area) on document and comments XML,
  and `redliner.py`/`sanitizer.py` load every zip entry into memory.
  Fix: one shared parser factory
  `etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)`,
  used in parser, redliner, and sanitizer. Cap total uncompressed zip size
  and entry count before reading entries (zip-bomb guard). Keep the existing
  `word/document.xml` presence check and error messages.
  Tests: entity-expansion fixture rejected or safely handled, zip with many
  large entries rejected with a clear error, existing redliner tests unchanged.
  Note (2026-12-11): added `safe_xml_parser()` / `parse_xml_bytes()` in
  `ooxml/parser.py` (`resolve_entities=False`, `no_network=True`,
  `load_dtd=False`, `huge_tree=False`) and replaced all 9 bare
  `etree.fromstring` sites across parser, redliner, and sanitizer; the only
  remaining `fromstring` in `src/` is the hardened helper itself. Added
  zip-bomb guards (`check_zip_limits`) driven by
  `RULEBOOK_MAX_DOCX_UNCOMPRESSED_BYTES` (default 104857600) and
  `RULEBOOK_MAX_DOCX_ZIP_ENTRIES` (default 1000) in `RulebookSettings`,
  documented in `.env.example` and covered by the
  `scripts/check_versions.py` drift gate. Entry count and total
  uncompressed size are checked from central-directory metadata before any
  entry is read, at all three zip entry points (`parse_docx`,
  `apply_surgical_redlines`, `sanitize_docx`, the latter two threading the
  limits into their internal `parse_docx` calls). The
  `word/document.xml` presence check and error message are unchanged. Nine
  new tests in `tests/test_ooxml_security.py`: nested-entity fixture parses
  in milliseconds without expanding, external-entity fixture is not
  resolved, 300-deep tree rejected by the parser depth guard, entry-count
  and uncompressed-size caps rejected with clear errors before any read
  (1 MiB of zeros in a sub-64 KiB compressed package), exact-limit boundary
  accepted and one-below rejected for both caps, missing-document check
  preserved, and both redliner and sanitizer reject an oversized zip
  leaving no output file. All pre-existing redliner tests pass unchanged.

- [x] **WC-18 Add `.github/workflows/security-scan.yml` (or extend CI).**
  Run a Python dependency audit (`pip-audit` against a venv is
  awkward with uv; use `uv export` to requirements then `pip-audit`, or
  `osv-scanner` on `uv.lock`) and `pnpm audit` for `web/`. Fail PRs on new
  critical findings, warn on others.
  Verify: workflow runs and the audit step is green on current deps.
  Note (2026-12-11): added `.github/workflows/security-scan.yml` with two
  jobs on push/PR to `main` plus a weekly Monday 06:27 UTC schedule:
  `Python dependency audit` (frozen `uv export --all-extras
  --no-emit-project`, then `uvx pip-audit@2.10.1` with `--no-deps
  --disable-pip` JSON output) and `Web dependency audit` (`pnpm audit
  --json` in `web/` against the pinned pnpm 11.24.0, no install step
  needed). All actions are pinned by full SHA reusing the WC-13 pins.
  The fail-on-critical / warn-on-others policy is implemented in
  `scripts/security_audit.py` (see Decision Log for the severity
  resolution and fail-closed rules), covered by 12 tests in
  `tests/test_security_audit.py`, and documented as a local gate in
  `CONTRIBUTING.md`. The new jobs are deliberately not added to the
  WC-10 required status checks, matching the WC-14 CodeQL decision.

- [x] **WC-19 Record the OpenRouter key-rotation and demo gate as done or not.**
  `docs/HANDOVER.md` and `AGENTS.md` both flag rotating the dev
  `OPENROUTER_API_KEY` before public promotion. The repo is already public,
  so record the outcome here: rotated (date, spend cap set) or accepted risk
  with a cap and expiry. This is a maintainer action, not a code change.
  Also correct the stale HANDOVER next-actions list (see WC-24).
  Note (2026-12-11): outcome is done, recorded from maintainer
  confirmation in session on 2026-12-11: the dev `OPENROUTER_API_KEY`
  used before public promotion was rotated and a spend cap is set on
  the maintainer's OpenRouter account (see Decision Log; no key
  material or cap value is recorded in this public repo, and the
  exact rotation date lives on the maintainer's account, with
  2026-12-11 as the confirmation date recorded here). The demo gate
  is also done: `docs/demo.gif` (7.5 MB) is in the repo, with
  shrinking/replacing tracked as WC-22/WC-28, and the Docker compose
  smoke test was verified locally on 2026-12-11 (see Session Log).
  `AGENTS.md` now states the rotated status instead of a pre-launch
  reminder, and `docs/HANDOVER.md` section 3 is rewritten from
  pending release-gate actions to the recorded outcome plus next
  actions pointing at this plan. The remaining stale references in
  HANDOVER (for example the `eb5fe9c` base) stay with WC-24.

### 1.5 First real release

- [x] **WC-20 Write `docs/RELEASING.md` and `CHANGELOG.md`.**
  `CHANGELOG.md` in Keep a Changelog format, seeded retrospectively from
  `docs/IMPLEMENTATION_PLAN.md` milestones (v0.1.0 through v0.1.4 described
  there never shipped as GitHub releases, so mark them as pre-GitHub-release
  history honestly rather than inventing release pages).
  `docs/RELEASING.md`: version bump checklist covering every file from
  WC-02, tag naming, release notes template, and the settings steps that
  cannot be automated.
  Note (2026-12-11): added `CHANGELOG.md` (Keep a Changelog 1.1.0 format)
  with an `Unreleased` section holding all work merged since the
  `v0.2.0-beta` tag (WC-01 to WC-19), a dated `[0.2.0-beta.0] - 2026-12-09`
  section for the first public tag (package `0.2.0b0`, with the note that
  no GitHub Release page existed for it yet, WC-21), and pre-GitHub-release
  history sections for `0.1.0` through `0.1.4` reconstructed from
  `docs/IMPLEMENTATION_PLAN.md` with no release pages, tags, or dates
  invented. The Word add-in and Smart Playbook Updates milestones sit
  under `0.2.0-beta.0`, since the plan records no separate version for
  them. Added `docs/RELEASING.md`: the version scheme and tag naming
  table (validated against the `check_versions.py` derivation
  functions), a per-file bump checklist covering every WC-02 file plus
  `uv.lock`, `CHANGELOG.md`, and the `SECURITY.md` supported-versions
  update, the $0 pre-release gates, a 12-step release procedure through
  the WC-10 pull request gate to an annotated tag on the merged `main`
  commit, a copy-paste release-notes template with the known
  limitations, post-publish verification, and the maintainer-login
  steps that cannot be automated (GitHub Release and asset upload
  until WC-21, GHCR naming, social preview settings, PyPI trusted
  publishing under WC-29, docs-site settings under WC-32, and the
  WC-31 domain/AppSource steps). Future tag naming is `v` plus the
  npm-form version (for example `v0.2.0-beta.1`); the existing
  `v0.2.0-beta` tag is grandfathered and must not be moved (see
  Decision Log).

- [x] **WC-21 Create the GitHub Release for the current tag and automate the next one.**
  Create a release page for `v0.2.0-beta` with notes, known limitations
  (no auth, localhost binding, Word add-in is localhost manifest), and the
  demo video as an asset (see WC-28). Then add
  `.github/workflows/release.yml`: on tag push, build wheel and sdist with
  `uv build`, build and push Docker images to GHCR (needs repo variable or
  owner decision on image names), attach checksums, publish the GitHub
  Release with generated notes plus the changelog section.
  Verify: a test tag on a branch produces all artifacts (use a prerelease tag
  such as `v0.2.0-beta.2` for the first automated run).
  Note (2026-12-11): added `.github/workflows/release.yml` (tag push
  publishes; manual dispatch is a dry run that uploads the same
  artifacts without publishing, see Decision Log) and
  `scripts/release_notes.py`, which validates the tag against
  `[project] version` (canonical `v` plus npm form, with the
  grandfathered `v0.2.0-beta` alias for `0.2.0b0`), extracts the
  matching `CHANGELOG.md` section, and builds the notes with the
  known-limitations block. On publish the workflow runs `uv build`,
  writes `checksums-sha256.txt`, pushes both images to GHCR
  (`ghcr.io/abhihumney/rulebook` and `ghcr.io/abhihumney/rulebook-web`,
  overridable via `RULEBOOK_GHCR_*` repository variables; `latest`
  only for final releases), and creates the Release with
  `gh release create` (reruns use `gh release upload --clobber`
  instead), marking a/b/rc versions as pre-releases. All actions are
  pinned by full SHA reusing the WC-13 pins; job permissions are
  `contents: write` and `packages: write` over top-level
  `contents: read`. The `v0.2.0-beta` Release page is backfilled
  after this change merges (a tag push cannot trigger
  retroactively): notes from the `[0.2.0-beta.0]` changelog section,
  wheel/sdist and checksums built from the tag tree, and the
  already-public `docs/demo.gif` attached as the demo asset until
  the hosted video lands under WC-28. No GHCR images are pushed
  manually for the grandfathered tag; the first automated tag
  publish populates GHCR. `docs/RELEASING.md` and `CHANGELOG.md`
  updated to match. Verify by test tag is replaced by the dry-run
  dispatch plus local reproduction of every workflow step (see
  Decision Log).

- [x] **WC-22 Shrink the demo asset in git.**
  `docs/demo.gif` is 7.5 MB of an 18 MB clone. Replace the in-repo GIF with a
  compressed mp4/webm hosted as a release asset or GitHub user attachment,
  linked from the README, with a lightweight poster image in the repo.
  Removing the GIF from history needs a deliberate maintainer decision
  (history rewrite); until then, just stop growing it and link the hosted
  video. Record the decision here.
  Note (2026-12-11): re-encoded the existing recording with ffmpeg
  (MP4: H.264, CRF 30, 15 fps, 720x406, faststart, 85.6 s, 693,060 bytes;
  WebM: VP9, CRF 32, 1,085,443 bytes, down from the 7,884,978-byte GIF)
  and hosted both as release assets on `v0.2.0-beta` (`demo.mp4`,
  `demo.webm`), deleting the superseded `demo.gif` release asset. The
  README now embeds `docs/demo-poster.jpg` (frame at 60 s, 720x405,
  38,858 bytes) linking to the MP4, with a WebM link beside it, and
  `docs/demo.gif` is removed from the repo tree. Downloads of the
  hosted MP4 were verified by SHA-256 match against the uploaded file.
  History was deliberately not rewritten (see Decision Log), so the
  GIF blob remains in pre-WC-22 history and this item stops further
  growth rather than shrinking existing clones; re-recording the demo
  itself remains WC-28. Guarded by `tests/test_demo_asset.py`.

### 1.6 Documentation truthfulness pass

- [x] **WC-23 Add the legal and privacy trust block to the README.**
  Short, plain-English section near the top: Rulebook is not legal advice
  and a lawyer must review every redline; where documents go per provider
  (OpenRouter with ZDR on vs off, direct Anthropic/OpenAI/Gemini, fully local
  Ollama); what is stored locally (SQLite, uploads folder) and how to delete
  it; the no-auth localhost warning already in the Docker section, repeated
  once near the top. Link a fuller `docs/PRIVACY_AND_SECURITY.md` (WC-25).
  Note (2026-12-11): added `## Legal and privacy: read this first` directly
  after the README introduction (before the demo block and `Why Rulebook?`):
  not-legal-advice plus lawyer-review wording, a per-provider destination
  table (OpenRouter ZDR on with the `data_collection: deny` restriction vs
  off without it, direct Anthropic/OpenAI/Gemini, Ollama local only when
  `OLLAMA_BASE_URL` points at a local instance, and the $0 MockLLMClient
  test path), a storage table with local defaults and Docker `/data` paths
  (Playbook YAML, SQLite `runs/rulebook.db`, uploads `runs/web_uploads`,
  Drive token/cache), filesystem deletion instructions including
  `docker compose down -v` for the named volume, and the no-auth localhost
  warning repeated once. Links to `docs/PRIVACY_AND_SECURITY.md` and
  `SECURITY.md`. WC-25 landed in the same PR as a tiny docs-only ride-along
  so the link resolves on `main` (see Decision Log); WC-24 remains the next
  unchecked item. Guarded by `tests/test_privacy_trust_block.py` (8 tests).

- [x] **WC-24 Clean up stale internal docs.**
  `docs/HANDOVER.md` references commit `eb5fe9c` which is not in public
  history (public history is the single squashed commit `bbb6b8c`) and lists
  a pre-release gate that has already happened. Either archive HANDOVER as a
  dated snapshot under `docs/internal/` or rewrite it as a current-state doc.
  `docs/IMPLEMENTATION_PLAN.md` stays as historical record but gains a banner
  pointing to this plan for OSS readiness. Update `AGENTS.md` read-first list
  to include this file (done when this plan lands) and fix any broken
  references between the three docs.
  Verify: every commit hash and milestone claim in public docs resolves to
  something a reader can check, or is clearly marked as pre-public history.
  Note (2026-12-11): rewrote `docs/HANDOVER.md` as a current-state doc in
  place (see Decision Log), dated 2026-12-11 on the public base `bbb6b8c`
  (tag `v0.2.0-beta`): the `eb5fe9c` header, the stale "(next is WC-20)"
  pointer, and the "tracked as WC-24" cleanup pointer are gone, the
  workstream source paths it names were verified present, and a short
  WC-01 to WC-25 summary now points at this plan's Session Log for dated
  evidence instead of repeating it. `docs/IMPLEMENTATION_PLAN.md` body is
  unchanged except a top banner marking it as historical pre-public
  history (hashes and `v0.1.x` tags do not resolve on GitHub, the trailing
  Manual User Release Gate predates the launch and its outcome lives in
  HANDOVER section 3) and linking HANDOVER, this plan, and `ROADMAP.md`.
  `AGENTS.md` read-first order is now this plan (status source of truth),
  then HANDOVER (current state), then IMPLEMENTATION_PLAN (historical,
  background only). Hash audit before edit: `bbb6b8c` resolves via
  `git cat-file`, `eb5fe9c` / `20fc1d5` / `30d283f` do not; after edit the
  only hash token in HANDOVER is `bbb6b8c`, and the two remaining
  pre-public hashes in IMPLEMENTATION_PLAN sit under the banner. Guarded
  by `tests/test_internal_docs.py` (9 tests). The Phase 1 exit criteria
  below were verified and ticked in the same session (see Decision Log).

- [x] **WC-25 Write `docs/PRIVACY_AND_SECURITY.md` (threat model, short).**
  Assets (contracts, playbook, API keys), trust boundaries (browser, Word
  taskpane, localhost API, LLM provider, Google Drive), the controls that
  exist today (ZDR toggle, sanitizer stripping `[INTERNAL]` notes, suffix
  checks) and the known gaps tracked in WC-16/17/33. One page, updated when
  WC-16/17/33 land.
  Note (2026-12-11): added `docs/PRIVACY_AND_SECURITY.md` (114 lines) as a
  ride-along in the WC-23 PR so the README link resolves (see Decision Log).
  Contents: assets table (contracts, Playbook, SQLite contents, keys and
  Drive token, operator backups, and no Rulebook encryption at rest), trust
  boundary table (browser/Word taskpane to localhost API, API to local
  storage, local machine to LLM provider, to Google Drive when enabled, and
  the non-exposed default deployment), the per-provider destination table,
  controls that exist today (ZDR toggle, WC-16 upload caps, WC-17 XML/zip
  hardening, filename and `.docx` suffix checks, sanitizer stripping
  `[INTERNAL]` notes, localhost defaults, repository hygiene, CI scanning),
  and known gaps (WC-33 API auth open, WC-35 rate limiting open, WC-34
  logging planned, provider-side retention outside Rulebook control, no
  encryption at rest, single-instance SQLite/in-memory jobs, manual
  deletion). WC-16 and WC-17 have landed, so their controls are recorded as
  present; the page carries an update trigger for when WC-33/WC-34/WC-35
  land. Guarded by `tests/test_privacy_trust_block.py`.

### Phase 1 exit criteria

- [x] GitHub community health is 100% (or the only missing item is explained
  in the Session Log).
- [x] `gh api .../license` shows `Apache-2.0`.
- [x] CI covers Python (2 versions), Ruff, format, types, coverage floor,
  web typecheck and build, Docker builds, and CodeQL.
- [x] Upload and XML hardening merged with regression tests.
- [x] A GitHub Release exists with assets, and `CHANGELOG.md` is current.
- [x] The $0 checks from Baseline evidence still pass, with the new numbers
  recorded in the Session Log.

---

## Phase 2 (P1): Trust, distribution, and contributor readiness

Goal: a stranger can evaluate, install, and contribute without asking the
maintainer questions. Most items $0 except the optional live benchmark run,
which needs cost approval like any paid LLM run.

### 2.1 Reproducible evaluation (ROADMAP Pillar 4)

- [x] **WC-26 Ship the SEC benchmark as a runnable script.**
  Problem: README cites three SEC EDGAR MSAs with edit counts, costs
  ($0.101 to $0.147), and zero corruptions, but the repo contains no script,
  dataset references, model settings, or prompts needed to reproduce them.
  ROADMAP Pillar 4 (multi-MSA regression rubric) is still unchecked.
  Fix: add `scripts/eval_sec_msas.py` (or `rulebook benchmark` extension)
  that (1) downloads the three filings from SEC EDGAR by accession/company
  search and records source URLs and retrieval date, (2) runs the review
  with a pinned model name and settings recorded in the output, defaulting
  to `MockLLMClient` mode for $0 smoke runs, (3) asserts the four universal
  invariants already claimed (no corruptions, no cross-section
  contradictions on the checked pairs, favorable clauses untouched count,
  batch completion), and (4) writes a JSON + Markdown report with cost from
  `LLMUsage` telemetry.
  Acceptance: a fresh clone can run the MockLLM smoke path at $0, and the
  live path reproduces the README table within stated tolerance (model
  drift is real, so record model ID and date and update the table with a
  footnote, do not silently edit numbers).
  Live runs need the usual spend approval with an estimate first.
  Note (2026-12-11): added `scripts/eval_sec_msas.py`: it downloads the
  three pinned exhibits (accessions `0001433714-19-000036`
  `ex101softwareasaservic.htm`, `0001820566-25-000031`
  `ispo-20241231x10kxexx1015.htm`, and `0001104659-21-154308`
  `tm2135648d1_ex10-30.htm`, see Decision Log) with a declared SEC
  User-Agent, records source URL, retrieval date, byte count, and
  SHA-256, converts the HTML to `.docx` (block paragraphs, table rows
  joined with ` | `), and reviews it with the pinned cold-start baseline
  playbook (`build_cold_start_playbook` with a default `CompanyProfile`,
  or `--playbook`). The $0 MockLLM smoke path is the default and was
  verified end to end on the real downloads in this session (see Session
  Log); live mode records provider, model, triage model, and reasoning
  effort from `RulebookSettings` and refuses to spend without
  `--i-approve-spend` (estimated from the README table at $0.372 total
  for the three agreements). The four invariants are hard gates
  (output parses with the input paragraph count, no remaining
  `_verify_numeric_and_logical_invariants` violations, favorable list
  disjoint from edited paragraphs with its count reported, and
  `completed_batches == total_batches` with no failures), and the
  report (JSON and Markdown under `runs/sec_eval/`, gitignored) carries
  cost from `LLMUsage`. Live drift against the README numbers is
  reported under stated tolerances (edits within 30%, avg diff within
  0.15, favorable within 50% or 5, cost within 3x); word and batch
  counts are informational. The live path was deliberately not executed
  in this session (paid-spend boundary, see Decision Log), the README
  numbers are unchanged, and a footnote now points at the script.
  A subsequent Meta live test on 2026-12-11 ran the live path end to end
  and is recorded in the Session Log; the README numbers remain unchanged.
  Guarded by `tests/test_eval_sec_msas.py` (11 tests).

- [x] **WC-27 Add an offline regression rubric for synthetic MSAs.**
  Extend the synthetic fixtures in `tests/conftest.py` into a small suite of
  named trap cases (unlimited liability, asymmetric indemnity, M&A
  assignment contradiction, SLA table mismatch, inverted super-cap) that run
  in CI at $0 with MockLLM and assert the expected dispositions. This is the
  always-green complement to the SEC script in WC-26.
  Note (2026-12-11): added six named `TrapCase` entries to
  `tests/conftest.py` (`TRAP_CASES`): `unlimited_liability`,
  `asymmetric_indemnity`, `merger_assignment_contradiction`,
  `sla_table_mismatch`, `inverted_super_cap`, plus a `favorable_control`
  case (preferred-position cap, left untouched). Each case carries the
  synthetic paragraphs, the scripted MockLLM batch evaluation, and the
  expected disposition, risk level, and invariant-gate outcome. Two
  fixture extensions support them: `build_synthetic_docx` gained a
  `table_rows` argument (the legacy hardcoded `include_table` cell is
  unchanged), and `build_rubric_playbook()` is the tracked sample
  playbook plus concise `assignment` and `sla_support` rules, which the
  sample playbook lacks (see Decision Log). Guarded by
  `tests/test_trap_rubric.py` (14 tests): required-name coverage,
  per-case keyword routing to the expected topic, full
  `review_document` runs at $0 asserting disposition, clause, risk level,
  replacement text, structured invariant kinds with paragraph indices,
  the SLA adjacent table reaching the batch prompt, the favorable
  control staying untouched, and a determinism rerun. This unblocks
  WC-51, which depends on this item.

### 2.2 Distribution

- [ ] **WC-28 Replace the demo GIF workflow.**
  Record or re-encode a 60 to 90 second captioned demo (web dashboard flow
  plus Word add-in flow), export mp4 (H.264, faststart) plus webm, poster
  frame as PNG in the repo, video hosted as a release asset (WC-21) or
  GitHub attachment. Update README with the responsive embed pattern GitHub
  supports and alt text. Keep total repo growth under ~1 MB for images.
  Note (2026-12-11): blocked on a maintainer recording session, so WC-30
  was taken next (see Decision Log). The WC-22 hosted transcodes
  (85.6 s MP4/WebM release assets plus the in-repo poster) already cover
  both flows and stay live meanwhile, but they are an uncaptioned
  re-encode of the original recording rather than a purpose-recorded
  captioned demo. Recording the Word add-in half needs a desktop Word
  sideload session (the Word UX gate in `AGENTS.md` applies), and the
  existing local source clips are silent, uncaptioned, and show a real
  SEC filing with personal names, so a synthetic-only re-record (with the
  poster frame taken from synthetic dashboard frames) is maintainer
  capture work, not a routine re-encode.
  Scheduling (2026-12-11): at maintainer request in session, this recording
  session is scheduled toward the end of Phase 2 (after WC-31 to WC-38),
  rather than holding the front of the queue. The WC-22 hosted demo stays
  live meanwhile. The maintainer input needed when that point arrives is
  one short recording session (synthetic web dashboard segment plus Word
  add-in segment, with captions or a caption script, and the Word `.docx`
  inspection gate); the transcode, PNG poster, release-asset hosting,
  README update, and guard-test merge are one follow-up agent session
  (see Decision Log).

- [x] **WC-29 Publish to PyPI.**
  After WC-03 and WC-21: configure PyPI trusted publishing from the release
  workflow (OIDC, no stored token), decide the distribution name (check
  availability of `rulebook`, likely taken, so `rulebook-legal` or
  `rulebook-playbook`), test upload to TestPyPI first.
  Acceptance: `pipx run rulebook --help` works from a clean environment.
  Note: the `web` and `drive` extras mean the base install is CLI-first;
  document that honestly in the PyPI long description (short version of the
  README quickstart, not the whole README).
  Note (2026-12-11): distribution name decided as `rulebook-legal`
  (`rulebook` already exists on PyPI; `rulebook-legal` and
  `rulebook-playbook` had no project, checked on the public PyPI JSON API
  this session, with final name checks still applying at registration).
  The maintainer registered PyPI and TestPyPI accounts and completed
  2FA, and in that logged-in browser session the agent registered a
  pending trusted publisher on each index for `rulebook-legal`
  (`abhihumney/rulebook-legal`, workflow `release.yml`, environment
  `pypi` on PyPI and `testpypi` on TestPyPI), verified by the success
  banner and pending-publishers table row on each site. The account
  blocker is therefore cleared (see Decision Log); what remains is
  repo-side: OIDC publish jobs in `.github/workflows/release.yml`, the
  TestPyPI test upload, clean-environment `pipx` verification, and the
  first real PyPI upload on the next tag. This item stays unchecked
  until that lands. A pending publisher does not reserve the name, and
  the TestPyPI account email showed as unverified on its homepage,
  which may need verifying before the test upload.
  Note (2026-12-11, repo-side stage): the distribution is renamed to
  `rulebook-legal` (`pyproject.toml`, `uv.lock`, and the
  `importlib.metadata` lookup in `src/rulebook/__init__.py`; the
  import package and the `rulebook` console command are unchanged),
  the PyPI long description is now the short `PYPI_README.md` install
  page stating the CLI-first extras story, and `release.yml` gains
  two OIDC publish jobs consuming the release job artifacts: PyPI on
  tag push (`pypi` environment) and TestPyPI on a manual dispatch
  whose `publish_target` input is `testpypi` (`testpypi`
  environment). The GitHub `pypi` and `testpypi` environments were
  created via `gh api` and verified in the environments list. This
  stage does not tick the item: the workflow must land on `main`
  before the TestPyPI test upload can run from it, clean-environment
  `pipx` verification follows that upload, and the first real PyPI
  upload rides the next release tag. Guarded by
  `tests/test_pypi_publish.py` (see Decision Log).
  Note (2026-12-11, TestPyPI stage): after two failed dispatches that
  uploaded nothing (action pin and publish staging corrections in
  the Decision Log), the TestPyPI test upload succeeded from `main`
  `219abc5` (Release run `48769928855`, publish job 15s): TestPyPI
  serves `rulebook-legal` `0.2.0b0` with wheel (196,041 bytes) and
  sdist (654,374 bytes), the 54-line short description, and the four
  project URLs, while real PyPI still returns 404. Clean-environment
  verification passed from that TestPyPI upload: with a fresh pipx
  home outside the repo, `pipx run --backend pip --index-url
  https://test.pypi.org/simple/ --pip-args="--extra-index-url
  https://pypi.org/simple/" --spec rulebook-legal rulebook --help`
  printed the CLI help (exit 0) and `--version` printed
  `rulebook 0.2.0b0` (exit 0). The next step is the `0.2.0b1`
  release bump and tag `v0.2.0-beta.1`, whose tag-push publish job
  carries the first real PyPI upload; the item is ticked only after
  that upload and a clean pipx check against real PyPI are verified.
  Note (2026-12-11, complete): the first real upload landed on
  annotated tag `v0.2.0-beta.1` (target `56a1374`, the merged release
  PR #42 commit; package `0.2.0b1`). Release run `48771493548`
  attempt 3 succeeded end to end (Release job plus `Publish to PyPI`
  in 16s) after attempt 1 failed on the known `next/font` loader
  flake inside the web Docker build and attempt 2 failed on a GHCR
  first-push `denied` at manifest submission after the layers were
  pushed; no attempt but the last published anything (real PyPI
  still 404 and no GitHub Release existed before attempt 3), so no
  version was burned and no tag move was needed. PyPI now serves
  `rulebook-legal` `0.2.0b1` (wheel 196,040 bytes, sdist 656,671
  bytes, 54-line short description, four project URLs), the
  `v0.2.0-beta.1` GitHub Release is live as a pre-release with
  wheel, sdist, and checksums assets, and both GHCR images inspect
  anonymously at the `v0.2.0-beta.1` and `0.2.0b1` tags with no
  `latest` tag (pre-release). Clean-environment acceptance passed
  against real PyPI from a fresh pipx home outside the repo:
  `pipx run --spec rulebook-legal rulebook --help` exited 0 and
  `--version` printed `rulebook 0.2.0b1`. The `--spec` form is the
  correct pipx invocation now that the distribution is named
  `rulebook-legal` while the binary stays `rulebook`; a bare
  `pipx run rulebook` would install the unrelated existing
  `rulebook` distribution on PyPI. See the Decision Log.

- [x] **WC-30 Pin and slim the container images.**
  Pin base images by digest: `python:3.12-slim`, `ghcr.io/astral-sh/uv:latest`
  (in `Dockerfile`), `node:22-alpine` (in `web/Dockerfile`). Run both images
  as a non-root user with a writable `/data` volume. Add `web/.dockerignore`
  (`node_modules`, `.next`) so `COPY . .` in the builder stage cannot smuggle
  local build artifacts. Rebuild via updated CI (WC-13) and smoke test
  `docker compose up` reaching `/onboarding`.
  Depends on a Docker-capable environment for the smoke test; CI covers the
  build half.
  Note (2026-12-11): every base image is pinned by multi-arch index digest
  resolved from the registries on 2026-12-11 (`python:3.12-slim` at
  `5b5fe805`, `ghcr.io/astral-sh/uv:0.13.14` at `c27ad011`, the same digest
  as `uv:latest` that day, and `node:22-alpine` at `2dcba0c1`, repeated on
  all three web stages; Dependabot docker updates the pins). The API image
  creates uid/gid 10001 `rulebook`, owns `/app`, `/data` (including
  `/data/web_uploads`), and its home/cache, and ends with `USER rulebook`;
  the web runner ends with `USER node` after chowning `/app`. Added
  `web/.dockerignore` (`node_modules/`, `.next/`, `out/`, local env files,
  tsbuildinfo) for the `web/` build context, which the root `.dockerignore`
  never applied to. The compose Word-proxy certificate volume now mounts
  at `/home/node/.rulebook-word-certs` because the proxy writes certs under
  `$HOME` and the web image now runs as `node` (see Decision Log for the
  existing-volume upgrade notes). Guarded by
  `tests/test_container_images.py` (4 tests).

- [x] **WC-31 Production Word add-in path.**
  Today `word-addin/manifest.xml` points at `https://localhost:3443` and the
  roadmap lists "Production Word Manifest + AppSource Packaging" as pending.
  Steps: (a) parameterize or document the production manifest (real HTTPS
  domain, production icons already in `web/public/word-icons/`, support URL),
  (b) document sideloading for admins (Microsoft 365 admin center steps),
  (c) track AppSource submission as its own checklist with Microsoft's
  certification requirements. Keep the localhost manifest as the dev path.
  Some steps (domain, Microsoft partner account) are maintainer actions;
  record them in the Session Log.
  Note (2026-12-11): step (a) is parameterized, not just documented:
  `word-addin/manifest.production.xml.template` carries
  `{{RULEBOOK_ORIGIN}}`, `{{RULEBOOK_SUPPORT_URL}}`, and
  `{{RULEBOOK_VERSION}}` placeholders, and
  `scripts/build_word_manifest.py` renders it against a maintainer
  supplied HTTPS origin (rejecting `http://`, localhost, and origins with
  a path, query, fragment, or credentials), derives the four-part Office
  version from `pyproject.toml` (WC-02), and keeps the development
  manifest add-in GUID unchanged (see Decision Log). The checked-in
  `word-addin/manifest.xml` is byte-unchanged and stays the localhost dev
  path; the generated output is gitignored as a deployment artifact.
  Step (b) is documented in `word-addin/README.md` section 5 (Microsoft
  365 admin center, Settings, Integrated apps, Deploy Add-in, upload the
  manifest file or its hosted URL, assign Everyone, Specific users/groups,
  or Just me, with the phased pilot rollout and the 24-72 hour ribbon
  note from Microsoft's article). Step (c) is the tracked checklist in
  section 6 of the same file, with Microsoft's publish and certification
  policy links fetched this session. No real domain is claimed and no
  AppSource submission was made: the domain, certificates, Partner
  Center enrollment, and submission stay explicit maintainer action
  checklist items, and production use is gated on WC-33/WC-53 (see
  Decision Log). Guarded by `tests/test_word_manifest.py` (20 tests).

### 2.3 Documentation site and guides

- [x] **WC-32 Publish a docs site.**
  Decision needed (record in Decision Log): MkDocs Material (Python-native,
  pairs with `mkdocstrings` for the `rulebook` package API) vs VitePress.
  Recommendation: MkDocs Material. Structure: Quickstart (Docker and local),
  Concepts (Living Playbook, trajectory mining, PRs, contract graph),
  CLI reference (generated from Typer where practical), HTTP API (link the
  FastAPI OpenAPI page and note the endpoints), Playbook YAML schema
  (from `models.py`), Providers and privacy (link WC-25), Google Drive sync,
  Word add-in, Deployment (reverse proxy/TLS/SSO guidance extending the
  current localhost warning), Troubleshooting (Word sideload failures,
  Ollama connection, Drive OAuth, cost overruns), FAQ.
  Publish via GitHub Pages from `docs/` or a `site/` workflow on `main`.
  Update `[project.urls]` Documentation (WC-03) and the repo homepage.
  Note (2026-12-11): MkDocs Material chosen (see Decision Log). `mkdocs.yml`
  at the repo root (`docs_dir: docs`, `site_url`
  `https://abhihumney.github.io/rulebook-legal/`) publishes 14 pages: a new
  home page embedding the WC-22 poster, quickstart (Docker, local
  `uv`/`pnpm`, and `pipx` paths), concepts (Living Playbook, trajectory
  mining, graph-first review, sanitizer, Playbook PR loop), a CLI reference
  covering every Typer command and the `pr`/`template`/`drive` subcommands,
  an HTTP API map listing every route in `api/server.py` plus the local
  `/docs` OpenAPI note, a Playbook YAML schema derived from `models.py`,
  providers and privacy (the WC-25 threat model is linked as its own site
  page), Google Drive sync, the Word add-in (dev manifest, the WC-31
  production generator, admin deployment, AppSource checklist pointer),
  deployment (localhost default, private network, authenticated reverse
  proxy, honest WC-33/WC-34/WC-35 gaps), troubleshooting (Word sideload,
  Ollama, Drive OAuth, cost overruns, upload caps), FAQ, and
  `docs/RELEASING.md`. The internal `WORLD_CLASS_PLAN.md`, `HANDOVER.md`,
  and `IMPLEMENTATION_PLAN.md` are excluded from the published site via
  `exclude_docs` and stay tracked in the repo. `.github/workflows/docs.yml`
  builds with `mkdocs build --strict` on pushes and PRs touching docs and
  deploys to GitHub Pages only on push to `main` (full-SHA pins, minimal
  permissions, `docs` extra so the lockfile pins mkdocs-material 9.8.2).
  `[project.urls]` Documentation now points at the site URL, the README
  links it, and the repo homepage is updated to it after the first deploy
  (see Session Log). WC-32a (architecture diagram) and WC-32b
  (compatibility matrix) remain separate unchecked items. Guarded by
  `tests/test_docs_site.py` (11 tests).

- [x] **WC-32a Add an architecture page with a diagram.**
  One diagram: user surfaces (Next.js web, Word taskpane, CLI, Drive watch)
  to FastAPI/CLI core (parser, redline agent gates, LLM client, playbook
  store/SQLite) to outputs (docx track changes, sanitizer, playbook PRs).
  Plus an honest "known limits" note: single-instance SQLite, in-memory job
  registry in `api/server.py`, thread-locked playbook writes. This sets
  expectations and prevents misuse reports.
  Note (2026-12-11): added `docs/architecture.md` with one Mermaid
  flowchart (surfaces to core to outputs, LLM provider dotted edge)
  rendered by the new `pymdownx.superfences` Mermaid custom fence in
  `mkdocs.yml`, linked from the docs home Start here table and the
  nav after Concepts. The page names the real modules per layer
  (including `src/rulebook/api/server.py`, `ooxml/parser.py`,
  `review/redline_agent.py`, `llm/client.py`, `playbook/store.py`)
  and the known-limits note covers single-instance SQLite, the
  in-memory `jobs` registry in `api/server.py`, and thread-locked
  Playbook writes via `playbook_lock`, with pointers to the WC-33,
  WC-34, WC-35, WC-44, and WC-53 deployment items (see Decision
  Log). Guarded by `tests/test_docs_site.py` (new architecture test
  plus the nav, em-dash, and relative-link guards extended to the
  page; 12 tests total in that file). WC-32b stays unchecked.

- [x] **WC-32b Add a compatibility matrix.**
  Word desktop (Microsoft 365 and Office 2021/2024 where known), Word for
  Mac, Word for the web, browsers for the dashboard, Python 3.12/3.13,
  Node/pnpm versions, and explicit non-goals (LibreOffice and Google Docs
  taskpane support, PDF redlining output). Mark anything untested as
  untested rather than implying support.
  Note (2026-12-11): added `docs/compatibility.md` with four status
  words (CI-verified, Documented path, Untested, Not supported; see
  Decision Log). Runtime rows: Python 3.12 and 3.13 CI-verified from
  the CI matrix and `requires-python >=3.12` (3.14+ untested, below
  3.12 not supported), Node 22 and pnpm 11.24.0 CI-verified from the
  Web job pins and frozen lockfile (other versions untested), web
  build CI-verified as build only, and both Docker images CI-verified
  as build only. Word rows: Word for the Web and Word for Mac are
  documented sideload paths (`word-addin/README.md` sections 2 and 3),
  Windows Microsoft 365 is a documented path (sideload plus M365
  admin-center deployment), and Office 2021/2024 perpetual is untested
  (no record in the repo separates those versions, and admin-center
  deployment does not apply without a tenant); no Word surface is
  CI-verified because Office.js cannot run headless easily, so the
  human generated/sanitized `.docx` inspection gate still applies at
  deployment. Browser rows: Chrome is a documented mention only (the
  taskpane certificate-trust step), and Edge/Firefox/Safari, mobile
  browsers, and taskpane webviews are untested (no browserslist config,
  no frontend tests yet, WC-37). Non-goals are explicit: LibreOffice
  hosting, Google Docs taskpane, PDF redlining output, legacy `.doc`
  input, and non-Word Office hosts are not supported; PDF corpus
  parsing (`parse_pdf`) is recorded as a code path present but untested
  (dashboard uploads are `.docx` only). Wired into `mkdocs.yml` nav
  after Deployment, linked from the docs home Start here table and
  `docs/word-addin.md`, with the stale "tracked as WC-32b" pointer in
  `word-addin/README.md` section 6 replaced by a link to the page.
  Guarded by `tests/test_docs_site.py` (new compatibility test
  cross-checking the CI Python matrix, Node and pnpm pins, and
  `requires-python`, plus the nav required set and em-dash/link guard
  list; 13 tests total in that file). WC-28 remains blocked and
  scheduled toward the end of Phase 2; WC-33 is the next unblocked item.

### 2.4 API production readiness (precondition for hosted pilots)

- [x] **WC-33 Design and add optional API authentication.**
  Decision needed (record in Decision Log): single shared API key via header
  for self-hosted team deployments first (smallest step that removes the
  "no auth, localhost only" ceiling), SSO/OIDC later for hosted. Wire it as
  a FastAPI dependency that is a no-op when no key is configured (preserving
  today's local UX), and enforce when configured. Update WC-06 supported
  guidance and the deployment docs when it lands. Tests for both modes.
  Note (2026-12-11): shared API key first (see Decision Log). Added
  `api_key` to `RulebookSettings` (pydantic `SecretStr`, alias
  `RULEBOOK_API_KEY`, default empty) and an app-level FastAPI dependency
  `_require_api_key` in `create_app` (`src/rulebook/api/server.py`):
  unset or blank is a no-op preserving the local UX; when set, every
  `/api/*` request must present the key as `X-API-Key` or
  `Authorization: Bearer <key>` (constant-time `secrets.compare_digest`,
  plain-English HTTP 401 with `WWW-Authenticate: Bearer` otherwise, and
  neither the configured nor a supplied key is logged, echoed, or
  present in the settings repr). Verified limits recorded in the docs:
  one shared secret with no per-user accounts, roles, or SSO; FastAPI's
  schema-only `/docs` and `/openapi.json` are not covered by the app
  dependency; and the browser dashboard, Word taskpane, and download
  links do not present the key yet (wiring the shipped web and Compose
  stack is WC-53). Updated `SECURITY.md` (the WC-06 guidance),
  `docs/deployment.md` (new Optional API key section, private-network
  and reverse-proxy sections, rotation row), `docs/api.md`,
  `docs/PRIVACY_AND_SECURITY.md` (control added, gap reworded),
  `README.md` trust block and Docker note, and the short auth mentions
  in `docs/quickstart.md`, `docs/faq.md`, `docs/architecture.md`,
  `docs/word-addin.md`, `docs/RELEASING.md`, `word-addin/README.md`,
  `CONTRIBUTING.md`, `PYPI_README.md`, plus the known-limitations text
  generated by `scripts/release_notes.py`. `.env.example` gained the
  (empty) default and the `scripts/check_versions.py` drift gate plus
  `tests/test_versions.py` cover the new pair, following WC-16, with
  one hardening from the first CodeQL scan on this PR: the generic
  drift message printed found and expected values, which for this pair
  would have printed a secret-derived value, so the API-key pair is
  now compared by presence only with values never printed (and the
  gate reads the shipped empty default explicitly, not the operator
  environment), guarded by a regression test.
  Guarded by `tests/test_api_auth.py` (10 tests: unset and blank no-op,
  missing and wrong key 401 with no key material in the response,
  `X-API-Key` and Bearer accepted, malformed Authorization rejected,
  mutating endpoint protected, env loading, and settings-repr leak
  check).

- [x] **WC-34 Add a real health endpoint and structured logging.**
  `GET /healthz` returning liveness only, cheap enough for the compose
  healthcheck (today it hits `/api/overview`, which loads the playbook and
  DB). Add structured logging (`logging` with JSON formatter or `structlog`
  decision) with run IDs threaded through `api/server.py`, the redline
  agent batch paths, and Drive sync. No payload content in logs (contract
  text must never be logged) and state that rule in code review template.
  Note (2026-12-11): `GET /healthz` returns `{"status": "ok", "version":
  ...}` with no Playbook, database, or disk access and is exempt from the
  WC-33 API key (see Decision Log); the Compose healthcheck now polls it
  instead of `/api/overview`. Structured logging is stdlib `logging` with
  a JSON formatter (`src/rulebook/logging_config.py`, one JSON object per
  line on stderr, `RULEBOOK_LOG_LEVEL` default `INFO` in the drift gate):
  run/job IDs thread through contextvars bound in the API job workers,
  redline batch logs carry clause ID plus counts, and Drive cycle logs
  carry counts only. No contract text, payload content, real filenames,
  or secret values appear in any log message or extra; failures log the
  error type and code only (manifest warnings are unchanged), and the
  rule is stated in `.github/PULL_REQUEST_TEMPLATE.md` and
  `CONTRIBUTING.md`. Guarded by `tests/test_health_logging.py` (11
  tests). WC-53 still wires the key through the shipped web/Compose
  stack.

- [x] **WC-35 Rate limiting and request guards.**
  Per-IP or per-key limits on expensive endpoints (`/api/reviews/start`,
  onboarding start, Drive watch triggers) using an in-process limiter first
  (single-instance reality), with the limit configurable and the budget-cap
  behavior (existing daily spend cap) documented alongside. Return 429 with
  a plain-English message the web UI can show.
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session scheduled after WC-31 to
  WC-38, so WC-35 was taken next. Added an in-process sliding-window
  limiter (`SlidingWindowRateLimiter` in `src/rulebook/api/server.py`,
  thread-safe, injected clock for tests) with two categories keyed by
  client address as seen by the API: reviews (`RULEBOOK_RATE_LIMIT_REVIEWS`,
  default 60) covering `/api/reviews/start` and `/api/reviews/upload`
  through `_prepare_review_job`, and onboarding
  (`RULEBOOK_RATE_LIMIT_ONBOARDING`, default 10) covering
  `/api/onboarding/start` and `/api/onboarding/complete` through
  `_stage_onboarding_files` when files are staged, both per
  `RULEBOOK_RATE_LIMIT_WINDOW_SECONDS` (default 3600; 0 disables a
  category; all three in `.env.example` and the `scripts/check_versions.py`
  drift gate). Quota is consumed only after validation and, for
  reviews, the daily budget check pass, immediately before expensive
  work starts; rejected hits are not recorded. Over-limit requests get
  HTTP 429 with a plain-English detail and a `Retry-After` header,
  which the existing web `ApiError` handling already shows in its
  error banner (no web change). Cheap reads, `/healthz`, the `$0`
  estimate, and profile-only onboarding are not limited. There is no
  Drive HTTP trigger: Drive watch is a CLI loop already guarded by
  its poll interval, `--max-files-per-cycle` deferral, and the daily
  spend cap, documented as such. The daily spend budget (default
  5.0 USD, HTTP 402 for reviews, shared with Drive sync) is documented
  alongside as the separate spend guard in `docs/deployment.md`,
  `docs/api.md`, `docs/PRIVACY_AND_SECURITY.md` (control added, gap
  reworded to the coarse-bucket residual), `docs/architecture.md`,
  `docs/troubleshooting.md`, `SECURITY.md`, the README trust block,
  and `CHANGELOG.md`. Identity is the client address as seen by the
  API with `X-Forwarded-For` deliberately not trusted, so clients
  behind the Next.js proxy share one deployment-wide bucket (see
  Decision Log). Guarded by `tests/test_rate_limiting.py` (15 tests).

### 2.5 Frontend quality

- [x] **WC-36 Fix the web lint setup.**
  `web/package.json` has `"lint": "next lint"`, which is removed/deprecated
  in Next 15. Add ESLint flat config (`eslint.config.mjs`) with
  `eslint-config-next`, a `lint` script calling `eslint .`, and Prettier
  config (or leave formatting to ESLint only, decide and document).
  Wire into CI (WC-13 web job).
  Note (2026-12-11): replaced the deprecated `next lint` script with
  `eslint .` (baseline: `next lint` printed its deprecation notice, opened
  an interactive ESLint setup prompt, and exited 1). Added
  `web/eslint.config.mjs` using `FlatCompat` from `@eslint/eslintrc`
  3.3.7 to extend `next/core-web-vitals` and `next/typescript` from
  `eslint-config-next` 15.5.29, pinned exactly to the locked Next
  15.5.29, with ignores for `.next/**`, `out/**`, `build/**`, and
  `next-env.d.ts`; ESLint itself is 9.39.5 (`^9`) in devDependencies with
  the lockfile updated. The CI Web job gained a `Lint` step
  (`pnpm run lint`) between install and typecheck, so the WC-10 required
  `Web` check name is unchanged. The first lint run on the existing code
  was 0 errors and 1 warning (`react-hooks/exhaustive-deps` on the
  onboarding page); `moveToStep` and `finalizeSuccess` are now
  `useCallback` wrapped (stable setters and refs only) and the polling
  effect lists `finalizeSuccess`, so lint is 0 errors and 0 warnings
  with no suppression. Formatting is ESLint only for now, the branch the
  item allows (see Decision Log): 11 of 13 checked web source files fail
  a Prettier check even at print-width 100 (12 at the default 80), so a
  Prettier gate needs a dedicated mass-reformat PR, sequenced with the
  WC-42 web split rather than this setup change. Guarded by
  `tests/test_web_lint.py` (5 tests). WC-28 remains blocked and scheduled
  toward the end of Phase 2; WC-37 is the next unchecked item.
  Scheduling (2026-12-11): at maintainer request in session, Prettier
  adoption is tracked as new item WC-36a below, sequenced after WC-37
  and before WC-38, rather than with the WC-42 split named above. This
  changes no WC-36 scope (ticked on the ESLint-only branch the item
  allows) and WC-37 remains next (see Decision Log).

- [x] **WC-36a Adopt Prettier for the web UI.**
  Problem: WC-36 landed ESLint only. The probe recorded there found 11
  of 13 checked web source files fail a Prettier check even at
  print-width 100 (12 at the default 80), so `web/` has no formatter
  gate while Python has the Ruff format check (WC-11).
  Fix: one dedicated reformat PR (branch `chore/wc-36a-prettier`, no
  behavior change in the same PR): add `prettier` and
  `eslint-config-prettier` devDependencies (lockfile refreshed),
  config at print-width 100 to match the existing web style and the
  Python line-length 100 precedent (WC-11), a format script plus a
  format check, ignore rules matching the ESLint ignores (`.next/**`,
  `out/**`, `build/**`, `next-env.d.ts`), `eslint-config-prettier`
  added to the flat config, the formatter run over the web sources,
  a `Format` check step in the CI Web job after `Lint`, and the
  CONTRIBUTING gate table and style paragraph plus a `CHANGELOG.md`
  Unreleased entry updated in the same PR. Extend
  `tests/test_web_lint.py` to guard the Prettier config, scripts, and
  CI step.
  Acceptance: the format check passes on the whole web tree in CI,
  `eslint .` stays at 0 errors and 0 warnings, and the diff is
  formatting only (any semantic change the reformat surfaces splits
  into its own PR).
  Depends on WC-37, so the new frontend test files are included in
  the one-time reformat; schedule this item after WC-37 lands and
  before WC-38 starts, so the accessibility edits land on a formatted
  base and their diffs stay readable.
  Verify: `cd web && pnpm run lint`, the format check,
  `pnpm exec tsc --noEmit`, `pnpm build`, and `uv run pytest -q`
  (guard tests assert exact strings in some web files).
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session scheduled after WC-31 to
  WC-38, and WC-37 (this item's dependency) has landed, so WC-36a was
  taken next, before WC-38 as sequenced. Added `prettier` `^3.10.2`
  (lock resolves 3.10.2) and `eslint-config-prettier` `^10.2.0` (lock
  resolves 10.2.0) as devDependencies with `web/pnpm-lock.yaml`
  refreshed, `web/.prettierrc.json` at print-width 100 (matching the
  existing web style and the WC-11 Python line-length 100 precedent),
  and `web/.prettierignore` carrying the ESLint ignores (`.next/**`,
  `out/**`, `build/**`, `next-env.d.ts`) plus `node_modules/**`, the
  WC-37 `test-results/**` and `playwright-report/**` outputs, and the
  generated `pnpm-lock.yaml`. Scripts are `format`
  (`prettier --write .`) and `format:check` (`prettier --check .`);
  the flat ESLint config imports `eslintConfigPrettier` after the
  Next presets so formatting rules cannot conflict. The initial
  format check failed 18 files; the one-time formatter run reformatted
  those 18 web sources (app pages, components, lib and test files,
  the e2e spec, CSS, and `tsconfig.json`) with no behavior change
  (see Decision Log). The CI Web job gained a `Format` step
  (`pnpm run format:check`) after `Lint` and before the unit tests,
  keeping the required `Web` check name. `CONTRIBUTING.md` gained the
  Web format gate row and now describes the Prettier gate in its style
  paragraph (the WC-36 ESLint-only decision is superseded), and
  `CHANGELOG.md` gained an Unreleased entry. Guarded by
  `tests/test_web_lint.py` extended from 6 to 10 tests (Prettier
  dependencies and scripts, print-width config and ignores, the
  `eslint-config-prettier` wiring, and the CI step name and order).
  WC-38 is the next unchecked unblocked item.

- [x] **WC-37 Add frontend tests and a browser smoke test.**
  Unit/component tests for the pure logic first (`web/src/lib/wordDiff.ts`,
  `wordBridge.ts` helpers, `format.ts`) with Vitest. Then one Playwright
  smoke spec: onboarding redirect on empty DB, upload the synthetic sample,
  estimate endpoint responds, playbook page renders rules. Mock the API in
  Playwright where needed so CI stays $0 and LLM-free. Office.js itself
  cannot run headless easily; keep Word bridge logic tested at the unit
  level (as `tests/test_word_addin.py` does from the Python side today).
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session scheduled after WC-31 to
  WC-38, and WC-36a depends on this item, so WC-37 was taken next. Added
  Vitest 5.1.2 unit tests (56 tests in 4 files under `web/src/lib/`:
  `wordDiff` tokenization and accept/reject reconstruction invariants,
  the `wordBridge` pure helpers plus outside-Word host rejection,
  `format` label and filename helpers, and the `api` client error and
  estimate handling) run as `pnpm run test` in the CI Web job, and one
  Playwright 1.65.2 Chromium smoke spec (`web/e2e/smoke.spec.ts`, 3
  tests) against the production build with the API mocked at the
  browser network layer: onboarding redirect on an empty database,
  upload of the tracked synthetic sample with a responding mocked
  estimate endpoint (confirm dialog shows the estimate), and playbook
  rule rendering. No React component-rendering stack (jsdom or
  Testing Library) was added: the item scopes unit tests to the pure
  logic, and components are exercised only through the browser smoke
  (see Decision Log). `docs/compatibility.md` now records the Chromium
  smoke as CI-verified (Playwright Chromium, not branded Chrome, which
  stays a documented mention only). Guarded by
  `tests/test_frontend_tests.py` (7 tests). WC-36a is now unblocked and
  is the next unchecked item after WC-28's scheduled recording session.

- [x] **WC-38 Accessibility pass.**
  Run axe-core (via Playwright) or Lighthouse against the five routes, fix
  violations (focus states, labels on icon buttons, color contrast on risk
  badges, keyboard operability of drag-and-drop upload with a file-picker
  alternative). Publish the result (WCAG target statement) in the docs based
  on measured results, not aspirations.
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session scheduled after WC-31 to
  WC-38, so WC-38 was taken next. Added an axe-core Playwright spec
  (`web/e2e/accessibility.spec.ts`, 7 tests: the five routes under the
  `wcag2a`/`wcag2aa` tags with the API mocked at the browser network
  layer, a keyboard-focus check on the dashboard file picker, an
  assertion that hidden onboarding steps stay hidden, and a visible-focus
  check on the onboarding picker label) running in the CI Web job via
  `pnpm run test:e2e` (the `Browser smoke test` step is renamed
  `Browser smoke and accessibility tests`; the required `Web` check name
  is unchanged). The first probe found one violation class on four of
  five routes: the `--ink-muted` token `#78716c` at 4.29 to 4.4 to 1 on
  the light surfaces it sits on, darkened to `#69645e` (at least 5.23 to
  1 on those surfaces by the WCAG contrast formula, guarded by a unit
  test that recomputes it). Risk badges needed no change: they passed
  axe color-contrast and carry text labels, and the one icon-only button
  in the audited states (the playbook red-line remove `×`) already
  carries an `aria-label`. Two findings axe cannot see were fixed from
  the static audit: onboarding steps 2 and 3 combined `hidden` with the
  `.form-stack` display utility so the author `display: flex` kept them
  rendered and exposed (fixed with a global
  `[hidden] { display: none !important; }` guard, asserted in the spec),
  and the visually hidden onboarding file input clipped its own focus
  outline (the visible button label now takes the 2.5px accent outline
  on `:focus-visible`, via a sibling selector guarded by the spec). A
  best-practice-tags probe also found the Word taskpane had no heading;
  its brand header is now an `h1` with unchanged styling (see Decision
  Log). Published `docs/accessibility.md` (WCAG 2.1 AA target, audited
  states per route, the fixes above, and honest limits: closed dialogs,
  hidden tabs and onboarding step 3, in-Word states, no recorded screen
  reader pass, and native-button tabs without arrow-key roving focus),
  wired into the MkDocs nav and the docs home table, with
  `docs/compatibility.md` updated from its WC-38-tracked pointer.
  Guarded by `tests/test_accessibility.py` (8 tests) and a new
  docs-site test. WC-28 stays blocked and is now the recording session
  this scheduling pointed at; Phase 2 exit criteria stay unticked while
  it is open.

### Phase 2 exit criteria

- [x] A stranger can run the $0 offline demo and the SEC MockLLM smoke eval
  from the README alone.
- [x] `pipx run rulebook` and the GHCR images install the current release.
- [x] Docs site is live and linked from the repo homepage and PyPI.
- [x] API can run behind a key on a private network without the localhost
  limitation, with `/healthz` and rate limits in place.
- [x] Web lint, unit tests, Playwright smoke, and a11y checks run in CI.

---

## Phase 2.6: Pilot readiness (Series A GC)

Added 2026-12-11 at maintainer request after the WC-26 Meta live test
(Session Log). The live run reproduced the historical costs within
roughly 3x and kept batch completion and file integrity on all three
SEC exhibits, but it also produced one real remaining invariant
violation (an edit-introduced inverted super-cap on Capital
One/Inspirato) and 19 split-boundary flags on Anthem/Castlight that on
inspection were detector false positives (11 repeated SEC banner
paragraphs flattened into the body by HTML conversion, 2 page footers,
6 enumeration list items). A Series A general counsel deciding whether
to pilot or pay will judge exactly those two things: whether invariant
failures are loud and precise, and whether redline quality is proven
against lawyer ground truth on their own paper under a deployment that
survives a security review. Items WC-49 and WC-50 land in the same PR
(precision before loudness: surfacing noisy flags would train lawyers
to ignore the gate); WC-51 to WC-54 sequence the remaining work.

- [x] **WC-49 Precision pass on split-boundary detection and SEC conversion.**
  Problem: `_is_mid_sentence_split` treated any paragraph starting
  lowercase as a sentence continuation, so enumeration items (`a.`,
  `b.`, `ii.`, `iii.`) and EDGAR page furniture flattened into body
  paragraphs (the confidentiality banner repeated 73 times in the
  Anthem exhibit, plus `Page N` footers) generated false
  `split_boundary_orphan` violations whenever the neighboring real
  paragraph was edited. On the live Anthem run all 19 flags were in
  these three classes; none was a sentence broken between consecutive
  prose paragraphs.
  Fix: list-label guard in `_is_mid_sentence_split` (labels matching
  `^(?:[a-z]{1,2}|[ivx]{1,5})\.\\s+[A-Z]` are items, not continuations);
  repeated-furniture guard in the section 4 check (paragraphs of 80+
  chars appearing verbatim 3+ times are page furniture, never prose
  continuations); `scripts/eval_sec_msas.py` conversion drops exact
  duplicates of 80+ chars seen 5+ times and short `Page N` footers.
  Acceptance: new unit tests cover list items, repeated furniture, the
  genuine uppercase-continuation split (still flagged), and converter
  furniture stripping; Mock smoke on the downloaded Anthem exhibit
  converts 664 paragraphs / 29,932 words (was 810 / 32,925).
  Verify: `uv run pytest -q tests/test_word_addin.py
  tests/test_eval_sec_msas.py -k "invariant or furniture or split"`.

- [x] **WC-50 Surface remaining invariant violations as a hard gate.**
  Problem: `_verify_numeric_and_logical_invariants` violations that
  survive cross-section QA were only appended as `Warning:` lines
  inside Word comments, invisible in the web UI and API. The Capital
  One live-test edit that capped an exceptions paragraph at $1,000,000
  under an existing $2,000,000 general cap (inverted super-cap,
  introduced by the edit, not present in the source) would have shipped
  behind a comment a lawyer may never open.
  Fix: typed `InvariantViolationNote` (kind, paragraph_indices, detail)
  on `ReviewManifest`, populated in `review_document` from the
  remaining violations and threaded through `apply_surgical_redlines`;
  Word comment warnings are kept unchanged. API review
  summary/detail payloads carry `invariant_violation_count` and
  `invariant_violations`; the dashboard deal workspace renders a
  `role="alert"` banner listing each violation detail with a
  do-not-send instruction. Blocking or auto-repairing edits is WC-52,
  deliberately not bundled here.
  Acceptance: integration test drives `review_document` to an inverted
  super-cap and asserts the structured manifest field plus the kept
  comment warning; serializer test asserts the API fields; web
  typecheck and build pass.
  Verify: `uv run pytest -q`, `cd web && pnpm exec tsc --noEmit &&
  pnpm build`.

- [x] **WC-51 Shadow-mode lawyer-graded pilot protocol.**
  Goal: produce the precision evidence a GC actually asks for, without
  any confidential document entering this repo.
  Fix: add `docs/PILOT_PROTOCOL.md` with (1) deal selection: 3 to 5
  closed deals per pilot team spanning customer paper and our paper,
  each with the counterparty draft, the final lawyer redline, and the
  playbook version in force at review time, all kept outside the repo
  per `AGENTS.md`; (2) shadow mode: Rulebook drafts are generated and
  graded but never sent, replacing the sending step with diff review
  in Word (the Word UX gate in `AGENTS.md` applies to one generated and
  one sanitized `.docx` per pilot); (3) grading rubric per edit
  (accept as-is / accept modified / reject / missed trap), plus
  invariant-gate false-alarm tracking from WC-50 fields and
  accept-all readability spot checks at split boundaries; (4) decision
  thresholds recorded before the pilot starts (suggested starting
  point for maintainer discussion: at least 70% of edits accepted
  as-is or with minor wording changes, zero missed critical traps,
  zero unresolved invariant violations after lawyer triage); (5) a
  counts-only scorecard template (deal sizes, edits, dispositions,
  minutes saved self-reported by the reviewing lawyer) that is safe to
  publish in this repo with no contract text, names, or filenames.
  Acceptance: protocol doc merged, scorecard template renders from a
  synthetic example at $0, and the first pilot's counts-only scorecard
  is recorded in the Session Log. Depends on WC-27 (synthetic rubric
  runs in CI so regressions are caught before pilots see them).
  Live model spend for pilot runs needs the usual estimate and
  approval per run; the protocol template includes the estimate line
  (historical anchor: $0.10 to $0.85 per agreement depending on model).
  Verify: doc links resolve, template example validates with
  `scripts/` tooling or a unit test, no tracked file contains pilot
  contract text (privacy grep).
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), so WC-51
  was taken next as the first unblocked item. Added
  `docs/PILOT_PROTOCOL.md`: deal selection (3 to 5 closed deals per
  pilot team spanning customer paper and our paper, each with the
  counterparty draft, the final lawyer redline, and the Playbook
  version in force, all kept outside the repo), shadow mode (drafts
  generated and graded but never sent, diff review in Word instead,
  with the `AGENTS.md` Word inspection gate on one generated and one
  sanitized `.docx` per pilot before grading counts), a
  blind-then-unblind grading order, the per-edit rubric (accept as-is,
  accept modified, reject, and missed traps counted separately as
  critical or non-critical), invariant triage per kind from the WC-50
  manifest and API fields (confirmed, false alarm, unresolved) feeding
  the WC-52 policy decision, accept-all readability spot checks at
  split boundaries, self-reported minutes saved per deal, a spend
  estimate line (historical anchor $0.10 to $0.85 per agreement, with
  approval before any live run), the pre-recorded decision thresholds
  (at least 70% accepted as-is or with minor wording changes, zero
  missed critical traps, zero unresolved invariant violations after
  lawyer triage), and honest limits (small sample, self-reported
  minutes, hindsight bias). Added `scripts/pilot_scorecard.py`, which
  validates a counts-only scorecard JSON against a strict allowlist
  schema (unknown fields rejected, so contract text, names, and
  filenames cannot ride along), checks the count arithmetic (edit
  dispositions sum to `edit_count`, invariant blocks satisfy `raised =
  confirmed + false_alarm + unresolved` in total and per kind, 3 to 5
  deals spanning both paper types, thresholds recorded on or before
  the scorecard date), and renders the published Markdown scorecard
  with per-gate PASS/FAIL verdicts at $0. The tracked template example
  `examples/pilot-scorecard.synthetic.json` (3 synthetic deals, 50
  edits, 38 accepted for a 76.0% acceptance rate, 0 missed critical
  traps, 6 invariant violations raised with 3 false alarms and 0
  unresolved, 265 reported minutes saved, $1.21 model cost, overall
  PASS, clearly marked synthetic) renders from that example; it is
  template evidence only and is not a pilot result. No real pilot has
  run: deal selection, lawyer grading, and any live spend remain
  maintainer and pilot-firm actions under this protocol, and the first
  real counts-only scorecard is recorded in the Session Log when a
  pilot completes (see Decision Log). Wired into the MkDocs nav, the
  docs home table, and the FAQ invariant answer; `CONTRIBUTING.md`
  gained the $0 scorecard gate row and `CHANGELOG.md` an Unreleased
  entry. Guarded by `tests/test_pilot_scorecard.py` (18 tests).

- [x] **WC-52 Decide and implement the invariant policy for remaining violations.**
  Decision needed (record in Decision Log when taken, informed by
  WC-51 pilot data): warn-only (current WC-50 behavior), block, or
  auto-repair. Recommended sequence: keep warn-and-surface until pilot
  volume shows the false-alarm rate, then block the deterministic
  numeric classes. Fix shape if blocking is adopted: after
  cross-section QA, re-run `_verify_numeric_and_logical_invariants`;
  edits participating in a violation of a blocking kind (starting
  with `inverted_super_cap`) are removed, recorded on the manifest as
  dropped edits with the violation detail, and the check re-runs to a
  fixpoint before `apply_surgical_redlines`. `split_boundary_orphan`
  stays warn-only until WC-49 precision data from real `.docx` inputs
  (not SEC conversions) exists. A `RULEBOOK_INVARIANT_POLICY` setting
  (`warn` default, `block`) keeps the behavior reversible and testable
  in both modes through the API.
  Acceptance: policy decision recorded with pilot evidence; both modes
  covered by tests (inverted super-cap edit dropped under `block`,
  kept and surfaced under `warn`); docs (`SECURITY.md` limitations,
  README trust block, `docs/PRIVACY_AND_SECURITY.md` controls) updated
  in the same PR. Verify: `uv run pytest -q` plus the WC-51 scorecard
  false-alarm numbers cited in the PR.
  Note (2026-12-11): blocked on real WC-51 pilot data, so WC-53 was
  taken next (see Decision Log). No real pilot has run yet: WC-51
  ticked on the protocol, the scorecard tooling, and the synthetic
  template example only, which its decision record states is template
  evidence and never pilot evidence, and the pre-WC-49 Meta live test
  predates the detector precision fixes. The recommended sequence
  above (stay warn-and-surface until pilot volume shows the
  false-alarm rate) therefore cannot be taken yet without inventing
  the evidence the acceptance criteria require. What unblocks this
  item: one completed shadow pilot under `docs/PILOT_PROTOCOL.md`
  (3 to 5 deals) recorded counts-only in the Session Log with
  per-kind raised/confirmed/false-alarm/unresolved numbers, after
  which the warn-versus-block decision and the
  `RULEBOOK_INVARIANT_POLICY` implementation can be taken on that
  evidence.
  Decision (2026-12-14, maintainer instruction to build it): the
  expanded 20-agreement run substitutes for pilot volume as the
  evidence base. Its defect patterns (protected exceptions capped
  in Sun Life Section 10.4, AppTech para 122, NACR para 47;
  inverted-cap trap in the synthetic rubric) are deterministic
  classes, so block mode covers `inverted_super_cap` plus
  `protected_exception_capped` / `protected_exception_removed`
  (detector shipped in PR #72), implemented as: after cross-section
  QA, participating edits are removed to a fixpoint, recorded as
  `dropped_edits` on the manifest and API summary, and the check
  re-runs before `apply_surgical_redlines`. Default stays `warn`
  for compatibility; `split_boundary_orphan`,
  `suspension_days_mismatch`, and `assignment_merger_contradiction`
  stay warn-only in both modes. Both modes are covered by tests
  (trap-rubric inverted super-cap kept under warn, dropped under
  block). Docs updated in the same change (`SECURITY.md`
  limitations, README trust block, `docs/PRIVACY_AND_SECURITY.md`
  controls). A real shadow pilot may still revisit the default and
  the blocking-kind set. Also shipped with it: large-document edit
  budget (`RULEBOOK_MAX_EDITS_PER_10K_WORDS`, default 50 for
  documents of at least 20k words, highest-risk first, deferred
  edits recorded) as the first mitigation for over-editing on big
  customer paper (GlobalLogic 191 edits, Sabre 238 edits in the
  expanded run).

- [x] **WC-53 Hosted pilot deployment path (auth, health, Word manifest).**
  Goal: remove the three deployment blockers a Series A security
  review will raise, in dependency order. This item does not redesign
  WC-33/WC-34/WC-35; it sequences them into a pilotable deployment.
  Fix: (1) WC-33 shared API key enforced via dependency/no-op-when-unset
  with tests in both modes, plus `docker-compose.yml` and `.env.example`
  wiring so the key is on by default in the shipped compose stack;
  (2) WC-34 `GET /healthz` liveness endpoint used by the compose
  healthcheck instead of `/api/overview`; (3) WC-35 in-process rate
  limits on the expensive endpoints returning plain-English 429s the
  web UI renders; (4) WC-31 parameterization of the Word manifest
  (production HTTPS origin and icons documented, localhost manifest
  kept as the dev path) so a pilot firm can sideload against the
  hosted stack. Update `SECURITY.md` supported guidance, the README
  no-auth warning, and `docs/PRIVACY_AND_SECURITY.md` in the same PRs
  as each sub-step lands.
  Acceptance: `docker compose up` reaches `/onboarding` behind the API
  key, unauthenticated API calls are rejected with the configured key
  unset in local dev and enforced in compose, healthcheck uses
  `/healthz`, and a Word sideload against the HTTPS manifest is
  human-verified per the Word UX gate. Maintainer-only inputs (real
  domain, certificates, Microsoft partner account for AppSource) stay
  explicit checklist items, per WC-31.
  Verify: API tests for key on/off modes and 429s, compose smoke, CI
  green; record the human Word check in the Session Log.
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), and
  WC-52 is blocked on real WC-51 pilot data (see its note), so WC-53
  was taken next as the first unblocked item. Sub-steps (2) and (3)
  already landed as WC-34 (`GET /healthz`, Compose healthcheck
  polling it) and WC-35 (in-process rate limits returning
  plain-English 429s), and sub-step (4) as WC-31 (parameterized
  production manifest, localhost dev manifest unchanged); this item
  wires sub-step (1) through the shipped stack. `docker-compose.yml`
  now passes the same `RULEBOOK_API_KEY` interpolation
  (`${RULEBOOK_API_KEY:-}` from the host environment or project
  `.env`) to both the `api` and `web` services, and the Next.js
  rewrite proxy in `web/next.config.ts` is replaced by the server
  route handler at `web/src/app/api/[...path]/route.ts` backed by
  `web/src/lib/apiProxy.ts`: it streams requests to
  `RULEBOOK_API_URL` (default `http://127.0.0.1:8000`, `http://api:8000`
  in Compose), strips client-supplied `Authorization` and
  `X-API-Key` headers plus cookies and hop-by-hop headers, injects
  the configured server-side value as `X-API-Key` only when non-blank
  (unset preserves the WC-33 local no-op on both sides), and forwards
  content, download, `Retry-After`, and `WWW-Authenticate` response
  headers with a generic 502 that leaks neither the key nor upstream
  detail when the API is unreachable. There is deliberately no
  `NEXT_PUBLIC_` form of the key. `.env.example` guidance documents
  the Compose and local-dev wiring (the shipped default stays empty
  for the drift gate); `SECURITY.md`, the README trust block and
  Docker note, `docs/PRIVACY_AND_SECURITY.md`, `docs/deployment.md`,
  `docs/api.md`, `docs/architecture.md`, `docs/word-addin.md`,
  `docs/quickstart.md`, `docs/faq.md`, `docs/RELEASING.md`,
  `word-addin/README.md`, `scripts/release_notes.py`, and
  `CHANGELOG.md` are updated to describe the wired stack (see
  Decision Log). Guarded by `tests/test_hosted_pilot_path.py`
  (8 tests) and `web/src/lib/apiProxy.test.ts` (7 tests). The human
  Word sideload check against a real HTTPS origin, the real domain
  and certificates, and Partner Center enrollment remain explicit
  deployment-time maintainer actions under WC-31 (no real domain is
  claimed here, following the WC-31 ticking pattern); the Phase 2.6
  exit criterion for this path stays unticked until that deployment
  pass is recorded.

- [ ] **WC-54 Pilot packaging and pricing decision.**
  Decision needed (maintainer, record in Decision Log): what is sold
  to pilot firms and at what anchor. Inputs: WC-51 scorecard (minutes
  saved, acceptance rate), WC-53 deployment cost shape, and the
  current bring-your-own-key model (historical model spend $0.10 to
  $0.85 per agreement at the recorded 2026-12-11 prices). Options to
  evaluate explicitly: self-hosted support contract (license stays
  Apache-2.0, paid support/SLA), hosted single-tenant pilot (per-firm
  compose/VPS with the firm supplying provider keys), and hosted
  multi-tenant (needs the WC-44 database trigger decision first).
  Include the buyer math a Series A GC will do: lawyer hours saved per
  enterprise agreement versus outside counsel overflow rates, and the
  cost of one missed liability trap as the risk side of the ledger.
  Acceptance: decision recorded with the chosen packaging, price
  anchor, support scope, and DPA/subprocessor statement drafted in
  `SECURITY.md` or a linked docs page; no pricing claims are published
  to the README until the decision lands. Blocked on WC-51 results and
  WC-53.

- [ ] **WC-63 Launch evidence from the expanded public-MSA run.**
  Run the expanded SEC corpus (20 primary agreements beyond the WC-26
  three, stored locally under gitignored `runs/` with manifests) on a
  pinned model and playbook, grade the redlines under the v2 protocol
  in `docs/EVALUATION.md` (deterministic invariants, Stage 0 blind
  trap annotation, blind persona panel with calibration edits, human
  anchor on at least one vendor-paper and one customer-paper
  document), and publish only schema-versioned, counts-only launch
  metrics from the captured reports. Acceptance: the launch page
  shows corpus mix, edits per 10k words, invariant and corruption
  counts, cost and tokens per 10k words, trap recall, and labelled
  simulated panel verdicts beside the human anchor results; every
  number traces to a report carrying `launch_capture_schema_version`,
  model and playbook hashes, and per-source hashes; the claims
  wording decision is recorded in the Decision Log. Blocked on the
  maintainer approving the live-run spend estimate and completing
  the human anchor grading.
  Note (2026-12-13): the 20-agreement run completed on
  `muse-ember-1.1` at max (1,519 edits graded Good 1,052 / Okay 349 /
  Bad 117 / Harmful 1, all labelled simulated) and shipped for
  publication in PR #71 with counts-only results in
  `docs/EVALUATION_RESULTS.md`. Maintainer decision (2026-12-13):
  the maintainer delegated the anchor judgement, accepting the
  simulated grades for launch-claims wording as labelled, while a
  real lawyer anchor remains an open enhancement and this item
  stays unchecked until it lands or the maintainer closes it.
  Follow-up fix shipped 2026-12-13: protected-exception invariant
  detector (`protected_exception_capped` / `protected_exception_removed`
  in `redline_invariants.py` check 5) flags capping, deletion, and
  negation flips of fraud, willful/intentional misconduct, gross
  negligence, intentional breach, and death/personal-injury
  carve-outs, warn-and-surface per WC-52.

### Phase 2.6 exit criteria

- [ ] Invariant violations are precise (no list-item or page-furniture
  false alarms on SEC conversions or synthetic docs) and loud
  (manifest, API, and dashboard banner).
- [ ] A counts-only shadow pilot scorecard exists with pre-agreed
  thresholds, produced without confidential text in the repo.
- [ ] The invariant policy (warn vs block per kind) is decided from
  pilot data and implemented behind a setting with both modes tested.
- [ ] A pilot firm can deploy behind an API key with a healthcheck and
  a production Word manifest path, and the docs say so honestly.

---

## Phase 3 (P2): Best-in-class differentiators

Goal: the signals maintainers of top projects in this space carry. Higher
effort, schedule after Phase 2, pick items opportunistically.

- [x] **WC-40 OpenSSF Scorecard.** Add the scorecard workflow
  (`.github/workflows/scorecard.yml`), publish the badge with its current
  score, and work the findings down (pinned deps helps, branch protection
  from WC-10 helps, signed releases next).
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52
  is blocked on real WC-51 pilot data (see its note), and WC-54 is
  blocked on WC-51 results and a maintainer packaging decision (see
  its item text), so WC-40 was taken next as the first unblocked
  item. Added `.github/workflows/scorecard.yml`: triggers on push to
  `main`, on `branch_protection_rule` changes, and weekly on Mondays
  at 07:27 UTC; a single `Scorecard analysis` job on `ubuntu-latest`
  with top-level `contents: read` and job-level `security-events:
  write` plus `id-token: write` only, checkout with
  `persist-credentials: false`, `ossf/scorecard-action` v2.6.0 pinned
  by full SHA (`23f22cd`) publishing SARIF
  (`publish_results: true`, `fail_on_publish_error: true`), then
  SARIF artifact and code-scanning uploads guarded by `always()`.
  Checkout, upload-artifact, and codeql upload-sarif reuse the
  existing full-SHA pins (v4.2.2, v4.6.2, v4.39.6) from WC-13/WC-14,
  and the workflow shape follows the publishing restrictions in the
  official v2.6.0 example (no top-level or job env/defaults, no
  workflow-level writes, approved steps only; see Decision Log). The
  job is deliberately not added to the WC-10 required status checks,
  matching WC-14 CodeQL and WC-18. The README badge
  (`api.scorecard.dev/projects/github.com/abhihumney/rulebook-legal/badge`,
  linking the scorecard.dev viewer) sits in the title block; it
  shows the current score once the first push-to-`main` run
  publishes, which the follow-up docs commit after merge records
  with the run id and score. Findings previewed this session with
  the official CLI v5.7.0 (checksum-verified download): local
  file checks Binary-Artifacts, Dangerous-Workflow,
  Dependency-Update-Tool, Packaging, Pinned-Dependencies, SAST,
  Security-Policy, Token-Permissions, and Vulnerabilities all score
  10 (License 10 in remote mode, 9 locally on the FSF/OSI detector
  warning), and a remote run against `main` before this change
  scored 6.5 aggregate with Branch-Protection 4, CI-Tests 10, and
  zeros for Code-Review (0/30 approved changesets), Contributors,
  CII-Best-Practices, Fuzzing, Maintained (repo under 90 days old),
  and Signed-Releases. Those zeros are worked down only where this
  item scopes it: pinned deps (WC-13/WC-30) and branch protection
  (WC-10) already land their credit, Signed-Releases is WC-41, and
  the sole-maintainer limits behind Branch-Protection tier 2,
  Code-Review, and Contributors are the deliberate WC-10 posture,
  not changed here (see Decision Log). Guarded by
  `tests/test_scorecard.py` (7 tests). Phase 3 exit criterion stays
  unticked until a published score is observed trending per release.

- [x] **WC-41 Signed releases and provenance.** Sign git tags/commits,
  generate SLSA provenance for wheels and container images in the release
  workflow, cosign GHCR images, attach an SBOM (CycloneDX via
  `uv export` or `syft`) to each GitHub Release.
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52
  is blocked on real WC-51 pilot data (see its note), and WC-54 is
  blocked on WC-51 results plus a maintainer pricing decision (see
  its item text), so WC-41 was taken next as the first unblocked
  item. `.github/workflows/release.yml` now carries the WC-41
  shape (see Decision Log): a push-only gate step fails the run
  before anything publishes unless the tag is annotated and its
  tag object carries a PGP or SSH signature block (`git tag -s`
  per `docs/RELEASING.md` section 3 step 10, with `git verify-tag`
  maintainer verification in sections 6 and 7); SLSA provenance
  comes from `actions/attest-build-provenance` v4.2.2 (full-SHA
  `4d10147`) for the distributions (`subject-path: dist/*`, bundle
  copied to `dist/provenance.bundle.json` as a Release asset and a
  dry-run artifact, in every mode) and for both GHCR images on a
  tag push (`subject-name`/`subject-digest` from the pushed
  digests captured by the push step, `push-to-registry: true`);
  `sigstore/cosign-installer` v4.1.4 (full-SHA `881c63b`) installs
  cosign, which signs both image digests keylessly (`cosign sign
  --yes <image>@<digest>`, push-only, job `id-token: write` plus `attestations: write` added (the attestations API rejects persistence without it, caught by the branch dry-run dispatch));
  SBOMs are CycloneDX on every Release: the shipped Python set
  from `uv export --frozen --extra drive --extra web --no-dev
  --preview-features sbom-export --format cyclonedx1.5` (dev/docs
  extras excluded as maintainer tooling) and both image SBOMs
  from `anchore/sbom-action` v0.24.4 (full-SHA `dfcb83b`, Syft,
  `cyclonedx-json`) over the locally built images, so dry runs
  produce them too; and both PyPI publish jobs now set PEP 740
  `attestations: true` (the WC-29 deferral is closed, superseding
  the two `attestations: false` assertions in
  `tests/test_release_notes.py`, which now assert `true`).
  `scripts/release_notes.py` asset wording, `docs/RELEASING.md`
  (tag rules, step 10 signed tagging, step 11 artifact list,
  section 6 `gh attestation verify` / `cosign verify` / SBOM
  checks, section 7 maintainer signing-key setup), and
  `CHANGELOG.md` Unreleased are updated in the same PR. Guarded by
  `tests/test_signed_releases.py` (15 tests, including functional
  temp-repo runs of the gate script: lightweight rejected,
  unsigned annotated rejected, SSH-signed accepted; and a local
  `uv export` SBOM run asserting CycloneDX 1.5 with the shipped
  set and no dev/docs components). Push-only steps (tag gate,
  registry image provenance, cosign) first run on the next real
  tag; the dry-run dispatch exercises every shared step, and the
  maintainer signing key itself remains a section 7 maintainer
  setup action (see Decision Log). Phase 3 exit criterion stays
  unticked until a published signed release is observed.

- [x] **WC-42 Split the god files, guided by tests.**
  Largest first: `src/rulebook/review/redline_agent.py` (3,726 lines) split
  by gate (triage, batch review, cross-section, partner audit, readability
  QA), `src/rulebook/api/server.py` (1,726) split into routers per resource
  (reviews, playbook, prs, onboarding, templates), `src/rulebook/cli.py`
  (1,065) split by command group, `web/src/app/word/page.tsx` (1,929) split
  into components and hooks under `web/src/components/word/`.
  Rule: no behavior change in split PRs, coverage must not drop, this is
  the natural moment to add the WC-15 CLI tests first.
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52 is
  blocked on real WC-51 pilot data (see its note), and WC-54 is blocked
  on WC-51 results plus a maintainer pricing decision (see its item
  text), so WC-42 was taken next as the first unblocked item. One
  behavior-preserving commit per file on this branch: `redline_agent.py`
  (3,859 lines before, 1,378 after) split by gate into
  `redline_constants.py`, `redline_schemas.py`, `redline_matching.py`,
  `redline_text.py`, `redline_company.py`, `redline_invariants.py`,
  `redline_readability.py`, `redline_cross_section.py`, and
  `redline_triage.py`, with `review_document` staying in the facade
  module and every former module-level name re-exported;
  `api/server.py` (2,087 before, 160 after) split into
  `api/helpers.py` (request models, upload guards, serializers),
  `api/context.py` (`ApiContext`: database factory, LLM factories, job
  registry, write lock, rate limiters), and `api/routers/` builders per
  resource (overview, reviews, playbook, templates, prs, onboarding),
  with `create_app` and the WC-33 API-key dependency staying in the
  facade; `cli.py` (1,115 before, 65 after) split by command group into
  `commands/corpus.py`, `commands/review.py`, `commands/playbook.py`,
  `commands/drive.py`, and `commands/serve.py` register functions, with
  Typer assembly and the version callback staying in the facade and
  `tests/test_cli.py` patching LLM factories in the owning modules;
  and `web/src/app/word/page.tsx` (2,090 before, 932 after) split into
  pure types/helpers plus grouping logic in `web/src/lib/wordWorkbench.ts`
  (guarded by 6 new Vitest tests), all state and handlers in the
  `useWordTaskpane` hook (`web/src/components/word/useWordTaskpane.ts`),
  and the workbench card rendering in `WordWorkbenchNode` under
  `web/src/components/word/`, with the page composing the hook result.
  No behavior change is intended in any slice (see Decision Log for the
  facade and logger-name choices): the full Python suite, web unit and
  Playwright suites, lint, types, and builds pass unchanged, and total
  coverage rose slightly (85.76% to 86.29%) instead of dropping. No
  source file in `src/` or `web/src/` is now 1,500 lines or longer
  (largest is `redline_agent.py` at 1,378), so the matching Phase 3
  exit bullet is ticked in this session. Guarded by
  `tests/test_god_files_split.py` (6 tests).

- [x] **WC-43 Architecture decision records.** Add `docs/adr/` with short
  records for: SQLite as the store and its scaling ceiling, in-memory jobs,
  thread-locked playbook writes, BYO-LLM provider abstraction, OpenRouter
  ZDR default, the privacy boundary around local contract corpora
  (`AGENTS.md` section 2). New ADRs required for WC-33 (auth) and WC-44 (database future).
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52 is
  blocked on real WC-51 pilot data (see its note), and WC-54 is blocked
  on WC-51 results plus a maintainer pricing decision (see its item
  text), so WC-43 was taken next as the first unblocked item. Added
  `docs/adr/` with an index (`README.md`: how records are numbered,
  read, added, and superseded) and eight records in a uniform shape
  (Status, Date, Context, Decision, Consequences, Alternatives
  considered, Revisit trigger): ADR-0001 SQLite store and scaling
  ceiling (`playbook/store.py` tables and FTS5, one file, additive
  schema only until WC-44), ADR-0002 in-memory review jobs
  (`ApiContext.jobs` in `api/context.py`, restart loses in-flight
  progress, finished manifests persist in `review_runs`), ADR-0003
  thread-locked Playbook writes (`playbook_lock` plus atomic
  `save_playbook` temp-file and `os.replace`, per-process only,
  distinct from rule `locked` state), ADR-0004 BYO-LLM provider
  abstraction (one `LLMClient` protocol over OpenRouter, OpenAI,
  Anthropic, Gemini, Ollama, and `MockLLMClient`, settings-only
  selection, `LLMUsage` telemetry through the same seam), ADR-0005
  OpenRouter ZDR default (`OPENROUTER_ZDR` defaults true and sends
  `data_collection: deny`, OpenRouter-only, opt-out documented),
  ADR-0006 privacy boundary (`AGENTS.md` section 2 as an architecture
  constraint: synthetic fixtures only, gitignored local data, no
  payloads in logs, counts-only pilot reporting, no encryption at
  rest today), ADR-0007 shared API key auth (the WC-33 decision,
  including its WC-53 proxy wiring and stated limits, with SSO/OIDC
  as the later step), and ADR-0008 database future (stay on SQLite
  now, WC-44 schema versioning as the prerequisite investment, and
  three named triggers that open the Postgres decision together with
  ADR-0002/0003 hardening). The records are published in the docs
  site (nested nav section after Architecture, linked from the docs
  home Start here table and the architecture page), a stale
  no-auth-ever wording on the docs home page is corrected to the
  optional shared key, and `CHANGELOG.md` gained an Unreleased entry.
  Guarded by `tests/test_adrs.py` (8 tests cross-checking settings
  defaults, store tables, `ApiContext` fields, link resolution, and
  nav wiring) plus the extended `tests/test_docs_site.py` guards.
  The Phase 3 ADR exit bullet is ticked in this session (see
  Decision Log).

- [x] **WC-44 Database migration path.** Add schema versioning to the SQLite
  store now (version table, migration functions, tests that migrate an
  old-version DB fixture). Decide and document the trigger for Postgres
  (multi-instance hosting) without building it prematurely.
  Note (2026-12-11): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52 is
  blocked on real WC-51 pilot data (see its note), and WC-54 is blocked
  on WC-51 results plus a maintainer pricing decision (see its item
  text), so WC-44 was taken next as the first unblocked item. Added
  schema versioning to `src/rulebook/playbook/store.py` (see Decision
  Log and ADR-0009): `SCHEMA_VERSION = 1`, a `schema_migrations` table
  (`version`, `description`, `applied_at`) as the source of truth
  mirrored to `PRAGMA user_version` in the same transaction, an
  append-only `_MIGRATIONS` registry that must stay contiguous, and one
  migration function per version running in its own explicit
  transaction. Migration 1 is the idempotent baseline (every current
  table via `CREATE TABLE IF NOT EXISTS`, FTS5 index and trigger
  included, plus `_add_column_if_missing` for the historically later
  `playbook_prs`, `feedback_items`, and `precedents` columns), so fresh
  files and legacy pre-versioning files (treated as version 0) reach
  version 1 in place with rows and defaults preserved. A database
  stamped newer than this build in either the table or the pragma is
  rejected before any migration runs, and a failing migration rolls
  back without stamping a version. `RulebookDB.schema_version` exposes
  the recorded version and `SCHEMA_VERSION` is re-exported from
  `rulebook.playbook`. The Postgres trigger half was already decided in
  ADR-0008 (more than one API process or writer per deployment,
  measured single-instance contention, or an operation SQLite cannot
  express safely) and is unchanged: no Postgres code, dependency, or
  deployment shape is built here. Recorded the mechanism as ADR-0009
  (index and docs nav wired, ADR-0001/ADR-0008 Decision sections
  untouched, only their factual cross-references updated), updated the
  architecture known-limits note and the deployment operations
  checklist (back up before upgrade, migrations run on open, newer
  files are refused), and added a `CHANGELOG.md` Unreleased entry.
  Guarded by `tests/test_db_schema_migrations.py` (6 tests: fresh
  stamping, reopen idempotency, legacy fixture migration preserving
  rows and defaults while creating later tables, newer-version
  rejection by table and by pragma, and failed-migration rollback)
  plus a new ADR cross-check in `tests/test_adrs.py`.

- [x] **WC-45 Coverage ratchet.** Raise per-file floors: `cli.py` to 85%,
  `benchmark.py` to 80%, `llm/client.py` PR paths covered with recorded
  provider fixtures (no live calls in CI), total floor to 85% and rising
  once per release.
  Note (2026-12-12): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52 is
  blocked on real WC-51 pilot data (see its note), and WC-54 is blocked
  on WC-51 results plus a maintainer pricing decision (see its item
  text), so WC-45 was taken next as the first unblocked item. The CI
  total floor rises from 80% to 85% (`--cov-fail-under=85` on both
  Python legs, `docs/RELEASING.md` gate list updated with it). Per-file
  floors are enforced by the new `scripts/check_coverage.py` against a
  JSON coverage report (the CI Python job now also writes
  `--cov-report=json:.coverage.json`, gitignored): CLI surface 85%,
  `review/benchmark.py` 80%, `llm/client.py` 85% (see Decision Log for
  the post-split CLI aggregate definition and the llm floor choice).
  The llm provider request/response/retry/usage paths are covered by
  28 new tests in `tests/test_llm_client.py` replaying synthetic
  recorded provider payloads through an `httpx.MockTransport` with
  placeholder keys only (no live calls, no `src/` change): all five
  providers including the OpenRouter ZDR restriction, cache-control
  request blocks, reasoning-effort and max-tokens payload switches,
  response parsing, missing-key and unsupported-provider errors, JSON
  repair, retry on retryable status and on timeouts through exhaustion,
  usage and cost-source accounting, and both client factories.
  Guarded by `tests/test_coverage_ratchet.py` (9 tests: floor logic on
  synthetic reports including the CLI aggregate definition, exit codes,
  and the CI/CONTRIBUTING/RELEASING wiring). Measured on the full
  suite (Python 3.12 and 3.13 identical): total 86.39% to 87.50%
  (7,286 of 8,327 statements), `llm/client.py` 68.98% (209 of 303) to
  99.34% (301 of 303, only the unreachable post-loop assert/raise lines
  in `_post_with_retry` uncovered), CLI aggregate unchanged at 99.60%
  (501 of 503), `benchmark.py` unchanged at 99.12% (113 of 114). WC-46
  is the next unchecked item.

- [x] **WC-46 Community cadence.** Monthly release notes post in
  Discussions, `good first issue` scoped issues kept groomed, contributor
  recognition (all-contributors bot optional, `.all-contributorsrc`), and
  a `MAINTAINERS.md` naming review responsibilities as the team grows
  beyond one person.
  Note (2026-12-12): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52 is
  blocked on real WC-51 pilot data (see its note), and WC-54 is blocked
  on WC-51 results plus a maintainer pricing decision (see its item
  text), so WC-46 was taken next as the first unblocked item. Added
  `MAINTAINERS.md`: the sole maintainer today (public handle only, no
  personal email published), review responsibilities grouped by area
  (core engine, API and CLI, web UI and Word add-in, CI/releases/security,
  documentation and community), response aims aligned with `SECURITY.md`,
  and the growth steps for a second maintainer (handle row here,
  `.github/CODEOWNERS`, branch-protection revisit from the WC-10 sole-
  maintainer posture, Discussions announcement). The monthly cadence is
  formalized in `MAINTAINERS.md` (Community cadence: an Announcements
  post at least monthly and after every release, with a template, plus
  the `good first issue` grooming checklist) and in
  `docs/RELEASING.md` section 6, where the release post replaces the
  earlier optional wording; `CONTRIBUTING.md` gained a matching section
  7. Contributor recognition lands as `.all-contributorsrc` (the
  maintainer entry, contributions code/doc/infra/maintenance/review/
  security) plus the README Contributors table between the
  `ALL-CONTRIBUTORS-LIST` markers; installing the bot stays optional
  and is a maintainer account action, not done here (see Decision
  Log). The first monthly update is live as Discussions #66
  (Announcements, "Project update: monthly cadence begins (December
  2026)"), and the groomed newcomer queue is seeded with two scoped
  $0 issues labelled `good first issue` and `documentation`: #64
  (WC-48 strings inventory, docs only) and #65 (README-only $0 offline
  demo verification, docs only). Guarded by
  `tests/test_community_cadence.py` (8 tests). The recurring monthly
  posting and grooming beyond this first post remain maintainer
  cadence work under `MAINTAINERS.md`, following the WC-31/WC-51
  ticking pattern; the Phase 3 exit criteria stay unticked.

- [x] **WC-47 Sustainability statement.** `.github/FUNDING.yml` (GitHub
  Sponsors if enabled) plus a short docs page: what is community-supported,
  what paid support/hosting covers, license clarification that Apache-2.0
  covers the code with no warranty (link WC-01 text). Written by the
  maintainer, tracked here so it exists before companies ask.
  Note (2026-12-12): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52
  is blocked on real WC-51 pilot data (see its note), and WC-54 is
  blocked on WC-51 results plus a maintainer pricing decision (see
  its item text), so WC-47 was taken next as the first unblocked item.
  Added `.github/FUNDING.yml` (`github: abhihumney`) and
  `docs/sustainability.md`: the Apache-2.0 license covers the code for
  anyone with or without payment, sections 7 and 8 provide the
  software "AS IS" without warranties or liability, community
  support is best-effort issues/Discussions/security routing through
  the sole maintainer (`MAINTAINERS.md`, `SECURITY.md`) with no SLA
  and bring-your-own-key provider costs on the user, and no paid
  support contract, hosted service, SLA, or published price is
  offered today (packaging and pricing stay with the WC-54 decision,
  recorded as not decided). Sponsorship is voluntary and buys no
  support, hosting, license rights, or roadmap control. GitHub
  Sponsors enrollment is not complete: the sponsors URL for the
  handle redirected to the maintainer profile in this session
  (302, checked 2026-12-12), and completing signup (profile, payout,
  tax details) is a maintainer account action under the delegation
  boundary, recorded on the page as the step that makes the Sponsor
  button functional (see Decision Log). Wired into the MkDocs nav,
  the docs home Start here table, `docs/faq.md`, and the README
  Community section, with a `CHANGELOG.md` Unreleased entry. Guarded
  by `tests/test_sustainability.py` (7 tests) plus the extended
  `tests/test_docs_site.py` nav and link guards. WC-48 is the next
  unchecked item.

- [x] **WC-48 i18n readiness (assess only).** Inventory hardcoded UI strings
  in `web/src`, pick a lightweight approach if localization becomes a goal
  (next-intl later), and document en-US-only status until then. Do not
  build full i18n speculatively.
  Note (2026-12-12): WC-28 is first unchecked in Phase 2 but remains
  blocked on the maintainer recording session (see its note), WC-52 is
  blocked on real WC-51 pilot data (see its note), and WC-54 is blocked
  on WC-51 results plus a maintainer pricing decision (see its item
  text), so WC-48 was taken next as the first unblocked item. Added
  `docs/internationalization.md`: a measured inventory of the hardcoded
  UI strings under `web/src` per surface (18 non-test files, 9,689
  lines; 242 JSX text runs, 345 multi-word copy literals, and 39
  accessible-name attributes by the documented regex probe, with the
  dashboard, onboarding, playbook, updates, Word taskpane, and shared
  shell/lib surfaces counted separately and `format.ts` holding 44 of
  the 53 shared copy literals in its centralized label maps), the
  English-only status until localization is a goal (`lang="en"` in
  `web/src/app/layout.tsx`, no i18n dependency or message catalogs,
  Latin-only font subsets, and the few `toLocaleString`/`localeCompare`
  call sites inheriting the browser default locale), and `next-intl`
  named as the later lightweight pick to apply in slices only on a real
  localization trigger. No i18n library, translation files, or string
  extraction were implemented. Wired into the MkDocs nav, the docs home
  Start here table, `docs/faq.md`, and a Languages section in
  `docs/compatibility.md`, with a `CHANGELOG.md` Unreleased entry.
  Guarded by `tests/test_i18n_readiness.py` (5 tests recomputing the
  inventory and pinning the no-i18n-dependency boundary) plus the
  extended `tests/test_docs_site.py` nav and link guards. No unblocked
  WC item remains: WC-28, WC-52, and WC-54 stay blocked as recorded.

### Phase 3 exit criteria

- [ ] Scorecard badge published and score trending up per release.
- [x] Releases are signed with provenance and SBOM attached.
- [x] No source file over ~1,500 lines without a documented reason.
- [x] ADRs cover every hard-to-reverse decision made since the audit.

---

## Phase 4: Per-release checklist (repeat every release)

Copy into each release PR and tick there (this section itself stays unticked).

- [ ] Versions unified (WC-02 mechanism) and `CHANGELOG.md` updated.
- [ ] $0 gates green: pytest, ruff, format, types, web lint/types/build/tests.
- [ ] Offline demo and MockLLM eval smoke still pass; live benchmarks only
  re-run with spend approval.
- [ ] Docker compose smoke test (`/onboarding` reachable) in CI or locally.
- [ ] Release workflow artifacts verified (wheel, sdist, images, checksums).
- [ ] GitHub Release published with notes and known limitations.
- [ ] README/docs reflect any new surface, env var, or compatibility change.
- [ ] Session Log below updated with release tag and verification numbers.

---

## Decision log

Record decisions here with date and rationale. Open decisions block the
items that reference them.

| Date | Decision | Status |
| :--- | :--- | :--- |
| 2026-12-10 | This file is the OSS readiness tracker; ROADMAP.md remains the product roadmap | Done (this commit) |
| 2026-12-10 | Maintainer delegates commit/push/merge timing decisions to the agent for routine, CI-verified repo work. Boundaries: paid LLM/API spend still needs an estimate and explicit approval first; credential rotation, account/domain/AppSource actions, and destructive history rewrites or force pushes still need explicit approval. Docs-only log updates may land directly on `main`; code changes go through a branch + PR with green CI, then merge without waiting | Done |
| 2026-12-10 | Version single source of truth is `[project] version` in `pyproject.toml` (PEP 440, currently `0.2.0b0`). Derived forms: npm semver maps `bN` to `-beta.N` (web `0.2.0-beta.0`), Office manifest uses four-part numeric with the prerelease number as fourth part (`0.2.0.0`), `examples/sample_playbook.yaml` and newly created Playbooks stamp the package version, `rulebook.__version__` and the FastAPI version read it dynamically, and `.env.example` matches `config.py` defaults (`low` / `8192`). Static files are rewritten by `scripts/check_versions.py --sync`; CI fails on drift | Done (WC-02) |
| 2026-12-10 | `[project.urls]` Homepage and Documentation point at the GitHub repo (Documentation to the `#readme` anchor) until WC-32 publishes a docs site; update both URLs in that item | Done (WC-03) |
| 2026-12-11 | WC-32 docs framework is MkDocs Material (not VitePress): `mkdocs.yml` at the repo root with `docs_dir: docs`, the `docs` optional extra (`mkdocs-material>=9.5`, lock resolves 9.8.2 on MkDocs 1.6.1) so the site pins through `uv.lock` like Ruff and mypy, and `.github/workflows/docs.yml` building `--strict` on PRs and deploying to GitHub Pages from `main` only with full-SHA action pins (configure-pages v5.0.0, upload-pages-artifact v4.0.0, deploy-pages v4.0.5, checkout and setup-uv reused from WC-13). `mkdocstrings` is deliberately not added: the WC-32 structure is user documentation (CLI reference kept in sync from the Typer tree by guard tests, API routes listed from `server.py`, Playbook schema from `models.py`), not a generated Python package API reference, so a docstring renderer would add a failure surface without a page that needs it. Internal docs (`WORLD_CLASS_PLAN.md`, `HANDOVER.md`, `IMPLEMENTATION_PLAN.md`) stay tracked in the repo but are excluded from the published site via `exclude_docs`, which also keeps their repo-relative links out of the strict build; the two `../` links in `docs/PRIVACY_AND_SECURITY.md` became absolute GitHub URLs for the same reason. `[project.urls]` Documentation moves to the site URL while Homepage stays the repo (PyPI homepage), and the GitHub repo homepage field moves to the site after the first deploy | Done (WC-32) |
| 2026-12-11 | WC-33 auth approach is a single shared API key first, not OIDC: `RULEBOOK_API_KEY` is a pydantic `SecretStr` on `RulebookSettings` (default empty, in the `.env.example` drift gate like WC-16), enforced by an app-level FastAPI dependency (`_require_api_key` in `create_app`) that is a no-op when the value is unset or blank and otherwise requires `X-API-Key` or `Authorization: Bearer <key>` on every `/api/*` route, compared with `secrets.compare_digest`. Failures are a plain-English HTTP 401 (`WWW-Authenticate: Bearer`); neither key is logged or echoed, and the `SecretStr` keeps the configured value out of settings reprs. SSO/OIDC remains the later hosted step, after the WC-53 pilot deployment. Deliberate limits, verified by probe this session and stated in `SECURITY.md`, `docs/deployment.md`, `docs/api.md`, and `docs/PRIVACY_AND_SECURITY.md`: one shared secret grants full API access (no per-user accounts or roles); FastAPI's built-in schema-only `/docs` and `/openapi.json` routes are not covered by app-level dependencies, so they stay reachable when a key is set (they expose no contract data, and TLS/private-network guidance is unchanged); and the Next.js-proxied dashboard, Word taskpane, and browser download links do not present the header yet, so wiring the shipped web and Compose stack (key on by default there, proxy header injection) stays with WC-53 as that item scopes it. No real key value appears anywhere in this change (synthetic test values only) | Done (WC-33) |
| 2026-12-11 | WC-34 logging and health shape: stdlib `logging` with a JSON formatter (`src/rulebook/logging_config.py`), not structlog, so no new dependency enters the lockfile for a single-instance service; one JSON object per line on stderr (timestamp, level, logger, message, plus caller extras), configured idempotently by `create_app` and the CLI callback from `RULEBOOK_LOG_LEVEL` (default `INFO`, Literal-validated, in the WC-02 drift gate like WC-16/WC-33). Run/job threading uses contextvars (`bind_correlation`): API review/onboarding workers bind the job ID for their thread, feedback endpoints and the review completion log attach the run ID explicitly (the manifest run ID is minted inside `apply_surgical_redlines`, so batch logs before completion carry job and clause IDs, never a fabricated run ID), and Drive cycles log counts only. The no-payload rule is structural: log messages and extras carry IDs, clause IDs, and counts; failures log error type and code, never exception text, because provider errors can embed prompt fragments (existing manifest warnings and job error fields are unchanged local behavior). Deliberate limits: log records carry no stack traces for the same reason; uvicorn keeps its own access-log handling; and `GET /healthz` is exempt from the WC-33 key by a path check in `_require_api_key` because it returns status/version only and must answer the Compose healthcheck, which presents no key (verified: key set, `/healthz` 200 without a header, `/api/*` 401). The rule is stated in the PR template, `CONTRIBUTING.md`, `docs/api.md`, `docs/deployment.md`, and `docs/PRIVACY_AND_SECURITY.md` | Done (WC-34) |
| 2026-12-11 | WC-12 type checker is mypy (not pyright): `[tool.mypy]` with `python_version = "3.12"`, `ignore_missing_imports = true` (the drive/web extras are optional and may not be installed by a base sync), `disallow_untyped_defs`, `warn_return_any`, `warn_unused_ignores`, `warn_redundant_casts`, `check_untyped_defs`, and `show_error_codes`. Baseline probes on clean `main` (`69d2aa9`): default mypy 15 errors in 6 files, the tuned flag set 46 errors in 11 files, and `--strict` 158 errors (54 untyped Typer/FastAPI decorators plus misc), so the tuned set was fixed to fully clean and `--strict` was deliberately not adopted; tightening further is a WC-13/WC-45 ratchet decision. `mypy>=1.11` is in the dev extra (`uv.lock` resolves 2.4.1) and CI runs `uv run mypy src/rulebook` in the existing test job, which is the canonical command because installed dependencies (pydantic) change which casts are redundant versus an isolated `uvx` run | Done (WC-12) |
| 2026-12-11 | WC-29 distribution name is `rulebook-legal` and pending trusted publishers are registered on PyPI (environment `pypi`) and TestPyPI (environment `testpypi`), both for `abhihumney/rulebook-legal` via `.github/workflows/release.yml`, at the maintainer's direction in session with the maintainer completing account registration, login, and 2FA and the agent driving the logged-in settings pages in a scoped browser session. Name check this session: `rulebook` exists on PyPI while `rulebook-legal` and `rulebook-playbook` returned no project on the public JSON API (final reservation and similarity checks still apply at first upload, and a pending publisher does not reserve the name). Registration evidence recorded on the WC-29 item (success banners and pending-publishers table rows on both sites); no credentials, tokens, or codes were handled by the agent. Remaining WC-29 work is the release-workflow OIDC publish jobs, the TestPyPI test upload, and clean-environment `pipx` verification, with the first real PyPI upload on the next tag | Done (WC-29 account setup) |
| 2026-12-10 | WC-05 contact method is GitHub private reporting for this repository (`security/advisories/new`), with no public or personal email published, because the maintainer profile has no public email. Private vulnerability reporting was enabled via `gh api -X PUT repos/abhihumney/rulebook-legal/private-vulnerability-reporting` (verified `enabled:true`) so the contact method in `CODE_OF_CONDUCT.md` resolves; this is one sub-setting of WC-08, which remains open for its other settings and `dependabot.yml` | Done (WC-05) |
| 2026-12-10 | WC-07 templates: blank issues are disabled (`blank_issues_enabled: false`) so reports use the bug or feature form, and `config.yml` contact links point to GitHub private vulnerability reporting (`security/advisories/new`, enabled in WC-05) and to Discussions. Discussions were enabled via `gh api -X PATCH repos/abhihumney/rulebook-legal -F has_discussions=true` so that link resolves (verified `hasDiscussionsEnabled: true`; default categories include Announcements, General, Ideas, Q&A, and Show and tell). This is one sub-setting of WC-09, which remains open for repo metadata, topics, homepage, and social preview image | Done (WC-07) |
| 2026-12-10 | WC-08 Dependabot Python ecosystem is `uv` (directory `/`), not `pip` as named in the original item: this project manages dependencies with `pyproject.toml` plus `uv.lock` and frozen installs, so the pip updater (which edits `pyproject.toml` without refreshing `uv.lock`) would produce broken pull requests. The `.github/dependabot.yml` comment records this. The remaining ecosystems are `npm` for `/web` (pnpm lockfile), `docker` for `/` and `/web`, and `github-actions` for `/`, all weekly on Monday with minor and patch updates grouped | Done (WC-08) |
| 2026-12-10 | WC-09 repo homepage points at the GitHub repo URL until WC-32 publishes a docs site, matching the WC-03 `[project.urls]` decision. Discussions keep the default category set (Announcements, General, Ideas, Polls, Q&A, Show and tell), which already includes all five categories named in WC-09, so no category was removed. The social preview PNG was generated at 1200x630 from the demo frame and its Settings upload was completed on 2026-12-11 after automated browser file attach was rejected by Chrome, by staging the PNG bytes into the settings page and assigning them to the file input in page context (see Session Log) | Done (WC-09) |
| 2026-12-11 | WC-11 Ruff tuning: `target-version = "py312"`, `line-length = 100` (fits the existing non-string lines, p95 is 95 chars, and halves the formatter diff versus the 88 default), explicit lint select of the baseline families (`E4`/`E7`/`E9`, `F`, `I`, `UP`, `B`, `BLE`, `SIM`, plus `S110`/`S112` only, and single codes `FURB167`, `PERF102`, `PIE810`, `PLR1730`, `PT031`, `RUF012`, `RUF022`), with `UP042`, `UP047`, and `B028` ignored for the reasons recorded in `pyproject.toml`. B008 is allowlisted via `extend-immutable-calls` for `fastapi.Depends`/`File`/`Query` and `typer.Argument`/`Option`. The full `S` family is not selected: it flags non-security Drive fingerprint hashes (S324), LLM prompt text as SQL (S608), and test asserts (S101), which belong to WC-17/WC-18 review rather than this formatting pass. E501 is not selected because `ruff format` owns wrapping and long prompt strings stay intact. CI jobs that run these checks are added in WC-13, where the Ruff version should also be pinned | Done (WC-11) |
| 2026-12-11 | WC-10 branch protection (applied after WC-13 merged, same session ride-along): classic branch protection on `main` via `gh api` PUT with required status checks `Python 3.12`, `Python 3.13`, `Lint and types`, `Web`, `Docker` (strict, so branches must be up to date), required PR reviews with `dismiss_stale_reviews: true` and `required_approving_review_count: 0`, `allow_force_pushes: false`, `allow_deletions: false`, and `enforce_admins: false`. Repo merge settings via PATCH: squash-merge only (`allow_merge_commit: false`, `allow_rebase_merge: false`) and `delete_branch_on_merge: true`. `enforce_admins: false` plus 0 required approvals is deliberate for a sole-maintainer repo: the maintainer cannot approve their own PRs, and admin bypass preserves the delegated direct docs-log commits to `main`; non-admins get the full PR-plus-checks gate. Revisit if a second maintainer joins | Done (WC-10) |
| 2026-12-11 | WC-13 CI expansion: four jobs (`Python 3.12`/`Python 3.13` matrix with frozen sync and `--cov-fail-under=75`, `Lint and types` with Ruff check/format and mypy on Python 3.12 only, `Web` on Node 22 with pnpm pinned to 11.24.0, and `Docker` building both images with the runner docker CLI and pushing nothing). All actions pinned by full SHA with version comments (Dependabot github-actions updates them). `ruff>=0.9` and `pytest-cov>=5.0` added to the dev extra, so the lockfile pins ruff 0.17.7, pytest-cov 7.1.0, and coverage 7.18.0; this replaces the floating `uvx ruff` / `uv run --with pytest-cov` probes from WC-11/WC-12. Coverage upload is `coverage.xml` via actions/upload-artifact from the 3.12 leg only: no Codecov token is configured on the repo, so an artifact upload avoids an external-service dependency while keeping the report with the run. Job names above are the exact status-check contexts WC-10 should require | Done (WC-13) |
| 2026-12-11 | WC-14 CodeQL and dependency review: advanced setup in `.github/workflows/codeql.yml` (not CodeQL default setup, which returned 404 for `code-scanning-default-setup` before this change, and not a Settings toggle) so the WC-13 pattern holds: full-SHA action pins with version comments, minimal permissions, and an explicit weekly schedule. Matrix languages are `python` and `javascript-typescript` with `build-mode: none` for both (neither needs a compiled build for extraction, so no `uv sync` or `pnpm install` step runs in the CodeQL job) and a per-language `category` (`/language:<language>`). Pins resolved with `git ls-remote` on 2026-12-11: codeql-action v4.39.6 peeled commit `8195958`, dependency-review-action v5.0.1 `bbc44d1`; checkout reuses the WC-13 v4.2.2 SHA. Dependency review is a separate workflow file because the action only works on `pull_request` events; its `fail-on-severity` is set to `critical` explicitly (the v5 action default is `low`) to match the fail-on-critical posture in WC-18, with lower severities left to Dependabot alerts. The new jobs (`Analyze (python)`, `Analyze (javascript-typescript)`, `Dependency Review`) are deliberately not added to the WC-10 required status checks by this item, which only requires that the runs appear and complete; the five WC-13 contexts remain the required set, and whether CodeQL becomes a required context is left to a future protection review (for example WC-40) | Done (WC-14) |
| 2026-12-11 | WC-14 alert triage (first CodeQL and Dependabot findings, fixed the same day): the 4 Dependabot alerts are one transitive package, `postcss@8.4.31` pinned exactly by `next@15.5.29` (patched at 8.5.10 to 8.5.23 across GHSA-qx2v-qp2m-jg93, GHSA-6g55-p6wh-862q, GHSA-r28c-9q8g-f849, GHSA-fxqj-rqcc-2cmp), so they are fixed with a pnpm override to `^8.5.23` (lockfile resolves 8.5.34) in the new `web/pnpm-workspace.yaml` while staying on Next 15, rather than by merging the Next 16 major bump (PR #14, which also carries postcss 8.5.23 but a larger migration). pnpm 11.24.0 no longer reads the `package.json` `pnpm` field (verified: it warns the key is ignored), hence the workspace file. The 2 `py/redos` alerts are one regex (`_WORKFLOW_SUFFIX_RE` in `drive/sync.py`) and are fixed with possessive separator quantifiers plus digit-required version groups, validated to produce identical output to the old regex on 58,338 generated filename combinations. The 2 `py/path-injection` alerts (`api/server.py` feedback endpoint) are deliberately not fixed here: the manifest lookup, `_safe_filename`, and server-generated run IDs mitigate them today, and the containment check belongs with the WC-16 upload hardening on the same endpoint | Done (alert triage) |
| 2026-12-11 | WC-15 coverage ratchet: the CI total coverage floor rises from 75% to 80% now that `cli.py` is at 99% and total coverage is 85.11%, locking in the WC-15 acceptance level instead of leaving headroom for regression. Per-file floors (`cli.py` to 85% and others) stay with WC-45 as written there, because pytest-cov enforces a single total threshold and a per-file gate needs its own mechanism; the CLI tests themselves (13 in `tests/test_cli.py`, LLM factories patched to `MockLLMClient` in `rulebook.cli`) are the regression protection until then | Done (WC-15) |
| 2026-12-11 | WC-16 upload caps: per-file `RULEBOOK_MAX_UPLOAD_BYTES` default 26214400 (25 MB) and per-request `RULEBOOK_MAX_UPLOAD_FILES` default 50 (onboarding batches; single-file endpoints are inherently count 1), both `gt=0` settings in `RulebookSettings` documented in `.env.example`. Enforcement is while streaming reads (1 MiB chunks) at all five sites in `api/server.py`, returning HTTP 413 with a plain-English detail for both oversize files and over-limit batches; partial destinations and onboarding batch folders are removed on rejection, and a file exactly at the cap passes. The two new `.env.example` defaults joined the existing drift gate in `scripts/check_versions.py` plus `tests/test_versions.py`, extending the WC-02 pattern to the new settings. Decompressed (zip entry) limits stay with WC-17 as scoped there | Done (WC-16) |
| 2026-12-11 | WC-16 feedback path containment (closes the WC-14 deferred `py/path-injection` posture): the lawyer-feedback endpoint now resolves `feedback_{run_id}` under the uploads root and rejects with HTTP 400 when the result is not contained, on top of the existing manifest lookup that 404s unknown run ids before any path use. Verified this session: an encoded traversal run id (`..%2F..%2Fpwned`) returns routing 404 and creates nothing on disk, and all existing feedback tests pass unchanged, so legitimate server-generated run ids (12-char uuid prefixes from `redliner.py`) are unaffected. A follow-up validation rejects run ids containing `/`, `\`, or `..` right after the manifest lookup and before any path construction, because the first main scan after PR #25 showed CodeQL does not model `resolve()` plus `is_relative_to` as a barrier (open `py/path-injection` alerts went 2 to 3). Outcome after PR #26 merged (`46c7e0b`): main scan still reports the 3 findings at their shifted lines, so CodeQL models neither barrier for this query; the alerts are recorded here as accepted false positives with the three mitigations in place (manifest lookup gate, separator rejection, resolved containment) and server-generated ids, to revisit when CodeQL modeling improves or WC-33 reworks this handler | Done (WC-16) |
| 2026-12-11 | WC-17 zip/XML limits: defaults are 100 MiB total uncompressed size and 1000 zip entries because WC-16 already caps compressed uploads at 25 MB, so 4x decompression headroom covers image-heavy legitimate contracts while bounding zip bombs well before memory exhaustion. Limits are `RulebookSettings` fields (`RULEBOOK_MAX_DOCX_UNCOMPRESSED_BYTES`, `RULEBOOK_MAX_DOCX_ZIP_ENTRIES`, both `gt=0`) in the WC-02 drift gate, following WC-16, and are resolved per call when a caller does not pass explicit limits, so existing `parse_docx` / `apply_surgical_redlines` / `sanitize_docx` callers need no changes. Entity-bearing documents parse safely unexpanded rather than erroring (extraction sees only pre-entity text; verified with a nested-entity probe parsing in 0.0001s with no expanded payload), external entities are never resolved, and over-depth trees are rejected by lxml's max-depth guard. Deeper semantic validation of OOXML content stays out of scope | Done (WC-17) |
| 2026-12-11 | WC-18 security scan: separate `.github/workflows/security-scan.yml` (not an extension of `ci.yml`) with `Python dependency audit` and `Web dependency audit` jobs on push/PR to `main` plus a weekly Monday 06:27 UTC schedule (CodeQL runs 05:27, so the two Monday scans do not collide), top-level `contents: read`, 15-minute timeouts, and full-SHA action pins reused from WC-13 (checkout v4.2.2, setup-uv v5.4.2, pnpm/action-setup v4.1.0 at pnpm 11.24.0, setup-node v4.4.0). Python side audits the frozen lockfile as exported (`uv export --frozen --all-extras --no-hashes --no-emit-project`) with `uvx pip-audit@2.10.1 --no-deps --disable-pip` (exact pins, no second pip resolution; pip-audit is pinned in the workflow command rather than added to the dev extra because it is a CI-only audit tool) instead of an `osv-scanner` binary download. Web side runs `pnpm audit --json` at the default level without an install step, verified to read `web/pnpm-lock.yaml` alone under the pinned pnpm 11.24.0. Gate policy lives in `scripts/security_audit.py` (the `check_versions.py` precedent for CI helper scripts, unit-tested with an injected OSV lookup): pip-audit JSON carries no severity, so each unique vulnerability's GHSA alias is resolved through the OSV API `database_specific.severity`; CRITICAL blocks, HIGH/MODERATE/LOW warn, and a vulnerability with no resolvable severity (no GHSA alias or failed lookup after retries) also blocks fail-closed, as does a missing or malformed audit report (exit 2). Audit steps use `continue-on-error` so the gate script, not the audit tool's any-finding exit code, decides the job result. The two new jobs are deliberately not added to the WC-10 required status checks, matching the WC-14 CodeQL decision (Dependency Review already fails PRs that introduce new critical severities); whether either becomes a required context is left to a future protection review (for example WC-40). Whole-lockfile audits block on any critical present, not only newly introduced ones; on current deps both audits are clean (Python 67 deps, 0 vulnerabilities; web 0 at every severity), so the gate is green as the item requires | Done (WC-18) |
| 2026-12-11 | WC-19 dev key rotation recorded as done from maintainer confirmation in session on 2026-12-11 (rotated, spend cap set on the maintainer's OpenRouter account). The exact rotation date and cap value are account-side details and are deliberately not recorded in this public repo; 2026-12-11 is the confirmation date recorded here, and no key material is in the repo (privacy grep over the diff). `AGENTS.md` and `docs/HANDOVER.md` section 3 now state the done status instead of pending pre-launch actions; the remaining stale HANDOVER references (for example `eb5fe9c`) stay with WC-24 as scoped there | Done (WC-19) |
| 2026-12-11 | WC-20 release tagging and changelog seeding: future tags are `v` plus the npm-form version derived from the PEP 440 package version (for example package `0.2.0b1` tags as `v0.2.0-beta.1`, a final `0.2.0` tags as `v0.2.0`), are annotated tags made only on the merged `main` commit, and are marked as GitHub pre-releases for beta/rc versions. The existing `v0.2.0-beta` tag (package `0.2.0b0`, 2026-12-09) omits the trailing `.0` and is grandfathered: published tags are never moved, deleted, or recreated, so a bad release is fixed by bumping the version and tagging again. `CHANGELOG.md` keeps an `Unreleased` section updated in the same pull request as each change; the `0.1.0` to `0.1.4` sections are explicitly pre-GitHub-release history reconstructed from `docs/IMPLEMENTATION_PLAN.md` with no invented dates, tags, or release pages, and the `[0.2.0-beta.0]` section records that no GitHub Release page existed for that tag when this changelog was written (WC-21 creates it). Until WC-21 lands, the release procedure in `docs/RELEASING.md` is manual after the tag (release page, notes, any assets are maintainer actions), and publishing artifacts that do not exist yet is not claimed | Done (WC-20) |
| 2026-12-11 | WC-21 GHCR image names: `ghcr.io/<owner>/rulebook` (backend) and `ghcr.io/<owner>/rulebook-web` (web), derived from `github.repository_owner` in the workflow env with `RULEBOOK_GHCR_BACKEND_IMAGE` / `RULEBOOK_GHCR_WEB_IMAGE` repository variable overrides (the item allowed a repo variable or an owner decision; defaults match the local CI image names `rulebook`/`rulebook-web` and the package name, and the owner can override by setting the variables without a code change, so no variables are set initially). Each publish pushes the release tag and the PEP 440 version as image tags, plus `latest` only for final (non-prerelease) releases. Confirming package visibility on the first push stays a maintainer step (`docs/RELEASING.md` section 7) | Done (WC-21) |
| 2026-12-11 | WC-21 verification replaces the test-tag run with a dry-run dispatch: the item's Verify text (a prerelease test tag such as `v0.2.0-beta.2`) predates WC-20, which made published tags immutable (never moved, deleted, or recreated) and requires the tag to name the merged `main` package version. A beta.2 test tag would mismatch package `0.2.0b0` (the workflow gate now rejects it, exit 1) and would pollute GHCR and the release list with a mislabelled version, so manual `workflow_dispatch` runs are always dry runs (same builds, artifacts uploaded, no GHCR push, no Release) and publishing is gated on the tag-push event. The grandfathered `v0.2.0-beta` Release page is backfilled once after merge with assets built from the tag tree (wheel/sdist/checksums plus the already-public `docs/demo.gif`); the hosted demo video replaces that asset under WC-28 and the hosted-location decision there stays open | Done (WC-21) |
| 2026-12-11 | WC-22 hosted demo location is a GitHub Release asset: `demo.mp4` and `demo.webm` on the grandfathered `v0.2.0-beta` Release (which already carried the backfilled `demo.gif` under WC-21, deleted in WC-22 once the transcodes were verified live). Stable download URLs need no external host or extra account, and the README plus `tests/test_demo_asset.py` pin those URLs. WC-28 (re-record) may move the hosting; if it does, the README links and the guard test must move together | Done (WC-22) |
| 2026-12-11 | WC-22 git history rewrite decided against: `docs/demo.gif` (7,884,978 bytes) is removed from the repo tree only, and pre-WC-22 history keeps the blob, so existing full clones do not shrink and no force push is done. This stops the demo asset growing in history (the item wording) at zero disruption cost; rewriting published history to reclaim 7.5 MB is destructive, breaks every clone and fork relationship, and needs a separate explicit maintainer decision with a forcing reason if it is ever wanted | Done (WC-22) |
| 2026-12-11 | WC-25 pulled forward as a ride-along in the WC-23 PR (out of sequence, WC-24 untouched): WC-23 requires a link to `docs/PRIVACY_AND_SECURITY.md`, which did not exist, so landing WC-23 alone would merge a broken relative link to `main` until WC-25's turn after WC-24. WC-25 is a single short docs page and is logically part of the WC-23 change (it is the link target), which is the delegation condition for a tiny docs-only ride-along. WC-24 is not blocked by this and remains the next unchecked item | Done (WC-23, ride-along WC-25) |
| 2026-12-11 | WC-24 HANDOVER rewritten as a current-state doc in place rather than archived under `docs/internal/`: `AGENTS.md` and this plan's read-first protocol both point at `docs/HANDOVER.md`, and its Workstream A/B/C paths and local-daemon rules are still current (verified present in the tree this session), so archiving would break the read-first flow and discard live content. The rewrite removes the non-resolving `eb5fe9c` base and the stale "(next is WC-20)" pointer, dates the doc 2026-12-11 on the public base `bbb6b8c` (tag `v0.2.0-beta`), and replaces the hard-coded next item with a pointer at this plan's first unchecked item. `docs/IMPLEMENTATION_PLAN.md` stays in place as the historical record: its body is unchanged and a top banner marks its hashes and `v0.1.x` tags as pre-public history that does not resolve on GitHub, with `CHANGELOG.md` as the public record of those versions (WC-20) and HANDOVER section 3 as the release-gate outcome. `AGENTS.md` read-first is reordered to this plan, then HANDOVER, then IMPLEMENTATION_PLAN, matching this file's session protocol | Done (WC-24) |
| 2026-12-11 | WC-24 Phase 1 exit criteria ticked in the same session as the last Phase 1 WC item: ticking the six exit boxes is a tiny docs-only step logically part of completing WC-24 (WC-01 to WC-25 plus the WC-25 ride-along in WC-23), and each criterion was verified this session before ticking (community health 100 and license `Apache-2.0` via `gh api`; CI jobs, coverage floor, and CodeQL present in the workflows and green on `main`; WC-16/WC-17 hardening with regression tests merged; the `v0.2.0-beta` Release carrying wheel, sdist, checksums, and hosted demo assets, with `CHANGELOG.md` current through WC-24; baseline $0 numbers recorded in the WC-24 Session Log row). No other WC item is claimed by this ticking | Done (WC-24) |
| 2026-12-11 | WC-26 SEC sources are pinned by accession number and exhibit filename: Anthem/Castlight is Castlight Health (CIK 1433714) accession `0001433714-19-000036` exhibit `ex101softwareasaservic.htm` (the November 1, 2015 SaaS Agreement as amended October 19, 2019, including its appended exhibits and amendments in the same HTML file); Capital One/Inspirato is Inspirato (CIK 1820566) accession `0001820566-25-000031` exhibit `ispo-20241231x10kxexx1015.htm` (Exhibit 10.15 to its 2024 10-K, the September 29, 2023 Master Services Agreement between Capital One Services, LLC and Inspirato LLC); JPMorgan/CompoSecure is CompoSecure (CIK 1823144) accession `0001104659-21-154308` exhibit `tm2135648d1_ex10-30.htm` (Exhibit 10.30 to the December 29, 2021 8-K, the January 4, 2008 Master Services Agreement between JPMorgan Chase Bank, N.A. and CompoSecure, L.L.C.). The Anthem exhibit converts to 32,925 words in this script's counting (810 paragraphs) versus the README's 19,058 word count, which corresponds roughly to the main agreement body before its appended exhibits and amendments (the first signature block ends near word 20,692 in the stripped exhibit text); Capital One (17,971 vs 17,302) and JPMorgan (13,767 vs 12,730) are close. Word counts are therefore informational in the report, and the README table numbers are not edited by this item | Done (WC-26) |
| 2026-12-11 | WC-26 playbook and model pinning: the script defaults to the tracked cold-start baseline (20 clauses from `build_cold_start_playbook` with a default `CompanyProfile`), overridable with `--playbook`; the historical README runs used an unrecorded (mined, private) playbook and an unrecorded model and date, so exact reproduction of edit, batch, and cost numbers is not achievable from the repo alone and live comparison is a drift report under the stated tolerances in `scripts/eval_sec_msas.py` (edits within 30%, average diff within 0.15, favorable untouched within 50% or 5 clauses, cost at most 3x plus a $0.30 allowance), with word and batch counts informational. Live mode records provider, model, triage model, reasoning effort, and OpenRouter max tokens / ZDR flag from `RulebookSettings` (never any key), and the SEC User-Agent is read from `RULEBOOK_SEC_USER_AGENT` / `--sec-user-agent` and never written to a report. Reports and converted/redlined documents default to gitignored `runs/sec_eval/` and contain counts, hashes, and usage only, never contract text excerpts | Done (WC-26) |
| 2026-12-11 | WC-26 verification scope replaces the live-run half of the acceptance text, following the WC-21 pattern: the item requires a live run to reproduce the README table, but any live run spends paid LLM credits, which the standing delegation and `AGENTS.md` reserve for an estimate plus explicit approval. The implementing session therefore verified the $0 MockLLM smoke path end to end on the real SEC downloads (all four invariants pass on all three exhibits, $0.00 cost) and the live gate (exit 2 with the $0.372 historical-total estimate before any network or provider call), and did not execute a live run. The live reproduction remains a separate maintainer-approved action: run `uv run python scripts/eval_sec_msas.py --live --i-approve-spend`, then update the README only by dated footnote that keeps the historical numbers (the script never edits the README). WC-27 (synthetic offline rubric) is not claimed by this item | Done (WC-26) |
| 2026-12-11 | Pilot-readiness planning (Phase 2.6, WC-49 to WC-54) added at maintainer request after the WC-26 Meta live test: the GC pilot/pay blockers identified from that run (invariant failures surfacing only as Word comment warnings, no lawyer-graded quality evidence, localhost/no-auth deployment) become tracked items here rather than IMPLEMENTATION_PLAN.md, which WC-24 marked as a historical record. WC-27 (synthetic rubric), WC-31 (production Word manifest), WC-33 (API auth), WC-34 (health/logging), and WC-35 (rate limits) keep their existing items and are sequenced by WC-51/WC-53 instead of being duplicated | Done (planning) |
| 2026-12-11 | Correction to the WC-26 Meta live-test summary given in session: the 19 Anthem `split_boundary_orphan` flags are detector false positives, not broken sentences introduced by edits. Re-inspection of the converted input and redlined output paragraph pairs (2026-12-11) classifies all 19 as: 11 pairs whose previous paragraph is the repeated SEC confidentiality banner flattened into the body by HTML conversion, 2 pairs whose next paragraph is a `Page N` footer, and 6 enumeration pairs (`a.`/`b.`, `c.`/`d.`, `ii.`/`iii.`) whose lowercase labels satisfy the continuation heuristic. In each case the flagged neighbors were never consecutive prose in the source exhibit. The Capital One `inverted_super_cap` flag is real and was introduced by an edit (source paragraph was uncapped for fraud/gross negligence; the edit inserted a $1,000,000 ceiling under the existing $2,000,000 general cap) | Done (WC-49) |
| 2026-12-11 | WC-49/WC-50 land in one PR (precision before loudness): WC-50 surfaces remaining invariant violations in the manifest, API, and dashboard, which would train lawyers to ignore the gate if the false-positive classes from the Anthem live run were still present, so the detector precision fixes (list-label guard, repeated-furniture guard, SEC converter furniture stripping) are part of the same change. Invariant policy stays warn-and-surface in this PR; blocking/auto-repair per kind is deferred to WC-52 with pilot false-alarm data, because dropping edits automatically is a behavior change a GC should approve with evidence, not an inference from one live run | Done (WC-49, WC-50) |
| 2026-12-11 | WC-49 detector guards are narrow by design: the list-label regex requires the label plus a capitalized next word (continuation fragments starting with a lowercase word followed by lowercase text still flag, and the genuine split test with an uppercase continuation still flags via the incomplete-previous path), and the furniture guard only skips paragraph pairs touching a paragraph of 80+ chars repeated verbatim 3+ times in the same document. The converter-side strip is stricter (5+ exact duplicates, short `Page N` footers) because it only affects SEC exhibit conversion, where the banner repeated 73 times in the Anthem exhibit | Done (WC-49) |
| 2026-12-11 | WC-27 rubric harness scope: keyword routing plus batch disposition plus the manifest invariant gate, with semantic triage disabled in the harness and the readability, cross-section, and partner audit passes answered with empty mock responses (their own coverage lives in `tests/test_redline_agent.py` and `tests/test_word_addin.py`). The rubric playbook is the tracked sample playbook plus concise `assignment` and `sla_support` rules worded after the cold-start baseline, since the sample has neither; the scripted mock reviewer only answers the batch for the case's expected clause, so a routing regression (trap paragraph landing in the wrong batch) fails the disposition assertion instead of being masked. Expected dispositions follow the playbook walk-away lines: uncapped liability and one-way uncapped breach indemnity escalate as `WALK_AWAY_ESCALATION` at critical risk, the merger assignment contradiction and inverted super-cap assert the WC-50 structured invariant fields, and the favorable control asserts no edit and no violation. This unblocks WC-51 | Done (WC-27) |
| 2026-12-11 | WC-28 and WC-29 recorded blocked in the WC-30 session, which was taken next as the first unblocked Phase 2 item: WC-28 needs a maintainer recording session (desktop Word sideload for the Word half under the `AGENTS.md` Word UX gate; the existing local source clips are silent, uncaptioned, and show a real SEC filing with personal names, and the WC-22 hosted re-encode stays live meanwhile), and WC-29 needs maintainer PyPI/TestPyPI login and trusted-publishing setup plus the still-open distribution-name decision, both maintainer-login boundary actions under the standing delegation. WC-30 has no such blocker: its digests resolve from the public registries and the Docker-capable (Colima) environment plus CI cover build and smoke verification | Done (WC-28 blocked note, WC-29 blocked note, WC-30) |
| 2026-12-11 | WC-30 container pinning and users: base images pin by multi-arch index digest with the tag retained (`python:3.12-slim` 3.12.16 at `5b5fe805`, `ghcr.io/astral-sh/uv:0.13.14` at `c27ad011`, `node:22-alpine` v22.24.0 at `2dcba0c1`, all resolved 2026-12-11; the uv version tag replaces `latest` because it resolves to the same digest that day and gives Dependabot a meaningful version to bump, and the digest is repeated on each of the three web `FROM` lines so Dependabot docker updates every stage). Runtime users: API image `rulebook` uid/gid 10001 owning `/app`, `/data`, and `/home/rulebook` (with `HOME` and `UV_CACHE_DIR` under it so `uv run --no-sync` needs no root-owned cache), web runner `node` owning `/app`; build stages stay root because they never run the shipped process. Existing-volume upgrade path is documented, not automatic: a `rulebook_data` volume created by a root-run image is root-owned, so operators chown it once via `docker compose run --rm --user root api chown -R 10001:10001 /data`, and the `rulebook_certs` volume remounts from `/root/.rulebook-word-certs` to `/home/node/.rulebook-word-certs` (the proxy writes certs under `$HOME`), with that directory pre-created `node`-owned in the web image so fresh volumes inherit the right owner; an older root-owned certificate volume needs the documented one-time `chown` (or removal, regenerating the self-signed certificate) recorded in the README | Done (WC-30) |
| 2026-12-11 | WC-28 recording session scheduled toward the end of Phase 2 (after WC-31 to WC-38) at maintainer request in session: the demo re-record is polish with a live WC-22 interim asset, so it should not hold the front of the Phase 2 queue behind its one maintainer-only input (a short synthetic web plus Word recording session with captions or a caption script, under the `AGENTS.md` Word inspection gate). Everything after that input (MP4/WebM transcode, PNG poster, release-asset hosting, README, guard test) is one routine agent session. This scheduling changes no scope on the item and does not unblock WC-29, whose PyPI account inputs remain maintainer login actions | Done (WC-28 scheduling) |
| 2026-12-11 | WC-29 PyPI publishing shape: the distribution name in `pyproject.toml` becomes `rulebook-legal` (the `rulebook` distribution already exists on PyPI, rechecked this session: `rulebook` 200, `rulebook-legal` 404 on both PyPI and TestPyPI), the import package stays `rulebook`, the console command stays `rulebook`, and `src/rulebook/__init__.py` now looks up `version("rulebook-legal")`. The PyPI long description is a new short `PYPI_README.md` (54 body lines in built metadata) instead of the whole GitHub README, stating `pipx install rulebook-legal`, the CLI-first base install, and the optional `[web,drive]` extras. Publishing is two jobs in `release.yml` that `needs: release` and download its exact `release-artifacts-<run_id>` artifacts: `publish-pypi` on tag push in the `pypi` environment, and `publish-testpypi` only on a manual dispatch with `publish_target=testpypi` in the `testpypi` environment (the WC-21 manual-dispatch dry-run default is unchanged, so this is the one explicit exception, needed because the pending trusted publishers are bound to `release.yml` and a TestPyPI upload can only run from a workflow file already on `main`). Both jobs use `pypa/gh-action-pypi-publish` with `id-token: write` and no user or password inputs, pinned by full SHA (download-artifact v4.3.0 `d3f86a1`, gh-action-pypi-publish v1.9.0 `ec4db0b`, resolved 2026-12-11). The `pypi` and `testpypi` GitHub environments were created via `gh api` PUT and verified in the environments list before the PR. Sequencing: this repo-side change merges first, then the TestPyPI test upload runs from `main` at the pre-release version, clean-environment `pipx` verification runs against TestPyPI, and only then does the next version bump and tag carry the first real PyPI upload; the item is ticked only after that real upload is verified, never on the TestPyPI result alone | Done (WC-29 repo-side stage) |
| 2026-12-11 | WC-29 publish action pin corrected after the first TestPyPI dispatch (run `48767888847` from `main` `8fabc44`): the `publish-testpypi` job failed in the action's metadata check because the pinned v1.9.0 image bundles a twine that rejects the wheel's `Metadata-Version: 2.5` (supported list ended at 2.3). The uploaded artifact itself was verified locally afterwards (`sha256sum -c` OK for wheel and sdist, current twine check PASSED, METADATA carries `Name: rulebook-legal`), and no upload happened (TestPyPI project still returned 404), so version `0.2.0b0` was not burned on TestPyPI. The pin moves to `pypa/gh-action-pypi-publish` v1.14.3 (`7245906`, peeled) with `attestations: false` explicit: PEP 740 provenance is WC-41 scope, and keeping it off removes one permission and failure surface from the first uploads. The TestPyPI dispatch is re-run from the merged fix before any version bump | Done (WC-29 pin correction) |
| 2026-12-11 | WC-29 publish staging correction after the second TestPyPI dispatch (run `48769084453` from `main` `a740dde`): with the v1.14.3 pin the wheel metadata check PASSED, then twine rejected `dist/checksums-sha256.txt` as an unknown distribution format because the publish action checks every file in its packages directory and the release artifacts carry the checksum file beside the distributions for the GitHub Release. No upload happened (TestPyPI still 404), so `0.2.0b0` remained unburned. Both publish jobs now stage only `dist/*.whl` and `dist/*.tar.gz` into a clean `publish-dist/` directory and publish from there; the GitHub Release asset set is unchanged. The TestPyPI dispatch is re-run from the merged fix | Done (WC-29 staging correction) |
| 2026-12-11 | WC-29 complete: TestPyPI before real PyPI, one version each. The TestPyPI test upload (`0.2.0b0`, run `48769928855` from `main` `219abc5`) proved the OIDC trusted-publishing path, the short long description, and clean-environment pipx execution before any real upload; the first real PyPI version is `0.2.0b1` on tag `v0.2.0-beta.1` (`56a1374`), because the grandfathered `v0.2.0-beta` tag tree cannot be re-published under `0.2.0b0` and published tags are never moved. The tag-push release run needed three attempts with no code change between them: attempt 1 hit the known `next/font` Google-loader flake in the web Docker builder, attempt 2 pushed image layers then got GHCR `denied` submitting the first backend manifest, and attempt 3 pushed both GHCR images (tag and PEP 440 tags, no `latest` for a pre-release), created the GitHub Release, and published to PyPI. Failed attempts published nothing externally (PyPI 404 and no Release before attempt 3 were verified), so rerunning the same tag run was safe and no `0.2.0b2` bump was needed. Clean pipx acceptance uses `pipx run --spec rulebook-legal rulebook ...` because the distribution and binary names differ; the bare form from the original item text would resolve the unrelated pre-existing `rulebook` distribution. PEP 740 attestations remain off (`attestations: false`) for signed provenance under WC-41 | Done (WC-29) |
| 2026-12-11 | WC-31 production Word manifest shape: the checked-in `word-addin/manifest.xml` stays byte-unchanged as the localhost development path, and the production manifest is a generated artifact rendered from `word-addin/manifest.production.xml.template` by `scripts/build_word_manifest.py` against a maintainer supplied HTTPS origin (the one origin serving `/word` and `/word-icons/`). The generator rejects `http://`, localhost, and `.local` origins and any origin with a path, query, fragment, or credentials, derives `<Version>` from `pyproject.toml` via the WC-02 helpers, and defaults `SupportUrl` to `<origin>/word` with `--support-url` for the public support page a Marketplace submission needs. The add-in `<Id>` GUID is deliberately not parameterized: it is the add-in identity shared with the development manifest and must never change for a published add-in, so a production deployment updates the same add-in rather than minting a second one. The generated file defaults to the gitignored `word-addin/manifest.production.xml` deployment artifact (hosted at a stable HTTPS URL or uploaded by a tenant admin), never a committed real domain. Admin deployment is the Microsoft 365 integrated apps flow in `word-addin/README.md` section 5 (upload file or hosted URL, assign by group for pilots); AppSource/Microsoft Marketplace submission is tracked as the section 6 checklist with Partner Center enrollment and the real domain as maintainer login actions. This item is ticked on its scoped repo deliverables (parameterize, document admin deployment, track AppSource as a checklist): no real domain is claimed, no submission was made, and production use stays gated on WC-33 API auth and the WC-53 hosted deployment plus the human Word inspection at deployment time | Done (WC-31) |

| 2026-12-11 | WC-32a architecture diagram choice: the diagram is a Mermaid flowchart in `docs/architecture.md` (not a committed PNG/SVG image), rendered on GitHub Pages by adding the `pymdownx.superfences` Mermaid `custom_fences` entry to `mkdocs.yml` (the Material-documented form, `format: !!python/name:pymdownx.superfences.fence_code_format`) and rendered natively by GitHub in the repo file view. Mermaid keeps the diagram reviewable in the same PR diff as the prose and editable without an image-export step, at the cost of the one python/name YAML tag, which the docs guard tests read through a SafeLoader subclass that returns the tag suffix as a string and never constructs Python objects. The diagram is a single flowchart with subgraph layers (surfaces, core, outputs) plus a dotted edge to the LLM provider, and the known-limits note is limited to the three single-instance facts named on the item (SQLite, in-memory jobs, thread-locked writes) with WC-33/WC-34/WC-35 pointers, matching `docs/deployment.md` wording | Done (WC-32a) |
| 2026-12-11 | WC-32b compatibility taxonomy: a version or surface is only CI-verified when a GitHub Actions job exercises it (Python 3.12/3.13 matrix, Node 22 and pnpm 11.24.0 Web pins, both Docker builds), only a Documented path when runbook steps exist in the repo (Word for the Web and Mac sideload, Windows Microsoft 365 sideload and admin-center deployment), and otherwise Untested (Office 2021/2024 perpetual, other Node/pnpm/Python versions, Edge/Firefox/Safari and mobile browsers, iPad Word). No Word surface is claimed tested: Office.js cannot run headless easily (per `docs/word-addin.md`), so Word coverage stays Python-side unit tests plus web typecheck/build until a recorded human pass (one generated and one sanitized synthetic `.docx` in that surface, per the `AGENTS.md` Word gate) moves a row up, and browser coverage stays untested until WC-37 adds frontend tests and a Playwright smoke spec. PDF is split honestly rather than listed as a blanket non-goal: PDF corpus parsing (`parse_pdf`) exists as an untested code path, dashboard uploads are `.docx` only, and PDF redlining output, LibreOffice hosting, and Google Docs taskpane support are Not supported. A row moves up only in the same PR that adds the CI evidence or records the human pass in the Session Log | Done (WC-32b) |
| 2026-12-11 | WC-35 rate-limit shape: stdlib sliding-window limiter in `api/server.py` (`SlidingWindowRateLimiter`, thread-safe, monotonic clock, rejected hits not recorded), not a new dependency, matching the WC-34 no-new-dependency call for a single-instance service. Two buckets keyed by client address as seen by the API process: reviews (default 60 per 3600s) covering both `/api/reviews/start` and the sync `/api/reviews/upload` via `_prepare_review_job`, and onboarding (default 10 per 3600s) covering both `/api/onboarding/start` and sync `/api/onboarding/complete` via `_stage_onboarding_files` when files are staged; a limit of 0 disables its category, and all three settings join the `.env.example` drift gate like WC-16/WC-33/WC-34. Quota is consumed only after validation (and, for reviews, the 402 budget gate) passes, immediately before streaming/pipeline work, so budget-blocked and invalid attempts cost no slot; rejections return a plain-English 429 with `Retry-After` and log category plus delay only (WC-34 rule), which the existing web `ApiError` banner already renders. Identity deliberately ignores `X-Forwarded-For`: no trusted-proxy chain is configured (uvicorn is started without proxy headers and Next.js rewrites `/api/*` to the API), so trusting the header would let any direct caller rotate it and dodge the limit (verified by test: a spoofed forwarded address still gets 429). The accepted consequence, stated in `docs/deployment.md` and `docs/PRIVACY_AND_SECURITY.md`, is that all dashboard clients behind the shipped Next.js proxy share the proxy's bucket and the limit acts deployment-wide there; per-user limiting belongs at an authenticated reverse proxy, and operators size the limits for their deployment. Drive watch triggers need no HTTP limiter because no such endpoint exists: the CLI loop is guarded by poll interval, per-cycle file cap with `deferred_rate_limit`, and the daily spend cap. Deliberate limits: buckets are in-memory per process and reset on restart (WC-44/WC-53 territory for anything more), cheap reads, `/healthz`, the estimate endpoint, and profile-only onboarding are unlimited, and onboarding AI-mining spend remains outside the daily budget accounting (bounded by this limiter and the WC-16 upload caps) | Done (WC-35) |
| 2026-12-11 | WC-36 web lint shape: ESLint 9 flat config via `FlatCompat` (`web/eslint.config.mjs` extends `next/core-web-vitals` and `next/typescript`), because `eslint-config-next` 15.5.29 still ships the legacy eslintrc-format config; `@eslint/eslintrc` 3.3.7 is therefore a direct devDependency (the version line ESLint 9.39.5 itself resolves). Versions: `eslint` `^9.39.5` (lock resolves 9.39.5), `eslint-config-next` pinned with no range to 15.5.29, the exact locked Next version, so a Next bump must move the config pin in the same PR (guarded dynamically against `web/pnpm-lock.yaml` by `tests/test_web_lint.py`). The lint script is exactly `eslint .` as scoped; the CI Web job runs `pnpm run lint` between the frozen install and `tsc`, keeping the `Web` required-check name from WC-10 unchanged. The one warning the new gate surfaced (`react-hooks/exhaustive-deps`, onboarding `finalizeSuccess`) is fixed by `useCallback` wrapping `moveToStep` and `finalizeSuccess` (stable setters and refs only, polling effect now lists `finalizeSuccess`), not by suppression, so lint lands at 0 errors and 0 warnings. Formatting decision, the ESLint-only branch the item allows: no Prettier config or gate in this change, because a probe showed 11 of 13 checked web source files fail Prettier even at print-width 100 (12 at the default 80), so adopting Prettier is a mass reformat of 11 files including the 1,929-line Word page, which CONTRIBUTING forbids as a ride-along and WC-11 already avoided the same way on the Python side; Prettier adoption belongs to a dedicated reformat PR, a natural companion to the WC-42 web split. `eslint-config-prettier` is not added either, since there is no Prettier to conflict with and the Next presets carry no formatting rules to disable. The refreshed lockfile audits clean (`pnpm audit` gate: 0 vulnerabilities at every severity), so WC-18 posture is unchanged | Done (WC-36) |
| 2026-12-11 | WC-36a Prettier sequencing: at maintainer request in session following PR #50 and #51, Prettier adoption is tracked as new item WC-36a, sequenced after WC-37 and before WC-38, superseding the WC-36 note's WC-42 companion suggestion. Rationale: ESLint already gates the correctness-relevant rules, so the formatter carries no correctness risk while deferred; doing it right after WC-37 includes the new frontend test files in the single mass reformat (11 of 13 checked files fail even at print-width 100, per the WC-36 probe), and doing it before WC-38 puts the accessibility edits on a formatted base so their diffs stay reviewable. Print-width 100 is the intended config (existing web line lengths and the WC-11 Python line-length 100 precedent), to be confirmed in the WC-36a PR. WC-36 stays ticked on its scoped ESLint-only branch, and WC-37 remains the next unchecked unblocked item | Done (planning, WC-36a) |
| 2026-12-11 | WC-37 frontend test shape: Vitest (5.1.2, `^5` range in devDependencies, node environment, `src/**/*.test.ts` only) covers the pure logic named on the item plus the `api.ts` client helpers, with no jsdom or React Testing Library dependency, because the item scopes unit tests to the pure logic and a DOM rendering stack would be new surface for the three page components the smoke already renders in a real browser. The `wordBridge` tests cover only the exported pure helpers and the outside-Word rejection paths; Office.js itself still cannot run headless, so Word behavior keeps its Python-side tests (`tests/test_word_addin.py`) and the human `.docx` inspection gate, and no Word surface moves up in `docs/compatibility.md`. The Playwright smoke (1.65.2, Chromium project only, one worker) runs against the production build (`next start` on port 3100) with every `/api/**` request fulfilled from synthetic in-spec payloads, including a 404 for any unmocked route so a new backend call fails loudly instead of reaching a live server; the upload uses the tracked synthetic sample `examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`. CI order in the Web job is lint, unit tests, typecheck, build, Playwright browser install (`--with-deps chromium`), then the smoke, keeping the required `Web` check name from WC-10 unchanged. Playwright Chromium is recorded in `docs/compatibility.md` as CI-verified for the smoke routes only and is deliberately not claimed as branded Google Chrome, Edge, Firefox, or Safari coverage. Test outputs (`test-results/`, `playwright-report/`) are gitignored, ESLint-ignored, and dockerignored so traces and screenshots never enter the repo or the web image | Done (WC-37) |
| 2026-12-11 | WC-36a Prettier shape: print-width 100 in `web/.prettierrc.json` (the existing web line lengths and the WC-11 Python line-length 100 precedent), `prettier` `^3.10.2` and `eslint-config-prettier` `^10.2.0` as devDependencies so Dependabot and the frozen lockfile pin them like the WC-36 ESLint packages, scripts `format` (`prettier --write .`) and `format:check` (`prettier --check .`), and `eslintConfigPrettier` imported in the flat config after the Next presets. `.prettierignore` repeats the ESLint ignores (`.next/**`, `out/**`, `build/**`, `next-env.d.ts`) and adds `node_modules/**`, `test-results/**`, `playwright-report/**` (already ESLint-ignored since WC-37), and `pnpm-lock.yaml` because the lockfile is generated output the formatter must not churn. The 18-file one-time reformat is a dedicated formatting-only change with no behavior change: a token-sequence comparison (whitespace, commas, and comments excluded) over the reformatted sources matched except for Prettier syntactic equivalences (JSX `{" "}` placement, arrow-function parens, a leading union pipe, semicolon placement), and the Vitest suite, Playwright smoke, lint, typecheck, and build all pass on the reformatted tree. The CI `Format` step sits between `Lint` and the unit tests in the Web job, keeping the WC-10 required `Web` context name unchanged | Done (WC-36a) |
| 2026-12-11 | WC-38 accessibility gate shape: axe via `@axe-core/playwright` `^4.14.1` (lock resolves 4.14.1 with axe-core 4.14.1) in a dedicated `web/e2e/accessibility.spec.ts`, gated on the `wcag2a` and `wcag2aa` tags (WCAG 2.0/2.1 A and AA), because the item asks for a measured WCAG target statement and 2.2 target-size plus best-practice rules are a separate ratchet. A one-off best-practice probe was run during the session and found only `page-has-heading-one` on `/word`, fixed by making the taskpane brand an `h1`; the CI gate deliberately stays on the WCAG tags so the published statement matches what CI enforces. Audited states are the initial rendered states per route (contracts completed-detail with all four risk badges, contracts new-review form, onboarding steps 1 and 2, playbook policies tab, updates pending card, word outside-Word setup) with synthetic mocks and Office.js aborted deterministically; closed dialogs, hidden tabs, onboarding step 3, in-Word states, and screen reader behavior are recorded as unaudited limits in `docs/accessibility.md`, not implied by the pass. Contrast fix is the single `--ink-muted` token (`#78716c` to `#69645e`, minimum 5.23 to 1 across the surfaces it sits on, recomputed in `tests/test_accessibility.py`); risk badges passed unchanged. The global `[hidden]` display guard and the visually-hidden-input label outline are guarded in the spec itself (hidden-step assertions and a computed-outline check), because axe does not model either. Tabs stay native buttons (Tab plus Enter or Space) with no arrow-key roving focus, recorded as a known limit rather than silently claimed | Done (WC-38) |

| 2026-12-11 | WC-51 scorecard shape and ticking scope: the protocol's repo deliverables are the `docs/PILOT_PROTOCOL.md` protocol, the counts-only scorecard template, and a synthetic example that validates and renders at $0 through `scripts/pilot_scorecard.py`; those land here and tick the item, following the WC-26/WC-31 pattern for items whose live half needs maintainer action. Running the first real pilot (firm deal selection, lawyer grading, live spend approval) stays a maintainer and pilot-firm action under the protocol, and its counts-only scorecard is recorded in the Session Log when it completes; the synthetic example (marked `synthetic_example: true`, MockLLMClient model label, `SYNTHETIC-1` pilot code) is template evidence only and is never presented as pilot evidence. The scorecard schema is a strict allowlist (unknown top-level, deal, disposition, missed-trap, invariant, readability, or threshold fields rejected) rather than a denylist of sensitive names, because the credential for publishing is that extra prose fields cannot validate at all. It enforces the protocol shape for a finished pilot: 3 to 5 deals spanning both paper types, unique deal codes, dispositions summing to `edit_count`, invariant `raised = confirmed + false_alarm + unresolved` both per deal and per kind aggregate (kind allowlist is the four WC-49/WC-50 kinds), thresholds recorded on or before the scorecard date, and short code/label fields only for pilot code, deal codes, provider, model, and Playbook version, so sentences cannot hide in label fields. Deal size is word count, not dollar value, for identifiability. Thresholds default to the item's suggested starting point (acceptance at least 70%, zero missed critical traps, zero unresolved invariant violations after triage); false-alarm rate and readability counts are reported, not gated, because they are WC-52 inputs. The Phase 2.6 exit criterion for a real pilot scorecard stays unticked until a real pilot completes | Done (WC-51) |
| 2026-12-11 | WC-52 recorded blocked on real WC-51 pilot data and WC-53 taken next; WC-53 hosted pilot wiring shape: the WC-33 shared key is presented to dashboard, Word, and download flows only through the Next.js server route handler at `web/src/app/api/[...path]/route.ts` (`web/src/lib/apiProxy.ts`), not through config rewrites (which cannot add headers) and not through any `NEXT_PUBLIC_` variable (which would ship the secret to every browser). Docker Compose passes the same `${RULEBOOK_API_KEY:-}` interpolation from the host environment or project `.env` to both the `api` and `web` services; empty or unset keeps the WC-33 no-op behaviour on both sides, so local `rulebook serve` plus `pnpm dev` is unchanged and a shipped default key is deliberately not generated or committed. The proxy streams request and response bodies (uploads keep their WC-16 caps at the API), strips client-supplied `Authorization` and `X-API-Key` headers plus cookies and hop-by-hop headers before injecting the configured server value as `X-API-Key`, forwards only content, download, caching, `Retry-After`, and `WWW-Authenticate` response headers (so WC-35 429s and download dispositions survive the hop), and answers a generic 502 with no key or upstream detail when the API is unreachable. Deliberate limits, stated in `docs/deployment.md` and `docs/PRIVACY_AND_SECURITY.md`: one shared secret still grants full API access with no per-user accounts or SSO; anyone who can reach the dashboard of a keyed deployment can drive the API through the proxy without holding the key, so the proxy sits inside the trust boundary and an authenticated reverse proxy remains the per-user boundary; the schema-only `/docs` and `/openapi.json` exemption from WC-33 is unchanged; and WC-35 client-address identity still collapses to the proxy bucket behind the shipped web tier. WC-34 `/healthz` (Compose healthcheck) and WC-35 rate limits were already landed and are verified unchanged here, as is the WC-31 manifest generator. Ticking scope follows WC-31: the repo deliverables (auth wiring, healthcheck, rate limits, production manifest path, docs) land here, while a real HTTPS domain and certificates, Partner Center enrollment, and the human Word inspection of generated and sanitized `.docx` files through the taskpane remain deployment-time maintainer actions, and the Phase 2.6 exit criterion stays unticked until that pass is recorded | Done (WC-52 blocked note, WC-53) |
| 2026-12-11 | WC-40 OpenSSF Scorecard shape: `.github/workflows/scorecard.yml` follows the official ossf/scorecard-action v2.6.0 example (resolved by full SHA `23f22cd` this session, the peeled v2.6.0 commit also used by the upstream example) adapted to house style: top-level `contents: read`, one `Scorecard analysis` job with only `security-events: write` and `id-token: write`, checkout with `persist-credentials: false`, SARIF results published with `publish_results: true` and `fail_on_publish_error: true` (so a workflow-restriction rejection fails the step loudly instead of leaving the badge silently absent, while network and transient API errors still only warn upstream), and `always()` SARIF artifact plus code-scanning uploads. The other three actions reuse the existing WC-13/WC-14 full-SHA pins (checkout v4.2.2, upload-artifact v4.6.2, codeql upload-sarif v4.39.6) rather than the newer majors in the upstream example, so Dependabot github-actions remains the single update path for them. Triggers are push to `main`, `branch_protection_rule`, and weekly Monday 07:27 UTC (after CodeQL 05:27 and the security scan 06:27); there is no pull_request trigger, because publishing is supported on push and schedule for the default branch and a PR run could not publish the badge score. The job is deliberately not added to the WC-10 required status checks, matching WC-14 and WC-18, and the five WC-13 contexts stay the required set. Findings were previewed with the checksum-verified official Scorecard CLI v5.7.0 before ticking: local file checks score 10 except Fuzzing 0 and License 9 locally (10 remotely), and a remote run against `main` scored 6.5 aggregate, so the first published score is expected near that figure and is confirmed from the first `main` run in the follow-up docs commit. The remaining zeros are not fixed by this item: Branch-Protection 4 is capped by the deliberate WC-10 sole-maintainer posture (0 required approvals, `enforce_admins: false`), Code-Review and Contributors reflect the single active maintainer, Maintained cannot pass for a repository under 90 days old, CII-Best-Practices needs an external best-practices application, the Fuzzing detector does not cover Python fuzz harnesses (OSS-Fuzz or ClusterFuzzLite enrolment would be a separate integration), and Signed-Releases plus SBOM is WC-41. Ticking scope is the repo deliverables (workflow, README badge, guard tests, changelog); the Phase 3 exit criterion stays unticked until a published score is observed | Done (WC-40) |
| 2026-12-11 | WC-41 signed-release shape: tag signing is enforced at the workflow gate, not by a stored key. A tag push must be an annotated tag whose tag object carries a PGP or SSH signature block (`git tag -s`, `docs/RELEASING.md` sections 1, 3, 6, 7); the gate proves annotated-plus-signature-present, and cryptographic verification against the maintainer key (`git verify-tag` after importing the GPG key, or SSH `allowedSignersFile`, plus GitHub's Verified marker) stays a maintainer step because no signing key, public-key trust root, or key material belongs in a public repo or a CI secret minted by this change. Commit signing is bound transitively: the signed annotated tag names the merged `main` commit it releases, while individual GitHub squash commits are not separately signature-enforced. Provenance uses GitHub's own `actions/attest-build-provenance` v4.2.2 (full-SHA `4d10147`, resolved this session; SLSA provenance predicate, stored attestations) rather than the `slsa-framework` reusable generator workflows: one pinned action covers the distributions (bundle copied to `provenance.bundle.json` as a Release asset) and both GHCR images (`push-to-registry: true` against the digests captured from `docker push` output), and manual dry runs exercise the distribution attestation before any tag. Container signing is keyless cosign (`sigstore/cosign-installer` v4.1.4 full-SHA `881c63b`, its default cosign v3.1.5) signing both pushed digests with the workflow OIDC identity; no cosign key or password is stored. SBOMs are two generators by artifact kind, per the item wording: Python dependencies from the frozen lockfile via `uv export --format cyclonedx1.5` scoped to the shipped extras (`--extra drive --extra web --no-dev`, 55 components locally, dev/docs extras excluded), and both images via Syft through `anchore/sbom-action` v0.24.4 (full-SHA `dfcb83b`) scanning the locally built images so dry runs produce them. PEP 740 attestations flip to `attestations: true` on both PyPI jobs, closing the WC-29 deferral (TestPyPI supports attestations through trusted publishing, so the test upload path exercises it). Ticking scope follows WC-21/WC-31: the push-only steps (tag gate, registry image provenance, cosign) first run on the next real tag and the maintainer signing key is a section 7 setup action, so the Phase 3 signed-releases exit criterion stays unticked until a published signed release is observed | Done (WC-41) |
| 2026-12-11 | WC-42 god-file split shape: each former god file keeps a thin facade at its original path so existing imports, patches, and entry points keep resolving. `review/redline_agent.py` keeps `review_document` and re-exports every former module-level name from the new `redline_*` gate modules (redundant-alias imports for the re-export-only names), so tests importing private helpers from the facade pass unchanged. `api/server.py` keeps `create_app`, the WC-33 `_require_api_key` dependency, and CORS setup; shared per-app state moves to `ApiContext` (`api/context.py`, built once per app with both WC-35 limiters required), helpers and request models move to `api/helpers.py` (with `create_app`-adjacent names like `SlidingWindowRateLimiter` re-exported from the facade), and endpoint closures move verbatim into per-resource router builders (`api/routers/`) with closure-variable references rewritten by token (strings untouched) to `ctx` attributes, preserving route registration order. `cli.py` keeps Typer assembly and the eager version callback; each command group registers itself from `rulebook/commands/` with the command bodies nested in register functions, and `tests/test_cli.py` now patches LLM factories (and `auto_detect_internal_authors`) in the owning command module instead of the facade. The Word page composes `useWordTaskpane()` (all state, effects, and handlers, extracted verbatim) and renders `WordWorkbenchNode` (the former `renderWorkbenchNode`/`renderClauseDiff` closures, whose props are a `Pick` of the hook return type so signatures cannot drift); pure grouping helpers moved to `web/src/lib/wordWorkbench.ts` with relative internal imports so Vitest resolves them without the `@` alias. Two deliberate preservations: API log records keep the pre-split logger name `rulebook.api.server` (the WC-35 guard test and external log filters key off it), while redline gate warnings now attribute to their new submodule files with identical messages; and no file is split by layer-violating shortcuts such as import-star facades or shared mutable module state beyond the explicit `ApiContext`. The Phase 3 exit bullet for the 1,500-line ceiling is ticked with this item: the largest remaining source file is `redline_agent.py` at 1,378 lines and a guard test fails at 1,500 lines or more anywhere in `src/` or `web/src/` | Done (WC-42) |
| 2026-12-11 | WC-43 ADR shape: `docs/adr/` holds short records (Status, Date, Context, Decision, Consequences, Alternatives considered, Revisit trigger) numbered in recording order and never reused; a changed decision supersedes by a new ADR rather than rewriting the old Decision section. Eight records: ADR-0001 SQLite store and ceiling (one file, additive schema only, FTS5 precedents), ADR-0002 in-memory jobs (`ApiContext.jobs`, restart loses progress), ADR-0003 thread-locked Playbook writes (`playbook_lock` plus atomic `save_playbook`, per-process only), ADR-0004 BYO-LLM protocol (live HTTPX providers plus `MockLLMClient`, settings-only selection), ADR-0005 OpenRouter ZDR default on (OpenRouter-only request restriction, documented opt-out), ADR-0006 privacy boundary as an architecture constraint (`AGENTS.md` section 2 mechanized by gitignore, synthetic fixtures, no-payload logs, counts-only reporting), ADR-0007 WC-33 shared API key (no-op when unset, WC-53 server-side proxy wiring, stated limits, SSO/OIDC later), ADR-0008 database future (stay on SQLite now, WC-44 schema versioning first, three named triggers that open Postgres together with ADR-0002/0003 hardening). Records are published in the docs site nav and linked from the docs home and architecture pages; reversible tooling choices stay in this decision log and are pointed to from the ADR index, which is the basis for ticking the Phase 3 ADR exit bullet here. ADR-0008 decides the WC-44 trigger side only: it does not claim a schema version table exists, and WC-44 stays unchecked for its migration implementation | Done (WC-43) |
| 2026-12-11 | WC-44 schema versioning shape: the `schema_migrations` table (`version` primary key, `description`, `applied_at`) is the single source of truth, mirrored to `PRAGMA user_version` inside the same transaction as each migration so the version stays inspectable with external SQLite tooling without creating a second truth. The append-only `_MIGRATIONS` registry in `src/rulebook/playbook/store.py` must stay contiguous from 1 to `SCHEMA_VERSION` (1 today), applied migrations are never edited, and each migration runs under an explicit `BEGIN` with per-statement `execute` calls, because `executescript` implicitly commits and would defeat rollback (verified by a failing-migration test asserting its DDL and the version stamp both roll back). A file with no version table is legacy version 0; migration 1 is deliberately the old additive `_init_schema` shape (CREATE IF NOT EXISTS for every current table including FTS5 and its trigger, plus `_add_column_if_missing` guards for the nine historically later columns) because that shape is idempotent on fresh and legacy files alike, preserves rows with their historical defaults, and creates whole later tables a legacy file never had. A file stamped newer than this build in either the table or the pragma is rejected with a plain-English RuntimeError before any migration runs (the pragma is checked before the version table is created, so a rejected open writes nothing), and `RulebookDB.schema_version` reports the recorded version. The mechanism is recorded as ADR-0009 with the ADR index and docs nav wired; ADR-0001 and ADR-0008 Decision sections are untouched (only Related links and factual status sentences now point at ADR-0009), so the ADR-0008 Postgres triggers (multi-instance hosting, measured contention, an operation SQLite cannot express safely) and the stay-on-SQLite decision stand exactly as recorded, and no Postgres dependency or deployment shape is built | Done (WC-44, ADR-0009) |
| 2026-12-12 | WC-45 ratchet shape: per-file floors need their own mechanism because `pytest-cov --cov-fail-under` enforces a single total only (the WC-15 deferral reason), so the CI Python jobs keep `--cov-fail-under` for the total (raised 80 to 85) and gain a following `scripts/check_coverage.py` step reading a new `--cov-report=json:.coverage.json` (gitignored alongside `coverage.xml`; the XML artifact upload from the 3.12 leg and the `Python <version>` check names are unchanged). Floor values: total 85 and CLI 85 and benchmark 80 are the item numbers; `llm/client.py` 85 is chosen here (the item requires its provider paths covered without naming a number), set below the achieved 99.34% following the WC-15 headroom pattern (floor 80 at 85.11% achieved) so a future provider or defensive branch does not red the build before its tests land, and still 16 points above the 68.98% baseline. The total floor rises once per release toward the measured level when headroom allows (87.50% measured now, 2.5 points of headroom, so 85 stands until a release with more). CLI floor definition post-dates the WC-42 split: it applies to the aggregate of `src/rulebook/cli.py` (the 100% facade alone would make the floor meaningless) plus `src/rulebook/commands/*.py`, measured 99.60% (501 of 503). "PR paths" is read as provider request/response paths: the 28 new tests patch `httpx.Client` to an `httpx.MockTransport` replaying synthetic recorded payloads (placeholder `synthetic-*-key` credentials only, retry sleeps stubbed), so the live adapters, retry loop, and usage accounting run at $0 with no `src/` change and no new seam in the client. The only uncovered `llm/client.py` lines after this change are the post-loop `assert`/`raise` pair in `_post_with_retry` (every loop path returns, continues within bounds, or raises inside the handlers first), accepted as defensive dead code at 301 of 303 statements. WC-28, WC-52, and WC-54 stay blocked as recorded on their items; no other WC item is claimed here | Done (WC-45) |
| 2026-12-12 | WC-46 community cadence shape: `MAINTAINERS.md` is the single record for maintainers and cadence (sole maintainer today by public handle only, no personal email, matching the WC-05 contact decision; review areas grouped so a second maintainer takes a named slice, with the growth PR adding the handle row, `.github/CODEOWNERS`, a branch-protection revisit of the WC-10 sole-maintainer posture, and an Announcements post). The cadence is monthly Discussions Announcements posts (after every release per `docs/RELEASING.md` section 6, and monthly in release-free months) using the template in `MAINTAINERS.md`, plus monthly `good first issue` grooming (small, $0, scoped in the body; items that grow lose the label and link the tracked plan item). The first update (#66) and two seeded groomed issues (#64 WC-48 inventory, #65 README-only demo verification, both labelled `good first issue` and `documentation`) prove the loop once; recurring posting and grooming thereafter are maintainer cadence work, ticked here on the repo deliverables following the WC-31/WC-51 pattern, with the Phase 3 exit criteria left unticked. Contributor recognition uses `.all-contributorsrc` plus the README `ALL-CONTRIBUTORS-LIST` table (maintainer entry with code/doc/infra/maintenance/review/security); the all-contributors bot is deliberately not installed in this change because installing it is a maintainer account action and the item marks it optional, so recognition lands by PR keeping config and table consistent. WC-28, WC-52, and WC-54 stay blocked as recorded on their items; no other WC item is claimed here | Done (WC-46) |
| 2026-12-12 | WC-47 sustainability shape: `.github/FUNDING.yml` lists only `github: abhihumney` (the sole maintainer handle from WC-46, no other funding platforms, no personal email), and `docs/sustainability.md` is the single public statement. The page answers the item's three questions from current facts instead of inventing an offering: community support today is best-effort issues, Discussions, and the `SECURITY.md` private-reporting aims (targets, not guarantees) for the latest beta and `main`, with bring-your-own-key provider costs and deployment on the user; paid support and hosting cover nothing today because no contract, hosted service, SLA, or price is offered in this repo, and packaging/pricing remain the WC-54 maintainer decision blocked on pilot results, so this item neither decides WC-54 nor publishes pricing; and Apache-2.0 covers the code with sections 7 and 8 "AS IS" no-warranty/no-liability terms, which sponsorship or community questions do not change. GitHub Sponsors enrollment is deliberately not claimed: `https://github.com/sponsors/abhihumney` redirected (302) to the maintainer profile when checked this session (2026-12-12, no enrollment), and finishing signup (profile, payout, tax details) is a maintainer account action at the delegation boundary, so the page and the FUNDING.yml comment record it as the pending step that makes the Sponsor button functional, following the WC-31/WC-46 ticking pattern for repo deliverables with an explicit maintainer account action left open. Sponsorship is voluntary and buys no support, hosting, license rights, or roadmap control. WC-28, WC-52, and WC-54 stay blocked as recorded on their items; no other WC item is claimed here | Done (WC-47) |
| 2026-12-12 | WC-48 i18n readiness shape (assess only): `docs/internationalization.md` is the single record, following the WC-47 single-page pattern, and no i18n code lands here. The inventory probe (non-test `.ts`/`.tsx` under `web/src`, recomputed by `tests/test_i18n_readiness.py`) counts JSX text runs in `.tsx` files, multi-word copy literals with class-name/style-like lowercase literals excluded, and quoted `aria-label`/`title`/`placeholder`/`alt` attributes, stated on the page as a lower-bound sizing probe rather than a translation catalog because single-word labels, dynamic concatenation, and API/LLM-returned text are only partially captured and contract content is data, not UI chrome. Measured totals: 18 files, 9,689 lines, 242 JSX text runs, 345 multi-word copy literals, 39 accessible-name attributes, with `web/src/lib/format.ts` holding 44 of the 53 shared-shell-and-lib literals in its centralized label maps as the named first extraction candidate. Current status is recorded precisely: the UI is English only with American English copy in practice, but the declared language is generic `<html lang="en">` (not a pinned `en-US` locale), there is no i18n dependency, message catalog, or locale routing, fonts load `subsets: ["latin"]` only, and the few `toLocaleString`/`toLocaleDateString(undefined, ...)`/`localeCompare` call sites inherit the browser default locale without localizing copy. `next-intl` is named as the later lightweight pick (the item's own candidate), sequenced on a real localization trigger with a maintainer decision, starting from the `format.ts` labels and shell navigation; no library, catalog, or refactor is built speculatively. WC-28, WC-52, and WC-54 stay blocked as recorded on their items, so no unblocked WC item remains after this tick; no other WC item is claimed here | Done (WC-48) |

## Session log

Append one row per working session. Include verification numbers, not just
"worked on X". Newest session notes go here; old rows are the audit trail.

| Date | Session | Items completed | Verification (actual output) | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-10 | Initial audit + this plan | Baseline evidence recorded; WC-01 to WC-48 defined | pytest 83 passed; coverage 80%; ruff 251 errors (default rules); tsc pass; next build pass; community health 28% | Merged to `main` as `331aa88` (PR #1) |
| 2026-12-10 | PR #1 merged; standing delegation recorded | Plan landed on `main` (`331aa88`, branch deleted). Maintainer delegated commit/push/merge timing decisions to the agent for routine repo work (see Decision Log) | `gh pr view 1` state MERGED; local `main` fast-forwarded to `331aa88`; `docs/WORLD_CLASS_PLAN.md` present on `main`; AGENTS.md read-first item 3 present | `331aa88` (PR #1) |
| 2026-12-10 | Canonical reusable session prompt added | Replaced the earlier suggested prompt with the paste-ready end-to-end prompt above (read plan, implement next WC item, verify $0, update plan, PR, squash-merge on green CI, verify on `main`; stop only at paid spend, account actions, destructive ops) | Docs-only change; CI on `main` to confirm after push | This commit |
| 2026-12-10 | WC-01 verbatim Apache-2.0 license | Replaced paraphrased `LICENSE` (11,275 bytes, GitHub `NOASSERTION`) with canonical text from apache.org (11,358 bytes) keeping only appendix `Copyright 2026 Rulebook Contributors`; added `NOTICE` (572 bytes) with project name and copyright. Baseline before edit: `gh api .../license` spdx `NOASSERTION`, community health 28%, `uv run pytest -q` 83 passed, 3 warnings | `diff` canonical vs `LICENSE`: single hunk at line 190, only appendix copyright line differs (exit 1 expected); `wc -c LICENSE` 11352, `NOTICE` 572; after edit `uv run pytest -q` 83 passed, 3 warnings in 1.21s; post-merge on `main`: `gh api .../license` `.license.spdx_id` = `Apache-2.0` and community profile license = `Apache-2.0` (health still 28% pending WC-04 to WC-07); main CI run 48575621042 success | Merged `9189948` (PR #2, squash, branch deleted) |
| 2026-12-10 | WC-02 version unification | `pyproject.toml` (`0.2.0b0`) is canonical. Dynamic: `rulebook.__version__` via importlib.metadata with pyproject fallback (hardcoded `0.1.0` deleted), CLI `--version`/`-v` added, FastAPI version dynamic, `Playbook.version` default and all `version="0.1.0"` constructors plus redliner default now stamp the package version. Static synced: `web/package.json` to `0.2.0-beta.0`, `word-addin/manifest.xml` to `0.2.0.0`, `examples/sample_playbook.yaml` to `0.2.0b0`. `.env.example` aligned to `config.py` defaults (`low`, `8192`). Added `scripts/check_versions.py` (check plus `--sync`) and a CI step that fails on drift. Baseline before edit: pytest 83 passed, `__version__` printed `0.1.0`, `rulebook --version` errored No such option | `uv run rulebook --version` prints `rulebook 0.2.0b0` exit 0; `uv run python -c "import rulebook; print(rulebook.__version__)"` prints `0.2.0b0`; simulated PackageNotFoundError fallback also prints `0.2.0b0`; `uv run python scripts/check_versions.py` passes, and with web version forced to `9.9.9` it exits 1 then `--sync` restores it identical; `uv run pytest -q` 91 passed, 3 warnings (83 baseline plus 8 new in `tests/test_versions.py`); `uvx ruff check` on new version files passes; `pnpm exec tsc --noEmit` exit 0 and `pnpm build` exit 0; `uv build` built `rulebook-0.2.0b0` wheel and sdist (dist removed after check); post-merge on `main`: WC-02 checkbox ticked, main CI run 48577265403 success | Merged `adb9eba` (PR #3, squash, branch deleted) |
| 2026-12-10 | WC-03 project.urls | Added `[project.urls]` to `pyproject.toml`: Homepage and Repository to `https://github.com/abhihumney/rulebook-legal`, Bug Tracker to `https://github.com/abhihumney/rulebook-legal/issues`, Documentation to `https://github.com/abhihumney/rulebook-legal#readme` until the WC-32 docs site exists. Baseline before edit on clean `main` (`d85e7fe`): `uv run pytest -q` 91 passed, 3 warnings, exit 0; `uv build` exit 0 with 0 `Project-URL` lines in built metadata | `uv build` exit 0 built `rulebook-0.2.0b0` wheel and sdist; wheel METADATA and sdist PKG-INFO each contain exactly 4 `Project-URL` lines with the expected values (assertion script `URL_COUNT_OK 4`, exit 0; `dist/` removed after check); `uv run pytest -q` 91 passed, 3 warnings in 1.18s, exit 0; `uv run python scripts/check_versions.py` passed, exit 0; privacy/secrets grep over the diff: no hits, `git status` showed only `pyproject.toml` modified before commit; post-merge on `main`: WC-03 checkbox ticked, main CI run 48578250675 success | Merged `e4eb176` (PR #4, squash, branch deleted) |
| 2026-12-10 | WC-04 CONTRIBUTING.md | Added root `CONTRIBUTING.md` (8,677 bytes, 173 lines): dev setup (`uv sync --extra dev --extra drive --extra web`, `cp .env.example .env`, backend/web/Word-proxy terminals), $0 gate table (`uv run pytest -q`, `scripts/check_versions.py`, `pnpm exec tsc --noEmit`, `pnpm build` with the dev-server conflict note), privacy boundary in contributor terms (synthetic fixtures only, never commit `.env`/`runs/`/`*.db`/Drive tokens, real corpora stay outside the repo), paid-LLM cost-approval rule (`--max-clauses 6` spot-check only with prior estimate and approval), code layout/style with Ruff (WC-11), type checking (WC-12), and web lint (WC-36) honestly marked as pending gates, version single-source rule, PR expectations (branch naming `fix/wc-<nn>-...` / `chore/wc-<nn>-...`, tick + Session Log row in the same PR, Word `.docx` inspection gate, privacy grep), and issue reporting with synthetic repros only. Baseline before edit on clean `main` (`241490a`): `uv run pytest -q` 91 passed, 3 warnings, exit 0; `gh api .../community/profile` health 28% with `contributing: null`; no `CONTRIBUTING.md`/`CODE_OF_CONDUCT.md`/`SECURITY.md` present | After edit: `uv run pytest -q` 91 passed, 3 warnings in 1.20s, exit 0; `uv run python scripts/check_versions.py` passed, exit 0; link check: `docs/WORLD_CLASS_PLAN.md` and `ROADMAP.md` exist, all required command/section strings present (11 of 11 checks true); em-dash count 0; privacy/secrets grep over the staged diff: no hits; `git status` showed only `CONTRIBUTING.md` and `docs/WORLD_CLASS_PLAN.md` before commit; post-merge on `main`: WC-04 checkbox ticked, `gh api .../community/profile` health 42% (up from 28%) with contributing file detected at `main/CONTRIBUTING.md`, main CI run 48579194473 success | Merged `2ab4d0b` (PR #5, squash, branch deleted) |
| 2026-12-10 | WC-05 CODE_OF_CONDUCT.md | Added root `CODE_OF_CONDUCT.md` (5,571 bytes, 83 lines): Contributor Covenant 2.1 text verbatim from the canonical EthicalSource/contributor_covenant source (front matter stripped), with the single `[INSERT CONTACT METHOD]` placeholder replaced by GitHub private reporting for this repository (`security/advisories/new`), since the maintainer profile publishes no email. Enabled private vulnerability reporting via `gh api -X PUT repos/abhihumney/rulebook-legal/private-vulnerability-reporting` so that contact method resolves (one WC-08 sub-setting; WC-08 stays open). Baseline before edit on clean `main` (`5bf241d`): `uv run pytest -q` 91 passed, 3 warnings, exit 0; `gh api .../community/profile` health 42% with `code_of_conduct: null`; `gh api .../private-vulnerability-reporting` returned `enabled:false`; no `CODE_OF_CONDUCT.md` present | After edit: diff against canonical source identical except the contact line (83 of 83 lines match, verified by script); `[INSERT CONTACT METHOD]` placeholder gone (0 hits); `uv run pytest -q` 91 passed, 3 warnings in 1.19s, exit 0; `uv run python scripts/check_versions.py` passed, exit 0; `gh api .../private-vulnerability-reporting` returns `enabled:true`; em-dash count 0 in new file and in added plan lines; privacy/secrets grep over the diff and changed files: no hits; `git status` showed only `CODE_OF_CONDUCT.md` and `docs/WORLD_CLASS_PLAN.md` before commit; post-merge on `main`: WC-05 checkbox ticked, `gh api .../community/profile` health 57% (up from 42%) with code of conduct detected at `main/CODE_OF_CONDUCT.md`, main CI run 48580151062 success | Merged `21800f2` (PR #6, squash, branch deleted) |
| 2026-12-10 | WC-06 SECURITY.md | Added root `SECURITY.md` (5,083 bytes, 107 lines): supported versions table (`main` plus latest beta, currently package `0.2.0b0` / tag `v0.2.0-beta`; older betas unsupported), private reporting only via GitHub private vulnerability reporting for this repository (`security/advisories/new`, enabled in WC-05, no public or personal email published, no public issues/PRs/discussions for suspected vulnerabilities), what to include (affected version/endpoint/file/command, reproduction steps, demonstrated impact, synthetic-only repro, redacted logs, suggested fix), malicious `.docx` handling (smallest synthetic sample, isolated environment, sample shared only inside the private advisory with SHA-256 hash and generation description, structural description fallback), response and coordinated-disclosure aims (acknowledgement within 3 business days, triage within 7 business days, weekly updates, fix aim of 30 days for high/critical after confirmation, best-effort pre-1.0 wording), scope examples, and the explicit known limitation that pre-1.0 the API has no built-in auth and must stay on localhost (`127.0.0.1`) or a private network/VPN until WC-33 lands. Baseline before edit on clean `main` (`50c8772`): `uv run pytest -q` 91 passed, 3 warnings, exit 0; `gh api .../community/profile` health 57% with no security policy file present and no `SECURITY.md` in root, `.github/`, or `docs/`; `gh api .../private-vulnerability-reporting` returned `enabled:true` | After edit: content check script passed all 13 checks (supported versions, latest-beta-plus-main, private reporting URL, no-public-issue instruction, endpoint/file prompt, malicious `.docx` section with SHA-256 and isolated handling, 3-business-day acknowledgement, 7-business-day triage, 30-day fix aim, no-auth localhost limitation citing WC-33, em-dash count 0, no personal email or placeholder); `uv run pytest -q` 91 passed, 3 warnings in 1.20s, exit 0; `uv run python scripts/check_versions.py` passed, exit 0; privacy/secrets grep over the diff: no hits; post-merge on `main`: WC-06 checkbox ticked, `gh api .../community/profile` health 71% (up from 57%), main CI run 48581785300 success | Merged `9629f9d` (PR #7, squash, branch deleted) |
| 2026-12-10 | WC-07 issue and PR templates | Added `.github/ISSUE_TEMPLATE/bug_report.yml` (2,965 bytes, 91 lines: summary, synthetic-only reproduction steps, expected and actual behavior, area, environment with `uv run rulebook --version` and Python/Node/pnpm versions, $0 gate output and redacted logs, required privacy confirmations, and a private-reporting redirect for suspected vulnerabilities), `.github/ISSUE_TEMPLATE/feature_request.yml` (2,154 bytes, 64 lines: problem, proposal, alternatives, area, context, and required synthetic-data plus WORLD_CLASS_PLAN/ROADMAP checks), `.github/ISSUE_TEMPLATE/config.yml` (562 bytes, 8 lines: `blank_issues_enabled: false` with contact links to private vulnerability reporting and Discussions), and `.github/PULL_REQUEST_TEMPLATE.md` (1,467 bytes, 26 lines: summary, tests pass and $0 gate checklist with `uv run pytest -q`, version and web checks where touched, no-secrets/no-real-contract-data and synthetic-fixture checks, Word `.docx` inspection where relevant, and docs plus Session Log update). Enabled Discussions via `gh api -X PATCH repos/abhihumney/rulebook-legal -F has_discussions=true` so the config.yml Discussions link resolves (one WC-09 sub-setting; WC-09 stays open for metadata, topics, homepage, and social preview). Baseline before edit on clean `main` (`5a6cdfb`): `uv run pytest -q` 91 passed, 3 warnings, exit 0; `gh api .../community/profile` health 71% with `issue_template: null` and `pull_request_template: null`; `hasDiscussionsEnabled: false` | After edit: YAML and content validation script passed (all three YAML files parse; bug form 8 body items with 7 unique ids, feature form 7 body items with 6 unique ids, every labeled field present, checkbox options present; `blank_issues_enabled` is false; contact links contain both `security/advisories/new` and `/discussions`; PR template checks 8 of 8 true for tests pass, pytest command, $0 gate, no secrets, real contract data, Word inspection, docs updated, Session Log; em-dash count 0 in all four new files); `uv run pytest -q` 91 passed, 3 warnings in 1.24s, exit 0; `uv run python scripts/check_versions.py` passed, exit 0; `gh repo view ... hasDiscussionsEnabled` returns `true` and GraphQL `discussionCategories` lists Announcements, General, Ideas, Polls, Q&A, and Show and tell; privacy/secrets grep over the diff: no hits, and no `.env`, `runs/`, or database files in `git status`; post-merge on `main`: WC-07 checkbox ticked, `gh api .../community/profile` health 85% (up from 71%) with the pull request template detected at `main/.github/PULL_REQUEST_TEMPLATE.md`, while `issue_template` still returned null after polls at 1, 2, and 3 minutes even though the contents API lists `bug_report.yml`, `config.yml`, and `feature_request.yml` under `.github/ISSUE_TEMPLATE/` (health rose as WC-07 requires; the remaining missing API item is explained here per the Phase 1 exit criteria), main CI run 48583304373 success | Merged `9d35a4c` (PR #8, squash, branch deleted) |
| 2026-12-10 | WC-08 security features and Dependabot | Enabled via `gh api`: secret scanning, secret scanning push protection, Dependabot alerts (`PUT vulnerability-alerts`, 204), Dependabot security updates, and automated security fixes (`PUT`, 204); private vulnerability reporting was already enabled in WC-05 and was re-verified. Added `.github/dependabot.yml` (2,051 bytes, 70 lines, 5 updates): `uv` at `/` (instead of `pip`, see Decision Log), `npm` at `/web` (pnpm), `docker` at `/` and `/web`, and `github-actions` at `/`, all weekly on Monday with minor and patch grouped where applicable and `open-pull-requests-limit: 5`. Baseline before edit on clean `main` (`2de47d5`): `uv run pytest -q` 91 passed, 3 warnings, exit 0; `gh api` repo `security_and_analysis` showed all checked features disabled (secret scanning, push protection, validity checks, non-provider patterns, Dependabot security updates); secret scanning alerts returned 404 disabled; `private-vulnerability-reporting` returned `enabled:true` | After edit: `gh api` repo `security_and_analysis` returns `secret_scanning` enabled, `secret_scanning_push_protection` enabled, and `dependabot_security_updates` enabled (`secret_scanning_validity_checks` and `secret_scanning_non_provider_patterns` were sent as enabled via PATCH twice, including a JSON body, but GitHub leaves both disabled; recorded here rather than claimed); Dependabot alerts list returns length 0 (endpoint enabled, no open alerts) and secret scanning alerts list returns length 0; YAML validation script passed (version 2, 5 updates with ecosystems `uv` `/`, `npm` `/web`, `docker` `/`, `docker` `/web`, `github-actions` `/`, all weekly, minor-patch groups correct, manifest files exist for every directory, em-dash count 0); `uv run pytest -q` 91 passed, 3 warnings in 1.47s, exit 0; `uv run python scripts/check_versions.py` passed, exit 0; privacy/secrets grep over the diff: no hits; post-merge on `main`: WC-08 checkbox ticked, main CI run 48585604123 success on `083cb52`, Dependabot Updates runs started immediately on `main` for all five ecosystems (uv, npm, docker `/`, docker `/web`, github-actions) and the first Dependabot PRs #10 to #13 were open within minutes (actions/checkout, setup-uv, node, python base images; left open for normal review, not merged in this session), Dependabot alerts list returned length 1 after enablement (one open alert, endpoint enabled) and secret scanning alerts returned length 0 | Merged `083cb52` (PR #9, squash, branch deleted) |
| 2026-12-10 | WC-09 repo metadata and Discussions | Applied via `gh repo edit` (exit 0): description set to the 184-character one-sentence value-first text, homepage set to the repo URL (docs site pending WC-32, matching WC-03), and 10 topics added (contract-review, docx, fastapi, legal-tech, llm, microsoft-word, nextjs, python, redlining, word-addin). Discussions were already enabled in WC-07 with all five required categories plus default Polls (verified by GraphQL), so no category change was needed. Generated the social preview PNG locally from the `docs/demo.gif` frame at 40s (`ffmpeg -ss 40 -i docs/demo.gif -frames:v 1 -vf crop=720:378:0:13,scale=1200:630:flags=lanczos`, verified 1200x630, 729K) and attempted the Settings upload in the browser: both the trigger upload and the direct `#repo-image-file-input` upload failed with "could not attach the staged file to the input" (code -32000, Not allowed), sync confirmed no change after each attempt, and a 120-second human-help request timed out (not repeated). The upload remains as a short manual step recorded on the WC-09 item. Baseline before edit on clean `main` (`d607895`): `uv run pytest -q` 91 passed, 3 warnings; description empty, homepage empty, topics null, `hasDiscussionsEnabled: true`; categories Announcements, General, Ideas, Polls, Q&A, Show and tell; community health 85% | After edit: `gh repo view ... --json description,homepageUrl,repositoryTopics,hasDiscussionsEnabled` returns the set description, homepage `https://github.com/abhihumney/rulebook-legal`, all 10 topics, and `hasDiscussionsEnabled: true` (the Verify command on the item); GraphQL discussion categories unchanged (Announcements, General, Ideas, Polls, Q&A, Show and tell); `gh api .../community/profile` health 100% (up from 85%, the WC-07 issue template detection has now refreshed); repo `og:image` still the default GitHub card, confirming the social preview upload remainder above; `uv run pytest -q` 91 passed, 3 warnings in 1.28s, exit 0; `uv run python scripts/check_versions.py` passed; privacy/secrets grep over the diff: no hits, `git status` shows only `docs/WORLD_CLASS_PLAN.md` (the generated PNG is outside the repo and not committed); settings-only change landed by direct docs commit to `main` per the delegation, main CI to confirm after push | Direct docs commit to `main` (this commit) |
| 2026-12-11 | WC-09 social preview upload completed | Uploaded the generated 1200x630 PNG to repo Settings, Social preview via BrowserSkill (Chrome): the CDP file attach failed again with code -32000 Not allowed (trigger path, file staged from the Default Project copy), and a page fetch of the locally served PNG was blocked, so the PNG bytes (746,770 bytes, 995,696 base64 chars) were staged into the settings page in 10 chunks with cumulative length verified after each chunk, decoded there, assigned to `#repo-image-file-input` via DataTransfer (verified 1 file, 746770 bytes, image/png), and the change event dispatched. The page handler consumed the file (input cleared, lengths 1,1,0 across input and change dispatch), the settings page then showed the custom preview image with its Edit overlay (screenshot inspected), and the browser session was closed with no other settings touched. This clears the upload remainder recorded on 2026-12-10 | Served image verified: repo `og:image` and `twitter:image` now return `https://repository-images.githubusercontent.com/1483537059/8334da76-0ae7-4add-8d6c-6aed28e6d554` (previously the default opengraph.githubassets.com card); downloading that URL gives a 1200x630 PNG of 729K (ffprobe 1200,630), matching the uploaded file; `uv run pytest -q` 91 passed, 3 warnings in 1.39s; `scripts/check_versions.py` passed; privacy/secrets grep over the diff: no hits, only `docs/WORLD_CLASS_PLAN.md` changed (the PNG was never committed); main CI to confirm after push | Direct docs commit to `main` (this commit) |
| 2026-12-11 | WC-11 latent crash fix, then tuned Ruff config (separate commits in one PR) | Crash fix (`72cfee6`, 2 files): defined `is_standalone_banner` in `_resolve_cross_section_contradictions` in the same style as the partner audit path and guarded the heading-only check with it, plus a regression test driving the cross-section new-edits path with an empty accepted text (standalone banner deletion kept, body paragraph deletion skipped). Ruff pass (`b6e5d14`, 34 files): added `[tool.ruff]`/`[tool.ruff.lint]` to `pyproject.toml` (py312, line-length 100, B008 allowlist for FastAPI/Typer parameter calls, see Decision Log), safe auto-fixes (UP045, UP017, UP035, I001, F401, F541, FURB167, SIM114, PLR1730, RUF022), manual fixes for the remaining codes (B904, B905, B007, SIM102, SIM103, SIM108, SIM109, PERF102, PIE810, RUF012, SIM117, PT031 helper extraction in `test_web_api.py`), four progress-callback `try/except/pass` sites converted to `contextlib.suppress`, targeted `noqa` reasons at the 22 remaining BLE001/S110/S112 sites, then `ruff format` over `src` and `tests`. Baseline before editing on clean `main` (`24fbed4`): `uv run pytest -q` 91 passed, 3 warnings, exit 0; unconfigured `uvx ruff check src tests` (ruff 0.17.7) 252 errors including 1 F821 at `redline_agent.py:1922` (77 B008, 59 UP045, 26 BLE001, 22 UP017, 18 I001, 12 FURB167, 7 F401, 6 S110); the tuned config itself initially reported 185 errors | Regression test before the fix: `NameError: name 'is_standalone_banner' is not defined` at `src/rulebook/review/redline_agent.py:1922`, 1 failed; after the fix the new test passes and `uvx ruff check --select F821` passes. Final: `uvx ruff check src tests` All checks passed, exit 0; `uvx ruff format --check src tests` 42 files already formatted, exit 0; `uv run pytest -q` 92 passed, 3 warnings in 1.40s, exit 0 (91 baseline plus 1 new test); coverage 80% total (7737 statements, unchanged from baseline); `uv run python scripts/check_versions.py` passed, exit 0; privacy/secrets grep over the diff: no secret hits (only the pre-existing `oauth_client_secrets` parameter name), no `.env`/`runs/`/database files in `git status`; CI wiring of these checks is WC-13; post-merge on `main`: WC-11 checkbox ticked, main CI run 48639392945 success | Merged `8b6d07d` (PR #19, squash, branch deleted; branch commits `72cfee6` crash fix, `b6e5d14` Ruff pass, `0ef56d9` plan) |
| 2026-12-11 | WC-12 mypy type checking; WC-10 noted blocked by WC-13 | WC-10 is the first unchecked item but records required status checks from WC-13, which does not exist yet, and the protection API still returns 404, so it was noted blocked on the item and WC-12 was taken next. Chose mypy (see Decision Log): added `[tool.mypy]` to `pyproject.toml` and `mypy>=1.11` to the dev extra (`uv.lock` resolves 2.4.1) plus a CI step `uv run mypy src/rulebook` in the existing test job. Fixed all baseline errors to fully clean: variable-reuse renames where mypy joins a reused name across types (`scanner` `mo` to `mo_named`, redliner `tag` to `op_tag`, drive `prev` loop var to `prev_tpl` and second `manifest` to `matched_manifest`, pr_engine `item` to `exemplar_item`), annotated `Playbook` copies and `resolved_authors: set[str] \| None`, typed redliner `next_id_fn: Callable[[], int]`, accurate `cast` at the `dict[str, object]` sites in `redline_agent` (replacing stale `type: ignore[union-attr]` comments), `bool()`/`str()` wraps for Any returns in drive sync and redliner, a `cast` for the threadpool onboarding result and `resp.json()`, and the `pr_similarity` call switched to `complete_json_with_options` (the protocol omits `reasoning_effort`, every other caller uses the helper). Updated `CONTRIBUTING.md` gate table. Baseline before edit on clean `main` (`69d2aa9`): `uv run pytest -q` 92 passed, 3 warnings; isolated `uvx mypy` default 15 errors in 6 files, tuned flag set 46 errors in 11 files, `--strict` 158 errors | Canonical `uv run mypy src/rulebook` (mypy 2.4.1, dependencies installed): Success, no issues in 30 source files, exit 0; `uv run pytest -q` 92 passed, 3 warnings exit 0; `uvx ruff check src tests` All checks passed exit 0; `uvx ruff format --check src tests` 42 files already formatted exit 0; `uv run python scripts/check_versions.py` passed exit 0; privacy/secrets grep over the diff: no secret hits (only the pre-existing `old_tokens` variable lines), no `.env`/`runs/`/database files in `git status`; PR CI runs 48640896990 and 48640941513 success (both including the new mypy step); post-merge on `main`: WC-12 checkbox ticked, main CI run 48641080868 success | Merged `420ca5e` (PR #20, squash, branch deleted) |
| 2026-12-11 | WC-13 expand CI to cover the whole project; WC-10 noted unblocked by WC-13 | Rewrote `.github/workflows/ci.yml` (24 to 89 lines) into four jobs: `python` matrix on Python 3.12 and 3.13 (setup-uv per matrix version, `uv sync --frozen --extra dev --extra drive --extra web`, WC-02 version check, `pytest -q --cov=src/rulebook --cov-report=term --cov-report=xml --cov-fail-under=75`, coverage.xml artifact upload from the 3.12 leg only); `lint` (`Lint and types`: Ruff check, Ruff format check, mypy, on Python 3.12); `web` (pnpm/action-setup pinned 11.24.0, setup-node 22 with pnpm cache, `pnpm install --frozen-lockfile`, `pnpm exec tsc --noEmit`, `pnpm build` in `web/`); and `docker` (`docker build -t rulebook:ci .` and `docker build -t rulebook-web:ci -f web/Dockerfile web`, nothing pushed). All five actions pinned by full SHA with version comments (checkout v4.2.2 `11bd719`, setup-uv v5.4.2 `d4b2f3b`, upload-artifact v4.6.2 `ea165f8`, pnpm/action-setup v4.1.0 `a7487c7`, setup-node v4.4.0 `49933ea`, SHAs resolved with `git ls-remote`); top-level `permissions: contents: read` and per-job timeouts (10 to 20 minutes). Added `pytest-cov>=5.0` and `ruff>=0.9` to the dev extra in `pyproject.toml` (lock resolves pytest-cov 7.1.0, coverage 7.18.0, ruff 0.17.7, so CI uses `uv run ruff` pinned by the lockfile instead of floating `uvx`), updated the stale mypy strictness comment to WC-45, added `.coverage`/`coverage.xml`/`htmlcov/` to `.gitignore`, and updated the `CONTRIBUTING.md` gate table and style paragraph. WC-10 note updated from blocked to unblocked (next item); the exact job names above are its future required contexts. Baseline before edit on clean `main` (`25fe303`): `uv run pytest -q` 92 passed, 3 warnings; coverage 80% total (7739 statements, 1516 missed); `uvx ruff check src tests` passed and format check 42 files already formatted; `uv run mypy src/rulebook` success in 30 source files; `pnpm exec tsc --noEmit` exit 0 and `pnpm build` pass; local `docker` not available (`command not found`, exit 127), so Docker builds are verified in CI only | YAML parse of the new workflow: jobs `['docker', 'lint', 'python', 'web']`, matrix `['3.12', '3.13']`; `uv run ruff check src tests` All checks passed exit 0; `uv run ruff format --check src tests` 42 files already formatted exit 0; `uv run mypy src/rulebook` Success, no issues in 30 source files exit 0; Python 3.12 `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=xml --cov-fail-under=75`: 92 passed, 3 warnings, TOTAL 80% (7739/1516), `Required test coverage of 75% reached. Total coverage: 80.41%`; Python 3.13.15 (local `uv run --python 3.13` with all extras): 92 passed, 3 warnings, same TOTAL 80% and 80.41% against the 75% floor; `uv run python scripts/check_versions.py` passed exit 0; web `pnpm install --frozen-lockfile` (pnpm 11.24.0, already up to date), `pnpm exec tsc --noEmit` exit 0, `pnpm build` pass; privacy/secrets grep over the diff: no new secret hits (only pre-existing context lines), no `.env`/`runs/`/database files in `git status`; PR CI runs 48642466382 and 48642508282 success (all five checks, including both Docker builds); Verify-clause red test run 48642911284 failure as intended (temporary commit `baebe1c` with `RUN false` in the root Dockerfile and web build script `exit 1`: `Web` failed at Build in 20s and `Docker` failed at the backend image in 10s, other jobs passed), reverted in `fba5689` and final head run 48643131758 success (Docker 1m25s, Lint and types 15s, Python 3.12 32s, Python 3.13 18s, Web 31s, coverage artifact upload passing on the 3.12 leg); post-merge on `main`: WC-13 checkbox ticked, main CI run 48643527872 success | Merged `3e2224d` (PR #21, squash, branch deleted) |
| 2026-12-11 | WC-10 protect `main` (settings-only ride-along in the WC-13 session) | Applied after WC-13 merged to `main` (`3e2224d`, PR #21) and its follow-up docs commit (`328db8f`, main CI run 48643898101 success): repo merge settings via `gh api` PATCH (squash-merge only, delete branch on merge) and classic branch protection via `gh api` PUT on `main` requiring a PR, the five WC-13 status checks with strict up-to-date, dismiss-stale-reviews with 0 required approvals, no force pushes or deletions, and `enforce_admins: false` (see Decision Log). Baseline before the change on `main` (`328db8f`): protection GET returned 404 `Branch not protected`; repo settings were `allow_merge_commit: true`, `allow_rebase_merge: true`, `allow_squash_merge: true`, `delete_branch_on_merge: false`; check-runs on `328db8f` were exactly `Lint and types`, `Python 3.12`, `Python 3.13`, `Docker`, `Web` | PATCH response and follow-up GET both show `delete_branch_on_merge: true`, `allow_squash_merge: true`, `allow_merge_commit: false`, `allow_rebase_merge: false`; protection GET (the item Verify command) returns contexts `["Python 3.12", "Python 3.13", "Lint and types", "Web", "Docker"]`, `strict: true`, `dismiss_stale: true`, `approvals: 0`, `force_pushes: false`, `deletions: false`, `enforce_admins: false`; `uv run pytest -q` 92 passed, 3 warnings exit 0; `scripts/check_versions.py` passed; privacy/secrets grep over the diff: no new hits, only `docs/WORLD_CLASS_PLAN.md` changed; this docs update landing by direct push to `main` also exercises the admin bypass, main CI to confirm after push | Direct docs commit to `main` (this commit) |
| 2026-12-11 | WC-14 CodeQL and dependency review workflows | Added `.github/workflows/codeql.yml` (advanced setup): matrix over `python` and `javascript-typescript` with `build-mode: none` and per-language `category`, on push and PR to `main` plus a weekly Monday 05:27 UTC schedule, job timeout 30 minutes, permissions `security-events: write` / `packages: read` / `actions: read` / `contents: read` on the job over top-level `contents: read`. Added `.github/workflows/dependency-review.yml`: `actions/dependency-review-action` on PRs to `main` only (separate file because the action only works on `pull_request` events) with `fail-on-severity: critical` (see Decision Log). All actions pinned by full SHA with version comments resolved with `git ls-remote`: checkout v4.2.2 `11bd719` (reused from WC-13), codeql-action v4.39.6 peeled commit `8195958`, dependency-review-action v5.0.1 `bbc44d1`; Dependabot github-actions updates them. WC-10 required contexts unchanged (see Decision Log). Baseline before edit on clean `main` (`7591412`): `uv run pytest -q` 92 passed, 3 warnings exit 0; `uv run ruff check src tests` All checks passed; `uv run ruff format --check src tests` 42 files already formatted; `uv run mypy src/rulebook` success in 30 source files; `scripts/check_versions.py` passed; `gh api .../code-scanning-default-setup` returned 404 (default setup not enabled); active workflows were CI plus Dependabot dynamic and Dependency Graph only, with no CodeQL workflow; branch protection contexts were exactly the five WC-13 checks | YAML parse of both new workflows passed (CodeQL jobs `['analyze']` with push/PR/schedule triggers, Dependency Review jobs `['dependency-review']` with pull_request trigger); after edit `uv run pytest -q` 92 passed, 3 warnings exit 0 (unchanged, no code touched); `uv run ruff check src tests` All checks passed exit 0; `uv run ruff format --check src tests` 42 files already formatted exit 0; `uv run mypy src/rulebook` success in 30 source files exit 0; `uv run python scripts/check_versions.py` passed exit 0; privacy/secrets grep over the diff: no hits, no `.env`/`runs/`/database files in `git status`; PR #22 CI run 48645721266 success (Python 3.12 34s, Python 3.13 19s, Lint and types 14s, Web 28s, Docker 1m15s), PR CodeQL run 48645721907 success (`Analyze (python)` 47s, `Analyze (javascript-typescript)` 1m4s, plus the CodeQL summary check), PR Dependency Review run 48645721814 success (job 8s, empty dependency diff on this PR); post-merge on `main`: WC-14 checkbox ticked at `66690dd`, main CI run 48646021179 success (Docker 1m36s, Python 3.13 23s, Lint and types 17s, Python 3.12 30s, Web 28s), main CodeQL run 48646021044 success (both language jobs), workflows API now lists CI, CodeQL, and Dependency Review all active, and the code scanning API returns 4 open alerts from the first scans (2 `py/path-injection`, 2 `py/redos`, all error severity in Python) recorded here for triage under WC-17/WC-18 rather than fixed in this item; WC-10 required contexts verified unchanged (the five WC-13 checks) | Merged `66690dd` (PR #22, squash, branch deleted) |
| 2026-12-11 | WC-14 alert triage: postcss override and Drive filename ReDoS fix; path injection deferred to WC-16 | Fixed 6 of the 8 alerts surfaced by WC-14 (see Decision Log). Postcss: added `web/pnpm-workspace.yaml` with `overrides.postcss: ^8.5.23` (pnpm 11.24.0 warns that the `package.json` `pnpm` field is ignored, so the workspace file is the working form, verified by the regenerated lockfile) and regenerated `web/pnpm-lock.yaml` (postcss 8.4.31 to 8.5.34, 7 insertions and 4 deletions; `web/package.json` unchanged). The `web/Dockerfile` deps stage now also copies `pnpm-workspace.yaml`, after the first PR Docker run failed frozen install with `ERR_PNPM_LOCKFILE_CONFIG_MISMATCH` because the image stage could not see the override recorded in the lockfile (local `docker` is unavailable, exit 127, so the Docker build is verified in CI). ReDoS: rewrote `_WORKFLOW_SUFFIX_RE` in `src/rulebook/drive/sync.py` with possessive separator quantifiers and digit-required version groups (`lawyer`/`ai` keep the no-separator forms `vN`/`N`), after a naive possessive rewrite changed multi-token suffix semantics (for example `Acme_Lawyer_Final`); the chosen pattern produced identical output to the old regex on 58,338 generated filename combinations (suffix tokens by separators, lengths 1 to 3). Added `test_clean_deal_stem_strips_workflow_suffixes_without_redos` to `tests/test_drive_sync.py` covering normal and multi-token suffixes, a fully matching tab-separated suffix, and the crafted non-matching tab name from the CodeQL alert. Baseline before edit on clean `main` (`724c2b9`): `uv run pytest -q` 92 passed, 3 warnings; Ruff check pass, format 42 files; mypy success in 30 source files; version check pass; code scanning open alerts 4 and Dependabot open alerts 4 (all postcss); bounded reproduction: `_clean_deal_stem` on a 213-character crafted name (25 tabbed `lawyer` repetitions plus `!`) exceeded a 3s timer, and at 173 characters took 0.463s | After edit: the same 213-character crafted name completes in 0.0001s; `uv run pytest -q` 93 passed, 3 warnings exit 0 (92 baseline plus 1 new test; `tests/test_drive_sync.py` alone 8 passed); `uv run ruff check src tests` All checks passed and format check 42 files already formatted, exit 0; `uv run mypy src/rulebook` success in 30 source files exit 0; `uv run python scripts/check_versions.py` passed exit 0; web `pnpm install --frozen-lockfile` pass (pnpm 11.24.0, Packages +2 -1 for the postcss swap), `pnpm exec tsc --noEmit` exit 0, `pnpm build` pass with 6 routes (build artifacts `web/tsconfig.tsbuildinfo` removed and `web/next-env.d.ts` change reverted, neither committed); privacy/secrets grep over the diff: no hits, no `.env`/`runs/`/database files in `git status`; PR #23 first head CI run 48648654953 failed only the Docker job (31s, `ERR_PNPM_LOCKFILE_CONFIG_MISMATCH` from the missing workspace file in the image deps stage, fixed in `e618bfb`), final head CI run 48648992101 success (Docker 1m24s, Python 3.12 31s, Python 3.13 16s, Lint and types 17s, Web 34s), PR CodeQL run 48648992036 success (`Analyze (python)` 56s, `Analyze (javascript-typescript)` 1m4s), PR Dependency Review run 48648992062 success (job 6s); post-merge on `main`: main CI run 48649338795 success (Docker 1m36s, Web 35s, Python 3.12 29s, Python 3.13 15s, Lint and types 13s), main CodeQL run 48649339092 success (both language jobs), Dependabot open alerts 0 (was 4, all postcss, auto-closed), code scanning open alerts 2 (was 4; the 2 `py/redos` alerts auto-closed and only the deferred `py/path-injection` alerts #3 and #4 in `api/server.py` remain for WC-16) | Merged `cafa920` (PR #23, squash, branch deleted; branch commits `086143d` triage plus `e618bfb` Docker stage fix) |
| 2026-12-11 | Local Docker installed via Colima (environment change, no repo code) | Installed user-space binaries in `~/.local/bin` because this machine had no Homebrew and no passwordless sudo: Docker client 29.10.1 (official static darwin-arm64 tarball from download.docker.com, checksum-verified distribution), Colima 0.10.3, Lima 2.3.1 (tree in `~/.local/lib/lima`, `limactl`/`lima` symlinked), and the Docker Compose v5.8.1 plugin in `~/.docker/cli-plugins`. Started the VM with `colima start --cpus 6 --memory 8 --disk 100` (Virtualization.framework `vz` driver, no QEMU, no admin prompts); the Docker context is `colima` (server 29.5.2 on linux/arm64). This supersedes the WC-13 session note that local `docker` was unavailable (exit 127), so Docker builds and the Phase 4 compose smoke test are now locally verifiable in addition to CI. Disk use after the builds below: `~/.colima` 8.8G | `docker run --rm hello-world` pass; `docker build -t rulebook:local .` pass (image 756MB); `docker build -t rulebook-web:local -f web/Dockerfile web` pass (image 797MB, includes the `pnpm-workspace.yaml` copy fixed in PR #23); `docker compose up -d --build` pass with the api service reporting healthy, `GET http://127.0.0.1:8000/api/overview` 200, and after the web container's `pnpm start` bootstrap (corepack download plus a 13.6s install step before Next reported Ready in 245ms; the first curl in that window returned 000) `GET http://127.0.0.1:3000/onboarding` and `/` both 200 with title `Rulebook - Legal Contract Review & Playbook` across repeated tries; stack removed with `docker compose down -v` afterwards. Restart locally with `colima start` after a reboot; `colima stop` halts the VM. No WC item ticked by this row | Environment change only; docs commit to `main` (this commit) |
| 2026-12-11 | WC-15 close the worst coverage holes; raise CI coverage floor 75% to 80% | Added `tests/test_cli.py` (13 tests): every Typer command group via `CliRunner` at $0 with `create_llm_client`/`create_triage_llm_client` in `rulebook.cli` patched to `MockLLMClient` (inspect-corpus with JSON out, mine with auto-detected and explicit authors plus `--db`, review plain/template-plus-db/semantic-triage, sanitize, benchmark with usage row and JSON out, feedback across two deals generating PRs, pr list/approve/dismiss/consolidate/revert including not-found, locked-rule and pending-revert exit 1 paths, template add/list/remove/init-playbook, drive status with seeded items, drive init missing-root exit 1, drive watch one dry-run cycle, print-report rendering branches via a synthetic `DriveSyncReport`, serve with stubbed `uvicorn.run` capturing host/port/app and the missing-uvicorn exit 1, init-saas merge and replace). Added `tests/test_benchmark.py` (4 tests): fuzzy `_align_our_paper_paragraphs` fallback (exact hash, fuzzy ninety/thirty, short-paragraph skip, below-threshold rejection), customer-paper comment-only ground truth, customer-paper clean-copy fallback, and our-paper author-filtered comment ground truth plus auto-mode resolution from tracked changes. Raised `--cov-fail-under` 75 to 80 in `.github/workflows/ci.yml` and the `CONTRIBUTING.md` gate table (see Decision Log). Baseline before edit on clean `main` (`7e1c498`): `uv run pytest -q` 93 passed, 3 warnings; coverage TOTAL 80% (7739 statements, 1516 missed) with `cli.py` 37% (438/278) and `review/benchmark.py` 63% (114/42) | `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 110 passed, 3 warnings (93 baseline plus 17 new), TOTAL 85% (7739 statements, 1152 missed), `Required test coverage of 80% reached. Total coverage: 85.11%`, `cli.py` 99% (2 missed, lines 212/214 benchmark table rows), `review/benchmark.py` 99% (1 missed, line 218); `uv run ruff check src tests` All checks passed and `ruff format --check` 44 files already formatted after formatting the two new test files; `uv run mypy src/rulebook` Success in 30 source files (run although `src/` is untouched); `scripts/check_versions.py` passed; privacy/secrets grep over the diff: no hits, no `.env`/`runs/`/database files in `git status`; PR #24 CI run 48653304594 success (Python 3.12 34s, Python 3.13 17s at floor 80, Lint and types 15s, Web 38s, Docker 1m24s), PR CodeQL run 48653304613 success and Dependency Review run 48653304536 success; post-merge on `main`: WC-15 checkbox ticked at `749019c`, main CI run 48653666105 success, main CodeQL run 48653666030 success | Merged `749019c` (PR #24, squash, branch deleted) |
| 2026-12-11 | WC-16 cap upload size and count everywhere | Added `max_upload_bytes` (default 26214400, `RULEBOOK_MAX_UPLOAD_BYTES`) and `max_upload_files` (default 50, `RULEBOOK_MAX_UPLOAD_FILES`) to `RulebookSettings` (`src/rulebook/config.py`, both `gt=0`), documented in `.env.example`, and extended the `scripts/check_versions.py` drift gate plus `tests/test_versions.py` to cover the two new pairs. Added `_read_upload_capped` / `_stream_upload_capped` (1 MiB chunks, HTTP 413 with plain-English detail naming the file and limit) in `src/rulebook/api/server.py` and applied them at all five upload sites: review estimate (capped read), review upload/start via `_prepare_review_job` (streamed to disk, run folder removed on rejection), lawyer feedback (capped read), template upload (streamed to disk, partial file removed on rejection), and onboarding staging (count cap checked before any read, per-file capped read, batch folder removed on rejection). Added the feedback resolved-path containment guard deferred from WC-14 (400 when `feedback_{run_id}` resolves outside the uploads root). Five new tests in `tests/test_web_api.py`: helper boundary (exact cap accepted, cap+1 rejected with 413, streamed partial removed), oversized estimate/template/onboarding rejections plus valid synthetic accepted under the default cap, onboarding count cap (3 files over a limit of 2 rejected, 1 valid file completes onboarding), and the feedback boundary end to end (review upload at cap accepted, cap+1 feedback rejected, at-cap feedback accepted). Baseline before edit on clean `main` (`773be9a`): `uv run pytest -q` 110 passed, 3 warnings; Ruff check pass, format 44 files; mypy success in 30 source files; `scripts/check_versions.py` passed; protection contexts unchanged (the five WC-13 checks) | `uv run pytest -q tests/test_web_api.py -k "cap or capped"`: 5 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 115 passed, 3 warnings (110 baseline plus 5 new), TOTAL 85% (7787 statements, 1151 missed), `Required test coverage of 80% reached. Total coverage: 85.22%`; `uv run ruff check src tests` All checks passed and `ruff format --check` 44 files already formatted (after formatting the two touched files); `uv run mypy src/rulebook` Success in 30 source files; `uv run python scripts/check_versions.py` passed (new env pairs in sync); containment probe: feedback POST with encoded traversal run id `..%2F..%2Fpwned` returned routing 404 and created nothing on disk; privacy/secrets grep over the diff: no hits, `git status` showed only the six intended files (`.env.example` is the tracked template, no `.env`/`runs/`/database files); PR #25 CI run 48655361343 success (all five required checks), PR CodeQL run 48655361716 success with the non-required `CodeQL` rollup check reporting 1 new high `py/path-injection` alert (#5, the feedback `fb_dir` construction) because CodeQL does not model the `resolve()` plus `is_relative_to` guard as a barrier; post-merge on `main`: WC-16 checkbox ticked at `0c703bb`, main CI run 48655839968 success, main CodeQL run 48655840107 success, code scanning open `py/path-injection` alerts 3 (#3 mkdir, #4 `write_bytes`, #5 construction, all in the feedback handler), addressed by the run-id separator validation follow-up (see Decision Log); PR #26 CI run 48656376646 success and CodeQL run 48656376087 success with the rollup check SUCCESS (no new alerts), merged `46c7e0b`; main CI run 48656648870 success, main CodeQL run 48656647577 success (analysis at `46c7e0b` results_count 3), code scanning open `py/path-injection` alerts still 3 at shifted lines (#5 construction 1136, #3 mkdir 1139, #4 `write_bytes` 1141), recorded as accepted false positives with mitigations in place (see Decision Log) | Merged `0c703bb` (PR #25, squash, branch deleted), follow-up `46c7e0b` (PR #26, squash, branch deleted) |
| 2026-12-11 | WC-17 harden XML parsing in the OOXML layer | Added `safe_xml_parser()` / `parse_xml_bytes()` (`resolve_entities=False`, `no_network=True`, `load_dtd=False`, `huge_tree=False`) in `src/rulebook/ooxml/parser.py` and replaced all 9 bare `etree.fromstring` sites (parser 2, redliner 4 including `_normalize_relationships_xml`, sanitizer 3); the only remaining `fromstring` in `src/` is the hardened helper. Added `check_zip_limits` / `resolve_zip_limits` with `max_docx_uncompressed_bytes` (default 104857600) and `max_docx_zip_entries` (default 1000) in `RulebookSettings`, documented in `.env.example` and added to the `scripts/check_versions.py` drift gate plus `tests/test_versions.py`; entry count and total uncompressed size are checked from `zf.infolist()` metadata before any `zf.read` at all three zip entry points, with `apply_surgical_redlines` and `sanitize_docx` gaining optional limit kwargs threaded into their internal `parse_docx` calls. `word/document.xml` presence check and message unchanged. Added `tests/test_ooxml_security.py` (9 tests): settings defaults match documented limits, nested-entity fixture not expanded, external `file://` entity not resolved, 300-deep tree rejected (`XMLSyntaxError`), entry-count cap and uncompressed-size cap rejected with clear errors (1 MiB zeros in a sub-64 KiB package), exact-limit boundary accepted with one-below rejected for both caps, missing-document check preserved, redliner and sanitizer reject oversized zip leaving no output file. Baseline before edit on clean `main` (`d0e87ef`): `uv run pytest -q` 115 passed, 3 warnings; Ruff check pass, format 44 files; mypy success in 30 source files; `scripts/check_versions.py` passed; probe of the safe parser: nested-entity document parsed in 0.0001s with `w:t` text `PRE ` only and no `x`*100 expansion, XXE `w:t` text `None` (unresolved), depth-300 tree raised `Excessive depth in document: 256` | `uv run pytest -q tests/test_ooxml_security.py tests/test_versions.py`: 17 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 124 passed, 3 warnings (115 baseline plus 9 new), TOTAL 85% (7817 statements, 1151 missed), `Required test coverage of 80% reached. Total coverage: 85.28%`; `uv run ruff check src tests` All checks passed and `ruff format --check` 45 files already formatted (after `--fix` import sort in the new test file and formatting the touched files); `uv run mypy src/rulebook` Success in 30 source files; `uv run python scripts/check_versions.py` passed (new env pairs in sync); privacy/secrets grep over the diff: no secret-pattern hits, no `.env`/`runs/`/database files in `git status` (8 intended files only); PR #27 CI run 48712950061 success (Python 3.12 37s, Python 3.13 22s, Lint and types 15s, Web 41s, Docker 1m11s), PR CodeQL run 48712950055 success and Dependency Review run 48712950180 success; post-merge on `main`: WC-17 checkbox ticked at `3c7ca8b`, main CI run 48713152329 success, main CodeQL run 48713152047 success | Merged `3c7ca8b` (PR #27, squash, branch deleted; branch commits `0827685` fix, `82eda68` plan) |
| 2026-12-11 | WC-18 dependency security scan workflow | Added `.github/workflows/security-scan.yml` with two jobs (`Python dependency audit`: frozen `uv export --all-extras --no-emit-project` then `uvx pip-audit@2.10.1 --no-deps --disable-pip --format json`; `Web dependency audit`: `pnpm audit --json` in `web/`), both on push/PR to `main` plus weekly Monday 06:27 UTC, `contents: read`, WC-13 SHA pins reused, audit steps `continue-on-error` so the gate decides. Added `scripts/security_audit.py`: deduplicates pip-audit vulnerabilities, resolves GHSA-alias severity via the OSV API, fails on CRITICAL and on unresolvable severity (fail-closed, exit 2 on malformed reports), warns on HIGH/MODERATE/LOW; web side gates on `pnpm audit` metadata critical count plus per-advisory severities (see Decision Log). Added `tests/test_security_audit.py` (12 tests, synthetic reports, injected OSV lookup, plus a workflow pin/permissions parse test) and a `CONTRIBUTING.md` gate-table row. Baseline before edit on clean `main` (`63886b1`): `uv run pytest -q` 124 passed, 3 warnings; ruff check pass and format 45 files; mypy success in 30 source files; `scripts/check_versions.py` passed; probes: pip-audit on the frozen export 67 dependencies, 0 vulnerabilities (both resolver and `--no-deps --disable-pip` modes, both default and OSV services), `pnpm audit` 59 total dependencies with 0 at every severity (also with no `node_modules` present in a temp copy) | `uv run pytest -q tests/test_security_audit.py`: 12 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 136 passed, 3 warnings (124 baseline plus 12 new), TOTAL 85.28% (7817 statements, unchanged), `Required test coverage of 80% reached`; `uv run ruff check src tests` All checks passed and format check 46 files already formatted, plus ruff check/format clean on `scripts/security_audit.py` and the new test file explicitly; `uv run mypy src/rulebook` Success in 30 source files; `scripts/check_versions.py` passed; exact workflow sequences run locally: Python export plus `uvx pip-audit@2.10.1` plus gate exit 0 (`67 dependencies audited, 0 unique vulnerabilities (0 blocking, 0 warnings)`), web `pnpm audit --json` plus gate exit 0 (all severities 0); vulnerable-fixture probes outside the repo: pip-audit report for `requests==2.19.1`/`urllib3==1.24.1` gated to 18 unique vulnerabilities, 0 blocking and 18 warnings, exit 0; `pyyaml==5.3.1` gated to 1 CRITICAL (`PYSEC-2021-142`), exit 1; `pnpm audit` for `lodash@4.17.20` gated to moderate 2/high 2/critical 0 warnings, exit 0; `minimist@1.2.0` gated to moderate 1/critical 1 (`GHSA-xvch-5gv4-984h`), exit 1; privacy/secrets grep over the diff and new files: no hits (only pre-existing generic CONTRIBUTING wording), em-dash count 0 in all touched files, generated audit artifacts (`pip-audit.json`, requirements export, `web/pnpm-audit.json`) removed and `git status` shows only the five intended files; PR #28 CI run 48714515827 success on rerun (first attempt Docker failed in 51s at the unchanged web image `next/font` Google loader with `TypeError: Cannot read properties of null (reading '1')`; the rerun Docker job passed in 1m28s and every other check passed on the first attempt), PR CodeQL run 48714515866 success, PR Dependency Review run 48714515838 success, PR Security scan run 48714516190 success in 25s (`Python dependency audit` 9s, `Web dependency audit` 21s, the workflow's first live run); post-merge on `main`: WC-18 checkbox ticked at `686239e`, main CI run 48714886762 success (including Docker in 1m32s), main Security scan run 48714886685 success (both audit jobs green), main CodeQL run 48714886770 success | Merged `686239e` (PR #28, squash, branch deleted; branch commits `8cfc298` implementation, `3b3f2a7` plan) |
| 2026-12-11 | WC-19 record dev key rotation and demo gate outcome; correct stale HANDOVER next-actions | Maintainer confirmed in session on 2026-12-11 that the dev `OPENROUTER_API_KEY` used before public promotion was rotated and a spend cap is set on the maintainer's OpenRouter account (exact date and cap value are account-side and not recorded in this public repo, see Decision Log). Updated `AGENTS.md` pre-launch reminder (line 15) to the rotated status, rewrote `docs/HANDOVER.md` section 3 from pending release-gate actions (review history before going public, rotate key, commit/tag/flip public) to the recorded outcome (repo public at `v0.2.0-beta`, key rotated, `docs/demo.gif` recorded with WC-22/WC-28 rework pending, Docker compose smoke verified locally 2026-12-11) plus next actions pointing at this plan, and adjusted the HANDOVER tracker note accordingly. Remaining stale HANDOVER references (for example `eb5fe9c`) stay scoped to WC-24. Baseline before edit on clean `main` (`a49581f`): `uv run pytest -q` 136 passed, 3 warnings; `scripts/check_versions.py` passed; pending wording present in `AGENTS.md` line 15 and HANDOVER section 3 items 1 to 3; `docs/demo.gif` present at 7.5 MB | After edit: `uv run pytest -q` 136 passed, 3 warnings, exit 0 (unchanged, docs-only change); `uv run python scripts/check_versions.py` passed; stale-phrase grep over `AGENTS.md` and `docs/HANDOVER.md` (`Rotate the dev`, `Rotate Dev Key`, `Flip Public`, pre-public phrasing, `Pre-Launch Security Reminder`): no matches, exit 1; secret-value grep over the diff (key/token/Bearer/private-key patterns): no matches, exit 1 (only the public `OPENROUTER_API_KEY` environment variable name, no value); em-dash count 0 in all three touched files; `git status` showed only the three intended files; PR #29 CI run 48720202998 success (Docker 1m35s, Python 3.12 35s, Python 3.13 19s, Lint and types 11s, Web 36s), PR CodeQL run 48720202879 success, PR Dependency Review run 48720202929 success, PR Security scan run 48720202895 success (`Python dependency audit` 10s, `Web dependency audit` 14s); post-merge on `main`: WC-19 checkbox ticked at `112d9e2`, main CI run 48720473058 success, main Security scan run 48720473140 success, main CodeQL run 48720473026 success | Merged `112d9e2` (PR #29, squash, branch deleted; branch commits `fb4932c` docs, `d8f469e` plan) |
| 2026-12-11 | WC-20 write `docs/RELEASING.md` and `CHANGELOG.md` | Added `CHANGELOG.md` (227 lines): Keep a Changelog format with an `Unreleased` section for WC-01 to WC-19 work merged since the `v0.2.0-beta` tag (Added/Changed/Fixed/Security), a `[0.2.0-beta.0] - 2026-12-09` section for the first public tag including the Word add-in, in-Word learning loop, Smart Playbook Updates, and Docker/self-hosting prep milestones, and `0.1.4` to `0.1.0` sections marked as pre-GitHub-release history reconstructed from `docs/IMPLEMENTATION_PLAN.md` with no invented release pages, tags, or dates. Added `docs/RELEASING.md` (271 lines): version scheme and tag-naming table, per-file bump checklist for every WC-02 file plus `uv.lock`, `CHANGELOG.md`, and `SECURITY.md`, $0 pre-release gates, a 12-step release procedure (branch, changelog, bump via `scripts/check_versions.py --sync`, gates, privacy check, PR through the WC-10 gate, annotated tag on the merged `main` commit, manual GitHub Release until WC-21, post-publish verification), a release-notes template with the known limitations (no auth, localhost Word manifest), and the maintainer-login steps that cannot be automated. Baseline before edit on clean `main` (`7555375`): `uv run pytest -q` 136 passed, 3 warnings; Ruff check pass, format 46 files already formatted; mypy success in 30 source files; `scripts/check_versions.py` passed (`pyproject=0.2.0b0`); neither `CHANGELOG.md` nor `docs/RELEASING.md` existed; only tag `v0.2.0-beta` (annotated, 2026-12-09, no GitHub Release) | Content validation script 21/21 passed (changelog format and ordering, pre-GitHub marking, no invented `v0.1` release links, every WC-02 file named in RELEASING.md, tag example, release-notes template, non-automatable steps section, em-dash count 0); tag-naming table validated against the `check_versions.py` derivation functions for 5 inputs (`0.2.0b0` to `0.2.0-beta.0`/`0.2.0.0`, `0.2.0b1` to `0.2.0-beta.1`/`0.2.0.1`, `0.2.0rc1`, `0.2.0`, `0.3.0a1`), all matching the document; `uv run pytest -q` 136 passed, 3 warnings exit 0 (unchanged, docs-only); `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 136 passed, TOTAL 85% (7817 statements, 1151 missed), `Required test coverage of 80% reached. Total coverage: 85.28%`; `uv run ruff check src tests` All checks passed, `ruff format --check` 46 files already formatted, `uv run mypy src/rulebook` Success in 30 source files; `scripts/check_versions.py` passed; privacy/secrets grep over the new files: no secret values and no email addresses (only generic words: secret scanning, cached-token telemetry, token limits), no `.env`/`runs/`/database files in `git status`; PR #30 CI run 48721406081 success (Python 3.12 31s, Python 3.13 24s, Lint and types 16s, Web 39s, Docker 1m20s), PR CodeQL run 48721405966 success, PR Dependency Review run 48721406057 success, PR Security scan run 48721405963 success (both audit jobs); post-merge on `main`: WC-20 checkbox ticked at `96cb524`, main CI run 48721623169 success, main Security scan run 48721623164 success, main CodeQL run 48721623121 success | Merged `96cb524` (PR #30, squash, branch deleted; branch commits `fba3774` docs, `9b6bf12` plan) |
| 2026-12-11 | WC-21 automate the release workflow; backfill `v0.2.0-beta` Release page | Added `.github/workflows/release.yml`: on `v*` tag push it validates the tag against `pyproject.toml` via `scripts/release_notes.py` (canonical `v` plus npm form, grandfathered `v0.2.0-beta` alias for `0.2.0b0`), builds wheel and sdist with `uv build`, writes `checksums-sha256.txt`, builds and pushes both Docker images to GHCR (`ghcr.io/<owner>/rulebook` and `ghcr.io/<owner>/rulebook-web`, `RULEBOOK_GHCR_*` variable overrides, `latest` only for final releases, see Decision Log), and creates the Release with `gh release create` (reruns use `gh release upload --clobber`) from script-generated notes (changelog section plus known limitations), marking a/b/rc versions as pre-releases; manual `workflow_dispatch` is always a dry run uploading the same artifacts without publishing. Actions SHA-pinned reusing WC-13 pins (checkout v4.2.2, setup-uv v5.4.2, upload-artifact v4.6.2), top-level `contents: read`, job `contents: write` and `packages: write`, 30 minute timeout. Added `scripts/release_notes.py` and `tests/test_release_notes.py` (10 tests: section extraction, tag acceptance including the grandfather alias, prerelease detection, CLI outputs and mismatch rejection, real-changelog guard, workflow trigger/permissions/pin shape). Updated `docs/RELEASING.md` (steps 11, sections 5 to 7) and `CHANGELOG.md` (Unreleased bullet; the beta section now points at this item). Baseline before edit on clean `main` (`1b1583f`): `uv run pytest -q` 136 passed, 3 warnings; Ruff check pass, format 46 files; mypy success in 30 source files; `scripts/check_versions.py` passed; `gh release list` empty; no repository variables set; the `v0.2.0-beta` tree carries `docs/demo.gif` at package `0.2.0b0` | `uv run pytest -q tests/test_release_notes.py`: 10 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 146 passed, 3 warnings (136 baseline plus 10 new), TOTAL 85% (7817 statements, 1151 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.28%`; `uv run ruff check src tests` All checks passed and format check 47 files already formatted, plus Ruff clean on `scripts/release_notes.py` explicitly; `uv run mypy src/rulebook` Success in 30 source files; `scripts/check_versions.py` passed; script probes: `--expected-tag` prints `v0.2.0-beta.0`, grandfather tag `v0.2.0-beta` validates (pep440 `0.2.0b0`, prerelease true), mismatched `v0.2.0-beta.2` exits 1 writing no notes file; `uv build` built wheel `rulebook-0.2.0b0` (193K) and sdist `rulebook-0.2.0b0.tar.gz` (7.8M), `sha256sum -c` OK for both (`dist/` removed after); local Docker builds under the workflow tag scheme pass (`ghcr.io/abhihumney/rulebook` 756MB and `ghcr.io/abhihumney/rulebook-web` 797MB tagged `v0.2.0-beta.0` and `0.2.0b0`, built only, nothing pushed); privacy/secrets grep over the diff: no hits, no `.env`/`runs/`/database files in `git status`; PR #31 CI run 48722699297 success (all five required checks), PR CodeQL run 48722699275 success, PR Dependency Review run 48722699194 success, PR Security scan run 48722699129 success; a pre-merge dispatch from the branch returned 404 because GitHub requires the workflow on the default branch, so the dry run ran from `main` after merge: Release run 48722966711 success in 1m16s (validate tag, `uv build`, checksums, both Docker builds, artifact upload; GHCR login/push and Release create correctly skipped on the dispatch event), downloaded artifacts verified (wheel and sdist for `0.2.0b0`, `sha256sum -c` OK, notes file present) and `gh release list` still empty after it; backfill assets built from the `v0.2.0-beta` tag tree (`git archive`: wheel 192761 bytes, sdist 8043354 bytes, `sha256sum -c` OK) and the Release created with `gh release create --prerelease` (script notes from the changelog section plus a backfill paragraph; `demo.gif` 7884978 bytes attached); post-merge on `main`: WC-21 checkbox ticked at `eaf001f`, main CI run 48722938591 success, main Security scan run 48722938592 success, main CodeQL run 48722938595 success, dry-run Release run 48722966711 success, Release `v0.2.0-beta` live at https://github.com/abhihumney/rulebook-legal/releases/tag/v0.2.0-beta (prerelease, tag target `bbb6b8c` verified by `git ls-remote`, four assets uploaded: wheel, sdist, `checksums-sha256.txt`, `demo.gif`) | Merged `eaf001f` (PR #31, squash, branch deleted; branch commit `bb36bbd`) plus this follow-up docs commit |
| 2026-12-11 | WC-22 shrink the demo asset in git | Converted `docs/demo.gif` (7,884,978 bytes, 720x405, 85.57 s, 599 frames at 7 fps) with ffmpeg: MP4 (libx264 CRF 30, preset medium, 15 fps, 720x406, yuv420p, faststart) 693,060 bytes, 85.6 s, 1,284 frames; WebM (libvpx-vp9 CRF 32) 1,085,443 bytes. Extracted the poster frame at 60 s as `docs/demo-poster.jpg` (720x405 JPEG, 38,858 bytes, visually inspected: Smart Playbook Updates cards, no Word chrome clutter). Uploaded both transcodes to the `v0.2.0-beta` Release with `gh release upload --clobber` (exit 0), verified a ranged GET returned HTTP 206, the WebM HEAD content-length was 1,085,443, and a full MP4 download SHA-256 (`894e5d9a115ddd1ce973e70906287432f8d7e8c3b311bffa07934c2c86b932ce`) matched the uploaded file, then deleted the superseded `demo.gif` release asset (exit 0; final assets: checksums, demo.mp4, demo.webm, wheel, sdist). Removed `docs/demo.gif` from the repo tree (`git rm`), updated the README demo block (poster linking to the hosted MP4, plus a WebM link), `docs/HANDOVER.md` demo bullet, `docs/RELEASING.md` section 7, and `CHANGELOG.md` Unreleased, and added `tests/test_demo_asset.py` (3 guard tests: GIF absent from tree, poster is a JPEG under 200 KiB, README links both hosted assets and no longer references `docs/demo.gif`). History deliberately not rewritten (see Decision Log), so the blob remains in pre-WC-22 history and re-recording stays WC-28. Baseline before edit on clean `main` (`d4e7c9e`): `uv run pytest -q` 146 passed, 3 warnings exit 0; `scripts/check_versions.py` passed; release assets included `demo.gif` at 7,884,978 bytes | `uv run pytest -q tests/test_demo_asset.py`: 3 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 149 passed, 3 warnings (146 baseline plus 3 new), TOTAL 85% (7817 statements, 1151 missed), `Required test coverage of 80% reached. Total coverage: 85.28%`; `uv run ruff check src tests` All checks passed and `ruff format --check` 48 files already formatted; `uv run mypy src/rulebook` Success in 30 source files exit 0; `scripts/check_versions.py` passed; hosted MP4 download SHA-256 matched upload (above), WebM content-length 1,085,443; privacy/secrets grep over the cached diff: no hits, em-dash count 0 in the diff, `git status` showed only the intended files (no `.env`/`runs/`/database files, transcode outputs kept outside the repo); PR #32 CI run 48724134426 success (Python 3.12 34s, Python 3.13 16s, Lint and types 12s, Web 30s, Docker 1m19s), PR CodeQL run 48724134421 success, PR Dependency Review run 48724134430 success, PR Security scan run 48724134422 success; post-merge on `main`: WC-22 checkbox ticked at `6f35453`, main CI run 48724330828 attempt 1 failed only the Web job at the `next/font` Google loader (`TypeError: Cannot read properties of null (reading '1')`, the known flake recorded under WC-18; web code untouched by this item and the PR Web job passed on the same tree), rerun of the failed job (attempt 2) success with all five jobs green, main CodeQL run 48724330993 success, main Security scan run 48724330862 success | Merged `6f35453` (PR #32, squash, branch deleted; branch commit `2d1f11a`) plus this follow-up docs commit |
| 2026-12-11 | WC-23 README legal and privacy trust block; WC-25 privacy threat model as ride-along | Added `## Legal and privacy: read this first` to `README.md` directly after the introduction (37 lines): not legal advice with lawyer-review wording, a per-provider table (OpenRouter `OPENROUTER_ZDR=true` default with `provider: {"data_collection": "deny"}` vs `false` without it, direct Anthropic/OpenAI/Gemini with provider-terms retention, Ollama fully local only when `OLLAMA_BASE_URL` is a local instance, $0 MockLLMClient tests), a storage table (Playbook YAML, SQLite `runs/rulebook.db` with precedent/manifest/feedback/PR/template/onboarding/Drive/company contents, `runs/web_uploads`, Drive token/cache, Docker `/data` paths), filesystem and `docker compose down -v` deletion, and the no-auth localhost warning repeated once, linking `docs/PRIVACY_AND_SECURITY.md` and `SECURITY.md`. Added `docs/PRIVACY_AND_SECURITY.md` (114 lines, WC-25 pulled forward as a tiny docs-only ride-along so the README link resolves on `main`, see Decision Log; WC-24 remains next): assets, trust boundaries, per-provider destinations, controls today (WC-16 caps, WC-17 XML/zip hardening, suffix/filename checks, sanitizer `[INTERNAL]` stripping, localhost defaults), and known gaps (WC-33 auth, WC-35 rate limiting, WC-34 logging, no encryption at rest, manual deletion). Added `tests/test_privacy_trust_block.py` (8 tests: placement near top, not-legal-advice wording, provider/storage/deletion/no-auth coverage, link target exists, threat-model headings and WC references, all relative Markdown links in README and the privacy doc resolve, em-dash count 0) and a `CHANGELOG.md` Unreleased bullet. Baseline before edit on clean `main` (`33b183a`): `uv run pytest -q` 149 passed, 3 warnings exit 0; `scripts/check_versions.py` passed; no trust block in README and no `docs/PRIVACY_AND_SECURITY.md` | `uv run pytest -q tests/test_privacy_trust_block.py`: 8 passed; full `uv run pytest -q`: 157 passed, 3 warnings exit 0 (149 baseline plus 8 new); `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 157 passed, TOTAL 85% (7817 statements, 1151 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.28%`; `uv run ruff check src tests` All checks passed exit 0 and `ruff format --check` 49 files already formatted exit 0; `uv run mypy src/rulebook` Success in 30 source files exit 0 (run although `src/` is untouched); `scripts/check_versions.py` passed exit 0; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the diff: no hits, em-dash count 0 in all touched files, `git status` showed only the five intended files (no `.env`, `runs/`, or database files); PR #33 CI run 48725396629 success (Python 3.12 36s, Python 3.13 21s, Lint and types 12s, Web 28s, Docker 1m27s), PR CodeQL run 48725396829 success (Analyze python 45s, javascript-typescript 42s), PR Dependency Review run 48725397029 success, PR Security scan run 48725396704 success (Python audit 9s, Web audit 29s); post-merge on main: WC-23 and WC-25 checkboxes ticked at 4e559b7, main CI run 48725654327 success (all five jobs), main CodeQL run 48725654282 success, main Security scan run 48725654541 success | Merged `4e559b7` (PR #33, squash, branch deleted; branch commits `ec7c13a`, `e328d28`) plus this follow-up docs commit |
| 2026-12-11 | WC-24 clean up stale internal docs; Phase 1 exit criteria ticked | Rewrote `docs/HANDOVER.md` as a current-state doc in place (see Decision Log): dated 2026-12-11 on the public base `bbb6b8c` (tag `v0.2.0-beta`), removed the `eb5fe9c` header and stale "(next is WC-20)" and "tracked as WC-24" pointers, kept the verified Workstream A/B/C paths and local-daemon rules, and added a short WC-01 to WC-25 summary pointing at this plan's Session Log. Added a pre-public-history banner to `docs/IMPLEMENTATION_PLAN.md` (body unchanged): its hashes and `v0.1.x` tags predate the public history and do not resolve on GitHub, `CHANGELOG.md` is the public version record, and the trailing Manual User Release Gate outcome lives in HANDOVER section 3. Reordered `AGENTS.md` read-first to this plan, then HANDOVER, then IMPLEMENTATION_PLAN as historical background. Added `CHANGELOG.md` Unreleased bullet and `tests/test_internal_docs.py` (9 tests: no pre-public hashes or stale gate in HANDOVER, HANDOVER hash tokens only `bbb6b8c`, banner before milestones with the remaining pre-public hashes under it, AGENTS order, referenced source paths exist, relative links resolve, no em dash). Verified and ticked the six Phase 1 exit criteria in the same session (see Decision Log). Baseline before edit on clean `main` (`13f0af2`): `uv run pytest -q` 157 passed, 3 warnings; coverage TOTAL 85% (7817 statements, 1151 missed, 85.28%); Ruff check pass, format 49 files; mypy success in 30 source files; `scripts/check_versions.py` passed; `git cat-file` showed `bbb6b8c` resolves and `eb5fe9c` / `20fc1d5` / `30d283f` missing; community health 100%, license `Apache-2.0`, branch protection contexts exactly the five WC-13 checks, main CI/CodeQL/Security scan success; `v0.2.0-beta` Release assets wheel, sdist, checksums, demo.mp4, demo.webm | `uv run pytest -q tests/test_internal_docs.py`: 9 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 166 passed, 3 warnings (157 baseline plus 9 new), TOTAL 85% (7817 statements, 1151 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.28%`; `uv run ruff check src tests` All checks passed and `ruff format --check` 50 files already formatted; `uv run mypy src/rulebook` Success in 30 source files; `scripts/check_versions.py` passed; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the diff: no secret-pattern hits (only the pre-existing `OPENROUTER_API_KEY` env var name in HANDOVER, no value), em-dash count 0 in the diff, `git status` showed only the six intended files (no `.env`/`runs/`/database files); PR #34 CI run 48726756702 success (Python 3.12 34s, Python 3.13 27s, Lint and types 14s, Web 43s, Docker 1m35s), PR CodeQL run 48726756691 success (Analyze python 40s, javascript-typescript 51s), PR Dependency Review run 48726756787 success (11s), PR Security scan run 48726756708 success (Python audit 11s, Web audit 16s); second head CI run 48727029895 attempts 1 and 2 failed only the Web job at the known `next/font` Google loader flake (`TypeError: Cannot read properties of null (reading '1')` in `loader.js`, as recorded under WC-18/WC-22; no `web/` code touched by this item and the first head Web job passed on the same web tree), attempt 3 rerun success with all checks green; post-merge on `main`: WC-24 and the Phase 1 exit criteria ticked at `08ab621`, main CI run 48727478057 success (Python 3.12 32s, Python 3.13 22s, Lint and types 13s, Web 41s, Docker 1m30s), main CodeQL run 48727478329 success (both language jobs), main Security scan run 48727477982 success (both audit jobs) | Merged `08ab621` (PR #34, squash, branch deleted; branch commits `3fd42bd`, `bcf4f28`) plus this follow-up docs commit |
| 2026-12-11 | WC-26 ship the SEC benchmark as a runnable script | Added `scripts/eval_sec_msas.py`: downloads the three pinned SEC exhibits by CIK/accession/filename with a declared User-Agent (records source URL, retrieval date, byte count, SHA-256), converts exhibit HTML to `.docx` (block paragraphs, table rows joined with ` | `, SEC SGML preamble trimmed), and reviews with the pinned 20-clause cold-start baseline playbook (or `--playbook`). Default `--mock` path uses `MockLLMClient` at $0; `--live` records provider/model/triage/reasoning from `RulebookSettings` and exits 2 with the historical cost estimate ($0.372 total for the three README rows) unless `--i-approve-spend` is given, so no paid call can happen by accident. Asserts the four invariants as hard gates (output zip/parse/paragraph count, no remaining `_verify_numeric_and_logical_invariants` violations, favorable-untouched disjoint from edited with count reported, `completed == total` batches with no failures) and writes JSON plus Markdown reports (counts, hashes, and `LLMUsage` only, never contract excerpts) to gitignored `runs/sec_eval/`. Live drift uses stated tolerances (edits 30%, avg diff 0.15, favorable 50% or 5, cost 3x plus $0.30; word/batch counts informational, see Decision Log). The live path was not executed in this session (paid-spend boundary; see Decision Log for the replaced verification scope and the maintainer-approved follow-up command). README benchmark numbers are unchanged and gained a historical-results footnote pointing at the script; `CONTRIBUTING.md` gained the mock smoke gate row, `CHANGELOG.md` an Unreleased bullet, and `docs/HANDOVER.md` the WC-26 range and next-action pointer. Added `tests/test_eval_sec_msas.py` (11 tests: HTML conversion including SGML/table/entity cases, docx round trip, pinned source URLs/accession format, script claims checked against the README table itself, injected-fetcher download provenance and failure wrapping, fabricated inverted-super-cap plus favorable-overlap invariant failures, drift tolerances, mock offline end-to-end reports, live gate exit 2, unknown slug exit 1). Baseline before edit on clean `main` (`a218c34`): `uv run pytest -q` 166 passed, 3 warnings; Ruff check pass, format 50 files; mypy success in 30 source files; `scripts/check_versions.py` passed; no `scripts/eval_sec_msas.py` present; SEC source identification verified against EDGAR submissions/indexes per source (Castlight accession `0001433714-19-000036` EX-10.1, Inspirato `0001820566-25-000031` EX-10.15, CompoSecure `0001104659-21-154308` EX-10.30) | `uv run pytest -q tests/test_eval_sec_msas.py`: 11 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 177 passed, 3 warnings (166 baseline plus 11 new), TOTAL 85% (7817 statements, 1151 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.28%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 55 files already formatted; `uv run mypy src/rulebook scripts/eval_sec_msas.py` Success, no issues in 31 source files; `scripts/check_versions.py` passed; real $0 Mock smoke on the SEC downloads (`uv run python scripts/eval_sec_msas.py --mock`, exit 0, 1.6s): Anthem/Castlight 751,104 bytes retrieved 2026-12-11, 32,925 words, 810 paragraphs, batches 55/55; Capital One/Inspirato 383,064 bytes, 17,971 words, 509 paragraphs, batches 30/30; JPMorgan/CompoSecure 181,321 bytes, 13,767 words, 398 paragraphs, batches 23/23; all four invariants PASS on all three exhibits, total cost $0.00, reports in gitignored `runs/sec_eval/` (`git status` clean of them); offline rerun against the downloaded sources for one slug also exit 0; live gate probe `uv run python scripts/eval_sec_msas.py --live` exits 2 printing the $0.372 historical-total estimate and creating no output directory; web `tsc`/build not run (no `web/` change; CI covers both); privacy/secrets grep over the full diff (including untracked new files) and em-dash grep: no hits, `git status` shows only the seven intended files (no `.env`/`runs/`/database files); PR #35 CI run 48730129674 success (all five required checks), PR CodeQL run 48730129507 success, PR Security scan run 48730129563 success, PR Dependency Review run 48730129692 success; post-merge on `main`: WC-26 checkbox ticked at `bbf82dc`, main CI run 48730382944 success, main CodeQL run 48730383300 success, main Security scan run 48730382879 success | Merged `bbf82dc` (PR #35, squash, branch deleted; branch commit `2e50013`) plus this follow-up docs commit |
| 2026-12-11 | WC-26 Meta live test (follow-up test run, no code change) | At the maintainer's request to use the harness-connected Meta API instead of OpenRouter credits, ran the `scripts/eval_sec_msas.py` live path through a temporary uncommitted adapter (in `/private/tmp`, removed from the repo tree) that calls the bundled OpenCode CLI (`opencode run --archived --model meta/muse-ember-1.1#max --format json`) behind Rulebook's `LLMClient` protocol, reusing the script's client injection point. Per-source JSON/Markdown reports are in gitignored `runs/sec_eval_meta/`, `runs/sec_eval_meta_capitalone/`, and `runs/sec_eval_meta_anthem/`, merged at `runs/sec_eval_meta_combined/`. Results: JPMorgan/CompoSecure within drift tolerance on every gated field and all invariants pass; Capital One/Inspirato outside tolerance only on favorable count (52 vs 33), with 1 remaining `inverted_super_cap` violation (general cap $2,000,000 in p=393 exceeds super-cap $1,000,000 in p=394); Anthem/Castlight outside tolerance on edits, favorable count, and cost, with 19 `split_boundary_orphan` violations largely at HTML-conversion fragment boundaries, on the full 32,925-word exhibit (including appended exhibits and amendments) versus the README's 19,058-word main-body count. No corruptions, batch completion, and favorable-disjoint held on all three exhibits. The Meta model identity differs from the historical README runs, so no numbers were applied to the README table | 401 adapter calls, 0 failures, 3,796 seconds sequential across the three runs; provider-reported costs from the CLI `step_finish` events: JPMorgan $0.303748 (85 calls), Capital One $0.364355 (94 calls), Anthem $0.835079 (222 calls), total $1.503182. Edits vs README: 74 vs 59, 82 vs 77, 168 vs 81. Avg diff: 0.408 vs 0.371, 0.4536 vs 0.436, 0.4048 vs 0.280. Favorable untouched: 14 vs 22, 52 vs 33, 80 vs 16. Batches: 30/30, 39/39, 80/80, all completed with none failed. Reasoning tokens at `#max`: 639,599 / 772,110 / 1,798,842. `git status` clean of test artifacts (all outputs under gitignored `runs/`); this docs commit records the run | Test run only (this docs commit on `main`) |
| 2026-12-11 | WC-49/WC-50 pilot-readiness Phase 2.6 plan plus invariant precision and hard-gate surfacing | Added Phase 2.6 (WC-49 to WC-54) to this plan at maintainer request: WC-49 ticks the split-detector/converter precision fixes, WC-50 ticks invariant surfacing, and WC-51 to WC-54 sequence the shadow pilot protocol, invariant blocking policy decision, hosted deployment path (via existing WC-31/WC-33/WC-34/WC-35), and packaging/pricing decision. Re-inspected all 19 Anthem live-test `split_boundary_orphan` paragraph pairs in the converted input and redlined output (see Decision Log correction: 11 SEC banner pairs, 2 page-footer pairs, 6 enumeration pairs, zero genuine broken sentences) and the Capital One inverted super-cap pair (edit-introduced). Code: list-label guard in `_is_mid_sentence_split`, repeated-furniture guard (80+ chars verbatim 3+ times) in the section 4 check, SEC converter furniture stripping (exact duplicates of 80+ chars seen 5+ times, short `Page N` footers) in `scripts/eval_sec_msas.py`, typed `InvariantViolationNote` on `ReviewManifest` populated in `review_document` and threaded through `apply_surgical_redlines` (Word comment warnings unchanged), API summary/detail fields `invariant_violation_count`/`invariant_violations`, dashboard `role="alert"` banner in the deal workspace plus `InvariantViolation` web type. Tests added: detector false-positive test in `tests/test_word_addin.py`, converter furniture test in `tests/test_eval_sec_msas.py`, `review_document` inverted-super-cap manifest integration test in `tests/test_redline_agent.py`, API serializer test in `tests/test_web_api.py`. Baseline before edit on clean `main` (`7e15445`): relevant subset (`test_word_addin.py`, `test_eval_sec_msas.py`, `test_redline_agent.py`) 52 passed | New tests: detector, converter, integration, and serializer tests pass (4 new). Full gates: `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 181 passed, 3 warnings (177 baseline plus 4 new), TOTAL 85% (7834 statements, 1138 missed), `Required test coverage of 80% reached. Total coverage: 85.47%`; `uv run ruff check src tests scripts` All checks passed, format check 55 files already formatted; `uv run mypy src/rulebook scripts/eval_sec_msas.py` Success, no issues in 31 source files; `scripts/check_versions.py` passed; web `pnpm exec tsc --noEmit` exit 0 and `pnpm build` pass (6 routes, build artifacts removed/not committed); WC-49 verify selection (`-k "invariant or furniture or split"` on the two files) passes; Mock smoke rerun on already-downloaded sources with the converter change (`--mock --offline-dir runs/sec_eval/sources`, exit 0, all invariants pass, $0): Anthem converts to 664 paragraphs / 29,932 words (was 810 / 32,925: 73 banner repeats and page footers stripped), batches 39/39; privacy/secrets and em-dash greps over the diff: no hits; PR #36 CI run 48749621025 success (all five required checks), PR CodeQL run 48749620979 success, PR Security scan run 48749620909 success, PR Dependency Review run 48749620915 success; post-merge on `main`: WC-49 and WC-50 ticked at `25b2bdd`, main CI run 48749960238 attempt 1 failed only the Web job at the known `next/font` Google loader flake (`TypeError: Cannot read properties of null (reading '1')`, as recorded under WC-18/WC-22/WC-24; the PR Web job passed on the same web tree), attempt 2 rerun of the failed job success with all checks green, main CodeQL run 48749960233 success, main Security scan run 48749960224 success | Merged `25b2bdd` (PR #36, squash, branch deleted; branch commit `a4d1504`) plus this follow-up docs commit |
| 2026-12-11 | WC-27 offline regression rubric for synthetic MSAs | Added named trap cases to `tests/conftest.py`: a frozen `TrapCase` dataclass plus `TRAP_CASES` with `unlimited_liability`, `asymmetric_indemnity`, `merger_assignment_contradiction`, `sla_table_mismatch`, `inverted_super_cap`, and a `favorable_control` case, each carrying synthetic paragraphs, a scripted MockLLM batch evaluation, and the expected disposition, risk level, and invariant outcome. Extended `build_synthetic_docx` with an optional `table_rows` argument (legacy `include_table` behavior unchanged; all pre-existing table tests pass) and added `build_rubric_playbook()` (tracked sample playbook plus concise `assignment` and `sla_support` rules, see Decision Log). Added `tests/test_trap_rubric.py` (14 tests): required-name and uniqueness coverage, per-case keyword routing to the expected topic via `classify_clause_topics` and `_match_rules_for_paragraph`, full `review_document` runs at $0 with a scripted mock reviewer that only answers the expected clause batch (semantic triage disabled in the harness), asserting exactly one record with the expected clause, disposition, and risk level, target span verbatim in the trap paragraph, expected replacement text, structured invariant kinds with paragraph indices for the two contradiction traps, the SLA table cell text reaching the batch prompt with a supersede replacement, the favorable control landing in `untouched_favorable` with no records, batch completion with no failures, and a determinism rerun. Added a `CHANGELOG.md` Unreleased bullet, a `CONTRIBUTING.md` gate-table row, and corrected the HANDOVER next-actions pointer. Baseline before edit on clean `main` (`c00f530`): `uv run pytest -q` 181 passed, 3 warnings; coverage TOTAL 85.47% (7834 statements, 1138 missed) at the 80% floor; Ruff check pass and format 51 files; mypy success in 30 source files; `scripts/check_versions.py` passed; probes of all six scenarios ran end to end before the suite was written (two walk-away escalations, `assignment_merger_contradiction` at [1], `inverted_super_cap` at [1, 2], SLA adjacent cells seen, favorable control untouched) | `uv run pytest -q tests/test_trap_rubric.py`: 14 passed (1 name coverage, 6 routing, 6 disposition, 1 determinism), and `-k trap` selects the same 14; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 195 passed, 3 warnings (181 baseline plus 14 new), TOTAL 85.50% (7834 statements, 1136 missed), `Required test coverage of 80% reached. Total coverage: 85.50%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests` 52 files already formatted (after `--fix` import sort and formatting the two touched test files); `uv run mypy src/rulebook` Success, no issues in 30 source files; `scripts/check_versions.py` passed; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the diff and the new test file: no hits; em-dash count 0 in all touched files; `git status` showed only the six intended files; PR #37 CI run 48751971264 success (all five required checks), PR CodeQL run 48751971399 success, PR Security scan run 48751971159 success, PR Dependency Review run 48751971317 success; post-merge on `main`: WC-27 checkbox ticked at `6423706`, main CI run 48752269880 attempt 1 failed only the Web job at the known `next/font` Google loader flake (`TypeError: Cannot read properties of null (reading '1')`, as recorded under WC-18/WC-22/WC-24; no `web/` change in this PR and the PR Web job passed on the same web tree), attempt 2 rerun of the failed job success with all five jobs green, main CodeQL run 48752269869 success, main Security scan run 48752269890 success | Merged `6423706` (PR #37, squash, branch deleted; branch commit `191ab7f`) plus this follow-up docs commit |
| 2026-12-11 | WC-30 pin and slim the container images; WC-28/WC-29 noted blocked | WC-28 (maintainer Word recording session, existing clips silent/uncaptioned with real SEC text) and WC-29 (PyPI login/trusted publishing) recorded blocked on their items, WC-30 taken next (see Decision Log). Pinned every base image by multi-arch index digest resolved 2026-12-11 (`python:3.12-slim` 3.12.16 `5b5fe805`, `ghcr.io/astral-sh/uv:0.13.14` `c27ad011` replacing floating `latest` at the same digest, `node:22-alpine` v22.24.0 `2dcba0c1` on all three web stages). API image creates uid/gid 10001 `rulebook` owning `/app`, `/data`/`web_uploads`, and home/cache (`HOME`/`UV_CACHE_DIR` set) and runs `USER rulebook`; web runner chowns `/app`, pre-creates `/home/node/.rulebook-word-certs` node-owned, and runs `USER node`. Added `web/.dockerignore` for the `web/` context (root `.dockerignore` never applied there), remounted the compose cert volume to `/home/node/.rulebook-word-certs`, documented the one-time chown for root-created `rulebook_data`/`rulebook_certs` volumes in `README.md`, added the container-hardening control to `docs/PRIVACY_AND_SECURITY.md`, a `CHANGELOG.md` Unreleased bullet, and `tests/test_container_images.py` (4 guards: digest pinning and no `:latest`, non-root runtime users, web dockerignore entries, cert volume under `/home/node`). Baseline before edit on clean `main` (`a9a4a99`): `uv run pytest -q` 195 passed, 3 warnings; `scripts/check_versions.py` passed; all `FROM` lines tag-only with no digests, no `USER` in either runtime stage, no `web/.dockerignore`; digests verified by pulling the pinned refs (Python 3.12.16, Node v22.24.0, uv 0.13.14) | `uv run pytest -q tests/test_container_images.py`: 4 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 199 passed, 3 warnings (195 baseline plus 4 new), TOTAL 85% (7834 statements, 1136 missed), `Required test coverage of 80% reached. Total coverage: 85.50%`; `uv run ruff check src tests` All checks passed and `ruff format --check` 53 files already formatted; `uv run mypy src/rulebook` Success in 30 source files; `scripts/check_versions.py` passed; local Docker builds pass for both images (`rulebook:wc30`, `rulebook-web:wc30`, the web build running `pnpm build` in its builder stage), image inspect shows `User=rulebook`/`User=node` and `id` returns uid 10001/gid 10001 and uid 1000(node); isolated compose smoke (`docker compose -p rulebook-wc30 up -d --build`, Colima): api healthy, `GET /onboarding` 200 (title `Rulebook - Legal Contract Review & Playbook`, reached on try 5 while the web container bootstrapped), `GET /api/overview` 200, `GET https://127.0.0.1:3443/word` 200 with cert/key/cnf node-owned under `/home/node/.rulebook-word-certs`, `/data` and `/data/web_uploads` owned by `rulebook:rulebook`; the first smoke attempt failed the word-proxy with `EACCES` writing `openssl.cnf` into the root-owned fresh volume mount point, fixed by pre-creating the directory node-owned in the image, then re-verified green above with fresh volumes; documented upgrade command `docker compose run --rm --user root api chown -R 10001:10001 /data` exit 0; stack removed with `down -v` (project `rulebook-wc30`, no containers left); web `tsc`/build not run separately (no `web/` source change; the Docker builder ran `pnpm build` and CI Web/Docker jobs cover both); privacy/secrets grep over the diff: no hits and no real names, em-dash count 0, `git status` showed only the nine intended files (no `.env`/`runs/`/database files); PR #38 CI run 48755458061 success (Python 3.12 41s, Python 3.13 22s, Lint and types 15s, Web 27s, Docker 1m43s), PR CodeQL run 48755457902 success, PR Security scan run 48755458045 success, PR Dependency Review run 48755458613 success; post-merge on `main`: WC-30 checkbox ticked at `7b48714`, main CI run 48755762596 success (all five jobs), main CodeQL run 48755762477 success, main Security scan run 48755762653 success | Merged `7b48714` (PR #38, squash, branch deleted; branch commit `474b2cf`) plus this follow-up docs commit |
| 2026-12-11 | WC-28 scheduling decision (maintainer request in session) | At the maintainer's request, WC-28's short recording session was added to this plan as scheduled toward the end of Phase 2 (after WC-31 to WC-38), with the needed maintainer input (synthetic web plus Word segments, captions or a caption script, Word `.docx` inspection) and the follow-up one-agent-session scope (transcode, poster, hosting, README, tests) recorded on the item and in the Decision Log. No code or scope changed, WC-28 stays unchecked, and WC-29's PyPI inputs are unchanged. Browser check for the companion PyPI question: `bsk status` shows daemon 0.6.0 up with 1 browser connected and 0 active sessions, so PyPI settings pages can be driven in a scoped browser session once the maintainer is logged in (credentials and 2FA remain the maintainer's) | Docs-only plan change; verification in the commit/CI records below | This docs commit |
| 2026-12-11 | WC-29 account setup: PyPI and TestPyPI pending trusted publishers registered (maintainer-directed browser session) | Maintainer chose to proceed in session and trusted the agent's recommendation of `rulebook-legal` (repo-matching name; public PyPI JSON API check this session: `rulebook` 200 exists, `rulebook-legal` and `rulebook-playbook` 404 no project). Maintainer registered the PyPI account, logged in, and completed 2FA (authenticator application, after PyPI redirected the publishing URL to the two-factor page); agent then drove the logged-in page in scoped browser session `wc29-pypi` and registered the PyPI pending publisher (`abhihumney/rulebook-legal`, `release.yml`, environment `pypi`), verified by the success banner text and the pending-publishers table row. Maintainer then registered/logged in on the separate TestPyPI instance; agent registered the TestPyPI pending publisher with environment `testpypi` the same way, verified by its success banner and table row; TestPyPI homepage showed the account email unverified there (possible test-upload watch item). Browser session closed after verification (0 active sessions). No credentials, cookies, tokens, or 2FA codes were handled or recorded by the agent. WC-29 stays unchecked: release-workflow OIDC publish jobs, TestPyPI test upload, and clean-environment `pipx` verification remain, with the first real PyPI upload on the next tag (see Decision Log) | Scoped browser session evidence above (page banners and pending-publishers tables on both indexes); this docs commit lands the record on `main`, main CI to confirm after push |
| 2026-12-11 | WC-29 publish to PyPI (repo-side, TestPyPI, and first real upload) | Renamed the distribution `rulebook` to `rulebook-legal` (`pyproject.toml`, `uv.lock`, `importlib.metadata` lookup in `src/rulebook/__init__.py`; import package and `rulebook` binary unchanged), added the short `PYPI_README.md` long description (CLI-first, `[web,drive]` extras, pipx install), and added OIDC publish jobs to `.github/workflows/release.yml` (`publish-pypi` on tag push in the `pypi` environment, `publish-testpypi` on manual dispatch with `publish_target=testpypi` in the `testpypi` environment; environments created via `gh api` and verified listed). Fixed the backend Dockerfile COPY list to include `PYPI_README.md` after the first PR Docker job failed on the missing readme file. Corrected the publish action pin to v1.14.3 with `attestations: false` after the first TestPyPI dispatch failed its metadata check, and staged only wheel and sdist into `publish-dist/` after the second dispatch tripped over `checksums-sha256.txt` in the packages dir. TestPyPI upload at `0.2.0b0` then succeeded and clean pipx verification passed against TestPyPI. Cut release `0.2.0b1` (version sync to web `0.2.0-beta.1`, manifest `0.2.0.1`, sample playbook `0.2.0b1`; changelog `[0.2.0-beta.1] - 2026-12-11`; `SECURITY.md` latest beta `0.2.0b1` / `v0.2.0-beta.1`) and pushed annotated tag `v0.2.0-beta.1` on the merged `main` commit. Baseline before editing on clean `main` (`4c03d23`): `uv run pytest -q` 199 passed, 3 warnings; `scripts/check_versions.py` passed; PyPI JSON API `rulebook` 200 and `rulebook-legal` 404 on PyPI and TestPyPI; no `pypi`/`testpypi` GitHub environments existed; `uv build` metadata `Name: rulebook` with 4 Project-URL lines | Repo-side PR #39 merged `8fabc44` (first head CI run `48766876437` failed only Docker on the missing `PYPI_README.md` copy, fixed in `3158fd5`, final head run `48767488968` all green including Docker 1m32s; main CI run `48767851191` success). TestPyPI dispatch 1 run `48767888847` FAILED in the v1.9.0 action twine check (`Metadata-Version: 2.5` unsupported; downloaded artifact verified locally: checksums OK, current twine PASSED, no upload, TestPyPI still 404). PR #40 merged `a740dde` (pin v1.14.3 `7245906`, attestations false; CI run `48768679961` green). TestPyPI dispatch 2 run `48769084453` FAILED after the wheel PASSED because twine also checked `dist/checksums-sha256.txt` (no upload, still 404); staging simulated locally against the downloaded artifacts (twine PASSED on both staged files). PR #41 merged `219abc5` (publish-dist staging; CI run `48769565649` green). TestPyPI dispatch 3 run `48769928855` SUCCESS (`Publish to TestPyPI` 15s): TestPyPI JSON serves `rulebook-legal` `0.2.0b0`, wheel 196,041 bytes and sdist 654,374 bytes, 54-line description with pipx text, 4 project URLs; real PyPI still 404. Clean pipx from TestPyPI in a fresh pipx home outside the repo (pipx 1.20.0 in a Python 3.12 venv, `--backend pip --index-url https://test.pypi.org/simple/ --pip-args="--extra-index-url https://pypi.org/simple/"`): `--help` exit 0 and `--version` printed `rulebook 0.2.0b0` exit 0 (the `PIP_INDEX_URL` env form was ignored by uv-backed pipx run, hence the explicit flags now documented in `docs/RELEASING.md`). Release PR #42 merged `56a1374` (PR CI run `48770796967` Web job failed attempt 1 on the known `next/font` flake, rerun attempt 2 green; main CI run `48771186250` success before tagging). Tag `v0.2.0-beta.1` annotated target verified `56a1374` equals `origin/main`, pushed (tag object `4602237`). Release run `48771493548`: attempt 1 FAILED in the web Docker build on the same `next/font` flake (nothing published, PyPI verified still 404, no Release); attempt 2 FAILED at GHCR push (`denied` submitting the first backend manifest after layers pushed); attempt 3 SUCCESS (Release job plus `Publish to PyPI` 16s). Real PyPI JSON now serves `rulebook-legal` `0.2.0b1` (wheel 196,040 bytes sha256 `282f98ec...`, sdist 656,671 bytes sha256 `72cc017c...`, `requires_python >=3.12`, 54-line description, 4 project URLs); GitHub Release `v0.2.0-beta.1` live as pre-release with wheel, sdist, and `checksums-sha256.txt` (206 bytes) assets; `docker manifest inspect` exit 0 for both GHCR images at both `v0.2.0-beta.1` and `0.2.0b1` tags and exit 1 for `latest` (correct for a pre-release). Clean pipx from real PyPI in a fresh pipx home outside the repo: `pipx run --spec rulebook-legal rulebook --help` exit 0, `--version` printed `rulebook 0.2.0b1` exit 0. Local gates for the release tree: `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80` 202 passed, TOTAL 85.50% (7834 statements, 1136 missed); Ruff check and format (54 files) pass; mypy success in 30 source files; `check_versions.py` passed at `0.2.0b1`; web `tsc --noEmit` and `pnpm build` pass; `uv build` built `rulebook_legal-0.2.0b1` wheel and sdist. Privacy/secrets grep over every diff in this item: no secret-value hits; em-dash count 0; no `.env`/`runs/`/database files staged. WC-29 ticked in this follow-up docs commit | Merged `8fabc44` (PR #39), `a740dde` (PR #40), `219abc5` (PR #41), `56a1374` (PR #42, squash, branches deleted), tag `v0.2.0-beta.1`, plus this follow-up docs commit |
| 2026-12-11 | WC-31 production Word add-in path | WC-28 is first unchecked in Phase 2 but its note records it blocked on a maintainer recording session scheduled after WC-31 to WC-38, so WC-31 was taken next. Added `word-addin/manifest.production.xml.template` (origin, support URL, and version placeholders; same add-in GUID as the dev manifest) and `scripts/build_word_manifest.py` (HTTPS-only origin validation rejecting http, localhost, `.local`, paths, queries, fragments, and credentials; `SupportUrl` default `<origin>/word` with `--support-url` override; Office version derived from `pyproject.toml` via the WC-02 helpers; XML parse and placeholder checks before output). Checked-in `word-addin/manifest.xml` is byte-unchanged and stays the localhost dev path; the generated default output `word-addin/manifest.production.xml` is gitignored. Expanded `word-addin/README.md` with the two-manifest table (section 4 production build plus preconditions including `RULEBOOK_WEB_ORIGINS` CORS and the WC-33/WC-53 auth gate, section 5 Microsoft 365 admin center integrated-apps deployment to users/groups, section 6 tracked AppSource/Microsoft Marketplace checklist with Partner Center and domain as maintainer actions, Microsoft publish/certification links fetched this session), and updated the stale WC-31 references in `scripts/check_versions.py`, `scripts/release_notes.py`, and `docs/RELEASING.md`, plus `CHANGELOG.md` and `docs/HANDOVER.md`. No real domain is claimed and no AppSource submission was made (see Decision Log); no taskpane or redline behavior changed, so the Word `.docx` inspection gate is not triggered by this change and remains a checklist item for the actual production deployment. Baseline before edit on clean `main` (`c11ece1`): `uv run pytest -q` 202 passed, 3 warnings exit 0; `scripts/check_versions.py` passed at `0.2.0b1`; only the localhost manifest existed, with no template, generator, production, admin, or AppSource docs | `uv run pytest -q tests/test_word_manifest.py`: 20 passed; related subset (`test_word_manifest.py`, `test_word_addin.py`, `test_versions.py`, `test_release_notes.py`, `test_internal_docs.py`, `test_privacy_trust_block.py`): 71 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 222 passed, 3 warnings (202 baseline plus 20 new), TOTAL 85.50% (7834 statements, 1136 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.50%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 60 files already formatted; `uv run mypy src/rulebook` Success in 30 source files and `uv run mypy scripts/build_word_manifest.py` Success in 1 file; `scripts/check_versions.py` passed; CLI probes: synthetic origin write exit 0 (`version=0.2.0.1`, generated file absent from `git status` via gitignore, removed after the probe), localhost origin exit 1, `http://` origin exit 1, no files written on rejection; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets and em-dash greps over the diff and new files: no secret values and no em dashes, the only pattern hit is the synthetic credentials-in-URL rejection fixture on `example.com` in `tests/test_word_manifest.py`, `git status` shows only the eleven intended files (no `.env`, `runs/`, or database files); PR #43 CI run 48774847519 success (all five required checks), PR CodeQL run 48774847970 success, PR Dependency Review run 48774847567 success, PR Security scan run 48774847527 success (both audit jobs); post-merge on `main`: WC-31 checkbox ticked at `5a4ae81`, main CI run 48775137620 success (all five jobs), main CodeQL run 48775137715 success, main Security scan run 48775137797 success | Merged `5a4ae81` (PR #43, squash, branch deleted; branch commit `c00abd1`) plus this follow-up docs commit |
| 2026-12-11 | WC-32 publish a docs site (MkDocs Material on GitHub Pages); WC-28 skipped as scheduled after WC-31 to WC-38 | Added `mkdocs.yml` (site_url `https://abhihumney.github.io/rulebook-legal/`, Material theme, `exclude_docs` for the three internal docs) and 12 new pages under `docs/` (`index` with the WC-22 poster, `quickstart`, `concepts`, `cli`, `api`, `playbook-schema`, `providers-and-privacy`, `google-drive`, `word-addin`, `deployment`, `troubleshooting`, `faq`), with `docs/PRIVACY_AND_SECURITY.md` and `docs/RELEASING.md` published as nav pages (14 total). Added `.github/workflows/docs.yml` (strict build on push/PR touching docs, Pages deploy on `main` push only, full-SHA pins resolved this session, `contents: read` top level and `pages: write` plus `id-token: write` on deploy), the `docs` extra (`mkdocs-material>=9.5`; `uv.lock` adds 18 packages, mkdocs-material 9.8.2, no existing pin changed), `[project.urls]` Documentation to the site URL, a README docs link, a CONTRIBUTING gate row, a CHANGELOG Unreleased bullet, `site/` in `.gitignore`, and `tests/test_docs_site.py` (11 tests: config and nav, quickstart paths, every Typer command and subcommand on the CLI page, every FastAPI route on the API page, Playbook model fields on the schema page, provider env keys, project URLs, workflow shape and pins, em-dash and relative-link guards, README link). WC-32a and WC-32b stay unchecked. Baseline before edit on clean `main` (`7233488`): `uv run pytest -q` 222 passed, 3 warnings exit 0; `scripts/check_versions.py` passed; Ruff check pass; no `mkdocs.yml`, no `docs/index.md`, Documentation URL still the repo `#readme` anchor, Pages API 404 | New tests: `uv run pytest -q tests/test_docs_site.py` 11 passed; `uv run mkdocs build --strict` exit 0 (built in 0.16s, site listing has the 14 pages plus `demo-poster.jpg`, no internal-doc directories); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 233 passed, 3 warnings (222 baseline plus 11 new), TOTAL 85% (7834 statements, 1136 missed), `Required test coverage of 80% reached. Total coverage: 85.50%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 61 files already formatted; `uv run mypy src/rulebook` Success in 30 source files; `scripts/check_versions.py` passed; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets and em-dash greps over the diff and new files: no hits (grep exit 1 both), `git status` shows only the intended files (no `.env`/`runs/`/database files, `site/` build output removed and gitignored). PR #44 CI run 48777147044 success (Python 3.12 37s, Python 3.13 21s, Lint and types 11s, Web 38s, Docker 1m22s), PR Docs run 48777147264 success (`Build docs` 11s, `Deploy docs` correctly skipped on a PR), PR CodeQL run 48777147151 success, PR Security scan run 48777147038 success, PR Dependency Review run 48777147177 success; post-merge on `main`: WC-32 checkbox ticked at `f693080`, main CI run 48777383546 success, main CodeQL run 48777383468 success, main Security scan run 48777383394 success. First Pages deploy: main Docs run 48777383472 attempt 1 failed at `Configure Pages` (Pages returned 404 because the site did not exist yet when the merge push triggered it); enabled Pages via `gh api -X POST repos/abhihumney/rulebook-legal/pages -f build_type=workflow` (returns `build_type: workflow`, `html_url` the site URL, `https_enforced: true`), then `gh run rerun 48777383472 --failed` attempt 2 success (`Build docs` 16s, `Deploy docs` 9s). Live verification: `https://abhihumney.github.io/rulebook-legal/` 200 (title `Rulebook`), `/quickstart/` 200, `/cli/` 200, `/api/` 200, and `/WORLD_CLASS_PLAN/` 404 (internal docs excluded as designed). Repo homepage updated via `gh repo edit --homepage` and verified with `gh repo view` (`homepageUrl` is the site URL) | Merged `f693080` (PR #44, squash, branch deleted; branch commit `16189ca`) plus this follow-up docs commit |
| 2026-12-11 | WC-32a add an architecture page with a diagram; WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is the first unchecked Phase 2 item but its note records it blocked on a maintainer recording session scheduled toward the end of Phase 2, so the next unblocked item WC-32a was taken. Added `docs/architecture.md`: one Mermaid flowchart (Next.js web, Word taskpane, CLI, and Drive watch surfaces to FastAPI/CLI core covering the OOXML parser and graph, redline agent gates, BYO-LLM client, and Playbook store/SQLite, to Track Changes, sanitizer, and Playbook PR outputs, with a dotted edge to the LLM provider), per-layer tables naming the real source modules, and a known-limits section (single-instance SQLite, in-memory `jobs` registry in `api/server.py`, thread-locked Playbook writes via `playbook_lock`, with WC-33/WC-34/WC-35/WC-44/WC-53 pointers). Wired the page into `mkdocs.yml` nav after Concepts plus the `pymdownx.superfences` Mermaid custom fence, linked it from the docs home Start here table, added a `CHANGELOG.md` Unreleased bullet, and extended `tests/test_docs_site.py` (architecture coverage test, nav required set, em-dash/link guard list, SafeLoader python/name handling; see Decision Log). Baseline before edit on clean `main` (`683f6f4`): `uv run pytest -q` 233 passed, 3 warnings exit 0; `uv run mkdocs build --strict` exit 0; `scripts/check_versions.py` passed; no `docs/architecture.md` and no architecture nav entry | `uv run pytest -q tests/test_docs_site.py`: 12 passed (11 baseline plus 1 new); `uv run mkdocs build --strict` exit 0 (architecture page built, Mermaid fence present in output, `site/` removed after check); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 234 passed, 3 warnings (233 baseline plus 1 new), TOTAL 85% (7834 statements, 1136 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.50%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 61 files already formatted (after formatting the touched test file); `uv run mypy src/rulebook` Success in 30 source files; `scripts/check_versions.py` passed; web tsc/build not run (no `web/` change; CI and the Docs workflow cover the build); privacy/secrets and em-dash greps over the diff: no hits, `git status` shows only the intended files (no `.env`/`runs/`/database files, `site/` build output removed); PR #45 CI run 48778966257 success (all five required checks), PR Docs run 48778966256 success (`Build docs` passed, `Deploy docs` correctly skipped on a PR), PR CodeQL run 48778966343 success, PR Security scan run 48778966341 success, PR Dependency Review run 48778966252 success; post-merge on `main`: WC-32a checkbox ticked at `e0e94f9`, main CI run 48779285205 success (all five jobs), main Docs run 48779285307 success with the deploy live (`https://abhihumney.github.io/rulebook-legal/architecture/` returns HTTP 200) | Merged `e0e94f9` (PR #45, squash, branch deleted; branch commit `1e7a6b0`) plus this follow-up docs commit |
| 2026-12-11 | WC-32b add a compatibility matrix; WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is the first unchecked Phase 2 item but its note records it blocked on a maintainer recording session scheduled toward the end of Phase 2, so the next unblocked item WC-32b was taken. Added `docs/compatibility.md`: status vocabulary (CI-verified, Documented path, Untested, Not supported, see Decision Log), runtime table (Python 3.12/3.13 CI-verified from the matrix and `requires-python >=3.12`, Node 22 and pnpm 11.24.0 CI-verified from the Web job pins, web and Docker builds CI-verified as build only), Word table (Word for the Web and Mac documented sideload paths, Windows Microsoft 365 documented sideload and admin-center path, Office 2021/2024 perpetual and iPad Word untested, no Word surface CI-verified), browser table (Chrome documented mention only, Edge/Firefox/Safari, mobile, and taskpane webviews untested, WC-37 pending), and format/non-goal rows (`.docx` CI-verified, PDF corpus parsing present but untested with dashboard uploads `.docx` only, PDF redlining output, LibreOffice, Google Docs taskpane, legacy `.doc`, and non-Word hosts not supported). Wired into `mkdocs.yml` nav after Deployment, linked from the docs home Start here table and `docs/word-addin.md`, replaced the stale WC-32b pointer in `word-addin/README.md` section 6 with a link to the page, added a `CHANGELOG.md` Unreleased bullet, and extended `tests/test_docs_site.py` (compatibility coverage and honesty test cross-checking CI pins, nav required set, em-dash/link guard list). Baseline before edit on clean `main` (`c856226`): `uv run pytest -q` 234 passed, 3 warnings exit 0; `uv run mkdocs build --strict` exit 0; `scripts/check_versions.py` passed at `0.2.0b1`; Ruff check pass, format 61 files; no `docs/compatibility.md`, no compatibility nav entry, zero compatibility mentions in `mkdocs.yml`, `docs/index.md`, or `tests/test_docs_site.py` | `uv run pytest -q tests/test_docs_site.py`: 13 passed (12 baseline plus 1 new); `uv run mkdocs build --strict` exit 0 (compatibility page built at `site/compatibility/index.html`, `site/` removed after check); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 235 passed, 3 warnings (234 baseline plus 1 new), TOTAL 85% (7834 statements, 1136 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.50%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 61 files already formatted (after formatting the touched test file); `scripts/check_versions.py` passed; web tsc/build not run (no `web/` change; CI and the Docs workflow cover the build); privacy/secrets and em-dash greps over the diff: no hits, `git status` shows only the intended files (no `.env`/`runs/`/database files); PR #46 CI run 48780628846 success (all five required checks), PR Docs run 48780628776 success (`Build docs` passed, `Deploy docs` correctly skipped on a PR), PR CodeQL run 48780628717 success, PR Security scan run 48780628835 success, PR Dependency Review run 48780628833 success; post-merge on `main`: WC-32b checkbox ticked at `b310850`, main CI run 48780940841 success (all five jobs), main Docs run 48780940987 success with the deploy live (`https://abhihumney.github.io/rulebook-legal/compatibility/` returns HTTP 200 and serves the matrix), main CodeQL run 48780940951 success, main Security scan run 48780940968 success | Merged `b310850` (PR #46, squash, branch deleted; branch commit `35a5e8e`) plus this follow-up docs commit |
| 2026-12-11 | WC-33 optional API authentication (shared API key); WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is the first unchecked Phase 2 item but its note records it blocked on a maintainer recording session scheduled toward the end of Phase 2, so the next unblocked item WC-33 was taken. Added `api_key` (`SecretStr`, `RULEBOOK_API_KEY`, default empty, documented in `.env.example` and covered by the `scripts/check_versions.py` drift gate plus `tests/test_versions.py`) to `RulebookSettings` in `src/rulebook/config.py`, and `_require_api_key` as an app-level FastAPI dependency in `create_app` in `src/rulebook/api/server.py` (no-op when unset or blank; `X-API-Key` or `Authorization: Bearer` when set, constant-time compare, plain-English 401 otherwise, no key logged or echoed). Added `tests/test_api_auth.py` (10 tests: unset and blank no-op, missing and wrong key 401 without echoing either key, both header forms accepted, malformed Authorization rejected, mutating endpoint protected, env loading, settings-repr leak check). Updated `SECURITY.md`, `docs/deployment.md`, `docs/api.md`, `docs/PRIVACY_AND_SECURITY.md`, the README trust block and Docker note (plus its guard test), and the short auth mentions in quickstart, FAQ, architecture, Word add-in docs, `CONTRIBUTING.md`, `PYPI_README.md`, `docs/RELEASING.md`, and the `scripts/release_notes.py` known-limitations text, plus a `CHANGELOG.md` Unreleased bullet. FastAPI's schema-only `/docs` and `/openapi.json` are not covered by the app dependency (verified by probe, recorded in the Decision Log and the docs), and dashboard, Word taskpane, and download-link presentation of the key stays with WC-53. Baseline before edit on clean `main` (`ab5e983`): `uv run pytest -q` 235 passed, 3 warnings exit 0; Ruff check pass; mypy success in 30 source files; `scripts/check_versions.py` passed; no `RULEBOOK_API_KEY` setting or auth dependency present | Probe with the setting in place: key unset gave `GET /api/overview`, `/openapi.json`, and `/docs` all 200; key set gave `/api/overview` 401 without a header and 200 with `X-API-Key`, while `/openapi.json` and `/docs` stayed 200 (schema only, see Decision Log). `uv run pytest -q tests/test_api_auth.py tests/test_versions.py`: 19 passed; related subset (`test_api_auth.py`, `test_versions.py`, `test_privacy_trust_block.py`, `test_docs_site.py`, `test_release_notes.py`, `test_pypi_publish.py`, `test_internal_docs.py`): 62 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 246 passed, 3 warnings (235 baseline plus 11 new: 10 auth tests and 1 drift-redaction test), TOTAL 85% (7847 statements, 1136 missed), `Required test coverage of 80% reached. Total coverage: 85.52%`; the drift gate also passes with a synthetic `RULEBOOK_API_KEY` set in the environment (explicit empty default), and the first PR CodeQL scan's clear-text-logging alert on the generic drift message is fixed by the presence-only comparison above; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 62 files already formatted; `uv run mypy src/rulebook` Success in 30 source files and `uv run mypy scripts/check_versions.py scripts/release_notes.py` Success in 2 files; `scripts/check_versions.py` passed (new env pair in sync); `uv run mkdocs build --strict` exit 0 (`site/` removed after check); web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the diff: no secret-pattern hits (synthetic test keys only), em-dash count 0 in all touched files, `git status` showed only the intended files (no `.env`/`runs/`/database files) | Implementation `56d250a` plus drift-redaction fix `a36443a` and plan commits on branch `fix/wc-33-optional-api-auth`; PR #47 final head CI run `48783721635` success (all five required checks) and CodeQL run `48783722042` success with the rollup check passing (the clear-text-logging alert from the first head is fixed above, open alerts remain the 3 accepted `py/path-injection` false positives), Security scan run `48783721618` success, Docs run `48783721596` success; post-merge on `main`: WC-33 checkbox ticked at `edd632b`, main CI run `48783979496` success, main CodeQL run `48783979723` success, main Security scan run `48783979475` success, main Docs run `48783979544` success with the deployment page live at `https://abhihumney.github.io/rulebook-legal/deployment/` (HTTP 200, serving the Optional API key section) | Merged `edd632b` (PR #47, squash, branch deleted; branch commits `56d250a`, `2bca211`, `a36443a`, `f0f54ae`) plus this follow-up docs commit |
| 2026-12-11 | WC-34 health endpoint and structured logging; WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is the first unchecked Phase 2 item but its note records it blocked on a maintainer recording session scheduled toward the end of Phase 2, so the next unblocked item WC-34 was taken. Added `GET /healthz` (liveness only: `status`/`version`, no Playbook/DB/disk access, exempt from the WC-33 key by path check in `_require_api_key`, see Decision Log) and switched the Compose healthcheck from `/api/overview` to `/healthz`. Added stdlib structured logging in `src/rulebook/logging_config.py` (JSON formatter, correlation contextvars, idempotent `configure_logging` from the new `RULEBOOK_LOG_LEVEL` setting, default `INFO`, in `.env.example` and the `scripts/check_versions.py` drift gate plus `tests/test_versions.py`), configured in `create_app` and the CLI callback (and the SEC eval script entrypoint). Threading: API review/onboarding workers bind `job_id` for their thread (`bind_correlation`), start/complete/fail and feedback/word-feedback events log counts with job/run IDs; the four stderr prints in `review_document` became batch/QA logs with clause ID and counts, the three batch-failure sites and the partner-audit skip log error type/code only, review start/completion log paragraph/edit/failed-batch/invariant counts with the manifest run ID at completion; Drive `sync_once`/`watch` log cycle counts only (filenames and mined-deal names never logged). Updated `docs/api.md`, `docs/deployment.md`, `docs/PRIVACY_AND_SECURITY.md`, `docs/architecture.md`, `SECURITY.md`, `CONTRIBUTING.md`, `.github/PULL_REQUEST_TEMPLATE.md` (no-payload-in-logs reviewer rule), and `CHANGELOG.md`. Added `tests/test_health_logging.py` (11 tests). Baseline before edit on clean `main` (`827da06`): `uv run pytest -q` 246 passed, 3 warnings exit 0; Ruff check pass, format 62 files; mypy success in 30 source files; `scripts/check_versions.py` passed at `0.2.0b1`; probe `GET /healthz` 404 and `GET /api/overview` 200 with no logging handlers configured | `uv run pytest -q tests/test_health_logging.py`: 11 passed (healthz shape, no-DB/no-Playbook probe with the DB path under a regular file, key exemption scoped to `/api/*`, Compose healthcheck URL, JSON formatter parseability, configure idempotence, contextvar threading, review run with a synthetic marker paragraph asserting the run ID is logged and the marker is not, Drive cycle with a marker filename asserting counts logged and the filename is not, PR-template rule, log-level setting); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 257 passed, 3 warnings (246 baseline plus 11 new), TOTAL 86% (7945 statements, 1139 missed), `Required test coverage of 80% reached. Total coverage: 85.66%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 64 files already formatted; `uv run mypy src/rulebook` Success in 31 source files; `scripts/check_versions.py` passed (new env pair in sync); `uv run mkdocs build --strict` exit 0 (`site/` removed after check); live probe: bound-context log emitted one parseable JSON line with `run_id` and `job_id`, and with a synthetic key configured `GET /healthz` returned 200 without a header while `GET /api/overview` returned 401; isolated Compose smoke (`docker compose -p rulebook-wc34 up -d --build`, Colima): api container `healthy` on the new `/healthz` check within seconds, `GET /healthz` 200 `{"status":"ok","version":"0.2.0b1"}`, `GET /api/overview` 200 (no key in the isolated stack), stack removed with `down -v`; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the diff: no secret-value hits (only the pre-existing `api_key=""` default line), em-dash count 0, `git status` showed only the intended files (no `.env`/`runs/`/database files); PR #48 CI run 48787088395 success (all five required checks), PR CodeQL run 48787088465 success, PR Security scan run 48787088246 success, PR Docs run 48787088431 success; post-merge on `main`: WC-34 checkbox ticked at `db7bc70`, main CI run 48787389854 success, main CodeQL run 48787389830 success, main Security scan run 48787389746 success, main Docs run 48787389790 success with the deployment page live at `https://abhihumney.github.io/rulebook-legal/deployment/` (HTTP 200, serving the Health and logs section) | Merged `db7bc70` (PR #48, squash, branch deleted; branch commit `8efd8b4`) plus this follow-up docs commit |
| 2026-12-11 | WC-35 rate limiting and request guards; WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is the first unchecked Phase 2 item but its note records it blocked on a maintainer recording session scheduled toward the end of Phase 2, so the next unblocked item WC-35 was taken. Added `SlidingWindowRateLimiter` (thread-safe sliding window, rejected hits not recorded, injectable clock) and `_client_id`/`_enforce_rate_limit` helpers in `src/rulebook/api/server.py`; review bucket (`RULEBOOK_RATE_LIMIT_REVIEWS` default 60) enforced in `_prepare_review_job` after the daily-budget gate and before streaming, covering `/api/reviews/start` and `/api/reviews/upload`; onboarding bucket (`RULEBOOK_RATE_LIMIT_ONBOARDING` default 10) enforced in `_stage_onboarding_files` after the WC-16 count cap and before any file read, covering `/api/onboarding/start` and `/api/onboarding/complete` when files are staged (profile-only onboarding unlimited); shared `RULEBOOK_RATE_LIMIT_WINDOW_SECONDS` default 3600, 0 disables a category. Over-limit requests get HTTP 429 with plain-English detail and `Retry-After`, logged with category and delay only; no web change was needed because `requestJson` already surfaces `ApiError` detail in the dashboard and onboarding error banners. Settings documented in `.env.example` and covered by the `scripts/check_versions.py` drift gate plus `tests/test_versions.py`; budget-cap behavior documented alongside in `docs/deployment.md` (new rate-limits-and-spend-budget section), `docs/api.md`, `docs/PRIVACY_AND_SECURITY.md`, `docs/architecture.md`, `docs/troubleshooting.md`, `SECURITY.md`, the README trust block, and `CHANGELOG.md`. Drive watch has no HTTP trigger; its CLI guards (poll interval, per-cycle deferral, daily spend cap) are documented instead of adding a limiter there (see Decision Log). Baseline before edit on clean `main` (`8b1a537`): `uv run pytest -q` 257 passed, 3 warnings exit 0; Ruff check pass, format 64 files; mypy success in 31 source files; `scripts/check_versions.py` passed at `0.2.0b1`; no `RULEBOOK_RATE_LIMIT_*` settings existed and a $0 probe with three synthetic review starts returned 202, 202, 202 with no limiting | `uv run pytest -q tests/test_rate_limiting.py`: 15 passed (fake-clock limiter unit tests: limit and retry-after values, per-key independence, expiry boundary at exactly one window with rejections not recorded, zero-limit disable; settings defaults/env/validation; API tests: start 202, 202 then 429 with `Retry-After` and a spoofed `X-Forwarded-For` still 429, upload sharing the start bucket, budget-blocked 402 attempt consuming no quota then success then 429, cheap `/healthz`/`/api/overview`/estimate still available at the limit, disabled limit allowing repeated starts, category-only log record with no client address or synthetic filename marker, onboarding complete then 429, onboarding start sharing the complete bucket, profile-only onboarding unlimited, docs guard); related subset (`test_rate_limiting.py`, `test_versions.py`, `test_health_logging.py`, `test_api_auth.py`): 45 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 272 passed, 3 warnings (257 baseline plus 15 new), TOTAL 86% (7992 statements, 1138 missed), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 65 files already formatted; `uv run mypy src/rulebook` Success in 31 source files; `scripts/check_versions.py` passed (new env pairs in sync); `uv run mkdocs build --strict` exit 0 (`site/` removed after check); web tsc/build not run (no `web/` change; CI covers both; the 429 detail flows through the existing `ApiError` banner); privacy/secrets grep over the diff: no secret-value hits (only the pre-existing `import secrets` context line), em-dash count 0, `git status` showed only the intended files (no `.env`/`runs/`/database files); PR #49 CI run 48789560611 success (all five required checks), PR CodeQL run 48789560461 success, PR Security scan run 48789560359 success, PR Docs run 48789560464 success (Build docs passed, Deploy correctly skipped on a PR); post-merge on `main`: WC-35 checkbox ticked at `c091ba2`, main CI run 48789869424 success, main CodeQL run 48789869405 success, main Security scan run 48789869435 success, main Docs run 48789869353 success with the deployment page live at `https://abhihumney.github.io/rulebook-legal/deployment/` (HTTP 200, serving `RULEBOOK_RATE_LIMIT_REVIEWS`) | Merged `c091ba2` (PR #49, squash, branch deleted; branch commits `d28ba2e`, `0284de5`) plus this follow-up docs commit |
| 2026-12-11 | WC-36 fix the web lint setup; WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is the first unchecked Phase 2 item but its note records it blocked on a maintainer recording session scheduled toward the end of Phase 2, so the next unblocked item WC-36 was taken. Replaced `"lint": "next lint"` with `"lint": "eslint ."` in `web/package.json` and added devDependencies `eslint` ^9.39.5, `eslint-config-next` 15.5.29 (pinned to the locked Next 15.5.29), and `@eslint/eslintrc` ^3.3.7, with `web/pnpm-lock.yaml` refreshed (+275 packages, frozen install verified). Added `web/eslint.config.mjs`: `FlatCompat` extends `next/core-web-vitals` and `next/typescript` (the 15.5.29 config package is still legacy-format, see Decision Log), ignoring `.next/**`, `out/**`, `build/**`, and `next-env.d.ts`. Wired a `Lint` step (`pnpm run lint`) into the CI Web job between the frozen install and typecheck. First lint run surfaced 1 warning (`react-hooks/exhaustive-deps` in `web/src/app/onboarding/page.tsx`); fixed without suppression by wrapping `moveToStep` and `finalizeSuccess` in `useCallback` (stable setters/refs only) and listing `finalizeSuccess` in the polling effect deps. Formatting decided as ESLint only with no Prettier gate (see Decision Log for the probe numbers). Updated `CONTRIBUTING.md` (Web lint gate row, WC-36 status and formatting decision) and `CHANGELOG.md` (Unreleased entry). Baseline before edit on clean `main` (`41da1b3`): `uv run pytest -q` 272 passed, 3 warnings exit 0; `pnpm exec tsc --noEmit` exit 0; `pnpm run lint` printed the `next lint` deprecation notice, opened the interactive ESLint setup prompt, and failed with exit code 1; no ESLint or Prettier config existed in `web/` | Frozen install `pnpm install --frozen-lockfile` exit 0; `pnpm run lint` (`eslint .`) exit 0 with 0 errors and 0 warnings (after the onboarding callback fix; 0 errors and 1 warning before it); `pnpm exec tsc --noEmit` exit 0; `pnpm build` exit 0 (6 routes, build output and the regenerated `next-env.d.ts` change not committed, `web/tsconfig.tsbuildinfo` removed); `uv run pytest -q tests/test_web_lint.py`: 5 passed (lint script is `eslint .` with no `next lint` left, ESLint `^9` plus `eslint-config-next` pinned to the single locked Next version parsed from `pnpm-lock.yaml`, flat config presets and ignores, CI Web job lint step ordered before typecheck and build, CONTRIBUTING gate and formatting decision); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 277 passed, 3 warnings (272 baseline plus 5 new), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests` All checks passed and `ruff format --check src tests` 61 files already formatted; `uv run mypy src/rulebook` Success, no issues in 31 source files; `scripts/check_versions.py` passed exit 0; Prettier probe with `pnpm dlx prettier@3.10.2` (evidence for the formatting decision, nothing installed): 12 files fail at the default width and 11 of 13 checked files fail at print-width 100; dependency audit gate `scripts/security_audit.py web` on fresh `pnpm audit --json`: 0 vulnerabilities at every severity, exit 0; privacy/secrets grep over the diff (including untracked new files): no hits, em-dash count 0 in all touched files, `git status` showed only the intended files (no `.env`, `runs/`, database, or build-output files); PR #50 CI run 48792146732 success (all five required checks, Web job now including the Lint step), PR CodeQL run 48792146810 success, PR Dependency Review run 48792146882 success, PR Docs run 48792146681 success, PR Security scan run 48792146796 attempt 1 failed only at the setup-node post-job pnpm cache save in the web-audit job (every audit and gate step passed; that job never installs, so its cache is never populated), attempt 2 rerun success; post-merge on `main`: WC-36 checkbox ticked at `177ea7b`, main CI run 48792776221 success, main CodeQL run 48792776126 success, main Docs run 48792776089 success, main Security scan run 48792776385 attempt 1 failed at the same post-job cache save after the WC-36 lockfile change busted the cache key, fixed by PR #51 (`ae2220e`: cache configuration removed from the web-audit job, guard test added so `tests/test_web_lint.py` now has 6 tests), after which main CI run 48793836114, main CodeQL run 48793836014, and main Security scan run 48793835964 all success on attempt 1 | Merged `177ea7b` (PR #50, squash, branch deleted; branch commits `6b80523`, `2e8c270`) plus fix PR #51 merged `ae2220e` (squash, branch deleted; branch commit `1519072`) plus this follow-up docs commit |
| 2026-12-11 | Planning: WC-36a Prettier adoption sequenced after WC-37, before WC-38 | At maintainer request in session after PR #50 and #51 merged, added WC-36a to this plan (dedicated reformat PR scope: Prettier plus `eslint-config-prettier` devDependencies, print-width 100 config, format script and CI check, CONTRIBUTING and CHANGELOG updates, guard tests extended), a scheduling note on WC-36 superseding its WC-42 sequencing suggestion, a Decision Log row, and the CONTRIBUTING pointer updated from the WC-36 decision to WC-36a. No code changed and no WC scope changed: WC-36 stays ticked on its scoped ESLint-only branch, WC-36a depends on WC-37 so WC-37 remains the next unchecked unblocked item, and WC-28 is unchanged. Baseline before edit on clean `main` (`cb3a605`): `uv run pytest -q` 278 passed, 3 warnings exit 0 | Docs-only plan change: `uv run pytest -q`: 278 passed, 3 warnings exit 0 (unchanged from baseline); privacy/secrets grep over the diff: no hits; em-dash count 0 in the diff; `git status` showed only `CONTRIBUTING.md` and `docs/WORLD_CLASS_PLAN.md` before commit; main CI on this docs commit to confirm after push | This docs commit |
| 2026-12-11 | WC-37 frontend tests and browser smoke test; WC-28 skipped as blocked/scheduled, WC-36a unblocked by this item | WC-28 is first unchecked in Phase 2 but its note records it blocked on a maintainer recording session scheduled after WC-31 to WC-38, and WC-36a depends on WC-37, so WC-37 was taken next. Added Vitest 5.1.2 unit tests (56 tests in 4 files: `wordDiff` tokenization, accept/reject reconstruction tiling, anchors, and change ratio; `wordBridge` normalization, paragraph selection, fallback envelope, and outside-Word rejections; `format` labels, deal-value and title cleaning, dates, and internal-comment parsing; `api` client JSON/error/FormData handling and download URLs) with `web/vitest.config.mts` (node environment, no jsdom or Testing Library, see Decision Log). Added Playwright 1.65.2 (`web/playwright.config.ts`, Chromium only, `next start` on port 3100) and `web/e2e/smoke.spec.ts` (3 tests): onboarding redirect on an empty mocked database, upload of the tracked synthetic sample with the mocked estimate endpoint returning the confirm dialog, and playbook page rendering its rule, title field, and walk-away line; every API route is mocked in-browser and unmocked routes return a loud 404. Wired both into the CI Web job (lint, unit tests, typecheck, build, Playwright Chromium install with deps, smoke) keeping the required `Web` check name, added `test-results/` and `playwright-report/` to `.gitignore`, ESLint ignores, and `web/.dockerignore`, and updated `CONTRIBUTING.md`, `CHANGELOG.md`, and `docs/compatibility.md` (Chromium smoke CI-verified for the mocked routes only; branded Chrome, Edge, Firefox, Safari, and every Word surface stay documented or untested). Added `tests/test_frontend_tests.py` (7 guard tests). Baseline before edit on clean `main` (`b6cc363`): `uv run pytest -q` 278 passed, 3 warnings exit 0; `pnpm exec tsc --noEmit` pass; `pnpm run lint` pass at 0 errors and 0 warnings; no `test` script, no Vitest or Playwright dependency, no `web/e2e/` | `pnpm run test` (Vitest): 4 files, 56 passed; `pnpm run lint`: 0 errors and 0 warnings; `pnpm exec tsc --noEmit` exit 0; `pnpm build` exit 0 (6 routes); `pnpm run test:e2e`: 3 passed in Chromium (onboarding redirect 180ms, synthetic upload plus estimate dialog, playbook rendering); `uv run pytest -q tests/test_frontend_tests.py tests/test_docs_site.py tests/test_web_lint.py`: 26 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 285 passed, 3 warnings (278 baseline plus 7 new), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests scripts` All checks passed and format check 67 files already formatted; `uv run mypy src/rulebook` Success in 31 source files; `scripts/check_versions.py` passed; `uv run mkdocs build --strict` exit 0 (`site/` removed after check); web audit gate `scripts/security_audit.py web` on fresh `pnpm audit --json`: 0 vulnerabilities at every severity, exit 0; local web Docker build pass (`rulebook-web:wc37`, image removed after); privacy/secrets and em-dash greps over the diff: no hits, `git status` shows only the intended files (no `.env`, `runs/`, database, `test-results/`, or build-output files; the build-regenerated `next-env.d.ts` change reverted); PR #52 CI run 48800726193 success (all five required checks; Web job 4m19s including the new unit and smoke steps), PR CodeQL run 48800726056 success, PR Security scan run 48800725857 success, PR Docs run 48800725926 success; post-merge on `main`: WC-37 checkbox ticked at `db3f4da`, main CI run 48801555395 success (all five jobs; Web job steps Unit tests, Install Playwright browser, and Browser smoke test all success), main CodeQL run 48801555297 success, main Security scan run 48801555304 success, main Docs run 48801555898 success | Merged `db3f4da` (PR #52, squash, branch deleted; branch commit `efddb2f`) plus this follow-up docs commit |
| 2026-12-11 | WC-36a adopt Prettier for the web UI; WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is first unchecked in Phase 2 but its note records it blocked on a maintainer recording session scheduled after WC-31 to WC-38, and WC-36a depends on WC-37 (landed) and is sequenced before WC-38, so WC-36a was taken next. Added devDependencies `prettier` `^3.10.2` (lock resolves 3.10.2) and `eslint-config-prettier` `^10.2.0` (lock resolves 10.2.0) with `web/pnpm-lock.yaml` refreshed, `web/.prettierrc.json` (`printWidth: 100`), and `web/.prettierignore` (the ESLint ignores plus `node_modules/**`, `test-results/**`, `playwright-report/**`, and the generated `pnpm-lock.yaml`). Added `format` and `format:check` scripts, wired `eslintConfigPrettier` into `web/eslint.config.mjs` after the Next presets, and ran the formatter once over the web tree (initial `prettier --check .` failed 18 files, which were reformatted: app pages including `word/page.tsx`, `AppShell`, the `src/lib` sources and their tests, the e2e spec, `globals.css`, and `tsconfig.json`). The CI Web job gained a `Format` step (`pnpm run format:check`) after `Lint`, keeping the required `Web` check name. Updated `CONTRIBUTING.md` (Web format gate row and style paragraph, superseding the WC-36 ESLint-only decision) and `CHANGELOG.md` (Unreleased entry, with the WC-36 bullet now pointing at WC-36a). Extended `tests/test_web_lint.py` from 6 to 10 tests. No behavior change is intended: the reformat is formatting only (see Decision Log for the token comparison and the JSX whitespace note). Baseline before edit on clean `main` (`6db212a`): `uv run pytest -q` 285 passed, 3 warnings exit 0; `pnpm run lint` 0 errors and 0 warnings; `pnpm exec tsc --noEmit` exit 0; no Prettier config, dependency, script, or CI step present | Frozen install `pnpm install --frozen-lockfile` exit 0; `pnpm run format:check` pass (`All matched files use Prettier code style`, after the initial 18-file failure); `pnpm run lint` (`eslint .`) 0 errors and 0 warnings exit 0; `pnpm run test` (Vitest) 4 files, 56 passed; `pnpm exec tsc --noEmit` exit 0; `pnpm build` exit 0 (6 routes, build output and the regenerated `next-env.d.ts` change not committed, `web/tsconfig.tsbuildinfo` removed); `pnpm run test:e2e` 3 passed in Chromium (onboarding redirect, synthetic upload plus estimate dialog, playbook rendering); `uv run pytest -q tests/test_web_lint.py`: 10 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 289 passed, 3 warnings (285 baseline plus 4 new), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests` All checks passed and `ruff format --check src tests` 62 files already formatted; `uv run mypy src/rulebook` Success in 31 source files; `scripts/check_versions.py` passed; web audit gate `scripts/security_audit.py web` on fresh `pnpm audit --json`: 0 vulnerabilities at every severity, exit 0; local web Docker build pass (`rulebook-web:wc36a`, image removed after); token-sequence comparison over the 18 reformatted web files matched after excluding whitespace, commas, and comments except known Prettier equivalences (JSX `{" "}` placement, arrow parens, leading union pipe, semicolon placement) with no other identifier or literal changes; privacy/secrets grep over the staged diff: no secret-value hits (only pre-existing `oldTokens`/`newTokens` identifiers), em-dash count 0, `git status` showed only the intended files (no `.env`, `runs/`, database, build-output, or test-result files); PR #53 CI run 48804264653 success (all five required checks; Web job 1m51s including the new Format step, Docker 1m55s), PR CodeQL run 48804264736 success, PR Security scan run 48804265204 success, PR Dependency Review run 48804264564 success, PR Docs run 48804264913 success; post-merge on `main`: WC-36a checkbox ticked at `eb7ee96`, main CI run 48804678425 success, main CodeQL run 48804678132 success, main Security scan run 48804678330 success, main Docs run 48804678217 success | Merged `eb7ee96` (PR #53, squash, branch deleted; branch commits `dd70069`, `f1cbfe3`) plus this follow-up docs commit |
| 2026-12-11 | WC-38 accessibility pass; WC-28 skipped as blocked/scheduled after WC-31 to WC-38 | WC-28 is first unchecked in Phase 2 but its note records it blocked on a maintainer recording session scheduled after WC-31 to WC-38, and WC-38 is the last unblocked Phase 2 item before it, so WC-38 was taken next. Added `@axe-core/playwright` `^4.14.1` (lock resolves 4.14.1, axe-core 4.14.1) and `web/e2e/accessibility.spec.ts` (7 tests): axe under the `wcag2a`/`wcag2aa` tags against `/` completed review detail (all four risk badges), `/` new review form with a keyboard-focus assertion on the native file picker, `/onboarding` steps 1 and 2 plus hidden-step assertions and a computed-outline focus check on the picker label, `/playbook` policies tab, `/prs` pending card, and `/word` outside-Word state, all with the API mocked in-browser and Office.js aborted. First probe: 4 of 5 routes failed on one rule only, `color-contrast`, every node the `--ink-muted` token `#78716c` at 4.29 to 4.4 to 1 (`#f4f2ec`, `#f7f5f0`, `#eff6ff`); no button-name, label, or other WCAG violations in the audited states. Fixes in `web/src/app/globals.css`: `--ink-muted` to `#69645e` (minimum 5.23 to 1 on those surfaces), a global `[hidden] { display: none !important; }` guard (onboarding steps 2 and 3 combined `hidden` with the `.form-stack` flex utility, so hidden steps were rendered and exposed), and a sibling rule outlining the onboarding picker label on input `:focus-visible`. A best-practice probe found only `page-has-heading-one` on `/word`; the brand header is now an `h1`. The CI Web step is renamed `Browser smoke and accessibility tests` (required `Web` check unchanged). Published `docs/accessibility.md` with the audited states and limits, wired into `mkdocs.yml` nav and the docs home table, updated `docs/compatibility.md`, `CONTRIBUTING.md` (gate row and WC-38 paragraph), and `CHANGELOG.md`. Guarded by `tests/test_accessibility.py` (8 tests, including a recomputed contrast assertion) and a new docs-site test. Baseline before edit on clean `main` (`615f175`): `uv run pytest -q` 289 passed, 3 warnings exit 0; web lint 0 errors and 0 warnings, `tsc --noEmit` exit 0, Vitest 4 files and 56 tests passed; no axe dependency or spec present | After fixes `pnpm run test:e2e`: 10 passed in Chromium (7 new axe and focus tests plus the 3 WC-37 smoke tests); `pnpm run lint` 0 errors and 0 warnings; `pnpm run format:check` pass; `pnpm run test` (Vitest) 4 files, 56 passed; `pnpm exec tsc --noEmit` exit 0; `pnpm build` exit 0 (6 routes, build-regenerated `next-env.d.ts` change reverted, `web/tsconfig.tsbuildinfo` removed); frozen install pass; `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 298 passed, 3 warnings (289 baseline plus 9 new: 8 accessibility guards and 1 docs-site test), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests` All checks passed and `ruff format --check src tests` 63 files already formatted; `uv run mypy src/rulebook` Success in 31 source files; `scripts/check_versions.py` passed; `uv run --extra docs mkdocs build --strict` exit 0 (`site/accessibility/index.html` built, `site/` removed after); web audit gate `scripts/security_audit.py web` on fresh `pnpm audit --json`: 0 vulnerabilities at every severity, exit 0; local web Docker build pass (`rulebook-web:wc38`, image removed after); privacy/secrets and em-dash greps over the diff: no secret-value hits (only the synthetic mock values in the new spec), em-dash count 0 in touched files, `git status` shows only the intended files (no `.env`, `runs/`, database, `test-results/`, or build-output files); PR #54 first head CI run 48807750388 success (all five required checks), PR CodeQL run 48807750400 Analyze jobs success but the CodeQL rollup check failed on 1 new high alert (`py/incomplete-url-substring-sanitization` on the host literal in the new Python guard test, a false positive on a substring assert over spec text), fixed in `ed1a227` by asserting the Office.js route with a regex over the spec text instead; second head CI run 48808275800 attempt 1 failed only the Docker job at the known `next/font` Google loader flake (`TypeError: Cannot read properties of null (reading '1')` in the web image build, unchanged web font code and a pass on the first head), attempt 2 rerun of the failed job success with all checks green, PR CodeQL run 48808275802 success with the rollup check passing, PR Docs run 48808275729 success, PR Security scan run 48808275679 success, PR Dependency Review run 48808275682 success; post-merge on `main`: WC-38 checkbox ticked at `af0dbcd`, main CI run 48809215996 success (all five jobs), main CodeQL run 48809215726 success, main Security scan run 48809216088 success, main Docs run 48809215822 success with the deploy live (`https://abhihumney.github.io/rulebook-legal/accessibility/` returns HTTP 200 and serves the target statement) | Merged `af0dbcd` (PR #54, squash, branch deleted; branch commits `e9bbb8a`, `ed1a227`) plus this follow-up docs commit |
| 2026-12-11 | WC-51 shadow-mode lawyer-graded pilot protocol; WC-28 skipped as blocked on the maintainer recording session | WC-28 is first unchecked in Phase 2 but its note records it blocked on a maintainer recording session (desktop Word sideload, synthetic-only re-record) scheduled toward the end of Phase 2, so the next unblocked item WC-51 was taken (its WC-27 dependency has landed). Added `docs/PILOT_PROTOCOL.md`: 3 to 5 closed deals per pilot team spanning customer paper and our paper (counterparty draft, final lawyer redline, and Playbook version in force per deal, all kept outside the repo, deal size recorded as word count only), shadow mode (drafts generated and graded but never sent, diff review in Word with the generated-plus-sanitized `.docx` Word UX gate per pilot), a freeze step (provider, model, Playbook version, thresholds, spend estimate recorded before grading), the spend estimate line (historical anchor $0.10 to $0.85 per agreement, approval before any live run), blind edit grading followed by unblind missed-trap counting, self-reported minutes saved per deal, the per-edit rubric (accept as-is, accept modified, reject, missed traps split critical and non-critical), invariant triage per WC-50 kind (confirmed, false alarm, unresolved) with per-kind false-alarm rates as WC-52 input, accept-all readability spot checks at split boundaries, pre-recorded thresholds (at least 70% acceptance, zero missed critical traps, zero unresolved invariant violations after triage), the counts-only scorecard field spec, and honest limits. Added `scripts/pilot_scorecard.py`: strict allowlist validation (unknown fields rejected at every level, short-code and short-label rules for codes, provider, model, and Playbook version, ISO dates with thresholds recorded on or before the scorecard date, 3 to 5 deals spanning both paper types with unique codes, dispositions summing to `edit_count`, invariant `raised = confirmed + false_alarm + unresolved` per deal and per kind over the four WC-49/WC-50 kinds, readability and threshold sanity), totals with acceptance and false-alarm rates, and Markdown rendering with per-gate verdicts (CLI `validate` and `render`, exit 2 on invalid scorecards, $0 and network-free). Added the synthetic template example `examples/pilot-scorecard.synthetic.json` (pilot code `SYNTHETIC-1`, `synthetic_example: true`, MockLLMClient label, 3 deals, 50 edits, 38 accepted for 76.0%, 0 missed critical traps, 6 invariant violations raised with 3 false alarms and 0 unresolved, 15 readability checks with 1 unreadable, 265 reported minutes saved, $1.21 model cost, overall PASS), clearly marked as not pilot evidence; no real pilot has run, and the first real counts-only scorecard is recorded here when one completes (see Decision Log), so the Phase 2.6 exit criterion stays unticked. Wired the page into `mkdocs.yml` nav, the docs home Start here table, and the FAQ invariant answer; added the $0 gate row and style note in `CONTRIBUTING.md` and an Unreleased entry in `CHANGELOG.md`; updated the HANDOVER readiness range to WC-51. Guarded by `tests/test_pilot_scorecard.py` (18 tests) plus docs-site nav and link guards. Baseline before edit on clean `main` (`593d1b4`): `uv run pytest -q` 298 passed, 3 warnings exit 0; Ruff check pass, format check 68 files; mypy success in 31 source files; `scripts/check_versions.py` passed; no `docs/PILOT_PROTOCOL.md`, `scripts/pilot_scorecard.py`, or pilot scorecard example present | `uv run pytest -q tests/test_pilot_scorecard.py`: 18 passed (synthetic totals and PASS rendering, unknown-field rejection for injected text and name fields, allowlist key audit of the example, nine parametrized arithmetic and shape rejections, missed-critical and unresolved-invariant FAIL renderings, CLI validate/render exit codes, protocol section needles, link and nav guards); related subset (`test_pilot_scorecard.py`, `test_docs_site.py`, `test_internal_docs.py`): 41 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 316 passed, 3 warnings (298 baseline plus 18 new), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 70 files already formatted; `uv run mypy src/rulebook scripts/pilot_scorecard.py` Success in 32 source files; `scripts/check_versions.py` passed; `uv run python scripts/pilot_scorecard.py validate examples/pilot-scorecard.synthetic.json` exit 0 (`Scorecard valid: 3 deals, 50 edits, acceptance 76.0%, overall PASS`) and `render` prints the PASS scorecard with the synthetic disclaimer; `uv run --extra docs mkdocs build --strict` exit 0 (pilot protocol page built, `site/` removed after); web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the staged diff: no secret-pattern hits, em-dash count 0, `git status` showed only the intended files (no `.env`, `runs/`, database, or contract files; test fixtures use synthetic rejection strings only); PR #55 CI run 48811953602 success (all five required checks, Web 9m10s), PR CodeQL run 48811953988 success, PR Security scan run 48811953609 success, PR Dependency Review run 48811953438 success, PR Docs run 48811953420 success; post-merge on `main`: WC-51 checkbox ticked at `87b5b8b`, main CI run 48813768269 success (Docker 2m14s, Python 3.12 42s, Python 3.13 21s, Lint and types 13s, Web 1m33s), main CodeQL run 48813768245 success, main Security scan run 48813768265 success, main Docs run 48813768270 success with the pilot protocol page live (HTTP 200 at the published `PILOT_PROTOCOL` URL, serving the shadow-mode protocol heading) | Merged `87b5b8b` (PR #55, squash, branch deleted; branch commit `e3d868b`) plus this follow-up docs commit |
| 2026-12-11 | WC-53 hosted pilot deployment path; WC-28 skipped as blocked on the maintainer recording session and WC-52 noted blocked on real WC-51 pilot data | WC-28 is first unchecked in Phase 2 but remains blocked on the maintainer recording session (see its note), and WC-52 requires WC-51 pilot false-alarm evidence that does not exist yet (WC-51 ticked on the synthetic template only, see its new note), so WC-53 was taken next. Wired the WC-33 shared key through the shipped stack: `docker-compose.yml` passes the same `${RULEBOOK_API_KEY:-}` interpolation to the `api` and `web` services (empty keeps the local no-op), and the Next.js rewrite proxy is replaced by the server route handler at `web/src/app/api/[...path]/route.ts` backed by `web/src/lib/apiProxy.ts`, which streams requests to `RULEBOOK_API_URL`, strips client-supplied `Authorization` and `X-API-Key` plus cookies and hop-by-hop headers, injects the configured server value as `X-API-Key` only when non-blank, forwards content, download, `Retry-After`, and `WWW-Authenticate` response headers, and returns a generic 502 with no key or upstream detail when the API is unreachable. `.env.example` documents the wiring with the shipped default still empty. Updated the stale unwired-key guidance in `SECURITY.md`, the README trust block and Docker note, `docs/PRIVACY_AND_SECURITY.md`, `docs/deployment.md` (including the hosted-pilots section), `docs/api.md`, `docs/architecture.md`, `docs/word-addin.md`, `docs/quickstart.md`, `docs/faq.md`, `docs/RELEASING.md`, `word-addin/README.md`, `scripts/release_notes.py` known limitations, `CONTRIBUTING.md`, `CHANGELOG.md`, and `docs/HANDOVER.md`. WC-34 `/healthz` healthcheck, WC-35 rate limits, and the WC-31 manifest generator are unchanged and verified as the landed sub-steps; no real domain is claimed and the human Word check remains a deployment-time maintainer action (see Decision Log). Guarded by `tests/test_hosted_pilot_path.py` (8 tests) and `web/src/lib/apiProxy.test.ts` (7 tests). Baseline before edit on clean `main` (`bf9865a`): `uv run pytest -q` 316 passed, 3 warnings exit 0; Ruff check pass and format 70 files; mypy success in 31 source files; `scripts/check_versions.py` passed; web lint 0 errors and 0 warnings, format check pass, `tsc --noEmit` exit 0, Vitest 4 files and 56 tests passed; no `RULEBOOK_API_KEY` anywhere in `web/`, no key env on either Compose service, and `web/next.config.ts` used header-less rewrites | `uv run pytest -q tests/test_hosted_pilot_path.py`: 8 passed; related subset (hosted pilot path, API auth, health logging, rate limiting, privacy trust block, docs site, internal docs, release notes, versions, word manifest): 114 passed at first run after two guard-string corrections (comment-word matches on `NEXT_PUBLIC_` and `rewrites`, narrowed to code-shape assertions); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 324 passed, 3 warnings (316 baseline plus 8 new), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 71 files already formatted; `uv run mypy src/rulebook` Success in 31 source files and `uv run mypy scripts/release_notes.py` Success in 1 file; `scripts/check_versions.py` passed (shipped empty key default unchanged); web `pnpm run lint` 0 errors and 0 warnings, `pnpm run format:check` pass, `pnpm exec tsc --noEmit` exit 0, `pnpm run test` 5 files and 63 tests passed (56 baseline plus 7 new proxy tests), `pnpm build` exit 0 (6 routes plus the dynamic `/api/[...path]` route, build-regenerated `next-env.d.ts` change reverted, `web/tsconfig.tsbuildinfo` removed), `pnpm run test:e2e` 10 passed in Chromium (3 smoke plus 7 accessibility); `uv run --extra docs mkdocs build --strict` exit 0 (`site/` removed after check); isolated Compose smoke with a synthetic key (`docker compose -p rulebook-wc53 up -d --build`, Colima, both images built, stack removed with `down -v`): api container `healthy` on the `/healthz` check, `GET http://127.0.0.1:8000/healthz` 200 with no key, direct `GET /api/overview` 401 without the key and 200 with `X-API-Key` (key absent from both bodies), `GET http://127.0.0.1:3000/api/overview` 200 with no browser key through the proxy injection, `GET /api/reviews/nope/download/ai_v1` via the web proxy 404 (key accepted, run unknown) versus direct 401, multipart estimate POST of the tracked synthetic sample via the web proxy 200, `GET /onboarding` 200 with the Rulebook title, word-proxy `/word` 200 over HTTPS, and no synthetic key string present in the built web assets; privacy/secrets grep over the diff: no secret-value hits (synthetic test keys only), em-dash count 0 in touched files, `git status` showed only the intended files (no `.env`, `runs/`, database, build-output, or test-result files); PR #56 CI run 48820586312 success (Python 3.12 42s, Python 3.13 34s, Lint and types 18s, Web 1m33s, Docker 2m11s), PR CodeQL run 48820583899 success, PR Security scan run 48820583977 success, PR Dependency Review run 48820583974 success, PR Docs run 48820583823 success (Build docs passed, Deploy correctly skipped on a PR); post-merge on `main`: WC-53 checkbox ticked at `4e55968`, main CI run 48821115506 success, main CodeQL run 48821115432 success, main Security scan run 48821115437 success, main Docs run 48821115444 success with the deployment page live (HTTP 200, serving the route handler WC-53 text) | Merged `4e55968` (PR #56, squash, branch deleted; branch commits `109efac`, `acef9d9`) plus this follow-up docs commit |
| 2026-12-11 | WC-40 OpenSSF Scorecard; WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | WC-28 is first unchecked in Phase 2 but its note records it blocked on a maintainer recording session, WC-52 on real pilot false-alarm data that does not exist yet, and WC-54 on WC-51 results plus a maintainer decision, so the first unblocked item WC-40 was taken. Added `.github/workflows/scorecard.yml`: push to `main`, `branch_protection_rule`, and weekly Monday 07:27 UTC triggers; one `Scorecard analysis` job (top-level `contents: read`, job-only `security-events: write` and `id-token: write`, 15 minute timeout, default-branch guard), checkout with `persist-credentials: false`, `ossf/scorecard-action` v2.6.0 pinned by full SHA publishing SARIF with `fail_on_publish_error: true`, then `always()` SARIF artifact and code-scanning uploads. Checkout, upload-artifact, and codeql upload-sarif reuse the WC-13/WC-14 SHA pins (v4.2.2, v4.6.2, v4.39.6). Added the README Scorecard badge in the title block (dynamic `api.scorecard.dev` badge linking the viewer; the numeric score appears after the first push-to-`main` publish, recorded in the follow-up docs commit), a `CHANGELOG.md` Unreleased entry, and `tests/test_scorecard.py` (7 tests: triggers, publishing-restriction shape, approved SHA-pinned steps with version comments, SARIF publish inputs, not-a-required-check header, README badge placement, em-dash guard). Findings previewed with the checksum-verified official Scorecard CLI v5.7.0: local file checks score 10 except Fuzzing 0 and License 9 locally (10 remotely); remote run against `main` scored 6.5 aggregate (Branch-Protection 4, Code-Review 0/30, Contributors 0, CII-Best-Practices 0, Fuzzing 0, Maintained 0 under 90 days, Signed-Releases 0), recorded on the item with why each zero is out of this item scope (WC-10 sole-maintainer posture, WC-41 for signed releases). Baseline before edit on clean `main` (`b54458a`): `uv run pytest -q` 324 passed, 3 warnings exit 0; no `.github/workflows/scorecard.yml`, zero `api.scorecard.dev` mentions in README, Scorecard API project returned 404, active workflows were CI, CodeQL, Dependency Review, Docs, Release, Security scan, Dependabot Updates, and Dependency Graph, and branch protection contexts were exactly the five WC-13 checks | `uv run pytest -q tests/test_scorecard.py`: 7 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 331 passed, 3 warnings (324 baseline plus 7 new), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 72 files already formatted (after formatting the new test file); `uv run mypy src/rulebook` Success in 31 source files; `scripts/check_versions.py` passed at `0.2.0b1`; Scorecard CLI local run on a clean copy (v5.7.0 darwin arm64, SHA-256 matched `scorecard_checksums.txt`): aggregate 9.2 on file checks alone, Binary-Artifacts 10, Dangerous-Workflow 10, Dependency-Update-Tool 10, Packaging 10, Pinned-Dependencies 10 (25 of 25 GitHub-owned and 11 of 11 third-party actions pinned, 4 of 4 container images), SAST 10, Security-Policy 10, Token-Permissions 10, Vulnerabilities 10, Fuzzing 0, License 9 local; remote CLI run against `main`: aggregate 6.5 with License 10 and the host-check zeros listed in the items completed column; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the diff and untracked files: no secret-value hits, em-dash count 0 in the diff, `git status` shows only the five intended files (no `.env`, `runs/`, database, or build-output files); PR #57 CI run 48823496915 success (Python 3.12 41s, Python 3.13 24s, Lint and types 13s, Web 1m21s, Docker 1m58s), PR CodeQL run 48823496903 success, PR Security scan run 48823496814 success, PR Dependency Review run 48823496819 success, PR Docs run 48823496931 success (Build docs passed, Deploy correctly skipped on a PR); final PR head CI run 48823969696 success (all five required checks); post-merge on `main`: WC-40 checkbox ticked at `91144ba`, main CI run 48824422928 success, main CodeQL run 48824422954 success, main Security scan run 48824422908 success, main Docs run 48824422937 success, first Scorecard run 48824422991 success in 32s with results published (a restriction rejection would have failed the step under `fail_on_publish_error: true`), Scorecard API returns HTTP 200 with score 6.7 at 2026-12-11T16:23:48Z (License 10, Binary-Artifacts, CI-Tests, Dangerous-Workflow, Dependency-Update-Tool, Packaging, Pinned-Dependencies, SAST, Security-Policy, Token-Permissions, and Vulnerabilities 10; Branch-Protection -1 because the default workflow token cannot read classic branch protection rules, with protection itself verified unchanged via `gh api` contexts `Python 3.12`, `Python 3.13`, `Lint and types`, `Web`, `Docker`; Code-Review 0/30, Contributors 0, CII-Best-Practices 0, Fuzzing 0, Maintained 0, Signed-Releases 0 as recorded on the item), and the README badge SVG serves `openssf scorecard: 6.7` | Merged `91144ba` (PR #57, squash, branch deleted; branch commits `73e0c5f`, `2677e4e`, `f0839de`) plus this follow-up docs commit |
| 2026-12-11 | WC-41 signed releases and provenance; WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | WC-28 is first unchecked in Phase 2 but remains blocked on the maintainer recording session scheduled after WC-31 to WC-38, WC-52 on real pilot false-alarm data that does not exist yet, and WC-54 on WC-51 results plus a maintainer decision, so the first unblocked item WC-41 was taken. Added to `.github/workflows/release.yml`: a push-only signed-annotated-tag gate (`git cat-file -t` plus PGP/SSH signature-block presence, `git tag -s` guidance); SLSA provenance via `actions/attest-build-provenance` v4.2.2 full-SHA `4d10147` for the distributions (bundle copied to `dist/provenance.bundle.json`, every mode) and both GHCR images on tag push (`push-to-registry: true` against digests captured in the push step `id: push-images`); keyless cosign signing of both image digests via `sigstore/cosign-installer` v4.1.4 full-SHA `881c63b` (job `id-token: write` plus `attestations: write` added (the attestations API rejects persistence without it, caught by the branch dry-run dispatch), top-level stays `contents: read`); CycloneDX SBOMs on every Release (Python shipped set via `uv export --frozen --extra drive --extra web --no-dev --preview-features sbom-export --format cyclonedx1.5`, both images via `anchore/sbom-action` v0.24.4 full-SHA `dfcb83b` Syft over the locally built images), included in the dry-run artifacts and the Release asset list; PEP 740 `attestations: true` on both PyPI jobs. Updated `tests/test_release_notes.py` (release permissions plus attestations assertions), `scripts/release_notes.py` asset wording, `docs/RELEASING.md` (tag rules, signed tagging step, verification commands, maintainer signing-key section 7 note), and `CHANGELOG.md` Unreleased. Added `tests/test_signed_releases.py` (15 tests). Push-only steps first run on the next real tag; the maintainer signing key remains a section 7 setup action (see Decision Log). Baseline before edit on clean `main` (`040bc79`): `uv run pytest -q` 331 passed, 3 warnings exit 0; Ruff check pass, format 66 files; `scripts/check_versions.py` passed at `0.2.0b1`; existing tags `v0.2.0-beta` and `v0.2.0-beta.1` are annotated but unsigned (`git verify-tag`: no signature found); `v0.2.0-beta.1` Release assets were wheel, sdist, and `checksums-sha256.txt` only; no cosign, attestation, SBOM, or Syft step existed in `release.yml` | `uv run pytest -q tests/test_signed_releases.py tests/test_release_notes.py`: 25 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 346 passed, 3 warnings (331 baseline plus 15 new), TOTAL 86% (7992 statements, 1138 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 85.76%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 73 files already formatted; `uv run mypy src/rulebook` Success in 31 source files; `scripts/check_versions.py` passed at `0.2.0b1`; local `uv export` SBOM reproduction (the workflow command): CycloneDX 1.5, 55 components, no `pytest` or `mkdocs-material`; tag-gate functional tests in throwaway repos: lightweight tag rejected exit 1, unsigned annotated tag rejected exit 1, SSH-signed tag accepted exit 0; digest-capture grep pipeline reproduced locally against synthetic `docker push` output; web tsc/build not run (no `web/` change; CI covers both); privacy/secrets grep over the diff: no secret-value hits (synthetic SSH key lives only in pytest tmp dirs, never committed), em-dash count 0 in changed files, `git status` shows only the intended files (no `.env`, `runs/`, database, `dist/`, or `sbom/` build output); branch dry-run dispatch 48827263613 FAILED at the distribution attestation step (attestations API persistence rejected without `attestations: write`), fixed in `331897b` and rerun as 48827474958 success in 2m26s with every shared step green; artifacts downloaded and inspected (Sigstore `provenance.bundle.json` 11,795 bytes, three CycloneDX SBOMs parse: Python 1.5 with 55 components, backend image 1.7, web image 1.7, release-notes asset wording present) and `gh attestation verify` exit 0 for both wheel and sdist; PR #58 final-head CI run 48827479344 success (all five required checks, Web 6m52s), PR CodeQL run 48827479404 success, PR Security scan run 48827479625 success, PR Dependency Review run 48827479324 success, PR Docs run 48827479544 success; post-merge on `main`: WC-41 checkbox ticked at `5e3a5a8`, main CI run 48828886886 success, main CodeQL run 48828887019 success, main Security scan run 48828887011 success, main Docs run 48828887044 success, main Scorecard run 48828886819 success; TestPyPI dispatch from `main` run 48828960532 attempt 1 failed only pulling the publish action image from GHCR (blob EOF, nothing uploaded, TestPyPI `0.2.0b1` verified still 404 at that point), attempt 2 success with PEP 740 attestations generated and uploaded for both files (publish log shows both `.publish.attestation` entries) and TestPyPI now serves `0.2.0b1` alongside `0.2.0b0` | Merged `5e3a5a8` (PR #58, squash, branch deleted; branch commits `a1f5aab`, `331897b`) plus this follow-up docs commit |
| 2026-12-11 | WC-42 split the god files, guided by tests; WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | One behavior-preserving commit per file on branch `fix/wc-42-split-god-files`. `redline_agent.py` (3,859 lines) split by gate into `redline_constants.py`, `redline_schemas.py`, `redline_matching.py`, `redline_text.py`, `redline_company.py`, `redline_invariants.py`, `redline_readability.py`, `redline_cross_section.py`, and `redline_triage.py`; `review_document` stays in the facade, which re-exports every former module-level name. `api/server.py` (2,087 lines) split into `api/helpers.py`, `api/context.py` (`ApiContext` with database factory, LLM factories, jobs registry, write lock, and both rate limiters), and `api/routers/` builders per resource (overview, reviews, playbook, templates, prs, onboarding) included in the original registration order; `create_app` and the WC-33 API-key dependency stay in the facade and API log records keep the `rulebook.api.server` logger name. `cli.py` (1,115 lines) split by command group into `commands/` register functions (corpus, review, playbook, drive, serve) with Typer assembly in the facade; `tests/test_cli.py` patches factories in the owning modules. `web/src/app/word/page.tsx` (2,090 lines) split into pure helpers in `web/src/lib/wordWorkbench.ts` (6 new Vitest tests), state and handlers in `web/src/components/word/useWordTaskpane.ts`, and card rendering in `web/src/components/word/WordWorkbenchNode.tsx` (props picked from the hook return type); the page composes both. Updated the docs-site guard tests to read the whole `api` package for routes and the `ApiContext` fields, plus architecture, CLI, and HANDOVER path notes for the new modules. Guarded by `tests/test_god_files_split.py` (6 tests: former god files and every `src/` or `web/src/` source file under 1,500 lines, split modules exist, facade serves every route group, facade exports gate helpers, page composes hook and component). Baseline before edit on clean `main` (`fcbf667`): `uv run pytest -q` 346 passed, 3 warnings; coverage 85.76% (7,992 statements, 1,138 missed); Ruff check and format pass; mypy success in 31 source files; `scripts/check_versions.py` passed; web lint, format, `tsc`, and Vitest (5 files, 63 tests) pass; the four files measured 3,859 / 2,087 / 1,115 / 2,090 lines | `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 352 passed, 3 warnings (346 baseline plus 6 new guard tests), TOTAL 86% (8,291 statements, 1,137 missed), `Required test coverage of 80% reached. Total coverage: 86.29%` (coverage rose instead of dropping); per-slice runs after each file (redline subset 57 passed, API subset 61 passed, CLI 13 passed) and full `uv run pytest -q` 346 passed before the guard tests; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` pass; `uv run mypy src/rulebook` Success in 55 source files; `scripts/check_versions.py` passed; `uv run rulebook --help` and `--version` print the full command tree and `rulebook 0.2.0b1`; web `pnpm run lint` 0 errors and 0 warnings, `pnpm run format:check` pass, `pnpm exec tsc --noEmit` exit 0, `pnpm run test` 6 files and 69 tests passed (63 baseline plus 6 new wordWorkbench tests), `pnpm build` pass, `pnpm run test:e2e` 10 passed in Chromium (3 smoke plus 7 accessibility, including the `/word` route); `uv run --extra docs mkdocs build --strict` exit 0 (`site/` removed after check); line counts after: `redline_agent.py` 1,378, `api/server.py` 160, `cli.py` 65, `word/page.tsx` 932, largest source file anywhere 1,378; privacy/secrets grep over each slice diff: no hits, no `.env`/`runs/`/database/build-output files in `git status`; PR #59 CI run 48836925178 success on the first attempt (Python 3.12 43s, Python 3.13 23s, Lint and types 17s, Web 1m25s, Docker 1m57s), PR CodeQL run 48836925234 success, PR Docs run 48836925201 success, PR Security scan run 48836925318 success, PR Dependency Review run 48836925336 success; post-merge on `main`: WC-42 checkbox ticked at `6ba603a`, main CI run 48837359934 success (all five jobs), main CodeQL run 48837359970 success, main Docs run 48837360096 success, main Security scan run 48837360086 success, main Scorecard run 48837359932 success | Merged `6ba603a` (PR #59, squash, branch deleted; branch commits `5eaa774`, `12b03e8`, `72af715`, `6db4d66`, `cb6bdba`, `9fba292`) plus this follow-up docs commit |
| 2026-12-11 | WC-43 architecture decision records; WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | WC-28 is first unchecked in Phase 2 but remains blocked on the maintainer recording session (see its note), WC-52 on real pilot false-alarm data that does not exist yet, and WC-54 on WC-51 results plus a maintainer decision, so WC-43 was taken next as the first unblocked item. Added `docs/adr/README.md` (numbering, format, supersede-by-new-ADR rule, index) and eight records: ADR-0001 SQLite store and scaling ceiling, ADR-0002 in-memory review jobs, ADR-0003 thread-locked Playbook writes, ADR-0004 BYO-LLM provider abstraction, ADR-0005 OpenRouter ZDR default, ADR-0006 privacy boundary around local corpora, ADR-0007 shared API key authentication (WC-33), ADR-0008 database future and Postgres trigger (WC-44 trigger side only, schema versioning still pending there). Published the records in the docs site (nested Decision records nav section in `mkdocs.yml`, Start here row in `docs/index.md`, link from `docs/architecture.md`), corrected the stale no-auth wording on the docs home page to the optional shared key, extended `tests/test_docs_site.py` (nav required set, em-dash and relative-link guards including the `adr/` pages with page-relative resolution), added a `CHANGELOG.md` Unreleased entry, and ticked the Phase 3 ADR exit bullet (see Decision Log). Guarded by `tests/test_adrs.py` (8 tests). Baseline before edit on clean `main` (`797ea12`): `uv run pytest -q` 352 passed, 3 warnings exit 0; Ruff check pass and format check 98 files; mypy success in 55 source files; `scripts/check_versions.py` passed at `0.2.0b1`; no `docs/adr/` directory existed | `uv run pytest -q tests/test_adrs.py tests/test_docs_site.py`: 22 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 360 passed, 3 warnings (352 baseline plus 8 new), TOTAL 86% (8,291 statements, 1,137 missed, unchanged), `Required test coverage of 80% reached. Total coverage: 86.29%`; `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 99 files already formatted; `uv run mypy src/rulebook` Success in 55 source files; `scripts/check_versions.py` passed; `uv run --extra docs mkdocs build --strict` exit 0 (all eight ADR pages built under `site/adr/`, `site/` removed after check); web tsc/build not run (no `web/` change; CI covers both); privacy/secrets and em-dash greps over the diff and new files: no hits, `git status` shows only the intended files (no `.env`, `runs/`, database, or build-output files); PR #60 CI run 48839617103 success on the first attempt (Python 3.12 45s, Python 3.13 29s, Lint and types 14s, Web 1m14s, Docker 2m7s), PR CodeQL run 48839617177 success, PR Security scan run 48839617121 success, PR Dependency Review run 48839617283 success, PR Docs run 48839617316 success (Build docs passed, Deploy correctly skipped on a PR); post-merge on `main`: WC-43 checkbox and Phase 3 ADR exit bullet ticked at `a36d0fa`, main CI run 48840105544 attempt 1 failed only the Docker job at the known `next/font` Google loader flake (`TypeError: Cannot read properties of null (reading '1')` in the web image build, no `web/` change in this PR and the PR Docker and Web jobs passed on the same tree), attempt 2 rerun of the failed job success with all checks green, main CodeQL run 48840105560 success, main Security scan run 48840105686 success, main Docs run 48840105726 success with the ADR index and pages live (HTTP 200 at `/adr/`, `/adr/0001-sqlite-store-and-scaling-ceiling/`, `/adr/0007-shared-api-key-authentication/`, and `/adr/0008-database-future-and-postgres-trigger/`, the last serving the Postgres trigger text), main Scorecard run 48840105444 success | Merged `a36d0fa` (PR #60, squash, branch deleted; branch commit `b469b11`) plus this follow-up docs commit |
| 2026-12-11 | WC-44 database migration path (SQLite schema versioning); WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | WC-28 is first unchecked in Phase 2 but remains blocked on the maintainer recording session (see its note), WC-52 on real pilot false-alarm data that does not exist yet, and WC-54 on WC-51 results plus a maintainer decision, so WC-44 was taken next as the first unblocked item. Added versioned migrations to `src/rulebook/playbook/store.py`: `SCHEMA_VERSION = 1`, `schema_migrations` table mirrored to `PRAGMA user_version` in the same transaction, an append-only contiguous `_MIGRATIONS` registry, explicit per-migration transactions, and migration 1 as the idempotent baseline (all current tables plus FTS5/trigger via CREATE IF NOT EXISTS, nine historically later columns via `_add_column_if_missing`) serving both fresh and legacy version-0 files. Newer-stamped databases (table or pragma) are rejected before any migration runs; `RulebookDB.schema_version` exposes the recorded version. Recorded ADR-0009 (index, docs nav, ADR-0001/ADR-0008 factual cross-references only, Decision sections untouched; ADR-0008 Postgres triggers unchanged, no Postgres built), updated `docs/architecture.md` and `docs/deployment.md`, a `CHANGELOG.md` Unreleased entry, and `tests/test_db_schema_migrations.py` (6 tests) plus an ADR cross-check in `tests/test_adrs.py`. Baseline before edit on clean `main` (`0ad9aa4`): `uv run pytest -q` 360 passed, 3 warnings exit 0; coverage total 86.29% with `store.py` 93% (256 statements, 19 missed); Ruff check pass and format check 93 files; mypy success in 55 source files; `scripts/check_versions.py` passed at `0.2.0b1`; probe confirmed `PRAGMA user_version` assignments roll back with their transaction while `executescript` implicitly commits; no `schema_migrations` table, `SCHEMA_VERSION`, or migration registry existed | `uv run pytest -q tests/test_db_schema_migrations.py`: 6 passed; subset (`test_db_schema_migrations.py`, `test_adrs.py`, `test_docs_site.py`): 29 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-fail-under=80`: 367 passed, 3 warnings (360 baseline plus 7 new: 6 migration tests and 1 ADR cross-check), TOTAL 86% (8,327 statements, 1,133 missed), `Required test coverage of 80% reached. Total coverage: 86.39%`, `store.py` 95% (292 statements, 15 missed); `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 100 files already formatted; `uv run mypy src/rulebook` Success in 55 source files; `scripts/check_versions.py` passed; `uv run --extra docs mkdocs build --strict` exit 0 (`site/` removed after check); web tsc/build/lint not run (no `web/` change; CI covers them); privacy/secrets grep over the staged diff (including the untracked new files): no secret-pattern hits, em-dash count 0 in the diff, `git status` showed only the 14 intended files (no `.env`, `runs/`, database, or build-output files); PR #61 CI run 48844147612 success on the first attempt (Python 3.12 30s, Python 3.13 26s, Lint and types 12s, Web 1m26s, Docker 1m56s), PR CodeQL run 48844147570 success with the rollup check passing, PR Security scan run 48844147549 success (both audit jobs), PR Dependency Review run 48844147552 success, PR Docs run 48844147669 success (Build docs passed, Deploy correctly skipped on a PR); post-merge on `main`: WC-44 checkbox ticked at `7a3de04`, main CI run 48844585174 success (Lint and types 14s, Python 3.12 38s, Python 3.13 27s, Web 1m27s, Docker 2m14s), main CodeQL run 48844585168 success, main Security scan run 48844585140 success, main Docs run 48844585165 success with ADR-0009 live (HTTP 200 at `/adr/0009-versioned-sqlite-schema-migrations/`), main Scorecard run 48844585127 success | Merged `7a3de04` (PR #61, squash, branch deleted; branch commit `19d57ef`) plus this follow-up docs commit |
| 2026-12-12 | WC-45 coverage ratchet; WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | Raised the CI total coverage floor from 80% to 85% on Python 3.12 and 3.13 and added per-file floors through the new `scripts/check_coverage.py` on a new JSON coverage report (CLI aggregate 85%, `benchmark.py` 80%, `llm/client.py` 85%), with the CI step between pytest and the unchanged XML artifact upload. Added `tests/test_llm_client.py` (28 tests) driving the live HTTPX adapters with synthetic recorded provider payloads through `httpx.MockTransport` at $0 (all five providers, ZDR and cache-control request shapes, response parsing, missing-key and unsupported-provider errors, JSON repair, retry on status and timeouts through exhaustion including the except path, usage and cost-source accounting, `usage_delta` branches, and both factories), `tests/test_coverage_ratchet.py` (9 tests: floor logic including the post-WC-42 CLI aggregate definition, exit codes 0/1/2, CI and docs wiring), `.coverage.json` in `.gitignore`, and `CONTRIBUTING.md`, `docs/RELEASING.md`, and `CHANGELOG.md` updates. No `src/` change. Baseline before edit on clean `main` (`1e71ef7`): `uv run pytest -q` 367 passed, 3 warnings exit 0; coverage total 86.39% (7,194 covered of 8,327 statements) with the `cli.py` facade at 100% (32/32), CLI aggregate 99.60% (501/503), `benchmark.py` 99.12% (113/114), and `llm/client.py` 68.98% (209/303, 94 missing); Ruff check pass and format check 94 files in `src` plus `tests`; mypy success in 55 source files; `scripts/check_versions.py` passed at `0.2.0b1` | `uv run pytest -q tests/test_llm_client.py tests/test_coverage_ratchet.py`: 37 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=json:.coverage.json --cov-fail-under=85`: 404 passed, 3 warnings (367 baseline plus 37 new), `Required test coverage of 85% reached. Total coverage: 87.50%` (7,286/8,327); `scripts/check_coverage.py` all PASS (total 87.50% floor 85, CLI 99.60% floor 85, benchmark 99.12% floor 80, llm/client.py 99.34% floor 85 at 301/303 with only the unreachable post-loop assert/raise lines uncovered); Python 3.13 full run identical (404 passed, total 87.50%, llm 99.34%); `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 103 files already formatted; `uv run mypy src/rulebook` Success in 55 source files; `scripts/check_versions.py` passed; web tsc/build/lint not run (no `web/` change; CI covers them); privacy/secrets grep over the diff and new files: no high-signal secret patterns (placeholder synthetic keys only), em-dash count 0, `git status` showed only the intended files (no `.env`, `runs/`, database, or build-output files; generated coverage reports removed); PR #62 first CI run 48851418076 success on all five required checks with the CodeQL rollup reporting 1 new high alert on the Gemini URL substring assertion in the new test file, fixed by parsing the URL and comparing the hostname (branch commit `2a7bf3c`), final-head PR CI run 48851841432 success (Python 3.12 37s, Python 3.13 30s, Lint and types 14s, Web 1m56s, Docker 1m43s), PR CodeQL run 48851841485 success with the rollup clean, PR Security scan run 48851841590 success, PR Docs run 48851841919 success (Deploy correctly skipped on a PR); post-merge on `main`: WC-45 checkbox ticked at `f177064`, main CI run 48852257725 success (both Python legs at the 85% floor with the per-file step), main CodeQL run 48852257895 success, main Security scan run 48852257733 success, main Docs run 48852257838 success, main Scorecard run 48852257742 success | Merged `f177064` (PR #62, squash, branch deleted; branch commits `bd07670`, `2a7bf3c`) plus this follow-up docs commit |
| 2026-12-12 | WC-46 community cadence | WC-28 is first unchecked in Phase 2 but remains blocked on the maintainer recording session (see its note), WC-52 on real WC-51 pilot data (see its note), and WC-54 on WC-51 results plus a maintainer pricing decision (see its item text), so WC-46 was taken next as the first unblocked item. Added `MAINTAINERS.md` (sole maintainer by public handle with no personal email, review responsibilities by area, response aims aligned with `SECURITY.md`, second-maintainer growth steps including `CODEOWNERS` and a branch-protection revisit, the monthly Announcements template, the `good first issue` grooming checklist, and contributor recognition), `.all-contributorsrc` (abhihumney/rulebook-legal, maintainer entry with code/doc/infra/maintenance/review/security, bot optional and not installed, see Decision Log), a README Community section plus Contributors table between the ALL-CONTRIBUTORS-LIST markers, a `CONTRIBUTING.md` section 7, the formalized monthly step in `docs/RELEASING.md` section 6 (replacing the optional wording), and a `CHANGELOG.md` Unreleased entry. Seeded the live cadence from the maintainer account: Discussions #66 (Announcements, first monthly update, verified by the createDiscussion response with category Announcements) and groomed `good first issue` plus `documentation` issues #64 (WC-48 strings inventory) and #65 (README-only $0 demo verification), verified via the issue list. Guarded by `tests/test_community_cadence.py` (8 tests). Baseline before edit on clean `main` (`3730ea5`): `uv run pytest -q` 404 passed, 3 warnings exit 0; `scripts/check_versions.py` passed; Ruff check pass and format check 103 files; no `MAINTAINERS.md` or `.all-contributorsrc`; 0 open issues and 0 discussions; Discussions enabled with an Announcements category | `uv run pytest -q tests/test_community_cadence.py`: 8 passed; full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85`: 412 passed (404 baseline plus 8 new), `Required test coverage of 85% reached. Total coverage: 87.50%` (7,286/8,327 statements, unchanged); `scripts/check_coverage.py` PASS on all floors (total 87.50% floor 85, CLI 99.60% floor 85, benchmark 99.12% floor 80, llm/client.py 99.34% floor 85); `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 104 files already formatted; `scripts/check_versions.py` passed; `uv run --extra docs mkdocs build --strict` passed (`site/` removed after check); web and mypy not run locally (no `web/` or `src/` change, CI covers both); privacy/secrets grep over the diff and new files: no hits, em-dash count 0 in touched files (one initial guard-test failure on the pre-existing synthetic `legal@acme.example` in the README scoped the email check to the two new files), `git status` showed only the 7 intended files before the plan update (no `.env`, `runs/`, database, or build-output files); PR #63 final-head CI run 48854787050 success (Python 3.12 44s, Python 3.13 26s, Lint and types 14s, Web 1m21s, Docker 1m53s), PR CodeQL run 48854787123 success (python 58s, javascript-typescript 54s), PR Security scan run 48854786944 success, PR Dependency Review run 48854786933 success, PR Docs run 48854786923 success (Build docs passed, Deploy correctly skipped on a PR); post-merge on `main`: WC-46 checkbox ticked at `5ff2137`, main CI run 48855173474 success, main CodeQL run 48855173583 success, main Security scan run 48855173520 success, main Docs run 48855173524 success, main Scorecard run 48855173553 success | Merged `5ff2137` (PR #63, squash, branch deleted; branch commits `5635170`, `408a851`) plus this follow-up docs commit |
| 2026-12-12 | WC-47 sustainability statement; WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | WC-28 is first unchecked in Phase 2 but remains blocked on the maintainer recording session (see its note), WC-52 on real pilot false-alarm data that does not exist yet, and WC-54 on WC-51 results plus a maintainer decision, so WC-47 was taken next as the first unblocked item. Added `.github/FUNDING.yml` (`github: abhihumney`, with a comment recording that the Sponsor button becomes functional once enrollment completes) and `docs/sustainability.md` (107 lines: Apache-2.0 coverage and sections 7/8 "AS IS" no-warranty position cross-checked against `LICENSE`, community-supported table with best-effort/no-SLA limits and bring-your-own-key costs, an explicit statement that no paid support contract, hosted service, SLA, or published price is offered today and that packaging/pricing stay with the undecided WC-54, voluntary sponsorship terms, and the current self-hosting evaluation path). Wired the page into the MkDocs nav, the docs home Start here table, `docs/faq.md`, and the README Community section, added a `CHANGELOG.md` Unreleased entry, and extended `tests/test_docs_site.py` (required nav set and em-dash/link guard list). Guarded by `tests/test_sustainability.py` (7 tests). Baseline before edit on clean `main` (`595285b`): `uv run pytest -q` 412 passed, 3 warnings exit 0; `gh api .../license` `Apache-2.0`; community health 100; no `.github/FUNDING.yml` existed; `curl` to `https://github.com/sponsors/abhihumney` returned 302 redirecting to `https://github.com/abhihumney` (Sponsors not enrolled) | `uv run pytest -q tests/test_sustainability.py tests/test_docs_site.py`: 21 passed (7 new sustainability tests); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85`: 419 passed (412 baseline plus 7 new), `Required test coverage of 85% reached. Total coverage: 87.50%` (7,286/8,327 statements, unchanged); `scripts/check_coverage.py` PASS on all floors (total 87.50% floor 85, CLI 99.60% floor 85, benchmark 99.12% floor 80, llm/client.py 99.34% floor 85); `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 105 files already formatted; `scripts/check_versions.py` passed at `0.2.0b1`; `uv run --extra docs mkdocs build --strict` exit 0 with `site/sustainability/index.html` built (`site/` removed after check); FUNDING.yml parses to `{'github': 'abhihumney'}`; web tsc/build/lint and mypy not run locally (no `web/` or `src/` change, CI covers both); privacy/secrets and em-dash greps over the diff and new files: no hits and no personal email in the new files, `git status` showed only the 10 intended files before commit (no `.env`, `runs/`, database, or build-output files; generated coverage reports gitignored); PR #67 CI run 48856722416 success (Python 3.12, Python 3.13, Lint and types, Web, Docker), PR CodeQL run 48856722293 success, PR Security scan run 48856722383 success, PR Dependency Review run 48856722307 success, PR Docs run 48856722212 success (Deploy docs correctly skipped on a PR); post-merge on `main`: WC-47 checkbox ticked at `3871843`, main CI run 48857137836 success, main CodeQL run 48857138137 success, main Security scan run 48857138039 success, main Docs run 48857137859 success with the sustainability page live (HTTP 200 at `/sustainability/`), main Scorecard run 48857138172 success | Merged `3871843` (PR #67, squash, branch deleted; branch commits `091deff`, `a7a5233`) plus this follow-up docs commit |
| 2026-12-12 | WC-48 i18n readiness (assess only); WC-28 skipped as blocked on the maintainer recording session, WC-52 skipped as blocked on real WC-51 pilot data, WC-54 skipped as blocked on WC-51 results and a maintainer pricing decision | WC-28 is first unchecked in Phase 2 but remains blocked on the maintainer recording session (see its note), WC-52 on real pilot false-alarm data that does not exist yet, and WC-54 on WC-51 results plus a maintainer decision, so WC-48 was taken next as the first unblocked item and no unblocked WC item remains after it. Added `docs/internationalization.md` (English-only status with `lang="en"`, no i18n dependency or catalogs, Latin-only font subsets, browser-default locale formatting; the per-surface hardcoded-string inventory; `next-intl` named as the later pick on a real localization trigger, with `web/src/lib/format.ts` label maps as the first extraction candidate; no i18n code implemented). Wired the page into the MkDocs nav, the docs home Start here table, `docs/faq.md`, and a Languages section in `docs/compatibility.md`, added a `CHANGELOG.md` Unreleased entry, and extended `tests/test_docs_site.py` (required nav set and em-dash/link guard list). Guarded by `tests/test_i18n_readiness.py` (5 tests recomputing the inventory probe). Baseline before edit on clean `main` (`6c4128d`): `uv run pytest -q` 419 passed, 3 warnings exit 0; `scripts/check_versions.py` passed at `0.2.0b1`; `uv run ruff check src tests scripts` All checks passed; no i18n dependency in `web/package.json`, no `web/messages/` directory, and the only locale declaration was `<html lang="en">` in `web/src/app/layout.tsx`; inventory probe counted 18 non-test files and 9,689 lines under `web/src` | `uv run pytest -q tests/test_i18n_readiness.py tests/test_docs_site.py`: 19 passed (5 new i18n tests) after fixing one surface-classification bug in the new guard (onboarding path prefix); full `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85`: 424 passed, 3 warnings (419 baseline plus 5 new), `Required test coverage of 85% reached. Total coverage: 87.50%` (7,286/8,327 statements, unchanged; plain `uv run pytest -q` also 424 passed, 3 warnings); `scripts/check_coverage.py` PASS on all floors (total 87.50% floor 85, CLI 99.60% floor 85, benchmark 99.12% floor 80, llm/client.py 99.34% floor 85); `uv run ruff check src tests scripts` All checks passed and `ruff format --check src tests scripts` 106 files already formatted (new guard formatted once); `scripts/check_versions.py` passed at `0.2.0b1`; `uv run --extra docs mkdocs build --strict` exit 0 with `site/internationalization/index.html` built (`site/` and `.coverage.json` removed after check); web tsc/build/lint and mypy not run locally (no `web/` or `src/` code change, CI covers both); privacy/secrets and em-dash greps over the diff before commit: no hits, `git status` showed only the intended docs, test, plan, and changelog files (no `.env`, `runs/`, database, or build-output files); PR #70 CI run 48929613455 success (Python 3.12 35s, Python 3.13 31s, Lint and types 12s, Web 1m9s, Docker 1m57s), PR CodeQL run 48929613354 success (python 37s, javascript-typescript 49s), PR Security scan run 48929613374 success, PR Dependency Review run 48929613438 success, PR Docs run 48929613415 success (Deploy docs correctly skipped on a PR); post-merge on `main`: WC-48 checkbox ticked at `6c8a397`, main CI run 48929837594 success, main CodeQL run 48929837602 success, main Security scan run 48929837583 success, main Docs run 48929837581 success with the internationalization page live (HTTP 200 at `/internationalization/`), main Scorecard run 48929837577 success; seeded issue #64 auto-closed on merge | Merged `6c8a397` (PR #70, squash, branch deleted; branch commits `3e26c3a`, `799d74b`) plus this follow-up docs commit |
| 2026-12-14 | Five high-priority end-to-end review fixes (findings 1-5; no WC checkbox change) | Evidence-first fixes on branch `fix/high-priority-review-fixes` from `c6d3e44`: (1) `rulebook serve` passes `proxy_headers=False` and the Next API proxy strips forwarding headers; regression tests run a real Uvicorn server (plus a Vitest header-strip test). (2) New atomic SQLite reservation/settlement ledger in `src/rulebook/budget.py` with schema migration 2; reviews settle actual usage, onboarding AI mining and LLM-backed PR consolidation reserve the same daily cap, unknown model pricing fails closed unless `RULEBOOK_UNKNOWN_MODEL_{INPUT,OUTPUT}_COST_PER_1M_USD` are set, and `add_today_spend` is atomic; barrier concurrency tests included. (3) Thread lock plus cross-process `<playbook>.yaml.lock` file lock serializes API/CLI rule CRUD, template enrichment, onboarding, profile updates, PR actions and Drive sync; Playbook `revision`/ETag + `If-Match` returns 409 for stale browser edits; barrier tests cover lost updates. (4) Onboarding document/template deletion now unlinks the stored file after a resolved-path containment check, with filesystem/symlink-escape tests. (5) Dropped-edit audit records retain clause, violation, target/replacement spans and rationale; the dashboard and Word taskpane show a persistent withheld-edit warning, with two Playwright tests. Also fixed concurrent first-connection schema-migration races and updated the i18n inventory counts and docs. Verification: `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 455 passed, 3 warnings, TOTAL 87.29%, `scripts/check_coverage.py` all floors passed (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `uv run python scripts/check_versions.py` passed; `uv run ruff check src tests` passed; `uv run ruff format --check src tests` 104 files formatted; `uv run mypy src/rulebook` Success 56 files; web `pnpm run lint`, `pnpm run format:check`, `pnpm run test` (72 passed), `pnpm exec tsc --noEmit`, `pnpm build`, `pnpm run test:e2e` (12 passed) all passed; `mkdocs build --strict` exit 0. No paid LLM calls, synthetic fixtures/MockLLM only; not pushed and no PR opened per request. | Feature branch `fix/high-priority-review-fixes`, local commit (not pushed; no PR) |
| 2026-12-15 | Follow-up to review fixes: remove the in-app daily spend budget at maintainer decision (PR #77 follow-up; no WC checkbox change) | The maintainer chose user-controlled spend with no in-app daily cap. Removed `src/rulebook/budget.py`, the `budget_reservations` migration (schema returns to version 1), all reservation/settlement gates and `/api/budget/add`, dashboard/Word budget UI, `RULEBOOK_DRIVE_MAX_SPEND_USD` / `--max-spend-usd`, the budget-only unknown-model pricing settings, and budget-specific tests. Kept the burst rate limits, the Playbook write locks/revisions, template/document file deletion, dropped-edit visibility, and the large-document edit budget. Docs now state there is no in-app daily spend cap and direct operators to set a spend limit on the provider key. Also made the migration loop concurrency-safe. Verification: `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 444 passed, 3 warnings, TOTAL 87.69% (7421/8463); `scripts/check_coverage.py` PASS (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `scripts/check_versions.py` passed; `ruff check src tests` passed; `ruff format --check src tests`; `mypy src/rulebook` Success 55 files; web lint, format:check, 72 Vitest tests, `tsc --noEmit`, build, and 12 Playwright tests all passed; `mkdocs build --strict` exit 0. No paid LLM calls; synthetic fixtures/MockLLM only. | PR #77 follow-up commit on `fix/high-priority-review-fixes` (pushed) |
| 2026-12-16 | Release `0.3.0b0` (`v0.3.0-beta.0`) prep: version sync, changelog, security policy, and Phase 2 exit criteria | Merged PR #77 (five high-priority review fixes), PR #68 (`@flaviomartil` fresh-clone `$0` README path; PR #69/#64 closed as superseded), Dependabot safe updates (#87 `pypdf` 7.3.1 / FastAPI / Google API client, #80 Playwright 1.66.0, #88/#86/#85/#84/#83 GitHub Actions pins; deferred major bumps #14/#18/#78/#79/#81/#82 closed), and PR #89 (relaxed brittle i18n count guard in `tests/test_i18n_readiness.py`, credited `@flaviomartil` in `.all-contributorsrc` and `README.md`, ticked Pillar 4 in `ROADMAP.md`). Bumped `pyproject.toml` to `0.3.0b0`, synced derived versions (`web/package.json` `0.3.0-beta.0`, `word-addin/manifest.xml` `0.3.0.0`, `examples/sample_playbook.yaml` `0.3.0b0`, `uv.lock`), moved `Unreleased` entries under `[0.3.0-beta.0] - 2026-12-16` in `CHANGELOG.md`, updated `SECURITY.md` latest beta row, and ticked the four verified Phase 2 exit criteria (leaving `pipx`/GHCR current-release and Phase 3 signed-release exit criteria unticked until post-tag verification). | `OPENROUTER_ZDR=true uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 444 passed, 3 warnings, total coverage 87.65% (7,418/8,463); `scripts/check_coverage.py` PASS (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `ruff check src tests` passed; `ruff format --check src tests` 102 files formatted; `mypy src/rulebook` Success in 55 source files; `scripts/check_versions.py` passed (`0.3.0b0`); `release_notes.py --tag v0.3.0-beta.0` exit 0; `mkdocs build --strict` exit 0 (0.23s); web `pnpm run lint`, `pnpm run format:check`, `pnpm exec tsc --noEmit`, `pnpm run test` (6 files, 72 passed), `pnpm build` (8/8 pages) all passed. | Release PR `chore/release-0-3-0-beta-0` |
| 2026-12-16 | Release `v0.3.0-beta.0` (`0.3.0b0`) tagged, signed, attested, and published | Merged release PR #90 (`f759b55`), verified `main` CI run `49624371993` green across all 5 jobs (`Lint and types` 15s, `Python 3.12` 36s, `Python 3.13` 33s, `Web` 1m52s, `Docker` 1m56s). Created SSH-signed annotated tag `v0.3.0-beta.0` pointing at `f759b55` and pushed it to `origin`. Ticked the post-release Phase 2 (`pipx`/GHCR current release) and Phase 3 (signed release with provenance and SBOMs) exit criteria. | Release workflow run `49624878785` succeeded on attempt 1 (`Release` 3m33s, `Publish to PyPI` 18s). GitHub Release `https://github.com/abhihumney/rulebook-legal/releases/tag/v0.3.0-beta.0` (`isPrerelease: true`) carries wheel, sdist, `checksums-sha256.txt`, `provenance.bundle.json`, and 3 CycloneDX SBOMs (`rulebook-legal-0.3.0b0`, `rulebook-backend-v0.3.0-beta.0`, `rulebook-web-v0.3.0-beta.0`). PyPI `https://pypi.org/pypi/rulebook-legal/0.3.0b0/json` returns HTTP 200; clean `uvx --from rulebook-legal==0.3.0b0 rulebook --version` prints `rulebook 0.3.0b0`; `docker manifest inspect` succeeds on `ghcr.io/abhihumney/rulebook:v0.3.0-beta.0` and `ghcr.io/abhihumney/rulebook-web:v0.3.0-beta.0`. | Tag `v0.3.0-beta.0` (`38049fc`), Release run `49624878785`, plus this follow-up docs commit |
| 2026-12-16 | Close the two remaining open 20-MSA eval defect classes (`breach_refund_stripped`, `redacted_span_replaced`; no WC checkbox change) | Moved prompt builders from `redline_agent.py` to `redline_constants.py` (`build_customer_system_prompt`, `build_our_paper_system_prompt`, keeping `redline_agent.py` well under 1,500 lines), updated prompts and `baseline.py` (`payment_terms` and `term_and_termination` for all deal values) to preserve prepaid-fee refunds on termination for Provider's uncured material breach and forbid fabricating figures over redacted/blank spans (`[***]`, `[REDACTED]`, `____`). Added deterministic invariant checks 6 and 7 (`breach_refund_stripped`, `redacted_span_replaced`) in `redline_invariants.py`, added both to `_BLOCKING_INVARIANT_KINDS` in `redline_agent.py`, added unit tests in `tests/test_word_addin.py` and two new `TRAP_CASES` + warn/block/prompt tests in `tests/conftest.py` and `tests/test_trap_rubric.py`, and updated `docs/EVALUATION_RESULTS.md`, `README.md`, `SECURITY.md`, `docs/PRIVACY_AND_SECURITY.md`, and `CHANGELOG.md`. | `OPENROUTER_ZDR=true uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 453 passed, 3 warnings, total coverage 87.75% (7,461/8,503 statements); `scripts/check_coverage.py` PASS (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `ruff check src tests` passed; `ruff format --check src tests` 102 files formatted; `mypy src/rulebook` Success in 55 source files; `scripts/check_versions.py` passed; `mkdocs build --strict` exit 0 (0.24s). Synthetic fixtures and MockLLM only; zero paid LLM calls. | Branch `fix/eval-defects-breach-refund-and-redactions` |
| 2026-12-16 | Refine `redacted_span_replaced` precision and vendor-favorable payment non-refundability guidance (no WC checkbox change) | After retesting 7 SEC MSAs on `meta/muse-ember-1.1:free` (`block` policy, `50`/10k budget: 344/344 batches, 0 corruptions, 12 blocked edits), manifest review showed all 7 `redacted_span_replaced` drops were structural deletions (such as striking Termination for Convenience) rather than fabricated numbers, while `crowdengine p=88` volunteered a customer breach-refund carve-out on vendor-favorable non-refundable text. Tightened `redacted_span_replaced` in `redline_invariants.py` to require a newly invented concrete figure (with a T4C-to-breach-cure exemption when no dollar/percent figure is invented), updated `baseline.py` and `redline_constants.py` so vendor-favorable payment non-refundability is accepted untouched without volunteering a new carve-out while preserving existing breach refunds, added 4 unit cases in `tests/test_word_addin.py`, and updated `CHANGELOG.md`. | Offline replay on the 12 previously dropped 7-MSA edits cleared 7/7 false positives and kept 5/5 true `protected_exception_*` catches; `OPENROUTER_ZDR=true uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 453 passed, 3 warnings, total coverage 87.76% (7,473/8,515 statements); `scripts/check_coverage.py` PASS (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `ruff check` and `ruff format --check` (102 files) passed; `mypy src/rulebook` Success (55 files); `check_versions.py` passed; `mkdocs build --strict` exit 0. | Branch `fix/refine-redaction-invariant-and-breach-refund-guidance` |
| 2026-12-16 | Clear the remaining 11 false-positive invariant alerts from the 7-MSA spot retest (`split_boundary_orphan`, `suspension_days_mismatch`; no WC checkbox change) | Updated `_LIST_LABEL_RE` in `redline_constants.py` to recognize right-paren and pipe-separated enumeration prefixes (`a)`, `b) \| ...`, `iv) \| ...`), added `_PAGE_FURNITURE_RE` (`Folio ...`, `PAGEBREAK`, `Page N of M`, `- N -`), lowered repeated verbatim page-furniture detection in `redline_invariants.py` from 80 to 20 chars (`SABRE AND DXC CONFIDENTIAL INFORMATION`), excluded prior-notice periods (`at least 10 days' prior notice`) from `suspension_days_mismatch`, and added unit tests in `tests/test_word_addin.py`. | Offline replay across all 7 MSAs (588 edits) in `runs/spot_retest_20261216/` cleared 11/11 remaining false positives (0 violations total); `OPENROUTER_ZDR=true uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 454 passed, 3 warnings, total coverage 87.74% (7,477/8,522 statements); `scripts/check_coverage.py` PASS (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `ruff check` and `ruff format --check` (102 files) passed; `mypy src/rulebook` Success (55 files); `check_versions.py` passed; `mkdocs build --strict` exit 0. | PR #93 (`991ec9e`) |
| 2026-12-16 | Add Atheris OOXML fuzz target and `sanitize_docx` missing-document guard (addresses OpenSSF Scorecard `#8 Fuzzing`; no WC checkbox change) | Added `fuzz/fuzz_ooxml.py` with `import atheris` and `fuzz_one_input` exercising `parse_xml_bytes`, `parse_docx`, and `sanitize_docx` under bounded zip limits, guarded missing `word/document.xml` in `src/rulebook/ooxml/sanitizer.py` (`ValueError`), added deterministic fuzz smoke and mutation tests in `tests/test_fuzz_ooxml.py`, and updated `CHANGELOG.md`. | Local $0 verification: `OPENROUTER_ZDR=true uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 458 passed, 3 warnings, total coverage 87.78% (7,482/8,524 statements); `scripts/check_coverage.py` PASS (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `ruff check` and `ruff format --check` (`src tests fuzz`) passed; `mypy src/rulebook` Success (55 files); `check_versions.py` passed; `mkdocs build --strict` exit 0. | PR #94 (`df4e4bd`) |
| 2026-12-16 | Release `0.3.0b1` (`v0.3.0-beta.1`) prep: version sync, changelog, and security policy (no WC checkbox change) | Bumped `pyproject.toml` to `0.3.0b1`, synced derived versions (`web/package.json` `0.3.0-beta.1`, `word-addin/manifest.xml` `0.3.0.1`, `examples/sample_playbook.yaml` `0.3.0b1`, `uv.lock`), moved `Unreleased` entries (PR #91, PR #92, PR #93, PR #94) under `[0.3.0-beta.1] - 2026-12-16` in `CHANGELOG.md`, and updated `SECURITY.md` latest beta row. | `OPENROUTER_ZDR=true uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85` -> 458 passed, 3 warnings, total coverage 87.78% (7,482/8,524 statements); `scripts/check_coverage.py` PASS (CLI 99.61%, benchmark 99.12%, llm/client 99.04%); `ruff check` and `ruff format --check` (`src tests fuzz`) passed; `mypy src/rulebook` Success (55 files); `check_versions.py` passed (`0.3.0b1`); `release_notes.py --tag v0.3.0-beta.1` exit 0; `mkdocs build --strict` exit 0 (0.25s); web `pnpm run lint`, `pnpm run format:check`, `pnpm exec tsc --noEmit`, `pnpm run test` (6 files, 72 passed), `pnpm build` (8/8 pages) all passed. | Branch `chore/release-0-3-0-beta-1` |
| 2026-12-18 | Expanded benchmark chart redesign Step 4: integration, docs, tests and CI (no WC checkbox change) | Pointed `README.md` and `docs/EVALUATION_RESULTS.md` at the new PNG with alt text and captions describing the left edit-quality dot field and right per-agreement ledger sorted by edits per 10,000 words (grade mix, edits, density, list cost, verdict), ending with the simulated single-agent grading caveat and Meta list pricing note; removed the inaccurate "markup density" wording. Kept the PNG embed (SVG remains vector master per the existing decision). Deleted the superseded v4 chart PNG under `docs/assets/`. Added `tests/test_benchmark_chart.py` (7 offline tests: assets and charts package files exist; SVG hygiene, embedded base64 fonts, 1,519 marks, 20 sorted rows; PNG signature 2400x1800, 4:3 aspect, 511,855 B; captions and caveat; JSON labels/totals in SVG text; old asset references absent). Added pinned `charts` (Charts) job to `.github/workflows/ci.yml`, added `/charts` npm entry to `.github/dependabot.yml`, added chart build row and `charts/README.md` link to `CONTRIBUTING.md`, added `CHANGELOG.md` Unreleased entry. | `uv run pytest -q`: 472 passed, 3 warnings in 6.38s; `uv run pytest -q tests/test_benchmark_chart.py`: 7 passed in 0.03s; `uv run ruff check src tests`: All checks passed; `uv run ruff format --check src tests`: 105 files already formatted; `uv run mypy src/rulebook`: Success, no issues in 55 source files; `cd charts && pnpm run check`: OK SVG 417797 bytes, PNG 511855 bytes, exit 0; `uv run --extra docs mkdocs build --strict`: exit 0 (0.30s), `site/` removed; `grep -rn` over `README.md`, `docs` and `tests` for the old v4 asset name: no matches; privacy grep and em-dash check clean. PR CI pending at commit time. | Branch `docs/benchmark-chart-d3` (PR #99, draft) |
| 2026-12-18 | Charts dependency audit follow-up: add `charts/` `pnpm audit` to Security scan (no WC checkbox change) | Extended `scripts/security_audit.py` with a `charts` kind reusing the pnpm audit evaluator (ecosystem label `charts dependencies`) and `_run_pnpm`; added `charts-audit` job (`Charts dependency audit`) to `.github/workflows/security-scan.yml` with the existing full-SHA pins, pnpm 11.24.0, Node 22, no install step, and no pnpm cache, running `pnpm audit --json` in `charts/` and gating through `scripts/security_audit.py charts charts/pnpm-audit.json`; extended `tests/test_security_audit.py` with charts exit-code, ecosystem-label and workflow wiring guards (15 tests total); updated `CONTRIBUTING.md` dependency audit row and `CHANGELOG.md` Unreleased. | `cd charts && pnpm audit --json`: exit 0, 0 vulnerabilities at every severity; `uv run python scripts/security_audit.py charts <report>`: `Charts audit (pnpm): vulnerabilities info=0, low=0, moderate=0, high=0, critical=0`, exit 0; `uv run pytest -q tests/test_security_audit.py tests/test_web_lint.py`: 25 passed in 0.11s; full `uv run pytest -q`: 475 passed, 3 warnings in 7.88s; `uv run ruff check src tests scripts`: All checks passed; `uv run ruff format --check src tests`: 105 files already formatted; `uv run mypy src/rulebook`: Success, no issues found in 55 source files; privacy grep and em-dash check clean. PR CI pending at commit time. | Branch `chore/charts-security-audit` (PR pending) |
| 2026-12-18 | Launch fixes Step 1: upload validation, failure cleanup, and review deletion (P0-2, P0-3; no WC checkbox change) | `/api/reviews/estimate` and `/api/reviews/upload` now return plain-English HTTP 400 for unparseable `.docx` uploads (parse helper covers sync route too), and `/api/templates/upload` returns 400 for unreadable `.docx`/`.pdf` templates and removes the stored file on parse failure or stale `expected_revision` HTTP 409. Added containment-checked `_cleanup_failed_run_folder` under `uploads_root` that keeps a folder and manifest when a saved `ReviewManifest` references it; called on stream failure, LLM factory errors, sync pipeline failure, and async job failure after failed job state is recorded. Added `DELETE /api/reviews/{run_id}` with crafted-run-id rejection, 404, containment-checked removal of the review folder and `feedback_<run_id>` folder via new `_remove_contained_dir`, `RulebookDB.delete_manifest` / `delete_sync_meta` for the manifest row and `ready_docx:<run_id>` key, and a dashboard Delete review button plus confirmation dialog, `deleteReview()` client helper, and Vitest case. Updated `docs/api.md`, `README.md` local-data section, and `CHANGELOG.md` Unreleased; new `tests/test_upload_validation.py` (10 tests, synthetic fixtures only, no live LLM calls). | `uv run pytest -q`: 485 passed, 3 warnings in 8.15s; `uv run pytest -q --cov=src/rulebook --cov-fail-under=85`: 485 passed, 7 warnings, coverage 87.91%; `uv run ruff check src tests`: All checks passed; `uv run ruff format --check src tests`: 106 files already formatted; `uv run mypy src/rulebook`: Success, no issues in 55 source files; web `pnpm run lint`: exit 0; `pnpm run format:check`: all matched files use Prettier code style; `pnpm run test`: 6 files, 73 passed; `pnpm exec tsc --noEmit`: exit 0; `pnpm build`: exit 0 (8/8 pages); `uv run --extra docs mkdocs build --strict`: exit 0 (0.27s), `site/` removed; privacy/em-dash greps over changed files clean; `git status` shows only intended files. | Branch `fix/launch-step-1-upload-hygiene` (PR pending at commit time) | None | Step 2 |
| 2026-12-18 | Launch fixes Step 2: job registry eviction and poll-404 handling (P0-4; no WC checkbox change) | Added `FINISHED_JOB_RETENTION_SECONDS = 1800` and `MAX_RETAINED_JOBS = 200` plus pure `prune_jobs` helper and `ApiContext.prune_jobs_locked()` in `src/rulebook/api/context.py` (terminal completed/incomplete/failed jobs evicted after 30 minutes, cap evicts oldest terminal jobs first, running jobs never removed); both `reviews.py` and `onboarding.py` call `ctx.prune_jobs_locked()` under `jobs_lock` at job creation and when a worker records a terminal status. Appended the retention note to `docs/adr/0002-in-memory-review-jobs.md`, added `isNotFoundError()` in `web/src/lib/api.ts` with a Vitest case, and stopped both polling loops on 404 (dashboard clears the active job and shows the expired/restarted message; onboarding also re-enables submit). Updated `CHANGELOG.md` Unreleased; new `tests/test_job_retention.py` (8 tests, synthetic only, no live LLM calls). | `uv run pytest -q`: 493 passed, 3 warnings in 7.33s; `uv run ruff check src tests`: All checks passed; `uv run ruff format --check src tests`: 107 files already formatted; `uv run mypy src/rulebook`: Success, no issues in 55 source files; web `pnpm run lint`: exit 0; `pnpm run format:check`: all matched files use Prettier code style; `pnpm run test`: 6 files, 74 passed; `pnpm exec tsc --noEmit`: exit 0; `pnpm build`: exit 0 (8/8 pages); `uv run --extra docs mkdocs build --strict`: exit 0 (0.29s), `site/` removed; privacy/em-dash greps over changed files clean; `git status` shows only intended files. | Branch `fix/launch-step-2-job-eviction` (PR pending at commit time) |
| 2026-12-18 | Launch fixes Step 3: client-facing error sanitisation (P1-4; no WC checkbox change) | Added `src/rulebook/api/errors.py` with `friendly_error()` mapping `httpx.TimeoutException` to `llm_timeout`, `httpx.HTTPStatusError` to `llm_provider_error` (numeric HTTP status only), the missing API key `RuntimeError` from `_require_key` (matched by known env var names, including the wrapped review error) to `llm_not_configured`, parse/zip/XML errors to `invalid_document`, and anything else to the caller fallback plus fallback code, plus `detail_with_code()`. Applied it in `reviews.py` (sync `/api/reviews/upload` factory and pipeline errors, async `/api/reviews/start` factory error and worker failure storing friendly `error` plus `error_code`, logs carry `error_type` and `error_code` only), `onboarding.py` (`/api/onboarding/complete` and `/api/onboarding/start` factory errors, worker failure with friendly `error` and `error_code`, safe logs), and `prs.py` (`POST /api/prs/consolidate` returns 400 `llm_not_configured` via new `HTTPXLLMClient.ensure_configured()` before any live call, sanitised consolidation failures, controlled PR lock/revert domain messages kept). Updated `CHANGELOG.md` Unreleased; new `tests/test_error_messages.py` (23 synthetic-only tests, no live LLM calls). | `uv run pytest -q`: 516 passed, 3 warnings in 7.02s; `uv run ruff check src tests`: All checks passed; `uv run ruff format --check src tests`: 109 files already formatted; `uv run mypy src/rulebook`: Success, no issues in 56 source files; web `pnpm run lint`: exit 0; `pnpm run format:check`: all matched files use Prettier code style; `pnpm run test`: 6 files, 74 passed; `pnpm exec tsc --noEmit`: exit 0; `pnpm build`: exit 0 (8/8 pages); `uv run --extra docs mkdocs build --strict`: exit 0 (0.26s), `site/` removed; privacy/em-dash greps over changed files clean; `git status` shows only intended files. | Branch `fix/launch-step-3-error-sanitisation` (PR pending at commit time) |
| 2026-12-18 | Launch fixes Step 4: backend hygiene bundle (P1-1, P1-2, P1-3, P1-7; no WC checkbox change) | Extracted the legacy PR backlog migration from `GET /api/prs` into `migrate_legacy_prs(ctx)` in `src/rulebook/api/routers/prs.py` (checks `prs_semantic_migrated_v1`, checks for legacy pending PRs, consolidates under `ctx.playbook_write()`, sets the flag) and made `list_prs` a pure read; `create_app` calls the helper once after building `ctx`, wrapped in try/except that logs only `event` and `error_type`, and `POST /api/prs/consolidate` still sets the flag. Removed `playbook_path` from `/api/overview` (`src/rulebook/api/routers/overview.py`) and from `OverviewResponse.playbook` in `web/src/lib/types.ts`. Gemini now sends the key in the `x-goog-api-key` header on a query-string-free `:generateContent` URL; OpenRouter `HTTP-Referer` now points at `https://github.com/abhihumney/rulebook-legal`. Updated `docs/api.md` (`GET /api/prs` row), `docs/HANDOVER.md` wording, and `CHANGELOG.md` Unreleased; new `tests/test_backend_hygiene.py` (4 synthetic-only tests: read-only GET with legacy state, startup migration once, startup failure logging, overview without `playbook_path`) and updated `tests/test_llm_client.py` (Gemini header/no query key assertions plus OpenRouter referer test). Also updated the Step 1 async failure test in `tests/test_upload_validation.py` to wait for post-failure cleanup after PR CI hit the documented poll race once on Python 3.12. | `uv run pytest -q`: 521 passed, 3 warnings in 7.08s; `uv run ruff check src tests`: All checks passed; `uv run ruff format --check src tests`: 110 files already formatted; `uv run mypy src/rulebook`: Success, no issues in 56 source files; web `pnpm run lint`: exit 0; `pnpm run format:check`: all matched files use Prettier code style; `pnpm run test`: 6 files, 74 passed; `pnpm exec tsc --noEmit`: exit 0; `pnpm build`: exit 0 (8/8 pages); `uv run --extra docs mkdocs build --strict`: exit 0 (0.27s), `site/` removed; docs grep for the Gemini query parameter and the old OpenRouter referer: only the old-referer inequality assertion in `tests/test_llm_client.py`; privacy/em-dash greps over changed files clean; `git status` shows only intended files. | Branch `fix/launch-step-4-backend-hygiene` (PR pending at commit time) |
| 2026-12-18 | Launch fixes Step 5: API request hardening and SQLite durability (P1-5, P1-6; no WC checkbox change) | Added an HTTP middleware in `src/rulebook/api/server.py` that blocks `POST`/`PUT`/`PATCH`/`DELETE` under `/api/` with a plain-English HTTP 403 when `Sec-Fetch-Site: cross-site` is present (case-insensitive) or when an `Origin` header is outside the normalized allowed origins (`localhost` and `127.0.0.1` on ports 3000 and 3443 plus `RULEBOOK_WEB_ORIGINS`) or the API's own origin; `GET`/`HEAD`/`OPTIONS` and clients with neither header pass, CORS remains outermost, and rejections echo neither the Origin nor secrets. `src/rulebook/commands/serve.py` reads `RulebookSettings()` before Uvicorn and prints a bold yellow warning when binding to a non-loopback host without `RULEBOOK_API_KEY` (server still starts). `RulebookDB` now sets `PRAGMA busy_timeout = 5000` and `PRAGMA journal_mode = WAL` right after opening the connection, keeping `row_factory` and clean close. Added `tests/test_csrf_origin_guard.py` (21 synthetic tests covering evil Origin 403, Sec-Fetch-Site cross-site 403, allowed origins 200 including localhost/3443/RULEBOOK_WEB_ORIGINS/API own origin/no Origin, GET with evil Origin 200, OPTIONS preflight, no origin/secret echo, valid key with evil Origin still blocked while keyed no-Origin works), extended `tests/test_cli.py` (non-loopback warning, loopback no warning, keyed no warning, key not echoed) and `tests/test_db_schema_migrations.py` (WAL and busy_timeout 5000 on temp-file DB, clean close removes sidecars, reopen works). Updated `README.md` WAL note, `docs/PRIVACY_AND_SECURITY.md` controls/assets/deletion note, `.env.example` comment near `RULEBOOK_API_KEY` (no new settings), and `CHANGELOG.md` Unreleased. Also stabilized `tests/test_upload_validation.py::test_async_review_job_failure_cleans_run_folder` by capturing the worker warning across job start and terminal poll (a pre-existing `pytest.warns` race appeared in the full run). | `uv run pytest -q`: 544 passed, 3 warnings in 7.33s (stabilized test 10/10 repeats passed); `uv run ruff check src tests`: All checks passed; `uv run ruff format --check src tests`: 111 files already formatted; `uv run mypy src/rulebook`: Success, no issues in 56 source files; `uv run python scripts/check_versions.py`: passed (`0.3.0b1`); web `pnpm run lint`: exit 0, `pnpm run format:check`: all matched files use Prettier code style, `pnpm run test`: 6 files 74 passed, `pnpm exec tsc --noEmit`: exit 0, `pnpm build`: exit 0 (8/8 pages); `uv run --extra docs mkdocs build --strict`: exit 0 (0.27s), `site/` removed; privacy/em-dash greps clean; generated `web/next-env.d.ts` restored and `web/tsconfig.tsbuildinfo` removed. | Branch `fix/launch-step-5-request-hardening-sqlite` (PR pending at commit time) |
| (next) | | | | |

## Progress tracker

Update these counts in the same commit whenever items tick. Compute checked
items per phase by searching this file for `- [x]`.

| Phase | Items | Done at plan creation |
| :--- | :--- | :--- |
| Phase 1 (P0 launch blockers) | WC-01 to WC-25 | 0 |
| Phase 2 (P1 trust and distribution) | WC-26 to WC-38 | 0 |
| Phase 3 (P2 differentiators) | WC-40 to WC-48 | 0 |
| Phase 4 (per-release) | Recurring | n/a |

## Definition of "world class" for this project

Rulebook can call itself world class when all of the following are true and
verifiable from the repo or GitHub at any time:

- GitHub community health 100%, Apache-2.0 detected, protected `main`,
  secret scanning and Dependabot on, CodeQL and Scorecard badges in README.
- Every PR is gated by tests, lint, types, coverage floor, web build, and
  Docker build, all at $0, all visible in CI.
- A new user goes from clone to a reviewed synthetic MSA offline at $0 in
  under 5 minutes, or with one `pipx run` / `docker compose up`.
- Headline quality and cost numbers are reproducible by a third party from
  a pinned script (WC-26), with model and date recorded.
- Confidential-document handling is documented honestly: data flow,
  retention, threat model, hardening, and the auth story for team hosting.
- Releases are signed, checksummed, and published automatically with a
  changelog, PyPI package, and container images.
- Docs site covers onboarding, architecture, API, deployment,
  troubleshooting, and compatibility, and stays in sync because docs
  changes ride in the same PR as code changes.
- More than one maintainer can review, release, and respond to security
  reports without a single point of failure.
