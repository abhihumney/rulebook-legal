# ADR-0005: OpenRouter zero-retention default

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0004](0004-byo-llm-provider-abstraction.md),
  [ADR-0006](0006-privacy-boundary-local-corpora.md),
  [Privacy and security](../PRIVACY_AND_SECURITY.md)

## Context

OpenRouter is the default provider (`RULEBOOK_PROVIDER=openrouter` in
`src/rulebook/config.py`), so the default request path decides what
retention Rulebook asks for on behalf of operators who never change a
setting. Request payloads carry selected contract clauses plus
Playbook and precedent context: exactly the text a legal team least
wants retained or reused downstream.

OpenRouter supports a per-request provider restriction,
`provider: {"data_collection": "deny"}`, which asks for routing that
excludes endpoints that retain data. `HTTPXLLMClient` in
`src/rulebook/llm/client.py` sends that restriction when the
`OPENROUTER_ZDR` setting is true, and omits it when false.

## Decision

Default to asking for zero data retention on OpenRouter:
`openrouter_zdr` defaults to `True` (env `OPENROUTER_ZDR=true` in
`.env.example`, covered by the version drift gate). Operators may set
it to `false` deliberately, for example when their account or a chosen
model requires endpoints the restriction excludes; the setting is
documented next to the keys it sits beside, and the per-provider
destination table in [Privacy and security](../PRIVACY_AND_SECURITY.md)
states both modes plainly.

The restriction applies only to the OpenRouter provider. Direct
Anthropic, OpenAI, and Gemini calls, and Ollama, follow their own
terms and settings (ADR-0004); Rulebook does not pretend the OpenRouter
toggle governs them.

## Consequences

- The out-of-the-box OpenRouter path requests no-retention routing for
  contract-bearing prompts. That is a request restriction, not a
  guarantee Rulebook controls: the terms that bind a request remain
  the operator's OpenRouter account and the downstream provider's
  settings, and the docs say so.
- The restriction can narrow which endpoints or models are eligible
  for a given request. An operator who hits that wall opts out
  explicitly through `OPENROUTER_ZDR=false` rather than Rulebook
  silently falling back to retaining endpoints.
- Because the default is in code and mirrored in `.env.example` under
  the drift gate, the shipped default cannot quietly diverge from the
  documented one.

## Alternatives considered

- Default off for maximum model availability: rejected because the
  default would then send contract text under retention-friendly
  routing for every operator who never reads the toggle, which is the
  opposite of the privacy-first posture the README trust block
  promises.
- Refusing to run on OpenRouter without ZDR: rejected as paternalistic
  and brittle; some accounts and models legitimately need the looser
  routing, and the operator (not the tool) owns the provider contract.
- Applying an equivalent toggle to direct providers: no equivalent
  per-request restriction exists across all of them, so each direct
  provider's retention stays a documented account-and-terms question
  instead of a fake uniform switch.

## Revisit trigger

Revisit if OpenRouter changes the restriction mechanism or its
semantics, if the default provider changes, or if pilot feedback shows
the routing narrowing breaking a supported model choice in practice.
