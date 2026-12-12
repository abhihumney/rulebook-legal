# Localization readiness

## Status: en-US only

Rulebook's web UI is English (United States) only. There is no translation
layer, no locale routing, and no user-facing language setting. This page
records a measured inventory of the hardcoded strings so a future
localization decision starts from facts. Localization is not a current
product goal, and nothing on this page implements it.

The inventory is a snapshot taken on 2026-12-12. The count is reproducible
with the guard in `tests/test_localization.py`, which reads the same
surfaces from source.

## What exists today

- `web/src/app/layout.tsx` sets `<html lang="en">`, and the page title and
  description are English strings.
- No locale-prefixed routes, language cookie, locale context, message
  catalogs, or translation files exist under `web/`.
- No i18n library is a dependency in `web/package.json`.
- Dates in `web/src/lib/format.ts` use `toLocaleDateString(undefined, ...)`,
  so the browser locale can change how a date is formatted, but the
  surrounding copy is still English. Currency-like amounts use
  `toLocaleString()` grouping with USD wording, not a locale-aware currency
  formatter.
- API status and error messages are English strings returned by the server
  and rendered directly by the web UI.
- Contract clause text, proposed redlines, and generated legal output are
  never translated. They stay in the language of the source document.

## Inventory

The counts below are distinct user-visible hardcoded strings in `web/src`.
They include JSX text, user-facing attributes such as `aria-label`,
`placeholder`, `title`, and `alt`, prose string literals, object labels, and
the static prose of dynamic status messages. They exclude CSS classes,
inline style values, URLs, identifiers, enum keys, and code-only strings.
The count is per surface and de-duplicated within that surface.

| Surface | Main source files | Hardcoded strings |
| :--- | :--- | ---: |
| Dashboard (contract review) | `web/src/app/page.tsx` | 55 |
| Onboarding | `web/src/app/onboarding/page.tsx` | 89 |
| Playbook | `web/src/app/playbook/page.tsx` | 51 |
| Playbook PRs (Updates) | `web/src/app/prs/page.tsx` | 58 |
| Word taskpane | `web/src/app/word/page.tsx`, `web/src/components/word/WordWorkbenchNode.tsx`, `web/src/components/word/useWordTaskpane.ts` | 81 |
| Shared shell and page metadata | `web/src/components/AppShell.tsx`, `web/src/app/layout.tsx` | 9 |
| Library labels and messages | `web/src/lib/format.ts`, `web/src/lib/wordWorkbench.ts` | 54 |
| **Total** | | **397** |

The largest concentrations are onboarding (step labels, field labels,
validation text, and tier descriptions) and the Word taskpane (review setup,
workbench actions, edit controls, and status text). The shared shell is
small: brand, navigation, budget banner, and page metadata. Library labels
are mostly the humanized clause topics and risk or change-type names, which
are reused across surfaces rather than counted again in each page.

## Approach if localization becomes a goal

This is a placeholder decision, not an implementation. If localization
becomes a product goal, the lightweight first choice is
[`next-intl`](https://next-intl.dev/), because it supports the Next.js App
Router on both the server and the client without a separate runtime:

- Keep message catalogs per locale, for example `web/src/messages/en-US.json`,
  with typed keys so a missing string fails the build.
- Add an explicit locale route segment or a locale cookie, and wrap the
  app in `NextIntlClientProvider`.
- Extract surface by surface, starting with the shared shell, dashboard,
  onboarding, playbook, updates, and Word taskpane, using the counts above
  to scope each step.
- Replace `toLocaleDateString(undefined, ...)` and ad hoc number formatting
  with explicit `Intl.DateTimeFormat` and `Intl.NumberFormat` calls that
  take the active locale.
- Keep server and API messages as stable error codes where practical, and
  translate their user-facing presentation in the web layer.
- Never translate contract text, clause wording, redline output, or other
  document content. Those follow the document language, not the UI locale.
- Treat translation ownership, review of legal terminology, and right-to-left
  layout as separate follow-up work before adding the dependency.

A client-only alternative such as `react-i18next` would also work, but
`next-intl` is the first pick because locale-aware server rendering and the
App Router are already the architecture. Choosing and wiring it stays out of
scope for this assessment.

## Out of scope

No translation files, no i18n library dependency, no string extraction
refactor, and no locale routing are part of this change. This page only
records the current state and the measured inventory.
