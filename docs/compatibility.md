# Compatibility

This page states what Rulebook has actually been verified on, what is
only a documented path, and what is not supported. Anything marked
untested has no CI job and no recorded human verification pass in this
repo: do not assume it works, and include the exact versions in a bug
report (see [How a row moves up](#how-a-row-moves-up) below).

Status words used in the tables:

| Status | Meaning |
| :--- | :--- |
| CI-verified | Exercised by a GitHub Actions job on every push and pull request to `main`, against the pinned sources of truth named in the row |
| Documented path | Install or sideload steps are written in this repo, but nothing runs them automatically. A human check at deployment time is still required |
| Untested | No CI job and no recorded verification pass for that version or surface |
| Not supported | An explicit non-goal. There is no code path for it |

## Runtime versions

| Component | Version | Status | Evidence |
| :--- | :--- | :--- | :--- |
| Python | 3.12 | CI-verified | `requires-python = ">=3.12"` in `pyproject.toml`; the Python 3.12 CI leg runs the full test suite and coverage floor, the lint job runs on 3.12, and the backend Docker image is `python:3.12-slim` |
| Python | 3.13 | CI-verified | The Python 3.13 CI leg runs the same test suite and coverage floor. It is not in the Docker image (Docker stays on 3.12), and Ruff, format, and mypy run on 3.12 only |
| Python | 3.14 | CI-verified | The Python 3.14 CI leg runs the full test suite and coverage floor. It is not in the Docker image (Docker stays on 3.12), and Ruff, format, and mypy run on 3.12 only |
| Python | below 3.12 | Not supported | Blocked by `requires-python` |
| Python | 3.15 and later | Untested | No CI matrix leg exists for it yet |
| Node.js | 22 | CI-verified | The Web CI job sets `node-version: "22"`, the web Docker image is `node:22-alpine`, and `@types/node` is `^22` in `web/package.json` |
| Node.js | other versions | Untested | Only 22 is pinned in CI and Docker. The [Quickstart](quickstart.md) says "Node 22+", which is install guidance, not a verification claim |
| pnpm | 11.24.0 | CI-verified | Pinned by `version: 11.24.0` in the Web CI job, with `pnpm install --frozen-lockfile` against `web/pnpm-lock.yaml` |
| pnpm | other versions | Untested | No other pnpm version is pinned or run in CI |
| Web build (Next.js, React, TypeScript) | As locked in `web/` | CI-verified (build only) | The Web job runs `tsc --noEmit` and `pnpm build`. That proves the code typechecks and builds; rendering is covered separately by the browser smoke below |
| Docker images | Backend `python:3.12-slim`, web `node:22-alpine`, pinned by digest | CI-verified (build only) | The Docker CI job builds both images on every change and pushes nothing. Digest pinning and the non-root runtime users are covered by `tests/test_container_images.py` |

There is no browserslist config in `web/`, so nothing in this repo pins
a browser rendering matrix beyond the one Chromium smoke spec in
`web/e2e/` (WC-37): it renders the dashboard routes with the API mocked
at the network layer. Frontend unit tests for the pure logic in
`web/src/lib/` run under Vitest in the same CI job (WC-37).

## Word surfaces (taskpane)

The add-in is a Word taskpane app: the manifest in
`word-addin/manifest.xml` declares a Word Document host and loads the
`/word` page. Office.js cannot run headless easily, so no Word surface
is CI-verified. Bridge logic is covered by Python-side unit tests
(`tests/test_word_addin.py`), the Vitest unit tests for the pure
`wordBridge` helpers (WC-37), and the web typecheck and build, and a
human must open one generated `.docx` and one sanitized `.docx` in
Word before a deployment is trusted. That inspection gate is written
on the [Word add-in](word-addin.md) page.

| Surface | How it connects | Status | Notes |
| :--- | :--- | :--- | :--- |
| Word for the Web (free Microsoft account or Microsoft 365) | Sideload section 2 of `word-addin/README.md` (Home, Add-ins, More Add-ins, Upload My Add-in), over the HTTPS proxy at `https://localhost:3443` | Documented path | The first-time certificate trust step in section 1 of that runbook names Chrome (local dev or Docker bind mount `./.rulebook-word-certs/localhost.crt`). No specific Word for the Web build is recorded as tested |
| Word for Mac (desktop) | Sideload section 3 of `word-addin/README.md` (copy the manifest into the `wef` folder, restart Word) | Documented path | Mac Word Desktop uses WebKit, so `localhost.crt` must be trusted in macOS Keychain (section 1). No specific Mac Word version is recorded as tested |
| Word desktop on Windows, Microsoft 365 subscription | Sideload section 3b of `word-addin/README.md` (Insert, Add-ins, Upload My Add-in; Docker or OpenSSL proxy plus Current User Trusted Root cert trust), or tenant deployment from the Microsoft 365 admin center (section 5) | Documented path | Centralized deployment needs a Microsoft 365 tenant and an admin. Local sideloading and certificate trust steps are documented in section 3b, but specific Windows Word build numbers are untested in this repo |
| Word desktop on Windows, Office 2021 / Office 2024 (perpetual licence) | The same Upload My Add-in sideload and local cert trust steps in section 3b of `word-addin/README.md` are the only candidate path; Microsoft 365 admin-center deployment does not apply without a tenant | Untested | No record in this repo separates Office 2021 or Office 2024 from other Windows Word builds. Do not assume either version is verified |
| Word on iPad or mobile Word | No sideload path is documented in this repo | Untested | Not a documented deployment path |

## Browsers (dashboard and taskpane)

| Surface | Status | Notes |
| :--- | :--- | :--- |
| Chromium via Playwright (dashboard smoke routes) | CI-verified | The Web CI job installs Playwright Chromium and runs `web/e2e/smoke.spec.ts` against the production build with the API mocked: onboarding redirect on an empty database, synthetic sample upload with an estimate response, and playbook rule rendering (WC-37). The same job also runs the WC-38 axe accessibility spec against the five routes (audited states and limits in [Accessibility](accessibility.md)). This is the Playwright Chromium build, not a branded Google Chrome release |
| Chrome (dashboard) | Documented mention, otherwise untested | Chrome is named only in the taskpane certificate-trust step (`word-addin/README.md` section 1). No Chrome version is pinned or tested in CI |
| Edge, Firefox, Safari (dashboard) | Untested | No browser matrix exists in this repo beyond the Chromium smoke spec above |
| Taskpane inside desktop Word (embedded webview) | Untested per Word build | Follows whichever Word surface row applies above. The webview engine and version are chosen by that Word install, not by this repo |
| Mobile browsers and tablets | Untested | No mobile browser testing is recorded |

Use a current desktop browser for the dashboard and report the browser
and version with any UI bug. The Chromium smoke spec (WC-37) renders
three dashboard flows in CI, and the WC-38 axe accessibility spec
audits the five routes under WCAG 2.1 AA tags in the same job (see
[Accessibility](accessibility.md) for the audited states and limits).
Every other browser row stays untested by design rather than
by omission.

## Document formats and explicit non-goals

| Format or host | Status | Notes |
| :--- | :--- | :--- |
| `.docx` upload in the dashboard, and `.docx` review in the CLI | CI-verified | The dashboard accepts the `.docx` suffix only. Output is a `.docx` with native Track Changes (plus the sanitized `.docx`); synthetic fixtures cover this path in the test suite |
| PDF files inside CLI corpus folders | Code path present, untested | `parse_pdf` in `src/rulebook/ooxml/parser.py` extracts approximate paragraph text from executed PDFs for corpus and import flows (see `src/rulebook/corpus/scanner.py`). No automated test in this repo references that path, the dashboard rejects non-`.docx` uploads, and PDFs are never redline output |
| PDF redlining output | Not supported | Explicit non-goal: Rulebook never writes a redlined PDF |
| Legacy `.doc` input | Not supported directly | The dashboard requires the `.docx` suffix. Convert the file in Word first |
| LibreOffice as the editing host | Not supported | Explicit non-goal: there is no LibreOffice taskpane, macro, or extension path in this repo |
| Google Docs add-on or taskpane | Not supported | Explicit non-goal: there is no Google Docs integration in this repo |
| Excel, PowerPoint, or Outlook add-in hosts | Not supported | The manifest declares a Word Document host only |

## Languages

| Language | Status | Notes |
| :--- | :--- | :--- |
| English UI (`lang="en"`) | Documented path | The shipped web UI, CLI help, and API error details are English. The document declares generic `en` in `web/src/app/layout.tsx`; the copy is American English in practice. A few date and number formats inherit the viewing browser's default locale and do not localize UI copy |
| Any other UI language | Not supported | No i18n library, message catalogs, locale routing, or non-Latin font subsets exist in `web/`; fonts are tracked local Latin-subset Inter and Newsreader WOFF2 assets under `web/src/app/fonts/`. The measured hardcoded-string inventory and the later `next-intl` approach are recorded on the [Internationalization](internationalization.md) page |

## How a row moves up

A row becomes CI-verified only when CI actually runs that version: a
new Python matrix leg, a Node or pnpm pin change, or a browser spec
beyond the WC-37 Chromium smoke test. A Word row moves from documented
or untested to verified only with a recorded human pass: one generated
and one sanitized synthetic `.docx` opened in that Word surface, noted
with the surface and version. Until then the honest label stays.

When reporting a compatibility problem, include `rulebook --version`,
the Python, Node, and pnpm versions, the Word surface (and build
number if known) or the browser and version, and a synthetic
reproduction only. Never attach a real contract (see the privacy
boundary in `AGENTS.md` in the repo).

## Where to go next

- Install paths for each runtime: [Quickstart](quickstart.md)
- Sideload and tenant deployment steps: [Word add-in](word-addin.md)
- Sideload symptoms and fixes: [Troubleshooting](troubleshooting.md)
- Hosting limits behind these rows: [Deployment](deployment.md)
