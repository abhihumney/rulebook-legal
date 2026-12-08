# Rulebook Microsoft Word Add-in (Phase 1 MVP)

Run Rulebook's Playbook redlining, **Jump-to-Clause**, native **Track Changes** apply/reject, and **Strip `[INTERNAL]` Comments** directly inside Microsoft Word (**Word for the Web** on a free Microsoft account, or **Mac Word Desktop**).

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

> **First-Time Browser Trust:** Open `https://localhost:3443/word` once in Chrome (or trust `~/.rulebook-word-certs/localhost.crt` in macOS Keychain) so Word for the Web can load the local HTTPS taskpane iframe without certificate warnings.

## 2. Sideload into Word for the Web (Free Microsoft Account)

1. Open any `.docx` in [Word for the Web](https://word.cloud.microsoft/).
2. Click **Home** (or **Insert**) → **Add-ins** → **More Add-ins**.
3. Switch to the **My Add-ins** tab and click **Upload My Add-in** at the bottom.
4. Upload `word-addin/manifest.xml`.
5. Click **Open Rulebook** in the **Home** ribbon (under the **Rulebook** group).

## 3. Sideload into Mac Word Desktop

```bash
mkdir -p ~/Library/Containers/com.microsoft.Word/Data/Documents/wef
cp word-addin/manifest.xml ~/Library/Containers/com.microsoft.Word/Data/Documents/wef/rulebook-manifest.xml
```

Restart Microsoft Word for Mac, open a document, and go to **Insert → Add-ins → My Add-ins → Rulebook Legal Review** (or **Open Rulebook** on the **Home** tab).
