# Rulebook - Session Handover

**Last Updated:** 2026-12-08
**Latest Committed Base:** `eb5fe9c` on `main` (+ Workstreams A, B, and C implemented)
**GitHub Repo:** `https://github.com/abhihumney/rulebook-legal`

> **OSS readiness tracker:** [`WORLD_CLASS_PLAN.md`](WORLD_CLASS_PLAN.md) is the status source of truth for world-class open source work (WC-01 to WC-48), with a per-session log. Note: several commit hashes below predate the public squashed history (`bbb6b8c`, tag `v0.2.0-beta`); cleanup of stale references here is tracked as WC-24 in that plan. The release-gate outcome is recorded in section 3 below (WC-19).

---

## 1. Current Verified State
- **Workstream A (Smart Suggested Playbook Updates `/prs`):**
  - `src/rulebook/playbook/pr_similarity.py`: Deterministic semantic similarity (legal stopword stripping, duration/currency bucketing, canonical stemming, token Jaccard + char 3-gram cosine + theme bonus, optional `llm_confirm_semantic_merges` fallback), legacy alignment-noise detector (`is_degenerate_pr_noise`), and plain-English card copy helpers (`build_plain_english_summary`, `build_proposed_change_description`).
  - `src/rulebook/playbook/pr_engine.py`: Surgical `revert_meta` capture in `apply_playbook_pr`, content-matched `revert_playbook_pr` Undo, `was_pattern_reverted` anti-zombie guard, and `maybe_auto_accept_prs` (`Seen >= 3` across distinct deals, skipping `locked` rules, atomically writing `playbook.yaml` via `save_playbook`).
  - `src/rulebook/review/feedback.py`: Monotonic content-aware paragraph alignment, consistent before/after span granularity, `run_id` feedback deduplication, semantic clustering across deals, `analyze_inline_feedback` for Word inline edits, and `consolidate_prs` migration/cleanup.
  - `src/rulebook/api/server.py`, `src/rulebook/cli.py`, `src/rulebook/drive/sync.py`: Thread-locked `playbook_lock` mutations, `GET /api/prs` auto-migration, `POST /api/prs/consolidate`, `POST /api/prs/{pr_id}/revert`, `rulebook pr consolidate`, and `rulebook pr revert`.
  - `web/src/app/prs/page.tsx`: Waiting for Review / Auto-Accepted / Accepted / Ignored / All tabs with counts, Clause Topic filter pills, `Seen Nx` descending sort + collapsible `Seen 1x`, plain-English What Changed word-level diff + Proposed Playbook Change cards, Consolidate Duplicates button, and 1-click Undo.
- **Workstream B (Workflow-Native In-Word Learning Loop `/word`):**
  - `POST /api/reviews/{run_id}/word-feedback` (`src/rulebook/api/server.py`) filtering out comment-only diffs and deduplicating against `POST /api/reviews/{run_id}/feedback`.
  - `web/src/app/word/page.tsx`: Moment 1 non-blocking banner after inline wording customizations / `Ready for Customer` (*"You customized N clause(s). Capture your edits for Playbook learning?"*), and Moment 2 **Learn from Final Doc** secondary action in both State 1 (with explicit baseline review selector) and State 3.
- **Workstream C (Milestone 6 Public Open-Source Prep):**
  - Working-tree + `git log -p --all` privacy/secrets audit completed (`0` live secrets/keys in tracked files or git history; historical commit notes flagged for user review).
  - `Dockerfile`, `web/Dockerfile`, `docker-compose.yml` (`127.0.0.1` localhost bindings, `RULEBOOK_API_URL=http://api:8000`, `word-proxy`), `.dockerignore`, refreshed `.env.example`, empty-`runs/` auto-redirect `/` -> `/onboarding` (with Skip escape hatch), `examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`, `0.2.0-beta` version bumps, and refreshed `README.md`.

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
- **Next actions:** follow the unchecked items in `WORLD_CLASS_PLAN.md` (next is WC-20), including the optional Pillar 4 regression rubric as WC-26/WC-27. Cleanup of the remaining stale references in this file (for example the `eb5fe9c` base above) is tracked as WC-24.
