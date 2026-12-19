# Rulebook

Turn your past deals into a living playbook. Redline incoming counterparty paper in Microsoft Word, with every edit as a tracked change you accept, reject, or rewrite.

[Website](https://getrulebook.com/) · [Docs](https://getrulebook.github.io/rulebook-legal/) · [Try it](#try-it-in-5-minutes) · [Apache-2.0](LICENSE) · [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/getrulebook/rulebook-legal/badge)](https://scorecard.dev/viewer/?uri=github.com/getrulebook/rulebook-legal)

https://github.com/user-attachments/assets/67961897-ec0a-424c-b2dc-e68510080249

*1m45s walkthrough: onboarding, deal review and safety gates, Word add-in, learning loop. [Full quality MP4](https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.mp4) | [WebM](https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.webm)*

**Just want to inspect a redline in Word?** Download the synthetic Northstar SaaS MSA set (12 native Track Changes edits, no setup): [Sample redlined MSA (.docx)](website/public/samples/Northstar_SaaS_MSA_Redlined.docx) · [Original (.docx)](website/public/samples/Northstar_SaaS_MSA_Original.docx) · [Customer-ready copy (.docx)](website/public/samples/Northstar_SaaS_MSA_Customer_Ready.docx) (`[INTERNAL]` notes stripped).

## What it does for you

- **Playbook from your past deals.** Mines drafts, redlines, and final executed copies into a versioned playbook. Or start from zero in about 5 minutes.
- **Redlines in Word.** Native Track Changes. *Needs Lawyer Decision* is split from routine cleanup, schedule cells group into one-click cards, and **Ready for Customer** strips internal notes.
- **You stay in control.** Every edit is tracked and reviewable; locked policies never change automatically.
- **Learns from your edits.** Captures Word edits and signed finals. Plain-English change cards; patterns auto-apply only after 3+ separate deals, with one-click undo.
- **Catches classic AI mistakes.** Flags inverted liability caps, capped fraud, willful misconduct, or personal injury carve-outs, stripped breach refunds, replaced redactions, and broken cross-references before anything ships (with optional hard-block mode for the five highest-severity kinds via `RULEBOOK_INVARIANT_POLICY=block`). Favorable clauses stay untouched.

## Tested on real public SEC filings

![Fortune 500 SEC benchmark: Anthem, Inc. / Castlight Health, Fortune 20 SaaS MSA, 19,058 words, 81 edits, 16 favorable clauses untouched, $0.124 run cost, 0 corruptions; Capital One Services / Inspirato, Fortune 100 Banking MSA, 17,302 words, 77 edits, 33 favorable untouched, $0.147, 0 corruptions; JPMorgan Chase Bank / CompoSecure, Fortune 12 Banking MSA, 12,730 words, 59 edits, 22 favorable untouched, $0.101, 0 corruptions; totals: 49,090 words, 217 edits, 71 favorable untouched, 89 of 89 API batches, $0.372 total cost, zero Word Track Changes corruptions](docs/assets/sec-benchmarks.png)

*Three public Fortune 500 MSAs: 49,090 words, 217 edits, 71 favorable clauses untouched, 89 of 89 API batches completed, $0.372 total run cost, zero Word Track Changes corruptions. Historical maintainer runs; reproduce with [`scripts/eval_sec_msas.py`](scripts/eval_sec_msas.py).*

<details>
<summary>Benchmark numbers as a table</summary>

| Public SEC agreement | Size | Edits | Avg diff | Favorable untouched | Run cost | Corruptions |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Anthem, Inc. / Castlight Health** | 19,058 words | 81 | 0.280 | 16 | **$0.124** | 0 |
| **Capital One Services / Inspirato** | 17,302 words | 77 | 0.436 | 33 | **$0.147** | 0 |
| **JPMorgan Chase Bank / CompoSecure** | 12,730 words | 59 | 0.371 | 22 | **$0.101** | 0 |

</details>

On 20 more public SEC MSAs (2026-12-12, Meta `muse-ember-1.1` at `max` reasoning effort): 1,519 edits, $3.55 total ($0.18 per agreement), 19 of 20 with zero corruptions (Sabre/DXC had one inserted paragraph break; zero unreadable files), and 14 of 20 passing all four benchmark gates. Default `.env.example` uses OpenRouter (ZDR requested) with `google/gemini-3.5-flash-lite` at `low` reasoning effort; see [Providers and privacy](docs/providers-and-privacy.md#benchmark-model-vs-default-model). Grades were simulated, not lawyer verdicts. Full results: [`docs/EVALUATION_RESULTS.md`](docs/EVALUATION_RESULTS.md).

![Expanded 20-agreement benchmark: left edit-quality dot field with one mark per edit by simulated grade; right per-agreement ledger sorted by edits per 10,000 words showing grade mix, edits, density, list cost and verdict; simulated single-agent grading, not lawyer verdicts](docs/assets/expanded-benchmarks.png)

*Left: edit-quality dot field with one mark per edit across 1,519 edits (Good 1,052, Okay 349, Bad 117, Harmful 1) and document verdict counts. Right: per-agreement ledger sorted by edits per 10,000 words, showing each agreement's grade mix, edits, density, list cost and simulated verdict (NSB/Boot Barn marked † for one skipped batch). Costs are at Meta list pricing; simulated single-agent grading, not lawyer verdicts.*

Sample contract: [`examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`](examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx) · [Redlined (.docx)](website/public/samples/Northstar_SaaS_MSA_Redlined.docx) · [Customer-ready (.docx)](website/public/samples/Northstar_SaaS_MSA_Customer_Ready.docx)

## How it compares

![Rulebook compared with paid legal-AI suites (Harvey, Spellbook, Legora class). Playbook: Rulebook mines your negotiation history or seeds from 0 deals in about 5 minutes; paid suites are built from your standards, templates, and precedents. Word workflow: native Track Changes, lawyer-decision and cleanup queues, one-click internal-note strip; paid suites also do native Word review. Where documents live: your machine or Docker volume, only your chosen model provider sees clause text, zero data retention by default or fully local Ollama; paid suites are vendor-hosted clouds. Price: $0 self-hosted, measured model cost $0.18 per agreement at list prices, about $3.60 per month for 20 agreements; paid suites are quotes only, third-party reports of $99 to $1,200 per seat per month.](docs/assets/how-it-compares.png)

*Competitor details from public product pages and December 2026 reporting; prices are third-party reports, not quotes. Full 10-row comparison: [`docs/EVALUATION.md`](docs/EVALUATION.md).*

## Legal and privacy

**Rulebook is not legal advice.** A qualified lawyer must review every redline, comment, and playbook change before anything is sent or signed.

- **Documents stay on your machine.** Playbook, database, and uploads live in local files or a Docker volume. Delete any review with Delete review; `docker compose down -v` removes the data volume.
- **Only clause text goes to your model provider.** Default is OpenRouter with zero data retention requested (`OPENROUTER_ZDR=true`); direct Anthropic, OpenAI, Gemini, Meta, or fully local Ollama also work.
- **No per-user login yet (pre-1.0).** There is no built-in per-user authentication. Keep it on `127.0.0.1`, a private network or VPN, or behind an authenticated HTTPS proxy. Set `RULEBOOK_API_KEY` for shared use and a spend limit on your provider key.

Details: [Providers and privacy](docs/providers-and-privacy.md), [Privacy and security](docs/PRIVACY_AND_SECURITY.md), [Deployment](docs/deployment.md), [report a vulnerability](SECURITY.md).

## Try it in 5 minutes

**Zero `.env` editing required.** Clone the repo and double-click the 1-click launcher:

```bash
git clone https://github.com/getrulebook/rulebook-legal.git rulebook
```

- **macOS:** double-click `Start-Rulebook.command` (stops cleanly with `Stop-Rulebook.command`)
- **Windows:** double-click `Start-Rulebook.bat` (stops cleanly with `Stop-Rulebook.bat`)
- **Terminal:** `cd rulebook && docker compose up --build`

Your browser opens `http://localhost:3000` automatically. Connect any AI provider (OpenRouter with Zero Data Retention, Anthropic, OpenAI, Gemini, Meta, or offline Ollama) right inside the setup wizard, confirm your company profile, upload past redlined or executed `.docx` agreements (optional), and test on the [sample MSA](examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx). Review the cards, apply Track Changes, click **Ready for Customer** to strip internal notes, then **Capture for Playbook** or **Learn from Final Doc** in Word.

### Full zero-to-redline walkthrough (5m16s)

https://github.com/user-attachments/assets/f1a2450a-cc1b-45d5-9d99-4a910706ba34

*5m16s end-to-end walkthrough from a clean Mac to a redlined Fortune 500 enterprise SaaS MSA inside Microsoft Word: GitHub clone, Docker Desktop + 1-click start, OpenRouter (single API key + Zero Data Retention), zero-`.env` browser onboarding, uploading past redlined and signed agreements, sideloading the Word add-in, surgical Track Changes, Ready for Customer, and Playbook learning. [Full quality 1080p MP4](https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/zero-to-redline-walkthrough.mp4)*

| I want to... | Start here |
| :--- | :--- |
| Run locally (`uv` + `pnpm`) | [`docs/quickstart.md`](docs/quickstart.md) |
| CLI only (`pipx install rulebook-legal`) | [`docs/cli.md`](docs/cli.md) and [PyPI](https://pypi.org/project/rulebook-legal/) |
| Word add-in | [`word-addin/README.md`](word-addin/README.md) and [`docs/word-addin.md`](docs/word-addin.md) |
| Google Drive sync | [`docs/google-drive.md`](docs/google-drive.md) |
| Team hosting or troubleshooting | [`docs/deployment.md`](docs/deployment.md), [`docs/troubleshooting.md`](docs/troubleshooting.md) |

Ports bind to `127.0.0.1` (`3000`, `8000`, `3443`). For shared use, set `RULEBOOK_API_KEY` and put Rulebook behind SSO, VPN, or an authenticated reverse proxy.

## Docs and community

[Quickstart](docs/quickstart.md) | [Providers and privacy](docs/providers-and-privacy.md) | [Word add-in](docs/word-addin.md) | [CLI](docs/cli.md) | [Evaluation](docs/EVALUATION.md) | [Expanded results](docs/EVALUATION_RESULTS.md) | [FAQ](docs/faq.md) | [Contributing](CONTRIBUTING.md) | [Maintainers](MAINTAINERS.md) | [Security](SECURITY.md) | [Sustainability](docs/sustainability.md)

New contributors start with [`CONTRIBUTING.md`](CONTRIBUTING.md) (privacy boundary, $0 checks, PR expectations); review areas are in [`MAINTAINERS.md`](MAINTAINERS.md). Community-supported under Apache-2.0, with no paid support, hosting, or SLA ([`docs/sustainability.md`](docs/sustainability.md)).

## Contributors

Thanks to everyone who contributes. Follows the [all-contributors specification](https://allcontributors.org/); machine-readable list in [`.all-contributorsrc`](.all-contributorsrc):

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/abhihumney"><img src="https://avatars.githubusercontent.com/u/215119530?v=4?s=100" width="100px;" alt="abhihumney"/><br /><sub><b>abhihumney</b></sub></a><br />Maintainer</td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/flaviomartil"><img src="https://avatars.githubusercontent.com/u/60192455?v=4?s=100" width="100px;" alt="Flávio Martil"/><br /><sub><b>Flávio Martil</b></sub></a><br />Documentation</td>
    </tr>
  </tbody>
</table>
<!-- markdownlint-restore -->
<!-- prettier-ignore-end -->
<!-- ALL-CONTRIBUTORS-LIST:END -->
