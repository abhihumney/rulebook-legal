# Rulebook - Project Agent Guidelines

## 1. Read First on Every New Session
Before making changes in this repo, ALWAYS read:
1. `docs/IMPLEMENTATION_PLAN.md` - full milestone roadmap and current progress.
2. `docs/HANDOVER.md` - latest verified state, locked UX/architecture decisions, and next step.
3. `docs/WORLD_CLASS_PLAN.md` - open source readiness tracker (WC-01 to WC-48). When working on OSS readiness, release, CI, security, or docs items, this is the status source of truth: tick checkboxes and append to its Session Log in the same commit as each fix, with verification output recorded.
4. `runs/LOCAL_NOTES.md` (if present locally, gitignored) - local corpus & holdout file paths.

## 2. Strict Privacy & Secrets Boundary (Non-Negotiable)
- **Never** commit or write real customer names, company names, deal filenames, lawyer/counterparty names, or API keys into tracked repo files (`src/`, `tests/`, `examples/`, `docs/`, `README.md`, `.github/`).
- Confidential test agreements live **outside** this Git repo (`../Legal Agreements/`).
- All local outputs (`.env`, `runs/`, `data/`, `private/`, `*.db`, `*.local.yaml`) are strictly `.gitignore`d - never stage or commit them.
- `tests/` and `examples/` must ONLY use anonymized synthetic fixtures.
- **Dev key status:** The dev `OPENROUTER_API_KEY` used before public promotion was rotated, and dev keys must keep a spend cap on OpenRouter (rotation recorded under WC-19 in `docs/WORLD_CLASS_PLAN.md`; no key material or cap value belongs in this repo).

## 3. Engineering, Cost & Verification Rules
- Python runtime is **3.12+ managed via `uv`** (`uv run pytest -v`, `uv run rulebook ...`). Do not rely on system `python3`.
- **Free (`$0`) Regression Gate:** Automatically run `uv run pytest -v` and (when local `runs/` artifacts exist) the `$0` local `uv run rulebook benchmark ...` check on existing generated files after core changes. Zero API credits spent!
- **Cost Discipline & Spend Heads-Up:** Iterate using `MockLLMClient` (`uv run pytest -v`) or `--max-clauses 6` (~1-2 cents). ALWAYS give the user a heads-up with an estimated USD cost and wait for approval before running any command that spends OpenRouter or other paid LLM API credits.
- **Word UX Gate:** Always have the user inspect one generated `.docx` and one sanitized `.docx` in Microsoft Word before closing any redlining/comment UX milestone.
- **Atomic Milestone Commits:** At the end of each verified milestone, run a privacy/secrets grep + `git status`, create one clean atomic commit (plus semver tag on major milestones), and push to the GitHub remote `origin`.
