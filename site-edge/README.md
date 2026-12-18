# site-edge

Cloudflare Worker and static-asset deployment package for getrulebook.com.
The site build lives in `../website/`; this package serves it from the
existing Worker `getrulebook-site` in account `dced6ed0b986029c969b8977b6157906`.

## What the Worker does

| Path | Behavior |
| :--- | :--- |
| Any `www.getrulebook.com` route | `301` to the same path and query on `https://getrulebook.com` |
| `/api/waitlist` | `POST` only; D1 `getrulebook-waitlist` insert with validation, 5 requests per 60s rate limit, 4 KB body cap, honeypot field `website`, no raw IP logging, `Retry-After: 60` on 429 |
| `/media/*` | Same-origin media with byte ranges and ETag; non-VTT files use `Cache-Control: public, max-age=86400, must-revalidate`, VTT uses 1 hour |
| Everything else | Cloudflare static assets from `./dist` with `not_found_handling: "404-page"` and security headers (HSTS, `X-Frame-Options: DENY`, CSP Report-Only, nosniff, referrer policy, permissions policy) |

`run_worker_first` is `true`, so the Worker handles every route, including the
`www` redirect and 404 responses. `src/media-sizes.ts` must stay in sync with
`website/public/media/demo.mp4` (`21383666` bytes) and `demo-poster.jpg`
(`108313` bytes).

The CSP ships as `Content-Security-Policy-Report-Only` for the first QA cycle.
Inspect the browser console on the preview and production URLs; if there are no
unintended violations, rename the header to `Content-Security-Policy` in both
`src/worker.ts` and `../website/public/_headers`, and run the header sync check
again. If Cloudflare Web Analytics/RUM is disabled (decision D2), remove
`https://static.cloudflareinsights.com` from `script-src` in both files. If the
inline JSON-LD block is reported, add its SHA-256 hash to `script-src` rather
than enabling `'unsafe-inline'`.

## Local development and checks

```bash
pnpm --dir website install --frozen-lockfile
pnpm --dir website build
node site-edge/scripts/sync-dist.mjs
pnpm --dir site-edge install --frozen-lockfile
pnpm --dir site-edge test
pnpm --dir site-edge exec tsc --noEmit
pnpm --dir site-edge exec wrangler deploy --dry-run
```

For local Worker testing, initialize the local D1 schema and start Wrangler in
one terminal:

```bash
cd site-edge
pnpm exec wrangler d1 execute getrulebook-waitlist --local --file migrations/0001_waitlist.sql
pnpm dev
```

`wrangler dev` uses local D1 and does not touch production D1. Test new waitlist
rows against local D1 only. Never send real client documents or production test
addresses through local or preview workers without maintainer approval.

## Production environment setup (maintainer action, requires approval)

The deploy workflow is `.github/workflows/site-deploy.yml`. It references the
GitHub environment `production` and deploys only when a maintainer dispatches
the workflow, or when the repository variable `SITE_DEPLOY_ENABLED` is `true`.
The workflow is inert on normal pushes until that variable and the environment
credentials exist.

1. In Cloudflare, create a scoped API token for account
   `dced6ed0b986029c969b8977b6157906` with `Account Workers Scripts: Edit` and
   `Account Settings: Read` (add D1 Read only if a verification step needs it).
   Keep the existing local Wrangler OAuth login as a fallback only.
2. In GitHub, create the `production` environment with the maintainer as a
   required reviewer (and restrict deployment branches to `main`). Add
   `CLOUDFLARE_API_TOKEN` as an environment secret and
   `CLOUDFLARE_ACCOUNT_ID` (`dced6ed0b986029c969b8977b6157906`) as an
   environment variable (or repository variable).
3. Optionally add the repository variable `SITE_DEPLOY_ENABLED=true` once the
   environment protection and credentials are verified. Manual
   `workflow_dispatch` runs are available without the variable.
4. Preflight: confirm `pnpm --dir site-edge exec wrangler whoami` shows account
   `dced6ed0b986029c969b8977b6157906`, and run
   `pnpm --dir site-edge exec wrangler d1 export getrulebook-waitlist --remote --output ~/.rulebook-backups/getrulebook-waitlist-$(date +%Y%m%d).sql`
   before the first production deploy.

No deploy, DNS, or environment changes are made by the repository itself.

## Deploy, preview, and rollback

- Launch path: Actions -> `Site deploy` -> Run workflow on `main`, approve the
  `production` environment review, then verify the post-deploy smoke checks in
  the launch plan.
- Optional staging preview (needs an authenticated maintainer session):
  `cd site-edge && pnpm exec wrangler versions upload`. Cloudflare prints a
  preview URL; do not point preview writes at production D1.
- Rollback: in the Cloudflare dashboard, roll back the Worker `getrulebook-site`
  to the previous version, or run
  `pnpm exec wrangler rollback <version-id> --message "launch rollback" --yes`
  from `site-edge/`. This restores Worker code and static assets; D1 and DNS
  are untouched.
- Never deploy from the archived `~/Antigravity/getrulebook-web` folder; its
  scripts are guarded and printed instructions point here.

## Decisions still pending before production

- D2: keep Cloudflare Web Analytics/RUM and disclose it (current CSP draft
  allows it), or disable it and remove the beacon origin from the CSP.
- D7: HSTS scope. Current code uses `max-age=31536000; includeSubDomains` with
  no `preload`; confirm before the first production deploy.
- CSP enforcement after one Report-Only QA cycle.
