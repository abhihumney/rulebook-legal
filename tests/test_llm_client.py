"""WC-45: recorded provider fixtures for the live LLM adapters.

The HTTPX adapters in ``rulebook.llm.client`` previously had no coverage:
every other test drives ``MockLLMClient``. These tests exercise the real
request-building, response-parsing, retry, and usage-accounting code paths
against synthetic recorded provider payloads served by an
``httpx.MockTransport``. No network access happens and no real API key is
used: every credential below is an obviously synthetic placeholder string.

Responses are shaped like the public provider APIs (OpenRouter/OpenAI chat
completions, Anthropic messages, Gemini generateContent, Ollama
OpenAI-compatible completions) with invented token counts and costs.
"""

from __future__ import annotations

import inspect
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from pydantic import BaseModel, ValidationError

from rulebook.config import RulebookSettings
from rulebook.llm import client as llm_module
from rulebook.llm.client import (
    HTTPXLLMClient,
    MockLLMClient,
    _extract_json_blob,
    _merge_cache_and_user_for_fallback,
    complete_json_with_options,
    create_llm_client,
    create_triage_llm_client,
    estimate_cost_usd,
    usage_delta,
)
from rulebook.models import LLMUsage

_extract_chat_content = HTTPXLLMClient._extract_chat_content

SYNTHETIC_KEYS = {
    "openrouter_api_key": "synthetic-openrouter-key",
    "anthropic_api_key": "synthetic-anthropic-key",
    "openai_api_key": "synthetic-openai-key",
    "gemini_api_key": "synthetic-gemini-key",
    "meta_api_key": "synthetic-meta-key",
}


class _Answer(BaseModel):
    answer: str


def _settings(provider: str = "openrouter", model: str = "google/gemini-3.5-flash-lite", **kw):
    values = {
        "_env_file": None,
        "provider": provider,
        "model": model,
        "openrouter_zdr": True,
        "reasoning_effort": "low",
        "openrouter_max_tokens": 8192,
        "ollama_base_url": "http://localhost:11434",
        **SYNTHETIC_KEYS,
    }
    values.update(kw)
    return RulebookSettings(**values)


class _Recorder:
    """MockTransport handler replaying queued responses or exceptions."""

    def __init__(self, *results: object) -> None:
        self.results = list(results)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert self.results, "recorded fixture exhausted: unexpected extra request"
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result  # type: ignore[return-value]

    def bodies(self) -> list[dict]:
        return [json.loads(r.content or b"{}") for r in self.requests]


_REAL_HTTPX_CLIENT = httpx.Client


def _install_transport(monkeypatch: pytest.MonkeyPatch, recorder: _Recorder) -> None:
    def factory(timeout=None, **kwargs):
        kwargs.pop("transport", None)
        return _REAL_HTTPX_CLIENT(
            transport=httpx.MockTransport(recorder), timeout=timeout, **kwargs
        )

    monkeypatch.setattr(httpx, "Client", factory)


def _stub_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", sleeps.append)
    return sleeps


def _timeout() -> httpx.ConnectTimeout:
    return httpx.ConnectTimeout(
        "synthetic timeout", request=httpx.Request("POST", "http://recorded.invalid/")
    )


def _chat_response(content, usage=None, status: int = 200) -> httpx.Response:
    payload: dict = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        payload["usage"] = usage
    return httpx.Response(status, json=payload)


# ---------------------------------------------------------------------------
# Pure helpers (pricing, cache merge, JSON extraction, content extraction)
# ---------------------------------------------------------------------------


def test_estimate_cost_usd_ollama_unknown_and_longest_match() -> None:
    assert estimate_cost_usd("ollama", "anything", 100, 100) == (0.0, "estimated_table")
    assert estimate_cost_usd("openai", "no-such-model-xyz", 100, 100) == (0.0, "unknown")
    # Longest substring wins: contributor rates, not the base muse-spark rates.
    cost, source = estimate_cost_usd("openai", "muse-spark-1.3-contributor", 1_000_000, 1_000_000)
    assert (cost, source) == (0.3, "estimated_table")
    cost, source = estimate_cost_usd("openai", "gpt-4o-mini", 1_000_000, 500_000)
    assert (cost, source) == (0.45, "estimated_table")
    # A later, longer substring replaces an earlier shorter match: the
    # haiku key (16 chars) wins over the sonnet key (15 chars) here.
    cost, source = estimate_cost_usd(
        "openai", "claude-sonnet-4/claude-3-5-haiku", 1_000_000, 1_000_000
    )
    assert (cost, source) == (4.8, "estimated_table")
    assert estimate_cost_usd("openai", "gpt-6-luna", 1_000_000, 1_000_000) == (
        0.6,
        "estimated_table",
    )
    assert estimate_cost_usd("gemini", "gemini-3.5-flash-lite", 1_000_000, 1_000_000) == (
        2.8,
        "estimated_table",
    )


def test_usage_delta_none_branches() -> None:
    assert usage_delta(None, None).calls == 0
    before = LLMUsage(provider="openai", model="gpt-4o-mini", calls=3)
    assert usage_delta(before, None).calls == 0
    after = LLMUsage(provider="openai", model="gpt-4o-mini", calls=5, prompt_tokens=40)
    assert usage_delta(None, after) == after
    delta = usage_delta(before, after)
    assert (delta.calls, delta.prompt_tokens) == (2, 40)


def test_merge_cache_and_user_variants() -> None:
    assert _merge_cache_and_user_for_fallback(None, "user") == "user"
    assert _merge_cache_and_user_for_fallback("", "user") == "user"
    assert _merge_cache_and_user_for_fallback("prefix", "user") == "prefix\n\nuser"
    merged = _merge_cache_and_user_for_fallback('{"a": 1}', '{"b": 2}')
    assert json.loads(merged) == {"a": 1, "b": 2}
    # Invalid JSON inside braces falls back to the unmerged concat.
    assert _merge_cache_and_user_for_fallback("{invalid", '{"b": 2}') == '{invalid\n\n{"b": 2}'
    # One side non-JSON or non-object JSON: concat fallback.
    assert _merge_cache_and_user_for_fallback('{"a": 1}', "plain") == '{"a": 1}\n\nplain'
    assert _merge_cache_and_user_for_fallback("[1]", "[2]") == "[1]\n\n[2]"


def test_extract_json_blob_variants() -> None:
    assert _extract_json_blob('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert _extract_json_blob('prose {"a": 1} trailing') == '{"a": 1}'
    assert _extract_json_blob("prose [1, 2] trailing") == "[1, 2]"
    assert _extract_json_blob("  plain text  ") == "plain text"


def test_extract_chat_content_variants() -> None:
    assert _extract_chat_content(None) == ""
    assert _extract_chat_content("text") == "text"
    # String parts pass through; dicts without text and None text add nothing.
    parts = [{"text": "a"}, {"other": 1}, "ignored", {"text": "b"}, {"text": None}]
    assert _extract_chat_content(parts) == "aignoredb"
    assert _extract_chat_content(42) == "42"


def test_validate_with_repair_recovers_then_raises() -> None:
    replies = iter(["not json at all", '{"answer": "fixed"}'])
    mock = MockLLMClient(handler=lambda s, u: next(replies))
    result = mock.complete_json("sys", "user", _Answer)
    assert result.answer == "fixed"

    always_bad = MockLLMClient(handler=lambda s, u: "still not json")
    with pytest.raises(ValidationError):
        always_bad.complete_json("sys", "user", _Answer)


# ---------------------------------------------------------------------------
# Provider request/response paths through recorded fixtures
# ---------------------------------------------------------------------------


def test_openrouter_happy_path_zdr_reasoning_and_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _Recorder(
        _chat_response(
            "hello from recorded fixture",
            usage={
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "total_tokens": 15,
                "cost": 0.0012,
                "prompt_tokens_details": {"cached_tokens": 3},
                "completion_tokens_details": {"reasoning_tokens": 2},
            },
        )
    )
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings())

    assert client.complete_text("sys", "user") == "hello from recorded fixture"

    request = recorder.requests[0]
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer synthetic-openrouter-key"
    body = recorder.bodies()[0]
    assert body["model"] == "google/gemini-3.5-flash-lite"
    assert "temperature" not in body
    assert body["provider"] == {"data_collection": "deny"}
    assert body["reasoning"] == {"effort": "low"}
    assert body["max_tokens"] == 8192

    usage = client.get_usage()
    assert (usage.calls, usage.prompt_tokens, usage.completion_tokens) == (1, 10, 5)
    assert (usage.reasoning_tokens, usage.cached_tokens) == (2, 3)
    assert (usage.estimated_cost_usd, usage.cost_source) == (0.0012, "provider_reported")


def test_openrouter_referer_header_points_at_the_real_repo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _Recorder(_chat_response("ok", usage={"prompt_tokens": 1, "completion_tokens": 1}))
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings())

    assert client.complete_text("sys", "user") == "ok"

    referer = recorder.requests[0].headers["http-referer"]
    assert referer == "https://github.com/getrulebook/rulebook-legal"
    assert referer != "https://github.com/rulebook-legal/rulebook"


def test_openrouter_cache_prefix_zdr_off_and_effort_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _Recorder(
        _chat_response(
            "ok",
            usage={"prompt_tokens": 100, "completion_tokens": 100},
        )
    )
    _install_transport(monkeypatch, recorder)
    settings = _settings(openrouter_zdr=False, openrouter_max_tokens=0, reasoning_effort="")
    client = HTTPXLLMClient(settings)

    client.complete_text("sys", "user", cache_prefix="cached prefix", reasoning_effort="high")

    body = recorder.bodies()[0]
    assert "provider" not in body
    assert "max_tokens" not in body
    assert body["reasoning"] == {"effort": "high"}
    system_parts = body["messages"][0]["content"]
    assert system_parts[0]["cache_control"] == {"type": "ephemeral"}
    user_parts = body["messages"][1]["content"]
    assert [part["text"] for part in user_parts] == ["cached prefix", "user"]
    assert user_parts[0]["cache_control"] == {"type": "ephemeral"}
    # No provider cost in the recorded payload: table estimate for the model.
    usage = client.get_usage()
    assert usage.cost_source == "estimated_table"
    assert usage.estimated_cost_usd == pytest.approx(100 / 1e6 * 0.30 + 100 / 1e6 * 2.50)


def test_openai_path_uses_combined_user_and_table_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _Recorder(
        _chat_response(
            "openai reply",
            usage={"prompt_tokens": 10_000, "completion_tokens": 5_000},
        )
    )
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))

    reply = client.complete_text("sys", "user", cache_prefix="prefix text")

    assert reply == "openai reply"
    request = recorder.requests[0]
    assert str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer synthetic-openai-key"
    body = recorder.bodies()[0]
    assert body["messages"][1]["content"] == "prefix text\n\nuser"
    assert "provider" not in body and "reasoning" not in body and "max_tokens" not in body
    assert body["temperature"] == 0.1
    assert "reasoning_effort" not in body
    usage = client.get_usage()
    assert usage.estimated_cost_usd == pytest.approx(10_000 / 1e6 * 0.15 + 5_000 / 1e6 * 0.60)
    assert usage.cost_source == "estimated_table"


def test_openai_reasoning_model_omits_temperature_and_sends_reasoning_effort(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _Recorder(
        _chat_response(
            "luna reply",
            usage={"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000},
        ),
        _chat_response(
            "luna override",
            usage={"prompt_tokens": 100, "completion_tokens": 100},
        ),
    )
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-6-luna"))

    assert client.complete_text("sys", "user") == "luna reply"
    assert client.complete_text("sys", "user", reasoning_effort="medium") == "luna override"

    first_body, second_body = recorder.bodies()
    assert first_body["model"] == "gpt-6-luna"
    assert "temperature" not in first_body
    assert "reasoning" not in first_body
    assert first_body["reasoning_effort"] == "low"
    assert second_body["reasoning_effort"] == "medium"
    usage = client.get_usage()
    assert usage.cost_source == "estimated_table"
    assert usage.estimated_cost_usd == pytest.approx(0.60 + 0.00006)


def test_meta_path_uses_bearer_reasoning_effort_and_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _Recorder(
        _chat_response(
            "meta reply",
            usage={"prompt_tokens": 100, "completion_tokens": 50},
        )
    )
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings(provider="meta", model="muse-ember-1.1"))

    reply = client.complete_text("sys", "user", cache_prefix="prefix text", reasoning_effort="max")

    assert reply == "meta reply"
    request = recorder.requests[0]
    assert str(request.url) == "https://api.meta.ai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer synthetic-meta-key"
    body = recorder.bodies()[0]
    assert body["model"] == "muse-ember-1.1"
    assert body["messages"][1]["content"] == "prefix text\n\nuser"
    assert body["reasoning_effort"] == "max"
    usage = client.get_usage()
    assert (usage.prompt_tokens, usage.completion_tokens) == (100, 50)
    # List pricing table entry for muse-ember-1.1 (cached tokens are
    # priced at the input rate by the estimator, a labelled estimate).
    assert usage.estimated_cost_usd == pytest.approx(round(100 / 1e6 * 0.07 + 50 / 1e6 * 0.35, 6))
    assert usage.cost_source == "estimated_table"


def test_ollama_path_strips_base_url_slashes_and_joins_list_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = _Recorder(
        _chat_response(
            [{"type": "text", "text": "ol"}, {"type": "text", "text": "lama"}],
            usage={"prompt_tokens": 4, "completion_tokens": 2},
        )
    )
    _install_transport(monkeypatch, recorder)
    settings = _settings(
        provider="ollama", model="local-model", ollama_base_url="http://localhost:11434///"
    )
    client = HTTPXLLMClient(settings)

    assert client.complete_text("sys", "user") == "ollama"
    assert str(recorder.requests[0].url) == "http://localhost:11434/v1/chat/completions"
    usage = client.get_usage()
    assert (usage.estimated_cost_usd, usage.cost_source) == (0.0, "estimated_table")


def test_anthropic_path_filters_non_text_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _Recorder(
        httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": "Hello "},
                    {"type": "tool_use", "name": "synthetic"},
                    {"type": "text", "text": "world"},
                ],
                "usage": {"input_tokens": 20, "output_tokens": 7, "cache_read_input_tokens": 4},
            },
        )
    )
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings(provider="anthropic", model="claude-sonnet-4"))

    assert client.complete_text("sys", "user") == "Hello world"

    request = recorder.requests[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == "synthetic-anthropic-key"
    assert request.headers["anthropic-version"] == "2023-06-01"
    body = recorder.bodies()[0]
    assert body["system"] == "sys"
    assert body["max_tokens"] == 4096
    usage = client.get_usage()
    assert (usage.prompt_tokens, usage.completion_tokens, usage.cached_tokens) == (20, 7, 4)
    assert usage.estimated_cost_usd == pytest.approx(20 / 1e6 * 3.0 + 7 / 1e6 * 15.0)


def test_gemini_path_joins_parts_and_handles_empty_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    usage = {
        "promptTokenCount": 11,
        "candidatesTokenCount": 6,
        "cachedContentTokenCount": 2,
        "thoughtsTokenCount": 1,
        "totalTokenCount": 18,
    }
    recorder = _Recorder(
        httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Gem"}, {"text": "ini"}]}}],
                "usageMetadata": usage,
            },
        ),
        httpx.Response(200, json={"candidates": [], "usageMetadata": usage}),
    )
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings(provider="gemini", model="gemini-3.5-flash-lite"))

    assert client.complete_text("sys", "user") == "Gemini"
    assert client.complete_text("sys", "user") == ""

    parsed = urlparse(str(recorder.requests[0].url))
    assert parsed.hostname == "generativelanguage.googleapis.com"
    assert parsed.path.endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert "generationConfig" not in recorder.bodies()[0]
    assert recorder.requests[0].headers["x-goog-api-key"] == "synthetic-gemini-key"
    assert "key" not in parse_qs(parsed.query)
    assert "synthetic-gemini-key" not in str(recorder.requests[0].url)
    after = client.get_usage()
    assert after.calls == 2
    assert (after.prompt_tokens, after.completion_tokens, after.total_tokens) == (22, 12, 36)
    assert (after.reasoning_tokens, after.cached_tokens) == (2, 4)


def test_missing_provider_keys_raise_plain_runtime_error() -> None:
    cases = [
        ("openrouter", "openrouter_api_key", "OPENROUTER_API_KEY"),
        ("anthropic", "anthropic_api_key", "ANTHROPIC_API_KEY"),
        ("openai", "openai_api_key", "OPENAI_API_KEY"),
        ("gemini", "gemini_api_key", "GEMINI_API_KEY"),
        ("meta", "meta_api_key", "META_API_KEY"),
    ]
    for provider, field, env_name in cases:
        client = HTTPXLLMClient(_settings(provider=provider, **{field: None}))
        with pytest.raises(RuntimeError, match=env_name):
            client.complete_text("sys", "user")


def test_unsupported_provider_raises_value_error() -> None:
    settings = _settings().model_copy(update={"provider": "bogus"})
    client = HTTPXLLMClient(settings)
    with pytest.raises(ValueError, match="Unsupported LLM provider"):
        client.complete_text("sys", "user")


def test_httpx_complete_json_parses_recorded_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _Recorder(
        _chat_response(
            '{"answer": "recorded"}',
            usage={"prompt_tokens": 3, "completion_tokens": 2},
        )
    )
    _install_transport(monkeypatch, recorder)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))
    result = client.complete_json("sys", "user", _Answer)
    assert result == _Answer(answer="recorded")
    assert client.get_usage().calls == 1


# ---------------------------------------------------------------------------
# Retry behavior and usage bookkeeping
# ---------------------------------------------------------------------------


def test_retryable_status_then_success(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _Recorder(
        httpx.Response(503, json={"error": "synthetic unavailable"}),
        _chat_response("recovered", usage={"prompt_tokens": 1, "completion_tokens": 1}),
    )
    _install_transport(monkeypatch, recorder)
    sleeps = _stub_sleep(monkeypatch)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))

    assert client.complete_text("sys", "user") == "recovered"
    assert len(recorder.requests) == 2
    assert sleeps == [2.0]
    assert client.get_usage().calls == 1


def test_retryable_status_exhaustion_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _Recorder(
        *[httpx.Response(503, json={"error": "synthetic unavailable"}) for _ in range(4)]
    )
    _install_transport(monkeypatch, recorder)
    sleeps = _stub_sleep(monkeypatch)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))

    with pytest.raises(httpx.HTTPStatusError):
        client.complete_text("sys", "user")
    assert len(recorder.requests) == 4
    assert sleeps == [2.0, 5.0, 10.0]


def test_status_error_raised_by_transport_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    # The except-path retry: a transport raising HTTPStatusError directly
    # (rather than returning a 503 response) retries on the same schedule.
    def _503() -> httpx.HTTPStatusError:
        request = httpx.Request("POST", "http://recorded.invalid/")
        return httpx.HTTPStatusError(
            "synthetic 503",
            request=request,
            response=httpx.Response(503, request=request),
        )

    recorder = _Recorder(_503(), _503(), _chat_response("recovered"))
    _install_transport(monkeypatch, recorder)
    sleeps = _stub_sleep(monkeypatch)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))

    assert client.complete_text("sys", "user") == "recovered"
    assert len(recorder.requests) == 3
    assert sleeps == [2.0, 5.0]


def test_non_retryable_status_raises_immediately(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _Recorder(httpx.Response(400, json={"error": "synthetic bad request"}))
    _install_transport(monkeypatch, recorder)
    sleeps = _stub_sleep(monkeypatch)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))

    with pytest.raises(httpx.HTTPStatusError):
        client.complete_text("sys", "user")
    assert len(recorder.requests) == 1
    assert sleeps == []


def test_timeout_then_success_and_timeout_exhaustion(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _Recorder(_timeout(), _chat_response("after timeout"))
    _install_transport(monkeypatch, recorder)
    sleeps = _stub_sleep(monkeypatch)
    client = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))
    assert client.complete_text("sys", "user") == "after timeout"
    assert sleeps == [2.0]

    recorder2 = _Recorder(*[_timeout() for _ in range(4)])
    _install_transport(monkeypatch, recorder2)
    sleeps2 = _stub_sleep(monkeypatch)
    client2 = HTTPXLLMClient(_settings(provider="openai", model="gpt-4o-mini"))
    with pytest.raises(httpx.TimeoutException):
        client2.complete_text("sys", "user")
    assert len(recorder2.requests) == 4
    assert sleeps2 == [2.0, 5.0, 10.0]


def test_record_usage_cost_source_merge_rules() -> None:
    client = HTTPXLLMClient(_settings())
    client._record_usage(
        {"usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.5}}, "openrouter"
    )
    assert client.get_usage().cost_source == "provider_reported"
    client._record_usage({"usage": {"prompt_tokens": 1, "completion_tokens": 1}}, "openai")
    # Differing non-unknown sources merge to the table estimate.
    assert client.get_usage().cost_source == "estimated_table"
    client._record_usage({}, "bogus-provider")
    # An unknown-source call afterwards leaves the merged source untouched.
    usage = client.get_usage()
    assert usage.cost_source == "estimated_table"
    assert usage.calls == 3


def test_reset_usage_zeroes_both_clients() -> None:
    client = HTTPXLLMClient(_settings())
    client._record_usage({"usage": {"prompt_tokens": 5, "completion_tokens": 5}}, "openai")
    assert client.get_usage().calls == 1
    client.reset_usage()
    fresh = client.get_usage()
    assert (fresh.calls, fresh.prompt_tokens) == (0, 0)
    assert fresh.provider == "openrouter"

    mock = MockLLMClient(handler=lambda s, u: "{}")
    mock.complete_text("sys", "user")
    assert mock.get_usage().calls == 1
    mock.reset_usage()
    assert mock.get_usage().calls == 0


# ---------------------------------------------------------------------------
# complete_json_with_options dispatch and factories
# ---------------------------------------------------------------------------


class _LegacyClient:
    """Client whose complete_json accepts no cache/effort kwargs."""

    def __init__(self) -> None:
        self.seen: tuple[str, str] | None = None

    def complete_json(self, system_prompt, user_prompt, response_model):
        self.seen = (system_prompt, user_prompt)
        return response_model.model_validate({"answer": "legacy"})


class _KwargsClient:
    def __init__(self) -> None:
        self.kwargs: dict | None = None

    def complete_json(self, system_prompt, user_prompt, response_model, **kwargs):
        self.kwargs = kwargs
        return response_model.model_validate({"answer": "kwargs"})


def test_complete_json_with_options_supported_kwargs_forwarded() -> None:
    mock = MockLLMClient(handler=lambda s, u: '{"answer": "mock"}')
    result = complete_json_with_options(
        mock, "sys", "user", _Answer, cache_prefix="pre", reasoning_effort="high"
    )
    assert result.answer == "mock"
    assert mock.call_meta[-1] == {"cache_prefix": "pre", "reasoning_effort": "high"}


def test_complete_json_with_options_legacy_client_gets_combined_prompt() -> None:
    legacy = _LegacyClient()
    result = complete_json_with_options(legacy, "sys", "user", _Answer, cache_prefix="prefix text")
    assert result.answer == "legacy"
    assert legacy.seen is not None
    assert legacy.seen[1] == "prefix text\n\nuser"


def test_complete_json_with_options_var_keyword_client() -> None:
    kwargs_client = _KwargsClient()
    result = complete_json_with_options(
        kwargs_client, "sys", "user", _Answer, cache_prefix="pre", reasoning_effort="low"
    )
    assert result.answer == "kwargs"
    assert kwargs_client.kwargs == {"cache_prefix": "pre", "reasoning_effort": "low"}


def test_complete_json_with_options_signature_failure_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raising_signature(*args, **kwargs):
        raise ValueError("synthetic: no signature available")

    monkeypatch.setattr(inspect, "signature", _raising_signature)
    legacy = _LegacyClient()
    result = complete_json_with_options(legacy, "sys", "user", _Answer, cache_prefix="prefix text")
    assert result.answer == "legacy"
    assert legacy.seen is not None
    assert legacy.seen[1] == "prefix text\n\nuser"


def test_factories_build_clients_from_explicit_settings() -> None:
    settings = _settings()
    client = create_llm_client(settings)
    assert isinstance(client, HTTPXLLMClient)
    assert client.settings is settings

    assert create_triage_llm_client(_settings(triage_model="")) is None
    assert create_triage_llm_client(_settings()) is None
    same_model = _settings(triage_model="google/gemini-3.5-flash-lite")
    assert create_triage_llm_client(same_model) is None

    triage = create_triage_llm_client(_settings(triage_model="triage-model-x"))
    assert isinstance(triage, HTTPXLLMClient)
    assert triage.settings.model == "triage-model-x"


def test_factories_default_to_settings_when_none_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm_module, "RulebookSettings", lambda: _settings())
    client = create_llm_client()
    assert isinstance(client, HTTPXLLMClient)
    assert client.settings.provider == "openrouter"
    triage_none = create_triage_llm_client()
    assert triage_none is None


# ---------------------------------------------------------------------------
# Provider auto-inference and ensure_configured() clarity (Phase 2)
# ---------------------------------------------------------------------------

_PROVIDER_ENV_VARS = (
    "RULEBOOK_PROVIDER",
    "RULEBOOK_MODEL",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "META_API_KEY",
    "MODEL_API_KEY",
)


def _clear_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in _PROVIDER_ENV_VARS:
        monkeypatch.delenv(var, raising=False)


@pytest.mark.parametrize(
    ("env_var", "expected_provider", "expected_model", "expected_key_env"),
    [
        ("ANTHROPIC_API_KEY", "anthropic", "claude-sonnet-4-6", "ANTHROPIC_API_KEY"),
        ("OPENAI_API_KEY", "openai", "gpt-6-luna", "OPENAI_API_KEY"),
        ("GEMINI_API_KEY", "gemini", "gemini-3.5-flash-lite", "GEMINI_API_KEY"),
        ("META_API_KEY", "meta", "muse-ember-1.1", "META_API_KEY"),
        ("MODEL_API_KEY", "meta", "muse-ember-1.1", "META_API_KEY"),
    ],
)
def test_provider_auto_inferred_from_single_direct_key(
    monkeypatch: pytest.MonkeyPatch,
    env_var: str,
    expected_provider: str,
    expected_model: str,
    expected_key_env: str,
) -> None:
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv(env_var, f"synthetic-{expected_provider}-key")

    settings = RulebookSettings(_env_file=None)
    assert settings.provider == expected_provider
    assert settings.model == expected_model
    expected_attr = "META_API_KEY" if env_var == "MODEL_API_KEY" else expected_key_env
    assert settings.inferred_provider_key == expected_attr


def test_provider_auto_inferred_with_env_example_defaults_and_whitespace_openrouter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("RULEBOOK_PROVIDER", "openrouter")
    monkeypatch.setenv("RULEBOOK_MODEL", "google/gemini-3.5-flash-lite")
    monkeypatch.setenv("OPENROUTER_API_KEY", "   ")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-ant-key")
    monkeypatch.setenv("OPENAI_API_KEY", "   ")

    settings = RulebookSettings(_env_file=None)
    assert settings.provider == "anthropic"
    assert settings.model == "claude-sonnet-4-6"
    assert settings.inferred_provider_key == "ANTHROPIC_API_KEY"


def test_provider_auto_inference_preserves_custom_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-key")
    monkeypatch.setenv("RULEBOOK_MODEL", "gpt-4o-mini")

    settings = RulebookSettings(_env_file=None)
    assert settings.provider == "openai"
    assert settings.model == "gpt-4o-mini"
    assert settings.inferred_provider_key == "OPENAI_API_KEY"


def test_explicit_provider_takes_precedence_over_single_direct_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("RULEBOOK_PROVIDER", "openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-ant-key")

    openai_cfg = RulebookSettings(_env_file=None)
    assert openai_cfg.provider == "openai"
    assert openai_cfg.inferred_provider_key is None

    monkeypatch.setenv("RULEBOOK_PROVIDER", "ollama")
    ollama_cfg = RulebookSettings(_env_file=None)
    assert ollama_cfg.provider == "ollama"
    assert ollama_cfg.inferred_provider_key is None

    monkeypatch.setenv("RULEBOOK_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-openrouter-key")
    or_cfg = RulebookSettings(_env_file=None)
    assert or_cfg.provider == "openrouter"
    assert or_cfg.inferred_provider_key is None


def test_multiple_direct_keys_do_not_guess_and_explain_in_ensure_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rulebook.api.errors import is_missing_api_key_error

    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-ant-key")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-key")

    settings = RulebookSettings(_env_file=None)
    assert settings.provider == "openrouter"
    assert settings.inferred_provider_key is None

    client = HTTPXLLMClient(settings)
    with pytest.raises(RuntimeError) as exc_info:
        client.ensure_configured()

    msg = str(exc_info.value)
    assert is_missing_api_key_error(exc_info.value)
    assert "ANTHROPIC_API_KEY" in msg
    assert "OPENAI_API_KEY" in msg
    assert "RULEBOOK_PROVIDER" in msg
    assert "RULEBOOK_MODEL" in msg
    assert "synthetic-ant-key" not in msg
    assert "synthetic-openai-key" not in msg


def test_ensure_configured_missing_key_message_and_happy_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from rulebook.api.errors import is_missing_api_key_error

    _clear_provider_env(monkeypatch)

    blank = RulebookSettings(_env_file=None)
    with pytest.raises(RuntimeError) as exc_info:
        HTTPXLLMClient(blank).ensure_configured()
    msg = str(exc_info.value)
    assert is_missing_api_key_error(exc_info.value)
    assert "OPENROUTER_API_KEY" in msg
    assert "RULEBOOK_PROVIDER" in msg
    assert "RULEBOOK_MODEL" in msg
    assert "ollama" in msg

    explicit_missing = RulebookSettings(_env_file=None, provider="openai", openai_api_key="   ")
    with pytest.raises(RuntimeError) as exc_info_2:
        HTTPXLLMClient(explicit_missing).ensure_configured()
    msg_2 = str(exc_info_2.value)
    assert is_missing_api_key_error(exc_info_2.value)
    assert "OPENAI_API_KEY" in msg_2
    assert "RULEBOOK_PROVIDER" in msg_2
    assert "RULEBOOK_MODEL" in msg_2

    # Configured direct key and Ollama both pass with no error.
    HTTPXLLMClient(
        RulebookSettings(_env_file=None, anthropic_api_key="syn-ant")
    ).ensure_configured()
    HTTPXLLMClient(RulebookSettings(_env_file=None, provider="ollama")).ensure_configured()


def test_create_app_logs_auto_inferred_provider_without_secret(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    from rulebook.api.server import create_app

    _clear_provider_env(monkeypatch)
    synthetic_secret = "synthetic-never-log-this-key"
    monkeypatch.setenv("ANTHROPIC_API_KEY", synthetic_secret)
    cfg = RulebookSettings(_env_file=None)

    with caplog.at_level(logging.INFO, logger="rulebook.config"):
        create_app(
            playbook_path=tmp_path / "playbook.yaml",
            db_path=tmp_path / "rulebook.db",
            uploads_dir=tmp_path / "uploads",
            settings=cfg,
        )

    matches = [r for r in caplog.records if getattr(r, "event", "") == "provider_auto_inferred"]
    assert len(matches) == 1
    rec = matches[0]
    assert getattr(rec, "provider", "") == "anthropic"
    assert getattr(rec, "model", "") == "claude-sonnet-4-6"
    assert getattr(rec, "key_env", "") == "ANTHROPIC_API_KEY"
    assert synthetic_secret not in rec.getMessage()
    assert all(synthetic_secret not in str(v) for v in rec.__dict__.values())
