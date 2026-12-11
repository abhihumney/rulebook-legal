# Deployment

Rulebook is a local-first, single-instance tool today. This page says
honestly what the shipped deployment shapes are, and what must change
before you expose one to a team.

## The honest starting point

- **Optional shared API key, off by default** (WC-33). When
  `RULEBOOK_API_KEY` is unset, anyone who can reach the API can use it.
  When it is set, `/api/*` requests must present the key (see below).
- **Single instance.** One SQLite file, an in-memory review job
  registry in the API process, and thread-locked Playbook writes. This
  suits a local or small private deployment, not multi-instance
  hosting.
- **In-process rate limits on expensive starts** (WC-35, below).
  `GET /healthz` is the liveness endpoint and structured JSON logs carry
  run/job IDs and counts only (WC-34). The daily spend budget and the
  upload caps (25 MB per file, 50 files per multi-file request, 100 MiB
  and 1000 entries per `.docx` package) are separate guards.

## Localhost (default, supported)

Docker Compose binds `3000` (web), `8000` (API), and `3443` (Word
proxy) to `127.0.0.1` only, and `rulebook serve` binds `127.0.0.1` by
default. This is the supported shape for pre-1.0: your machine, your
contracts, your provider keys.

```bash
cp .env.example .env   # fill in your provider key
docker compose up --build
```

Persistent data lives in the `rulebook_data` volume (`/data`); the Word
proxy certificates live in the `rulebook_certs` volume. Both images run
as non-root users with digest-pinned bases. On upgrade from an older
root-run image, hand the volumes to the new users once:

```bash
docker compose run --rm --user root api chown -R 10001:10001 /data
docker compose run --rm --user root word-proxy \
  chown -R 1000:1000 /home/node/.rulebook-word-certs
```

## Optional API key (WC-33)

Set `RULEBOOK_API_KEY` in the server-side `.env` (never commit a real
value) to require a shared key on every `/api/*` request:

```bash
# .env on the API host only
RULEBOOK_API_KEY=<a long random value>
```

Clients then send it as a header:

```bash
curl -H "X-API-Key: <key>" http://127.0.0.1:8000/api/overview
curl -H "Authorization: Bearer <key>" http://127.0.0.1:8000/api/overview
```

Missing or wrong keys get HTTP 401 with a plain-English message. An
unset or blank value disables the check entirely, which preserves the
local default. Honest limits of this step:

- It is one shared secret for the whole deployment, not per-user
  accounts, roles, or SSO. Anyone holding the key has full API access.
- FastAPI's schema-only `/docs` and `/openapi.json` pages are not
  covered by the dependency. They expose no contract data, but keep
  the deployment behind TLS or a private network anyway.
- The browser dashboard and Word taskpane talk to the API through the
  Next.js proxy, which does not yet inject this header, and download
  links cannot carry a header. Setting a key therefore protects
  direct API clients today; wiring the shipped web and Compose stack
  to present the key is part of the hosted pilot path (WC-53). Until
  then, keep the dashboard flows on localhost or behind your
  authenticated reverse proxy as below.

## Health and logs (WC-34)

`GET /healthz` is a liveness-only endpoint: it returns
`{"status": "ok", "version": ...}` without touching the Playbook,
the database, or disk, so it stays cheap enough to poll every few
seconds.

```bash
curl http://127.0.0.1:8000/healthz
```

It is deliberately exempt from `RULEBOOK_API_KEY`: the response
carries no data, and the Compose healthcheck (which now polls
`/healthz` instead of `/api/overview`) presents no key. The endpoint
stays reachable with a key configured; every `/api/*` route still
requires it.

Logs are structured JSON lines on stderr, one object per event, with
the level set by `RULEBOOK_LOG_LEVEL` (default `INFO`). Review jobs,
redline batches, and Drive sync cycles log run/job/clause IDs and
counts only. Contract text, payload content, real filenames, and
secret values must never be logged; failures log the error type and
code, not the exception text. See
[Privacy and security](PRIVACY_AND_SECURITY.md).

## Rate limits and the spend budget (WC-35)

Expensive starts are rate limited in-process with a sliding window per
client address as seen by the API process:

| Setting | Default | Covers |
| :--- | :--- | :--- |
| `RULEBOOK_RATE_LIMIT_WINDOW_SECONDS` | `3600` | Window length for both categories |
| `RULEBOOK_RATE_LIMIT_REVIEWS` | `60` | `POST /api/reviews/start` and `POST /api/reviews/upload` (one shared bucket) |
| `RULEBOOK_RATE_LIMIT_ONBOARDING` | `10` | `POST /api/onboarding/start` and `POST /api/onboarding/complete` when files are staged (one shared bucket) |

A limit of `0` disables that category. Over-limit requests get HTTP
429 with a plain-English message, a `Retry-After` header in seconds,
and the web UI shows the message in its error banner. A request only
consumes quota once validation and (for reviews) the budget check
have passed and expensive work is about to start, so a budget-blocked
(402) attempt does not burn a slot. Cheap reads, `GET /healthz`, the
`$0` estimate endpoint, and profile-only onboarding (no files staged)
are not limited. There is no Drive HTTP trigger to limit: Drive watch
is a CLI loop guarded by its poll interval
(`RULEBOOK_DRIVE_POLL_INTERVAL`), `--max-files-per-cycle`, and the
daily spend cap (surplus inbox files are deferred, not reviewed).

Identity is the client address the API sees. `X-Forwarded-For` is not
trusted (no trusted-proxy chain is configured, and a caller could
rotate it to dodge the limit), so behind the shipped Next.js rewrite
proxy or a reverse proxy every browser client shares the proxy's
bucket and the limit acts deployment-wide there. Raise the limits for
a team deployment sized that way, or enforce per-user limits at your
authenticated proxy. Buckets live in memory in the API process and
reset on restart, matching the single-instance design.

These limits are a burst and runaway-loop guard, separate from the
spend guard: reviews also check the shared daily spend budget
(`RULEBOOK_DRIVE_MAX_SPEND_USD`, default 5.0 USD, topped up with
`POST /api/budget/add`) and return HTTP 402 once it is exceeded, and
Drive sync stops spending past the same cap. Put a spend cap on your
provider key as well; onboarding AI mining is bounded by the
onboarding rate limit and the upload caps, and its spend is not
recorded in the daily budget today.

## Private network or VPN (small team)

Join the host to a private network or VPN and keep the bind addresses
private. With no key set, network reachability is the access control;
with `RULEBOOK_API_KEY` set, the key adds a second gate for direct API
clients. Either way, treat every member of that network as able to
read every stored contract, because they can reach the API and
therefore the database contents it serves.

## Behind a reverse proxy (team hosting)

Put Rulebook behind an authenticated HTTPS reverse proxy (SSO, VPN, or
a proxy such as Caddy or Nginx with your identity provider in front).
For the browser and Word flows the proxy is still the authentication
boundary, because the dashboard does not yet present the WC-33 API
key itself; set `RULEBOOK_API_KEY` as defense in depth for direct API
clients:

- Terminate TLS at the proxy and forward to the loopback-bound API and
  web ports; do not publish `8000` directly.
- Require authentication at the proxy for every path, including
  `/api/*`.
- For the Word add-in, the proxy must serve the taskpane origin over
  publicly trusted HTTPS. Generate the production manifest for that
  origin (see [Word add-in](word-addin.md)) and set
  `RULEBOOK_WEB_ORIGINS` to the allowed origins for CORS.
- Keep the provider keys in the server-side `.env` only. Never ship a
  key into a browser bundle.

## Hosted pilots

The hosted pilot path (the WC-33 key wired through the shipped web
and Compose stack and the production Word manifest; the WC-34 health
endpoint and the WC-35 rate limits above have landed) is sequenced as
WC-53, and pilot quality evidence as WC-51, in
[`docs/WORLD_CLASS_PLAN.md`](https://github.com/abhihumney/rulebook-legal/blob/main/docs/WORLD_CLASS_PLAN.md).
Until those land, describe any pilot deployment as what it is: a
single-tenant instance behind your own authenticated proxy, with a
lawyer reviewing every output.

## Operations checklist

| Task | How |
| :--- | :--- |
| Back up | Copy `playbook.yaml`, the SQLite file (stop the backend first, include `-wal`/`-shm` sidecars or checkpoint), and the uploads folder, or snapshot the `rulebook_data` volume |
| Delete everything | Stop the stack, then `docker compose down -v`, or delete the local paths in [Providers and privacy](providers-and-privacy.md) |
| Update | Pull the new release, rebuild (`docker compose up --build` or `uv sync`), and run `uv run python scripts/check_versions.py` from a clone |
| Check health | `GET /healthz` on the loopback API (liveness only; the Compose healthcheck polls it) |
| Rotate a provider key | Replace it in `.env` on the host, restart the service, and revoke the old key at the provider. Never commit either value |
| Rotate the API key | Replace `RULEBOOK_API_KEY` in `.env` on the host, restart the API, and update every client header. Never commit the value |
| Tune rate limits | Set `RULEBOOK_RATE_LIMIT_*` in `.env` on the host and restart the API (buckets reset on restart). Raise them for team deployments behind a proxy, where all browser clients share one bucket |
