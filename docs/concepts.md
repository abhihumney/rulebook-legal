# Concepts

Four ideas carry the whole system: mining history into a Living
Playbook, reviewing against that Playbook with a contract graph, closing
the loop from lawyer edits as Playbook PRs, and sanitizing before a
document leaves the building.

## Living Playbook

A Living Playbook is a versioned YAML file (`playbook.yaml`) holding one
`PlaybookRule` per clause topic: the preferred position, standard
language, acceptable fallback bands, walk-away red lines, surgical
exemplars from past deals, and precedent references. See
[Playbook schema](playbook-schema.md) for the fields.

Rules carry a `lock_state`:

| State | Meaning |
| :--- | :--- |
| `draft` | Proposed, not yet trusted for reviews |
| `approved` | In force for reviews |
| `locked` | House policy. Auto-accept never rewrites it, and approvals are guarded |

A Playbook also carries a `CompanyProfile`: legal notice email, governing
law, venues, liability and super caps, insurance limits, payment terms,
and SLA commitments. Profile values are injected into review prompts so
caps and dates in a draft are checked against your actual numbers.

## Trajectory mining

`rulebook inspect-corpus` scans a folder of historical deals and groups
files into `DealTriplet`s by role (`customer_paper`, `our_paper`,
`template`) and chronology: *Initial, Redline Rounds, Final*.
`rulebook mine` diffs each trajectory (what was pushed back, conceded,
silently accepted, or only commented on) and writes a Living Playbook
plus a SQLite precedent index. Mining from a real corpus is a live LLM
run; prevent surprises with the estimate-first rule in
[Troubleshooting](troubleshooting.md#cost-overruns).

With zero past deals, `rulebook init-saas` seeds a parameterized
20-clause SaaS playbook at `$0`. With one house template,
`rulebook template init-playbook` bootstraps a Day-1 draft Playbook from
the template's clauses.

## Review: graph first, then surgical edits

`rulebook review` (and the dashboard upload flow) runs a topic-batched
pipeline:

1. **Parse** the `.docx` into paragraphs (including table cells) with
   tracked changes and comments preserved.
2. **Build the Contract Dependency Graph:** party roles (which strings
   mean "us" versus the counterparty), defined terms, and
   cross-references between sections, including override relationships.
3. **Route and review by clause topic:** each paragraph is matched to
   Playbook rules (keyword routing first, optional semantic triage for
   unmatched substantive clauses), then batched to the LLM with the
   graph context.
4. **Guardrails and QA:** a minimal-diff guardrail tightens overly broad
   rewrites, cross-section checks look for contradictions an edit may
   have introduced in another section (for example an M&A assignment
   clause contradicting a no-Merger clause, or a super-cap below the
   general cap), and a final readability QA reads accepted edits in
   context.
5. **Write** surgical native Track Changes (`<w:ins>` / `<w:del>`) with
   one plain-English comment per edit (`Why:` and `Past deals:` notes),
   plus a JSON manifest of every edit.

Remaining invariant violations after QA are not hidden: by default
(`RULEBOOK_INVARIANT_POLICY=warn`), violations across all 8 deterministic
invariant check kinds are carried on the manifest and the review API as
structured `invariant_violation_count` / `invariant_violations` fields and
shown as an alert banner in the dashboard. Word comment warnings are kept as
well. Opt-in hard-block mode (`RULEBOOK_INVARIANT_POLICY=block`, shipped in
WC-52) drops edits participating in the 5 highest-severity kinds and records
them as `dropped_edits` instead of shipping them, while the other 3 kinds stay
warn-only in both modes.

Your paper versus their paper matters: `paper_type` (`auto`,
`customer_paper`, `our_paper`) decides whether counterparty markup is
treated as attacks to answer or as their edits to preserve, and template
fingerprinting can detect silent changes to your own template even when
Track Changes are off.

## Sanitizer

Generated files contain internal reasoning in comments. Never send one
directly. `rulebook sanitize` (or **Ready for Customer** in Word) strips
`[INTERNAL]` notes and the internal divider from comments and
re-attributes AI edits. Still inspect the sanitized file before sending:
the Word UX gate in `AGENTS.md` requires a human look at one generated
and one sanitized `.docx` in Microsoft Word for release milestones.

## Closing the loop: Playbook PRs

When a lawyer edits an AI draft, Rulebook diffs *AI_v1* against
*Lawyer_v2* (or, in Word, captures inline edits against the baseline
review) and proposes Playbook changes as PRs:

- `rulebook feedback` on the CLI, **Capture for Playbook** in the Word
  taskpane, or **Learn from Final Doc** for signed agreements.
- Near-identical edits across deals are clustered (semantic similarity
  with stopword stripping, currency and duration bucketing, and theme
  matching) into `Seen Nx` proposals on `/prs`.
- A pattern confirmed across 3 or more distinct deals auto-applies to
  `playbook.yaml`, except `locked` rules. Every auto-accept and approval
  captures revert metadata, so **Undo** surgically reverts just that
  change.

That loop is the product: reviews get cheaper and more house-specific
with every closed deal, and every change stays human-reviewable in
plain English.
