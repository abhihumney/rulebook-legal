"""Runtime AI model provider configuration and connectivity test routes."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, SecretStr, model_validator
from starlette.concurrency import run_in_threadpool

from rulebook.api.context import ApiContext
from rulebook.api.errors import detail_with_code
from rulebook.api.helpers import _client_id
from rulebook.llm.client import HTTPXLLMClient
from rulebook.llm.settings_store import (
    CLOUD_PROVIDERS,
    PROVIDER_KEY_ATTRS,
    PROVIDER_LABELS,
    LLMProvider,
    PersistedLLMSettings,
    ReasoningEffort,
    build_redacted_llm_settings,
    default_model_for_provider,
    load_llm_settings,
    save_llm_settings,
    validate_api_key_input,
    validate_model_id,
    validate_ollama_base_url,
)

# Log records keep the pre-split logger name consistent with other routers.
logger = logging.getLogger("rulebook.api.server")

LLM_TEST_RATE_LIMIT = 30


class LLMSettingsUpdateRequest(BaseModel):
    """Payload for saving runtime LLM settings via ``PUT /api/settings/llm``."""

    model_config = ConfigDict(extra="forbid")

    provider: LLMProvider
    model: str
    api_key: SecretStr | None = None
    clear_api_key: bool = False
    openrouter_zdr: bool = True
    reasoning_effort: ReasoningEffort = "low"
    ollama_base_url: str = "http://localhost:11434"

    @model_validator(mode="after")
    def _validate_fields(self) -> LLMSettingsUpdateRequest:
        self.model = validate_model_id(self.provider, self.model)
        self.ollama_base_url = validate_ollama_base_url(self.ollama_base_url)
        return self


class LLMSettingsTestRequest(BaseModel):
    """Optional draft payload for ``POST /api/settings/llm/test``."""

    model_config = ConfigDict(extra="forbid")

    provider: LLMProvider | None = None
    model: str | None = None
    api_key: SecretStr | None = None
    openrouter_zdr: bool | None = None
    reasoning_effort: ReasoningEffort | None = None
    ollama_base_url: str | None = None


def _ollama_model_matches(target: str, installed_names: list[str]) -> bool:
    """Return True when ``target`` matches an Ollama tag name from ``/api/tags``."""
    cleaned = target.strip().lower()
    if not cleaned:
        return False
    has_tag = ":" in cleaned
    for raw in installed_names:
        cand = raw.strip().lower()
        if not cand:
            continue
        if cand == cleaned:
            return True
        if not has_tag and cand.split(":", 1)[0] == cleaned:
            return True
    return False


def _extract_validated_key(secret: SecretStr | None) -> str:
    """Validate an optional API key secret inside the route so 422 never echoes input."""
    raw = secret.get_secret_value() if secret is not None else None
    try:
        return validate_api_key_input(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=detail_with_code(str(exc), "llm_invalid_key"),
        ) from exc


def _friendly_test_http_error(provider: str, status: int, zdr_active: bool) -> tuple[str, str]:
    label = PROVIDER_LABELS.get(provider, provider)
    if status in {401, 403}:
        return (
            f"{label} rejected this API key (HTTP {status}). Double-check the key and its permissions.",
            "llm_auth_failed",
        )
    if status == 402:
        return (
            f"{label} reports insufficient credits (HTTP 402). Add billing credits or check your spend cap.",
            "llm_insufficient_credits",
        )
    if status == 404:
        zdr_note = (
            " With Zero Data Retention (ZDR) enabled, this model may not currently have a ZDR-eligible endpoint on OpenRouter."
            if provider == "openrouter" and zdr_active
            else ""
        )
        return (
            f"{label} could not find the requested model or endpoint (HTTP 404).{zdr_note}",
            "llm_model_not_found",
        )
    if status == 429:
        return (
            f"{label} is rate-limiting requests right now (HTTP 429). Wait a moment and try again.",
            "llm_rate_limited",
        )
    return (
        f"{label} rejected the test request (HTTP {status}). Check the model ID, provider status, and key limits.",
        "llm_provider_error",
    )


def _run_ollama_test(base_url: str, model: str) -> dict[str, Any]:
    tags_url = f"{base_url.rstrip('/')}/api/tags"
    started = time.monotonic()
    try:
        with httpx.Client(timeout=10.0, follow_redirects=False) as client:
            resp = client.get(tags_url)
            resp.raise_for_status()
            body = resp.json()
    except httpx.TimeoutException:
        return {
            "ok": False,
            "provider": "ollama",
            "model": model,
            "zdr_active": False,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": (
                f"Timed out reaching Ollama. Confirm Ollama is running and reachable at {base_url}."
            ),
            "error_code": "llm_timeout",
        }
    except httpx.HTTPStatusError as exc:
        status = int(exc.response.status_code)
        return {
            "ok": False,
            "provider": "ollama",
            "model": model,
            "zdr_active": False,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": (
                f"Ollama responded with HTTP {status} at {base_url}. "
                "Check that the URL points to an Ollama server."
            ),
            "error_code": "llm_provider_error",
        }
    except (httpx.RequestError, ValueError):
        return {
            "ok": False,
            "provider": "ollama",
            "model": model,
            "zdr_active": False,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": (
                f"Could not reach Ollama at {base_url}. Start Ollama locally (in Docker, use "
                "http://host.docker.internal:11434) and try again."
            ),
            "error_code": "llm_connection_error",
        }

    latency_ms = round((time.monotonic() - started) * 1000)
    raw_models = body.get("models") if isinstance(body, dict) else None
    names = [
        str(item.get("name") or "")
        for item in (raw_models if isinstance(raw_models, list) else [])
        if isinstance(item, dict)
    ]
    if names and not _ollama_model_matches(model, names):
        return {
            "ok": False,
            "provider": "ollama",
            "model": model,
            "zdr_active": False,
            "latency_ms": latency_ms,
            "message": (
                f"Connected to Ollama, but model '{model}' is not pulled yet. "
                f"Run 'ollama pull {model}' and test again."
            ),
            "error_code": "llm_model_not_found",
        }
    if not names:
        return {
            "ok": False,
            "provider": "ollama",
            "model": model,
            "zdr_active": False,
            "latency_ms": latency_ms,
            "message": (
                f"Connected to Ollama, but no models are installed yet. "
                f"Run 'ollama pull {model}' and test again."
            ),
            "error_code": "llm_model_not_found",
        }
    return {
        "ok": True,
        "provider": "ollama",
        "model": model,
        "zdr_active": False,
        "latency_ms": latency_ms,
        "message": f"Connected to local Ollama ({model}). 100% offline processing is ready.",
        "error_code": "",
    }


def _run_cloud_test(test_cfg: Any) -> dict[str, Any]:
    provider = str(test_cfg.provider)
    model = str(test_cfg.model)
    label = PROVIDER_LABELS.get(provider, provider)
    zdr_active = provider == "openrouter" and bool(test_cfg.openrouter_zdr)

    ping_cfg = test_cfg.model_copy(
        update={
            "reasoning_effort": "low",
            "openrouter_max_tokens": 64,
        }
    )
    client = HTTPXLLMClient(ping_cfg, timeout=20.0, max_retries=0)
    try:
        client.ensure_configured()
    except RuntimeError:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "zdr_active": zdr_active,
            "latency_ms": 0,
            "message": f"Enter an API key for {label} first.",
            "error_code": "llm_not_configured",
        }

    started = time.monotonic()
    try:
        client.complete_text("Reply with OK.", "Ping")
    except httpx.HTTPStatusError as exc:
        msg, code = _friendly_test_http_error(provider, int(exc.response.status_code), zdr_active)
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "zdr_active": zdr_active,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": msg,
            "error_code": code,
        }
    except httpx.TimeoutException:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "zdr_active": zdr_active,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": f"Timed out waiting for {label}. Check your internet connection or try again.",
            "error_code": "llm_timeout",
        }
    except httpx.RequestError:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "zdr_active": zdr_active,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": f"Could not connect to {label}. Check your internet connection or firewall settings.",
            "error_code": "llm_connection_error",
        }
    except RuntimeError:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "zdr_active": zdr_active,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "message": f"{label} could not be initialized. Check your key and model settings.",
            "error_code": "llm_config_error",
        }

    latency_ms = round((time.monotonic() - started) * 1000)
    if provider == "openrouter":
        zdr_phrase = (
            "Zero Data Retention (ZDR) routing is active."
            if zdr_active
            else "Zero Data Retention (ZDR) routing is off."
        )
        message = f"Connected to OpenRouter ({model}). {zdr_phrase}"
    else:
        message = f"Connected to {label} ({model}). Ready for contract review."
    return {
        "ok": True,
        "provider": provider,
        "model": model,
        "zdr_active": zdr_active,
        "latency_ms": latency_ms,
        "message": message,
        "error_code": "",
    }


def build_settings_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/settings/llm")
    def get_llm_settings() -> dict[str, Any]:
        persisted = ctx.get_persisted_llm_settings()
        return build_redacted_llm_settings(ctx.cfg, persisted)

    @router.put("/api/settings/llm")
    def put_llm_settings(payload: LLMSettingsUpdateRequest) -> dict[str, Any]:
        raw_key = _extract_validated_key(payload.api_key)
        with ctx.llm_settings_lock:
            existing = load_llm_settings(ctx.llm_settings_path)
            api_keys = dict(existing.api_keys) if existing is not None else {}
            if payload.provider in CLOUD_PROVIDERS:
                if payload.clear_api_key:
                    api_keys.pop(payload.provider, None)
                elif raw_key:
                    api_keys[payload.provider] = raw_key
            persisted = PersistedLLMSettings(
                version=1,
                provider=payload.provider,
                model=payload.model,
                openrouter_zdr=payload.openrouter_zdr,
                reasoning_effort=payload.reasoning_effort,
                ollama_base_url=payload.ollama_base_url,
                api_keys=api_keys,
            )
            try:
                save_llm_settings(ctx.llm_settings_path, persisted)
            except OSError as exc:
                logger.warning(
                    "LLM settings save failed",
                    extra={
                        "event": "llm_settings_save_failed",
                        "error_type": type(exc).__name__,
                    },
                )
                raise HTTPException(
                    status_code=500,
                    detail=detail_with_code(
                        "Could not save AI model settings on the server. Check /data permissions and try again.",
                        "llm_settings_save_failed",
                    ),
                ) from exc
            ctx.set_persisted_llm_settings(persisted)

        logger.info(
            "LLM settings updated",
            extra={
                "event": "llm_settings_updated",
                "provider": persisted.provider,
                "model": persisted.model,
                "openrouter_zdr": persisted.openrouter_zdr,
                "reasoning_effort": persisted.reasoning_effort,
                "key_updated": bool(raw_key and payload.provider in CLOUD_PROVIDERS),
                "key_cleared": bool(payload.clear_api_key and payload.provider in CLOUD_PROVIDERS),
            },
        )
        return build_redacted_llm_settings(ctx.cfg, persisted)

    @router.post("/api/settings/llm/test")
    async def test_llm_settings(
        request: Request,
        payload: LLMSettingsTestRequest | None = None,
    ) -> dict[str, Any]:
        ctx.enforce_rate_limit(
            ctx.llm_test_rate_limiter,
            category="llm_test",
            label="AI connection test",
            limit=LLM_TEST_RATE_LIMIT,
            client_id=_client_id(request),
        )
        req = payload or LLMSettingsTestRequest()
        raw_key = _extract_validated_key(req.api_key)
        effective = ctx.effective_settings()

        provider = req.provider if req.provider is not None else effective.provider
        if req.model is not None:
            model_candidate = req.model
        elif req.provider is not None and req.provider != effective.provider:
            model_candidate = default_model_for_provider(provider)
        else:
            model_candidate = effective.model

        ollama_candidate = (
            req.ollama_base_url if req.ollama_base_url is not None else effective.ollama_base_url
        )
        try:
            validated_model = validate_model_id(provider, model_candidate)
            validated_ollama_url = validate_ollama_base_url(ollama_candidate)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=detail_with_code(str(exc), "llm_invalid_config"),
            ) from exc

        updates: dict[str, Any] = {
            "provider": provider,
            "model": validated_model,
            "openrouter_zdr": (
                req.openrouter_zdr if req.openrouter_zdr is not None else effective.openrouter_zdr
            ),
            "reasoning_effort": (
                req.reasoning_effort
                if req.reasoning_effort is not None
                else effective.reasoning_effort
            ),
            "ollama_base_url": validated_ollama_url,
        }
        if raw_key and provider in PROVIDER_KEY_ATTRS:
            updates[PROVIDER_KEY_ATTRS[provider]] = raw_key
        test_cfg = effective.model_copy(update=updates)

        if provider == "ollama":
            result = await run_in_threadpool(
                _run_ollama_test, validated_ollama_url, validated_model
            )
        else:
            result = await run_in_threadpool(_run_cloud_test, test_cfg)

        logger.info(
            "LLM connection test finished",
            extra={
                "event": "llm_connection_test",
                "provider": provider,
                "model": validated_model,
                "ok": bool(result["ok"]),
                "error_code": str(result.get("error_code") or ""),
            },
        )
        return result

    return router
