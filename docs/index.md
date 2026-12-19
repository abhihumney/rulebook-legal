# Rulebook

**Open-source, privacy-first B2B legal contract redlining engine and
Microsoft Word Add-in.** Licensed under
[Apache-2.0](https://github.com/getrulebook/rulebook-legal/blob/main/LICENSE).

<video controls playsinline preload="metadata" poster="demo-poster.jpg" style="width:100%;border-radius:10px;">
  <source src="https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.mp4" type="video/mp4">
  <source src="https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.webm" type="video/webm">
</video>

*1m45s walkthrough (1.2x, 4K-sourced, audio & captions): 5-Minute Onboarding -> Deal Review & Safety Gates -> Native Microsoft Word Add-in -> Living Playbook. The v0.3.0-beta.1 demo overlay shows "7 Blocking Invariants"; current code has 8 invariant check kinds, 5 blocking kinds in block mode (default warn mode flags them on the manifest), and 4 published benchmark gates.* Full 1080p download: [MP4](https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.mp4) | [WebM](https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.webm).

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
| UI language status: English only today, with the measured string inventory | [Internationalization](internationalization.md) |
| What community support means, and what paid support is not offered today | [Sustainability and support](sustainability.md) |
| Shadow-mode lawyer-graded pilot: deals, rubric, thresholds, scorecard | [Pilot protocol](PILOT_PROTOCOL.md) |
| Word, Ollama, Drive, or cost problems | [Troubleshooting](troubleshooting.md) |

## Why Rulebook?

1. **5-Minute Cold-Start Onboarding:** start with zero historical deals
   (a parameterized 20-clause SaaS Playbook), one house template, or a
   mined corpus of past agreements.
2. **Native Microsoft Word Add-in:** a two-bucket queue that separates
   **Needs Lawyer Decision** from **Standard Playbook Cleanup**, table
   cards for schedule cells, and **Ready for Customer** sanitizing in one
   click.
3. **Smart Playbook Updates:** plain-English **What Changed** cards for
   lawyer edits, semantic clustering across deals, auto-accept at
   `Seen >= 3` (except `locked` rules), and 1-click Undo.
4. **Privacy-first BYO-LLM:** OpenRouter with Zero Data Retention by
   default, or direct Anthropic, OpenAI, Gemini, or local Ollama. The
   `$0` test suite and offline demo use a mock client and send nothing.
5. **Contract Dependency Graph and invariant checks:** party roles,
   defined terms, and cross-references are mapped before redlining, and
   numeric inconsistencies (such as an inverted super-cap) are surfaced
   on the review instead of being buried in a comment.

## Reproducible benchmarks

The README benchmark table is historical maintainer results. The pinned
script behind the current numbers is
[`scripts/eval_sec_msas.py`](https://github.com/getrulebook/rulebook-legal/blob/main/scripts/eval_sec_msas.py):
it downloads three public SEC EDGAR MSAs by accession number, runs the
review with recorded settings, and asserts the invariants. The mock smoke
path is free:

```bash
uv run python scripts/eval_sec_msas.py --mock
```

A live run spends API credits and requires `--live --i-approve-spend`
after an estimate. A synthetic sample MSA is included at
[`examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`](https://github.com/getrulebook/rulebook-legal/blob/main/examples/Sample_Northstar_Enterprise_SaaS_MSA_%24250k.docx)
for immediate offline testing.
