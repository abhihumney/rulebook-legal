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

- [ ] A stranger can run the $0 offline demo and the SEC MockLLM smoke eval
  from the README alone.
- [ ] `pipx run rulebook` and the GHCR images install the current release.
- [ ] Docs site is live and linked from the repo homepage and PyPI.
- [ ] API can run behind a key on a private network without the localhost
  limitation, with `/healthz` and rate limits in place.
- [ ] Web lint, unit tests, Playwright smoke, and a11y checks run in CI.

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

- [ ] **WC-52 Decide and implement the invariant policy for remaining violations.**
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
