# Architecture

Rulebook has three layers: the surfaces a lawyer touches (web
dashboard, Word taskpane, CLI, and Drive watch), the FastAPI and CLI
core that parses, reviews, and stores everything, and the outputs a
lawyer acts on (`.docx` Track Changes, the sanitizer, and Playbook
PRs). This page draws the whole system on one diagram, then names the
limits that follow from the current single-instance design so
deployments are sized honestly. For the product ideas behind each
box, read [Concepts](concepts.md); for endpoints, read
[HTTP API](api.md); for hosting, read [Deployment](deployment.md).

```mermaid
flowchart LR
    subgraph Surfaces["User surfaces"]
        WEB["Next.js web dashboard<br/>web/"]
        WORD["Word taskpane + add-in<br/>web/src/app/word, word-addin/"]
        CLI["Typer CLI<br/>rulebook.cli"]
        DRIVE["Drive watch / sync<br/>rulebook.drive.sync"]
    end

    subgraph Core["FastAPI / CLI core"]
        API["FastAPI app<br/>rulebook.api.server"]
        PARSE["OOXML parser + graph<br/>ooxml.parser, review.graph"]
        AGENT["Redline agent gates<br/>review.redline_agent"]
        LLM["BYO-LLM client<br/>llm.client"]
        STORE["Playbook store + SQLite<br/>playbook.store, playbook.yaml"]
    end

    LLM -.->|"provider API<br/>(OpenRouter, Anthropic,<br/>OpenAI, Gemini, Ollama)"| PROVIDER["LLM provider"]

    subgraph Outputs["Outputs"]
        DOCX[".docx Track Changes<br/>ooxml.redliner"]
        SAN["Sanitizer<br/>ooxml.sanitizer"]
        PRS["Playbook PRs<br/>playbook.pr_engine"]
    end

    WEB --> API
    WORD --> API
    CLI --> PARSE
    CLI --> AGENT
    DRIVE --> AGENT
    API --> PARSE
    API --> AGENT
    PARSE --> AGENT
    AGENT --> LLM
    AGENT --> STORE
    API --> STORE
    AGENT --> DOCX
    DOCX --> SAN
    AGENT --> PRS
    STORE --> PRS
```

## How to read it

### User surfaces

| Surface | Entry point | Talks to |
| :--- | :--- | :--- |
| Next.js web dashboard | `web/` on port 3000 | FastAPI on port 8000 over HTTP |
| Word taskpane | `/word` in `web/`, sideloaded via `word-addin/manifest.xml` | FastAPI over HTTPS through the local Word proxy |
| CLI | `rulebook` Typer app assembled in `src/rulebook/cli.py` from `src/rulebook/commands/` | The same core functions in-process, no HTTP |
| Drive watch | `rulebook drive watch` in `src/rulebook/drive/sync.py` | Core review functions directly, driven by folder changes |

The dashboard and the taskpane are the only surfaces that go through
HTTP. The CLI and Drive watch call the core directly, which is why
local CLI runs need no server and why the web UI and the CLI share
one review pipeline. The Word add-in manifest is covered in
[Word add-in](word-addin.md).

### FastAPI and CLI core

| Component | Module | Role |
| :--- | :--- | :--- |
| FastAPI app | `src/rulebook/api/server.py` (assembly), `src/rulebook/api/context.py`, `src/rulebook/api/routers/` | `create_app` wires one router module per resource (reviews, Playbook, PRs, templates, onboarding, overview) around shared `ApiContext` state, which owns the in-memory job registry and the Playbook write lock |
| OOXML parser and graph | `src/rulebook/ooxml/parser.py`, `src/rulebook/review/graph.py` | Parses `.docx` into paragraphs (including table cells) with tracked changes preserved, then builds the Contract Dependency Graph (party roles, defined terms, cross-references) |
| Redline agent | `src/rulebook/review/redline_agent.py` plus its `redline_*` gate modules in the same package | Topic routing, batched LLM review, minimal-diff guardrail, cross-section contradiction checks, numeric invariant checks, and readability QA before any edit is accepted; `review_document` stays in the facade module |
| LLM client | `src/rulebook/llm/client.py` | One protocol over OpenRouter (ZDR optional), Anthropic, OpenAI, Gemini, Ollama, and the `$0` `MockLLMClient` used in tests |
| Playbook store | `src/rulebook/playbook/store.py` | Loads and saves `playbook.yaml` and persists manifests, feedback, PRs, templates, and Drive items in SQLite |

The parser is deliberately strict: XML entities are never resolved,
network access is off during parsing, tree depth is bounded, and zip
entry count plus total uncompressed size are checked from archive
metadata before any entry is read. The full control list and trust
boundaries are in [Privacy and security](PRIVACY_AND_SECURITY.md).

### Outputs

| Output | Module | What the lawyer gets |
| :--- | :--- | :--- |
| Track Changes `.docx` | `src/rulebook/ooxml/redliner.py` | Native `<w:ins>` / `<w:del>` edits with one plain-English comment per edit, plus a JSON review manifest |
| Sanitized `.docx` | `src/rulebook/ooxml/sanitizer.py` | The same file with `[INTERNAL]` reasoning stripped from comments, ready to send after human inspection |
| Playbook PRs | `src/rulebook/playbook/pr_engine.py`, `src/rulebook/review/feedback.py` | Plain-English proposed Playbook changes from lawyer edits, clustered by theme, with approve, dismiss, and 1-click Undo |

Reviews that still carry invariant violations after QA surface them
on the manifest and the review API (see
[Concepts](concepts.md#review-graph-first-then-surgical-edits)); the
sanitizer and the PR flow never silently swallow that signal.

## Known limits

These limits are design facts, not bugs. They set the deployment
ceiling until the tracked changes land.

- **Single-instance SQLite.** All state (precedents, manifests,
  feedback, PRs, templates, Drive items) lives in one local SQLite
  file (`runs/rulebook.db` by default). There is no multi-instance
  write sharing and no hosted database. The schema is versioned
  (a `schema_migrations` table plus ordered, transactional migrations
  in `src/rulebook/playbook/store.py`, ADR-0009); opening a database
  migrates it in place, and a file stamped newer than the build is
  refused. The multi-instance/Postgres path stays gated on the
  ADR-0008 triggers.
- **In-memory job registry.** Review jobs started through the API
  are tracked in a plain `jobs` dict on `ApiContext`
  (`src/rulebook/api/context.py`). Restarting the API process loses
  in-flight job progress (finished manifests persist in SQLite), and
  a second API replica would not see the first replica's jobs. Run
  one API process per database.
- **Thread-locked Playbook writes.** Playbook mutations through the
  API and CLI are serialized with a `threading.Lock` (`playbook_lock` on
  `ApiContext` in `src/rulebook/api/context.py`) plus an adjacent
  `<playbook>.yaml.lock` file held with `flock`; every load -> modify ->
  save -> index sequence (rule CRUD, template enrichment, onboarding,
  profile updates, PR actions, and Drive sync) runs inside that lock.
  The file lock coordinates an API process and a Drive-watch process on
  the same host; other hosts still need one writer. Rule edits also
  carry a Playbook revision (`revision` and `ETag`, sent back as
  `If-Match`): a stale browser save returns HTTP 409 instead of
  overwriting a newer Playbook. The daily LLM budget uses an atomic
  SQLite reservation ledger (`src/rulebook/budget.py`), so concurrent
  review jobs cannot all pass the same cap.

Related deployment items: API authentication is an optional shared
key (WC-33) that the shipped web stack injects server-side for
dashboard, Word, and download requests (WC-53, off unless set on
both the API and the web server), a liveness-only `/healthz`
endpoint and structured JSON logging (WC-34), and in-process rate
limiting on expensive review and onboarding starts (WC-35, per
client address as seen by the API, separate from the upload caps
and the daily spend budget). With a key set, the API can run behind
it on a private network; keep the API on `127.0.0.1` or a private
network, or behind an authenticated HTTPS reverse proxy, as
described in [Deployment](deployment.md).

## Where to go next

- Product ideas and the review pipeline: [Concepts](concepts.md)
- Every command: [CLI reference](cli.md)
- Every endpoint: [HTTP API](api.md)
- Hosting shapes and limits: [Deployment](deployment.md)
- Threat model and controls: [Privacy and security](PRIVACY_AND_SECURITY.md)
- Why the store, jobs, lock, providers, and auth are shaped this way:
  [Decision records](adr/README.md)
