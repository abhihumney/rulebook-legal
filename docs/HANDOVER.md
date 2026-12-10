# Rulebook - Session Handover

**Last Updated:** 2026-12-08
**Latest Committed Base:** `eb5fe9c` on `main` (+ Workstreams A, B, and C implemented)
**GitHub Repo:** `https://github.com/abhihumney/rulebook-legal`

> **OSS readiness tracker:** [`WORLD_CLASS_PLAN.md`](WORLD_CLASS_PLAN.md) is the status source of truth for world-class open source work (WC-01 to WC-48), with a per-session log. Note: several commit hashes and the release-gate list below predate the public squashed history (`bbb6b8c`, tag `v0.2.0-beta`); cleanup of stale references here is tracked as WC-24 in that plan.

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

## 3. Immediate Next Actions (User Release Gate)
1. **Review Privacy & Git-History Audit:** Decide whether to leave legacy commit history as-is or squash/rewrite historical `docs/HANDOVER.md` / test fixture commits before making `abhihumney/rulebook-legal` public.
2. **Rotate Dev Key & Record Demo GIF:** Rotate `OPENROUTER_API_KEY` on OpenRouter, optionally record a 60-second `docs/demo.gif`, and run `docker compose up --build` in a Docker-enabled environment.
3. **Commit, Tag & Flip Public:** Commit verified Workstreams A/B/C, tag `v0.2.0-beta`, and flip repository visibility to public under Apache-2.0.
4. **Optional Pillar 4 Regression Rubric:** Build `eval_rubric.py` over synthetic + public SEC EDGAR MSAs (`Anthem`, `Capital One`, `JPMorgan Chase`) prior to future model/prompt iterations.
