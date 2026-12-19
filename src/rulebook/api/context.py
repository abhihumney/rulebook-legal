"""Per-application API state shared by the route groups (WC-42 split).

``create_app`` builds one ``ApiContext`` per application instance and hands
it to each router builder. The database handle factory, LLM factories, the
in-memory job registry, the Playbook write lock, and the WC-35 rate
limiters live here so route modules share exactly the state the old
``create_app`` closures captured.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from rulebook.api.helpers import SlidingWindowRateLimiter, _format_wait
from rulebook.config import RulebookSettings
from rulebook.llm.client import LLMClient, create_llm_client, create_triage_llm_client
from rulebook.llm.settings_store import (
    PersistedLLMSettings,
    load_llm_settings,
    merge_effective_settings,
)
from rulebook.playbook.store import RulebookDB, playbook_write_lock

# Log records keep the pre-split logger name: log tooling and the WC-35
# rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")

# Finished jobs stay in memory for 30 minutes and the registry is capped at
# 200 entries. Fixed constants (not env settings) keep the single-instance
# design bounded without adding configuration surface.
FINISHED_JOB_RETENTION_SECONDS = 1800
MAX_RETAINED_JOBS = 200

_JOB_COMPLETED_AT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _parse_completed_at(value: Any) -> datetime | None:
    """Parse a job ``completed_at`` timestamp as UTC, or None when unusable."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.strptime(value, _JOB_COMPLETED_AT_FORMAT)
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC)


def prune_jobs(
    jobs: dict[str, dict[str, Any]],
    now: datetime,
    retention_seconds: int = FINISHED_JOB_RETENTION_SECONDS,
    max_jobs: int = MAX_RETAINED_JOBS,
) -> int:
    """Prune expired and excess terminal jobs from a job registry in place.

    Terminal statuses are ``completed``, ``incomplete``, and ``failed``;
    a job whose status is anything else (notably ``running``) is never
    removed. Terminal jobs whose ``completed_at`` is older than
    ``retention_seconds`` are removed first. When the registry still holds
    more than ``max_jobs`` entries, the oldest terminal jobs by
    ``completed_at`` are removed until the cap is met. Returns the number of
    jobs removed. The helper is pure apart from mutating ``jobs`` so it can
    be unit-tested without threads.
    """
    if not jobs:
        return 0
    now_utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    removed = 0
    terminal: dict[str, datetime | None] = {}
    for job_id, job in list(jobs.items()):
        if job.get("status") == "running":
            continue
        completed_at = _parse_completed_at(job.get("completed_at"))
        age_seconds = (now_utc - completed_at).total_seconds() if completed_at else None
        if age_seconds is not None and age_seconds > retention_seconds:
            del jobs[job_id]
            removed += 1
            continue
        terminal[job_id] = completed_at
    if len(jobs) > max_jobs:
        oldest_first = sorted(
            terminal.items(),
            key=lambda item: item[1] or datetime.min.replace(tzinfo=UTC),
        )
        for job_id, _ in oldest_first:
            if len(jobs) <= max_jobs:
                break
            del jobs[job_id]
            removed += 1
    return removed


@dataclass
class ApiContext:
    """All mutable per-app state the route groups share.

    The in-memory ``jobs`` registry is bounded: terminal jobs (``completed``,
    ``incomplete``, ``failed``) are evicted after
    ``FINISHED_JOB_RETENTION_SECONDS`` (30 minutes) and the map is capped at
    ``MAX_RETAINED_JOBS`` (200) entries, oldest terminal jobs first. Running
    jobs are never evicted. Callers prune with ``prune_jobs_locked`` while
    holding ``jobs_lock``.
    """

    pb_path: Path
    sqlite_path: Path
    uploads_root: Path
    cfg: RulebookSettings
    review_rate_limiter: SlidingWindowRateLimiter
    onboarding_rate_limiter: SlidingWindowRateLimiter
    llm_test_rate_limiter: SlidingWindowRateLimiter = field(
        default_factory=lambda: SlidingWindowRateLimiter(30, 3600)
    )
    llm_factory: Callable[[], LLMClient] | None = None
    triage_llm_factory: Callable[[], LLMClient | None] | None = None
    jobs_lock: threading.Lock = field(default_factory=threading.Lock)
    playbook_lock: threading.Lock = field(default_factory=threading.Lock)
    llm_settings_lock: threading.Lock = field(default_factory=threading.Lock)
    jobs: dict[str, dict[str, Any]] = field(default_factory=dict)
    _persisted_llm_settings: PersistedLLMSettings | None = field(
        default=None, init=False, repr=False
    )
    _llm_settings_loaded: bool = field(default=False, init=False, repr=False)

    @property
    def llm_settings_path(self) -> Path:
        return self.sqlite_path.parent / "llm_settings.json"

    def get_persisted_llm_settings(self) -> PersistedLLMSettings | None:
        with self.llm_settings_lock:
            if not self._llm_settings_loaded:
                self._persisted_llm_settings = load_llm_settings(self.llm_settings_path)
                self._llm_settings_loaded = True
            return self._persisted_llm_settings

    def set_persisted_llm_settings(self, persisted: PersistedLLMSettings) -> None:
        """Update the in-memory LLM settings cache; caller holds ``llm_settings_lock``."""
        self._persisted_llm_settings = persisted
        self._llm_settings_loaded = True

    def effective_settings(self) -> RulebookSettings:
        return merge_effective_settings(self.cfg, self.get_persisted_llm_settings())

    def prune_jobs_locked(self, now: datetime | None = None) -> int:
        """Evict expired and excess terminal jobs; caller holds ``jobs_lock``."""
        return prune_jobs(self.jobs, now or datetime.now(UTC))

    @contextmanager
    def open_db(self) -> Iterator[RulebookDB]:
        db = RulebookDB(self.sqlite_path)
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def playbook_write(self) -> Iterator[None]:
        """Serialize a Playbook mutation in this process and across processes.

        ``playbook_lock`` covers API threads; the adjacent lock file adds a
        cross-process guard so a Drive watch process cannot save a stale
        copy over an API edit.
        """
        with self.playbook_lock, playbook_write_lock(self.pb_path).hold():
            yield

    def make_llm(self) -> LLMClient:
        if self.llm_factory is not None:
            return self.llm_factory()
        return create_llm_client(self.effective_settings())

    def make_triage_llm(self) -> LLMClient | None:
        if self.triage_llm_factory is not None:
            return self.triage_llm_factory()
        return create_triage_llm_client(self.effective_settings())

    def enforce_rate_limit(
        self,
        limiter: SlidingWindowRateLimiter,
        *,
        category: str,
        label: str,
        limit: int,
        client_id: str,
    ) -> None:
        retry_after = limiter.check(client_id)
        if retry_after is None:
            return
        retry_seconds = max(1, math.ceil(retry_after))
        # Counts and category only (WC-34): no client address, payload,
        # or filename reaches the logs.
        logger.warning(
            "rate limit exceeded",
            extra={
                "event": "rate_limit_exceeded",
                "category": category,
                "retry_after_seconds": retry_seconds,
            },
        )
        window = self.cfg.rate_limit_window_seconds
        window_label = (
            "hour" if window == 3600 else f"{window} second" if window == 1 else f"{window} seconds"
        )
        raise HTTPException(
            status_code=429,
            detail=(
                f"Too many {label} requests. Please wait about "
                f"{_format_wait(retry_after)} before trying again. "
                f"The limit is {limit} {label} request(s) per {window_label} "
                "from each client. There is no in-app daily spend cap; set a "
                "spend limit on your provider key."
            ),
            headers={"Retry-After": str(retry_seconds)},
        )
