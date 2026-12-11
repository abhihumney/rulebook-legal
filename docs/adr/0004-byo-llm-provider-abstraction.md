# ADR-0004: Bring-your-own-LLM provider abstraction

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0005](0005-openrouter-zdr-default.md),
  [ADR-0006](0006-privacy-boundary-local-corpora.md),
  [Providers and privacy](../providers-and-privacy.md)

## Context

Rulebook sends selected clause text, Playbook rules, and precedent
context to a language model provider to draft redlines. Legal teams
have incompatible requirements here: some accept a hosted aggregator,
some require direct provider contracts, and some require fully local
inference. The codebase must also run its whole test suite at `$0`
with no network and no provider key.

`src/rulebook/llm/client.py` defines one `LLMClient` protocol
(`complete_text` and `complete_json`, with options passed through
`complete_json_with_options` when a client supports them). One
zero-SDK HTTPX client implements the live providers (`openrouter`,
`openai`, `anthropic`, `gemini`, `ollama`, selected by
`RULEBOOK_PROVIDER` in `RulebookSettings`), and `MockLLMClient`
implements the same protocol for tests and offline runs. A separate
triage model (`RULEBOOK_TRIAGE_MODEL`) can be layered on the same
factory without changing callers.

## Decision

Keep a single provider-agnostic protocol at the review core, with
provider selection and credentials in operator settings only. The
review pipeline depends on the protocol, never on a vendor SDK or a
vendor-specific request shape. Provider-specific behavior (such as the
OpenRouter retention restriction in ADR-0005) stays inside the HTTPX
client implementation, behind the protocol.

Usage telemetry (`LLMUsage`: provider, model, token counts, cost) is
recorded through the same abstraction, so cost and model identity are
reportable without callers knowing which provider answered.

## Consequences

- An operator can move between providers, or to local Ollama, by
  changing server-side settings; no code change and no client bundle
  ever carries a key.
- Every test runs against `MockLLMClient` at `$0`. Live behavior is
  verified by recorded, synthetic tests and maintainer-approved live
  runs, never by CI spending provider credits.
- Capabilities that only one provider offers (prompt caching shapes,
  reasoning controls) reach callers only through the protocol's
  optional parameters, so the lowest-common-denominator surface stays
  small and mocks stay honest.
- Adding a provider means extending the one HTTPX client and the
  settings enum, plus documentation of where document text goes under
  that provider (ADR-0006). A provider whose API cannot express the
  protocol's JSON-with-schema contract would need a protocol change,
  reviewed as a new ADR.

## Alternatives considered

- One vendor SDK per provider: rejected because it multiplies
  dependencies and lockfile surface, and each SDK becomes a second
  place where retention and usage behavior can drift from the docs.
- OpenRouter-only: rejected because direct-contract and fully local
  deployments are first-class requirements for legal teams (see the
  per-provider table in [Privacy and security](../PRIVACY_AND_SECURITY.md)).
- A hosted Rulebook model endpoint: out of scope for the open source
  core; operators bring their own keys by design.

## Revisit trigger

Revisit when a provider worth supporting cannot be expressed behind
the protocol, when the optional-parameter surface grows to multiple
provider-only knobs, or when telemetry needs (for example per-stage
cost attribution) outgrow the current usage record.
