"""Configuration settings for Rulebook loaded from environment and .env."""

from __future__ import annotations

import logging
from typing import Literal

from pydantic import AliasChoices, Field, PrivateAttr, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("rulebook.config")

DEFAULT_OPENROUTER_MODEL = "google/gemini-3.5-flash-lite"
DEFAULT_PROVIDER_MODELS: dict[str, str] = {
    "openrouter": DEFAULT_OPENROUTER_MODEL,
    "anthropic": "claude-sonnet-4-6",
    "openai": "gpt-6-luna",
    "gemini": "gemini-3.5-flash-lite",
    "meta": "muse-ember-1.1",
}
_DIRECT_PROVIDER_KEYS: tuple[
    tuple[Literal["anthropic", "openai", "gemini", "meta"], str, str], ...
] = (
    ("anthropic", "anthropic_api_key", "ANTHROPIC_API_KEY"),
    ("openai", "openai_api_key", "OPENAI_API_KEY"),
    ("gemini", "gemini_api_key", "GEMINI_API_KEY"),
    ("meta", "meta_api_key", "META_API_KEY"),
)


class RulebookSettings(BaseSettings):
    """Runtime settings for LLM providers, author attribution, and thresholds."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    provider: Literal["openrouter", "openai", "anthropic", "gemini", "ollama", "meta"] = Field(
        default="openrouter",
        validation_alias="RULEBOOK_PROVIDER",
    )
    model: str = Field(
        default=DEFAULT_OPENROUTER_MODEL,
        validation_alias="RULEBOOK_MODEL",
    )
    triage_model: str = Field(
        default="",
        validation_alias="RULEBOOK_TRIAGE_MODEL",
    )

    openrouter_api_key: str | None = Field(
        default=None,
        validation_alias="OPENROUTER_API_KEY",
    )
    openrouter_zdr: bool = Field(
        default=True,
        validation_alias="OPENROUTER_ZDR",
    )
    reasoning_effort: str = Field(
        default="low",
        validation_alias="RULEBOOK_REASONING_EFFORT",
    )
    openrouter_max_tokens: int = Field(
        default=8192,
        validation_alias="RULEBOOK_OPENROUTER_MAX_TOKENS",
    )

    anthropic_api_key: str | None = Field(
        default=None,
        validation_alias="ANTHROPIC_API_KEY",
    )
    openai_api_key: str | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    gemini_api_key: str | None = Field(
        default=None,
        validation_alias="GEMINI_API_KEY",
    )
    # Meta Model API (api.meta.ai, OpenAI-compatible chat completions).
    # Meta documents the key env var as MODEL_API_KEY; META_API_KEY is
    # accepted too so all provider keys follow the same naming pattern.
    meta_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("META_API_KEY", "MODEL_API_KEY"),
    )
    ollama_base_url: str = Field(
        default="http://localhost:11434",
        validation_alias="OLLAMA_BASE_URL",
    )

    # Optional shared API key for the web API (WC-33). Empty (the default)
    # means authentication is a no-op and the local UX is unchanged. When
    # set, API requests must present it as X-API-Key or Authorization:
    # Bearer (see api/server.py). SecretStr keeps the value out of reprs
    # and logs; it is one shared secret, not per-user authentication.
    api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="RULEBOOK_API_KEY",
    )

    # Structured logging verbosity (WC-34): JSON lines on stderr from
    # the API, review pipeline, and Drive sync. Records carry run/job
    # IDs and counts only, never contract text (see logging_config.py).
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        validation_alias="RULEBOOK_LOG_LEVEL",
    )

    agent_author: str = Field(
        default="Rulebook AI",
        validation_alias="RULEBOOK_AGENT_AUTHOR",
    )
    company_author: str = Field(
        default="Legal Team",
        validation_alias="RULEBOOK_COMPANY_AUTHOR",
    )
    company_name: str = Field(
        default="",
        validation_alias="RULEBOOK_COMPANY_NAME",
    )
    file_markers: str = Field(
        default="",
        validation_alias="RULEBOOK_FILE_MARKERS",
    )

    max_diff_ratio: float = 0.35
    # WC-52 invariant policy: "warn" (default) surfaces remaining
    # deterministic violations as manifest notes; "block" (opt-in) drops edits
    # participating in the 5 blocking kinds (inverted_super_cap,
    # protected_exception_*, breach_refund_stripped, redacted_span_replaced)
    # and records them as dropped_edits instead of shipping them. The other
    # 3 check kinds stay warn-only in both modes.
    invariant_policy: Literal["warn", "block"] = Field(
        default="warn",
        validation_alias="RULEBOOK_INVARIANT_POLICY",
    )
    # Large-document markup budget (expanded-run over-editing fix):
    # documents of at least 20k words keep at most this many edits per
    # 10k words, highest-risk first; the rest are recorded as deferred
    # dropped_edits. 0 disables the budget.
    max_edits_per_10k_words: int = Field(
        default=50,
        ge=0,
        validation_alias="RULEBOOK_MAX_EDITS_PER_10K_WORDS",
    )
    pr_repeat_threshold: int = 2
    pr_auto_accept_threshold: int = 3

    # Google Drive folder sync
    drive_auth_mode: Literal["auto", "service_account", "oauth"] = Field(
        default="auto",
        validation_alias="RULEBOOK_DRIVE_AUTH_MODE",
    )
    drive_root_folder_id: str = Field(
        default="",
        validation_alias="RULEBOOK_DRIVE_ROOT_FOLDER_ID",
    )
    drive_service_account_file: str = Field(
        default="",
        validation_alias="GOOGLE_SERVICE_ACCOUNT_FILE",
    )
    drive_oauth_client_secrets: str = Field(
        default="",
        validation_alias="GOOGLE_OAUTH_CLIENT_SECRETS",
    )
    drive_oauth_token_file: str = Field(
        default="runs/drive_token.json",
        validation_alias="GOOGLE_OAUTH_TOKEN_FILE",
    )
    drive_cache_dir: str = Field(
        default="runs/drive_cache",
        validation_alias="RULEBOOK_DRIVE_CACHE_DIR",
    )
    drive_poll_interval: int = Field(
        default=60,
        validation_alias="RULEBOOK_DRIVE_POLL_INTERVAL",
    )
    drive_max_files_per_cycle: int = Field(
        default=5,
        validation_alias="RULEBOOK_DRIVE_MAX_FILES_PER_CYCLE",
    )

    # Upload limits for the web API (WC-16): per-file size cap enforced while
    # streaming reads, and a per-request file count cap for multi-file
    # endpoints such as onboarding. Oversized uploads get HTTP 413.
    max_upload_bytes: int = Field(
        default=25 * 1024 * 1024,
        validation_alias="RULEBOOK_MAX_UPLOAD_BYTES",
        gt=0,
    )
    max_upload_files: int = Field(
        default=50,
        validation_alias="RULEBOOK_MAX_UPLOAD_FILES",
        gt=0,
    )

    # OOXML zip-bomb guards for .docx inputs (WC-17): total uncompressed
    # size and entry count, checked from the zip central directory before
    # any entry is read. The XML layer additionally refuses entity/DTD
    # expansion (see ooxml/parser.py safe_xml_parser).
    max_docx_uncompressed_bytes: int = Field(
        default=100 * 1024 * 1024,
        validation_alias="RULEBOOK_MAX_DOCX_UNCOMPRESSED_BYTES",
        gt=0,
    )
    max_docx_zip_entries: int = Field(
        default=1000,
        validation_alias="RULEBOOK_MAX_DOCX_ZIP_ENTRIES",
        gt=0,
    )

    # In-process rate limits for expensive API endpoints (WC-35): a
    # sliding window per client address as seen by the API, applied to
    # review starts (async and sync) and to onboarding starts that stage
    # files. A limit of 0 disables that category. These are burst and
    # runaway-loop guards; there is no in-app daily spend cap, so put a
    # spend limit on the provider key itself. State is per-process, matching
    # the single-instance design.
    rate_limit_window_seconds: int = Field(
        default=3600,
        validation_alias="RULEBOOK_RATE_LIMIT_WINDOW_SECONDS",
        gt=0,
    )
    rate_limit_reviews: int = Field(
        default=60,
        validation_alias="RULEBOOK_RATE_LIMIT_REVIEWS",
        ge=0,
    )
    rate_limit_onboarding: int = Field(
        default=10,
        validation_alias="RULEBOOK_RATE_LIMIT_ONBOARDING",
        ge=0,
    )

    _inferred_provider_key: str | None = PrivateAttr(default=None)

    def configured_direct_provider_keys(
        self,
    ) -> list[tuple[Literal["anthropic", "openai", "gemini", "meta"], str]]:
        """Return ``(provider, env_name)`` pairs for populated direct provider keys."""
        configured: list[tuple[Literal["anthropic", "openai", "gemini", "meta"], str]] = []
        for provider_name, attr_name, env_name in _DIRECT_PROVIDER_KEYS:
            value = getattr(self, attr_name)
            if isinstance(value, str) and value.strip():
                configured.append((provider_name, env_name))
        return configured

    @property
    def inferred_provider_key(self) -> str | None:
        """Env var name used to auto-infer ``provider``, or ``None`` if not inferred."""
        return self._inferred_provider_key

    def log_provider_inference(self) -> None:
        """Emit a structured startup log line when the provider was auto-inferred."""
        if self._inferred_provider_key is None:
            return
        logger.info(
            "Auto-inferred LLM provider '%s' (model '%s') from %s",
            self.provider,
            self.model,
            self._inferred_provider_key,
            extra={
                "event": "provider_auto_inferred",
                "provider": self.provider,
                "model": self.model,
                "key_env": self._inferred_provider_key,
            },
        )

    @model_validator(mode="after")
    def _infer_provider_from_single_key(self) -> RulebookSettings:
        """Switch off default OpenRouter when exactly one direct provider key is set.

        Users copying ``.env.example`` keep ``RULEBOOK_PROVIDER=openrouter`` and
        ``RULEBOOK_MODEL=google/gemini-3.5-flash-lite`` until edited. If
        ``OPENROUTER_API_KEY`` is blank and exactly one direct key is populated,
        switch to that provider and its default model (preserving any custom
        ``RULEBOOK_MODEL``). If multiple direct keys are set, do not guess.
        """
        if self.provider != "openrouter":
            return self
        if (self.openrouter_api_key or "").strip():
            return self
        configured = self.configured_direct_provider_keys()
        if len(configured) != 1:
            return self
        provider_name, env_name = configured[0]
        self.provider = provider_name
        if not self.model.strip() or self.model == DEFAULT_OPENROUTER_MODEL:
            self.model = DEFAULT_PROVIDER_MODELS[provider_name]
        self._inferred_provider_key = env_name
        return self
