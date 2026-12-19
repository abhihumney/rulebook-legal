"""Review upload, estimate, job, download, and feedback routes."""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any, Literal

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from rulebook.api.context import ApiContext
from rulebook.api.errors import (
    DOCX_PARSE_MESSAGE,
    detail_with_code,
    friendly_error,
)
from rulebook.api.helpers import (
    WordInlineFeedbackRequest,
    _build_review_steps,
    _client_id,
    _estimate_review_seconds,
    _load_or_default_playbook,
    _parse_optional_float,
    _parse_optional_int,
    _read_upload_capped,
    _remove_contained_dir,
    _resolve_ready_path,
    _safe_filename,
    _serialize_review_detail,
    _serialize_review_summary,
    _stream_upload_capped,
    _utc_now,
)
from rulebook.corpus.templates import (
    detect_silent_template_edits,
    match_document_to_templates,
)
from rulebook.drive.sync import parse_deal_value_from_filename
from rulebook.llm.client import LLMClient, estimate_cost_usd
from rulebook.logging_config import bind_correlation
from rulebook.models import (
    Playbook,
)
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.sanitizer import sanitize_docx
from rulebook.playbook.pr_engine import (
    maybe_auto_accept_prs,
)
from rulebook.review.feedback import (
    analyze_feedback,
    analyze_inline_feedback,
)
from rulebook.review.redline_agent import (
    TOC_LINE_RE,
    _match_rule_for_paragraph,
    review_document,
)

# Log records keep the pre-split logger name: log tooling and the
# WC-35 rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")


def _cleanup_failed_run_folder(ctx: ApiContext, folder: Path) -> bool:
    """Remove a failed review's staged folder when no saved manifest references it.

    Resolves the folder under ``ctx.uploads_root`` and refuses anything outside
    the root (or the root itself). A ``ReviewManifest`` row that points at a
    file inside the folder means the review already saved its DB row and
    generated outputs, so the folder is kept and stays downloadable.
    """
    root = ctx.uploads_root.resolve()
    try:
        resolved = folder.resolve()
    except OSError:
        return False
    if resolved == root or not resolved.is_relative_to(root):
        logger.warning(
            "refused to clean a failed run folder outside the uploads root",
            extra={"event": "run_folder_cleanup_refused_outside_root"},
        )
        return False
    if not resolved.exists():
        return False
    with ctx.open_db() as db:
        for manifest in db.list_manifests():
            for raw in (manifest.source_docx, manifest.output_docx):
                if not raw:
                    continue
                try:
                    referenced = Path(raw).resolve()
                except OSError:
                    continue
                if referenced.is_relative_to(resolved):
                    return False
    shutil.rmtree(resolved, ignore_errors=True)
    return not resolved.exists()


def build_reviews_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/reviews")
    def list_reviews() -> list[dict[str, Any]]:
        with ctx.open_db() as db:
            manifests = db.list_manifests()
            return [_serialize_review_summary(m, db, ctx.uploads_root) for m in manifests]

    @router.get("/api/reviews/{run_id}")
    def get_review_detail(run_id: str) -> dict[str, Any]:
        playbook = _load_or_default_playbook(ctx.pb_path)
        with ctx.open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")
            return _serialize_review_detail(manifest, db, ctx.uploads_root, playbook)

    @router.delete("/api/reviews/{run_id}")
    def delete_review(run_id: str) -> dict[str, Any]:
        """Delete a review and its generated files.

        Removes the uploaded agreement, generated ``.docx`` and manifest files,
        the manifest JSON / ready-doc copies, and the ``feedback_<run_id>``
        upload folder for this review, plus the manifest row and the
        ``ready_docx:<run_id>`` sync meta key. Folders are removed only when
        their resolved path is inside ``uploads_root`` and is not the root
        itself. Learned ``feedback_items`` and Playbook PRs derived from the
        review are kept because they feed the Living Playbook.
        """
        if "/" in run_id or "\\" in run_id or ".." in run_id:
            raise HTTPException(status_code=400, detail="Invalid review run id.")
        with ctx.open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")
            folders = [
                Path(manifest.source_docx).parent,
                Path(manifest.output_docx).parent,
                ctx.uploads_root / f"feedback_{run_id}",
            ]
            files_removed = False
            for folder in folders:
                if _remove_contained_dir(folder, ctx.uploads_root):
                    files_removed = True
            db.delete_sync_meta(f"ready_docx:{run_id}")
            db.delete_manifest(run_id)
        return {"deleted": run_id, "files_removed": files_removed}

    @router.post("/api/reviews/estimate")
    async def estimate_review(
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
    ) -> dict[str, Any]:
        filename = _safe_filename(file.filename)
        if Path(filename).suffix.lower() != ".docx":
            raise HTTPException(
                status_code=400, detail="Only .docx files are supported for surgical redlining."
            )
        parsed_value = _parse_optional_float(deal_value)
        fname_value, customer_stem = parse_deal_value_from_filename(filename)
        resolved_value = parsed_value if parsed_value is not None else fname_value
        parsed_max_clauses = _parse_optional_int(max_clauses)

        playbook = _load_or_default_playbook(ctx.pb_path)
        raw_bytes = await _read_upload_capped(file, filename, ctx.cfg.max_upload_bytes)
        with tempfile.TemporaryDirectory() as td:
            tmp_docx = Path(td) / filename
            tmp_docx.write_bytes(raw_bytes)
            try:
                doc = parse_docx(tmp_docx)
            except Exception as exc:  # noqa: BLE001 - report any unreadable upload as a plain-English 400
                logger.warning(
                    "review estimate parse failed",
                    extra={
                        "event": "review_estimate_parse_failed",
                        "error_type": type(exc).__name__,
                    },
                )
                raise HTTPException(
                    status_code=400,
                    detail=detail_with_code(DOCX_PARSE_MESSAGE, "invalid_document"),
                ) from exc

        with ctx.open_db() as db:
            templates = db.list_templates()

        matched_tpl, tpl_sim = match_document_to_templates(doc, templates)
        if paper_type == "auto":
            detected_paper = (
                "our_paper"
                if (matched_tpl is not None or len(doc.tracked_changes) > 0)
                else "customer_paper"
            )
        else:
            detected_paper = paper_type

        matched_clauses = 0
        unmatched_substantive = 0
        matched_by_topic: dict[str, int] = {}
        if detected_paper == "our_paper":
            marked = [
                p
                for p in doc.paragraphs
                if (p.tracked_changes or p.comments)
                and len((p.text_accepted or p.text_original).strip()) >= 25
                and not TOC_LINE_RE.search(p.text_accepted or p.text_original)
            ]
            if not marked and matched_tpl is not None:
                silent = detect_silent_template_edits(doc, matched_tpl)
                matched_clauses = len(silent)
            else:
                matched_clauses = len(marked)
        else:
            for p in doc.paragraphs:
                txt = p.text_accepted.strip()
                if len(txt) < 60 or TOC_LINE_RE.search(txt):
                    continue
                matched_rule = _match_rule_for_paragraph(
                    txt, p.heading, playbook, parent_heading=p.parent_heading
                )
                if matched_rule is not None:
                    matched_clauses += 1
                    matched_by_topic[matched_rule.clause_id] = (
                        matched_by_topic.get(matched_rule.clause_id, 0) + 1
                    )
                else:
                    unmatched_substantive += 1

        if matched_clauses == 0 and unmatched_substantive > 0:
            est_clauses = min(unmatched_substantive, 40)
        else:
            est_clauses = matched_clauses + min(unmatched_substantive, 25)
        if parsed_max_clauses is not None and parsed_max_clauses > 0:
            est_clauses = min(est_clauses, parsed_max_clauses)

        # Realistic pre-flight estimate: PartyRoleMap (1) + triage chunks + topic batches + Gate 5 Readability QA
        triage_calls = (
            (unmatched_substantive + 34) // 35
            if detected_paper == "customer_paper" and unmatched_substantive
            else 0
        )
        if detected_paper == "customer_paper":
            if parsed_max_clauses is not None and parsed_max_clauses > 0:
                eval_calls = min(
                    est_clauses,
                    max(1, len(matched_by_topic) if matched_by_topic else min(est_clauses, 6)),
                )
            else:
                topic_batches = sum((cnt + 7) // 8 for cnt in matched_by_topic.values())
                rescued_batches = (
                    (min(unmatched_substantive, 25) + 7) // 8 if unmatched_substantive > 0 else 0
                )
                eval_calls = max(1, topic_batches + rescued_batches)
        else:
            if parsed_max_clauses is not None and parsed_max_clauses > 0 and est_clauses <= 8:
                eval_calls = min(est_clauses, 6)
            else:
                eval_calls = max(1, (est_clauses + 7) // 8) if est_clauses > 0 else 1

        qa_calls = max(1, (max(1, est_clauses // 3) + 14) // 15) if est_clauses > 0 else 0
        cross_calls = 1 if est_clauses >= 2 else 0
        est_calls = 1 + triage_calls + eval_calls + qa_calls + cross_calls
        est_prompt_tokens = est_calls * 3400
        est_completion_tokens = est_calls * 1200
        eff = ctx.effective_settings()
        est_cost, cost_source = estimate_cost_usd(
            eff.provider, eff.model, est_prompt_tokens, est_completion_tokens
        )
        if cost_source == "unknown" and est_cost == 0.0:
            # Conservative fallback estimate when model is not in pricing table
            est_cost = round(est_calls * 0.015, 4)

        est_sec_min, est_sec_max = _estimate_review_seconds(
            triage_calls,
            eval_calls,
            qa_calls,
            cross_calls,
            has_audit=(detected_paper == "customer_paper" and len(doc.paragraphs) >= 6),
        )

        return {
            "filename": filename,
            "customer_ready_filename": f"{customer_stem}_Customer_Ready.docx",
            "deal_value": resolved_value,
            "detected_paper_type": detected_paper,
            "matched_template": matched_tpl.name if matched_tpl else "",
            "template_similarity": tpl_sim,
            "paragraph_count": len(doc.paragraphs),
            "estimated_clauses": est_clauses,
            "estimated_calls": est_calls,
            "estimated_cost_usd": round(est_cost, 4),
            "estimated_seconds_min": est_sec_min,
            "estimated_seconds_max": est_sec_max,
        }

    async def _prepare_review_job(
        file: UploadFile,
        deal_value: str,
        max_clauses: str,
        client_id: str,
    ) -> tuple[Playbook, Path, Path, Path, float | None, int | None]:
        filename = _safe_filename(file.filename)
        if Path(filename).suffix.lower() != ".docx":
            raise HTTPException(
                status_code=400, detail="Only .docx files are supported for surgical redlining."
            )

        playbook = _load_or_default_playbook(ctx.pb_path)
        if not playbook.rules:
            raise HTTPException(
                status_code=400,
                detail="Playbook has 0 rules. Add rules or upload/mine a playbook before reviewing.",
            )

        parsed_value = _parse_optional_float(deal_value)
        fname_value, customer_stem = parse_deal_value_from_filename(filename)
        resolved_value = parsed_value if parsed_value is not None else fname_value
        parsed_max_clauses = _parse_optional_int(max_clauses)

        # Rate limit (WC-35) before the upload is streamed to disk, bounding
        # how many review jobs one client can start per window across both
        # the async (/start) and sync (/upload) entry points.
        ctx.enforce_rate_limit(
            ctx.review_rate_limiter,
            category="review",
            label="review",
            limit=ctx.cfg.rate_limit_reviews,
            client_id=client_id,
        )

        run_folder = ctx.uploads_root / f"run_{uuid.uuid4().hex[:10]}"
        run_folder.mkdir(parents=True, exist_ok=True)
        in_path = run_folder / filename
        try:
            await _stream_upload_capped(file, in_path, filename, ctx.cfg.max_upload_bytes)
        except Exception:
            _cleanup_failed_run_folder(ctx, run_folder)
            raise

        stem = Path(filename).stem
        out_path = run_folder / f"{stem}_AI_v1.docx"
        ready_path = run_folder / f"{customer_stem}_Customer_Ready.docx"
        return playbook, in_path, out_path, ready_path, resolved_value, parsed_max_clauses

    def _run_review_pipeline(
        playbook: Playbook,
        in_path: Path,
        out_path: Path,
        ready_path: Path,
        llm: LLMClient,
        triage_llm: LLMClient | None,
        resolved_value: float | None,
        paper_type: Literal["auto", "customer_paper", "our_paper"],
        parsed_max_clauses: int | None,
        progress_callback: Any | None = None,
        on_batch_edits: Any | None = None,
    ) -> dict[str, Any]:
        with ctx.open_db() as db:
            company_profile = db.get_company_profile()
            manifest = review_document(
                str(in_path),
                str(out_path),
                playbook,
                llm,
                db=db,
                company_profile=company_profile,
                deal_value=resolved_value,
                paper_type=paper_type,
                triage_llm_client=triage_llm,
                max_diff_ratio=ctx.cfg.max_diff_ratio,
                author=ctx.cfg.agent_author,
                max_clauses=parsed_max_clauses,
                progress_callback=progress_callback,
                on_batch_edits=on_batch_edits,
                invariant_policy=ctx.cfg.invariant_policy,
                max_edits_per_10k_words=ctx.cfg.max_edits_per_10k_words,
            )
            if progress_callback is not None:
                with suppress(Exception):
                    progress_callback(98, "Preparing clean customer copy…")
            sanitize_docx(
                out_path,
                ready_path,
                agent_author=ctx.cfg.agent_author,
                target_author=ctx.cfg.company_author,
            )
            out_path.with_suffix(".manifest.json").write_text(
                manifest.model_dump_json(indent=2), encoding="utf-8"
            )
            db.set_sync_meta(f"ready_docx:{manifest.run_id}", str(ready_path))
            return _serialize_review_detail(manifest, db, ctx.uploads_root, playbook)

    @router.post("/api/reviews/upload")
    async def upload_and_review(
        request: Request,
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
    ) -> Any:
        prepared = await _prepare_review_job(file, deal_value, max_clauses, _client_id(request))
        playbook, in_path, out_path, ready_path, resolved_value, parsed_max_clauses = prepared

        try:
            llm = ctx.make_llm()
            triage_llm = ctx.make_triage_llm()
        except Exception as exc:
            _cleanup_failed_run_folder(ctx, in_path.parent)
            message, code = friendly_error(
                exc,
                fallback=(
                    "Could not configure the model provider. Check the server LLM settings, "
                    "then try again."
                ),
                fallback_code="llm_config_error",
            )
            logger.warning(
                "review LLM configuration failed",
                extra={
                    "event": "review_llm_config_failed",
                    "error_type": type(exc).__name__,
                    "error_code": code,
                },
            )
            raise HTTPException(status_code=400, detail=detail_with_code(message, code)) from exc

        try:
            return await run_in_threadpool(
                _run_review_pipeline,
                playbook,
                in_path,
                out_path,
                ready_path,
                llm,
                triage_llm,
                resolved_value,
                paper_type,
                parsed_max_clauses,
            )
        except Exception as exc:
            _cleanup_failed_run_folder(ctx, in_path.parent)
            message, code = friendly_error(
                exc,
                fallback=(
                    "Contract review failed. Check the server logs for the error code, "
                    "then try again."
                ),
                fallback_code="review_failed",
            )
            is_parse_error = code == "invalid_document"
            logger.warning(
                "review parse failed" if is_parse_error else "review failed",
                extra={
                    "event": "review_parse_failed" if is_parse_error else "review_failed",
                    "error_type": type(exc).__name__,
                    "error_code": code,
                },
            )
            status_code = 400 if code in {"invalid_document", "llm_not_configured"} else 500
            raise HTTPException(
                status_code=status_code, detail=detail_with_code(message, code)
            ) from exc

    @router.post("/api/reviews/start", status_code=202)
    async def start_review_job(
        request: Request,
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
    ) -> Any:
        prepared = await _prepare_review_job(file, deal_value, max_clauses, _client_id(request))
        playbook, in_path, out_path, ready_path, resolved_value, parsed_max_clauses = prepared

        try:
            llm = ctx.make_llm()
            triage_llm = ctx.make_triage_llm()
        except Exception as exc:
            _cleanup_failed_run_folder(ctx, in_path.parent)
            message, code = friendly_error(
                exc,
                fallback=(
                    "Could not configure the model provider. Check the server LLM settings, "
                    "then try again."
                ),
                fallback_code="llm_config_error",
            )
            logger.warning(
                "review LLM configuration failed",
                extra={
                    "event": "review_llm_config_failed",
                    "error_type": type(exc).__name__,
                    "error_code": code,
                },
            )
            raise HTTPException(status_code=400, detail=detail_with_code(message, code)) from exc

        job_id = f"job-{uuid.uuid4().hex[:10]}"
        started_at = _utc_now()
        initial_steps = _build_review_steps(2, "Starting review…")
        with ctx.jobs_lock:
            ctx.prune_jobs_locked()
            ctx.jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "filename": in_path.name,
                "stage": "Starting review…",
                "progress_pct": 2,
                "steps": initial_steps,
                "live_edits": [],
                "live_edit_count": 0,
                "started_at": started_at,
                "completed_at": "",
                "run_id": "",
                "detail": None,
                "error": "",
                "error_code": "",
            }

        # Counts and IDs only (WC-34): the uploaded filename can carry
        # real deal or party names and must never reach the logs.
        logger.info(
            "review job started",
            extra={"job_id": job_id, "event": "review_job_started"},
        )

        def _on_progress(pct: int, stage: str) -> None:
            with ctx.jobs_lock:
                job = ctx.jobs.get(job_id)
                if job is None:
                    return
                cur = int(job.get("progress_pct", 0))
                job["progress_pct"] = max(cur, min(99, int(pct)))
                if stage:
                    job["stage"] = stage
                job["steps"] = _build_review_steps(
                    int(job["progress_pct"]),
                    str(job["stage"]),
                    live_edit_count=int(job.get("live_edit_count", 0)),
                )

        def _on_batch_edits(batch_edits: list[Any]) -> None:
            previews = [
                {
                    "paragraph_index": int(e.paragraph_index),
                    "section": str(e.section or ""),
                    "clause_id": str(e.clause_id or ""),
                    "risk_level": str(e.risk_level),
                    "target_span": str(e.target_span or ""),
                    "replacement_span": str(e.replacement_span or ""),
                    "rationale": str(e.rationale or ""),
                    "external_comment": str(e.external_comment or ""),
                    "internal_comment": str(e.internal_comment or ""),
                }
                for e in batch_edits
            ]
            with ctx.jobs_lock:
                job = ctx.jobs.get(job_id)
                if job is None:
                    return
                merged = list(job.get("live_edits", [])) + previews
                merged.sort(key=lambda item: int(item.get("paragraph_index", 0)))
                job["live_edits"] = merged
                job["live_edit_count"] = len(merged)
                job["steps"] = _build_review_steps(
                    int(job.get("progress_pct", 0)),
                    str(job.get("stage", "")),
                    live_edit_count=len(merged),
                )

        def _worker_body() -> None:
            try:
                detail = _run_review_pipeline(
                    playbook,
                    in_path,
                    out_path,
                    ready_path,
                    llm,
                    triage_llm,
                    resolved_value,
                    paper_type,
                    parsed_max_clauses,
                    progress_callback=_on_progress,
                    on_batch_edits=_on_batch_edits,
                )
                is_incomplete = (
                    detail.get("review_status") == "incomplete"
                    or int(detail.get("failed_batch_count") or 0) > 0
                )
                edit_cnt = int(detail.get("edit_count") or 0)
                with ctx.jobs_lock:
                    if is_incomplete:
                        completed_b = int(detail.get("completed_batches") or 0)
                        total_b = int(detail.get("total_batches") or 0)
                        pct = round(100 * completed_b / total_b) if total_b > 0 else 99
                        ctx.jobs[job_id]["status"] = "incomplete"
                        ctx.jobs[job_id]["stage"] = (
                            f"Incomplete ({completed_b} of {total_b} clause groups reviewed)"
                        )
                        ctx.jobs[job_id]["progress_pct"] = min(99, max(1, pct))
                        ctx.jobs[job_id]["steps"] = _build_review_steps(
                            100,
                            ctx.jobs[job_id]["stage"],
                            completed=True,
                            live_edit_count=edit_cnt,
                        )
                    else:
                        ctx.jobs[job_id]["status"] = "completed"
                        ctx.jobs[job_id]["stage"] = "Completed"
                        ctx.jobs[job_id]["progress_pct"] = 100
                        ctx.jobs[job_id]["steps"] = _build_review_steps(
                            100,
                            "Completed",
                            completed=True,
                            live_edit_count=edit_cnt,
                        )
                    ctx.jobs[job_id]["completed_at"] = _utc_now()
                    ctx.jobs[job_id]["run_id"] = str(detail.get("run_id", ""))
                    ctx.jobs[job_id]["detail"] = detail
                    ctx.prune_jobs_locked()
                logger.info(
                    "review job incomplete" if is_incomplete else "review job completed",
                    extra={
                        "job_id": job_id,
                        "run_id": str(detail.get("run_id", "")),
                        "event": "review_job_completed",
                        "status": "incomplete" if is_incomplete else "completed",
                        "edit_count": edit_cnt,
                        "failed_batches": int(detail.get("failed_batch_count") or 0),
                    },
                )
            except Exception as exc:  # noqa: BLE001 - job thread must record the failure in job state instead of propagating
                message, code = friendly_error(
                    exc,
                    fallback=(
                        "Contract review failed. Check the server logs for the error code, "
                        "then try again."
                    ),
                    fallback_code="review_failed",
                )
                with ctx.jobs_lock:
                    cur_pct = int(ctx.jobs[job_id].get("progress_pct", 0))
                    ctx.jobs[job_id]["status"] = "failed"
                    ctx.jobs[job_id]["stage"] = "Failed"
                    ctx.jobs[job_id]["steps"] = _build_review_steps(
                        cur_pct,
                        message[:120] or "Review failed",
                        failed=True,
                        live_edit_count=int(ctx.jobs[job_id].get("live_edit_count", 0)),
                    )
                    ctx.jobs[job_id]["completed_at"] = _utc_now()
                    ctx.jobs[job_id]["error"] = detail_with_code(message, code)
                    ctx.jobs[job_id]["error_code"] = code
                    ctx.prune_jobs_locked()
                # Error type and code only (WC-34): exception text can embed
                # provider or prompt fragments and stays out of logs.
                logger.warning(
                    "review job failed",
                    extra={
                        "job_id": job_id,
                        "event": "review_job_failed",
                        "error_type": type(exc).__name__,
                        "error_code": code,
                    },
                )
                _cleanup_failed_run_folder(ctx, in_path.parent)

        def _worker() -> None:
            with bind_correlation(job_id=job_id):
                _worker_body()

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

        return {
            "job_id": job_id,
            "status": "running",
            "filename": in_path.name,
            "stage": "Starting review…",
            "progress_pct": 2,
            "steps": initial_steps,
            "live_edits": [],
            "live_edit_count": 0,
            "started_at": started_at,
        }

    @router.get("/api/reviews/jobs/{job_id}")
    def get_review_job(job_id: str) -> dict[str, Any]:
        with ctx.jobs_lock:
            job = ctx.jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail=f"Review job not found: {job_id}")
            snap = dict(job)
            snap["steps"] = [dict(s) for s in job.get("steps", [])]
            snap["live_edits"] = [dict(e) for e in job.get("live_edits", [])]
            return snap

    @router.get("/api/reviews/{run_id}/download/{kind}")
    def download_review_artifact(
        run_id: str,
        kind: Literal["ai_v1", "customer_ready", "manifest"],
    ) -> FileResponse:
        with ctx.open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")

            ai_path = Path(manifest.output_docx)
            if kind == "ai_v1":
                if not ai_path.exists():
                    raise HTTPException(status_code=404, detail="AI_v1.docx file missing on disk.")
                return FileResponse(
                    path=ai_path,
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    filename=ai_path.name,
                )

            if kind == "manifest":
                m_path = ai_path.with_suffix(".manifest.json")
                if not m_path.exists():
                    m_path.parent.mkdir(parents=True, exist_ok=True)
                    m_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
                return FileResponse(
                    path=m_path,
                    media_type="application/json",
                    filename=m_path.name,
                )

            ready_path = _resolve_ready_path(manifest, db, ctx.uploads_root)
            if ready_path is None:
                if not ai_path.exists():
                    raise HTTPException(
                        status_code=404, detail="Cannot sanitize: AI_v1.docx file missing on disk."
                    )
                _, customer_stem = parse_deal_value_from_filename(Path(manifest.source_docx).name)
                ready_path = ai_path.parent / f"{customer_stem}_Customer_Ready.docx"
                sanitize_docx(
                    ai_path,
                    ready_path,
                    agent_author=ctx.cfg.agent_author,
                    target_author=ctx.cfg.company_author,
                )
                db.set_sync_meta(f"ready_docx:{run_id}", str(ready_path))

            return FileResponse(
                path=ready_path,
                media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                filename=ready_path.name,
            )

    def _resolve_manifest_docx(raw_path: str, run_id: str) -> Path | None:
        cand = Path(raw_path)
        if cand.exists():
            return cand
        name = cand.name
        if not name:
            return None
        for p in [
            ctx.uploads_root / run_id / name,
            ctx.uploads_root / name,
            *ctx.uploads_root.glob(f"*/{name}"),
        ]:
            if p.exists():
                return p
        return None

    @router.post("/api/reviews/{run_id}/feedback")
    async def upload_lawyer_feedback(
        run_id: str,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        filename = _safe_filename(file.filename, "Lawyer_v2.docx")
        if Path(filename).suffix.lower() != ".docx":
            raise HTTPException(status_code=400, detail="Lawyer_v2 must be a .docx file.")

        raw_bytes = await _read_upload_capped(file, filename, ctx.cfg.max_upload_bytes)
        with ctx.open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")
            # Server-generated run ids are 12-char uuid prefixes and never
            # contain path separators; reject any crafted stored id before it
            # reaches path construction below (WC-16, WC-14 CodeQL triage).
            if "/" in run_id or "\\" in run_id or ".." in run_id:
                raise HTTPException(status_code=400, detail="Invalid review run id.")
            orig_path = _resolve_manifest_docx(manifest.source_docx, run_id)
            ai_path = _resolve_manifest_docx(manifest.output_docx, run_id)
            if orig_path is None or ai_path is None:
                raise HTTPException(
                    status_code=400,
                    detail="Original or AI_v1 .docx file is missing on disk for this run.",
                )

            # Containment check (WC-16, deferred from WC-14 CodeQL triage): the
            # manifest lookup above already rejects unknown run ids, and this
            # resolved-path guard keeps even a crafted stored run id from
            # writing the feedback upload outside the uploads folder.
            fb_dir = (ctx.uploads_root / f"feedback_{run_id}").resolve()
            if not fb_dir.is_relative_to(ctx.uploads_root.resolve()):
                raise HTTPException(status_code=400, detail="Invalid review run id.")
            fb_dir.mkdir(parents=True, exist_ok=True)
            lawyer_path = fb_dir / filename
            lawyer_path.write_bytes(raw_bytes)

            with ctx.playbook_write():
                playbook = _load_or_default_playbook(ctx.pb_path)
                items, prs = analyze_feedback(
                    orig_path,
                    ai_path,
                    manifest,
                    lawyer_path,
                    playbook,
                    db=db,
                    deal_name=Path(manifest.source_docx).stem,
                    deal_value=manifest.deal_value,
                    repeat_threshold=ctx.cfg.pr_repeat_threshold,
                    run_id=run_id,
                )
                _, auto_accepted = maybe_auto_accept_prs(
                    playbook,
                    prs,
                    db,
                    playbook_path=ctx.pb_path if ctx.pb_path.exists() or playbook.rules else None,
                    threshold=ctx.cfg.pr_auto_accept_threshold,
                )
            logger.info(
                "lawyer feedback processed",
                extra={
                    "run_id": run_id,
                    "event": "feedback_processed",
                    "feedback_count": len(items),
                    "prs_generated": len(prs),
                },
            )
            return {
                "run_id": run_id,
                "feedback_count": len(items),
                "prs_generated": len(prs),
                "auto_accepted_count": len(auto_accepted),
                "pending_count": sum(1 for p in prs if p.status == "pending"),
                "prs": [p.model_dump(mode="json") for p in prs],
            }

    @router.post("/api/reviews/{run_id}/word-feedback")
    def submit_word_inline_feedback(
        run_id: str,
        payload: WordInlineFeedbackRequest,
    ) -> dict[str, Any]:
        with ctx.open_db() as db:
            manifest = db.get_manifest(run_id)
            if manifest is None:
                raise HTTPException(status_code=404, detail=f"Review run not found: {run_id}")
            with ctx.playbook_write():
                playbook = _load_or_default_playbook(ctx.pb_path)
                items, prs = analyze_inline_feedback(
                    manifest,
                    [e.model_dump() for e in payload.edits],
                    playbook,
                    db=db,
                    deal_name=payload.deal_name or Path(manifest.source_docx).stem,
                    deal_value=manifest.deal_value,
                    repeat_threshold=ctx.cfg.pr_repeat_threshold,
                    run_id=run_id,
                )
                _, auto_accepted = maybe_auto_accept_prs(
                    playbook,
                    prs,
                    db,
                    playbook_path=ctx.pb_path if ctx.pb_path.exists() or playbook.rules else None,
                    threshold=ctx.cfg.pr_auto_accept_threshold,
                )
            logger.info(
                "word feedback captured",
                extra={
                    "run_id": run_id,
                    "event": "word_feedback_captured",
                    "feedback_count": len(items),
                    "prs_generated": len(prs),
                },
            )
            return {
                "run_id": run_id,
                "captured_count": len(items),
                "prs_generated": len(prs),
                "auto_accepted_count": len(auto_accepted),
                "pending_count": sum(1 for p in prs if p.status == "pending"),
                "prs": [p.model_dump(mode="json") for p in prs],
            }

    return router
