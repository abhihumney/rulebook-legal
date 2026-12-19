# Troubleshooting

## Word add-in sideload failures

| Symptom | Check |
| :--- | :--- |
| Taskpane is blank or never loads from desktop Word | The dev manifest points at `https://localhost:3443`. Terminal 3 (`pnpm run word:https`) must be running, and the self-signed proxy certificate must be trusted on this machine. Restart all three terminals in order: backend, web, proxy. |
| Taskpane loads but API calls fail | The backend must be reachable from the same machine at `127.0.0.1:8000`, and the web dev server at `localhost:3000`. A stale terminal from an older session is the usual cause: restart them. |
| Sideload option is missing in Word for the Web | Use a free Microsoft account flow from section 2 of the repo runbook, or the Mac desktop flow in section 3. Desktop Word on Windows should ingest the manifest through Insert, Add-ins, Upload My Add-in. |
| Production manifest rejected by the generator | Origins must be HTTPS with no path, query, fragment, or credentials, and must not be localhost or `.local` (`scripts/build_word_manifest.py` exits non-zero and writes nothing). Fix the origin; do not hand-edit the generated file. |
| Add-in does not appear after admin deployment | Microsoft can take 24 to 72 hours to surface a newly deployed add-in in the ribbon. Check the assignment (Everyone, a group, or Just me) in the admin center first. |

Full steps: [Word add-in](word-addin.md) and
[`word-addin/README.md`](https://github.com/getrulebook/rulebook-legal/blob/main/word-addin/README.md).

## Ollama connection problems

| Symptom | Check |
| :--- | :--- |
| Connection refused on every live run | `OLLAMA_BASE_URL` defaults to `http://localhost:11434`. Confirm Ollama is running and serving that URL (`curl http://localhost:11434/api/tags` from the same machine), and that `RULEBOOK_PROVIDER=ollama`. |
| Connection refused from Docker Compose | Inside the `api` container, `localhost` refers to the container itself. Set `OLLAMA_BASE_URL=http://host.docker.internal:11434` in `.env` (mapped via `host-gateway` in `docker-compose.yml`). On Linux, make sure Ollama accepts connections from the Docker bridge (`OLLAMA_HOST=0.0.0.0`, protected by your firewall). See [Run fully local with Ollama](quickstart.md#run-fully-local-with-ollama). |
| "Fully local" unexpectedly sends documents off-machine | Ollama is local only when the URL points at your own machine or private network. A remote URL is a remote provider; see [Providers and privacy](providers-and-privacy.md). |
| Model not found | Set `RULEBOOK_MODEL` to a model you have pulled locally (`ollama pull <model>`), matching the name Ollama reports. |

## Google Drive OAuth and sync problems

| Symptom | Check |
| :--- | :--- |
| Auth prompts fail or loop | Match `RULEBOOK_DRIVE_AUTH_MODE` to the credentials you supplied: OAuth client secrets file for the interactive flow, service account file for unattended runs. The token cache (`runs/drive_token.json` by default) must be writable; delete a corrupt token file and re-run `rulebook drive init` to redo the flow. |
| Root folder has no watched folders | Run `rulebook drive init --root-folder-id <id>` once; it discovers or creates `/templates`, `/precedents`, `/inbox`, `/for-legal-review`, `/ready-to-send`, and `/reviewed-by-legal`. |
| Watch spends nothing and syncs nothing | Check `--max-files-per-cycle`, the `--auto-mine` / `--auto-review` switches, and whether the Drive files actually changed; run one manual `rulebook drive sync` with `rulebook drive status` before and after. There is no in-app daily spend cap to clear. |
| Service account cannot see the folders | Share the Drive root folder with the service account address. A service account is a user with no inbox; unshared folders look empty rather than forbidden. |

More in [Google Drive sync](google-drive.md).

## Cost overruns

Live runs (`review`, `mine`, Drive `watch`, SEC `--live`) spend real
provider credits. The brakes that exist today:

| Brake | How |
| :--- | :--- |
| Estimate first | `POST /api/reviews/estimate` in the dashboard, or read the provider and model in the SEC script's live-mode gate before approving spend |
| Shrink the run | `rulebook review --max-clauses 6` for a spot-check (typically a cent or two when a maintainer looks at the estimate first) |
| Provider key spend limit | Set a spend limit on the provider key itself. Rulebook has no in-app daily spend cap or budget ledger. |
| Rate limit | Review and onboarding starts are limited per client address (`RULEBOOK_RATE_LIMIT_*`, WC-35); HTTP 429 with `Retry-After` means wait, or raise the limit on a team deployment behind a proxy where clients share one bucket |
| Mock path for iteration | `uv run pytest -q` and `uv run python scripts/eval_sec_msas.py --mock` spend `$0` |

If a run cost more than expected: stop the process, record the provider,
model, and clause count, lower `RULEBOOK_REASONING_EFFORT` or
`RULEBOOK_OPENROUTER_MAX_TOKENS`, set a spend cap on the provider key,
and only then re-run with a fresh estimate. Never debug a live pipeline
by re-running it at full size.

## Uploads rejected or dashboard redirects to onboarding

| Symptom | Check |
| :--- | :--- |
| Upload returns HTTP 413 | Per-file cap `RULEBOOK_MAX_UPLOAD_BYTES` (default 25 MB) or the multi-file cap `RULEBOOK_MAX_UPLOAD_FILES` (default 50). The error names the file and the limit. A `.docx` package over the zip guards (100 MiB uncompressed or 1000 entries) is also rejected before parsing. |
| Start returns HTTP 429 | Too many review or onboarding starts from this client in the window (`RULEBOOK_RATE_LIMIT_*`, WC-35). Wait for the `Retry-After` delay, then retry; this is a burst guard, separate from provider-side spend limits. Behind a proxy all clients share one bucket, so raise the limits on team deployments. |
| Opening `/` lands on `/onboarding` | That is the designed empty-database redirect. Use **Skip** if you only want to browse with no playbook yet, or complete onboarding to seed one. |
| Upload is not a `.docx` | Only the `.docx` suffix is accepted, by design. Rename is not enough: an older `.doc` must be converted in Word first. |
