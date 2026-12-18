# ADR-0002: In-memory review jobs

- Status: Accepted
- Date: 2026-12-11
- Related: [ADR-0001](0001-sqlite-store-and-scaling-ceiling.md),
  [ADR-0003](0003-thread-locked-playbook-writes.md),
  [Architecture](../architecture.md)

## Context

Reviews started through the web API (dashboard upload and the Word
taskpane) run asynchronously: the API accepts the upload, reports
progress, and serves the finished redline when the work completes.
Something has to hold the in-flight state (job id, stage, progress,
error) between the start request and the polling requests that follow.

That state lives on `ApiContext` in `src/rulebook/api/context.py`: a
plain `jobs` dict guarded by a `jobs_lock`, built once per application
in `create_app` (`src/rulebook/api/server.py`). Finished review
manifests are persisted separately in SQLite (`review_runs`, ADR-0001);
only the live progress registry is in memory.

## Decision

Keep the live job registry in memory in the API process. One API
process owns the jobs for one database (ADR-0001 ceiling): restarting
the process loses in-flight progress, and finished results remain
available because manifests persist in SQLite.

## Consequences

- No job table, queue, or worker-process infrastructure to operate in
  the local and single-container shapes. Local development and the
  Docker quickstart stay one process on the API side.
- A restart mid-review loses that review's progress; the operator
  retries the review. There is no resume-from-checkpoint promise.
- A second API replica would not see the first replica's jobs, so
  horizontal scaling of the API is explicitly out of shape until this
  decision is revisited together with ADR-0001 and ADR-0008.
- Tests can drive the full start/poll/finish flow in-process through
  `create_app` with the `$0` mock LLM client, with no queue to stub.

## Retention

Finished jobs (status `completed`, `incomplete`, or `failed`) are kept in
memory with a 30 minute TTL (`FINISHED_JOB_RETENTION_SECONDS = 1800`), and
the registry is capped at 200 entries (`MAX_RETAINED_JOBS = 200`). When the
cap is exceeded, the oldest terminal jobs by `completed_at` are evicted
first; running jobs are never removed. While a job is retained,
`GET /api/reviews/jobs/{job_id}` serves the full review detail from the
in-memory job. After the job is evicted (or after a server restart),
`GET /api/reviews/{run_id}` serves the review from SQLite, so finished
reviews remain available.

## Alternatives considered

- Persisting job rows in SQLite (and polling those): workable later,
  but it adds lifecycle cleanup (stale-row expiry, heartbeat semantics)
  for a single-process tool whose finished artifacts already persist.
  Revisit with the multi-instance trigger in ADR-0008.
- An external queue or worker service (for example Redis or RQ):
  rejected for now as operational weight with no current consumer; the
  CLI and Drive watch paths call the review core in-process and never
  used the registry.

## Revisit trigger

Revisit when a deployment runs more than one API process against one
deployment, when restart-loses-progress bites a pilot, or when reviews
need to outlive the API process (for example queued overnight runs).
Any successor must be decided with ADR-0001 and ADR-0008, not alone.
