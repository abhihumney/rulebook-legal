# Rulebook Product Roadmap

Commercial & technical milestones toward making Rulebook an indispensable daily tool for Series A startups and in-house legal teams.

> Open source readiness (releases, CI, security hardening, docs, community health) is tracked separately in [`docs/WORLD_CLASS_PLAN.md`](docs/WORLD_CLASS_PLAN.md). New sessions: read that plan's session protocol and Session Log before starting OSS readiness work.

## Near-Term (Zero-Silent-Miss Trust & Architecture)
- [x] **Pillar 1 - Whole-Document Semantic Routing:** Replace leaky regex-only gatekeeping with full-document semantic routing that assigns unmatched clauses and corrects misrouted clauses (e.g., security/BYOK clauses mentioning "warrants").
- [x] **Pillar 2 - First-Class Table Redlining:** Send adjacent OOXML table cells with their `paragraph_index` to rule batches so conflicting SLA, security, and Order Schedule table cells are redlined directly in native Track Changes.
- [x] **Pillar 3 - Whole-Document Adversarial Pre-Send Partner Audit:** Zero-context final pass over the complete Accept-All document (cover, definitions, banners, body, schedules, and tables) catching missed traps, term-clock drift, stale cross-references, and table mismatches.
- [ ] **Pillar 4 - Multi-MSA Regression Rubric:** Automated offline/benchmark assertion suite across synthetic enterprise MSAs and real SEC EDGAR MSAs (Anthem, Capital One, JPMorgan Chase) tracking trap recall, zero Word-apply corruptions, and zero cross-section contradictions.

## Go-To-Market & Product Adoption
- [x] **Cold-Start Default Series A B2B SaaS Playbook & 5-Minute Onboarding:** Ship a turnkey, parameterized 20-clause default Playbook, Company Profile persistence, and self-serve Web UI setup supporting `0`, `1`, `3-5`, or `10+` historical agreements so startups get value in under 5 minutes.
- [x] **Microsoft Word Add-in (Phase 1 MVP + Phase 2 Hardening):** Native Word taskpane (`/word` + `word-addin/manifest.xml` + HTTPS dev proxy) with Table Cards, Two-Bucket Review Queue, paragraph-scoped >255-char Track Changes resolution, monotonic range checks, boundary spacing cleanup, and universal post-redline invariants verified across three real Fortune 500 SEC MSAs.
- [x] **Smart Playbook Updates (`/prs`) & Workflow-Native In-Word Learning (`/word`):** Semantic similarity PR clustering, `Seen Nx` sorting, `Seen >= 3` auto-accept with surgical 1-click Undo, plain-English diff cards, clause topic filters, and inline + final-doc learning directly inside Word.
- [x] **Open-Source Self-Hosting Prep (`v0.2.0-beta`, Apache-2.0):** `Dockerfile`, `web/Dockerfile`, `docker-compose.yml`, clean `/onboarding` boot on empty `runs/`, synthetic sample MSA in `examples/`, refreshed `README.md`, and working-tree + git-history privacy audit.
- [ ] **Hosted Pilot Deployment + Production Word Manifest + AppSource Packaging:** Auth + tenant isolation, hosted HTTPS Next.js + FastAPI stack, and production Word manifest for live Series A GC pilots (`5-20` design partners).
- [ ] **Dedicated Decision Model Tier (Post-PMF):** Evaluate Google Gemini Decisions API / lightweight typed-judgment models for sub-300ms live Red/Yellow/Green clause highlighting inside the Word Add-in and high-volume Drive portfolio/M&A audits (`500-5,000+` contracts).
