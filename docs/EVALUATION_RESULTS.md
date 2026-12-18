# Expanded public-MSA evaluation results (2026-12-12)

Counts-only results from running Rulebook over 20 additional public
SEC EDGAR master agreements (10 vendor-paper SaaS/cloud agreements,
10 customer-paper IT and business-process services agreements),
beyond the three historical exhibits in the README table. Full
method, capture rule, and claim limits: [EVALUATION.md](EVALUATION.md).

| Setting | Value |
| :--- | :--- |
| Date | 2026-12-12 |
| Provider and model | Meta Model API, `muse-ember-1.1`, reasoning effort `max` (only model used) |
| Playbook | Cold-start baseline (`build_cold_start_playbook`, default company profile), content SHA-256 `a250a1f27702950c...` in batch worker reports |
| Corpus | 20 SEC EDGAR exhibits converted to `.docx` (476,953 parsed words), stored locally with per-file SHA-256 manifests |
| Grading | Single-agent simulated vendor-GC grading of every edit against the playbook (all walkaway and high-risk edits individually; large documents bulk-graded by clause group with every-8th-edit sampling). Not independent panel calls and not lawyer grading |

## Corpus totals

| Metric | Value |
| :--- | :--- |
| Agreements | 20 (10 vendor paper, 10 customer paper) |
| Converted words | 476,953 |
| Edits | 1,519 (31.8 per 10k words) |
| Favourable clauses untouched | 2,787 (0 favourable touches in the disjointness gate where it applies) |
| Batches | 929 of 930 completed (1 batch skipped on a provider capacity timeout, NSB/Boot Barn bcdr) |
| LLM calls | 1,872 |
| Tokens | 9,466,587 prompt (3,628,180 cached), 8,962,826 completion (7,936,216 reasoning) |
| Cost at list pricing | $3.55 total, $0.18 per agreement, $0.0745 per 10k words (Meta list $0.07 input / $0.002 cached input / $0.35 output per 1M tokens; actual billed amount depends on promotion status of the account) |
| Sequential model time | 13,980 seconds summed across documents |
| Deterministic gates | 14 of 20 documents pass all four benchmark gates. Failures (6): Sabre/DXC (`no_corruptions`: paragraph count changed by an inserted paragraph break, 2,340 to 2,341), GlobalLogic (`cross_section_contradictions`: 6 split-boundary false alarms), NSB/Boot Barn (`batch_completion` and `cross_section_contradictions`: skipped batch plus 2 split-boundary false alarms), CrowdEngine (`cross_section_contradictions`: 1 pre-existing source inconsistency flagged by the suspension-period detector), EveMeta (`cross_section_contradictions` detector flag, no separate defect note in the counts dataset), and CoreWeave (`cross_section_contradictions` detector flag, no separate defect note in the counts dataset) |
| Document verdicts (simulated GC) | Send after fixes: 15. Rework: 4 (Sabre/DXC, GlobalLogic, ING/Cognizant, Washington Gas/Accenture, all on over-editing posture). Send after verification: 1 (QAD/RxSight). Send as-is: 0 |
| Edit grades (simulated GC) | Good 1,052 (69.3%), Okay 349 (23.0%), Bad 117 (7.7%), Harmful 1 (0.1%) |

The single Harmful grade is in NACR Private Cloud Agreement (17 Good, 6 Okay, 3 Bad, 1 Harmful). The counts-only dataset in `charts/data/expanded-20msa-2026-12-12.json` records per-agreement grade counts but not individual edit text or the grader's rationale, so the specific Harmful edit cannot be identified from the data in this repo.

![Expanded 20-agreement benchmark: left edit-quality dot field with one mark per edit by simulated grade; right per-agreement ledger sorted by edits per 10,000 words showing grade mix, edits, density, list cost and verdict; simulated single-agent grading, not lawyer verdicts](assets/expanded-benchmarks.png)

*Left: edit-quality dot field with one mark per edit across 1,519 edits (Good 1,052, Okay 349, Bad 117, Harmful 1) and document verdict counts. Right: per-agreement ledger sorted by edits per 10,000 words, showing each agreement's grade mix, edits, density, list cost and simulated verdict (NSB/Boot Barn marked † for one skipped batch). Costs are at Meta list pricing; simulated single-agent grading, not lawyer verdicts.*

## Per-document results

| Agreement | Words | Edits | Favourable untouched | Batches | List cost (USD) | Verdict |
| :--- | ---: | ---: | ---: | :---: | ---: | :--- |
| Sabre/DXC MSA (2020) | 61,542 | 238 | 196 | 96/96 | 0.455 | Rework |
| Sun Life MSA (2013) | 46,871 | 134 | 287 | 93/93 | 0.341 | Send after fixes |
| Broadridge/Penson MSA | 41,960 | 103 | 258 | 66/66 | 0.242 | Send after fixes |
| ING/Cognizant MSA | 36,833 | 145 | 113 | 65/65 | 0.287 | Rework |
| Washington Gas/Accenture MSA | 33,232 | 109 | 142 | 56/56 | 0.245 | Rework |
| MetroPCS/InComm MSA | 25,825 | 87 | 89 | 39/39 | 0.166 | Send after fixes |
| Demandware MSA | 25,805 | 101 | 235 | 63/63 | 0.241 | Send after fixes |
| GlobalLogic/Motricity MSA | 25,636 | 191 | 143 | 62/62 | 0.328 | Rework |
| Covance/Galectin MSA | 24,572 | 67 | 242 | 57/57 | 0.173 | Send after fixes |
| SEI MSA (2005) | 22,436 | 47 | 189 | 46/46 | 0.139 | Send after fixes |
| NSB/Boot Barn SaaS Agreement | 21,684 | 34 | 277 | 55/56 | 0.152 | Send after fixes |
| Accenture MSA (2015) | 18,880 | 58 | 96 | 36/36 | 0.159 | Send after fixes |
| DemandTec Master Agreement | 18,726 | 32 | 54 | 26/26 | 0.097 | Send after fixes |
| AppTech MSA | 15,614 | 31 | 100 | 29/29 | 0.090 | Send after fixes |
| Palantir standard terms (2025) | 13,566 | 25 | 78 | 25/25 | 0.111 | Send after fixes |
| CrowdEngine MSA | 10,684 | 16 | 67 | 22/22 | 0.070 | Send after fixes |
| NACR Private Cloud Agreement | 10,268 | 27 | 92 | 27/27 | 0.074 | Send after fixes |
| EveMeta/Brag House SaaS Agreement | 8,510 | 38 | 31 | 22/22 | 0.077 | Send after fixes |
| CoreWeave Customer Agreement | 8,171 | 18 | 45 | 22/22 | 0.055 | Send after fixes |
| QAD/RxSight Cloud Services Agreement | 6,138 | 18 | 53 | 22/22 | 0.050 | Send after verification |

## Recurring defect patterns found by grading

| Pattern | Example | Status |
| :--- | :--- | :--- |
| Liability exceptions capped or deleted (fraud, willful misconduct, personal injury, intentional breach brought under a 2x super-cap, or exception items replaced with `[Reserved.]`) | Sun Life Section 10.4, AppTech para 122, CoreWeave para 67, Sabre paras 1101/1104, Covance para 184 | Detector shipped 2026-12-13: invariant check 5 in `redline_invariants.py` now flags `protected_exception_capped` and `protected_exception_removed` deterministically (verified against batch manifests: flags Sun Life, AppTech, NACR; silent on QAD). Block mode shipped 2026-12-14 (WC-52): `RULEBOOK_INVARIANT_POLICY=block` drops edits participating in inverted-super-cap or protected-exception violations to a fixpoint and records them as `dropped_edits`; default remains warn-and-surface. Largest Bad-edit class in the corpus |
| Prepaid fees made non-refundable even when the customer terminates for the vendor's uncured material breach | CoreWeave para 76, AppTech para 130, CrowdEngine para 141 | Fixed in code 2026-12-16: cold-start baseline (`baseline.py`) and redline prompts (`redline_constants.py`) now preserve vendor-breach refund carve-outs, and invariant check 6 (`breach_refund_stripped` in `redline_invariants.py`) flags and blocks (`RULEBOOK_INVARIANT_POLICY=block`) edits that strip breach refunds or inject blanket non-refundability into uncured-breach termination clauses |
| Figures inserted for amounts redacted in the public exhibits (caps, cure periods, wind-down months, insurance limits) | CoreWeave paras 64/75/79, DemandTec insurance schedule | Fixed in code 2026-12-16: redline prompts (`redline_constants.py`) forbid fabricating figures over redacted/blank spans (`[***]`, `[REDACTED]`, `____`), and invariant check 7 (`redacted_span_replaced` in `redline_invariants.py`) flags and blocks (`RULEBOOK_INVARIANT_POLICY=block`) edits that replace redaction markers without preserving the marker or using a bracketed confirmation placeholder (`[amount to be confirmed]`) |
| Placeholder notice email (`legal@company.com`) inserted by the model from baseline playbook defaults | QAD para 106 (first runs), Demandware paras 417/439/449, DemandTec notices | Fixed in code during the batch (`redline_company.py` treats placeholder-domain addresses as missing and scrubs them to `[notice email to be confirmed]`). Documents generated before the fix retain the defect and are graded Bad there |
| List-label split-boundary false alarms on converted documents | CoreWeave (27 flags, pre-fix run), GlobalLogic (6), NSB (2) | Fixed in code during the batch (`_LIST_LABEL_RE` accepts the converted `q. \|` label format) |
| Over-editing posture on large customer-paper services agreements | GlobalLogic 191 edits (74 per 10k words), Sabre 238 edits with 40 walkaway-labelled edits | Open. Individual edits are usually coherent; a GC would triage to material points before sending |

## Honest limits

- Grades are simulated by one agent against the playbook. They are not
  lawyer verdicts, not independent panel grading, and not calibrated
  against a human anchor yet (the human anchor is the open WC-63 step).
- Public exhibits are redacted, so cap amounts and exception lists are
  partly unobservable. Edits touching redacted spans are flagged in
  grading notes.
- One batch (NSB/Boot Barn bcdr) was skipped when the provider timed
  out at capacity, and one Sabre paragraph-count change (an inserted
  paragraph break) fails the strict corruption gate although the file
  parses and its zip is intact.
- Costs are list-price estimates from token counts (cached input at
  the cached rate). Actual billed amounts depend on the account's
  promotion status.

## Counts used on this page

- Invariant checks in code: 8 kinds (`inverted_super_cap`,
  `assignment_merger_contradiction`, `suspension_days_mismatch`,
  `split_boundary_orphan`, `protected_exception_removed`,
  `protected_exception_capped`, `breach_refund_stripped`,
  `redacted_span_replaced`) in
  `src/rulebook/review/redline_invariants.py`.
- Blocking kinds in block mode: 5 kinds (`inverted_super_cap`,
  `protected_exception_capped`, `protected_exception_removed`,
  `breach_refund_stripped`, `redacted_span_replaced`) in
  `_BLOCKING_INVARIANT_KINDS` in
  `src/rulebook/review/redline_agent.py`. The default `warn` mode flags
  remaining invariant violations on the review manifest and dashboard
  instead of withholding edits.
- Published benchmark gates: 4 gates (`no_corruptions`,
  `batch_completion`, `favorable_untouched`,
  `cross_section_contradictions`) as defined in
  [EVALUATION.md](EVALUATION.md).
- Demo video: the v0.3.0-beta.1 recording's overlay shows "7 Blocking
  Invariants". The recorded D4 wording uses the code-verified counts
  above (8 invariant check kinds, 5 blocking kinds in block mode, 4
  published benchmark gates); no current 7-kind set was identified. The
  7 is a historical recording artifact, not a current count.
