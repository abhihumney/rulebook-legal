# Providers and privacy

Rulebook is bring-your-own-LLM. The provider is chosen in your local
`.env` by `RULEBOOK_PROVIDER` (see `.env.example` and
`src/rulebook/config.py`); when a live provider is configured, the
review prompt text (selected clauses plus Playbook and precedent
context) goes to that provider. This page covers configuration; the
[privacy and security threat model](PRIVACY_AND_SECURITY.md) covers
assets, trust boundaries, controls, and known gaps.

> **Rulebook is not legal advice.** A qualified lawyer must review
> every redline and comment before anything is sent or signed.

## Where documents go, per provider

| Provider (`RULEBOOK_PROVIDER`) | Destination | Retention control |
| :--- | :--- | :--- |
| `openrouter` with `OPENROUTER_ZDR=true` (default) | `https://openrouter.ai/api/v1/chat/completions` | Rulebook adds `provider: {"data_collection": "deny"}`, requesting zero-retention routing. Confirm the model and provider terms in your own OpenRouter account. |
| `openrouter` with `OPENROUTER_ZDR=false` | `openrouter.ai` | No deny restriction is sent, so retention follows OpenRouter and downstream provider defaults. |
| `anthropic`, `openai`, `gemini` (direct) | `api.anthropic.com`, `api.openai.com`, `generativelanguage.googleapis.com` | The OpenRouter ZDR setting does not apply. Retention follows each provider's terms and your account settings. |
| `meta` | `https://api.meta.ai/v1/chat/completions` with `META_API_KEY` (also accepted as `MODEL_API_KEY`) | The OpenRouter ZDR setting does not apply. Retention and training use follow Meta's API terms and your account settings. |
| `ollama` | `OLLAMA_BASE_URL` (default `http://localhost:11434`; use `http://host.docker.internal:11434` in Docker Compose) | Fully local only if that URL is a local or private-network instance; a remote URL sends documents there. Step-by-step setup: [Run fully local with Ollama](quickstart.md#run-fully-local-with-ollama). |
| Offline tests (`MockLLMClient`) | Nowhere | The `$0` test suite makes no live provider calls. |

## Configuration

Copy `.env.example` to `.env` (never commit `.env`) and set:

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `RULEBOOK_PROVIDER` | `openrouter` | `openrouter`, `anthropic`, `openai`, `gemini`, `meta`, or `ollama` |
| `RULEBOOK_MODEL` | `google/gemini-2.5-flash` | Main review model for the provider |
| `RULEBOOK_TRIAGE_MODEL` | empty | Optional cheaper model for semantic triage; empty falls back to the main model path |
| `OPENROUTER_API_KEY` | empty | Required for `openrouter` |
| `OPENROUTER_ZDR` | `true` | Send the zero-retention `data_collection: deny` restriction |
| `RULEBOOK_REASONING_EFFORT` | `low` | Reasoning effort passed to OpenRouter models |
| `RULEBOOK_OPENROUTER_MAX_TOKENS` | `8192` | Output token cap per OpenRouter call |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | empty | Keys for the direct providers |
| `META_API_KEY` (also accepted as `MODEL_API_KEY`) | empty | Key for `meta` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint (`http://localhost:11434` for local `uv`, or `http://host.docker.internal:11434` for Docker Compose); local only when it points at your own machine or private network. See [Run fully local with Ollama](quickstart.md#run-fully-local-with-ollama) |
| `RULEBOOK_INVARIANT_POLICY` | `warn` | Remaining violations (inverted caps, protected-exception capping, breach-refund stripping, replaced redactions, contradictions) surface on the manifest, API, and dashboard in `warn`. `block` drops edits that create inverted super-caps, cap or remove protected exceptions (fraud, willful misconduct, personal injury), strip vendor-breach refund carve-outs, or replace redacted spans with invented figures; dropped edits are recorded on the manifest for lawyer review |

Put a spend cap on any dev key you create, and treat keys as secrets:
they live in the environment or `.env` only, and Rulebook never writes
a key into a report, manifest, or log line it produces.

## What is stored locally, and how to delete it

| Data | Default local path | Docker path |
| :--- | :--- | :--- |
| Living Playbook YAML (`--playbook`) | `playbook.yaml` | `/data/playbook.yaml` |
| SQLite database (`--db`): precedent quotes, review manifests and file paths, lawyer feedback text, Playbook PRs, templates, onboarding and Drive sync records, company profile | `runs/rulebook.db` | `/data/rulebook.db` |
| Uploads folder (`--uploads-dir`): uploaded, generated, feedback, template, and onboarding files | `runs/web_uploads` | `/data/web_uploads` |
| Google Drive token and cache (only if Drive sync is enabled) | `runs/drive_token.json`, `runs/drive_cache` | Configurable in `.env` |

API keys live in your environment or local `.env` file. Never commit
`.env`, `runs/`, or database files to git (they are gitignored).

SQLite runs in WAL mode, so recent writes may sit in `rulebook.db-wal`
until checkpointed; stop the backend before copying or deleting the
database file and its `-wal` / `-shm` sidecars.

You can delete one review at a time from the dashboard with Delete
review, which removes that review's uploaded contract, generated files
and manifest, and its feedback upload folder inside the uploads root;
learned Playbook updates derived from that review stay. There is no
in-app purge for all local data. Stop the backend or the Compose stack,
then delete the files above at the paths you configured (including
SQLite `-wal` / `-shm` sidecars). With Docker Compose,
`docker compose down -v` removes the `rulebook_data` volume; back up
first if you need the data. Word proxy certificates are bind-mounted at
`./.rulebook-word-certs/` and can be deleted separately if needed.

To report a vulnerability privately, use GitHub private vulnerability
reporting for this repository; see
[`SECURITY.md`](https://github.com/abhihumney/rulebook-legal/blob/main/SECURITY.md).
