# Rulebook

**Open-source, privacy-first B2B legal contract redlining engine and
Microsoft Word Add-in.** Licensed under
[Apache-2.0](https://github.com/abhihumney/rulebook-legal/blob/main/LICENSE).

Rulebook turns a legal team's historical negotiation folders (*Initial
Draft, Redline Rounds, Final Executed*) into a transparent, Git-versioned
**Living Playbook**, performs **surgical native `.docx` Track Changes**
inside Microsoft Word or the Web Dashboard, and closes the learning loop
directly from your lawyers' real edits.

> **Legal and privacy first.** Rulebook is not legal advice. A qualified
> lawyer must review every redline, comment, and generated Playbook change
> before anything is sent or signed. Pre-1.0, authentication is an
> optional shared API key (off by default), so keep the API on
> `127.0.0.1` (localhost) or a private network or VPN, or behind an
> authenticated HTTPS reverse proxy. See [Providers and privacy](providers-and-privacy.md)
> and the [privacy and security threat model](PRIVACY_AND_SECURITY.md).

[![Rulebook demo: Smart Playbook Updates cards in the web dashboard](demo-poster.jpg)](https://github.com/abhihumney/rulebook-legal/releases/download/v0.2.0-beta/demo.mp4)

[Watch the demo (MP4)](https://github.com/abhihumney/rulebook-legal/releases/download/v0.2.0-beta/demo.mp4)
or the
[WebM version](https://github.com/abhihumney/rulebook-legal/releases/download/v0.2.0-beta/demo.webm).
The video is hosted as a release asset; the poster frame above is the only
demo image kept in the repo.

## Start here

| Goal | Page |
| :--- | :--- |
| Run Rulebook locally with Docker, `uv`/`pnpm`, or `pipx` | [Quickstart](quickstart.md) |
| Understand Playbooks, mining, PRs, and the contract graph | [Concepts](concepts.md) |
| See how the surfaces, core, and outputs fit together | [Architecture](architecture.md) |
| Why SQLite, in-memory jobs, a shared API key, and the other hard choices | [Decision records](adr/README.md) |
| Every `rulebook` command and subcommand | [CLI reference](cli.md) |
| The FastAPI endpoints behind the dashboard | [HTTP API](api.md) |
| Playbook YAML fields, from the Pydantic models | [Playbook schema](playbook-schema.md) |
| Providers, API keys, and where documents go | [Providers and privacy](providers-and-privacy.md) |
| Watch Google Drive workflow folders | [Google Drive sync](google-drive.md) |
| Sideload the Word add-in, or deploy it to a tenant | [Word add-in](word-addin.md) |
| Host it for a team, honestly | [Deployment](deployment.md) |
| Check Word, browser, and runtime versions before installing | [Compatibility](compatibility.md) |
| Accessibility target, audited routes, and known limits | [Accessibility](accessibility.md) |
| Current UI language status and the measured hardcoded string inventory | [Localization readiness](localization.md) |
| Sustainability and support | [Sustainability and support](sustainability.md) |
| Pilot protocol | [PILOT_PROTOCOL.md](PILOT_PROTOCOL.md) |
