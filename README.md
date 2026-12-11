# Rulebook

**Open-source, privacy-first B2B legal contract redlining engine and Microsoft Word Add-in.**  
Licensed under **Apache-2.0**.

Rulebook turns a legal team's historical negotiation folders (*Initial Draft -> Redline Rounds -> Final Executed*) into a transparent, Git-versioned **Living Playbook**, performs **surgical native `.docx` Track Changes** inside Microsoft Word or the Web Dashboard, and closes the learning loop directly from your lawyers' real edits.

> **60-Second Walkthrough (hosted video)**  
> *5-Minute Onboarding -> Fortune 500 SEC MSA Review (`$0.10/MSA`) -> Microsoft Word Add-in & In-Word Learning -> Smart Playbook Updates (`Seen >= 3` Auto-Accept + Undo) -> Living Playbook.*
>
> [![Rulebook 60-second demo: Smart Playbook Updates cards in the web dashboard](docs/demo-poster.jpg)](https://github.com/abhihumney/rulebook-legal/releases/download/v0.2.0-beta/demo.mp4)
>
> [Watch the demo (MP4)](https://github.com/abhihumney/rulebook-legal/releases/download/v0.2.0-beta/demo.mp4) or [watch the WebM version](https://github.com/abhihumney/rulebook-legal/releases/download/v0.2.0-beta/demo.webm). The video is hosted as a release asset instead of a large file in the repo tree; the poster frame above is the only demo image kept in the repo.

---

## Why Rulebook?

1. **5-Minute Cold-Start Onboarding & 20-Clause SaaS Playbook (`/onboarding`):** Start with `0` historical deals (parameterized with your legal notice email, governing law, liability caps, insurance limits, and SLA), `1` house template, `3-5` deals, or `10+` agreements.
2. **Native Microsoft Word Add-in (`/word` + `word-addin/manifest.xml`):**
   - **Two-Bucket Queue:** Separates **Needs Lawyer Decision** (critical/high-risk commercial pushbacks) from **Standard Playbook Cleanup**.
   - **Single-Click Table Cards:** Groups SLA, security, and insurance schedule cells into bundled Table Cards with `Locate Table` and `Apply All`.
   - **Hardened Track Changes:** Paragraph-scoped target resolution (>255-char Word `search()` limit handling), monotonic range checks, punctuation-spacing cleanup, and one-click **Ready for Customer** internal note stripping.
   - **Workflow-Native In-Word Learning:** Non-blocking prompt after inline edits / `Ready for Customer`, plus **Learn from Final Doc** to diff signed agreements against earlier reviews.
3. **Smart Playbook Updates (`/prs`):**
   - Plain-English **What Changed** word-level diff cards and **Proposed Playbook Change** summaries (zero raw snake_case or engineering jargon).
   - **Semantic Similarity Clustering:** Consolidates near-identical clause edits across deals into ranked `Seen Nx` proposals.
   - **Auto-Accept at `Seen >= 3` with 1-Click Undo:** Patterns confirmed across 3+ distinct deals auto-apply to `playbook.yaml` (except `locked` policies) with surgical content-matched **Undo / Revert**.
4. **Hybrid Stage-Capped Reasoning & OpenRouter ZDR Caching:** Applies deep reasoning only to high-stakes legal clauses (liability, indemnity, IP, privacy, termination, cross-section & partner pre-send audits) while running triage and readability QA fast with `OPENROUTER_ZDR=true` and ephemeral prompt caching.
5. **Contract Dependency Graph & 4 Universal Invariants:** Maps Party Roles (`US` vs. `Counterparty`), Defined Terms, Cross-References, split-paragraph page-break continuations, and deterministic numeric/logical checks (inverted super-caps, M&A assignment contradictions, suspension-day mismatches) before finalizing.

---

## Real Public SEC EDGAR Benchmarks

Verified end-to-end against public Fortune 500 SaaS/Enterprise MSAs filed on SEC EDGAR:

| Public SEC Agreement | Size | Edits | Avg Diff | Favorable Untouched | Batches | Run Cost | Word Track Changes Corruptions |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Anthem, Inc. / Castlight Health** (Fortune 20 SaaS MSA) | 19,058 words (35 pages) | 81 | 0.280 | 16 | 29/29 | **$0.124** | 0 |
| **Capital One Services / Inspirato** (Fortune 100 Banking MSA) | 17,302 words (19 articles) | 77 | 0.436 | 33 | 36/36 | **$0.147** | 0 |
| **JPMorgan Chase Bank / CompoSecure** (Fortune 12 Banking MSA) | 12,730 words (14 articles) | 59 | 0.371 | 22 | 24/24 | **$0.101** | 0 |

*(Synthetic sample MSA included at [`examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`](examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx) for immediate offline or live testing.)*

---

## 4-Step Getting Started

### Option A: One-Command Docker Self-Hosting (Recommended)

```bash
git clone https://github.com/abhihumney/rulebook-legal.git rulebook
cd rulebook
cp .env.example .env
# Add your OPENROUTER_API_KEY (or ANTHROPIC_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY / Ollama)

docker compose up --build
```

> **Security Note:** `docker-compose.yml` binds ports strictly to `127.0.0.1` (`3000`, `8000`, `3443`) because the FastAPI backend does not enforce built-in user authentication. If hosting for a team over a network, place Rulebook behind an authenticated HTTPS reverse proxy (SSO / VPN / Tailscale / Caddy / Nginx).

### Option B: Local Development (`uv` + `pnpm`)

Requires **Python 3.12+**, [`uv`](https://docs.astral.sh/uv/), and **Node 22+ / `pnpm`**.

```bash
git clone https://github.com/abhihumney/rulebook-legal.git rulebook
cd rulebook
uv sync --extra dev --extra drive --extra web
cp .env.example .env

# Terminal 1: FastAPI backend (http://127.0.0.1:8000)
uv run rulebook serve --playbook runs/playbook.yaml --db runs/rulebook.db

# Terminal 2: Next.js Web UI (http://localhost:3000)
cd web && pnpm install && pnpm dev

# Terminal 3 (for Microsoft Word Add-in): Local HTTPS proxy (https://localhost:3443/word)
cd web && pnpm run word:https
```

### Step 1 -> Step 4 Workflow

1. **5-Minute Setup (`/onboarding`):** Opening `http://localhost:3000` on a fresh database takes you straight to `/onboarding`. Confirm your company name, legal notice email, governing law, and caps, and optionally upload templates or past deals.
2. **Upload or Open in Word:** Drop [`examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`](examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx) into the Web Dashboard (`http://localhost:3000`) or sideload [`word-addin/manifest.xml`](word-addin/manifest.xml) in Microsoft Word (see [`word-addin/README.md`](word-addin/README.md)).
3. **Review, Edit & Sanitize:** Inspect `$0` time/cost estimate, review **Needs Lawyer Decision** cards and **Table Cards**, adjust wording inline, apply Track Changes, and click **Ready for Customer** to strip all `[INTERNAL]` notes.
4. **Close the Learning Loop (`/prs`):** Click **Capture for Playbook** (or **Learn from Final Doc**) in Word. Patterns seen 3+ times across deals auto-apply to your Playbook (except `locked` rules) with 1-click **Undo / Revert** on `http://localhost:3000/prs`.

---

## CLI & Google Drive Sync Reference

```bash
# Seed a 20-clause SaaS Playbook and Company Profile offline ($0)
uv run rulebook init-saas --out playbook.yaml --db runs/rulebook.db --company "Acme Cloud, Inc." --email "legal@acme.example"

# Inspect a folder of historical deals (Customer Paper / Our Paper triplets)
uv run rulebook inspect-corpus /path/to/agreements

# Mine a Living Playbook from historical negotiation triplets
uv run rulebook mine /path/to/agreements --out playbook.yaml --our-role vendor --db runs/rulebook.db

# Inspect a contract's Party Map, Defined Terms, and Cross-References ($0 offline)
uv run rulebook graph examples/Sample_Northstar_Enterprise_SaaS_MSA_\$250k.docx

# Run 4-Gate Surgical Redlining on an incoming .docx
uv run rulebook review incoming_msa.docx --playbook playbook.yaml --out AI_v1.docx --deal-value 250000 --db runs/rulebook.db

# Strip [INTERNAL] comments & re-attribute AI edits before sending to customer
uv run rulebook sanitize AI_v1.docx --out Customer_Ready.docx --author "Legal Team"

# Closed-loop feedback & Playbook PR management
uv run rulebook feedback --original incoming_msa.docx --ai-v1 AI_v1.docx --manifest AI_v1.manifest.json --lawyer-v2 Lawyer_v2.docx --playbook playbook.yaml --db runs/rulebook.db
uv run rulebook pr list --db runs/rulebook.db
uv run rulebook pr consolidate --playbook playbook.yaml --db runs/rulebook.db
uv run rulebook pr approve <PR_ID> --playbook playbook.yaml --db runs/rulebook.db
uv run rulebook pr revert <PR_ID> --playbook playbook.yaml --db runs/rulebook.db
```

### Google Drive Folder Sync (`--extra drive`)

Watch 6 Google Drive workflow folders (`/templates`, `/precedents`, `/inbox`, `/for-legal-review`, `/ready-to-send`, `/reviewed-by-legal`) via Service Account or OAuth2:

```bash
uv run rulebook drive init --root-folder-id <DRIVE_ROOT_FOLDER_ID> --db runs/rulebook.db
uv run rulebook drive watch --root-folder-id <DRIVE_ROOT_FOLDER_ID> --playbook playbook.yaml --db runs/rulebook.db --interval 60 --max-files-per-cycle 5 --max-spend-usd 5.0
```

---

## Privacy-First BYO-LLM Configuration

Rulebook defaults to **OpenRouter with Zero Data Retention (`OPENROUTER_ZDR=true`)**, and also supports direct **Anthropic**, **OpenAI**, **Gemini**, or local **Ollama** endpoints so confidential agreements never train third-party models.

## Running Tests ($0 Offline)

```bash
uv run pytest -v
cd web && pnpm exec tsc --noEmit
```
