"""Offline tests for in-memory job registry retention and eviction."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from rulebook.api.context import (
    FINISHED_JOB_RETENTION_SECONDS,
    MAX_RETAINED_JOBS,
    ApiContext,
    prune_jobs,
)
from rulebook.api.helpers import SlidingWindowRateLimiter
from rulebook.api.routers.onboarding import build_onboarding_router
from rulebook.config import RulebookSettings

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)


def _ts(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _job(status: str, completed_at: str = "", **extra: Any) -> dict[str, Any]:
    job: dict[str, Any] = {
        "job_id": "job",
        "status": status,
        "started_at": "",
        "completed_at": completed_at,
        "error": "",
    }
    job.update(extra)
    return job


def _build_context(tmp_path: Path) -> ApiContext:
    settings = RulebookSettings(_env_file=None)
    return ApiContext(
        pb_path=tmp_path / "playbook.yaml",
        sqlite_path=tmp_path / "rulebook.db",
        uploads_root=tmp_path / "uploads",
        cfg=settings,
        review_rate_limiter=SlidingWindowRateLimiter(
            settings.rate_limit_reviews, settings.rate_limit_window_seconds
        ),
        onboarding_rate_limiter=SlidingWindowRateLimiter(
            settings.rate_limit_onboarding, settings.rate_limit_window_seconds
        ),
    )


def test_prune_empty_registry_returns_zero() -> None:
    jobs: dict[str, dict[str, Any]] = {}
    assert prune_jobs(jobs, NOW) == 0
    assert jobs == {}


def test_prune_removes_old_terminal_jobs_for_every_terminal_status() -> None:
    old = _ts(NOW - timedelta(seconds=FINISHED_JOB_RETENTION_SECONDS + 1))
    fresh = _ts(NOW - timedelta(seconds=60))
    jobs = {
        "done": _job("completed", old),
        "partial": _job("incomplete", old),
        "broken": _job("failed", old),
        "fresh": _job("completed", fresh),
    }

    assert prune_jobs(jobs, NOW) == 3
    assert set(jobs) == {"fresh"}


def test_prune_keeps_fresh_terminal_jobs_and_exact_retention_boundary() -> None:
    boundary = _ts(NOW - timedelta(seconds=FINISHED_JOB_RETENTION_SECONDS))
    fresh = _ts(NOW - timedelta(seconds=10))
    jobs = {
        "boundary": _job("completed", boundary),
        "fresh": _job("incomplete", fresh),
        "failed-now": _job("failed", _ts(NOW)),
    }

    assert prune_jobs(jobs, NOW) == 0
    assert set(jobs) == {"boundary", "fresh", "failed-now"}


def test_prune_never_removes_running_jobs() -> None:
    old = _ts(NOW - timedelta(days=3))
    jobs = {
        "running-old": _job("running", old),
        "running-empty": _job("running", ""),
        "terminal-old": _job("completed", old),
    }

    assert prune_jobs(jobs, NOW) == 1
    assert set(jobs) == {"running-old", "running-empty"}


def test_prune_enforces_cap_by_evicting_oldest_terminal_jobs_first() -> None:
    base = NOW - timedelta(minutes=10)
    jobs: dict[str, dict[str, Any]] = {}
    for index in range(MAX_RETAINED_JOBS):
        job_id = f"done-{index:03d}"
        jobs[job_id] = _job("completed", _ts(base + timedelta(seconds=index)))

    # Exactly at the cap nothing is evicted.
    assert prune_jobs(jobs, NOW) == 0
    assert len(jobs) == MAX_RETAINED_JOBS

    # Running jobs are kept even when they are the oldest entries.
    running = _job("running", _ts(base - timedelta(days=30)))
    jobs["run-old"] = running
    assert prune_jobs(jobs, NOW) == 1
    assert len(jobs) == MAX_RETAINED_JOBS
    assert "run-old" in jobs
    assert "done-000" not in jobs

    # Five new terminal jobs push the map over the cap; the next five oldest
    # terminal jobs are evicted and the running job survives.
    for index in range(MAX_RETAINED_JOBS, MAX_RETAINED_JOBS + 5):
        job_id = f"done-{index:03d}"
        jobs[job_id] = _job("failed", _ts(base + timedelta(seconds=index)))

    assert prune_jobs(jobs, NOW) == 5
    assert len(jobs) == MAX_RETAINED_JOBS
    assert "run-old" in jobs
    for index in range(1, 6):
        assert f"done-{index:03d}" not in jobs
    for index in range(6, MAX_RETAINED_JOBS + 5):
        assert f"done-{index:03d}" in jobs


def test_prune_cap_evicts_terminal_jobs_with_unusable_timestamps_first() -> None:
    base = NOW - timedelta(minutes=10)
    jobs: dict[str, dict[str, Any]] = {
        "blank": _job("completed", ""),
        "malformed": _job("failed", "not-a-timestamp"),
    }
    for index in range(MAX_RETAINED_JOBS):
        jobs[f"done-{index:03d}"] = _job("completed", _ts(base + timedelta(seconds=index)))

    # Blank and malformed timestamps are not treated as expired by TTL, but
    # they sort as oldest when the cap needs to evict terminal entries.
    assert prune_jobs(jobs, NOW) == 2
    assert len(jobs) == MAX_RETAINED_JOBS
    assert "blank" not in jobs
    assert "malformed" not in jobs
    assert "done-000" in jobs


def test_prune_jobs_locked_prunes_the_context_registry(tmp_path: Path) -> None:
    ctx = _build_context(tmp_path)
    old = _ts(NOW - timedelta(seconds=FINISHED_JOB_RETENTION_SECONDS + 1))
    ctx.jobs["old"] = _job("completed", old)
    ctx.jobs["fresh"] = _job("completed", _ts(NOW))

    with ctx.jobs_lock:
        removed = ctx.prune_jobs_locked(now=NOW)

    assert removed == 1
    assert set(ctx.jobs) == {"fresh"}


def test_onboarding_job_creation_prunes_expired_jobs(tmp_path: Path) -> None:
    ctx = _build_context(tmp_path)
    old = _ts(datetime.now(UTC) - timedelta(seconds=FINISHED_JOB_RETENTION_SECONDS + 60))
    fresh = _ts(datetime.now(UTC))
    for index in range(5):
        ctx.jobs[f"old-{index}"] = _job("completed", old)
    ctx.jobs["fresh"] = _job("failed", fresh)

    app = FastAPI()
    app.include_router(build_onboarding_router(ctx))
    client = TestClient(app)
    response = client.post("/api/onboarding/start")
    assert response.status_code == 202
    new_job_id = response.json()["job_id"]

    with ctx.jobs_lock:
        for index in range(5):
            assert f"old-{index}" not in ctx.jobs
        assert "fresh" in ctx.jobs
        assert new_job_id in ctx.jobs

    # Wait for the background worker to finish writing its temp artifacts so
    # the test exits cleanly; this is not part of the retention timing.
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        with ctx.jobs_lock:
            status = ctx.jobs.get(new_job_id, {}).get("status")
        if status != "running":
            break
        time.sleep(0.01)
    with ctx.jobs_lock:
        assert ctx.jobs[new_job_id]["status"] == "completed"
        assert "fresh" in ctx.jobs
