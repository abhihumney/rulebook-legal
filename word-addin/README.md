# Rulebook Microsoft Word Add-in

Run Rulebook's Playbook redlining, **Jump-to-Clause**, native **Track Changes** apply/reject, and **Strip `[INTERNAL]` Comments** directly inside Microsoft Word (**Word for the Web** on a free Microsoft account, **Mac Word Desktop**, or **Windows Word Desktop**).

Two manifest paths exist, and they must not be mixed up:

| Manifest | URLs | Use |
| :--- | :--- | :--- |
| `word-addin/manifest.xml` (checked in) | `https://localhost:3443` | Local development and personal sideloading only. Keep this path working unchanged. |
| Generated production manifest (gitignored output) | Your hosted HTTPS origin | Tenant deployment by a Microsoft 365 admin, and the Microsoft Marketplace (AppSource) submission path. Built from `word-addin/manifest.production.xml.template` by `scripts/build_word_manifest.py` (WC-31). |

Microsoft's deployment guide is explicit that sideloading is for testing during development, not for production add-ins: see [Deploy and publish Office Add-ins](https://learn.microsoft.com/en-us/office/dev/add-ins/publish/publish). The local sections below stay the dev path; the production sections after them cover admin deployment and AppSource.

## 1. Start Local Services

Run all three terminals (API, Next.js Web UI, and local HTTPS proxy for Word):

```bash
# Terminal 1 - FastAPI backend (port 8000)
uv run rulebook serve --playbook runs/playbook_mined.yaml --db runs/rulebook.db

# Terminal 2 - Next.js UI (port 3000)
cd web && pnpm dev

# Terminal 3 - Local HTTPS proxy for Word Office.js (port 3443 -> 3000)
cd web && pnpm run word:https
```

> **First-Time Certificate Trust (Local Dev and Docker):**
>
> - **Word for the Web:** Open `https://localhost:3443/word` once in Chrome and accept the self-signed certificate so the taskpane iframe can load without warnings.
> - **Docker Compose:** `docker-compose.yml` bind-mounts `./.rulebook-word-certs` into the `word-proxy` container, so the generated certificate is directly accessible on your machine at `./.rulebook-word-certs/localhost.crt` (instead of hidden inside a Docker volume). On Linux, run `mkdir -p .rulebook-word-certs` before the first `docker compose up` so the folder is owned by your user rather than `root`.
> - **Mac Word Desktop (important):** Word for Mac renders the taskpane inside **WebKit**, not Chrome. Clicking "Proceed" in Chrome is **not** enough for Mac Word Desktop. Open **Keychain Access**, import `localhost.crt` (`~/.rulebook-word-certs/localhost.crt` for local dev, or `./.rulebook-word-certs/localhost.crt` for Docker Compose), open its **Trust** section, and set **When using this certificate** (or **Secure Sockets Layer (SSL)**) to **Always Trust**.
> - **Windows Word Desktop:** See section 3b below to trust `localhost.crt` in Windows **Trusted Root Certification Authorities**.

## 2. Sideload into Word for the Web (Free Microsoft Account)

1. Open any `.docx` in [Word for the Web](https://word.cloud.microsoft/).
2. Click **Home** (or **Insert**) → **Add-ins** → **More Add-ins**.
3. Switch to the **MY ADD-INS** tab (ignore the yellow *"Your administrator has not installed Web Add-ins"* banner if shown), click **Manage My Add-ins** near the top right, then click **Upload My Add-in**.
4. Upload `word-addin/manifest.xml`.
5. Click **Open Rulebook** in the **Home** ribbon (under the **Rulebook** group).

## 3. Sideload into Mac Word Desktop

```bash
mkdir -p ~/Library/Containers/com.microsoft.Word/Data/Documents/wef
cp word-addin/manifest.xml ~/Library/Containers/com.microsoft.Word/Data/Documents/wef/rulebook-manifest.xml
```

Restart Microsoft Word for Mac, open a document, and go to **Insert → Add-ins → My Add-ins → Rulebook Legal Review** (or **Open Rulebook** on the **Home** tab).

## 3b. Sideload into Windows Word Desktop

### Run the HTTPS proxy on Windows

Pick either option:

- **Docker Compose (easiest, no OpenSSL install needed):** Run `docker compose up --build` from the repo root. The `word-proxy` container generates `localhost.crt` at `.\.rulebook-word-certs\localhost.crt` and serves `https://localhost:3443/word`.
- **Local Node (`pnpm run word:https`):** Ensure `openssl` is on your `PATH` (for example, Git for Windows includes `C:\Program Files\Git\usr\bin\openssl.exe`, or install OpenSSL with `winget install ShiningLight.OpenSSL.Light`), then run `cd web && pnpm run word:https` alongside the backend and web dev server from section 1. The script writes `localhost.crt` to `%USERPROFILE%\.rulebook-word-certs\localhost.crt` (or reuses `%USERPROFILE%\.office-addin-dev-certs\localhost.crt` if it already exists).

### Trust the local `https://localhost:3443` certificate

Desktop Word on Windows embeds Microsoft Edge WebView2, which checks the Windows certificate store. Clicking past a browser warning alone will not clear the warning inside Word.

- **GUI:** Double-click `localhost.crt` (`.\.rulebook-word-certs\localhost.crt` for Docker Compose, or `%USERPROFILE%\.rulebook-word-certs\localhost.crt` for local dev), click **Install Certificate...**, select **Current User**, choose **Place all certificates in the following store**, browse to **Trusted Root Certification Authorities**, and finish the wizard.
- **PowerShell (same effect for Current User):**

  ```powershell
  Import-Certificate -FilePath ".\.rulebook-word-certs\localhost.crt" -CertStoreLocation "Cert:\CurrentUser\Root"
  ```

To remove this local dev certificate later, open `certmgr.msc`, go to **Trusted Root Certification Authorities -> Certificates**, and delete `localhost`.

### Sideload the manifest into Word on Windows

1. Open any `.docx` in Microsoft Word on Windows.
2. Go to **Insert -> Add-ins -> Upload My Add-in** (on newer Microsoft 365 builds this may appear under **Home -> Add-ins -> More Add-ins -> My Add-ins -> Upload My Add-in**).
3. Select `word-addin\manifest.xml` and confirm.
4. Click **Open Rulebook** on the **Home** tab (under the **Rulebook** group).

For organization-wide deployment without per-user sideloading, a Microsoft 365 admin can deploy the generated production manifest from section 5. Note that specific Microsoft 365 build numbers and Office 2021 / Office 2024 perpetual licenses are documented as unverified in [docs/compatibility.md](../docs/compatibility.md).

## 4. Build a production manifest

The production manifest differs from the development manifest only in where its URLs point. One HTTPS origin must serve the web app: the `/word` taskpane page and the icons under `/word-icons/` (`web/public/word-icons/icon-16.png`, `icon-32.png`, `icon-64.png`, and `icon-80.png`, already in the repo). Generate the manifest against that origin:

```bash
uv run python scripts/build_word_manifest.py \
  --origin https://word.example.com \
  --support-url https://word.example.com/support \
  --output word-addin/manifest.production.xml
```

`example.com` above is an RFC 2606 placeholder for smoke tests; substitute the real hosted domain. The generator:

- derives `<Version>` from `[project] version` in `pyproject.toml` (WC-02), so a release bump plus regeneration is the whole update procedure;
- defaults the manifest `SupportUrl` to `<origin>/word` (matching the development manifest) and accepts a public support page through `--support-url`, which a Marketplace submission should use;
- rejects `http://` origins, localhost origins, and origins carrying a path, query, fragment, or credentials, then verifies the rendered file parses as XML with no placeholder left;
- keeps the add-in `<Id>` from the template, which is the same GUID as the development manifest. Never change that GUID for a published add-in: Word and Microsoft Marketplace treat it as the add-in identity, and an update must keep it.

The output path is gitignored (`word-addin/manifest.production.xml`): a generated file names a real deployment, so host it at a stable HTTPS URL on the origin (for example by serving it from the web deployment) or keep the file to upload in section 5. Regenerate and raise the version on every manifest change; Word and tenant admins pick up the new version on the next Office start after the new manifest is deployed.

Production preconditions, all maintainer deployment inputs rather than code changes:

- A real HTTPS domain with a valid certificate serving the web app (domain and certificates are maintainer actions, tracked in WC-53).
- API CORS for the taskpane origin: the API accepts extra web origins through `RULEBOOK_WEB_ORIGINS` (see `.env.example`), so set `RULEBOOK_WEB_ORIGINS=https://<your-origin>` on the API deployment. Without it the taskpane loads but its API calls are blocked.
- Authentication before exposure beyond a private network. Pre-1.0 the API has no built-in per-user auth; an optional shared API key (`RULEBOOK_API_KEY`, WC-33, see `SECURITY.md`) gates `/api/*`, and in the shipped stack the web server injects the same server-side value upstream for taskpane requests (WC-53, Compose passes it to both services), so the taskpane works behind the key without the browser holding it. Do not point a production manifest at a publicly reachable API without an authenticated proxy in front, and record the human Word inspection at deployment time.
- Public URLs for a Marketplace submission: a support page, a privacy policy, and terms. The content source is `docs/PRIVACY_AND_SECURITY.md` and the README trust block; the hosted URLs exist once the docs site (WC-32) is live.

Troubleshooting a generated manifest: icons or the taskpane failing to load usually means `/word-icons/` or `/word` is not reachable at the origin without a certificate or login wall the taskpane cannot pass; API calls failing from a loading taskpane usually mean `RULEBOOK_WEB_ORIGINS` is unset on the API; a stale add-in after redeployment usually means the old manifest is still the deployed one, so deploy the regenerated file (with its raised version) and restart Word.

## 5. Deploy to a tenant through the Microsoft 365 admin center

This is the "sideloading for admins" path: a tenant admin deploys the generated production manifest to users or groups, and no user-side sideloading is needed. The authoritative steps are Microsoft's [Deploy Office Add-ins in the Microsoft 365 admin center](https://learn.microsoft.com/en-us/microsoft-365/admin/manage/manage-deployment-of-add-ins?view=o365-worldwide); in summary:

1. Confirm the tenant supports centralized deployment (Microsoft's prerequisite check in the linked article) and that you hold an admin role allowed to deploy add-ins.
2. Sign in to the Microsoft 365 admin center, choose **Show all**, then **Settings → Integrated apps**.
3. Open the **Add-ins** link near the top of the Integrated apps page and select **Deploy Add-in**, then **Next**.
4. Choose the custom add-in option and either upload the generated manifest file or provide its hosted HTTPS URL, then select **Upload**.
5. Assign the add-in: **Everyone**, **Specific users/groups**, or **Just me**. For a pilot, assign a specific group (Microsoft recommends groups for ongoing management) and roll out in phases: a small stakeholder and IT group first, then the wider pilot group.
6. Select **Deploy**. Users may need to relaunch Word, and Microsoft notes the add-in can take 24-72 hours to appear on the ribbon.
7. Updates: for a line-of-business (custom-uploaded) add-in, an admin uploads the newly generated manifest (the admin center **Update** action) and users get it at their next Office start. Permission changes in a manifest require users or admins to consent again.

Sovereign and government clouds without the integrated apps portal use Microsoft's Centralized Deployment add-in portal instead; see the linked Microsoft article.

## 6. AppSource / Microsoft Marketplace checklist (WC-31)

Publishing through Microsoft Marketplace (the former AppSource) is a maintainer account action, not a code change. Microsoft's process is: hold a Partner Center account, meet the Marketplace validation policies, and submit through Partner Center, after which the add-in goes through approval and certification (see [Publish your Office Add-in to Microsoft Marketplace](https://learn.microsoft.com/en-us/office/dev/add-ins/publish/publish-office-add-ins-to-appsource) and the [Commercial marketplace certification policies](https://learn.microsoft.com/en-us/legal/marketplace/certification-policies)). Tracked checklist:

- [ ] **Maintainer action (login):** Partner Center account created and publisher enrollment completed. Confirm the publisher display name matches the manifest `ProviderName` (`Rulebook Legal`), as Marketplace ties the listing publisher to that manifest value.
- [ ] **Maintainer action (domain):** Production origin live over HTTPS with the taskpane at `/word` and icons at `/word-icons/`, reachable as certification requires (provide any test access and instructions in the submission notes rather than assuming anonymous access).
- [ ] Production manifest generated from the template (`scripts/build_word_manifest.py`) against the real origin, hosted at a stable HTTPS URL (or uploaded as the submission manifest), with the unchanged add-in `<Id>` and the release `<Version>`; re-run the generator after every version bump.
- [ ] `SupportUrl` points at a public support page reachable without login (pass `--support-url`), and public privacy policy and terms URLs are live (hosted content from `docs/PRIVACY_AND_SECURITY.md`, WC-32).
- [ ] Icons verified: `icon-32.png` and `icon-64.png` (plus `icon-16.png` and `icon-80.png` in the command resources) serve with HTTP 200 at the origin paths before submitting.
- [ ] Listing assets prepared from synthetic material only (`docs/demo-poster.jpg` and a synthetic recording, WC-28): description, screenshots, categories, and regions. No real contract text, names, or filenames in any listing asset (repository privacy boundary in `AGENTS.md`).
- [ ] Pricing decision recorded before submitting a price (WC-54); do not publish pricing claims ahead of that decision.
- [ ] Functional pass recorded: a human opens one generated and one sanitized synthetic `.docx` in Word through the taskpane (the Word UX gate in `AGENTS.md`) and the add-in works across the Word surfaces claimed in the submission (web, Mac, and Windows desktop as applicable; compatibility is listed in [docs/compatibility.md](../docs/compatibility.md) (WC-32b)). The WC-53 hosted pilot prerequisites (API auth wired through the web and Compose stack, the `/healthz` health endpoint, and rate limits) are verified in the actual deployment before a public listing invites strangers to it.
- [ ] Submit in Partner Center and complete approval/certification; answer validation failures by fixing the deployment or regenerating the manifest with a raised `<Version>`, never by changing the add-in `<Id>`.
- [ ] After approval, tenant admins can deploy the Marketplace add-in from the integrated apps portal (section 5, Marketplace option) and updates flow without a manifest re-upload.
