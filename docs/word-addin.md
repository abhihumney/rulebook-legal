# Use Rulebook in Microsoft Word

Review incoming contracts right inside Microsoft Word, with real Track Changes
you can accept, rewrite, or reject. Every decision stays with you, and your
agreements stay on your computer or your firm's private server.

> **Not legal advice.** Rulebook prepares draft redlines and comments to save
> review time. A qualified lawyer must review every edit, comment, and Playbook
> change before anything is sent or signed.

<video controls playsinline preload="metadata" poster="../assets/word-addin/video-poster.jpg" style="width:100%;border-radius:10px;border:1px solid rgba(15,23,42,0.12);">
  <source src="https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/word-addin-walkthrough.mp4" type="video/mp4">
  <source src="https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/word-addin-walkthrough.webm" type="video/webm">
</video>

*1m33s guided walkthrough (with voiceover & captions, [Caramel-2](https://cloudy.so/caramel) male voice): adding Rulebook to Word for the Web in 4 clicks, jumping to risky clauses, editing wording inline, applying native Track Changes, and saving edits to your Playbook. Uses the synthetic Northstar Retail Corp. sample agreement. Download: [MP4](https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/word-addin-walkthrough.mp4) | [WebM](https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/word-addin-walkthrough.webm).*

## Choose the path that fits you

| What you want to do | Time | Start here |
| :--- | :--- | :--- |
| **Just see a finished redline in Word** (no setup) | 2 min | Download the sample files below |
| **Ask your firm's IT team to turn it on** (easiest for law firms) | 1 min | [Send the ready-made email to IT](#ask-your-it-team-easiest-for-law-firms) |
| **Try it yourself in Word for the Web** (free Microsoft account works) | 10 min | [4-click visual setup below](#set-up-word-for-the-web-in-4-clicks) |
| **Use Word Desktop on Mac or Windows** | 10 min | [Mac Word](#mac-word-desktop) or [Windows Word](#windows-word-desktop) |

**Just want to inspect a redline right now?** Download this synthetic sample
agreement and open it in Word (zero setup, zero risk):

- [Original sample MSA (.docx)](https://github.com/getrulebook/rulebook-legal/raw/main/website/public/samples/Northstar_SaaS_MSA_Original.docx)
- [Redlined by Rulebook (.docx)](https://github.com/getrulebook/rulebook-legal/raw/main/website/public/samples/Northstar_SaaS_MSA_Redlined.docx) (12 native Track Changes edits + comments)
- [Customer-ready copy (.docx)](https://github.com/getrulebook/rulebook-legal/raw/main/website/public/samples/Northstar_SaaS_MSA_Customer_Ready.docx) (internal notes stripped)

---

## Before you start (two quick things to know)

1. **Rulebook runs privately in the background.** Because your contracts are
   confidential, Word connects to Rulebook on your own computer (or your firm's
   private server) rather than a public vendor cloud. Rulebook must be running
   before the Word side panel can open. If you have not started Rulebook yet,
   ask a technical colleague to run `docker compose up --build` from the
   [Quickstart](quickstart.md#option-a-docker-recommended-for-the-dashboard)
   guide (the easiest one-command option).
2. **You only need one tiny file: `manifest.xml`.** Think of `manifest.xml` as
   a business card that tells Microsoft Word where to find your Rulebook side
   panel. You do not need to open, read, or edit it. If you downloaded or
   cloned Rulebook, it is inside the `word-addin` folder (`word-addin/manifest.xml`).
   If you are using a firm-hosted server, your IT team will give you the firm's
   version of this file instead.

> **First-time browser security notice (personal setup only).** The first time
> you use Rulebook on your own computer, open
> `https://localhost:3443/word` in Chrome. If Chrome shows *"Your connection is
> not private"*, that is normal for a private local app: click **Advanced**,
> then **Proceed to localhost (unsafe)**. Do not expect this screen on a
> firm-hosted IT deployment.

---

## Set up Word for the Web in 4 clicks

A **free Microsoft account** works. You do not need a paid Microsoft 365
subscription to try Rulebook in your browser.

### Step 1: Open a document and click Add-ins

Go to [word.cloud.microsoft](https://word.cloud.microsoft/), open any `.docx`
contract (or upload the synthetic Northstar sample above), and click
**Add-ins** on the **Home** tab.

![Step 1 of 4: Click Add-ins on the Word Home tab](assets/word-addin/01-click-addins.png)

### Step 2: Click More Add-ins

A small panel opens under the ribbon. Click **More Add-ins** at the bottom of
that menu.

![Step 2 of 4: Click More Add-ins at the bottom of the dropdown](assets/word-addin/02-more-addins.png)

### Step 3: Go to MY ADD-INS and choose Upload My Add-in

1. Click **MY ADD-INS** near the top left of the popup window.
2. **Ignore the yellow bar** if you see *"Your administrator has not installed
   Web Add-ins for your organization."* That message is normal on personal and
   unmanaged accounts and does not block you.
3. Click **Manage My Add-ins** near the top right, then click
   **Upload My Add-in**.

![Step 3 of 4: Click MY ADD-INS, ignore the yellow banner, click Manage My Add-ins, then Upload My Add-in](assets/word-addin/03-manage-my-addins.png)

> **Don't see "Upload My Add-in"?** Some firm-managed Microsoft 365 work
> accounts disable personal uploads for security. That is completely normal:
> send your IT team the [copy-paste email below](#ask-your-it-team-easiest-for-law-firms),
> or test with a free personal Microsoft account.

### Step 4: Upload `manifest.xml`

Click **Browse...**, select `manifest.xml` from your `word-addin` folder (you
do not need to edit it), and click **Upload**. Microsoft Word labels this popup
*"for developers to test their add-ins"*; that is just Microsoft's standard
wording for custom add-ins not yet pulled from the public Store.

![Step 4 of 4: Choose word-addin/manifest.xml and click Upload](assets/word-addin/04-upload-manifest.png)

### You are ready!

Rulebook's **Open Rulebook** button now sits right on your **Home** tab. Click
it to open the Rulebook side panel next to your contract.

![Open Rulebook button on the Microsoft Word Home tab](assets/word-addin/05-open-rulebook.png)

---

## How to review a contract inside Word

Once the side panel opens, the workflow is the same for every deal.

### 1. Pick the deal size and check the estimate

Rulebook automatically reads the contract you have open.

1. **Deal Value:** Pick the size of the deal (`<$100k`, `$100k+`, `$250k+`, or
   **Custom**) so Rulebook only unlocks fallback positions approved for that
   tier.
2. **Review mode:**
   - **Review & Suggest Redlines** (recommended for first use): inspect every
     change in the side panel, tweak wording, or apply all at once.
   - **Review & Auto-Redline Document**: automatically insert surgical Track
     Changes directly into the document while you watch.
3. **Time and cost estimate:** Before you spend a penny, Rulebook shows roughly
   how many clauses it found, how long the review should take, and the
   estimated AI model cost.
4. Click **Start Review** (or open **Advanced Options & Past Reviews** to load
   a completed review at `$0`).

![Rulebook side panel showing deal size, review mode, time and cost estimate, and Start Review](assets/word-addin/06-start-review.png)

### 2. Jump to risky clauses, edit wording, or apply Track Changes

Rulebook sorts proposed changes into two clear lists so you spend your time on
judgment calls, not formatting:

- **Needs Lawyer Decision:** Critical and high-risk commercial pushbacks (such
  as liability caps, indemnities, IP ownership, and termination rights).
- **Standard Playbook Cleanup:** Routine terms and grouped **Table Cards** for
  schedule cells (like uptime SLAs and insurance limits).

On every card, you see:

- **Why:** Private internal reasoning and fallback limits from your Playbook.
- **To counterparty:** Draft external comment explaining the requested change.
- **Locate:** Jumps Word straight to that exact clause and highlights it.
- **Edit:** Lets you rewrite the proposed clause or comment inline before
  applying it to the document.
- **Apply** (or **Apply All** / **Apply Decisions** / **Apply All Standard**):
  Inserts real Microsoft Word Track Changes.
- **Dismiss:** Skips a suggestion you do not want.

![Clicking Locate highlights Section 8.1 in Word while showing Edit and Apply buttons](assets/word-addin/07-locate-edit-apply.png)

### 3. Review native Track Changes and strip internal notes

Every applied edit is a standard Microsoft Word Track Change, so you can
**Accept** or **Reject** clauses just like a colleague's redline.

- **Internal notes stay private by default.** Under **Advanced Options & Past
  Reviews**, *"Include `[INTERNAL]` playbook notes in Word comments"* is off by
  default, so only counterparty-safe comments go into Word.
- **Ready for Customer:** Click this button before sending the file out. If you
  turned on internal playbook notes while drafting, **Ready for Customer**
  strips every `[INTERNAL]` note in one click. You can also download a **Clean
  .docx** copy straight from the toolbar.

![All 12 native Track Changes applied across body clauses and Exhibit A, with Capture for Playbook confirmation](assets/word-addin/08-track-changes-and-learn.png)

### 4. Teach Rulebook your firm's style (optional)

Rulebook learns quietly from the edits you already make:

- **Capture for Playbook** (appears automatically when you customize wording
  or finish preparing for the customer): queues your wording adjustment as a
  suggested update.
- **Learn from Final Doc:** After a deal closes, compare the final signed
  agreement against your original review (`$0`) to capture negotiated
  fallbacks.

Click **Open Updates** to view the plain-English **What Changed** card. Nothing
changes in a `locked` policy automatically; routine patterns seen 3+ times
across separate deals can auto-apply with **1-click Undo**.

![Suggested Playbook Updates card with plain-English diff and 1-click Accept into Playbook button](assets/word-addin/09-playbook-updates.png)

---

## Mac Word Desktop

If you prefer the Microsoft Word desktop app on macOS instead of a browser:

1. **Trust the local security certificate once.** Word for Mac uses Apple's
   built-in web viewer, not Chrome, so clicking "Proceed" in Chrome is not
   enough.
   - Open **Keychain Access** on your Mac (via Spotlight: `Cmd + Space`).
   - Drag in `localhost.crt` (located at `~/.rulebook-word-certs/localhost.crt`
     for local runs, or `./.rulebook-word-certs/localhost.crt` inside the
     Rulebook folder for Docker Compose).
   - Double-click the certificate, open **Trust**, and set **When using this
     certificate** (or **Secure Sockets Layer (SSL)**) to **Always Trust**.
2. **Copy `manifest.xml` into Word's add-in folder:**
   ```bash
   mkdir -p ~/Library/Containers/com.microsoft.Word/Data/Documents/wef
   cp word-addin/manifest.xml ~/Library/Containers/com.microsoft.Word/Data/Documents/wef/rulebook-manifest.xml
   ```
3. **Restart Microsoft Word**, open any `.docx`, and click **Open Rulebook** on
   the **Home** tab (or **Insert -> Add-ins -> My Add-ins -> Rulebook Legal
   Review**).

---

## Windows Word Desktop

If you prefer Microsoft Word on Windows:

1. **Start Rulebook with Docker Compose** (easiest on Windows; no extra
   certificate tools needed): run `docker compose up --build` from the Rulebook
   folder. It creates `.\.rulebook-word-certs\localhost.crt`.
2. **Trust the local security certificate once.** Word on Windows uses
   Microsoft Edge WebView2, which checks the Windows certificate store:
   - Double-click `.\.rulebook-word-certs\localhost.crt`.
   - Click **Install Certificate...** -> **Current User** -> **Place all
     certificates in the following store** -> **Trusted Root Certification
     Authorities** -> finish the wizard.
   - *(Tip: to remove it later, open `certmgr.msc`, find `localhost` under
     **Trusted Root Certification Authorities -> Certificates**, and delete it.)*
3. **Upload `manifest.xml` into Word:** open any `.docx`, go to **Insert ->
   Add-ins -> Upload My Add-in** (on newer Microsoft 365 versions: **Home ->
   Add-ins -> More Add-ins -> My Add-ins -> Upload My Add-in**), choose
   `word-addin\manifest.xml`, and click **Open Rulebook** on the **Home** tab.

---

## Common hiccups (and quick fixes)

| What you see | What it means and what to do |
| :--- | :--- |
| **Yellow bar: "Your administrator has not installed Web Add-ins"** | Normal on personal and unmanaged accounts. Ignore it and click **Manage My Add-ins -> Upload My Add-in**. |
| **"This feature is for developers to test their add-ins"** | Microsoft's standard label for any custom add-in file uploaded directly. Safe to continue. |
| **Side panel is blank or fails to load** | Rulebook is not running yet, or your computer does not yet trust the local certificate. Make sure Rulebook is running (Docker Compose or all three local services), then visit `https://localhost:3443/word` once in Chrome (or check Keychain / Windows Trusted Root for desktop Word). |
| **Side panel opens, but buttons fail with a connection error** | Wait a few seconds and refresh, or check that Rulebook's backend service (`127.0.0.1:8000`) and web app (`localhost:3000`) are both running. |
| **No "Upload My Add-in" option on your work account** | Your firm's Microsoft 365 admin restricts personal uploads. Forward them the [email template below](#ask-your-it-team-easiest-for-law-firms) to enable Rulebook centrally. |
| **Word shows an add-in after IT deploys it, or not yet?** | Microsoft notes centrally deployed add-ins can take **24 to 72 hours** to appear on the ribbon. Restart Word after that window. |

More technical checks: [Troubleshooting](troubleshooting.md#word-add-in-sideload-failures).

---

## Ask your IT team (easiest for law firms)

If you would rather not touch setup yourself, copy and send this note to your
firm's IT or Microsoft 365 administrator:

> **Subject:** Request to pilot the Rulebook Word add-in
>
> Hi IT team,
>
> I'd like to pilot **Rulebook**, an open-source, self-hosted contract review
> add-in for Microsoft Word. Our contracts stay on our own machine or private
> server (no third-party legal-AI vendor cloud), and we can run it behind our
> existing VPN/SSO and API key.
>
> Could you please review the deployment docs here and let us know if we can
> test it with a small pilot group?
>
> - Docs & IT setup guide: https://getrulebook.github.io/rulebook-legal/word-addin/
> - Admin runbook & manifest generator: https://github.com/getrulebook/rulebook-legal/blob/main/word-addin/README.md
> - Privacy & security threat model: https://getrulebook.github.io/rulebook-legal/PRIVACY_AND_SECURITY/
>
> Once you deploy the manifest in Microsoft 365 Admin Center (**Settings ->
> Integrated apps -> Deploy Add-in**), the **Open Rulebook** button will appear
> right in our Word ribbon.
>
> Thanks!

---

## For IT teams & Microsoft 365 admins

Everything below is strictly for technical staff setting up a local developer
environment, hosting a private team pilot, or deploying across a Microsoft 365
tenant.

### Local development services (no Docker)

`word-addin/manifest.xml` points at `https://localhost:3443` and stays the
local development path. Start all three services:

```bash
# Terminal 1: backend API (127.0.0.1:8000)
uv run rulebook serve --playbook runs/playbook.yaml --db runs/rulebook.db

# Terminal 2: Next.js web UI (localhost:3000)
cd web && pnpm install && pnpm dev

# Terminal 3: HTTPS proxy for the Word taskpane (3443 -> 3000)
cd web && pnpm run word:https
```

With Docker Compose, `word-proxy` bind-mounts `./.rulebook-word-certs` so
`localhost.crt` sits in the repo root (gitignored; on Linux run
`mkdir -p .rulebook-word-certs` before the first `up`). PowerShell command for
Windows Trusted Root import:

```powershell
Import-Certificate -FilePath ".\.rulebook-word-certs\localhost.crt" -CertStoreLocation "Cert:\CurrentUser\Root"
```

Detailed steps live in sections 1, 2, 3, and 3b of
[`word-addin/README.md`](https://github.com/getrulebook/rulebook-legal/blob/main/word-addin/README.md).

### Production manifest (hosted team pilot)

Never ship the localhost manifest to a team. Generate one artifact per HTTPS
origin with the WC-31 script:

```bash
uv run python scripts/build_word_manifest.py \
  --origin https://rulebook.example.com
```

The generator renders `word-addin/manifest.production.xml.template` with
`{{RULEBOOK_ORIGIN}}`, `{{RULEBOOK_SUPPORT_URL}}`, and
`{{RULEBOOK_VERSION}}`, derives the four-part Office version from
`pyproject.toml`, and rejects `http://`, `localhost`, and `.local` origins or
any origin with a path, query, fragment, or credentials. Output (default
`word-addin/manifest.production.xml`) is gitignored. The add-in GUID stays
unchanged so tenants update the same add-in rather than installing a duplicate.

Preconditions for a hosted taskpane:

- Serve `/word` and `/word-icons/` over a publicly trusted HTTPS certificate.
- Set `RULEBOOK_WEB_ORIGINS` (see `.env.example`) for browser CORS.
- When `RULEBOOK_API_KEY` is set on both API and web server (Docker Compose
  passes the same server-side value to both, WC-53), the web server injects it
  upstream so the browser never holds the key. Still keep Rulebook behind an
  authenticated HTTPS reverse proxy (VPN/SSO) and complete the human Word
  inspection at deployment time.

### Microsoft 365 tenant deployment

In the Microsoft 365 admin center: **Settings -> Integrated apps -> Deploy
Add-in**, upload the generated production manifest (or its hosted HTTPS URL),
and assign it to a small pilot group first before widening to Everyone.
Microsoft notes new add-ins can take 24 to 72 hours to appear on the ribbon.
See section 5 of
[`word-addin/README.md`](https://github.com/getrulebook/rulebook-legal/blob/main/word-addin/README.md)
and [Deployment](deployment.md).

### AppSource / Microsoft Marketplace & verification status

Section 6 of
[`word-addin/README.md`](https://github.com/getrulebook/rulebook-legal/blob/main/word-addin/README.md)
tracks the Partner Center checklist (real support URL, listing assets,
certification requirements). No Marketplace submission is made by this repo,
and no real domain is claimed in the checked-in files.

Office.js cannot run headless easily, so bridge logic is covered by Python-side
unit tests (`tests/test_word_addin.py`), Vitest unit tests, and the web
typecheck and build in CI. A human Word inspection (one generated `.docx` and
one sanitized `.docx`) remains required at deployment time under the Word UX
gate in `AGENTS.md`. See [Compatibility](compatibility.md) for the exact
verified, documented, and untested status of each Word surface and browser.
