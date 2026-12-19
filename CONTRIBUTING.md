# Contributing to Rulebook

Thank you for considering a contribution. Rulebook is open source under the
Apache-2.0 license (see `LICENSE`), a B2B legal contract redlining engine with
an intentionally strict privacy boundary around contracts and secrets. Please
read this guide before opening a pull request.

For larger work, start with [`docs/WORLD_CLASS_PLAN.md`](docs/WORLD_CLASS_PLAN.md),
which is the open source readiness tracker (WC-01 to WC-54), and
[`ROADMAP.md`](ROADMAP.md) for the product roadmap. `AGENTS.md` contains the
same privacy and verification rules in agent-facing form and applies to human
contributors too.

## 1. Privacy and secrets boundary (non-negotiable)

Rulebook handles confidential contracts. The repository must never contain
real customer data.

| Rule | Detail |
| :--- | :--- |
| Synthetic fixtures only | `tests/` and `examples/` must use anonymized, synthetic data only. Never add a real agreement, a real company or customer name, a real file name from a deal, or a lawyer or counterparty name. |
| Never commit local files | `.env`, `runs/`, `data/`, `private/`, `*.db`, `*.local.yaml`, and Drive token files are gitignored. If `git status` shows any of them as untracked or modified, stop and fix that before committing. |
| Never commit secrets | No API keys, tokens, client secrets, or service account files in tracked files. `.env.example` is the only env file in the repo, with empty values. |
| Keep real corpora outside the repo | Confidential test agreements belong outside this repository. Do not copy them into `tests/`, `examples/`, `docs/`, or screenshots in a PR. |
| Bug reports need synthetic repros | Attach the synthetic sample or a minimal synthetic `.docx`, not a real contract. Never paste contract text, keys, or internal notes into an issue. |
| Logs carry IDs and counts only | Structured logs (`RULEBOOK_LOG_LEVEL`, WC-34) must never contain contract text, payload content, real filenames or names, or secret values. Log run/job/clause IDs, counts, and error types/codes, never exception text. The PR template checklist repeats this rule for reviewers. |

Before committing, run a privacy and secrets check over your diff:

```bash
git status --short
git diff
```

Confirm that only intended source, test, or documentation files are listed,
and scan the diff for key-like strings, real names, and real file names. If a
secret was ever committed, do not try to hide it yourself: tell a maintainer
immediately so the key can be rotated.

## 2. Development setup

Prerequisites: Python 3.12 or newer, [`uv`](https://docs.astral.sh/uv/), and
Node 22 or newer with `pnpm` for the web UI. Use `uv` for all Python commands;
do not rely on the system `python3`.

```bash
git clone https://github.com/getrulebook/rulebook-legal.git
cd rulebook-legal
uv sync --extra dev --extra drive --extra web
cp .env.example .env
```

Fill in keys in your local `.env` only if you need a live provider. The test
suite and the offline demo do not need any key. Put a spend cap on any dev key
you create.

Run the pieces locally as separate terminals:

| Terminal | Command | Purpose |
| :--- | :--- | :--- |
| Backend | `uv run rulebook serve --playbook runs/playbook.yaml --db runs/rulebook.db` | FastAPI API at `http://127.0.0.1:8000` |
| Web UI | `cd web && pnpm install && pnpm dev` | Dashboard at `http://localhost:3000` |
| Word proxy | `cd web && pnpm run word:https` | HTTPS proxy at `https://localhost:3443/word` for the Word taskpane |

> **Security note:** the FastAPI backend has no built-in per-user authentication.
> An optional shared API key (`RULEBOOK_API_KEY`, WC-33) can gate `/api/*` and is
> off by default. In Docker Compose the same server-side value is passed to the
> API and web services and the web server injects it upstream (WC-53); for local
> `pnpm dev`, set the same value in the web server's environment if the API has
> one. Never use a `NEXT_PUBLIC_` form of the key. `docker-compose.yml` binds
> ports to `127.0.0.1` for this reason. Keep local work on localhost, and do not
> expose the API on a shared network without an authenticated reverse proxy or
> VPN in front of it.

Web fonts are tracked local assets in `web/src/app/fonts/`: Latin-subset
Inter and Newsreader WOFF2 files loaded with `next/font/local` through the
existing `--font-sans` and `--font-serif` CSS variables. Their SIL Open Font
License 1.1 texts and provenance notes live beside the binaries. Do not add
`next/font/google` or remote font URLs: `pnpm build` and the Docker web build
must stay fully offline, with no font network fetch.

The synthetic sample agreement at
`examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx` is the safe file to
try the dashboard, graph, and review flows with (quote the path in a shell,
because of the `$`).

## 3. Run the $0 gates (no paid LLM credits)

Most changes can and should be verified offline at $0. The test suite uses a
mock LLM client, so it spends no API credits.

| Check | Command | When to run |
| :--- | :--- | :--- |
| Python tests | `uv run pytest -q` | On every Python change |
| Python coverage | `uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85 && uv run python scripts/check_coverage.py` | On every Python change; CI enforces the 85% total floor plus per-file floors (CLI 85%, benchmark 80%, llm/client 85%) on Python 3.12, 3.13, and 3.14 (WC-13, raised in WC-15 and WC-45) |
| Lint and format | `uv run ruff check src tests`, `uv run ruff format --check src tests` | On every Python change; runs in CI (WC-11, WC-13) |
| Type checking | `uv run mypy src/rulebook` | On every Python change; runs in CI (WC-12) |
| Version consistency | `uv run python scripts/check_versions.py` | On any change touching versions; CI fails on drift |
| Dependency security audit | `uv export --frozen --all-extras --no-hashes --no-emit-project --format requirements-txt --output-file security-audit-requirements.txt`, then `uvx pip-audit@2.10.1 -r security-audit-requirements.txt --no-deps --disable-pip --format json --progress-spinner off --output pip-audit.json`, then `uv run python scripts/security_audit.py python pip-audit.json`; in `web/`, `pnpm audit --json > pnpm-audit.json`, then `uv run python scripts/security_audit.py web web/pnpm-audit.json`; in `charts/`, `pnpm audit --json > pnpm-audit.json`, then `uv run python scripts/security_audit.py charts charts/pnpm-audit.json` | On any dependency change (`pyproject.toml`, `uv.lock`, `web/package.json`, `web/pnpm-lock.yaml`, `charts/package.json`, `charts/pnpm-lock.yaml`); CI runs all three audits weekly and on PRs and fails on critical findings (WC-18) |
| SEC benchmark smoke ($0) | `uv run python scripts/eval_sec_msas.py --mock` | On changes to review or benchmark behavior; downloads the three pinned SEC exhibits and runs the MockLLM path with invariant checks (WC-26) |
| Offline trap rubric ($0) | `uv run pytest -q tests/test_trap_rubric.py` | On changes to clause routing, batch dispositions, or invariant checks; named synthetic trap cases in `tests/conftest.py`, run by the full suite in CI (WC-27) |
| Pilot scorecard ($0) | `uv run python scripts/pilot_scorecard.py validate examples/pilot-scorecard.synthetic.json` and `... render examples/pilot-scorecard.synthetic.json` | On changes to the shadow pilot protocol or scorecard schema (`docs/PILOT_PROTOCOL.md`, `scripts/pilot_scorecard.py`); counts-only synthetic example, no contract text (WC-51) |
| Web lint | `cd web && pnpm run lint` | On any `web/` change; runs in CI in the Web job (WC-36) |
| Web format | `cd web && pnpm run format:check` (fix with `cd web && pnpm run format`) | On any `web/` change; Prettier at print-width 100, runs in CI in the Web job after lint (WC-36a) |
| Web unit tests | `cd web && pnpm run test` | On any `web/` change; Vitest over the pure logic in `web/src/lib/` (`wordDiff`, `wordBridge` helpers, `format`, `api`, and the server-side `apiProxy` header injection), runs in CI in the Web job (WC-37, WC-53) |
| Web browser smoke and accessibility | `cd web && pnpm run test:e2e` (needs a prior `pnpm build` and `pnpm exec playwright install chromium`) | On `web/` changes that touch rendering or API calls; Playwright Chromium specs with the API mocked at the network layer, so they stay $0 and LLM-free; the WC-38 axe spec audits the five routes under WCAG 2.1 AA tags (see `docs/accessibility.md`) |
| Web types | `cd web && pnpm exec tsc --noEmit` | On any `web/` change |
| Web build | `cd web && pnpm build` | On any `web/` change |
| Chart assets | `cd charts && pnpm install && pnpm run build` (CI runs `cd charts && pnpm run check`) | On any `charts/` or chart data change; regenerates `docs/assets/expanded-benchmarks.svg` and `docs/assets/expanded-benchmarks.png`; see [`charts/README.md`](charts/README.md) and the Charts CI job |
| Docker build | `docker build -t rulebook:ci .`, `docker build -t rulebook-web:ci -f web/Dockerfile web` | On `Dockerfile` or `web/` changes; CI builds both images on every PR (WC-13) |
| Docs site build | `uv run --extra docs mkdocs build --strict` | On any `docs/` or `mkdocs.yml` change; CI builds the site on every relevant PR and deploys GitHub Pages from `main` only (WC-32) |
| Link check (optional) | `python3 scripts/check_links.py` (add `--strict` to fail on warnings) | Optional local check for links in `README.md` and public `docs/**/*.md` (internal maintainer docs are excluded); also runs weekly and on demand in the Link check workflow, not as a required PR check (P1-10) |

Notes:

- Do not run `pnpm build` while `pnpm dev` is running on port 3000.
- If `tsc --noEmit` leaves `web/tsconfig.tsbuildinfo` behind, delete it; it
  should not be committed.
- Record the actual output (pass counts, exit codes) in your PR. "Looks right"
  does not count as verification.

### Live LLM commands need cost approval first

Never run a command that calls a real LLM provider (for example a live
`rulebook review`, `mine`, Drive `watch`, or benchmark run against a real
model) without a maintainer-approved cost estimate first. The $0 checks above
are the default. For a small live spot-check, maintainers may approve
`--max-clauses 6` (typically a cent or two), but the estimate and approval come
before the run, not after. Published SEC benchmark costs in the README (about
$0.10 to $0.15 per agreement) are maintainer-run results, not a contributor
default. The SEC benchmark script enforces the same rule in code: its live
mode exits with a cost estimate until `--i-approve-spend` is given (WC-26).

## 4. Code layout and style

| Path | Contents |
| :--- | :--- |
| `src/rulebook/` | Python package: CLI, API server, OOXML parser/redliner/sanitizer, review agent, playbook store and PR engine, LLM clients, Drive sync |
| `web/` | Next.js dashboard and Word taskpane (`web/src/app/`, `web/src/lib/`) |
| `word-addin/` | Microsoft Word add-in manifest and notes |
| `tests/` | Offline pytest suite with synthetic fixtures only |
| `scripts/` | Helper scripts such as `check_versions.py` |
| `docs/` | Project docs, including `WORLD_CLASS_PLAN.md` (status source of truth) |

Style expectations today:

- Python 3.12+ managed by `uv`, typed Pydantic v2 models in
  `src/rulebook/models.py` and `config.py`. Follow the patterns in the
  surrounding file.
- Keep the diff scoped to one change. Do not mass-reformat unrelated code in
  the same change as a behavior fix.
- Add or update tests in `tests/` (synthetic fixtures only) for behavior
  changes, and use the mock LLM path so tests stay at $0.
- Versions have a single source of truth: `[project] version` in
  `pyproject.toml`. Do not hand-edit version strings in `web/package.json`,
  `word-addin/manifest.xml`, or `examples/sample_playbook.yaml`; run
  `uv run python scripts/check_versions.py` and fix drift the way WC-02 set up.

Ruff configuration and formatting landed in WC-11, and mypy type checking
landed in WC-12. CI wiring for all of these gates (Python 3.12, 3.13, and
3.14 test matrix with the coverage floor, Ruff check and format check, mypy,
web typecheck and build, and both Docker builds) landed in WC-13. Web
lint landed in WC-36: ESLint 9 with a flat config (`web/eslint.config.mjs`,
`next/core-web-vitals` plus `next/typescript`) runs as `pnpm run lint` in
the CI Web job. Web formatting landed in WC-36a: Prettier at print-width
100 (`web/.prettierrc.json`, ignores in `web/.prettierignore`) runs as
`pnpm run format:check` in the CI Web job after lint, with
`eslint-config-prettier` in the flat config turning off the rules that
would conflict with the formatter. Run `pnpm run format` in `web/` to fix
formatting; do not hand-format around it.
Frontend tests landed in WC-37: Vitest unit tests for the pure logic in
`web/src/lib/` and one Playwright Chromium smoke spec (`web/e2e/`) that
renders the dashboard with the API mocked, covering the onboarding
redirect, the synthetic-sample estimate flow, and playbook rendering.
The WC-38 accessibility pass added an axe spec (`web/e2e/`) over the
five routes with WCAG 2.1 AA tags; sounds and states it does not cover
are listed honestly in `docs/accessibility.md`. Office.js cannot run
headless easily, so Word bridge behavior stays
covered at the unit level (plus the Python-side tests in
`tests/test_word_addin.py`), and the human Word `.docx` inspection gate
still applies at deployment.
The shadow pilot protocol (WC-51, `docs/PILOT_PROTOCOL.md`) grades
Rulebook drafts on closed deals outside the repo and publishes only a
counts-only scorecard, validated and rendered by
`scripts/pilot_scorecard.py` against a strict allowlist schema; the
tracked example is synthetic and is not pilot evidence.

## 5. Pull request expectations

- Use a branch, not a direct commit to `main`. Name it
  `fix/wc-<nn>-<short-slug>` for a world-class plan fix, or
  `chore/wc-<nn>-<short-slug>` for docs or settings work (for example
  `chore/wc-04-contributing-guide`).
- One atomic change per PR. If your change is a WC item, tick its checkbox in
  `docs/WORLD_CLASS_PLAN.md` and append a Session Log row in the same PR, with
  the actual verification output (test counts, exit codes) filled in.
- Run the $0 gates from section 3 that your change touches, and paste the
  results into the PR description, along with what changed and any risks.
- Run the privacy check from section 1 (`git status --short` plus a diff scan)
  and confirm no `.env`, `runs/`, database, or real contract data is included.
- If your change touches redlining or comment behavior, a maintainer must
  inspect one generated `.docx` and one sanitized `.docx` in Microsoft Word
  before the milestone closes.
- Do not include paid LLM runs, key rotations, or account actions in a PR
  without prior maintainer approval.
- Commit with a clear message such as `fix(wc-11): ...` or
  `chore(wc-04): ...`. History on `main` is single-commit squash merges, so
  the PR title becomes the commit subject.

## 6. Reporting bugs and requesting features

Open an issue with:

- `uv run rulebook --version` output and your Python, Node, and `pnpm`
  versions.
- Steps to reproduce using the synthetic sample agreement or a synthetic
  `.docx` you created for the report.
- Expected and actual behavior, and the exact command or UI flow used.
- Test output from the $0 gates, if you ran them.

Do not attach real contracts, real playbooks, logs containing contract text,
or API keys. For a suspected security problem, do not open a public issue with
exploit details or hostile files; contact the maintainers privately through
GitHub first and ask for a private reporting channel.

## 7. Community cadence and recognition

- `MAINTAINERS.md` names who reviews what (today a sole maintainer),
  how a second maintainer would be added, and the contact routes. No
  personal email is published; use issues, Discussions, or private
  security reporting per `SECURITY.md`.
- Project updates are posted at least monthly, and after every release,
  in the GitHub Discussions Announcements category. The suggested
  template and the monthly grooming checklist are in `MAINTAINERS.md`
  under Community cadence, and the release-post step is part of
  `docs/RELEASING.md` section 6.
- Newcomers start with issues labelled `good first issue`. The queue is
  groomed monthly so every labelled issue stays small, $0, and scoped;
  issues that grow past that lose the label and link the tracked item in
  `docs/WORLD_CLASS_PLAN.md` instead.
- Contributors are recognized in the Contributors section of
  `README.md`, driven by `.all-contributorsrc` (all-contributors bot is
  optional; manual PRs that update the config and the README table
  together are equally welcome).
