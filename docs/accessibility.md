# Accessibility

## Target statement

The Rulebook web dashboard targets **WCAG 2.1 level AA** for the routes
and states listed below. This statement records measured automated
results, not a blanket conformance claim for every screen state.

On 2026-12-11 the five web routes were audited in CI with
[axe-core](https://github.com/dequelabs/axe-core) through
`@axe-core/playwright` (the lockfile resolves axe-core 4.14.1),
configured with the `wcag2a` and `wcag2aa` tags. The spec is
`web/e2e/accessibility.spec.ts`; it runs in the CI Web job as part of
`pnpm run test:e2e` against the production build with every API call
mocked at the browser network layer, so it costs $0 and makes no LLM
calls. After the fixes below, the audited states report zero axe
violations under those tags.

## What was audited

| Route | State audited |
| :--- | :--- |
| `/` (Contracts) | Completed review detail with one synthetic redline at each risk level (critical, high, medium, low) and its risk badges |
| `/` (Contracts) | New review form, including a keyboard-focus check that the native file picker is reachable and focused without drag and drop |
| `/onboarding` | Step 1 (company profile) and step 2 (historical agreements, reached through the stepper), plus an assertion that the hidden steps stay hidden, and a visible-focus check on the file picker label |
| `/playbook` | Clause policies tab with one synthetic rule rendered, including its walk-away red-line remove button |
| `/prs` (Updates) | A pending suggested update card |
| `/word` | The outside-Word browser setup state only. Office.js cannot run headless, so the in-Word taskpane states are not covered by this automated audit; the human Word inspection gate still applies (see [Compatibility](compatibility.md)) |

## Findings fixed in the 2026-12-11 pass

- **Text contrast (`--ink-muted`).** The muted text token `#78716c`
  measured 4.29 to 4.4 to 1 against the light surfaces it sits on
  (`#f7f5f0`, `#eff6ff`, `#f4f2ec`), below the WCAG AA 4.5 to 1 minimum
  for normal text. The token is now `#69645e`, which measures at least
  5.2 to 1 against those surfaces. This affected hints, muted
  paragraphs, note labels, and step text across all five routes. The
  risk badges themselves (critical, high, medium, low) already passed
  and carry their meaning in text, not color alone.
- **Hidden onboarding steps were visible.** Steps 2 and 3 combined the
  `hidden` attribute with the `.form-stack` display utility, and the
  author `display: flex` won over the browser's hidden default, so
  hidden steps rendered and were exposed to assistive technology. A
  global `[hidden] { display: none !important; }` rule now wins.
- **Invisible keyboard focus on the onboarding file picker.** The
  visually hidden file input is focusable, but its focus outline was
  clipped away. The visible button label now receives the same
  `2.5px` accent outline when the input takes keyboard focus, guarded
  by a Playwright test.
- **Word taskpane had no heading.** The `/word` brand header is now an
  `h1` with unchanged styling, so the pane opens with a level-one
  heading.

Checks that already passed and were verified rather than changed:
the global `:focus-visible` outline (2.5px accent) applies to
buttons, links, tabs, and form controls; the one icon-only button
(the playbook red-line remove `×`) carries an `aria-label`; and both
drag-and-drop upload areas pair the dropzone with a native, labeled
file input that works by keyboard alone (`/` and `/onboarding`).

## Known limits of this audit

Automated axe checks cover semantics, names, labels, and contrast for
the rendered states above. They do not cover:

- Closed modal dialogs (the spend confirmation, playbook add/edit and
  delete dialogs, and the updates adjust, dismiss, and force dialogs).
  Their form controls carry labels in code, but no axe run audits them
  open.
- Hidden tab panels and later wizard states (the dashboard untouched
  and teach tabs, the playbook templates tab, and onboarding step 3
  with a mined result).
- In-Word taskpane states, add-in webviews, and any live-data state
  beyond the synthetic mocks (see [Compatibility](compatibility.md)).
- Screen reader behavior. No NVDA, VoiceOver, or JAWS pass is recorded
  in this repo, so do not read this page as a full WCAG conformance
  claim.
- Arrow-key tab navigation. Dashboard and playbook tabs are native
  buttons, so they are operable with Tab and Enter or Space, but the
  roving-tabindex arrow-key pattern is not implemented.

## Run it locally

```bash
cd web
pnpm install --frozen-lockfile
pnpm build
pnpm exec playwright test e2e/accessibility.spec.ts
```

To run the whole browser suite (smoke plus accessibility):

```bash
pnpm run test:e2e
```

## Report an accessibility problem

Open an issue with the route, the browser and version, the assistive
technology you used if any, and the steps to reach the problem. Use
synthetic documents only; never attach a real contract. See the
privacy boundary in `AGENTS.md` in the repository.
