"""Configuration settings for Rulebook loaded from environment and .env."""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
        default="google/gemini-2.5-flash",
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
    # WC-52 invariant policy: "warn" surfaces remaining deterministic
    # violations as manifest notes; "block" drops edits participating in
    # blocking kinds (inverted_super_cap, protected_exception_*) and
    # records them as dropped_edits instead of shipping them.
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
    drive_max_spend_usd: float = Field(
        default=5.0,
        validation_alias="RULEBOOK_DRIVE_MAX_SPEND_USD",
    )
    # Explicit per-million-token pricing for models absent from the built-in
    # pricing table. Both rates must be configured; otherwise the API fails
    # closed rather than treating unknown model spend as free.
    unknown_model_input_cost_per_1m_usd: float | None = Field(
        default=None,
        ge=0.0,
        validation_alias="RULEBOOK_UNKNOWN_MODEL_INPUT_COST_PER_1M_USD",
    )
    unknown_model_output_cost_per_1m_usd: float | None = Field(
        default=None,
        ge=0.0,
        validation_alias="RULEBOOK_UNKNOWN_MODEL_OUTPUT_COST_PER_1M_USD",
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
    # runaway-loop guards; the daily spend budget
    # (RULEBOOK_DRIVE_MAX_SPEND_USD, topped up via /api/budget/add) is the
    # separate spend guard. State is per-process, matching the
    # single-instance design.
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
