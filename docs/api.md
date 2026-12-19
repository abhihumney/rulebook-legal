# HTTP API

The dashboard and the Word taskpane talk to a FastAPI app created by
`create_app` in `src/rulebook/api/server.py` and started with
`rulebook serve` (default `http://127.0.0.1:8000`). When the server is
running locally, FastAPI serves interactive OpenAPI docs at
`http://127.0.0.1:8000/docs`; this page is the map of what the endpoints
do.

> **Optional shared API key (WC-33).** When the server operator sets
> `RULEBOOK_API_KEY`, every `/api/*` request must send it as an
> `X-API-Key` header or `Authorization: Bearer <key>`; missing or wrong
> keys return HTTP 401 with a plain-English message. Unset or blank
> disables the check (the local default). Dashboard, Word taskpane,
> and download requests present the key indirectly: in the shipped
> stack the Next.js server-side `/api/*` route handler injects the
> same configured value upstream (WC-53) and strips any
> client-supplied credential headers, so the key never reaches the
> browser. It is one shared secret, not
> per-user authentication, and the schema-only `/docs` and
> `/openapi.json` pages are not covered by it. `GET /healthz` is also
> exempt (WC-34): it returns liveness only, carries no data, and must
> answer container healthchecks that present no key. Keep the API on
> localhost or a private network, or behind an authenticated HTTPS
> reverse proxy, either way. See [Deployment](deployment.md).
> Uploads are capped while streaming: `RULEBOOK_MAX_UPLOAD_BYTES`
> (default 25 MB per file) and `RULEBOOK_MAX_UPLOAD_FILES` (default 50
> per multi-file request). Oversized requests return HTTP 413 with a
> plain-English message.
>
> Expensive starts are rate limited in-process per client address as
> seen by the API (WC-35): `RULEBOOK_RATE_LIMIT_REVIEWS` (default 60)
> covers review starts (`/api/reviews/start` and
> `/api/reviews/upload` share one bucket), and
> `RULEBOOK_RATE_LIMIT_ONBOARDING` (default 10) covers onboarding
> starts that stage files (`/api/onboarding/start` and
> `/api/onboarding/complete` share one bucket), both inside
> `RULEBOOK_RATE_LIMIT_WINDOW_SECONDS` (default 3600). A limit of 0
> disables that category. Over-limit requests return HTTP 429 with a
> plain-English message the web UI shows, plus a `Retry-After`
> header. Uvicorn proxy-header trust is disabled and the Next proxy
> strips forwarding headers. There is no in-app daily spend cap; set a
> spend limit on your provider key (see [Deployment](deployment.md)).

## Health

| Method and path | Purpose |
| :--- | :--- |
| `GET /healthz` | Liveness only (WC-34): `{"status": "ok", "version": ...}` with no Playbook, database, or disk access. The Compose healthcheck polls it. Exempt from the API key because it exposes no data |

## Overview

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/overview` | Dashboard overview: playbook, company profile, and counts |

## Reviews

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/reviews` | List past reviews from the database |
| `GET /api/reviews/{run_id}` | One review's manifest and summary, including `invariant_violation_count`, `invariant_violations`, and `dropped_edits` (with clause, violation, proposed target/replacement wording, and rationale) |
| `DELETE /api/reviews/{run_id}` | Delete a review: removes the manifest row, `ready_docx` sync meta, the uploaded contract, generated `.docx`/manifest files, ready-doc copies, and its feedback upload folder inside the uploads root; learned `feedback_items` and Playbook PRs stay |
| `POST /api/reviews/estimate` | `$0` pre-flight cost and time estimate for an upload |
| `POST /api/reviews/upload` | Upload a `.docx` for a review job |
| `POST /api/reviews/start` | Start an async review job (HTTP 202) |
| `GET /api/reviews/jobs/{job_id}` | Poll job progress |
| `GET /api/reviews/{run_id}/download/{kind}` | Download a generated file (`AI_v1`, sanitized, or manifest kinds) |
| `POST /api/reviews/{run_id}/feedback` | Upload the lawyer's edited file; diffs it and proposes Playbook PRs |
| `POST /api/reviews/{run_id}/word-feedback` | Capture inline Word edits against a baseline review (comment-only diffs filtered out, deduplicated against the feedback endpoint) |

## Playbook

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/playbook` | The current Living Playbook plus its `revision` (`ETag` header) |
| `POST /api/playbook/rules` | Create a rule (send the loaded revision as `If-Match`; stale edits get HTTP 409) |
| `PUT /api/playbook/rules/{clause_id}` | Update a rule (revision-checked; a successful response includes `playbook_revision`) |
| `PATCH /api/playbook/rules/{clause_id}/lock` | Change `lock_state` (revision-checked; returns `playbook_revision`) |
| `DELETE /api/playbook/rules/{clause_id}` | Delete a rule (revision-checked) |

## Templates

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/templates` | List onboarded standard templates |
| `POST /api/templates/upload` | Upload and fingerprint a template `.docx` |
| `DELETE /api/templates/{template_id}` | Remove a template and unlink its stored file inside the uploads root |

## Playbook PRs

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/prs` | List proposals (read-only; legacy backlog migration runs once at app startup) |
| `POST /api/prs/consolidate` | Semantically deduplicate pending proposals and auto-accept `Seen >= 3` patterns |
| `POST /api/prs/{pr_id}/approve` | Approve and apply a proposal |
| `POST /api/prs/{pr_id}/revert` | Surgically revert an applied proposal |
| `POST /api/prs/{pr_id}/dismiss` | Dismiss as a one-off exception |

## AI Model Settings

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/settings/llm` | Return active LLM settings with redacted key hints only (`has_key`, `key_hint`, `configured`, `provider`, `model`, `openrouter_zdr`, `reasoning_effort`, `ollama_base_url`); never returns raw API keys |
| `PUT /api/settings/llm` | Validate and atomically persist UI LLM settings (mode `0600` at `/data/llm_settings.json` or next to the SQLite DB), taking effect immediately without restarting |
| `POST /api/settings/llm/test` | Rate-limited live connectivity check for the saved or draft provider config (including Ollama `/api/tags` and OpenRouter ZDR routing status) |

## Onboarding

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/onboarding/profile` | The stored company profile |
| `PUT /api/onboarding/profile` | Update the company profile |
| `POST /api/onboarding/complete` | Finish onboarding and seed the cold-start playbook |
| `POST /api/onboarding/start` | Start an async onboarding job from uploaded documents (HTTP 202) |
| `GET /api/onboarding/jobs/{job_id}` | Poll the onboarding job |
| `GET /api/onboarding/docs` | List staged onboarding documents |
| `DELETE /api/onboarding/docs/{doc_id}` | Remove a staged document and unlink its stored file inside the uploads root |

## Pilot workspace

| Method and path | Purpose |
| :--- | :--- |
| `GET /api/pilot` | Load the guided lawyer pilot workspace, current setup defaults, and available reviews with cached `.docx` word counts and safety flags |
| `PUT /api/pilot` | Save deal codes, review links, and lawyer grading counts (optimistic concurrency via `If-Match` or `expected_revision`; HTTP 409 on stale updates; no contract text stored) |
| `DELETE /api/pilot` | Reset the saved pilot workspace without removing any reviewed contracts |
| `POST /api/pilot/export` | Validate readiness across all 8 safety/formatting checks (including withheld edits) and return the counts-only v1 scorecard JSON, Markdown report, and executive summary |

## Notes for integrators

- Review jobs are tracked in memory by the API process (single
  instance). A restart loses job polling state, but finished reviews
  persist in SQLite and stay listable.
- `DELETE /api/reviews/{run_id}` removes the uploaded agreement, generated
  `.docx` and manifest files, the manifest JSON and ready-doc copies, and the
  `feedback_<run_id>` upload folder for that review (only when the resolved
  folder path is inside the uploads root and is not the root itself), plus the
  manifest row and `ready_docx:<run_id>` sync meta key. Learned
  `feedback_items` and Playbook PRs derived from the review are kept because
  they feed the Living Playbook.
- Playbook mutations are serialized by an in-process lock plus a
  cross-process lock file so a dashboard edit, a PR approval, and a
  Drive cycle cannot interleave writes to `playbook.yaml`. Rule edits
  carry a Playbook revision (`If-Match`); stale ones return HTTP 409.
- Logs are structured JSON lines on stderr (WC-34,
  `RULEBOOK_LOG_LEVEL`): review jobs, redline batches, and Drive
  cycles log run/job/clause IDs and counts only. Contract text,
  payload content, real filenames, and secret values must never be
  logged; see [Privacy and security](PRIVACY_AND_SECURITY.md).
- Rate-limit rejections (HTTP 429, WC-35) log the category and retry
  delay only, never a client address or payload. Rejections do not
  consume quota, and quota is only consumed once a request has
  passed validation and expensive work is about to start.
