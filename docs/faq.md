# FAQ

## Is Rulebook legal advice?

No. Rulebook is draft assistance. A qualified lawyer must review every
redline, comment, and Playbook change before anything is sent or
signed, and responsibility for the final document stays with the
reviewing lawyer and team. See the legal and privacy section of the
[README](https://github.com/abhihumney/rulebook-legal/blob/main/README.md)
and [Providers and privacy](providers-and-privacy.md).

## Which LLM providers are supported?

OpenRouter (the default, with Zero Data Retention requested when
`OPENROUTER_ZDR=true`), direct Anthropic, OpenAI, and Gemini, and
Ollama at `OLLAMA_BASE_URL`. The test suite and offline demo use a
`MockLLMClient` and make no live calls. You supply the key and set any
spend cap at the provider.

## Where do my documents go, and what is stored?

Where they go depends on the provider you configure (see the per-provider
table in [Providers and privacy](providers-and-privacy.md)). What stays
local is the Playbook YAML, one SQLite database, and an uploads folder
(paths in the same table). Nothing is encrypted at rest by Rulebook, and
deletion is manual filesystem deletion at the configured paths. The
short threat model is the
[privacy and security page](PRIVACY_AND_SECURITY.md).

## Can I expose the API to my whole team?

Not directly. Pre-1.0 the API has no built-in per-user authentication:
an optional shared API key (`RULEBOOK_API_KEY` from WC-33) can gate
`/api/*`, and in the shipped stack the web server injects the same
server-side value upstream for dashboard, Word, and download
requests (WC-53), but it is one shared secret, not per-user accounts.
Keep it on `127.0.0.1` or a private network or VPN,
and the store is a single-instance SQLite design. The supported team
shape today is a
single-tenant instance behind your own authenticated HTTPS reverse
proxy; see [Deployment](deployment.md).

## What does the Word add-in need?

Desktop or web Word, a running backend and web UI (or a hosted origin
for the production manifest), and the HTTPS proxy on port 3443 for the
localhost dev path. Tenant-wide deployment goes through the Microsoft
365 admin center, and AppSource submission is a tracked maintainer
checklist. See [Word add-in](word-addin.md). Other office suites are
not a supported taskpane surface today.

## How does the learning loop work?

Your edits to an AI draft become Playbook proposals. Similar edits
across deals cluster into `Seen Nx` cards on `/prs`; a pattern confirmed
across 3 or more distinct deals auto-applies, except `locked` rules,
and every application can be reverted with one-click Undo. See
[Concepts](concepts.md#closing-the-loop-playbook-prs).

## What if the review flags an invariant violation?

Remaining numeric or logical inconsistencies (such as an inverted
super-cap: a specific cap below the general cap) surface on the review
manifest, the API payload, and a dashboard alert banner, with a
do-not-send instruction. Fix the flagged clauses with your lawyer
before sending. Whether edits should be blocked or auto-repaired is a
separate decision tracked as WC-52, informed by pilot data (see the
[Pilot protocol](PILOT_PROTOCOL.md)).

## Which languages does the UI support?

English only today. The web UI declares `lang="en"`, ships no i18n
library or message catalogs, and loads Latin-subset fonts only. The
measured hardcoded-string inventory per surface and the lightweight
approach that would be picked later (`next-intl`, not implemented) are
on the [Internationalization](internationalization.md) page.

## Is there paid support or a hosted Rulebook?

No. Rulebook is community-supported under Apache-2.0, pre-1.0, with
best-effort issue and Discussions review by the sole maintainer and
no SLA. No paid support contract, hosted service, or price is offered
in this repository today; self-hosting with your own provider keys
and the shadow-mode [Pilot protocol](PILOT_PROTOCOL.md) are the
supported evaluation paths. See
[Sustainability and support](sustainability.md) for what community
support covers, what it does not, and how voluntary sponsorship
through `.github/FUNDING.yml` works (enrollment pending, see that
page).

## How do I verify a change without spending anything?

`uv run pytest -q` runs the full suite against the mock client at `$0`.
`uv run rulebook graph` on the synthetic sample is fully offline, and
`uv run python scripts/eval_sec_msas.py --mock` runs the benchmark
harness with invariant checks and no provider calls. Live runs need an
estimate and approval first; see
[Troubleshooting](troubleshooting.md#cost-overruns).
