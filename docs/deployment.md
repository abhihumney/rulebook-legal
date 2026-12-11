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
- **No rate limiting yet** (WC-35, open). `GET /healthz` is the
  liveness endpoint and structured JSON logs carry run/job IDs and
  counts only (WC-34). The daily spend budget and the upload caps
  (25 MB per file, 50 files per multi-file request, 100 MiB and 1000
  entries per `.docx` package) are the guards that exist today.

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
and Compose stack, rate limits, and production Word manifest; the
WC-34 health endpoint has landed) is sequenced as WC-53, and pilot quality evidence as
WC-51, in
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
