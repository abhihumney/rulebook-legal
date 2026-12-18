"""Onboarding and company-profile routes."""

from __future__ import annotations

import json
import logging
import shutil
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, cast

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from starlette.concurrency import run_in_threadpool

from rulebook.api.context import ApiContext
from rulebook.api.errors import detail_with_code, friendly_error
from rulebook.api.helpers import (
    ProfileUpdateRequest,
    _client_id,
    _load_or_default_playbook,
    _parse_bool,
    _read_upload_capped,
    _safe_filename,
    _unlink_contained_upload,
    _utc_now,
)
from rulebook.corpus.onboarding import (
    determine_onboarding_tier,
    guess_doc_kind,
    ingest_onboarding_documents,
)
from rulebook.llm.client import (
    LLMClient,
)
from rulebook.logging_config import bind_correlation
from rulebook.models import (
    CompanyProfile,
)
from rulebook.playbook.baseline import apply_profile_to_playbook
from rulebook.playbook.store import save_playbook

# Log records keep the pre-split logger name: log tooling and the
# WC-35 rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")


def build_onboarding_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    # 5-Minute Customer Onboarding & Company Profile Endpoints
    # ------------------------------------------------------------------

    def _parse_onboarding_inputs(
        profile_json: str,
        file_kinds_json: str,
    ) -> tuple[CompanyProfile, dict[str, Literal["template", "deal"]]]:
        with ctx.open_db() as db:
            existing_profile = db.get_company_profile()
        if profile_json.strip():
            try:
                raw_obj = json.loads(profile_json)
                profile = CompanyProfile.model_validate(raw_obj)
            except Exception as exc:
                raise HTTPException(
                    status_code=400, detail=f"Invalid company profile payload: {exc}"
                ) from exc
        else:
            profile = existing_profile or CompanyProfile()

        parsed_kinds: dict[str, Literal["template", "deal"]] = {}
        if file_kinds_json.strip():
            try:
                raw_kinds = json.loads(file_kinds_json)
                if isinstance(raw_kinds, dict):
                    for k, v in raw_kinds.items():
                        if v in {"template", "deal"}:
                            parsed_kinds[str(k)] = v
            except Exception as exc:
                raise HTTPException(
                    status_code=400, detail=f"Invalid file_kinds_json payload: {exc}"
                ) from exc
        return profile, parsed_kinds

    async def _stage_onboarding_files(
        files: list[UploadFile],
        file_kinds: dict[str, Literal["template", "deal"]],
        client_id: str,
    ) -> list[tuple[Path, str, Literal["template", "deal"]]]:
        staged: list[tuple[Path, str, Literal["template", "deal"]]] = []
        if not files:
            return staged
        if len(files) > ctx.cfg.max_upload_files:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Too many files in one upload ({len(files)}). "
                    f"The maximum is {ctx.cfg.max_upload_files} files per request. "
                    "Please split the upload into smaller batches."
                ),
            )
        # Rate limit (WC-35) once a batch is actually staged: the
        # count cap above runs first, and a profile-only onboarding
        # (no files) stages nothing and is not limited. Counting here
        # covers both onboarding entry points (async /start and sync
        # /complete) before any file is read from the request.
        ctx.enforce_rate_limit(
            ctx.onboarding_rate_limiter,
            category="onboarding",
            label="onboarding",
            limit=ctx.cfg.rate_limit_onboarding,
            client_id=client_id,
        )

        ob_dir = ctx.uploads_root / "onboarding" / f"batch_{uuid.uuid4().hex[:8]}"
        ob_dir.mkdir(parents=True, exist_ok=True)
        try:
            for uf in files:
                orig_name = _safe_filename(uf.filename, "")
                if not orig_name:
                    continue
                ext = Path(orig_name).suffix.lower()
                if ext not in {".docx", ".pdf"}:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Unsupported file '{orig_name}'. "
                            "Only .docx and .pdf files are supported."
                        ),
                    )
                content = await _read_upload_capped(uf, orig_name, ctx.cfg.max_upload_bytes)
                if not content:
                    continue
                dest = ob_dir / f"{uuid.uuid4().hex[:6]}_{orig_name}"
                dest.write_bytes(content)
                kind = file_kinds.get(orig_name) or guess_doc_kind(orig_name)
                staged.append((dest, orig_name, kind))
        except HTTPException:
            shutil.rmtree(ob_dir, ignore_errors=True)
            raise
        return staged

    def _run_onboarding_pipeline(
        profile: CompanyProfile,
        staged_files: list[tuple[Path, str, Literal["template", "deal"]]],
        playbook_mode: Literal["merge", "replace"],
        use_ai_mining: bool,
        llm: LLMClient | None,
        progress_callback: Callable[[int, str], None] | None = None,
    ) -> dict[str, Any]:
        with ctx.playbook_write():
            existing_pb = _load_or_default_playbook(ctx.pb_path)
            base_pb, apply_stats = apply_profile_to_playbook(
                existing_pb if existing_pb.rules else None,
                profile,
                mode=playbook_mode,
            )
            with ctx.open_db() as db:
                final_pb, ingest_stats = ingest_onboarding_documents(
                    staged_files,
                    base_pb,
                    profile,
                    db,
                    use_ai_mining=use_ai_mining,
                    llm_client=llm,
                    progress_callback=progress_callback,
                )
                save_playbook(final_pb, ctx.pb_path)
                saved_profile = db.get_company_profile() or profile
                all_docs = db.list_onboarding_docs()
            return {
                "profile": saved_profile.model_dump(mode="json"),
                "tier": saved_profile.onboarding_tier,
                "playbook_name": final_pb.name,
                "playbook_rule_count": len(final_pb.rules),
                "stats": {**apply_stats, **ingest_stats},
                "docs": [d.model_dump(mode="json") for d in all_docs],
                "preview_rules": [
                    {
                        "clause_id": r.clause_id,
                        "title": r.title,
                        "lock_state": r.lock_state,
                        "preferred_position": r.preferred_position,
                        "standard_language": r.standard_language,
                        "precedents_count": len(r.precedents),
                        "exemplars_count": len(r.surgical_exemplars),
                        "fallbacks_count": len(r.acceptable_range),
                    }
                    for r in final_pb.rules
                ],
            }

    @router.get("/api/onboarding/profile")
    def get_onboarding_profile() -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        with ctx.open_db() as db:
            stored = db.get_company_profile()
            docs = db.list_onboarding_docs()
        profile = stored or CompanyProfile(our_role=playbook.our_role)
        return {
            "configured": stored is not None,
            "profile": profile.model_dump(mode="json"),
            "docs": [d.model_dump(mode="json") for d in docs],
            "playbook_rule_count": len(playbook.rules),
        }

    @router.put("/api/onboarding/profile")
    def put_onboarding_profile(payload: ProfileUpdateRequest) -> dict[str, Any]:
        profile_data = payload.model_dump(exclude={"apply_to_playbook", "playbook_mode"})
        profile = CompanyProfile.model_validate(
            {
                **profile_data,
                "updated_at": _utc_now(),
            }
        )
        with ctx.playbook_write(), ctx.open_db() as db:
            existing_stored = db.get_company_profile()
            docs = db.list_onboarding_docs()
            if not profile.onboarding_completed and existing_stored is not None:
                profile.onboarding_completed = existing_stored.onboarding_completed
            if profile.onboarding_tier == "none":
                profile.onboarding_tier = (
                    existing_stored.onboarding_tier
                    if existing_stored and existing_stored.onboarding_tier != "none"
                    else determine_onboarding_tier(len(docs))
                )
            profile.uploaded_docs_count = len(docs)
            db.save_company_profile(profile)

            playbook_summary: dict[str, int] = {}
            if payload.apply_to_playbook:
                existing_pb = _load_or_default_playbook(ctx.pb_path)
                updated_pb, playbook_summary = apply_profile_to_playbook(
                    existing_pb if existing_pb.rules else None,
                    profile,
                    mode=payload.playbook_mode,
                )
                save_playbook(updated_pb, ctx.pb_path)
                db.index_playbook_precedents(updated_pb)
                if not profile.onboarding_completed:
                    profile.onboarding_completed = True
                    db.save_company_profile(profile)
            else:
                updated_pb = _load_or_default_playbook(ctx.pb_path)

        return {
            "profile": profile.model_dump(mode="json"),
            "playbook_rule_count": len(updated_pb.rules),
            "playbook_summary": playbook_summary,
        }

    @router.post("/api/onboarding/complete")
    async def post_onboarding_complete(
        request: Request,
        profile_json: str = Form(""),
        files: list[UploadFile] = File(default=[]),
        file_kinds_json: str = Form("{}"),
        playbook_mode: Literal["merge", "replace"] = Form("merge"),
        use_ai_mining: str = Form("false"),
    ) -> dict[str, Any]:
        profile, file_kinds = _parse_onboarding_inputs(profile_json, file_kinds_json)
        staged = await _stage_onboarding_files(files, file_kinds, _client_id(request))
        want_ai = _parse_bool(use_ai_mining)
        llm: LLMClient | None = None
        if want_ai and staged:
            try:
                llm = ctx.make_llm()
            except Exception as exc:
                message, code = friendly_error(
                    exc,
                    fallback=(
                        "Could not configure the model provider. Check the server LLM settings, "
                        "then try again."
                    ),
                    fallback_code="llm_config_error",
                )
                logger.warning(
                    "onboarding LLM configuration failed",
                    extra={
                        "event": "onboarding_llm_config_failed",
                        "error_type": type(exc).__name__,
                        "error_code": code,
                    },
                )
                raise HTTPException(
                    status_code=400, detail=detail_with_code(message, code)
                ) from exc

        return cast(
            dict[str, Any],
            await run_in_threadpool(
                _run_onboarding_pipeline,
                profile,
                staged,
                playbook_mode,
                want_ai,
                llm,
            ),
        )

    @router.post("/api/onboarding/start", status_code=202)
    async def post_onboarding_start(
        request: Request,
        profile_json: str = Form(""),
        files: list[UploadFile] = File(default=[]),
        file_kinds_json: str = Form("{}"),
        playbook_mode: Literal["merge", "replace"] = Form("merge"),
        use_ai_mining: str = Form("false"),
    ) -> dict[str, Any]:
        profile, file_kinds = _parse_onboarding_inputs(profile_json, file_kinds_json)
        staged = await _stage_onboarding_files(files, file_kinds, _client_id(request))
        want_ai = _parse_bool(use_ai_mining)
        llm: LLMClient | None = None
        if want_ai and staged:
            try:
                llm = ctx.make_llm()
            except Exception as exc:
                message, code = friendly_error(
                    exc,
                    fallback=(
                        "Could not configure the model provider. Check the server LLM settings, "
                        "then try again."
                    ),
                    fallback_code="llm_config_error",
                )
                logger.warning(
                    "onboarding LLM configuration failed",
                    extra={
                        "event": "onboarding_llm_config_failed",
                        "error_type": type(exc).__name__,
                        "error_code": code,
                    },
                )
                raise HTTPException(
                    status_code=400, detail=detail_with_code(message, code)
                ) from exc

        job_id = f"ob-{uuid.uuid4().hex[:10]}"
        started_at = _utc_now()
        with ctx.jobs_lock:
            ctx.prune_jobs_locked()
            ctx.jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "stage": "Starting Playbook setup…",
                "progress_pct": 5,
                "started_at": started_at,
                "completed_at": "",
                "result": None,
                "error": "",
                "error_code": "",
            }

        logger.info(
            "onboarding job started",
            extra={"job_id": job_id, "event": "onboarding_job_started"},
        )

        def _on_progress(pct: int, stage: str) -> None:
            with ctx.jobs_lock:
                job = ctx.jobs.get(job_id)
                if job is None:
                    return
                job["progress_pct"] = max(int(job.get("progress_pct", 0)), min(99, int(pct)))
                if stage:
                    job["stage"] = stage

        def _worker_body() -> None:
            try:
                res = _run_onboarding_pipeline(
                    profile,
                    staged,
                    playbook_mode,
                    want_ai,
                    llm,
                    progress_callback=_on_progress,
                )
                with ctx.jobs_lock:
                    ctx.jobs[job_id]["status"] = "completed"
                    ctx.jobs[job_id]["stage"] = "Playbook ready"
                    ctx.jobs[job_id]["progress_pct"] = 100
                    ctx.jobs[job_id]["completed_at"] = _utc_now()
                    ctx.jobs[job_id]["result"] = res
                    ctx.prune_jobs_locked()
                logger.info(
                    "onboarding job completed",
                    extra={"job_id": job_id, "event": "onboarding_job_completed"},
                )
            except Exception as exc:  # noqa: BLE001 - job thread must record the failure in job state instead of propagating
                message, code = friendly_error(
                    exc,
                    fallback=(
                        "Playbook setup failed. Check the server logs for the error code, "
                        "then try again."
                    ),
                    fallback_code="onboarding_failed",
                )
                with ctx.jobs_lock:
                    ctx.jobs[job_id]["status"] = "failed"
                    ctx.jobs[job_id]["stage"] = "Failed"
                    ctx.jobs[job_id]["completed_at"] = _utc_now()
                    ctx.jobs[job_id]["error"] = detail_with_code(message, code)
                    ctx.jobs[job_id]["error_code"] = code
                    ctx.prune_jobs_locked()
                # Error type and code only (WC-34): exception text can embed
                # provider or prompt fragments and stays out of logs.
                logger.warning(
                    "onboarding job failed",
                    extra={
                        "job_id": job_id,
                        "event": "onboarding_job_failed",
                        "error_type": type(exc).__name__,
                        "error_code": code,
                    },
                )

        def _worker() -> None:
            with bind_correlation(job_id=job_id):
                _worker_body()

        threading.Thread(target=_worker, daemon=True).start()
        return {
            "job_id": job_id,
            "status": "running",
            "stage": "Starting Playbook setup…",
            "progress_pct": 5,
            "started_at": started_at,
        }

    @router.get("/api/onboarding/jobs/{job_id}")
    def get_onboarding_job(job_id: str) -> dict[str, Any]:
        with ctx.jobs_lock:
            job = ctx.jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail=f"Onboarding job not found: {job_id}")
            return dict(job)

    @router.get("/api/onboarding/docs")
    def list_onboarding_docs() -> list[dict[str, Any]]:
        with ctx.open_db() as db:
            return [d.model_dump(mode="json") for d in db.list_onboarding_docs()]

    @router.delete("/api/onboarding/docs/{doc_id}")
    def delete_onboarding_doc(doc_id: str) -> dict[str, Any]:
        with ctx.playbook_write(), ctx.open_db() as db:
            doc = db.get_onboarding_doc(doc_id)
            if doc is None:
                raise HTTPException(
                    status_code=404, detail=f"Onboarding document not found: {doc_id}"
                )
            file_removed = _unlink_contained_upload(doc.local_path, ctx.uploads_root)
            deleted = db.delete_onboarding_doc(doc_id)
            if not deleted:
                raise HTTPException(
                    status_code=404, detail=f"Onboarding document not found: {doc_id}"
                )
            remaining = db.list_onboarding_docs()
            profile = db.get_company_profile()
            if profile is not None:
                profile.uploaded_docs_count = len(remaining)
                profile.onboarding_tier = determine_onboarding_tier(len(remaining))
                db.save_company_profile(profile)
        return {
            "deleted": doc_id,
            "remaining_count": len(remaining),
            "file_removed": file_removed,
        }

    return router
