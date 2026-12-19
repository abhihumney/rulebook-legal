# Quickstart

Rulebook runs three ways: Docker for the web dashboard and Word add-in,
local development with `uv` and `pnpm`, or the CLI alone from PyPI.
Pick one. All three need Python 3.12+ or Docker, and a live review needs
an LLM provider key (see [Providers and privacy](providers-and-privacy.md)).
The offline paths below spend nothing.

> **Security note.** The FastAPI backend has no built-in per-user
> authentication. An optional shared API key (`RULEBOOK_API_KEY`, WC-33)
> can require an `X-API-Key` or Bearer header on `/api/*`, and is off
> unless you set it. In Docker Compose, set a long random value in
> `.env`: the same server-side value is passed to the API and web
> services, and the web server injects it upstream for dashboard,
> Word, and download requests (WC-53), so the key never reaches the
> browser. `docker-compose.yml` binds ports `3000`, `8000`,
> and `3443` to `127.0.0.1` for this reason. Keep it on localhost until
> you put an authenticated HTTPS reverse proxy in front of it. See
> [Deployment](deployment.md).

## Option A: Docker (recommended for the dashboard)

No `.env` file editing is required. Clone the repository and run the 1-click launcher:

```bash
git clone https://github.com/getrulebook/rulebook-legal.git rulebook
```

- **macOS:** double-click `Start-Rulebook.command` inside the `rulebook` folder. (If Docker is missing, it opens the Docker Desktop download page; if Docker is installed but stopped, it starts Docker Desktop or Colima automatically.) Use `Stop-Rulebook.command` to stop cleanly without removing your data.
- **Windows:** double-click `Start-Rulebook.bat` inside the `rulebook` folder. Use `Stop-Rulebook.bat` to stop cleanly without removing your data.
- **Terminal:**

  ```bash
  cd rulebook
  docker compose up --build
  ```

Open `http://localhost:3000`. On a fresh database the dashboard sends you
to `/onboarding`:

1. **Connect AI Model:** choose OpenRouter (Zero Data Retention on by
   default), Anthropic, OpenAI, Gemini, Meta, or offline Ollama, paste
   your API key (saved locally with `0600` permissions inside `/data`),
   and click **Test Connection & Continue**. You can also update this
   anytime under **Playbook > AI Model** without restarting containers.
2. **Company Profile:** confirm your company name, legal notice email,
   governing law, and liability caps.
3. **Historical Agreements (optional):** upload past redlined `.docx`
   deals (with Track Changes and comments if you have them) or finished
   executed agreements without comments so Rulebook learns your firm's
   real fallback positions.

Container notes:

- Both images run as non-root users (API uid 10001, web as `node`) with
  base images pinned by digest.
- If you upgrade a volume created by an older root-run image, hand `/data`
  to the new user once:
  `docker compose run --rm --user root api chown -R 10001:10001 /data`
- `docker compose down -v` removes the `rulebook_data` volume. Back up
  anything you need first. Local Word HTTPS proxy certificates live in
  `./.rulebook-word-certs/` (bind-mounted; on Linux run
  `mkdir -p .rulebook-word-certs` before the first `up` so the `node`
  container user can write there).

## Option B: Local development (`uv` + `pnpm`)

Requires **Python 3.12+**, [`uv`](https://docs.astral.sh/uv/), and
**Node 22+ / `pnpm`**.

```bash
git clone https://github.com/getrulebook/rulebook-legal.git rulebook
cd rulebook
uv sync --extra dev --extra drive --extra web
cp .env.example .env
```

Then run the three terminals:

```bash
# Terminal 1: FastAPI backend (http://127.0.0.1:8000)
uv run rulebook serve --playbook runs/playbook.yaml --db runs/rulebook.db

# Terminal 2: Next.js Web UI (http://localhost:3000)
cd web && pnpm install && pnpm dev

# Terminal 3 (only for the Word Add-in): Local HTTPS proxy
# (https://localhost:3443/word)
cd web && pnpm run word:https
```

Do not run `pnpm build` while `pnpm dev` is running on port 3000.

## Run fully local with Ollama

Ollama lets you run Rulebook with no external model API key. **Privacy
note:** Ollama is fully local only when `OLLAMA_BASE_URL` points at your
own machine or private network. Pointing it at a remote host sends
document clause text to that server.

1. **Install Ollama** from [ollama.com](https://ollama.com/) and confirm
   it is running.
2. **Pull a model** locally:

   ```bash
   ollama pull llama3.1:8b
   ```

3. **Configure `.env`** (copy `.env.example` to `.env` if you have not
   yet):

   ```bash
   RULEBOOK_PROVIDER=ollama
   RULEBOOK_MODEL=llama3.1:8b
   # Local development (`uv run rulebook serve`):
   OLLAMA_BASE_URL=http://localhost:11434
   # Docker Compose (replaces the line above when Rulebook runs in Docker):
   # OLLAMA_BASE_URL=http://host.docker.internal:11434
   ```

   On Linux, if the Docker container cannot reach host Ollama through
   `host.docker.internal`, bind Ollama on your host interface (for
   example `OLLAMA_HOST=0.0.0.0` behind your firewall) and verify the
   container port reachability. `docker-compose.yml` maps
   `host.docker.internal` to `host-gateway` for Linux, macOS, and Windows.

4. **Start Rulebook:**

   - Local `uv`: `uv run rulebook serve --playbook runs/playbook.yaml --db runs/rulebook.db`
     (plus `cd web && pnpm dev` for the dashboard).
   - Docker Compose: `docker compose up --build`.

5. **Complete onboarding with the synthetic sample MSA:** open
   `http://localhost:3000/onboarding`, finish your company profile, and
   upload `examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx`
   (quote the path in shell commands because it contains `$`).

See [Providers and privacy](providers-and-privacy.md) for where text
goes per provider and [Troubleshooting](troubleshooting.md#ollama-connection-problems)
if the container cannot reach Ollama.

## Option C: CLI only via `pipx` (PyPI)

The published distribution is `rulebook-legal` (the short `rulebook` name
already exists on PyPI), while the installed command stays `rulebook`.
The base install is CLI-first. Add the `web` and `drive` extras only if
you need the web API or Google Drive sync:

```bash
pipx install rulebook-legal
rulebook --help
# With the optional web and Drive extras:
pipx install "rulebook-legal[web,drive]"
```

> **Naming trap:** install with `pipx install rulebook-legal`. A bare
> `pipx run rulebook` would resolve the unrelated pre-existing `rulebook`
> distribution on PyPI, so use `pipx run --spec rulebook-legal rulebook`
> for one-off runs.

## First-run workflow

1. **5-Minute Setup (`/onboarding`):** confirm the company profile and
   caps, or seed a playbook offline:
   `uv run rulebook init-saas --out playbook.yaml --db runs/rulebook.db --company "Acme Cloud, Inc." --email "legal@acme.example"`
2. **Upload or open in Word:** drop the synthetic sample
   `examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx` (quote the
   path, it contains `$`) into the dashboard, or sideload
   `word-addin/manifest.xml` in Word. See [Word add-in](word-addin.md).
3. **Review, edit, sanitize:** check the `$0` estimate first on live
   runs, work the Needs Lawyer Decision queue, then click
   **Ready for Customer** to strip `[INTERNAL]` notes.
4. **Close the learning loop (`/prs`):** capture your edits for Playbook
   learning. Patterns seen 3+ times across deals auto-apply (except
   `locked` rules), with 1-click Undo.

## $0 offline checks (no key, no spend)

```bash
# Contract graph on the synthetic sample: fully offline
uv run rulebook graph "examples/Sample_Northstar_Enterprise_SaaS_MSA_\$250k.docx"

# Full test suite with the mock LLM client
uv run pytest -q

# SEC benchmark mock smoke (downloads three public exhibits, $0)
uv run python scripts/eval_sec_msas.py --mock
```

Live commands (`review`, `mine`, Drive `watch`, the SEC script with
`--live`) spend provider credits. Get an estimate and approval before
running them; `--max-clauses 6` is the small spot-check size maintainers
typically approve (a cent or two). See [Troubleshooting](troubleshooting.md#cost-overruns).
