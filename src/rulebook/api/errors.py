"""Client-facing error sanitisation for the API (P1-4).

No endpoint or job status echoes raw exception text to clients. These helpers
map known failure classes to plain-English messages and stable error codes;
server logs keep ``error_type`` and ``error_code`` only.
"""

from __future__ import annotations

import re
import zipfile

import httpx
from lxml import etree

DOCX_PARSE_MESSAGE = (
    "This file could not be opened as a valid .docx. Re-save it from Microsoft Word and try again."
)
TIMEOUT_MESSAGE = (
    "The model provider timed out before finishing. Try again, or use a smaller document or a "
    "faster model."
)
MISSING_KEY_MESSAGE = (
    "The model provider is not configured. Open Setup (or Playbook > AI Model) to connect a "
    "provider and API key, or add the key to .env."
)

# Env var names accepted by the provider adapters (META_API_KEY and
# MODEL_API_KEY are aliases in RulebookSettings; _require_key uses
# META_API_KEY). Only these known names are matched; the exception text itself
# is never returned to the caller.
_KNOWN_KEY_ENV_NAMES = (
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "META_API_KEY",
    "MODEL_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
)
# Search rather than anchor: review/redline_agent.py wraps the original
# _require_key RuntimeError in a summary "0 of N clause groups completed"
# RuntimeError, so the known env var name can appear after the prefix.
_MISSING_KEY_RE = re.compile(
    r"Missing API key '(?:" + "|".join(_KNOWN_KEY_ENV_NAMES) + r")' for provider '[a-z0-9_-]+'\."
)


def is_missing_api_key_error(exc: Exception) -> bool:
    """True for the RuntimeError raised by ``HTTPXLLMClient._require_key``."""
    return isinstance(exc, RuntimeError) and bool(_MISSING_KEY_RE.search(str(exc)))


def is_document_parse_error(exc: Exception) -> bool:
    """True for parser, zip, or XML failures from reading an uploaded .docx."""
    return isinstance(exc, (zipfile.BadZipFile, ValueError, etree.XMLSyntaxError))


def friendly_error(
    exc: Exception, *, fallback: str, fallback_code: str = "internal_error"
) -> tuple[str, str]:
    """Map an exception to a plain-English client message and stable error code."""
    if isinstance(exc, httpx.TimeoutException):
        return TIMEOUT_MESSAGE, "llm_timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        status = int(exc.response.status_code)
        message = (
            f"The model provider rejected the request (HTTP {status}). "
            "Check provider status, model name, and API key limits, then try again."
        )
        return message, "llm_provider_error"
    if is_missing_api_key_error(exc):
        return MISSING_KEY_MESSAGE, "llm_not_configured"
    if is_document_parse_error(exc):
        return DOCX_PARSE_MESSAGE, "invalid_document"
    return fallback, fallback_code


def detail_with_code(message: str, code: str) -> str:
    """Append the stable error code so users can quote it from logs."""
    return f"{message} (error code: {code})"
