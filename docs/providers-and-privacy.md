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

You can configure your AI provider either directly in the Web UI (**Setup** wizard `/onboarding` or **Playbook > AI Model**) with no `.env` editing required, or via `.env` (copy `.env.example` to `.env`; never commit `.env`).

**Resolution precedence:** settings saved in the Web UI are written atomically (mode `0600`) to `llm_settings.json` next to your SQLite database (`/data/llm_settings.json` in Docker, `runs/llm_settings.json` locally) and **override `.env`** immediately without restarting the server. When no UI setting or UI-saved key is present for a provider, `.env` / environment variables serve as the fallback. `GET /api/settings/llm` never returns raw API keys (only `has_key` and a masked `key_hint`), and `docker compose down -v` removes `/data/llm_settings.json` along with the rest of the `rulebook_data` volume.

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `RULEBOOK_PROVIDER` | `openrouter` | `openrouter`, `anthropic`, `openai`, `gemini`, `meta`, or `ollama` |
| `RULEBOOK_MODEL` | `google/gemini-3.5-flash-lite` | Main review model for the provider |
| `RULEBOOK_TRIAGE_MODEL` | empty | Optional cheaper model for semantic triage; empty falls back to the main model path |
| `OPENROUTER_API_KEY` | empty | Required for `openrouter` |
| `OPENROUTER_ZDR` | `true` | Send the zero-retention `data_collection: deny` restriction |
| `RULEBOOK_REASONING_EFFORT` | `low` | Reasoning effort passed to OpenRouter models |
| `RULEBOOK_OPENROUTER_MAX_TOKENS` | `8192` | Output token cap per OpenRouter call |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | empty | Keys for the direct providers |
| `META_API_KEY` (also accepted as `MODEL_API_KEY`) | empty | Key for `meta` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint (`http://localhost:11434` for local `uv`, or `http://host.docker.internal:11434` for Docker Compose); local only when it points at your own machine or private network. See [Run fully local with Ollama](quickstart.md#run-fully-local-with-ollama) |
| `RULEBOOK_INVARIANT_POLICY` | `warn` | Remaining violations across the 8 deterministic invariant check kinds surface on the manifest, API, and dashboard in `warn` (default). `block` (opt-in) drops edits for the 5 highest-severity kinds (inverted super-caps, capped or removed protected exceptions such as fraud, willful misconduct, or personal injury, stripped vendor-breach refund carve-outs, or replaced redacted spans); dropped edits are recorded on the manifest for lawyer review, and the other 3 kinds stay warn-only |

### Benchmark model vs. default model

The 2026-12-12 20-MSA benchmark (`$3.55` total, `$0.18` per agreement at list
pricing) ran on Meta `muse-ember-1.1` at `reasoning_effort=max` (`$0.07` input,
`$0.002` cached input, and `$0.35` output per 1M tokens). By contrast,
`.env.example` ships `RULEBOOK_PROVIDER=openrouter` (`OPENROUTER_ZDR=true`)
with `RULEBOOK_MODEL=google/gemini-3.5-flash-lite` and
`RULEBOOK_REASONING_EFFORT=low`.

On both OpenRouter and Google AI Studio, standard list pricing for
`gemini-3.5-flash-lite` as of December 2026 is
`$0.30` input, `$0.03` cached input, and `$2.50` output per 1M tokens. Actual
per-contract cost depends heavily on reasoning output: applying those rates to
the 20-MSA corpus token mix gives roughly `$0.22` per agreement if only
non-reasoning output tokens were billed and up to `$1.21` per agreement at the
benchmark's `max` reasoning output (not a measured Gemini run).
`src/rulebook/llm/client.py`'s local fallback table uses `$0.30 / $2.50` for
`gemini-3.5-flash-lite` (while retaining `$0.15 / $0.60` for legacy
`gemini-2.5-flash` and `$0.10 / $0.50` for `gpt-6-luna`); OpenRouter responses
include provider-reported cost when available. Check the pre-run estimate in
the dashboard before running large batches, and set a spend cap on your key.

Put a spend cap on any dev key you create, and treat keys as secrets:
they live in the environment or `.env` only, and Rulebook never writes
a key into a report, manifest, or log line it produces.

## What is stored locally, and how to delete it

| Data | Default local path | Docker path |
| :--- | :--- | :--- |
| Living Playbook YAML (`--playbook`) | `playbook.yaml` | `/data/playbook.yaml` |
| Runtime AI model settings (UI-saved, mode `0600`) | `runs/llm_settings.json` | `/data/llm_settings.json` |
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
[`SECURITY.md`](https://github.com/getrulebook/rulebook-legal/blob/main/SECURITY.md).
