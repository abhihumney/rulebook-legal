# Sustainability and support

Rulebook is an open-source project maintained by one person today (see
[MAINTAINERS](https://github.com/abhihumney/rulebook-legal/blob/main/MAINTAINERS.md)).
This page states plainly what support exists, what is not offered, and
how the project is funded, so a company evaluating Rulebook does not
mistake community support for a vendor relationship.

## License and no warranty

Rulebook is licensed under the
[Apache License 2.0](https://github.com/abhihumney/rulebook-legal/blob/main/LICENSE).
The license covers the code for anyone, with or without payment.

Sections 7 and 8 of the license are explicit: the software is provided
"AS IS", without warranties of any kind, and the copyright holders
and contributors are not liable for damages arising from use of the
software. Sponsoring the project, asking questions, or opening
support issues does not change those terms, and no support channel
below turns Rulebook into legal advice or transfers responsibility
for a final document away from the reviewing lawyer.

## Community-supported today

| Area | Route | What to expect |
| :--- | :--- | :--- |
| Bugs and feature requests | GitHub issues (see the issue templates) | Best-effort review by the sole maintainer; no response-time guarantee |
| Questions and ideas | GitHub Discussions | Best-effort answers; no support entitlement |
| Security vulnerabilities | Private reporting only, per [SECURITY](https://github.com/abhihumney/rulebook-legal/blob/main/SECURITY.md) | Acknowledgement and triage aims stated there (targets, not guarantees, pre-1.0) |
| Supported versions | Latest beta release and `main` | Security fixes land on `main` first and in the next beta; older betas are not supported |
| Contributions | [CONTRIBUTING](https://github.com/abhihumney/rulebook-legal/blob/main/CONTRIBUTING.md) | Pull requests that follow the $0 gates and privacy boundary are the fastest path |
| Documentation errors | GitHub issues or a pull request | Corrections welcome; synthetic examples only |

Community support does not cover:

- A service-level agreement (SLA), guaranteed response time, or
  guaranteed fix date for any non-security issue.
- Your deployment, servers, network, or reverse proxy, beyond the
  documented self-hosting paths in [Deployment](deployment.md).
- Your LLM provider account, keys, spend, or outages. Rulebook is
  bring-your-own-key: you supply the provider key and set any spend
  cap with the provider.
- Modified forks, or combinations with products this repository does
  not ship.
- Legal correctness of any redline. A qualified lawyer reviews every
  edit before anything is sent (see the FAQ).

## Paid support and hosting

No paid support contract, hosted service, or SLA is offered for sale
today, and no price for support or hosting is published in this
repository. A company that needs contractual support terms cannot buy
them from this page.

What exists today is self-hosting under Apache-2.0, plus the
shadow-mode evaluation described in the [Pilot protocol](PILOT_PROTOCOL.md):
drafts are generated and graded but never sent, on your own instance,
with your own provider keys, and any published pilot results are
counts only.

Pilot packaging and pricing (what would be sold, at what price, and
under what support scope) is a separate maintainer decision that
depends on pilot evidence. It is tracked as WC-54 in the project
plan and has not been decided. If an offering is ever made, this page
will be updated before it is marketed, and it will need to state at
least: what is covered, supported versions, response targets, who
operates any hosted instance, where data is processed, subprocessors
and data-protection terms, how provider keys are handled, service
exit, and deletion of stored data. Until then, read every such topic
above as not offered.

## Sponsorship

[.github/FUNDING.yml](https://github.com/abhihumney/rulebook-legal/blob/main/.github/FUNDING.yml)
lists the GitHub handle `abhihumney` for
[GitHub Sponsors](https://github.com/sponsors/abhihumney).

As of 2026-12-12 the Sponsors page redirects to the maintainer
profile because enrollment is not complete: enabling sponsorships
requires the maintainer to finish the GitHub Sponsors signup (profile,
payout, and tax details) in their own account, which is a maintainer
account action and not part of this repository change. The Sponsor
button becomes functional once that signup is done.

Sponsorship is voluntary support for maintenance time. It does not
buy support, hosting, license rights, or control over the roadmap,
and unsponsored users keep the same Apache-2.0 rights.

## Evaluating Rulebook today

Use the documented paths and keep the known limits in view:

1. Self-host with Docker, `uv`/`pnpm`, or `pipx` (see
   [Quickstart](quickstart.md)), with your own provider key.
2. Keep the API on localhost or a private network, or behind your own
   authenticated HTTPS reverse proxy (see [Deployment](deployment.md)).
   Pre-1.0, authentication is an optional shared API key, not
   per-user accounts or SSO.
3. Read the [privacy and security threat model](PRIVACY_AND_SECURITY.md)
   before putting real agreements on a machine.
4. For a pilot, follow the [Pilot protocol](PILOT_PROTOCOL.md) shadow
   mode and record counts only; never commit real contract text to
   this repository.

Support questions route through GitHub issues and Discussions as in
the table above. Suspected vulnerabilities are never public issues:
use the private process in `SECURITY.md`.
