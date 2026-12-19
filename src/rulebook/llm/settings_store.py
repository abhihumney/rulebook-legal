"""Local runtime persistence and redaction helpers for Web UI LLM settings."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from rulebook.config import DEFAULT_PROVIDER_MODELS, RulebookSettings

LLMProvider = Literal["openrouter", "anthropic", "openai", "gemini", "meta", "ollama"]
CloudProvider = Literal["openrouter", "anthropic", "openai", "gemini", "meta"]
ReasoningEffort = Literal["low", "medium", "high", "max"]

CLOUD_PROVIDERS: tuple[CloudProvider, ...] = (
    "openrouter",
    "anthropic",
    "openai",
    "gemini",
    "meta",
)
PROVIDER_LABELS: dict[str, str] = {
    "openrouter": "OpenRouter",
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "gemini": "Google Gemini",
    "meta": "Meta Model API",
    "ollama": "Ollama",
}
PROVIDER_KEY_ATTRS: dict[CloudProvider, str] = {
    "openrouter": "openrouter_api_key",
    "anthropic": "anthropic_api_key",
    "openai": "openai_api_key",
    "gemini": "gemini_api_key",
    "meta": "meta_api_key",
}
DEFAULT_OLLAMA_MODEL = "llama3.1:8b"
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,199}$")
_KNOWN_KEY_PREFIXES: tuple[str, ...] = ("sk-or-", "sk-ant-", "sk-proj-", "sk-", "AIza")
_MAX_API_KEY_LENGTH = 512
_MAX_OLLAMA_URL_LENGTH = 300


def default_model_for_provider(provider: str) -> str:
    """Return the default model identifier for a given provider."""
    if provider == "ollama":
        return DEFAULT_OLLAMA_MODEL
    return DEFAULT_PROVIDER_MODELS.get(provider, DEFAULT_PROVIDER_MODELS["openrouter"])


def validate_model_id(provider: str, model: str) -> str:
    """Validate a model identifier to prevent URL path or query injection."""
    cleaned = model.strip()
    if not cleaned:
        raise ValueError("Model ID is required.")
    if not _MODEL_ID_RE.match(cleaned) or ".." in cleaned:
        raise ValueError(
            "Model ID may only contain letters, numbers, and . _ : / @ - characters "
            "(no spaces, query strings, or '..')."
        )
    if provider == "gemini" and "/" in cleaned:
        raise ValueError("Gemini model IDs cannot contain '/'.")
    return cleaned


def validate_ollama_base_url(url: str) -> str:
    """Validate an Ollama base URL and block unsafe URL components or link-local metadata IPs."""
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("Ollama base URL is required.")
    if len(cleaned) > _MAX_OLLAMA_URL_LENGTH:
        raise ValueError(f"Ollama base URL must be at most {_MAX_OLLAMA_URL_LENGTH} characters.")
    if any(ord(ch) <= 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("Ollama base URL cannot contain whitespace or control characters.")
    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError("Ollama base URL must start with http:// or https://.")
    if not parts.hostname:
        raise ValueError("Ollama base URL must include a valid hostname.")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Ollama base URL cannot contain embedded credentials.")
    if parts.query or parts.fragment:
        raise ValueError("Ollama base URL cannot contain query parameters or fragments.")
    if parts.path.rstrip("/") != "":
        raise ValueError(
            "Ollama base URL should point to the server root (for example http://host.docker.internal:11434)."
        )
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("Ollama base URL contains an invalid port number.") from exc

    host = parts.hostname
    try:
        parsed_ip = ipaddress.ip_address(host)
    except ValueError:
        parsed_ip = None
    if parsed_ip is not None and parsed_ip.is_link_local:
        raise ValueError("Ollama base URL cannot point to a link-local address.")

    formatted_host = f"[{host}]" if parsed_ip is not None and parsed_ip.version == 6 else host
    port_suffix = f":{port}" if port is not None else ""
    return f"{scheme}://{formatted_host}{port_suffix}"


def validate_api_key_input(raw: str | None) -> str:
    """Validate a raw API key input without ever echoing the key in error text."""
    if raw is None:
        return ""
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if len(cleaned) > _MAX_API_KEY_LENGTH:
        raise ValueError(f"API key is too long (maximum {_MAX_API_KEY_LENGTH} characters).")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("API key cannot contain spaces, line breaks, or control characters.")
    return cleaned


def mask_api_key(key: str | None) -> str:
    """Return a redacted hint for an API key without exposing secret material."""
    cleaned = (key or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) < 12:
        return "•••"
    for prefix in _KNOWN_KEY_PREFIXES:
        if cleaned.startswith(prefix):
            return f"{prefix}•••{cleaned[-3:]}"
    return f"{cleaned[:3]}•••{cleaned[-3:]}"


class PersistedLLMSettings(BaseModel):
    """Schema stored on disk at ``/data/llm_settings.json`` (mode ``0600``)."""

    model_config = ConfigDict(extra="ignore")

    version: int = 1
    provider: LLMProvider = "openrouter"
    model: str = Field(default_factory=lambda: default_model_for_provider("openrouter"))
    openrouter_zdr: bool = True
    reasoning_effort: ReasoningEffort = "low"
    ollama_base_url: str = "http://localhost:11434"
    api_keys: dict[str, str] = Field(default_factory=dict)

    @field_validator("api_keys")
    @classmethod
    def _clean_api_keys(cls, value: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for k, v in value.items():
            if k in CLOUD_PROVIDERS and isinstance(v, str):
                trimmed = v.strip()
                if trimmed:
                    cleaned[k] = trimmed
        return cleaned

    @field_validator("ollama_base_url")
    @classmethod
    def _check_ollama_url(cls, value: str) -> str:
        return validate_ollama_base_url(value)

    @field_validator("model")
    @classmethod
    def _check_model_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Model ID is required.")
        return cleaned


def load_llm_settings(path: Path) -> PersistedLLMSettings | None:
    """Load persisted UI LLM settings from disk, returning ``None`` when absent or invalid."""
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None
        parsed = PersistedLLMSettings.model_validate(data)
        validate_model_id(parsed.provider, parsed.model)
        return parsed
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def save_llm_settings(path: Path, data: PersistedLLMSettings) -> None:
    """Atomically write LLM settings with strict ``0600`` file permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data.model_dump(mode="json"), indent=2) + "\n"
    encoded = payload.encode("utf-8")
    tmp_path = path.parent / f".llm_settings.{uuid.uuid4().hex}.tmp"
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


def merge_effective_settings(
    base: RulebookSettings,
    persisted: PersistedLLMSettings | None,
) -> RulebookSettings:
    """Overlay persisted UI settings onto ``base`` without re-running auto-inference.

    UI-saved settings override ``.env`` / environment variables for provider,
    model, OpenRouter ZDR, reasoning effort, Ollama base URL, and any provider
    that has a UI-saved key. When a provider has no UI-saved key, the
    corresponding env / ``.env`` key remains the fallback.
    """
    if persisted is None:
        return base
    updates: dict[str, Any] = {
        "provider": persisted.provider,
        "model": persisted.model,
        "openrouter_zdr": persisted.openrouter_zdr,
        "reasoning_effort": persisted.reasoning_effort,
        "ollama_base_url": persisted.ollama_base_url,
    }
    for provider_name, attr_name in PROVIDER_KEY_ATTRS.items():
        saved_key = (persisted.api_keys.get(provider_name) or "").strip()
        if saved_key:
            updates[attr_name] = saved_key
    if persisted.provider != base.provider or persisted.model != base.model:
        # Never carry a stale RULEBOOK_TRIAGE_MODEL from .env onto a different
        # UI-selected provider or model.
        updates["triage_model"] = ""
    effective = base.model_copy(update=updates)
    effective._inferred_provider_key = None
    return effective


def build_redacted_llm_settings(
    base: RulebookSettings,
    persisted: PersistedLLMSettings | None,
) -> dict[str, Any]:
    """Return a browser-safe redacted view of active LLM configuration."""
    effective = merge_effective_settings(base, persisted)
    ui_keys = persisted.api_keys if persisted is not None else {}

    provider_key_hints: dict[str, dict[str, Any]] = {}
    for provider_name, attr_name in PROVIDER_KEY_ATTRS.items():
        ui_val = (ui_keys.get(provider_name) or "").strip()
        env_val = (getattr(base, attr_name) or "").strip()
        if ui_val:
            provider_key_hints[provider_name] = {
                "has_key": True,
                "key_hint": mask_api_key(ui_val),
                "source": "ui",
            }
        elif env_val:
            provider_key_hints[provider_name] = {
                "has_key": True,
                "key_hint": mask_api_key(env_val),
                "source": "env",
            }
        else:
            provider_key_hints[provider_name] = {
                "has_key": False,
                "key_hint": "",
                "source": "none",
            }

    requires_key = effective.provider != "ollama"
    if requires_key:
        active_hint = provider_key_hints[effective.provider]
        has_key = bool(active_hint["has_key"])
        key_hint = str(active_hint["key_hint"])
        key_source = str(active_hint["source"])
        configured = has_key
    else:
        has_key = False
        key_hint = ""
        key_source = "none"
        configured = bool(effective.ollama_base_url.strip() and effective.model.strip())

    return {
        "provider": effective.provider,
        "model": effective.model,
        "has_key": has_key,
        "key_hint": key_hint,
        "key_source": key_source,
        "configured": configured,
        "requires_key": requires_key,
        "openrouter_zdr": bool(effective.openrouter_zdr),
        "reasoning_effort": effective.reasoning_effort,
        "ollama_base_url": effective.ollama_base_url,
        "source": "ui" if persisted is not None else "env",
        "provider_key_hints": provider_key_hints,
    }
