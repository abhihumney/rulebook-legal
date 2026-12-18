# Internationalization and language status

Rulebook ships an English-only web UI today. This page records what was
measured on 2026-12-12 (WC-48, assess only), what the current language
status is, and the lightweight approach that would be picked later if
localization becomes a goal. No i18n library, message catalog, or string
extraction refactor is implemented by this assessment.

## Current status: English only

| Fact | Evidence in this repo |
| :--- | :--- |
| Declared document language is generic English, not a pinned locale | `web/src/app/layout.tsx` renders `<html lang="en">` |
| Copy is American English in practice | UI strings, docs, and error details are written in English (for example US dollar deal values and US date idioms in `web/src/lib/format.ts`) |
| No i18n dependency | `web/package.json` depends only on `next`, `react`, and `react-dom` at runtime; no `next-intl`, `i18next`, `react-i18next`, or `next-i18next` entry exists |
| No message catalogs or locale routing | There is no `web/messages/` directory, no locale segment in `web/src/app/`, and no locale detection or negotiation code in `web/src` |
| Fonts cover Latin scripts only | `web/src/app/layout.tsx` loads tracked local Latin-subset WOFF2 files for Inter and Newsreader from `web/src/app/fonts/` with `next/font/local` (no remote font fetch at build time; provenance and SIL OFL 1.1 licenses are recorded beside the assets), so a non-Latin script would need new font assets as part of any localization project |
| Dates and numbers mostly follow the browser, not a chosen locale | A few call sites use `toLocaleString()`, `toLocaleDateString(undefined, ...)` (`formatShortDate` in `web/src/lib/format.ts`), or `localeCompare(...)`. These inherit the viewing browser's default locale; they do not localize UI copy and no locale is selected by Rulebook code |

Treat every other language as not supported for the UI until a future
localization change lands and is verified. That includes the docs site,
the CLI help text, and API error details, which are also English today.
Contract text, Playbook content, and LLM-generated comments are data,
not UI chrome: their language follows the source documents and the
configured model, and they were not counted as UI strings below.

## Inventory (2026-12-12)

Scope: every non-test `.ts` and `.tsx` file under `web/src` (19 files,
9,667 lines at the 2026-12-12 baseline). Test files (`*.test.ts`,
`web/e2e/`) are excluded because they are not shipped UI. The table below
is a dated baseline snapshot rather than a per-commit exact count;
`tests/test_i18n_readiness.py` guards surface coverage and the
English-only boundary.

The three count columns are a sizing probe, not a translation catalog:

- **JSX text runs**: text between `>` and `<` in `.tsx` files that
  contains a letter (headings, button labels, body copy). Code-like
  fragments are filtered out.
- **Multi-word copy literals**: quoted or backtick string literals that
  contain at least one space and a word of three or more letters, after
  stripping `${...}` interpolations. Class-name and style literals made
  only of lowercase hyphenated or numeric tokens (for example
  `btn btn-primary` or `0 0 0.35rem`) are excluded, as are import paths.
  This column captures handler messages, error banners, label maps, and
  template literals.
- **Accessible-name attributes**: `aria-label`, `title`, `placeholder`,
  and `alt` attributes with a quoted value. Multi-word values in this
  column are also counted in the literals column, so the columns must
  not be summed into a single catalog total. Single-word labels and
  dynamically concatenated strings are only partially captured, which
  is why the columns are a lower-bound sizing guide for extraction
  effort rather than an exact string list.

| Surface | Files | Lines | JSX text runs | Multi-word copy literals | Accessible-name attributes |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Dashboard (`web/src/app/page.tsx`) | 1 | 1,078 | 48 | 50 | 8 |
| Onboarding (`web/src/app/onboarding/page.tsx`) | 1 | 1,310 | 54 | 58 | 5 |
| Playbook (`web/src/app/playbook/page.tsx`) | 1 | 944 | 38 | 36 | 8 |
| Updates (`web/src/app/prs/page.tsx`) | 1 | 1,098 | 40 | 52 | 3 |
| Word taskpane (`web/src/app/word/`, `web/src/components/word/`, `web/src/lib/wordBridge.ts`, `wordDiff.ts`, `wordWorkbench.ts`) | 7 | 3,947 | 51 | 94 | 14 |
| Shared shell and lib (`web/src/app/layout.tsx`, `web/src/components/AppShell.tsx`, `web/src/components/DroppedEditsWarning.tsx`, `web/src/lib/api.ts`, `apiProxy.ts`, `format.ts`, `types.ts`) | 7 | 1,260 | 16 | 52 | 1 |
| API proxy route (`web/src/app/api/[...path]/route.ts`, server-side, no UI copy) | 1 | 30 | 0 | 0 | 0 |
| Total | 19 | 9,667 | 247 | 342 | 39 |

Where copy concentrates:

- `web/src/lib/format.ts` holds 44 of the 53 shared-shell-and-lib copy
  literals, mostly the `TOPIC_LABELS`, `CHANGE_TYPE_LABELS`, and
  `RISK_LABELS` maps behind the `humanizeTopic`, `humanizeChangeType`,
  and `humanizeRiskLevel` helpers. That is already centralized label
  data, so it would be the first extraction candidate if localization
  ever starts.
- Each page route carries its own JSX text plus handler messages (error
  banners, confirmations, progress lines), so extraction touches every
  surface rather than one shared strings file.
- The Word taskpane spreads copy across the page, the
  `WordWorkbenchNode` component, the `useWordTaskpane` hook, and the
  `wordBridge` helpers, and has the most accessible-name attributes
  (14, mostly icon-button labels in the taskpane).

## If localization becomes a goal

Do not build this speculatively. The trigger to revisit this page is a
real requirement, such as a pilot firm that needs a non-English UI, plus
a maintainer decision recorded in the project plan. If that trigger
fires, the lightweight approach named for this stack is `next-intl`
later, applied in slices:

1. Start with the already-centralized labels in `web/src/lib/format.ts`
   and the shared shell navigation in `web/src/components/AppShell.tsx`
   as the pilot slice, behind message catalogs with English (`en`) as
   the source catalog.
2. Decide the locale strategy (URL segment, cookie, or deployment
   setting) and set `<html lang>` from the active locale instead of the
   hardcoded `en` in `web/src/app/layout.tsx`.
3. Replace browser-default date, number, and sorting formatting with
   `Intl` calls that use the chosen locale explicitly.
4. Replace or extend the tracked Latin-subset font assets in
   `web/src/app/fonts/` if the target language needs glyphs beyond Latin,
   updating the license and provenance record in that directory.
5. Extract page and taskpane copy surface by surface (dashboard first,
   then onboarding, playbook, updates, Word taskpane), re-running the
   inventory probe after each slice so the counts above shrink
   measurably.
6. Verify each added locale with the existing gates: Vitest unit tests,
   the Playwright browser smoke, and the axe accessibility spec
   (WC-37/WC-38), plus a human pass for any Word taskpane surface.

Until step 1 happens, English-only status stands, and this page is the
record of what a future localization project would start from.
