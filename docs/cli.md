# CLI reference

The `rulebook` command is a [Typer](https://typer.tiangolo.com/) app
assembled in `src/rulebook/cli.py` from the command-group modules in
`src/rulebook/commands/`. This page lists every command and subcommand;
it is kept in sync by `tests/test_docs_site.py`, which fails if a
command exists in the app but not on this page. Run
`rulebook <command> --help` for the authoritative option list.

```bash
rulebook --version    # prints e.g. "rulebook 0.2.0b1"
rulebook --help
```

## Top-level commands

| Command | Purpose | Key arguments |
| :--- | :--- | :--- |
| `inspect-corpus` | Scan an agreements folder into DealTriplets and inspect revisions/authors | `path`, optional `--json-out` |
| `mine` | Mine Initial, Redline Rounds, and Final trajectories into a Living Playbook YAML | `path`, `--out`, `--our-role vendor\|customer`, `--db` |
| `benchmark` | Benchmark an AI draft against a lawyer's ground-truth redline | original, AI v1, and ground-truth paths, `--json-out` |
| `graph` | Build and inspect the Contract Dependency Graph (party map, defined terms, cross-references). Fully offline | `docx_path` |
| `review` | Run the surgical redliner (4-gate clause risk classification) on an incoming `.docx` | `docx_path`, `--playbook`, `--out`, `--deal-value`, `--role`, `--paper-type`, `--template`, `--max-clauses`, `--db`, `--manifest` |
| `sanitize` | Strip `[INTERNAL]` comments and re-attribute AI edits before sending | input, `--out`, `--author` |
| `feedback` | Diff AI_v1 against Lawyer_v2 and generate Playbook PR proposals | `--original`, `--ai-v1`, `--manifest`, `--lawyer-v2`, `--playbook`, `--db` |
| `serve` | Start the FastAPI backend for the Web UI | `--playbook`/`-p`, `--db`, `--uploads-dir`, `--host` (default `127.0.0.1`), `--port` |
| `init-saas` | Seed a parameterized 20-clause SaaS Playbook and Company Profile (`$0`) | `--out`, `--db`, `--company`, `--email` |
| `pr` | Manage human-approved Playbook PR proposals | subcommands below |
| `template` | Onboard and manage standard company contract templates | subcommands below |
| `drive` | Sync and watch Google Drive workflow folders (needs the `drive` extra) | subcommands below |

`review` spot-check size: `--max-clauses 6` limits a live run to a small
sample. Live commands spend provider credits; see
[Troubleshooting](troubleshooting.md#cost-overruns) before running them.

## `rulebook pr` subcommands

| Subcommand | Purpose |
| :--- | :--- |
| `pr list` | List Playbook PR proposals, optionally filtered and capped |
| `pr approve <PR_ID>` | Approve and apply a proposal to `playbook.yaml` |
| `pr dismiss <PR_ID>` | Dismiss a proposal as a one-off exception; no rule changes |
| `pr consolidate` | Semantically deduplicate pending PRs and auto-accept `Seen >= 3` patterns across distinct deals (never `locked` rules) |
| `pr revert <PR_ID>` | Surgically revert an approved or auto-accepted PR |

## `rulebook template` subcommands

| Subcommand | Purpose |
| :--- | :--- |
| `template add` | Register a standard template for Our Paper detection and baseline language |
| `template list` | List onboarded templates |
| `template remove` | Remove a template from the database |
| `template init-playbook` | Bootstrap a Day-1 draft Living Playbook from a template |

## `rulebook drive` subcommands

Needs `pipx install "rulebook-legal[drive]"` or
`uv sync --extra drive`. Details in [Google Drive sync](google-drive.md).

| Subcommand | Purpose |
| :--- | :--- |
| `drive init` | Discover or create the 6 watched workflow folders |
| `drive status` | Show folder sync state, synced items, templates, and pending PRs |
| `drive sync` | Run one incremental sync cycle across all 6 folders |
| `drive watch` | Continuously watch folders and trigger sync cycles, with `--max-files-per-cycle` guardrail |

## Worked example

```bash
# Seed a playbook offline ($0), then inspect the synthetic sample graph
uv run rulebook init-saas --out playbook.yaml --db runs/rulebook.db \
  --company "Acme Cloud, Inc." --email "legal@acme.example"
uv run rulebook graph "examples/Sample_Northstar_Enterprise_SaaS_MSA_\$250k.docx"

# Live review (spends credits: estimate first, see Troubleshooting)
uv run rulebook review incoming_msa.docx --playbook playbook.yaml \
  --out AI_v1.docx --deal-value 250000 --db runs/rulebook.db

# Sanitize before sending, then learn from the lawyer's edit
uv run rulebook sanitize AI_v1.docx --out Customer_Ready.docx --author "Legal Team"
uv run rulebook feedback --original incoming_msa.docx --ai-v1 AI_v1.docx \
  --manifest AI_v1.manifest.json --lawyer-v2 Lawyer_v2.docx \
  --playbook playbook.yaml --db runs/rulebook.db
uv run rulebook pr list --db runs/rulebook.db
```
