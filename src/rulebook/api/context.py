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
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from rulebook.api.helpers import SlidingWindowRateLimiter, _format_wait
from rulebook.config import RulebookSettings
from rulebook.llm.client import LLMClient, create_llm_client, create_triage_llm_client
from rulebook.playbook.store import RulebookDB, playbook_write_lock

# Log records keep the pre-split logger name: log tooling and the WC-35
# rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")


@dataclass
class ApiContext:
    """All mutable per-app state the route groups share."""

    pb_path: Path
    sqlite_path: Path
    uploads_root: Path
    cfg: RulebookSettings
    review_rate_limiter: SlidingWindowRateLimiter
    onboarding_rate_limiter: SlidingWindowRateLimiter
    llm_factory: Callable[[], LLMClient] | None = None
    triage_llm_factory: Callable[[], LLMClient | None] | None = None
    jobs_lock: threading.Lock = field(default_factory=threading.Lock)
    playbook_lock: threading.Lock = field(default_factory=threading.Lock)
    jobs: dict[str, dict[str, Any]] = field(default_factory=dict)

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
        return create_llm_client(self.cfg)

    def make_triage_llm(self) -> LLMClient | None:
        if self.triage_llm_factory is not None:
            return self.triage_llm_factory()
        return create_triage_llm_client(self.cfg)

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
                "from each client. This limit is separate from the daily "
                "spend budget, which also applies to reviews."
            ),
            headers={"Retry-After": str(retry_seconds)},
        )
