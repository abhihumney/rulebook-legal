"""Structured JSON logging for Rulebook (WC-34).

One JSON object per line on stderr: timestamp, level, logger name,
message, and any correlation fields attached to the record
(``run_id``, ``job_id``, ``clause_id``, counts, and similar IDs).
Entrypoints (the FastAPI app and the CLI) call :func:`configure_logging`
once; library code only emits records through ``logging.getLogger``.

Privacy rule, enforced by review (see the pull request template):
contract text, payload content, real filenames or party names, and
secret values must never appear in a log message, an ``extra`` field,
or a logged exception. Identifiers and counts only: run and job IDs,
Playbook clause IDs, batch and edit counts, error type names and
error codes. Exception messages can embed provider or prompt text,
so call sites log the error class and code, never ``str(exc)``.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any

_run_id_var: ContextVar[str] = ContextVar("rulebook_run_id", default="")
_job_id_var: ContextVar[str] = ContextVar("rulebook_job_id", default="")

# Standard LogRecord attributes: never copied into the JSON payload as
# extras. Everything else a caller attaches via ``extra={...}`` is.
_RESERVED_ATTRS = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "taskName",
    }
)


def get_run_id() -> str:
    """Return the run ID bound to the current context, or empty."""
    return _run_id_var.get()


def get_job_id() -> str:
    """Return the review job ID bound to the current context, or empty."""
    return _job_id_var.get()


@contextmanager
def bind_correlation(*, run_id: str | None = None, job_id: str | None = None) -> Iterator[None]:
    """Bind run/job IDs for the duration of the block.

    Records emitted inside the block carry the bound IDs (injected by
    :class:`CorrelationFilter`). Each thread binds its own values, so
    the API worker thread binds the job ID explicitly when it starts.
    """
    tokens: list[tuple[ContextVar[str], Token[str]]] = []
    if run_id is not None:
        tokens.append((_run_id_var, _run_id_var.set(run_id)))
    if job_id is not None:
        tokens.append((_job_id_var, _job_id_var.set(job_id)))
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


class CorrelationFilter(logging.Filter):
    """Attach the context-bound run/job IDs to each record when set."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "run_id"):
            run_id = _run_id_var.get()
            if run_id:
                record.run_id = run_id
        if not hasattr(record, "job_id"):
            job_id = _job_id_var.get()
            if job_id:
                record.job_id = job_id
        return True


class JsonFormatter(logging.Formatter):
    """Format each record as one JSON object (no stack traces).

    Traces are deliberately omitted: exception text can carry provider
    or prompt fragments. Call sites add ``error_type``/``error_code``
    extras instead, which are copied into the payload like any other
    non-reserved extra field.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key in _RESERVED_ATTRS or key.startswith("_"):
                continue
            payload[key] = value
        return json.dumps(payload, default=str)


class _DynamicStderrHandler(logging.StreamHandler):
    """Stderr handler that resolves ``sys.stderr`` at emit time.

    The CLI test runner and embedding applications swap ``sys.stderr``
    per invocation; a handler bound at configure time would write to a
    stale stream.
    """

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stderr
        super().emit(record)


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure the ``rulebook`` logger with JSON lines on stderr.

    Idempotent: repeated calls update the level only and never stack
    duplicate handlers.
    """
    logger = logging.getLogger("rulebook")
    logger.setLevel(level.upper())
    root = logging.getLogger()
    if not any(isinstance(handler, _DynamicStderrHandler) for handler in root.handlers):
        handler = _DynamicStderrHandler()
        handler.setFormatter(JsonFormatter())
        handler.addFilter(CorrelationFilter())
        root.addHandler(handler)
    return logger
