# Shadow-mode pilot protocol

This page is the protocol for a shadow-mode, lawyer-graded pilot of
Rulebook (WC-51). It exists to produce the precision evidence a general
counsel actually asks for, whether Rulebook's redlines are good enough
to send and how much lawyer time they save, without any confidential
document entering this repository.

Shadow mode means Rulebook drafts are generated and graded but **never
sent**. The sending step is replaced by diff review in Word. The
[synthetic trap rubric](https://github.com/abhihumney/rulebook-legal/blob/main/tests/test_trap_rubric.py)
(WC-27) runs in CI at $0 so regressions are caught before a pilot sees
them; this protocol is its lawyer-graded complement on real, closed
deals. Privacy handling follows [`AGENTS.md`](https://github.com/abhihumney/rulebook-legal/blob/main/AGENTS.md)
section 2 and the [privacy and security threat model](PRIVACY_AND_SECURITY.md).

## 1. Deal selection

Each pilot team contributes **3 to 5 closed deals** spanning both
paper types:

| Requirement | Detail |
| :--- | :--- |
| Count | 3 to 5 closed deals per pilot team. |
| Paper types | At least one customer-paper deal (Rulebook redlines the counterparty draft) and at least one our-paper deal (counterparty markup reviewed for silent edits). |
| Per-deal inputs | The counterparty draft as received, the final lawyer redline, and the Playbook version in force at review time. |
| Deal size | Recorded in the scorecard as a word count only. Dollar value is deliberately not recorded because deal value plus paper type can identify a deal. |
| Scope | Ordinary agreements of a type the Playbook purports to cover. Record any exclusion (for example an agreement type outside Playbook scope) before the runs, not after seeing results. |
| Storage | All three inputs stay **outside this repository** for the whole pilot: no contract text, party names, lawyer names, or deal filenames in any tracked file. Generated outputs may sit in a local, gitignored `runs/` folder on the pilot machine. |

Assign each deal a short code (`D1`, `D2`, and so on) before grading.
Only the code, paper type, and counts ever leave the pilot machine.

## 2. Freeze the setup before grading

Record these values in the scorecard **before** any draft is graded.
Changing them afterwards starts a new pilot; it does not silently
rewrite this one.

- Provider and model name, exactly as run (model drift is real, so the
  recorded model is part of the result).
- Playbook version in force for every deal in the pilot. If a deal was
  reviewed against a different Playbook version, say so in the Session
  Log narrative (counts only), or split the pilot.
- The decision thresholds from section 5, with the date they were
  recorded (`thresholds_recorded_on` in the scorecard).
- The spend estimate and its approval (section 3).

## 3. Spend estimate and approval

Live pilot runs spend paid LLM/API credits, so the usual rule applies:
an estimate first, explicit approval second, generation third. Nothing
in this protocol authorizes spend by itself.

Estimate line for the approval request:

> Estimated model spend: 3 to 5 agreements at the historical anchor of
> **$0.10 to $0.85 per agreement**, depending on model (the range
> recorded for the SEC benchmark and pilot planning on 2026-12-11, at
> the prices then in force), plus any approved re-runs. Confirm the
> current provider price at run time; the historical anchor is a
> planning range, not a quote.

Record the approved estimate, the actual `model_cost_usd` per deal
(from the run's usage telemetry in the manifest), and any re-run in the
scorecard. The $0 estimate endpoint and `MockLLMClient` runs are fine
for rehearsing the mechanics on synthetic documents, but they produce
no pilot evidence.

## 4. Run, inspect in Word, then grade

For each selected deal, outside this repository:

1. **Generate the shadow draft** from the counterparty draft with the
   frozen Playbook version. Record the run's invariant fields
   (`invariant_violation_count` and `invariant_violations` on the
   review manifest and API payloads, WC-50) for section 6.
2. **Word UX gate.** A person inspects one generated `.docx` and one
   sanitized `.docx` in Microsoft Word before grading counts, per
   `AGENTS.md`. If neither file opens cleanly in Word, stop the pilot
   and fix that first; do not grade around a corrupt artifact.
3. **Grade the edits blind first.** The reviewing lawyer grades each
   proposed edit (section 5 rubric) from the Rulebook draft alone,
   before comparing it with the final lawyer redline. Grading against
   the final first would inflate agreement through hindsight.
4. **Then unblind and count missed traps.** Compare the counterparty
   draft, the Rulebook draft, and the final lawyer redline. Every
   change the final redline makes that Rulebook did not propose is a
   missed trap, classified critical or non-critical below.
5. **Minutes saved (self-reported).** After grading each deal, the
   reviewer records one number: the minutes they estimate the Rulebook
   draft would have saved against starting from the counterparty draft
   cold. It is a self-report per deal, labelled reported wherever it
   is published, never a stopwatch measurement.

Keep the per-edit worksheet on the pilot machine. Only the counts in
section 7 leave it.

## 5. Grading rubric (per edit)

| Disposition | Meaning |
| :--- | :--- |
| Accept as-is | The edit is correctly placed, legally sound under the Playbook, and sendable with no change. |
| Accept modified | The legal direction is right, but the reviewer would change the wording (or a detail that does not change who bears the risk) before sending. |
| Reject | The edit is wrong, unnecessary, harmful, or misplaced. If the edit also changed the substantive risk position away from the Playbook, it is still a reject, not an accept-modified. |
| Missed trap | Not an edit disposition: a clause the final redline changes (or a Playbook walk-away line requires changing) that Rulebook left untouched or did not propose. Counted separately, never inside the edit dispositions. |

Missed traps split into two counts:

- **Critical:** the miss leaves uncapped or one-way risk in place, or
  contradicts a stated cap or consent rule. Examples of the shape (not
  an exhaustive list): unlimited liability, asymmetric uncapped
  indemnity, an inverted super-cap, an assignment clause that both
  permits a merger transfer and forbids it without consent.
- **Non-critical:** everything else the final redline changed that the
  draft missed.

The acceptance rate for the thresholds is
`(accept as-is + accept modified) / (all proposed edits)`. Missed
traps are not in the denominator; they are gated separately, which is
why a pilot can pass acceptance and still fail on a critical miss.

## 6. Invariant gate, false alarms, and readability

Every remaining invariant violation the draft carries (the WC-50
`invariant_violations` fields) is triaged by the reviewing lawyer:

| Triage outcome | Meaning |
| :--- | :--- |
| Confirmed | A real problem in the draft output. |
| False alarm | The detector fired on correct text. This is the precision signal for WC-52. |
| Unresolved | The reviewer cannot decide. Unresolved counts feed the threshold gate after triage. |

Record counts per v1 scorecard invariant kind (`inverted_super_cap`,
`assignment_merger_contradiction`, `suspension_days_mismatch`,
`split_boundary_orphan`): raised, confirmed, false alarm, unresolved.
The false-alarm rate per kind is `false alarm / raised` and is reported,
not gated, in this protocol. (Note: the redliner now has 8 invariant check
kinds total, and opt-in `RULEBOOK_INVARIANT_POLICY=block` shipped in WC-52 for
the 5 highest-severity kinds while `warn` remains the default. Pilot false-alarm
data still informs whether to change that default per kind; do not change it
from the synthetic rubric alone.)

**Readability spot checks at split boundaries.** For each deal, accept
all Track Changes in a working copy outside the repo, then read the
accepted text where a sentence is split across paragraphs or page
breaks (every split-boundary flag, plus any edit boundary the reviewer
is unsure about). Count spots checked and spots that read as broken or
unusable in accepted text (`checked` / `unreadable` in the scorecard).

## 7. Decision thresholds (record before the pilot starts)

These thresholds are the suggested starting point recorded for
maintainer discussion before the first pilot. A pilot team may tighten
them before its pilot starts; it may not loosen them after grading.
The validator defaults in `scripts/pilot_scorecard.py` match this table.

| Gate | Required | Why |
| :--- | :--- | :--- |
| Acceptance rate | At least 70% of edits accepted as-is or with minor wording changes | A draft a lawyer mostly accepts is a starting point; below this the review work shifts from editing to redoing. |
| Missed critical traps | Zero | One missed critical trap can cost more than every edit on the deal saved. |
| Unresolved invariant violations (after lawyer triage) | Zero | The lawyer either confirms the problem or clears it as a false alarm; "unknown" does not ship. |

A pilot that misses a gate has still produced useful evidence: record
the counts and the verdict as rendered. Do not re-grade until the
numbers pass.

## 8. Counts-only scorecard

The publishable artifact is a scorecard JSON validated and rendered by
[`scripts/pilot_scorecard.py`](https://github.com/abhihumney/rulebook-legal/blob/main/scripts/pilot_scorecard.py).
The schema is a strict allowlist, so contract text, names, or filenames
cannot be smuggled in through an extra field: unknown fields are
rejected. The template fields are:

| Field | Scope |
| :--- | :--- |
| `schema_version`, `pilot_code` | Top level. Short code only, for example `PILOT-1`. |
| `recorded_on`, `thresholds_recorded_on` | Top level. ISO dates; thresholds must be recorded on or before the scorecard date. |
| `provider`, `model`, `playbook_version` | Top level. Short labels, 80 characters or fewer. |
| `thresholds` | Top level. The three gates from section 7. |
| `deals[].deal_code`, `deals[].paper_type` | Per deal code plus `customer_paper` or `our_paper`. 3 to 5 deals, both paper types present, codes unique. |
| `deals[].word_count` | Per deal size in words. |
| `deals[].edit_count`, `deals[].dispositions` | Proposed-edit count and the accept-as-is / accept-modified / reject counts, which must sum to `edit_count`. |
| `deals[].missed_traps` | Critical and non-critical missed-trap counts. |
| `deals[].invariant_violations` | Raised / confirmed / false-alarm / unresolved totals plus the same counts in `by_kind`, keyed by the four v1 scorecard invariant kinds (the redliner now has 8 check kinds total; the four later kinds are outside the v1 scorecard allowlist). Each block must satisfy `raised = confirmed + false alarm + unresolved`. |
| `deals[].readability_spot_checks` | `checked` and `unreadable` counts from section 6. |
| `deals[].minutes_saved_reported`, `deals[].model_cost_usd` | Self-reported minutes saved and actual model cost for the deal. |

Validate and render locally at $0, for example with the tracked
synthetic example (counts are illustrative, clearly marked, and
produce no pilot evidence):

```bash
uv run python scripts/pilot_scorecard.py validate examples/pilot-scorecard.synthetic.json
uv run python scripts/pilot_scorecard.py render examples/pilot-scorecard.synthetic.json
```

For a real pilot, copy the synthetic example to a workspace outside
the repo, replace every count, code, date, and label with the pilot's
own, remove `"synthetic_example": true`, then validate and render. The
rendered Markdown is the scorecard that may enter this repo, recorded
with its counts and verdict in the Session Log of
[`docs/WORLD_CLASS_PLAN.md`](https://github.com/abhihumney/rulebook-legal/blob/main/docs/WORLD_CLASS_PLAN.md)
(which stays in the repo but is excluded from the published docs site). Never commit the
filled JSON if it was produced alongside contract material on the pilot
machine without re-checking it against the allowlist fields above; the
validator, not eyeballing, is the check.

## 9. Known limits

- Three to five deals is a smoke-grade sample. Report it as such; do
  not present the acceptance rate as a population estimate.
- Minutes saved is self-reported by the same lawyer who graded the
  drafts, and blind-then-unblind grading reduces but does not remove
  hindsight bias (the final redline exists before the pilot starts).
- Counts hide which clauses were hard. The per-kind invariant counts
  and the critical-miss count are the severity signals this protocol
  keeps; everything finer stays in the private worksheet.
- Results are tied to the recorded provider, model, and Playbook
  version. A model or Playbook change is a new pilot, not an update.
- This protocol decides nothing about invariant blocking policy
  (WC-52), hosted deployment (WC-53), or packaging and pricing
  (WC-54). It produces their inputs: acceptance rate, minutes saved,
  and per-kind false-alarm counts.

## 10. Related pages

- [Privacy and security threat model](PRIVACY_AND_SECURITY.md): what
  goes where, what is stored locally, and how to delete it.
- [Providers and privacy](providers-and-privacy.md): ZDR and provider
  destinations before any live run.
- [HTTP API](api.md): the review fields that carry invariant counts.
- [Troubleshooting](troubleshooting.md): cost overruns and upload caps
  if a run misbehaves.
