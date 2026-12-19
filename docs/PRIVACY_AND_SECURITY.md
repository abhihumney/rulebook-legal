# Privacy and security

This page is the short threat model behind the legal and privacy
section of the [README](https://github.com/getrulebook/rulebook-legal/blob/main/README.md).
It describes what Rulebook stores, where data can leave the machine, which
controls exist today, and which gaps are still open. For reporting a
vulnerability, use the private process in
[`SECURITY.md`](https://github.com/getrulebook/rulebook-legal/blob/main/SECURITY.md)
instead of a public issue.

Rulebook is not legal advice. A qualified lawyer must review every redline
and comment before a document is sent or signed.

## Assets

| Asset | Where it lives |
| :--- | :--- |
| Contracts in `.docx` form: uploads, generated redlines, lawyer feedback files, templates, onboarding documents, Drive sync downloads | Uploads folder (default `runs/web_uploads`, Docker `/data/web_uploads`) and your own output paths |
| Living Playbook: rules, standard language, precedent quotes, company profile | Playbook YAML (default `playbook.yaml`, Docker `/data/playbook.yaml`) and the SQLite company profile record |
| Review history: precedent quotes and summaries, review manifests and file paths, lawyer feedback including final text spans, Playbook PRs | SQLite database in WAL mode (default `runs/rulebook.db` plus `-wal`/`-shm` sidecars, Docker `/data/rulebook.db`) |
| API keys and tokens: provider keys, the optional `RULEBOOK_API_KEY` shared API key, Google Drive OAuth token or service account file | Your environment or local `.env`, and the Drive token file (default `runs/drive_token.json`) |
| Backups you make of the paths above | Whichever storage you choose; Rulebook does not encrypt them for you |

Rulebook does not encrypt the database, the Playbook YAML, or uploaded
files at rest. Protect them with the same controls you use for any other
confidential files: disk or volume encryption, file permissions, and
access control on the machine.

## Trust boundaries

| Boundary | What crosses it |
| :--- | :--- |
| Browser and Word taskpane to the local API | Uploaded `.docx` files, feedback files, and settings travel from the web dashboard or the Word taskpane to the FastAPI backend. In the default setup both stay on `127.0.0.1`. |
| Local API and CLI to local storage | The backend and CLI write the Playbook YAML, the SQLite database, and the uploads folder on the machine running Rulebook. Anyone who can read those files (or use the machine) can read the contracts. |
| Local machine to the configured LLM provider | When a live provider is configured, review prompt text (selected clauses plus Playbook and precedent context) is sent to that provider. See the provider table in [Providers and privacy](providers-and-privacy.md) for the exact destination and the retention control that applies per provider. The default Ollama URL is local; a remote Ollama URL crosses this boundary too. |
| Local machine to Google Drive | Only if Drive sync is enabled: file metadata and downloaded documents cross to and from Google Drive over the Drive API, using your OAuth token or service account. Downloads are cached locally under `runs/drive_cache` by default. |
| Operator to the public internet | The default deployment does not expose the API: `docker-compose.yml` binds `3000`, `8000`, and `3443` to `127.0.0.1`, and the CLI server defaults to `127.0.0.1`. Exposing the ports on a shared network crosses the boundary this design assumes. |

The machine and user account running Rulebook are inside the trust
boundary. Rulebook cannot protect contract data from someone who already
controls that machine, its `.env` file, or its backups.

## Where documents go, per provider

| Provider (`RULEBOOK_PROVIDER`) | Destination | Retention control |
| :--- | :--- | :--- |
| `openrouter` with `OPENROUTER_ZDR=true` (default) | `openrouter.ai` | Rulebook sends `provider: {"data_collection": "deny"}`, requesting zero-retention routing. The terms that actually bind the request are your OpenRouter account and model provider settings. |
| `openrouter` with `OPENROUTER_ZDR=false` | `openrouter.ai` | No deny restriction is sent, so retention follows the OpenRouter and downstream provider defaults for your account. |
| `anthropic`, `openai`, `gemini` (direct) | `api.anthropic.com`, `api.openai.com`, `generativelanguage.googleapis.com` | The OpenRouter ZDR setting does not apply. Retention and training use follow each provider's terms and your account and key settings. |
| `ollama` | `OLLAMA_BASE_URL`, default `http://localhost:11434` | Fully local only when the URL points at a local or private-network instance. |
| `meta` | `api.meta.ai` | The OpenRouter ZDR setting does not apply. Retention and training use follow Meta's API terms and your account settings. |
| Tests (`MockLLMClient`) | Nowhere | The $0 test suite makes no live provider calls. |

## Controls that exist today

- **Provider choice and ZDR toggle.** `OPENROUTER_ZDR` defaults to `true`
  and adds the `data_collection: deny` request restriction on OpenRouter.
  Direct and local providers are selectable in `.env` (see `.env.example`).
- **Upload size and count caps (WC-16).** `RULEBOOK_MAX_UPLOAD_BYTES`
  (default 25 MB) is enforced while streaming reads, and
  `RULEBOOK_MAX_UPLOAD_FILES` (default 50) caps multi-file requests such as
  onboarding. Oversized uploads get HTTP 413 and partial files are removed.
- **Hardened document parsing (WC-17).** All OOXML XML parsing goes through
  one parser factory with entity resolution, network access, and DTD
  loading disabled and deep trees rejected. Zip entry count and total
  uncompressed size from `RULEBOOK_MAX_DOCX_ZIP_ENTRIES` (default 1000) and
  `RULEBOOK_MAX_DOCX_UNCOMPRESSED_BYTES` (default 100 MiB) are checked from
  archive metadata before any entry is read.
- **Filename and suffix checks.** Uploads are restricted to the `.docx`
  suffix, filenames are sanitized before use, and the feedback path is
  checked to resolve inside the uploads folder.
- **Contained removal.** Deleting an onboarding document or template
  unlinks its stored file after resolving the path and checking that it
  stays inside the uploads root (symlink escapes included), not just
  its database row. `DELETE /api/reviews/{run_id}` (and the dashboard
  Delete review button) removes that review's uploaded contract,
  generated files, manifest row, ready-doc copies, and
  `feedback_<run_id>` upload folder inside the uploads root; learned
  `feedback_items` and Playbook PRs stay. The API response reports
  whether files were removed. A full local-data purge remains manual
  (see Known gaps).
- **Sanitizer.** The one-click sanitizer strips `[INTERNAL]` notes and the
  internal divider from comments and re-attributes AI edits before a
  document is sent to a customer. Run it, and still inspect the result.
- **Invariant policy (WC-52).** Remaining deterministic violations are
  surfaced on the manifest, API, and dashboard by default
  (`RULEBOOK_INVARIANT_POLICY=warn`). Setting it to `block` drops edits
  that create inverted super-caps, cap/remove protected liability
  exceptions (fraud, willful or intentional misconduct, gross
  negligence, intentional breach, death or personal injury), strip
  vendor-breach refund carve-outs, or replace redacted/blank spans with
  invented figures, records them as `dropped_edits`, and re-checks to a
  fixpoint before writing the document. Large documents (20k words or
  more) also defer edits beyond `RULEBOOK_MAX_EDITS_PER_10K_WORDS`
  (default 50), highest-risk first, instead of shipping an over-edited
  first markup.
- **Optional shared API key (WC-33).** When `RULEBOOK_API_KEY` is set
  on the server, every `/api/*` request must present it as an
  `X-API-Key` or `Authorization: Bearer` header (constant-time
  comparison, HTTP 401 otherwise, the key is never logged or echoed).
  Unset or blank disables the check, preserving the local default.
- **Cross-site mutation guard (P1-5).** State-changing requests (`POST`,
  `PUT`, `PATCH`, `DELETE`) under `/api/` are rejected with HTTP 403 when
  `Sec-Fetch-Site: cross-site` is present or when an `Origin` header is
  outside the allowed dashboard and Word taskpane origins (localhost and
  `127.0.0.1` on ports 3000 and 3443, `RULEBOOK_WEB_ORIGINS`, or the
  API's own origin). `GET`, `HEAD`, `OPTIONS`, and non-browser clients
  such as curl or the CLI that send neither header pass unchanged. This
  blocks drive-by browser requests and does not replace the optional API
  key on a non-local deployment.
- **Non-loopback startup warning (P1-5).** `rulebook serve` prints a
  prominent yellow warning when binding to a non-loopback host without
  `RULEBOOK_API_KEY`, because the API then has no shared key and must
  stay on localhost, a private network, or behind an authenticated
  reverse proxy. The server still starts; Docker binds `0.0.0.0` inside
  the container while Compose limits host ports to `127.0.0.1`.
- **SQLite WAL durability (P1-6).** SQLite opens in WAL mode with a 5
  second `busy_timeout`, so brief concurrent read and write contention
  waits instead of failing immediately. Recent writes may sit in
  `rulebook.db-wal` until checkpointed; stop the backend before copying
  the database file or its `-wal`/`-shm` sidecars.
- **Web security headers (P1-8).** The Next.js app sends
  `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: strict-origin-when-cross-origin`, and
  `Permissions-Policy: camera=(), microphone=(), geolocation=()` on every
  route. `X-Frame-Options` and `Content-Security-Policy` `frame-ancestors`
  are deliberately not set yet because the Word taskpane is iframed by
  Office hosts and needs a tested allowlist; HSTS belongs at the TLS
  terminator.
- **Local-only defaults.** The CLI server binds `127.0.0.1`, and Docker
  Compose binds all ports to `127.0.0.1`. Loopback binding remains the
  default control; when a key is set, the shipped Compose stack
  passes the same server-side value to the API and web services and
  the web server's `/api/*` route handler injects it upstream
  (WC-53), covering the dashboard, Word taskpane, and download flows
  without exposing the key to the browser. Client-supplied credential
  headers are stripped at that proxy.
- **Repository hygiene.** `.env`, `runs/`, databases, and Drive token files
  are gitignored, and `tests/` and `examples/` contain synthetic fixtures
  only (see `CONTRIBUTING.md`).
- **Dependency and code scanning.** CI runs CodeQL, dependency review, and
  dependency audits (WC-13, WC-14, WC-18).
- **Container hardening (WC-30).** Both Docker images pin their base images
  by digest and run as non-root users (API uid 10001 with a writable `/data`
  volume, web as `node`); `web/.dockerignore` keeps host `node_modules` and
  `.next` output out of the web build context.
- **Liveness endpoint and structured logs (WC-34).** `GET /healthz`
  returns status and version only, opens no database or Playbook,
  and is exempt from the API key because it exposes no data; the
  Compose healthcheck polls it instead of `/api/overview`. Logs are
  JSON lines carrying run/job/clause IDs and counts only
  (`RULEBOOK_LOG_LEVEL`); contract text, payload content, real
  filenames, and secret values must never be logged (the pull
  request template repeats the rule for reviewers).
- **Rate limiting on expensive starts (WC-35).** Review starts
  (`/api/reviews/start` and `/api/reviews/upload`, one bucket) and
  onboarding starts that stage files (`/api/onboarding/start` and
  `/api/onboarding/complete`, one bucket) are limited in-process by
  sliding window per client address as seen by the API
  (`RULEBOOK_RATE_LIMIT_REVIEWS` default 60 and
  `RULEBOOK_RATE_LIMIT_ONBOARDING` default 10 per
  `RULEBOOK_RATE_LIMIT_WINDOW_SECONDS` default 3600; 0 disables a
  category). Over-limit requests get HTTP 429 with a plain-English
  message and `Retry-After`; rejections log category and delay only.
  Uvicorn proxy-header trust is disabled by the CLI server and the Next
  proxy strips forwarding headers, so clients behind the shipped web
  proxy or a reverse proxy share one deployment-wide bucket.
  This burst guard is separate from spend control: there is no in-app
  daily spend cap or budget ledger. Set a spend limit on your provider
  key itself. Drive watch is a CLI loop with its own poll interval and
  per-cycle file cap but no in-app dollar cap.

## Known gaps

- **One shared key only (WC-33, wired by WC-53).** The optional API
  key is a single shared secret, off unless set: there are no
  per-user accounts, roles, or SSO, anyone holding the key has full
  API access, and the schema-only `/docs` and `/openapi.json` pages
  are not covered by it. The browser dashboard, Word taskpane, and
  download links present it only indirectly, through the web
  server's server-side proxy (WC-53), which is also why anyone who
  can reach the dashboard on a keyed deployment can use the API
  without holding the key: the proxy is inside the trust boundary,
  so the authenticated reverse proxy in front of it remains the
  per-user boundary. Keep the API on localhost or a private network,
  or behind an authenticated HTTPS reverse proxy. Do not expose it
  directly to the public internet.
- **Rate limiting is coarse (WC-35 residual).** The WC-35 limiter is
  per client address as seen by the API process, in memory only: it
  resets on restart, is not coordinated across processes, is not
  per-user (there are no user accounts), and collapses to one shared
  bucket for all clients behind a proxy. It bounds bursts from one
  address or one deployment; your provider key spend limit and
  authenticated proxy remain the spend and access controls.
- **Provider-side retention is outside Rulebook's control.** Outside the
  OpenRouter ZDR request restriction, what a provider retains is set by its
  terms and your account settings, not by this codebase.
- **No encryption at rest.** The database, Playbook, and uploads are plain
  files on disk (or in the `rulebook_data` volume). Use disk encryption and
  backups you control.
- **Single-instance design.** The store is one SQLite file and review jobs
  are tracked in memory by the API process. This suits a local or small
  private deployment, not a multi-instance hosted service.
- **Logs are operational data; keep them that way.** Structured logs
  (WC-34) carry run/job/clause IDs, counts, and error types only, and
  contract text must never be written to them. Even so, treat log
  output as sensitive operational data and review it before sharing.
- **Full local-data purge is still manual.** Per-review deletion
  (`DELETE /api/reviews/{run_id}`) removes that review's uploaded
  contract, generated files, manifest row, ready-doc copies, and
  `feedback_<run_id>` upload folder inside the uploads root, while
  learned `feedback_items` and Playbook PRs stay. Per-document
  onboarding and template removal deletes the stored file, but there
  is still no single in-app purge for all local data. Stop the backend,
  then delete the Playbook YAML, the SQLite file (plus any
  `-wal`/`-shm` sidecars), the uploads folder, and any Drive token and
  cache at the paths you configured. With Docker Compose,
  `docker compose down -v` removes the `rulebook_data` volume; back up
  first if you need the data.

## Updating this page

Update this document whenever the controls or gaps above change,
especially when the WC-33 API key or WC-35 rate-limit settings
change, or when per-user authentication replaces the shared key.
