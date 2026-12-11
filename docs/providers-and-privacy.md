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
| `openrouter` with `OPENROUTER_ZDR=true` (default) | `openrouter.ai` | Rulebook sends `provider: {"data_collection": "deny"}`, requesting zero-retention routing. Confirm the model and provider terms in your own account. |
| `openrouter` with `OPENROUTER_ZDR=false` | `openrouter.ai` | No deny restriction is sent, so retention follows OpenRouter and downstream provider defaults. |
| `anthropic`, `openai`, `gemini` (direct) | `api.anthropic.com`, `api.openai.com`, `generativelanguage.googleapis.com` | The OpenRouter ZDR setting does not apply. Retention follows each provider's terms and your account settings. |
| `ollama` | `OLLAMA_BASE_URL` (default `http://localhost:11434`) | Fully local only if that URL is a local or private-network instance; a remote URL sends documents there. |
| Offline tests (`MockLLMClient`) | Nowhere | The `$0` test suite makes no live provider calls. |

## Configuration

Copy `.env.example` to `.env` (never commit `.env`) and set:

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `RULEBOOK_PROVIDER` | `openrouter` | `openrouter`, `anthropic`, `openai`, `gemini`, or `ollama` |
| `RULEBOOK_MODEL` | `google/gemini-2.5-flash` | Main review model for the provider |
| `RULEBOOK_TRIAGE_MODEL` | empty | Optional cheaper model for semantic triage; empty falls back to the main model path |
| `OPENROUTER_API_KEY` | empty | Required for `openrouter` |
| `OPENROUTER_ZDR` | `true` | Send the zero-retention `data_collection: deny` restriction |
| `RULEBOOK_REASONING_EFFORT` | `low` | Reasoning effort passed to OpenRouter models |
| `RULEBOOK_OPENROUTER_MAX_TOKENS` | `8192` | Output token cap per OpenRouter call |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | empty | Keys for the direct providers |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint; local only when it points at your own machine or private network |

Put a spend cap on any dev key you create, and treat keys as secrets:
they live in the environment or `.env` only, and Rulebook never writes
a key into a report, manifest, or log line it produces.

## What is stored locally, and how to delete it

| Data | Default local path | Docker path |
| :--- | :--- | :--- |
| Living Playbook YAML | `playbook.yaml` | `/data/playbook.yaml` |
| SQLite database (precedents, manifests, feedback, PRs, templates, profile) | `runs/rulebook.db` | `/data/rulebook.db` |
| Uploads folder | `runs/web_uploads` | `/data/web_uploads` |
| Google Drive token and cache (only if Drive sync is enabled) | `runs/drive_token.json`, `runs/drive_cache` | Configurable in `.env` |

There is no in-app purge for all local data. Stop the backend or the
Compose stack, then delete the files above at the paths you configured
(including SQLite `-wal` / `-shm` sidecars). With Docker Compose,
`docker compose down -v` removes the `rulebook_data` volume; back up
first if you need the data.

To report a vulnerability privately, use GitHub private vulnerability
reporting for this repository; see
[`SECURITY.md`](https://github.com/abhihumney/rulebook-legal/blob/main/SECURITY.md).
