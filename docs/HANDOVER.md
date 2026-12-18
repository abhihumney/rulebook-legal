# Rulebook - Session Handover

**Last Updated:** 2026-12-11
**Public base:** `bbb6b8c`, the squashed public history start, tagged `v0.2.0-beta`
**GitHub Repo:** `https://github.com/abhihumney/rulebook-legal`

> **How the three internal docs relate:** [`WORLD_CLASS_PLAN.md`](WORLD_CLASS_PLAN.md)
> is the status source of truth for open source readiness work (WC-01 to
> WC-54), with a per-session log. This file is the current-state summary
> (verified features, local daemons, release-gate outcome).
> [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) is a historical record
> of milestones built before the public history: its commit hashes and
> `v0.1.x` tags predate `bbb6b8c`, do not resolve on GitHub, and are marked
> there as pre-public history (WC-24).

---

## 1. Current Verified State
- **Workstream A (Smart Suggested Playbook Updates `/prs`):**
  - `src/rulebook/playbook/pr_similarity.py`: Deterministic semantic similarity (legal stopword stripping, duration/currency bucketing, canonical stemming, token Jaccard + char 3-gram cosine + theme bonus, optional `llm_confirm_semantic_merges` fallback), legacy alignment-noise detector (`is_degenerate_pr_noise`), and plain-English card copy helpers (`build_plain_english_summary`, `build_proposed_change_description`).
  - `src/rulebook/playbook/pr_engine.py`: Surgical `revert_meta` capture in `apply_playbook_pr`, content-matched `revert_playbook_pr` Undo, `was_pattern_reverted` anti-zombie guard, and `maybe_auto_accept_prs` (`Seen >= 3` across distinct deals, skipping `locked` rules, atomically writing `playbook.yaml` via `save_playbook`).
  - `src/rulebook/review/feedback.py`: Monotonic content-aware paragraph alignment, consistent before/after span granularity, `run_id` feedback deduplication, semantic clustering across deals, `analyze_inline_feedback` for Word inline edits, and `consolidate_prs` migration/cleanup.
  - `src/rulebook/api/server.py` (with `src/rulebook/api/context.py` and `src/rulebook/api/routers/`), `src/rulebook/cli.py`, `src/rulebook/drive/sync.py`: Thread-locked `playbook_lock` mutations, app-startup legacy PR backlog migration, read-only `GET /api/prs`, `POST /api/prs/consolidate`, `POST /api/prs/{pr_id}/revert`, `rulebook pr consolidate`, and `rulebook pr revert`.
  - `web/src/app/prs/page.tsx`: Waiting for Review / Auto-Accepted / Accepted / Ignored / All tabs with counts, Clause Topic filter pills, `Seen Nx` descending sort + collapsible `Seen 1x`, plain-English What Changed word-level diff + Proposed Playbook Change cards, Consolidate Duplicates button, and 1-click Undo.
- **Workstream B (Workflow-Native In-Word Learning Loop `/word`):**
  - `POST /api/reviews/{run_id}/word-feedback` (`src/rulebook/api/routers/reviews.py`) filtering out comment-only diffs and deduplicating against `POST /api/reviews/{run_id}/feedback`.
  - `web/src/app/word/page.tsx`: Moment 1 non-blocking banner after inline wording customizations / `Ready for Customer` (*"You customized N clause(s). Capture your edits for Playbook learning?"*), and Moment 2 **Learn from Final Doc** secondary action in both State 1 (with explicit baseline review selector) and State 3.
- **Workstream C (Milestone 6 Public Open-Source Prep):**
  - Working-tree + `git log -p --all` privacy/secrets audit completed (`0` live secrets/keys in tracked files or git history; historical commit notes flagged for user review).
  - `Dockerfile`, `web/Dockerfile`, `docker-compose.yml` (`127.0.0.1` localhost bindings, `RULEBOOK_API_URL=http://api:8000`, `word-proxy`), `.dockerignore`, refreshed `.env.example`, empty-`runs/` auto-redirect `/` -> `/onboarding` (with Skip escape hatch), `examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`, and refreshed `README.md`. The first public tag is `v0.2.0-beta` (package `0.2.0b0`).
- **Open source readiness since the public tag:** WC-01 to WC-51 in
  [`WORLD_CLASS_PLAN.md`](WORLD_CLASS_PLAN.md) cover the Apache-2.0 license,
  version unification, community health files, CI expansion (Python matrix,
  Ruff, mypy, coverage floor, web, Docker, CodeQL), upload and OOXML
  hardening (WC-16/WC-17), release automation (WC-20/WC-21), the hosted demo
  assets (WC-22), the privacy trust block plus threat model
  (WC-23/WC-25), the reproducible SEC benchmark script (WC-26), and
  pilot-readiness invariant precision plus hard-gate surfacing
  (WC-49/WC-50, Phase 2.6), the shadow-mode pilot protocol with a
  counts-only scorecard (WC-51, Phase 2.6), the first PyPI publication as
  `rulebook-legal` `0.2.0b1` under WC-29 (TestPyPI-proven trusted
  publishing, tag `v0.2.0-beta.1`), the production Word manifest
  template plus admin/AppSource checklists under WC-31, and the
  hosted pilot deployment path under WC-53 (the WC-33 shared key
  injected server-side by the web proxy and passed to both Compose
  services, the WC-34 `/healthz` healthcheck, and the WC-35 rate
  limits, with a real domain and the human Word check left as
  deployment-time maintainer actions). The
  dated per-item evidence is in that plan's Session Log; this section
  intentionally does not repeat it.

---

## 2. Running Local Daemons & Dev Rules
- FastAPI backend (`127.0.0.1:8000`): `cd <repo-root> && uv run rulebook serve --playbook runs/playbook_mined.yaml --db runs/rulebook.db`.
- Word HTTPS proxy (`https://localhost:3443`): `cd <repo-root>/web && pnpm run word:https`.
- Next.js dev server (`127.0.0.1:3000`): `cd <repo-root>/web && pnpm dev`.
- **Constraint:** Never run `pnpm run build` while `pnpm dev` is running on port `3000`; delete `web/tsconfig.tsbuildinfo` if `tsc --noEmit` generates it; never commit `runs/`, `.env`, or `../Legal Agreements/`.

---

## 3. Release Gate Status and Next Actions

The pre-public release gate has already happened: the repository is public under Apache-2.0 at tag `v0.2.0-beta` (squashed public history starts at `bbb6b8c`). The outcome is recorded here per WC-19 in `WORLD_CLASS_PLAN.md`:

- **Dev key rotation: done.** The maintainer confirmed on 2026-12-11 that the dev `OPENROUTER_API_KEY` used before public promotion was rotated and a spend cap is set on the maintainer's OpenRouter account. No key material or cap value is recorded in this repository.
- **Demo asset: recorded.** The pre-release recording was re-encoded under WC-22: the hosted MP4/WebM are release assets on `v0.2.0-beta`, linked from the README, and only the poster frame (`docs/demo-poster.jpg`) remains in the repo. The GIF blob remains in pre-WC-22 history (no history rewrite, see WC-22 in `WORLD_CLASS_PLAN.md`); re-recording the demo is tracked as WC-28.
- **Docker smoke test: verified.** `docker compose up --build` was verified locally on 2026-12-11 in a Docker-enabled (Colima) environment, and CI builds both images on every PR (WC-13). See the Session Log in `WORLD_CLASS_PLAN.md`.
- **Next actions:** follow the first unchecked item in
  [`WORLD_CLASS_PLAN.md`](WORLD_CLASS_PLAN.md) (its Session Log and Decision
  Log are the current record). The synthetic offline regression rubric
  complementary to the SEC script landed as WC-27 in Phase 2.
