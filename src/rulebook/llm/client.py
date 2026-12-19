"""Provider-agnostic LLM client with strict JSON schema validation and 1-retry repair."""

from __future__ import annotations

import inspect
import json
import re
import threading
import time
from collections.abc import Callable
from typing import Any, Literal, Protocol, TypeVar, cast

import httpx
from pydantic import BaseModel, ValidationError

from rulebook.config import RulebookSettings
from rulebook.models import LLMUsage

T = TypeVar("T", bound=BaseModel)

JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)

# Approximate fallback pricing in USD per 1M tokens: (input_per_1m, output_per_1m).
# Matched by longest substring in lowercase model identifier.
MODEL_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "glm-5.3-flashx-legal": (0.37, 1.25),
    "glm-5.3-flashx": (0.37, 1.25),
    "gemini-4-hydrogen": (1.50, 7.50),
    "muse-ember-1.1": (0.07, 0.35),
    "muse-spark-1.3-contributor": (0.10, 0.20),
    "muse-spark-1.3": (1.25, 4.25),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "claude-sonnet-4": (3.00, 15.00),
    "claude-3.5-sonnet": (3.00, 15.00),
    "claude-3-5-haiku": (0.80, 4.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "o3-mini": (1.10, 4.40),
}


def _is_openai_reasoning_model(model: str) -> bool:
    """Return True for OpenAI reasoning models that reject temperature with reasoning active."""
    name = model.strip().lower().rsplit("/", 1)[-1]
    return name.startswith(("gpt-6", "gpt-5", "o1", "o3", "o4"))


def _supports_temperature(provider: str, model: str) -> bool:
    """Return False for model families that reject or do not support custom temperature."""
    name = model.strip().lower().rsplit("/", 1)[-1]
    if provider == "openai" and _is_openai_reasoning_model(name):
        return False
    return not (provider in {"gemini", "openrouter"} and name.startswith("gemini-3"))


def estimate_cost_usd(
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> tuple[float, Literal["estimated_table", "unknown"]]:
    """Estimate USD cost using local model pricing table when provider omits exact cost."""
    if provider == "ollama":
        return 0.0, "estimated_table"
    low_model = model.lower()
    best_match = ""
    best_rates: tuple[float, float] | None = None
    for key, rates in MODEL_PRICING_USD_PER_1M.items():
        if key in low_model and len(key) > len(best_match):
            best_match = key
            best_rates = rates
    if best_rates is None:
        return 0.0, "unknown"
    in_rate, out_rate = best_rates
    cost = (prompt_tokens / 1_000_000.0) * in_rate + (completion_tokens / 1_000_000.0) * out_rate
    return round(cost, 6), "estimated_table"


def usage_delta(before: LLMUsage | None, after: LLMUsage | None) -> LLMUsage:
    """Compute per-run LLMUsage delta between two snapshots."""
    if after is None:
        return LLMUsage()
    if before is None:
        return after.model_copy(deep=True)
    return LLMUsage(
        provider=after.provider,
        model=after.model,
        triage_model=after.triage_model,
        calls=max(0, after.calls - before.calls),
        prompt_tokens=max(0, after.prompt_tokens - before.prompt_tokens),
        completion_tokens=max(0, after.completion_tokens - before.completion_tokens),
        total_tokens=max(0, after.total_tokens - before.total_tokens),
        reasoning_tokens=max(0, after.reasoning_tokens - before.reasoning_tokens),
        cached_tokens=max(0, after.cached_tokens - before.cached_tokens),
        estimated_cost_usd=round(max(0.0, after.estimated_cost_usd - before.estimated_cost_usd), 6),
        cost_source=after.cost_source,
    )


def merge_usage(primary: LLMUsage, secondary: LLMUsage | None) -> LLMUsage:
    """Merge primary review usage with optional separate triage-model usage."""
    if secondary is None or secondary.calls == 0:
        return primary.model_copy(deep=True)
    cost_source: Literal["provider_reported", "estimated_table", "unknown"]
    if "unknown" in (primary.cost_source, secondary.cost_source):
        # Never let an unpriced triage/primary call hide behind the other
        # model's table estimate.
        cost_source = "unknown"
    else:
        cost_source = (
            primary.cost_source
            if primary.cost_source == secondary.cost_source
            else "estimated_table"
        )
    return LLMUsage(
        provider=primary.provider or secondary.provider,
        model=primary.model or secondary.model,
        triage_model=secondary.model
        if secondary.model and secondary.model != primary.model
        else primary.triage_model,
        calls=primary.calls + secondary.calls,
        prompt_tokens=primary.prompt_tokens + secondary.prompt_tokens,
        completion_tokens=primary.completion_tokens + secondary.completion_tokens,
        total_tokens=primary.total_tokens + secondary.total_tokens,
        reasoning_tokens=primary.reasoning_tokens + secondary.reasoning_tokens,
        cached_tokens=primary.cached_tokens + secondary.cached_tokens,
        estimated_cost_usd=round(primary.estimated_cost_usd + secondary.estimated_cost_usd, 6),
        cost_source=cost_source,
    )


_EFFORT_RANK: dict[str, int] = {
    "minimal": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "xhigh": 4,
    "max": 5,
}
_RANK_TO_EFFORT: dict[int, str] = {v: k for k, v in _EFFORT_RANK.items()}
_ROUTINE_CLAUSE_IDS: frozenset[str] = frozenset(
    {
        "governing_law",
        "publicity",
        "confidentiality",
        "payment_terms",
        "insurance",
        "assignment",
        "general",
        "general_saas_risk",
        "general_template_deviation",
    }
)
_LOW_STAGE_NAMES: frozenset[str] = frozenset(
    {
        "party_map",
        "semantic_triage",
        "locate_span",
        "tighten_diff",
        "heading_retry",
        "reconcile",
        "readability_qa",
    }
)


def resolve_stage_reasoning_effort(base_effort: str, stage: str, *, clause_id: str = "") -> str:
    """Cap reasoning effort per pipeline stage to trim unnecessary reasoning tokens."""
    norm = (base_effort or "").strip().lower()
    if norm not in _EFFORT_RANK:
        return base_effort
    base_rank = _EFFORT_RANK[norm]

    if stage in _LOW_STAGE_NAMES:
        cap_rank = _EFFORT_RANK["low"]
    elif stage == "batch_eval" and clause_id in _ROUTINE_CLAUSE_IDS:
        cap_rank = _EFFORT_RANK["medium"]
    else:
        cap_rank = base_rank

    return _RANK_TO_EFFORT[min(base_rank, cap_rank)]


class LLMClient(Protocol):
    """Protocol implemented by live HTTPX adapters and MockLLMClient."""

    def complete_text(self, system_prompt: str, user_prompt: str) -> str: ...

    def complete_json(self, system_prompt: str, user_prompt: str, response_model: type[T]) -> T: ...


def _merge_cache_and_user_for_fallback(cache_prefix: str | None, user_prompt: str) -> str:
    if not cache_prefix:
        return user_prompt
    cp_s = cache_prefix.strip()
    up_s = user_prompt.strip()
    if cp_s.startswith("{") and up_s.startswith("{"):
        try:
            cp_obj = json.loads(cp_s)
            up_obj = json.loads(up_s)
            if isinstance(cp_obj, dict) and isinstance(up_obj, dict):
                return json.dumps({**cp_obj, **up_obj}, indent=2)
        except Exception:  # noqa: BLE001, S110 - cache prefix merge is best effort; the unmerged prompt is the safe fallback
            pass
    return f"{cache_prefix}\n\n{user_prompt}"


def _extract_json_blob(raw: str) -> str:
    m = JSON_FENCE_RE.search(raw)
    if m:
        return m.group(1).strip()
    start_obj = raw.find("{")
    end_obj = raw.rfind("}")
    if start_obj != -1 and end_obj > start_obj:
        return raw[start_obj : end_obj + 1]
    start_arr = raw.find("[")
    end_arr = raw.rfind("]")
    if start_arr != -1 and end_arr > start_arr:
        return raw[start_arr : end_arr + 1]
    return raw.strip()


def _validate_with_repair(
    complete_fn: Callable[[str, str], str],
    system_prompt: str,
    user_prompt: str,
    response_model: type[T],
) -> T:
    schema_hint = json.dumps(response_model.model_json_schema(), indent=2)
    full_system = (
        f"{system_prompt}\n\nYou MUST reply with valid JSON strictly matching this schema:\n"
        f"{schema_hint}"
    )
    raw = complete_fn(full_system, user_prompt)
    try:
        blob = _extract_json_blob(raw)
        return response_model.model_validate_json(blob)
    except (ValidationError, ValueError) as exc:
        repair_prompt = (
            f"Your previous output failed JSON schema validation:\n{exc}\n\n"
            f"Previous output:\n{raw}\n\nReturn ONLY corrected valid JSON."
        )
        repaired = complete_fn(full_system, repair_prompt)
        blob = _extract_json_blob(repaired)
        return response_model.model_validate_json(blob)


class HTTPXLLMClient:
    """Zero-SDK HTTP client supporting OpenRouter (with ZDR), OpenAI, Anthropic, Gemini, Ollama, Meta."""

    RETRY_STATUS_CODES = (429, 500, 502, 503, 504)
    RETRY_DELAYS = (2.0, 5.0, 10.0)

    def __init__(
        self,
        settings: RulebookSettings,
        timeout: float = 120.0,
        *,
        max_retries: int | None = None,
    ) -> None:
        self.settings = settings
        self.timeout = timeout
        self._max_retries = len(self.RETRY_DELAYS) if max_retries is None else max(0, max_retries)
        self._usage_lock = threading.Lock()
        self._usage = LLMUsage(provider=settings.provider, model=settings.model)

    def get_usage(self) -> LLMUsage:
        """Return a thread-safe snapshot of accumulated LLM usage."""
        with self._usage_lock:
            return self._usage.model_copy(deep=True)

    def reset_usage(self) -> None:
        """Reset accumulated LLM usage counters."""
        with self._usage_lock:
            self._usage = LLMUsage(provider=self.settings.provider, model=self.settings.model)

    def _record_usage(self, data: dict[str, Any], provider: str) -> None:
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        reasoning_tokens = 0
        cached_tokens = 0
        cost = 0.0
        source: Literal["provider_reported", "estimated_table", "unknown"] = "unknown"

        if provider in {"openrouter", "openai", "ollama", "meta"}:
            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            completion_tokens = int(usage.get("completion_tokens") or 0)
            total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
            details = usage.get("completion_tokens_details") or {}
            reasoning_tokens = int(details.get("reasoning_tokens") or 0)
            prompt_details = usage.get("prompt_tokens_details") or {}
            cached_tokens = int(
                prompt_details.get("cached_tokens") or usage.get("cache_read_input_tokens") or 0
            )
            if provider == "openrouter" and isinstance(usage.get("cost"), (int, float)):
                cost = float(usage["cost"])
                source = "provider_reported"
            else:
                cost, source = estimate_cost_usd(
                    provider, self.settings.model, prompt_tokens, completion_tokens
                )
        elif provider == "anthropic":
            usage = data.get("usage") or {}
            prompt_tokens = int(usage.get("input_tokens") or 0)
            completion_tokens = int(usage.get("output_tokens") or 0)
            cached_tokens = int(usage.get("cache_read_input_tokens") or 0)
            total_tokens = prompt_tokens + completion_tokens
            cost, source = estimate_cost_usd(
                provider, self.settings.model, prompt_tokens, completion_tokens
            )
        elif provider == "gemini":
            usage = data.get("usageMetadata") or {}
            prompt_tokens = int(usage.get("promptTokenCount") or 0)
            completion_tokens = int(usage.get("candidatesTokenCount") or 0)
            cached_tokens = int(usage.get("cachedContentTokenCount") or 0)
            total_tokens = int(usage.get("totalTokenCount") or (prompt_tokens + completion_tokens))
            reasoning_tokens = int(usage.get("thoughtsTokenCount") or 0)
            cost, source = estimate_cost_usd(
                provider, self.settings.model, prompt_tokens, completion_tokens
            )

        with self._usage_lock:
            self._usage.calls += 1
            self._usage.prompt_tokens += prompt_tokens
            self._usage.completion_tokens += completion_tokens
            self._usage.total_tokens += total_tokens
            self._usage.reasoning_tokens += reasoning_tokens
            self._usage.cached_tokens += cached_tokens
            self._usage.estimated_cost_usd = round(self._usage.estimated_cost_usd + cost, 6)
            if self._usage.calls == 1:
                self._usage.cost_source = source
            elif self._usage.cost_source != source:
                self._usage.cost_source = (
                    "estimated_table"
                    if "unknown" not in (self._usage.cost_source, source)
                    else self._usage.cost_source
                )

    def _post_with_retry(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_payload: dict[str, Any],
    ) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout, follow_redirects=False) as client:
                    resp = client.post(url, headers=headers or {}, json=json_payload)
                    if resp.status_code in self.RETRY_STATUS_CODES and attempt < self._max_retries:
                        time.sleep(self.RETRY_DELAYS[attempt])
                        continue
                    resp.raise_for_status()
                    return cast(dict[str, Any], resp.json())
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    time.sleep(self.RETRY_DELAYS[attempt])
                    continue
                raise
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if (
                    exc.response.status_code in self.RETRY_STATUS_CODES
                    and attempt < self._max_retries
                ):
                    time.sleep(self.RETRY_DELAYS[attempt])
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _extract_chat_content(content: Any) -> str:
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict) and "text" in item:
                    parts.append(str(item.get("text") or ""))
            return "".join(parts)
        return str(content)

    def _require_key(self, key: str | None, env_name: str) -> str:
        if not key:
            raise RuntimeError(
                f"Missing API key '{env_name}' for provider '{self.settings.provider}'. "
                f"Set {env_name} in your environment or .env file."
            )
        return key

    def ensure_configured(self) -> None:
        """Fail fast when a required provider key is missing.

        Lets the API return a friendly 400 configuration error before starting
        optional work that would fail mid-way on the first provider call. The
        local Ollama provider needs no key.
        """
        provider = self.settings.provider
        key_specs = {
            "openrouter": (self.settings.openrouter_api_key, "OPENROUTER_API_KEY"),
            "openai": (self.settings.openai_api_key, "OPENAI_API_KEY"),
            "meta": (self.settings.meta_api_key, "META_API_KEY"),
            "anthropic": (self.settings.anthropic_api_key, "ANTHROPIC_API_KEY"),
            "gemini": (self.settings.gemini_api_key, "GEMINI_API_KEY"),
        }
        spec = key_specs.get(provider)
        if spec is None:
            return
        key_val, env_name = spec
        if key_val and key_val.strip():
            return
        if provider == "openrouter":
            configured = self.settings.configured_direct_provider_keys()
            if len(configured) > 1:
                names = ", ".join(name for _, name in configured)
                raise RuntimeError(
                    f"Missing API key '{env_name}' for provider '{provider}'. "
                    f"Multiple direct provider keys are set ({names}); Rulebook will not guess. "
                    "Set RULEBOOK_PROVIDER and RULEBOOK_MODEL (or set OPENROUTER_API_KEY) "
                    "in your environment or .env file."
                )
        raise RuntimeError(
            f"Missing API key '{env_name}' for provider '{provider}'. "
            f"Set {env_name} in your environment or .env file, or set "
            "RULEBOOK_PROVIDER and RULEBOOK_MODEL (for example RULEBOOK_PROVIDER=anthropic "
            "with ANTHROPIC_API_KEY, or RULEBOOK_PROVIDER=ollama for local Ollama)."
        )

    def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        cache_prefix: str | None = None,
        reasoning_effort: str | None = None,
    ) -> str:
        provider = self.settings.provider
        model = self.settings.model
        combined_user = _merge_cache_and_user_for_fallback(cache_prefix, user_prompt)

        if provider in {"openrouter", "openai", "ollama", "meta"}:
            if provider == "openrouter":
                url = "https://openrouter.ai/api/v1/chat/completions"
                api_key = self._require_key(self.settings.openrouter_api_key, "OPENROUTER_API_KEY")
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "X-Title": "Rulebook",
                    "HTTP-Referer": "https://github.com/getrulebook/rulebook-legal",
                    "Content-Type": "application/json",
                }
                if cache_prefix:
                    messages_payload: list[dict[str, Any]] = [
                        {
                            "role": "system",
                            "content": [
                                {
                                    "type": "text",
                                    "text": system_prompt,
                                    "cache_control": {"type": "ephemeral"},
                                }
                            ],
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": cache_prefix,
                                    "cache_control": {"type": "ephemeral"},
                                },
                                {"type": "text", "text": user_prompt},
                            ],
                        },
                    ]
                else:
                    messages_payload = [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ]

                payload: dict[str, Any] = {
                    "model": model,
                    "messages": messages_payload,
                }
                if _supports_temperature(provider, model):
                    payload["temperature"] = 0.1
                if self.settings.openrouter_zdr:
                    payload["provider"] = {"data_collection": "deny"}
                effective_effort = (
                    reasoning_effort
                    if reasoning_effort is not None
                    else self.settings.reasoning_effort
                )
                if effective_effort:
                    payload["reasoning"] = {"effort": effective_effort}
                if self.settings.openrouter_max_tokens > 0:
                    payload["max_tokens"] = int(self.settings.openrouter_max_tokens)
            elif provider == "openai":
                url = "https://api.openai.com/v1/chat/completions"
                api_key = self._require_key(self.settings.openai_api_key, "OPENAI_API_KEY")
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": combined_user},
                    ],
                }
                if _is_openai_reasoning_model(model):
                    # OpenAI /v1/chat/completions rejects temperature when reasoning
                    # is active on gpt-6/gpt-5/o-series models and expects a top-level
                    # reasoning_effort string.
                    effective_effort = (
                        reasoning_effort
                        if reasoning_effort is not None
                        else self.settings.reasoning_effort
                    )
                    if effective_effort:
                        payload["reasoning_effort"] = effective_effort
                else:
                    payload["temperature"] = 0.1
            elif provider == "meta":
                # Meta Model API: OpenAI-compatible chat completions at
                # api.meta.ai, Bearer auth, top-level reasoning_effort.
                url = "https://api.meta.ai/v1/chat/completions"
                api_key = self._require_key(self.settings.meta_api_key, "META_API_KEY")
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                }
                payload = {
                    "model": model,
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": combined_user},
                    ],
                }
                effective_effort = (
                    reasoning_effort
                    if reasoning_effort is not None
                    else self.settings.reasoning_effort
                )
                if effective_effort:
                    payload["reasoning_effort"] = effective_effort
            else:
                url = f"{self.settings.ollama_base_url.rstrip('/')}/v1/chat/completions"
                headers = {"Content-Type": "application/json"}
                payload = {
                    "model": model,
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": combined_user},
                    ],
                }

            data = self._post_with_retry(url, headers=headers, json_payload=payload)
            self._record_usage(data, provider)
            msg = data.get("choices", [{}])[0].get("message", {})
            return self._extract_chat_content(msg.get("content"))

        if provider == "anthropic":
            url = "https://api.anthropic.com/v1/messages"
            api_key = self._require_key(self.settings.anthropic_api_key, "ANTHROPIC_API_KEY")
            headers = {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            }
            payload = {
                "model": model,
                "max_tokens": 4096,
                "temperature": 0.1,
                "system": system_prompt,
                "messages": [{"role": "user", "content": combined_user}],
            }
            data = self._post_with_retry(url, headers=headers, json_payload=payload)
            self._record_usage(data, provider)
            return "".join(
                block.get("text", "")
                for block in data.get("content", [])
                if block.get("type") == "text"
            )

        if provider == "gemini":
            api_key = self._require_key(self.settings.gemini_api_key, "GEMINI_API_KEY")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            headers = {
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            }
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": combined_user}]}],
            }
            if _supports_temperature(provider, model):
                payload["generationConfig"] = {"temperature": 0.1}
            data = self._post_with_retry(url, headers=headers, json_payload=payload)
            self._record_usage(data, provider)
            candidates = data.get("candidates", [])
            if not candidates:
                return ""
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts)

        raise ValueError(f"Unsupported LLM provider: {provider}")

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        *,
        cache_prefix: str | None = None,
        reasoning_effort: str | None = None,
    ) -> T:
        return _validate_with_repair(
            lambda s, u: self.complete_text(
                s,
                u,
                cache_prefix=cache_prefix,
                reasoning_effort=reasoning_effort,
            ),
            system_prompt,
            user_prompt,
            response_model,
        )


class MockLLMClient:
    """Deterministic mock LLM client for offline unit/integration testing."""

    def __init__(self, handler: Callable[[str, str], str] | None = None) -> None:
        self.handler = handler
        self.calls: list[tuple[str, str]] = []
        self.call_meta: list[dict[str, str | None]] = []
        self._usage_lock = threading.Lock()
        self._usage = LLMUsage(provider="mock", model="mock-llm", cost_source="estimated_table")

    def get_usage(self) -> LLMUsage:
        with self._usage_lock:
            return self._usage.model_copy(deep=True)

    def reset_usage(self) -> None:
        with self._usage_lock:
            self._usage = LLMUsage(provider="mock", model="mock-llm", cost_source="estimated_table")

    def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        cache_prefix: str | None = None,
        reasoning_effort: str | None = None,
    ) -> str:
        combined_user = _merge_cache_and_user_for_fallback(cache_prefix, user_prompt)
        self.calls.append((system_prompt, combined_user))
        self.call_meta.append({"cache_prefix": cache_prefix, "reasoning_effort": reasoning_effort})
        response = self.handler(system_prompt, combined_user) if self.handler is not None else "{}"
        pt = max(1, (len(system_prompt) + len(combined_user)) // 4)
        ct = max(1, len(response) // 4)
        with self._usage_lock:
            self._usage.calls += 1
            self._usage.prompt_tokens += pt
            self._usage.completion_tokens += ct
            self._usage.total_tokens += pt + ct
        return response

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        *,
        cache_prefix: str | None = None,
        reasoning_effort: str | None = None,
    ) -> T:
        return _validate_with_repair(
            lambda s, u: self.complete_text(
                s,
                u,
                cache_prefix=cache_prefix,
                reasoning_effort=reasoning_effort,
            ),
            system_prompt,
            user_prompt,
            response_model,
        )


def complete_json_with_options(
    llm_client: LLMClient,
    system_prompt: str,
    user_prompt: str,
    response_model: type[T],
    *,
    cache_prefix: str | None = None,
    reasoning_effort: str | None = None,
) -> T:
    """Invoke complete_json passing cache_prefix/reasoning_effort when supported by the client."""
    fn = llm_client.complete_json
    try:
        params = inspect.signature(fn).parameters
        supports_kw = ("cache_prefix" in params and "reasoning_effort" in params) or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        supports_kw = False

    if supports_kw:
        return fn(
            system_prompt,
            user_prompt,
            response_model,
            cache_prefix=cache_prefix,
            reasoning_effort=reasoning_effort,
        )  # type: ignore[call-arg]
    combined = _merge_cache_and_user_for_fallback(cache_prefix, user_prompt)
    return fn(system_prompt, combined, response_model)


def create_llm_client(settings: RulebookSettings | None = None) -> HTTPXLLMClient:
    """Factory creating an HTTPXLLMClient from environment settings."""
    return HTTPXLLMClient(settings or RulebookSettings())


def create_triage_llm_client(settings: RulebookSettings | None = None) -> HTTPXLLMClient | None:
    """Return a dedicated System-1 triage LLM client when RULEBOOK_TRIAGE_MODEL is configured."""
    cfg = settings or RulebookSettings()
    triage_model = cfg.triage_model.strip()
    if triage_model and triage_model != cfg.model:
        return HTTPXLLMClient(cfg.model_copy(update={"model": triage_model}))
    return None
