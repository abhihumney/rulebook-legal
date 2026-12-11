# ADR-0007: Optional shared API key authentication

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0006](0006-privacy-boundary-local-corpora.md),
  [ADR-0008](0008-database-future-and-postgres-trigger.md),
  [Deployment](../deployment.md)

## Context

Before WC-33 the API had no authentication at all, which capped every
deployment at localhost: anyone who could reach port 8000 could read
every stored contract the API serves. Team and pilot deployments need
at least one real gate in front of that data without forcing a hosted
identity system onto a local-first tool, and without breaking the
zero-config local experience the quickstart promises.

WC-33 shipped the first step, and WC-53 wired it through the shipped
stack (see consequences). This record captures why that shape was
chosen so the later SSO/OIDC step inherits the constraints honestly.

## Decision

Authenticate with one optional shared API key, off by default:
`RULEBOOK_API_KEY` is a `SecretStr` setting on `RulebookSettings`;
unset or blank is a no-op in the FastAPI dependency in
`create_app` (`src/rulebook/api/server.py`), preserving local UX.
When set, every `/api/*` request must present the key as `X-API-Key`
or `Authorization: Bearer`, compared in constant time, with a
plain-English HTTP 401 otherwise and no key material logged or echoed.

In the shipped Compose stack the same server-side value reaches both
the API and web services; the Next.js `/api/*` route handler injects
it upstream for dashboard, Word, and download flows and strips
client-supplied credential headers. There is deliberately no
`NEXT_PUBLIC_` form of the key. SSO/OIDC and per-user accounts are a
later decision, not part of this step.

## Consequences

- Local development is unchanged when no key is set on either side,
  and a keyed deployment gates direct API clients plus, through the
  web proxy, the browser flows.
- The limits are stated, not implied: one shared secret grants full
  API access (no per-user accounts or roles); anyone who can reach a
  keyed deployment's dashboard can drive the API through the proxy
  without holding the key, so an authenticated reverse proxy remains
  the per-user boundary; FastAPI's schema-only `/docs` and
  `/openapi.json` pages are not covered by the dependency; and the
  liveness-only `/healthz` endpoint is exempt because it returns
  status and version only (WC-34).
- `SECURITY.md` supported guidance, generated release-notes known
  limitations, and the drift gate all track the setting, so the
  documented posture cannot drift from the code silently. The
  drift-gate comparison for this pair is presence-only, so a configured
  secret value is never printed by the gate.

## Alternatives considered

- SSO/OIDC from the start: rejected for this step because it would
  gate team pilots behind an identity provider integration before the
  pilot deployment path (WC-53) even existed, and would break the
  no-config local default the product is evaluated on.
- Per-user passwords in the app: rejected; a second credential store
  is the worst of both worlds next to either a shared key or real SSO.
- Network-only trust (VPN or localhost) as the only answer: kept as
  the default posture, but rejected as the sole mechanism because
  pilot security reviews ask what stops a network insider or a
  mis-bound port; the key is defense in depth on top of binding.

## Revisit trigger

Revisit when a pilot needs per-user accountability, when SSO/OIDC
hosting is scoped, or when the `/docs` exemption or proxy-trust
consequence bites in practice. The successor decision (per-user auth)
supersedes this record with a new ADR.
