# Security Policy

Rulebook processes contracts, so security reports are taken seriously.
Please report vulnerabilities privately, using the process below, rather
than opening a public issue.

## Supported versions

Rulebook is pre-1.0 and currently ships as betas.

| Version | Supported |
| :--- | :--- |
| `main` (development branch) | Yes. Fixes land here first. |
| Latest beta release (currently package `0.3.0b1`, tag `v0.3.0-beta.1`) | Yes. Security fixes are included in the next beta release. |
| Older beta releases | No. Upgrade to the latest beta or run `main` to receive fixes. |

## Reporting a vulnerability

Use GitHub private vulnerability reporting for this repository:

<https://github.com/getrulebook/rulebook-legal/security/advisories/new>

Do not open a public issue, pull request, or discussion for a suspected
vulnerability, and do not attach a suspected malicious sample to any
public location. There is no public security contact email for this
project, so the private advisory form above is the reporting channel.

## What to include

A useful report includes as much of the following as you can provide:

- Affected version or commit, affected endpoint, file, or command, and
  the surface involved (web UI, Word add-in taskpane, CLI, or API).
- Step-by-step reproduction steps, with expected and actual behavior.
- The impact you were able to demonstrate, and any limits on it (for
  example, local access required, specific configuration required).
- A synthetic or minimal reproduction. Use fabricated contract text
  only: never include a real customer contract, real names, or real
  deal documents (see `CONTRIBUTING.md` for the privacy boundary).
- Relevant logs or error output, with secrets, API keys, tokens, and
  contract text removed first.
- A suggested fix, if you have one.

### Handling malicious `.docx` samples

Rulebook opens `.docx` files supplied by other parties, so a crafted
document is an expected attack input, not an edge case.

- Build the smallest synthetic sample that reproduces the problem,
  for example by starting from `examples/` sample files or by
  generating a document programmatically. Do not send a real contract.
- Treat the sample as untrusted: handle it in an isolated virtual
  machine or disposable environment, and do not enable macros or
  external content while inspecting it.
- Share the sample only inside the private advisory, never in a public
  issue. Include its SHA-256 hash and file size so either side can
  confirm integrity, and describe how the sample was generated (which
  zip entries or XML parts were added or changed) so it can be rebuilt.
- If a sample cannot be shared safely, describe its structure in the
  advisory (entry names, uncompressed sizes, entity declarations, and
  similar details) and the maintainer will ask for the specific part
  needed to reproduce the issue.

## What happens next

These are the timelines maintainers aim for. Rulebook is pre-1.0 and
maintained on a best-effort basis, so they are targets, not guarantees.

| Step | Aim |
| :--- | :--- |
| Acknowledgement of the report | Within 3 business days |
| Initial triage and severity assessment | Within 7 business days of acknowledgement |
| Progress updates | At least weekly while the report is open |
| Fix for confirmed vulnerabilities | As soon as practical; aim for 30 days for high or critical severity after confirmation |

Once a fix is ready, the maintainer will agree a disclosure date with
the reporter, publish a GitHub security advisory describing the issue
and the fixed version, and credit the reporter unless they prefer to
remain anonymous. Please do not disclose details publicly before that
agreed date. If a report is closed as not a vulnerability or out of
scope, the advisory thread will explain why.

## Scope and known limitations

In scope examples include: unsafe handling of uploaded documents
(including XML parser or zip handling flaws), path traversal or
arbitrary file access, injection flaws, server-side request forgery,
leakage of API keys, tokens, or contract content, and flaws in the
Word add-in or web UI that expose local data.

Known limitations that are not, by themselves, vulnerabilities:

- **Optional shared API key, off by default (pre-1.0).** Setting
  `RULEBOOK_API_KEY` (WC-33) makes every `/api/*` request require that
  key as an `X-API-Key` or `Authorization: Bearer` header; unset, the
  API has no authentication at all. In the shipped Docker Compose
  stack the same server-side value is passed to the API and web
  services, and the web server injects it upstream for dashboard,
  Word taskpane, and download requests (WC-53), so setting the key
  there does not break those flows and never exposes the value to
  the browser. The key is one shared secret, not
  per-user authentication or SSO, and FastAPI's schema-only `/docs`
  and `/openapi.json` pages are not covered by it. The liveness-only
  `GET /healthz` endpoint is likewise exempt (WC-34): it returns
  status and version, touches no data, and exists so container
  healthchecks work with a key set. Even with a key set,
  keep the API on localhost or a private network (for example
  `127.0.0.1` in Docker Compose, or a VPN) or behind a TLS-terminating
  authenticated reverse proxy, and do not expose it directly to the
  public internet: a header key sent over plain HTTP on a shared
  network can be read in transit.
- **Rate limiting is in-process and per client address (WC-35).**
  Expensive review and onboarding starts are limited per client
  address as seen by the API (`RULEBOOK_RATE_LIMIT_*`, HTTP 429 with
  `Retry-After` over the limit; 0 disables a category).
  Uvicorn proxy-header trust is disabled by the CLI server and the Next
  proxy strips client forwarding headers, so clients behind a proxy
  share one bucket, and buckets reset on restart. This bounds bursts;
  it is not authentication and not a spend control. There is no in-app
  daily spend cap; set a spend limit on your provider key. Reports that
  a caller can bypass these limits to run unbounded paid jobs are in
  scope.
- **Invariant violations warn by default (WC-52).** Deterministic
  post-redline checks (inverted caps, protected-exception capping or
  removal, breach-refund stripping, replaced redaction markers,
  assignment contradictions, suspension mismatches,
  split-boundary orphans) surface remaining violations on the manifest,
  API, and dashboard banner, and append them to affected Word comments.
  `RULEBOOK_INVARIANT_POLICY=block` additionally drops edits that
  participate in inverted-super-cap, protected-exception,
  breach-refund-stripped, or redacted-span-replaced violations
  (recorded as `dropped_edits`); other kinds stay warn-and-surface in
  both modes because their precision on converted documents is not at
  blocking grade. A violation that ships under the default warn policy
  despite the banner is a known limitation, not a silent pass: inspect
  the banner before sending any redline.
- Issues that require prior compromise of the machine running Rulebook
  or theft of its local `.env` keys are out of scope, although reports
  of keys being exposed by Rulebook itself are in scope.
- Vulnerabilities in third-party LLM providers or other external
  services should be reported to those providers. A Rulebook flaw that
  sends data to a provider contrary to the configured provider and
  privacy settings is in scope.

Keep local secrets (`.env`, API keys, Drive tokens) out of tracked
files, and rotate any key you believe has been exposed.
