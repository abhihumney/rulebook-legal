# Rulebook - End-to-End Implementation Plan

**Project Goal:** Open-source (Apache-2.0), privacy-first B2B legal contract redlining engine that learns from historical negotiation trajectories (*Initial -> Redlines -> Final*), maintains a transparent Git-versioned Living Playbook, outputs surgical native `.docx` Track Changes with plain-English comments, and improves continuously via human-approved Playbook PRs and a native Microsoft Word Add-in.

> **Historical record (pre-public history):** The milestones below describe
> work built before the public squashed history, which starts at `bbb6b8c`
> (tag `v0.2.0-beta`). Commit hashes and `v0.1.x` version tags in this file
> predate that public history, do not resolve on GitHub, and are kept only
> as a dated record of how the project was built (WC-24); see
> `CHANGELOG.md` for how those versions are recorded publicly. The
> unchecked "Manual User Release Gate" at the end also predates the public
> launch; its outcome is recorded in [`HANDOVER.md`](HANDOVER.md) section 3
> (WC-19). For current state read [`HANDOVER.md`](HANDOVER.md), and for open
> source readiness status and next steps read
> [`WORLD_CLASS_PLAN.md`](WORLD_CLASS_PLAN.md), the status source of truth
> for that work. Product direction stays in `ROADMAP.md` at the repo root.

---

## Milestone 1: Core Engine & Local CLI (`Complete - v0.1.0`)
- [x] Apache-2.0 repo scaffold, `.gitignore`, `.env.example`, `uv` Python 3.12 packaging (`pyproject.toml`)
- [x] Typed Pydantic v2 schema (`models.py`, `config.py`)
- [x] Native OOXML `.docx` parser preserving `<w:ins>`, `<w:del>`, `<w:numPr>`, tables, formatting, and `word/comments.xml` (`ooxml/parser.py`)
- [x] Word-level surgical OOXML Track Changes writer + automatic `comments.xml` / `[Content_Types].xml` / `.rels` wiring (`ooxml/redliner.py`)
- [x] One-click Sanitizer (`ooxml/sanitizer.py`)
- [x] Corpus scanner grouping `Customer Paper` / `Our Paper` into chronological `DealTriplet`s (`corpus/scanner.py`)
- [x] Trajectory miner + Living Playbook YAML store + SQLite FTS5 precedent index (`corpus/trajectory.py`, `playbook/store.py`)
- [x] Playbook PR engine with `lock_state: locked` protection (`playbook/pr_engine.py`)
- [x] Provider-agnostic BYO-LLM adapter (OpenRouter ZDR, Anthropic, OpenAI, Gemini, Ollama + `MockLLMClient`) (`llm/client.py`)
- [x] Contract Dependency Graph (Party Roles, Defined Terms, Cross-References & Overrides) (`review/graph.py`)
- [x] 4-Gate Surgical Redliner + Closed-Loop Feedback Analyzer + Typer CLI (`review/redline_agent.py`, `review/feedback.py`, `cli.py`)
- [x] Anonymized `examples/sample_playbook.yaml` + offline `pytest` suite

## Milestone 2: Real-Corpus Validation & Lawyer UX Polish (`Complete - v0.1.0`)
- [x] Configured OpenRouter with `OPENROUTER_ZDR=true`
- [x] Verified `inspect-corpus` across real agreement files (Customer Paper + Our Paper deals + Template)
- [x] Auto-detected internal legal authors across multi-deal corpus (`auto_detect_internal_authors`)
- [x] Mined Living Playbook rules + indexed precedents from training deals
- [x] Upgraded `review_document` to topic/rule-batched evaluation
- [x] Built `rulebook benchmark` (`100.0%` topic recall on blind Customer-Paper holdout)
- [x] Unified comment UX: **1 comment bubble per edit** with auto-stripped `--- INTERNAL (auto-removed before sending) ---` divider
- [x] Plain-English `Why:` and `Past deals:` notes + bogus section-number filtering
- [x] Added `--max-clauses` fast spot-check mode; verified sample `.docx` + sanitized `.docx` in Microsoft Word
- [x] Added GitHub Actions CI, scrubbed company/customer names from tracked files, tagged `v0.1.0`

## Milestone 3: Coverage, Precision & Deduplicated Playbook PRs (`Complete - v0.1.1`)
- [x] **Semantic Clause Triage (beyond keywords):** Added `_triage_unmatched_paragraphs` & whole-document semantic routing in `review/redline_agent.py`
- [x] **First-Class `Our Paper` Counterparty-Markup Workflow:** Added `paper_type="auto|customer_paper|our_paper"`, counterparty `<w:ins>`/`<w:del>` splicing in `ooxml/redliner.py`, and `our_paper` alignment/paragraph recall in `review/benchmark.py`
- [x] **Deduplicated / Clustered Playbook PRs:** Clustered `analyze_feedback` PRs by `(rule_id, theme)` with SQLite `theme` persistence & `evidence_count` aggregation
- [x] **Token & Cost Telemetry:** Added `LLMUsage` tracking across OpenRouter (provider-reported cost), OpenAI, Anthropic, Gemini, Ollama, and `MockLLMClient`
- [x] **Optional `RULEBOOK_TRIAGE_MODEL` (System-1 Gate):** Added `RULEBOOK_TRIAGE_MODEL` config + `create_triage_llm_client` support

## Template Onboarding & Silent-Edit Detection (`Complete - v0.1.2`)
- [x] **Template Onboarding CLI & SQLite Store (`corpus/templates.py`, `playbook/store.py`, `cli.py`):** 5-gram shingle fingerprints and categorized template clauses in SQLite
- [x] **Automatic `Our Paper` Fingerprinting (`review/redline_agent.py`):** Distinguishes Our Paper vs. Customer Paper even when Track Changes are off
- [x] **Silent Counterparty-Edit Detection (`detect_silent_template_edits`):** Reviews only modified/added clauses when Track Changes are off
- [x] **Day-1 Cold-Start Seeding & Baseline Language (`PlaybookRule.standard_language`):** Added `$0` template enrichment & cold-start seeding

## Milestone 4: Google Drive Folder Sync & Clickable Precedents (`Complete - v0.1.3`)
- [x] Google Drive connector (OAuth / Service Account + `LocalDriveBackend`) across 6 watched folders (`drive/client.py`, `drive/sync.py`, `cli.py`)
- [x] Incremental Drive sync (`/templates`, `/precedents`, `/inbox`, `/for-legal-review`, `/ready-to-send`, `/reviewed-by-legal`)
- [x] Unattended `watch`/`sync` guardrails: `--max-files-per-cycle` & daily `--max-spend-usd` budget cap persisted in SQLite
- [x] Clickable OOXML `<w:hyperlink>` `Past deals:` citations in Word comments (pruned cleanly on sanitize)

## Milestone 5: Legal Team Web UI & 5-Minute Onboarding (`Complete - v0.1.4 + commit 20fc1d5`)
- [x] FastAPI backend + `rulebook serve` CLI (`src/rulebook/api/server.py`, `cli.py`) with `$0` pre-flight cost/time estimator, shared daily budget cap, Playbook/Template CRUD, and Playbook PR endpoints
- [x] Deal Review Queue (`web/src/app/page.tsx`): drag-and-drop `.docx` upload, quick deal-size pills, async progress tracking, risk summary, precedent links, and `Lawyer_v2.docx` feedback upload
- [x] Visual Living Playbook Editor (`web/src/app/playbook/page.tsx`) & PR Review Inbox (`web/src/app/prs/page.tsx`)
- [x] 5-Minute Setup Wizard (`web/src/app/onboarding/page.tsx`), 20-clause SaaS Playbook baseline, and `CompanyProfile` injection into prompts (`commit 20fc1d5`)
- [x] Cross-section contradiction pass, full-document Partner Pre-Send Audit, and first-class table-cell OOXML redlining

## Milestone 5.5: Microsoft Word Add-in + Cache-Read & Lawyer-Speed Optimization (`Complete - 30d283f`)
- [x] Word Add-in (`word-addin/manifest.xml`, HTTPS proxy on `:3443`, `/word` Next.js taskpane, `Office.js` bridge in `web/src/lib/wordBridge.ts`)
- [x] Word-level surgical Track Changes in Word (`web/src/lib/wordDiff.ts`, paragraph-scoped >255-char resolution, monotonic range checks, boundary spacing cleanup)
- [x] Frictionless Word taskpane workflow: auto-scan `$0` estimate, Two-Bucket Queue (**Needs Lawyer Decision** vs **Standard Playbook Cleanup**), single-click **Table Cards**, live progress + 6-step checklist, inline **Edit & Apply**, sticky **Apply All**, and **Ready for Customer**
- [x] Hybrid stage-capped `max` reasoning + OpenRouter prompt caching (`cached_tokens` telemetry) + 4 universal post-redline invariants verified across three real Fortune 500 SEC MSAs (`Anthem`, `Capital One`, `JPMorgan Chase` at `$0.10-$0.15`)

## Milestone 5.75: Smart Playbook Updates & In-Word Learning Loop (`Workstreams A & B`)
- [x] Semantic PR similarity clustering (`src/rulebook/playbook/pr_similarity.py`) + legacy backlog consolidation (`consolidate_prs`, `POST /api/prs/consolidate`, `rulebook pr consolidate`)
- [x] `Seen Nx` descending sort, `Seen >= 3` auto-accept across distinct deals (respecting `locked` rules) with surgical content-matched 1-click Undo (`revert_playbook_pr`, `POST /api/prs/{pr_id}/revert`, `rulebook pr revert`)
- [x] Redesigned `/prs` UI with plain-English What Changed diff cards, Proposed Playbook Change summaries, Auto-Accepted tab, and Clause Topic filter pills
- [x] Workflow-native In-Word learning loop in `/word`: Moment 1 post-edit / post-`Ready for Customer` capture (`POST /api/reviews/{run_id}/word-feedback`) and Moment 2 **Learn from Final Doc**

## Milestone 6: Public Open-Source GitHub Launch (`v0.2.0-beta` Prep)
- [x] Working-tree + `git log -p` secrets & PII audit (`0` live API keys/tokens found; working tree sanitized)
- [x] `Dockerfile`, `web/Dockerfile`, `docker-compose.yml`, `.dockerignore`, refreshed `.env.example`, and empty-`runs/` `/onboarding` auto-redirect with skip option
- [x] Public anonymized synthetic sample MSA (`examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`) + refreshed `README.md` with 4-step guide and 60s demo GIF slot
- [ ] **Manual User Release Gate:** Review git-history audit report, rotate dev `OPENROUTER_API_KEY`, record `docs/demo.gif`, tag `v0.2.0-beta`, and flip repo public under Apache-2.0
