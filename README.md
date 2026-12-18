# Rulebook

**Open-source, privacy-first B2B legal contract redlining engine and Microsoft Word Add-in.**  
Licensed under **Apache-2.0**. Documentation: https://abhihumney.github.io/rulebook-legal/

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/abhihumney/rulebook-legal/badge)](https://scorecard.dev/viewer/?uri=github.com/abhihumney/rulebook-legal)

https://github.com/user-attachments/assets/67961897-ec0a-424c-b2dc-e68510080249

*1m45s walkthrough (1.2x, 4K-sourced, audio & captions): 5-Minute Onboarding -> Deal Review & 7 Safety Gates -> Native Microsoft Word Add-in -> Living Playbook.*  
Full 1080p download: [MP4](https://github.com/abhihumney/rulebook-legal/releases/download/v0.3.0-beta.1/demo.mp4) | [WebM](https://github.com/abhihumney/rulebook-legal/releases/download/v0.3.0-beta.1/demo.webm)

Rulebook turns a legal team's historical negotiation folders (*Initial Draft -> Redline Rounds -> Final Executed*) into a transparent, Git-versioned **Living Playbook**, performs **surgical native `.docx` Track Changes** inside Microsoft Word or the Web Dashboard, and closes the learning loop directly from your lawyers' real edits.

## Legal and privacy: read this first

**Rulebook is not legal advice.** A qualified lawyer must review every redline, comment, and generated Playbook change before anything is sent or signed. Treat the output as draft assistance: it can be wrong, incomplete, or mismatched to the governing law and the deal in front of you, and responsibility for the final document stays with the reviewing lawyer and team.

### Where documents go

This depends on the provider you configure (`RULEBOOK_PROVIDER` in `.env`, see `.env.example` and `src/rulebook/config.py`). When a live provider is configured, the text Rulebook sends in its review prompts goes to that provider. That can include selected contract clauses and the Playbook or precedent context used for the review.

| Provider | Destination and retention control |
| :--- | :--- |
| OpenRouter with `OPENROUTER_ZDR=true` (the default) | Sent to `https://openrouter.ai/api/v1/chat/completions`. Rulebook adds a `provider: {"data_collection": "deny"}` restriction, requesting zero-retention routing. Confirm the model and provider terms in your own OpenRouter account. |
| OpenRouter with `OPENROUTER_ZDR=false` | Sent to OpenRouter without that deny restriction, so the downstream provider may retain or log the request according to the OpenRouter and provider settings and terms that apply to your account. |
| Anthropic, OpenAI, or Gemini (direct) | Sent directly to that provider's API (`api.anthropic.com`, `api.openai.com`, or `generativelanguage.googleapis.com`). The OpenRouter ZDR setting does not apply to these endpoints. Retention and training use are governed by the provider's terms and your account and key settings. |
| Ollama | Sent only to `OLLAMA_BASE_URL` (default `http://localhost:11434`). It is fully local only if you point that URL at an Ollama instance running on your own machine or private network; a remote URL sends documents there. |
| Meta (Model API) | Sent to `https://api.meta.ai/v1/chat/completions` with a Bearer key (`META_API_KEY`, also accepted as `MODEL_API_KEY`). Retention and training use are governed by Meta's API terms and your account settings; the OpenRouter ZDR setting does not apply. |
| Offline tests (`MockLLMClient`) | The $0 test suite uses a mock client and makes no live provider calls (see `CONTRIBUTING.md`). |

### What is stored locally, and how to delete it

Rulebook stores its working data on the machine where you run it (or in the Docker volume):

| Data | Default local path | Docker path |
| :--- | :--- | :--- |
| Living Playbook YAML (`--playbook`) | `playbook.yaml` | `/data/playbook.yaml` |
| SQLite database (`--db`): precedent quotes, review manifests and file paths, lawyer feedback text, Playbook PRs, templates, onboarding and Drive sync records, company profile | `runs/rulebook.db` | `/data/rulebook.db` |
| Uploads folder (`--uploads-dir`): uploaded, generated, feedback, template, and onboarding files | `runs/web_uploads` | `/data/web_uploads` |
| Google Drive sync, only if enabled: OAuth token and downloaded cache | `runs/drive_token.json`, `runs/drive_cache` | Configurable in `.env` |

API keys live in your environment or local `.env` file. Never commit `.env`, `runs/`, or database files to git (they are gitignored).

Deterministic invariant policy: remaining violations (inverted caps, protected-exception capping, breach-refund stripping, replaced redactions, contradictions) are surfaced on the manifest, API, and dashboard by default. Set `RULEBOOK_INVARIANT_POLICY=block` to drop edits that create inverted super-caps, cap/remove protected exceptions (fraud, willful misconduct, personal injury), strip vendor-breach refund carve-outs, or replace redacted spans with invented figures instead of shipping them with a warning; dropped edits are recorded on the manifest for lawyer review.

SQLite runs in WAL mode, so recent writes may sit in `rulebook.db-wal` until checkpointed; stop the backend before copying or deleting the database file and its `-wal`/`-shm` sidecars.

To delete local data, stop the backend or the Compose stack first, then delete the files and folders above at the paths you configured, including any SQLite `-wal` or `-shm` sidecar files and the Drive token and cache if you used Drive sync. With Docker Compose, `docker compose down -v` removes the `rulebook_data` volume (and the Word certificate volume), so back up anything you need before running it. You can also delete one review at a time from the dashboard with Delete review, which removes that review's uploaded contract, generated files and manifest, and its feedback upload folder inside the uploads root; learned Playbook updates derived from that review stay. There is no single in-app purge for all local data, so filesystem deletion at the configured paths is the authoritative way to remove it.

### Run it as a local-only tool (for now)

Pre-1.0, the FastAPI backend has **no built-in per-user authentication**. An optional shared API key (`RULEBOOK_API_KEY`, WC-33) can require an `X-API-Key` or `Authorization: Bearer` header on `/api/*` requests; unset, there is no API authentication at all. In the Docker Compose stack the same server-side value is passed to the API and web services and the web server injects it upstream for dashboard, Word, and download requests (WC-53), so setting a long random key there protects the stack without exposing the key to the browser. Either way, keep Rulebook on `127.0.0.1` (localhost) or a private network or VPN, or place it behind an authenticated HTTPS reverse proxy. Docker Compose binds ports `3000`, `8000`, and `3443` to `127.0.0.1` for this reason (see the security note in Getting Started below). Expensive review and onboarding starts are also rate limited per client address as seen by the API (WC-35: HTTP 429 with `Retry-After` over the limit). There is no in-app daily spend cap; set a spend limit on your provider key.

For the fuller threat model, controls, and known gaps, see [`docs/PRIVACY_AND_SECURITY.md`](docs/PRIVACY_AND_SECURITY.md). To report a vulnerability privately, see [`SECURITY.md`](SECURITY.md).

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

*(Historical maintainer results: the model, playbook, and run date behind the table above were not recorded when it was first published, so treat the numbers as historical rather than as a pinned reproduction. [`scripts/eval_sec_msas.py`](scripts/eval_sec_msas.py) (WC-26) pins the three SEC exhibits by accession number and URL, records the model, playbook, settings, retrieval date, and SHA-256 in its report, and asserts the four invariants (no corruptions, no remaining cross-section contradictions, favorable clauses untouched, batch completion). Run the $0 MockLLM smoke path with `uv run python scripts/eval_sec_msas.py --mock`. A live run spends API credits and requires `--live --i-approve-spend` (historical estimate about $0.37 total for the three agreements); if a live run drifts outside the stated tolerances, update this table with a dated footnote that keeps the historical numbers and records the new model, date, and playbook.)*

*(Synthetic sample MSA included at [`examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`](examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx) for immediate offline or live testing.)*

### Expanded 20-agreement run (2026-12-12)

On 2026-12-12 the same pipeline ran over 20 more public SEC MSAs (10 vendor-paper SaaS/cloud, 10 customer-paper services; 476,953 converted words) on Meta `muse-ember-1.1` at max reasoning effort with the pinned cold-start playbook. Corpus totals: 1,519 edits (31.8 per 10k words), 929 of 930 batches completed, 0 corruptions in 19 of 20 documents (one inserted paragraph break in the largest agreement), $3.55 total at list pricing ($0.18 per agreement). Simulated single-agent grading of every edit against the playbook: 1,052 Good, 349 Okay, 117 Bad, 1 Harmful; document verdicts were Send after fixes for 15 agreements, Rework for 4 over-edited ones, and Send after verification for 1, with zero graded Send-as-is. These grades are simulated, not lawyer verdicts. Per-document tables, defect patterns found and fixed during the run, and honest limits: [`docs/EVALUATION_RESULTS.md`](docs/EVALUATION_RESULTS.md).

![Expanded 20-agreement benchmark: left edit-quality dot field with one mark per edit by simulated grade; right per-agreement ledger sorted by edits per 10,000 words showing grade mix, edits, density, list cost and verdict; simulated single-agent grading, not lawyer verdicts](docs/assets/expanded-benchmarks.png)

*Left: edit-quality dot field with one mark per edit across 1,519 edits (Good 1,052, Okay 349, Bad 117, Harmful 1) and document verdict counts. Right: per-agreement ledger sorted by edits per 10,000 words, showing each agreement's grade mix, edits, density, list cost and simulated verdict (NSB/Boot Barn marked † for one skipped batch). Costs are at Meta list pricing; simulated single-agent grading, not lawyer verdicts.*

#### How Rulebook compares with paid legal-AI SaaS

Capability first. The paid class (Harvey, Spellbook, Legora) is strong at enterprise research, bulk document-set review, and polished Word add-ins. Rulebook is built for one job: turning your negotiation history into a living playbook and redlining counterparty paper against it, on infrastructure you control.

| Capability | Rulebook | Harvey / Spellbook / Legora class |
| :--- | :--- | :--- |
| Playbook creation | **Mines complete negotiation histories automatically** (initial draft, redline rounds, final executed) into a versioned Living Playbook, or seeds from 0, 1, 3 to 5, or 10+ deals in about 5 minutes | Playbooks from your standards, templates, and precedents (Spellbook, Harvey, Legora all offer this; Spellbook can also draft one from a model contract) |
| Learning from live matters | Captures lawyers' Word edits and final-doc diffs, clusters them into plain-English Playbook PRs, auto-accepts at Seen >= 3 across distinct deals (locked rules excluded), with 1-click undo | Preference learning and clause libraries (Spellbook), playbook admin controls (Harvey), compounding context from prior positions (Legora) |
| Deterministic safety checks | Contract dependency graph plus hard invariant gates: inverted super-caps, assignment/merger contradictions, suspension-day mismatches, split-boundary orphans, protected-exception capping (fraud, willful misconduct, personal injury), favourable clauses left untouched | Playbook pass/fail flags and market-term benchmarking (Spellbook Compare benchmarks terms against 20M+ contracts; Harvey and Legora flag against encoded standards). No published deterministic cross-section invariant checks found |
| Bulk document-set review | Corpus inspection and mining over deal folders, plus Google Drive watch folders | **Their strongest suit**: Harvey Vault and Legora Tabular Review extract structured answers across thousands of documents; Spellbook Associate handles multi-document matters |
| Word workflow | Surgical OOXML native track changes, two-bucket decision queue, bundled table cards for SLA/security/insurance schedules, one-click sanitized customer-ready copy | Native Word tracked changes are core in this class too (Spellbook Review, Harvey for Word, Legora Word add-in) |
| Whole-document pre-send audit | Adversarial final pass over the complete accept-all document (definitions, cross-references, tables, term drift) before anything is sent | Review passes exist per product; a published whole-document adversarial audit step was not found in December 2026 product pages |
| Where documents live | Your machine, your Docker volume, your SQLite database. Only the model provider you choose sees clause text, with a zero-data-retention routing option | Vendor hosted cloud (all three publish enterprise security controls such as SOC 2; Spellbook also publishes zero data retention with its model providers) |
| Model choice | Bring your own key: OpenRouter, Meta, OpenAI, Anthropic, Gemini, or fully local Ollama. Switch anytime, no lock-in | Vendor platform with model selection inside their stack (for example Harvey model selector across OpenAI, Anthropic, and Google models) |
| Public benchmarks | Public SEC corpus, reproducible script, per-document results in this repo (this section) | No public per-document benchmark results found in a December 2026 search |
| Price | $0 self-hosted (Apache-2.0). Measured model cost: **$0.18 per agreement** at list prices, about $3.60/month for 20 agreements for the whole team | No published price from any vendor named. Quote-based per-seat contracts; third-party reports accessed 2026-12-13 range from about $99/user/month (Spellbook-class entry reports) to about $1,200/seat/month (Harvey mid-market reports), varying widely by firm size and bundle. One reported entry seat alone costs more than our measured cost of about 550 agreements |

*Competitor capabilities summarised from the vendors' public product pages and December 2026 reporting; pricing ranges are third-party reports, not quotes, and diverge widely. Where a row says "not found", it means not found in public product pages in that search, not proof of absence.*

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

> **Security Note:** `docker-compose.yml` binds ports strictly to `127.0.0.1` (`3000`, `8000`, `3443`) because the FastAPI backend has no built-in per-user authentication and the optional shared API key (`RULEBOOK_API_KEY`, WC-33) is off unless you set it. Set a long random value in `.env` for any shared deployment: Compose passes the same server-side value to the API and web services, and the web server injects it upstream for dashboard, Word, and download requests (WC-53), so the key never reaches the browser. If hosting for a team over a network, still place Rulebook behind an authenticated HTTPS reverse proxy (SSO / VPN / Tailscale / Caddy / Nginx): the shared key is one secret for the whole deployment, not per-user auth.

> **Container users (WC-30):** both images run as non-root users (the API as
> uid 10001, the web image as `node`), and base images are pinned by digest.
> Fresh `rulebook_data` volumes are owned by the API user automatically. If
> you upgrade a volume created by an older root-run image, hand it to the new
> user once before starting the upgraded stack:
>
> ```bash
> docker compose run --rm --user root api chown -R 10001:10001 /data
> ```
>
> The Word proxy certificate volume now mounts at
> `/home/node/.rulebook-word-certs` (pre-created `node`-owned in the image,
> so fresh volumes work). A certificate volume created by an older root-run
> image is root-owned, so hand it over the same way before first start, or
> remove it (`docker volume rm <project>_rulebook_certs`) and let the proxy
> regenerate its self-signed certificate:
>
> ```bash
> docker compose run --rm --user root word-proxy \
>   chown -R 1000:1000 /home/node/.rulebook-word-certs
> ```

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

### Option C: CLI Only via `pipx` (PyPI)

The published distribution is `rulebook-legal` (the short `rulebook`
name already exists on PyPI), while the installed command stays
`rulebook`. The base install is CLI-first. Add the `web` and `drive`
extras only if you need the web API or Google Drive sync:

```bash
pipx install rulebook-legal
rulebook --help
# With the optional web and Drive extras:
pipx install "rulebook-legal[web,drive]"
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
uv run rulebook graph "examples/Sample_Northstar_Enterprise_SaaS_MSA_\$250k.docx"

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

> **Shell tip:** the sample filename contains a `$`, so quote the path (as in
> the `graph` example) or escape the `$`; an unquoted path loses its `250k`
> suffix. `init-saas`, `inspect-corpus`, `graph`, `sanitize`, `feedback`, and
> `pr` (without `--use-llm`) run offline at `$0`. `mine`, `review`, and
> `drive watch` need a
> configured live provider and spend credits: see "Live LLM commands need
> cost approval first" in `CONTRIBUTING.md`.

### Google Drive Folder Sync (`--extra drive`)

Watch 6 Google Drive workflow folders (`/templates`, `/precedents`, `/inbox`, `/for-legal-review`, `/ready-to-send`, `/reviewed-by-legal`) via Service Account or OAuth2:

```bash
uv run rulebook drive init --root-folder-id <DRIVE_ROOT_FOLDER_ID> --db runs/rulebook.db
uv run rulebook drive watch --root-folder-id <DRIVE_ROOT_FOLDER_ID> --playbook playbook.yaml --db runs/rulebook.db --interval 60 --max-files-per-cycle 5
```

---

## Privacy-First BYO-LLM Configuration

Rulebook defaults to **OpenRouter with Zero Data Retention (`OPENROUTER_ZDR=true`)**, and also supports direct **Anthropic**, **OpenAI**, **Gemini**, **Meta**, or local **Ollama** endpoints so confidential agreements never train third-party models.

## Running Tests and the $0 Offline Demo

From a fresh clone, sync the extras first: `pytest` lives in the `dev` extra,
and some tests import the optional `web` and `drive` modules. None of the
commands below needs a `.env` file or an API key.

```bash
uv sync --extra dev --extra drive --extra web
uv run pytest -q

# Contract graph on the synthetic sample (fully offline)
uv run rulebook graph "examples/Sample_Northstar_Enterprise_SaaS_MSA_\$250k.docx"

# SEC MockLLM smoke: no paid LLM call, invariant checks on three public MSAs
uv run python scripts/eval_sec_msas.py --mock

# Optional web typecheck (Node 22+ and pnpm required)
cd web && pnpm install && pnpm exec tsc --noEmit
```

The SEC smoke downloads three pinned EDGAR exhibits over the network and
needs a declared User-Agent (`RULEBOOK_SEC_USER_AGENT`, default
`Rulebook-Legal admin@example.com`). Its reports and converted documents go
to `runs/sec_eval/` (gitignored); after the first run, add
`--offline-dir runs/sec_eval/sources` to repeat it without network access.
`MockLLMClient` makes zero edits by design, so those numbers are not the
benchmark table above. The live variant (`--live --i-approve-spend`) spends
credits and needs maintainer approval (see `CONTRIBUTING.md`).

## Community, Contributing, and Recognition

New contributors start with [`CONTRIBUTING.md`](CONTRIBUTING.md): the
privacy boundary, the $0 gates, and PR expectations. Who reviews what is
recorded in [`MAINTAINERS.md`](MAINTAINERS.md), including the monthly
project-update cadence in GitHub Discussions (Announcements) and the
groomed [`good first issue`](https://github.com/abhihumney/rulebook-legal/labels/good%20first%20issue)
queue for newcomers. What community support means, and what is not
offered today (paid support, hosting, or an SLA), is stated in
[`docs/sustainability.md`](docs/sustainability.md); sponsorship is
voluntary through GitHub Sponsors (see `.github/FUNDING.yml`) and
does not change the Apache-2.0 license terms.

## Contributors

Thanks to everyone who contributes to Rulebook. Recognition follows the
[all-contributors specification](https://allcontributors.org/), with the
machine-readable list in [`.all-contributorsrc`](.all-contributorsrc):

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/abhihumney"><img src="https://avatars.githubusercontent.com/u/215119530?v=4?s=100" width="100px;" alt="abhihumney"/><br /><sub><b>abhihumney</b></sub></a><br />Maintainer</td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/flaviomartil"><img src="https://avatars.githubusercontent.com/u/60192455?v=4?s=100" width="100px;" alt="Flávio Martil"/><br /><sub><b>Flávio Martil</b></sub></a><br />Documentation</td>
    </tr>
  </tbody>
</table>
<!-- markdownlint-restore -->
<!-- prettier-ignore-end -->
<!-- ALL-CONTRIBUTORS-LIST:END -->
