# Google Drive sync

Drive sync watches six workflow folders in a Drive root folder and
pulls new or changed documents into the local store: templates, past
deals for mining, and files awaiting review. It needs the optional
`drive` extra:

```bash
pipx install "rulebook-legal[drive]"
# or, from a clone:
uv sync --extra drive
```

## The six watched folders

| Folder | Role in Rulebook |
| :--- | :--- |
| `/templates` | Standard house templates for Our Paper detection |
| `/precedents` | Past deals used for trajectory mining and precedent search |
| `/inbox` | New incoming drafts to review |
| `/for-legal-review` | Documents awaiting lawyer review |
| `/ready-to-send` | Sanitized outputs ready to leave the building |
| `/reviewed-by-legal` | Lawyer-final files that feed the learning loop |

Filenames may carry workflow suffixes (for example a lawyer-final or
AI-version marker); sync strips those markers when it computes the deal
stem so rounds of one deal group together.

## Authentication

Set the mode and credentials in `.env` (see `.env.example`):

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `RULEBOOK_DRIVE_AUTH_MODE` | `auto` | `auto`, OAuth, or service account selection |
| `RULEBOOK_DRIVE_ROOT_FOLDER_ID` | empty | The Drive root folder that holds the six folders |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | empty | Service account JSON path, for unattended server runs |
| `GOOGLE_OAUTH_CLIENT_SECRETS` | empty | OAuth client secrets JSON path |
| `GOOGLE_OAUTH_TOKEN_FILE` | `runs/drive_token.json` | Where the OAuth token is cached locally |
| `RULEBOOK_DRIVE_CACHE_DIR` | `runs/drive_cache` | Where downloaded files are cached locally |

Prefer a service account for an always-on watch process, and OAuth for
a single lawyer's own folders. Either way the token file and cache are
local secrets: they are gitignored, and they must never be committed.

## Commands

```bash
# Discover or create the six folders under the Drive root
uv run rulebook drive init --root-folder-id <DRIVE_ROOT_FOLDER_ID> --db runs/rulebook.db

# See tracked sync state: folders, synced items, templates, pending PRs
uv run rulebook drive status --db runs/rulebook.db

# One incremental sync cycle
uv run rulebook drive sync --root-folder-id <DRIVE_ROOT_FOLDER_ID> \
  --playbook playbook.yaml --db runs/rulebook.db

# Continuous watch with guardrails
uv run rulebook drive watch --root-folder-id <DRIVE_ROOT_FOLDER_ID> \
  --playbook playbook.yaml --db runs/rulebook.db \
  --interval 60 --max-files-per-cycle 5 --max-spend-usd 5.0
```

| Guardrail | Variable / flag | Default | Meaning |
| :--- | :--- | :--- | :--- |
| Poll interval (seconds) | `RULEBOOK_DRIVE_POLL_INTERVAL` / `--interval` | `60` | Time between watch cycles |
| Files per cycle | `RULEBOOK_DRIVE_MAX_FILES_PER_CYCLE` / `--max-files-per-cycle` | `5` | Bounds one cycle's downloads and reviews |
| Daily spend cap (USD) | `RULEBOOK_DRIVE_MAX_SPEND_USD` / `--max-spend-usd` | `5.0` | Persisted in SQLite; watch cycles stop spending past the cap |

Reviews triggered by sync are live LLM runs. The caps above are the
brake, not permission to skip an estimate: size the first cycle, check
the estimate, then widen. See
[Troubleshooting](troubleshooting.md#cost-overruns).
