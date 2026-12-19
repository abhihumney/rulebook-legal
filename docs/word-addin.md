# Microsoft Word add-in

Rulebook ships a Word taskpane (the `/word` page) plus an Office.js
bridge. Development uses the checked-in localhost manifest; a hosted
deployment renders a production manifest from a template. The full
runbook, including Microsoft 365 admin deployment and the AppSource
checklist, lives in
[`word-addin/README.md`](https://github.com/abhihumney/rulebook-legal/blob/main/word-addin/README.md)
in the repo; this page is the short map.

## Development manifest (localhost)

`word-addin/manifest.xml` points at `https://localhost:3443` and stays
the dev path. Start the three local services, then sideload it:

```bash
# Terminal 1: backend
uv run rulebook serve --playbook runs/playbook.yaml --db runs/rulebook.db
# Terminal 2: web UI
cd web && pnpm install && pnpm dev
# Terminal 3: HTTPS proxy for the taskpane (port 3443 to 3000)
cd web && pnpm run word:https
```

> **Docker and desktop certificate trust.** With Docker Compose,
> `word-proxy` bind-mounts `./.rulebook-word-certs` so you can find
> `localhost.crt` right in the repo folder (gitignored; on Linux run
> `mkdir -p .rulebook-word-certs` before the first `up`). Mac Word
> Desktop uses WebKit, not Chrome, so you must trust `localhost.crt` in
> macOS Keychain Access (**Always Trust** under SSL). On Windows Word
> Desktop, import `localhost.crt` into **Current User -> Trusted Root
> Certification Authorities** (see section 3b of the repo runbook).

Sideloading steps for Word for the Web (free Microsoft account), Mac
desktop Word, and Windows desktop Word are in sections 2, 3, and 3b of
the repo runbook. If the pane will not load, work through
[Troubleshooting](troubleshooting.md#word-add-in-sideload-failures).

## Production manifest

A production deployment must not ship the localhost manifest. Generate
one deployment artifact per origin with the WC-31 script:

```bash
uv run python scripts/build_word_manifest.py \
  --origin https://rulebook.example.com
```

The generator renders `word-addin/manifest.production.xml.template`
with `{{RULEBOOK_ORIGIN}}`, `{{RULEBOOK_SUPPORT_URL}}`, and
`{{RULEBOOK_VERSION}}` placeholders, derives the four-part Office
version from `pyproject.toml`, and rejects `http://`, localhost, and
`.local` origins and any origin with a path, query, fragment, or
credentials. The output (default
`word-addin/manifest.production.xml`) is gitignored: host it at a stable
HTTPS URL or upload it to the tenant admin center. The add-in GUID is
deliberately unchanged, so a production tenant updates the same add-in
instead of installing a second one.

Preconditions for a hosted taskpane:

- The origin must serve `/word` and `/word-icons/` over a publicly
  trusted HTTPS certificate.
- Browser CORS for the hosted origin goes through
  `RULEBOOK_WEB_ORIGINS` (see `.env.example`).
- With `RULEBOOK_API_KEY` set on both the API and the web server
  (Compose passes the same server-side value to both, WC-53), the
  web server injects the shared key upstream for taskpane requests,
  so the taskpane works behind the key without the browser holding
  it. Still do not expose the API to be reachable from Word on the
  public internet without an authenticated proxy, and complete the
  human Word inspection at deployment time.

## Tenant deployment (admins)

Section 5 of the repo runbook walks through the Microsoft 365 admin
center flow: **Settings, Integrated apps, Deploy Add-in**, upload the
manifest file or its hosted URL, and assign it to Everyone, specific
users or groups, or administrators only. For a pilot, assign a group
first and widen after the rollout works; Microsoft notes that new
add-ins can take 24 to 72 hours to appear in the ribbon.

## AppSource / Microsoft Marketplace

Section 6 of the repo runbook is the tracked checklist: Partner Center
enrollment, a real support URL, store listing assets, and Microsoft's
publish and certification requirements. Those are maintainer account
actions. No submission is made by this repo, and no real domain is
claimed in the checked-in files.

## What the taskpane does

- Two-Bucket Queue: **Needs Lawyer Decision** versus **Standard
  Playbook Cleanup**, with single-click Table Cards for schedule cells.
- Inline **Edit and Apply** with sticky **Apply All**, and **Ready for
  Customer** to strip internal notes before sending.
- Moment 1: after inline wording changes or **Ready for Customer**, a
  non-blocking prompt asks whether to capture the edits for Playbook
  learning.
- Moment 2: **Learn from Final Doc** diffs a signed agreement against
  an earlier baseline review.

Office.js cannot run headless easily, so bridge logic is covered by
unit-level tests from the Python side (`tests/test_word_addin.py`) and
the web typecheck and build in CI. A human Word inspection (one
generated `.docx` and one sanitized `.docx`) remains required at actual
deployment time under the Word UX gate in `AGENTS.md`. Which Word
surfaces, browsers, and runtime versions are verified, documented, or
untested is listed on [Compatibility](compatibility.md).
