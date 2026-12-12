# Evaluation and launch evidence

Rulebook makes public quality and cost claims on the GitHub launch page
(README benchmark table and the pages linked from it). This page defines
which measurements may be published, what each one means, and the rule
that captures them during every benchmark run so the numbers stay
reproducible. It covers the SEC EDGAR benchmark
(`scripts/eval_sec_msas.py`, WC-26) and the expanded public-MSA corpus
run from the same conversion and invariant code.

## The capture rule (mandatory)

Every benchmark run report must carry, per source and in summary:

| Field group | Required fields |
| :--- | :--- |
| Provenance | Source URL, CIK, accession number, exhibit filename, downloaded-byte SHA-256, retrieval date |
| Pinning | Provider, model ID, triage model, reasoning effort, playbook name, version, rule count, and playbook content SHA-256 |
| Corpus | Converted word count, paragraph count |
| Outcome | Edit count, average diff ratio, favourable untouched count, batches completed and failed |
| Invariants | Pass or fail for all four gates (no corruptions, batch completion, favourable untouched disjoint, no remaining cross-section contradictions) |
| Usage | Calls, prompt, completion, reasoning, and cached tokens, estimated cost with its source (`provider_reported`, `estimated_table`, or `unknown`) |
| Launch metrics (schema v1) | `launch_capture_schema_version`, plus per-source `launch_metrics` (edits and cost per 10k words, tokens per word, seconds per 10k words, remaining violation count, favourable touch count, failed batch count) and the summary `launch` aggregate |

Rules:

1. No number may be published as launch evidence unless it comes from a
   report with `launch_capture_schema_version` present, a pinned model
   and playbook hash, a generation date, and per-source hashes.
2. Reports contain counts, hashes, and telemetry only, never contract
   text excerpts. Expanded-corpus reports stay in gitignored `runs/`;
   only the aggregated, counts-only tables derived from them may be
   published here or in the README.
3. Historical README numbers stay in place with dated footnotes when a
   newer pinned run supersedes them (WC-26 policy). Never silently edit
   a published table.
4. Simulated panel grades (see below) must be labelled simulated in
   every published claim. They are not lawyer approvals and must never
   be described as such.
5. MockLLM smoke reports are plumbing evidence only. Their edit counts
   are zero by design and must never be quoted as quality results.

## Metrics cleared for the launch page

| Metric | Definition | Launch claim allowed |
| :--- | :--- | :--- |
| Corpus size and mix | Agreements, converted words, vendor-paper versus customer-paper split, industries | Yes, with the pinned corpus list |
| Edits per 10k words | Total edits normalized by converted words (documents vary from about 6k to 62k words) | Yes |
| Average diff ratio | Mean `compute_word_diff_ratio` over edits, as in the existing README table | Yes, with model and date |
| Favourable untouched | Count per document plus favourable touch count (must be 0 by construction gate) | Yes |
| Invariant violations remaining | Count by kind after cross-section QA, per document and corpus total | Yes. Publish non-zero counts honestly with triage status |
| Batch completion | Completed versus failed batches, corpus wide | Yes |
| Corruptions | Output parse failures or paragraph-count changes (must be 0) | Yes |
| Cost per agreement and per 10k words | From `LLMUsage` (`provider_reported` preferred, otherwise the labelled pricing-table estimate) | Yes, with pricing basis and date stated |
| Tokens and time | Calls, prompt, completion, reasoning, cached tokens, seconds per 10k words | Yes, as efficiency context, not as a headline |
| Trap recall | Critical and non-critical traps present (Stage 0 blind annotation) versus found by the run | Yes, once the annotation exists for that corpus |
| Panel verdicts (simulated) | Weighted Good, Okay, Bad, Harmful shares from blind persona grading, with inter-persona agreement and calibration accuracy | Yes, only labelled simulated, with the human anchor result stated beside it |
| Counterparty prediction | Share of edits the customer-side persona predicts the counterparty accepts, counters, or strikes | Yes, labelled simulated prediction |
| Human anchor | One or more documents graded blind by a human using the WC-51 rubric (accept as-is, accept modified, reject, missed trap) | Yes, and required before panel numbers are presented as representative |

Metrics that must not be published as quality evidence: MockLLM edit
counts, unlabelled simulated grades, cost without its pricing basis,
and any aggregate over a corpus whose per-document rows are not
retained in the run report.

## Decisions this evidence supports

| Decision | Evidence used |
| :--- | :--- |
| Launch claims wording (WC-63 record) | Corpus totals, invariant counts, weighted panel verdicts, human anchor agreement |
| Invariant policy, warn versus block (WC-52) | Remaining violation kinds and counts, plus panel false-alarm grading per kind |
| Playbook fixes for the next version | Missed-trap list by clause topic, Harmful edits by topic, beyond-fallback edits |
| Model and reasoning-effort choice | Cost, time, and token results per document at the pinned effort, compared across runs before any change |
| Pilot packaging and pricing (WC-54) | Measured cost per agreement and per 10k words, minutes-to-review proxy from the panel hygiene pass |
| README table refresh | A new pinned live run reported under schema v1, added as a dated footnote beside the historical numbers |

## Panel grading extension (schema v2, planned)

The blind persona panel (vendor GC, pragmatic in-house, customer-side,
plus business operability) and the Stage 0 trap annotation are grading
work performed after generation. When that grading is run, its outputs
join the launch record as schema v2 fields: weighted verdict shares,
missed critical trap count, calibration accuracy, inter-persona
agreement, authority breaches, and the human anchor verdicts. Until a
grading run emits them, the corresponding claims in the table above
stay unpublished.

## Reproducing a run

```bash
# $0 smoke path (plumbing only, zero edits by design):
uv run python scripts/eval_sec_msas.py --mock

# Live path (spends credits; prints the historical estimate first and
# refuses to run without --i-approve-spend):
uv run python scripts/eval_sec_msas.py --live --i-approve-spend
```

Expanded-corpus runs reuse the same conversion, invariant checks, and
report fields from the stored exhibits under `runs/sec_eval_expanded/`.
