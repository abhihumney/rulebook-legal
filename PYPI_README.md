# Rulebook Legal

Open-source, privacy-first B2B legal contract redlining engine and
Microsoft Word Add-in. Licensed under Apache-2.0.

Rulebook is **not legal advice**. A qualified lawyer must review every
redline, comment, and generated Playbook change before anything is sent
or signed.

## Install the CLI

Requires Python 3.12 or newer. The base install is CLI-first:

```bash
pipx install rulebook-legal
rulebook --help
```

The web UI and Google Drive sync are optional extras:

```bash
pipx install "rulebook-legal[web,drive]"
```

Or run without installing, from an isolated environment:

```bash
pipx run --spec rulebook-legal rulebook --help
```

## Quickstart ($0, offline)

Seed a baseline SaaS playbook and company profile with no live model
call, then inspect the bundled synthetic example or your own folders:

```bash
rulebook init-saas --out playbook.yaml --company "Acme Cloud, Inc." --email "legal@acme.example"
rulebook inspect-corpus /path/to/agreements
```

Reviews call the LLM provider you configure (OpenRouter with ZDR on by
default, or direct Anthropic, OpenAI, or Gemini, or a local Ollama
instance). Contract text in review prompts goes to that provider, so
check its retention terms. Pre-1.0, the web API has no built-in
per-user authentication (an optional shared API key, `RULEBOOK_API_KEY`,
can gate `/api/*`): keep it on localhost or a private network.

## Learn more

- Full README, quickstart, Docker setup, and demo video:
  <https://github.com/getrulebook/rulebook-legal#readme>
- Privacy and security model:
  <https://github.com/getrulebook/rulebook-legal/blob/main/docs/PRIVACY_AND_SECURITY.md>
- Releases and changelog:
  <https://github.com/getrulebook/rulebook-legal/releases>
