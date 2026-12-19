# Try Rulebook Safely on 3 to 5 Past Deals

Before using Rulebook on a live negotiation, test it safely on **3 to 5
already-closed deals**. Rulebook drafts redlines and your team grades them,
**nothing is ever sent to a counterparty**, and your contracts stay on your own
computer or private server.

> **Not legal advice.** Rulebook prepares draft redlines and comments to save
> review time. A qualified lawyer must review every edit, comment, and Playbook
> change before anything is sent or signed.

<video controls playsinline preload="metadata" poster="../assets/pilot/video-poster.jpg" style="width:100%;border-radius:10px;border:1px solid rgba(15,23,42,0.12);">
  <source src="../assets/pilot/pilot-walkthrough.mp4" type="video/mp4">
  <source src="../assets/pilot/pilot-walkthrough.webm" type="video/webm">
</video>

*1m39s guided walkthrough (with voiceover & captions, [Caramel-2](https://cloudy.so/caramel) male voice): locking your pass/fail rules,
picking 3 to 5 past agreements, grading edits blind before checking the final
redline, reviewing safety flags, and sharing a counts-only summary with your
General Counsel. Uses synthetic Northstar / Acme / Harbor sample agreements.
Download: [MP4](assets/pilot/pilot-walkthrough.mp4) | [WebM](assets/pilot/pilot-walkthrough.webm).*

## Choose the path that fits you

| What you want to do | Time | Start here |
| :--- | :--- | :--- |
| **Ask your IT team to run it for you** (easiest for law firms) | 1 min | [Send the ready-made email to IT](#ask-your-it-team-easiest-for-law-firms) |
| **Grade 3 to 5 closed deals inside the Rulebook app** (recommended) | 30 to 45 min | [4-step visual guide below](#how-to-run-your-pilot-in-4-simple-steps) |
| **Check a finished redline right away** (zero setup) | 2 min | [Open the Word sample guide](word-addin.md#choose-the-path-that-fits-you) |

---

## Why lawyers run this test first

This is a **shadow-mode pilot** (meaning Rulebook runs quietly on past deals,
never live negotiations). It answers two simple questions every General Counsel
asks:

1. **Can we trust Rulebook's drafts?** How many edits are good enough to keep,
   and did it miss any serious risk?
2. **How much lawyer time does it save?** Roughly how many minutes would the
   draft have saved compared to starting from scratch?

Every confidential contract, party name, filename, and dollar value stays
**strictly outside this repository** on your firm's computer or private server.
Only anonymous counts leave the tool (like `D1`, `D2`, `76% accepted`, `0
critical risks missed`).

---

## What you need before starting

Gather **3 to 5 closed agreements** that match the type of contract your
Playbook covers:

| Requirement | In plain terms |
| :--- | :--- |
| **How many deals** | 3 to 5 already-closed agreements. |
| **Mix of templates** | At least one **customer-paper deal** (on their template) and at least one **our-paper deal** (on your template). |
| **Files per deal** | The draft you originally received, your final lawyer redline, and the Playbook version used at review time. |
| **Deal size privacy** | Record **word count only** (never dollar value, because deal value plus template side can identify a client). |
| **Where files live** | Keep all agreements **outside this repository** on your own machine or firm server. Never use client names in pilot labels; use codes like `D1`, `D2`, `D3`. |
| **Budget check** | Live AI runs cost roughly **$0.10 to $0.85 per agreement** depending on model (a planning estimate from prior benchmarks; confirm current provider pricing before running). Approve estimated spend with your team before generating drafts. |

---

## How to run your pilot in 4 simple steps

Open the Rulebook web app and click **Pilot** in the top navigation bar. You do
not need to run terminal commands or edit spreadsheets.

### Step 1: Set up and lock your test rules

Rulebook fills in your current AI provider, model, Playbook version, and today's
date automatically.

1. Give the test a short anonymous label such as `PILOT-1` (no client names).
2. Confirm your pass/fail bar before grading begins (starting defaults are
   **70%+ edits accepted**, **0 critical risks missed**, and **0 unresolved
   safety or formatting flags**). You may raise these bars before starting, not
   lower them afterward.
3. Click **Lock rules & continue**.

![Step 1 of 4: Lock your AI setup, Playbook version, and pass/fail targets before grading](assets/pilot/01-lock-rules.png)

> **Why lock first?** Keeping the AI model, Playbook version, and pass bars
> fixed prevents changing the goalposts after seeing the results. Changing any
> of them later starts a new pilot instead of rewriting this one.

### Step 2: Pick 3 to 5 closed deals and check Word

Click **+ Add deal** to link each reviewed contract from your **Contracts** tab
(or switch to manual counts if you reviewed solely in Microsoft Word).

1. Use anonymous codes (`D1`, `D2`, `D3`, and so on).
2. Confirm there is at least one **customer-paper deal** (counterparty draft)
   and one **our-paper deal** (your template).
3. Word count fills in automatically from the document text (if a file is
   unavailable, type the word count manually).
4. **Word open check:** Download and open **one generated `.docx` and one
   sanitized `.docx` in Microsoft Word** to confirm both open cleanly with
   normal Track Changes. Do not grade around a broken document.
5. Tick the **Word check** box and click **Continue to Step 3**.

![Step 2 of 4: Pick 3 to 5 closed deals, verify template mix, and confirm Word opens both files cleanly](assets/pilot/02-pick-deals.png)

*(Simulated rehearsal runs and incomplete reviews with failed sections are
flagged automatically and cannot count toward a real pass verdict.)*

### Step 3: Grade each deal in 2 quick passes

#### Pass A: Grade Rulebook's edits blind (before opening your final redline)

Do **not** open your final negotiated redline yet. Reading Rulebook's draft on
its own avoids hindsight bias. For each proposed edit, click one button:

| Button | What it means |
| :--- | :--- |
| **Keep as-is** (`Accept as-is`) | Correctly placed, legally sound under your Playbook, and ready to send without changes. |
| **Keep with tweak** (`Accept modified`) | Right legal direction, though you would polish the wording without changing who bears the risk. |
| **Reject** | Wrong, unnecessary, harmful, misplaced, or shifts substantive risk away from your Playbook. |

![Step 3 Pass A: Grade each proposed edit blind as Keep as-is, Keep with tweak, or Reject](assets/pilot/03-grade-blind.png)

When every edit is graded, click **Finish blind pass & open Pass B**.

#### Pass B: Compare to your final redline and double-check flags

Now open your real final lawyer redline side by side and record:

1. **Missed risks (`Missed trap`):** Changes your final redline made that
   Rulebook did not propose. Counted separately from the edit score above:
   - **Critical:** Leaves uncapped or one-way risk in place, or contradicts a
     cap or consent rule (for example: unlimited liability, asymmetric uncapped
     indemnity, inverted super-cap, or conflicting merger/assignment terms).
   - **Minor:** Everything else your final redline changed that Rulebook missed.
   *(If Rulebook held back excess edits on a very long contract due to length
   limits, the app notes that count separately so you do not mistake them for
   missed risks.)*
2. **Safety & formatting flags:** Every automatic check Rulebook raised
   (including edits withheld from the draft in block mode) appears in plain
   English. Mark each one **Real issue** (confirmed problem), **False alarm**
   (detector fired on valid text), or **Still unsure** (keeps the final gate
   open until resolved).
3. **Word formatting spot check:** In a working copy outside this repository,
   **accept all Track Changes** and read sentences across paragraph or page
   breaks (`split boundaries`). Record how many spots you checked and how many
   read awkwardly.
4. **Estimated minutes saved (self-reported):** Pick how many minutes you
   estimate the draft would have saved versus starting cold. Always label this
   number as *reported* when sharing it.

![Step 3 Pass B: Record missed risks, triage plain-English safety flags, and log minutes saved](assets/pilot/04-compare-and-flags.png)

### Step 4: Share your counts-only Scorecard

Rulebook calculates your verdict automatically across **all 8 safety and
formatting checks**:

| Gate | Required to pass | Why it matters |
| :--- | :--- | :--- |
| **Acceptance rate** | At least 70% of edits accepted as-is or with minor wording changes | Below 70%, review starts feeling like redoing instead of editing. |
| **Missed critical traps** | Zero | One missed unlimited-liability clause can outweigh hours of time saved. |
| **Unresolved invariant violations (after lawyer triage)** | Zero | Every flag must be confirmed or cleared; "unknown" does not ship. |

- **PASS:** Every locked gate met, Word check completed, all edits graded, and
  zero unresolved flags across all 8 checks.
- **NEEDS WORK:** Pilot is complete, but at least one target missed. Share the
  honest numbers; do not re-grade just to make it pass.
- **NOT YET READY:** One or more checklist items (like ungraded edits or an
  unresolved flag) still need attention.

Use the 4 one-click sharing buttons:

- **Copy summary for General Counsel:** Plain-English memo ready for email or
  Slack.
- **Print / Save as PDF:** Clean single-page printable report (menus and editing
  controls are stripped automatically).
- **Download Summary (.md):** Full readable report, including any newer safety
  check categories reviewed during your pilot.
- **Download Anonymized Scorecard (.json):** Strict counts-only file checked
  against an allowlist so no contract text, names, filenames, or dollar amounts
  can ride along.

![Step 4 of 4: Review your PASS/FAIL scorecard, key gates, and 1-click sharing options](assets/pilot/05-scorecard-export.png)

---

## Honest limits to keep in mind

- **3 to 5 deals is a confidence check, not a firm-wide statistic.** Share it as
  an early signal rather than a population estimate.
- **Minutes saved is self-reported.** Blind grading reduces hindsight bias,
  though the final redline already exists before the pilot starts.
- **Counts hide which clauses were hardest.** Keep your private worksheet on
  your own computer if you want clause-level notes for your Playbook team.
- **Results are tied to one AI model and Playbook version.** Switch models or
  edit core Playbook rules? Start a fresh pilot.

---

## Ask your IT team (easiest for law firms)

If you would rather not handle setup yourself, copy and send this note to your
firm's IT or Microsoft 365 administrator:

> **Subject:** Setting up a safe 3-to-5-deal Rulebook pilot
>
> Hi IT team,
>
> We'd like to evaluate **Rulebook** safely on 3 to 5 closed contracts before
> considering live use. Nothing is sent to counterparties, and all contracts
> stay on our private machine or server.
>
> Could you please start the Rulebook web app using the deployment guide below
> and confirm API spend limits before we run the pilot?
>
> - Lawyer pilot guide: https://getrulebook.github.io/rulebook-legal/PILOT_PROTOCOL/
> - Deployment guide: https://getrulebook.github.io/rulebook-legal/deployment/
> - Privacy & security overview: https://getrulebook.github.io/rulebook-legal/PRIVACY_AND_SECURITY/
>
> Once it's running, we can handle the grading directly inside the **Pilot** tab
> and export a counts-only summary.
>
> Thanks!

---

## For IT & open-source contributors (optional CLI)

<details>
<summary>Show command-line scorecard validator & schema details</summary>

The web app exports the exact strict allowlist format validated by
[`scripts/pilot_scorecard.py`](https://github.com/getrulebook/rulebook-legal/blob/main/scripts/pilot_scorecard.py).
Unknown keys are rejected automatically so contract text, party names, or
filenames cannot be added by accident.

Key fields in the counts-only JSON:

- `schema_version`, `pilot_code`, `recorded_on`, `thresholds_recorded_on`
- `provider`, `model`, `playbook_version`, `thresholds`
- `deals[]`: `deal_code`, `paper_type` (`customer_paper` or `our_paper`),
  `word_count`, `edit_count`, `dispositions`, `missed_traps`,
  `invariant_violations` (v1 tracks `inverted_super_cap`,
  `assignment_merger_contradiction`, `suspension_days_mismatch`, and
  `split_boundary_orphan`, reporting false-alarm rate per kind),
  `readability_spot_checks`, `minutes_saved_reported`, `model_cost_usd`

The web UI also gates verdicts across the 4 newer safety check kinds
(`protected_exception_removed`, `protected_exception_capped`,
`breach_refund_stripped`, `redacted_span_replaced`) and prints a prominent note
in the Markdown summary whenever any of those are raised so readers know the
legacy v1 JSON omits them.

Test the CLI locally at `$0` with the tracked synthetic example:

```bash
uv run python scripts/pilot_scorecard.py validate examples/pilot-scorecard.synthetic.json
uv run python scripts/pilot_scorecard.py render examples/pilot-scorecard.synthetic.json
```

If contributing an anonymized scorecard to the repository, keep all source
contracts and filled worksheets outside the repository and validate the final
JSON with `scripts/pilot_scorecard.py validate` rather than eyeballing it.

</details>

---

## Related pages

- [Use Rulebook in Microsoft Word](word-addin.md): visual setup and walkthrough
  video for reviewing contracts right inside Word.
- [Privacy and security threat model](PRIVACY_AND_SECURITY.md): what stays on
  your computer and how to delete files cleanly.
- [Providers and privacy](providers-and-privacy.md): zero-data-retention options
  and AI provider destinations.
- [HTTP API](api.md): reference for the `/api/pilot` endpoints backing the
  guided Pilot tab.
- [Troubleshooting](troubleshooting.md): spend checks and common fixes.
