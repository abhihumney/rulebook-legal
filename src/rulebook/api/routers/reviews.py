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
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from rulebook.api.context import ApiContext
from rulebook.api.helpers import (
    WordInlineFeedbackRequest,
    _budget_snapshot,
    _build_review_steps,
    _client_id,
    _estimate_review_seconds,
    _load_or_default_playbook,
    _parse_bool,
    _parse_optional_float,
    _parse_optional_int,
    _read_upload_capped,
    _resolve_ready_path,
    _safe_filename,
    _serialize_review_detail,
    _serialize_review_summary,
    _stream_upload_capped,
    _utc_now,
)
from rulebook.budget import (
    estimate_cost_with_settings,
    model_pricing_known,
    release_reservation,
    reserve_budget,
    settle_reservation,
    usage_cost_usd,
)
from rulebook.config import RulebookSettings
from rulebook.corpus.templates import (
    detect_silent_template_edits,
    match_document_to_templates,
)
from rulebook.drive.sync import parse_deal_value_from_filename
from rulebook.llm.client import LLMClient, usage_delta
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


def _substantive_paragraph_count(doc: Any) -> int:
    count = 0
    for paragraph in doc.paragraphs:
        text = paragraph.text_accepted.strip()
        if len(text) >= 60 and not TOC_LINE_RE.search(text):
            count += 1
    return count


def estimate_review_reservation_usd(
    docx_path: Path,
    settings: RulebookSettings,
    parsed_max_clauses: int | None = None,
) -> tuple[float, str]:
    """Conservative pre-flight reservation for one review run.

    The exact pipeline call count depends on routing and triage; this
    estimate deliberately assumes the customer-paper worst case (one
    evaluation call per clause) so a run is held to at least its expected
    cost. Settlement replaces it with the actual manifest usage.
    """
    doc = parse_docx(docx_path)
    substantive = _substantive_paragraph_count(doc)
    est_clauses = min(substantive, 40)
    if parsed_max_clauses is not None and parsed_max_clauses > 0:
        est_clauses = min(est_clauses, parsed_max_clauses)
    triage_calls = (substantive + 34) // 35 if substantive else 0
    eval_calls = max(1, est_clauses)
    qa_calls = max(1, (max(1, est_clauses // 3) + 14) // 15) if est_clauses > 0 else 0
    cross_calls = 1 if est_clauses >= 2 else 0
    est_calls = 1 + triage_calls + eval_calls + qa_calls + cross_calls
    cost, source = estimate_cost_with_settings(
        settings.provider,
        settings.model,
        est_calls * 3400,
        est_calls * 1200,
        settings,
    )
    if source == "unknown":
        return 0.0, "unknown"
    triage_model = settings.triage_model.strip()
    if triage_model and triage_model != settings.model:
        if not model_pricing_known(settings.provider, triage_model, settings):
            return 0.0, "unknown"
        if triage_calls:
            triage_cost, triage_source = estimate_cost_with_settings(
                settings.provider,
                triage_model,
                triage_calls * 3400,
                triage_calls * 1200,
                settings,
            )
            if triage_source == "unknown":
                return 0.0, "unknown"
            cost += triage_cost
    return round(cost, 6), source


def _unpriced_models(settings: RulebookSettings) -> list[str]:
    models = [settings.model]
    triage_model = settings.triage_model.strip()
    if triage_model and triage_model != settings.model:
        models.append(triage_model)
    return [
        model for model in models if not model_pricing_known(settings.provider, model, settings)
    ]


def _pricing_unknown_response(settings: RulebookSettings, models: list[str]) -> JSONResponse:
    names = ", ".join(models)
    return JSONResponse(
        status_code=402,
        content={
            "detail": (
                f"Cannot enforce the daily spend budget: pricing is unknown for model(s) "
                f"'{names}'. Configure RULEBOOK_UNKNOWN_MODEL_INPUT_COST_PER_1M_USD and "
                "RULEBOOK_UNKNOWN_MODEL_OUTPUT_COST_PER_1M_USD (or choose a priced model)."
            ),
            "pricing_unknown": True,
        },
    )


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
            doc = parse_docx(tmp_docx)

        with ctx.open_db() as db:
            templates = db.list_templates()
            budget = _budget_snapshot(db, ctx.cfg)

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
        est_cost, cost_source = estimate_cost_with_settings(
            ctx.cfg.provider, ctx.cfg.model, est_prompt_tokens, est_completion_tokens, ctx.cfg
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
            "budget": budget,
        }

    async def _prepare_review_job(
        file: UploadFile,
        deal_value: str,
        max_clauses: str,
        override_budget: str,
        client_id: str,
    ) -> tuple[Playbook, Path, Path, Path, float | None, int | None, str] | JSONResponse:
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
        force_budget = _parse_bool(override_budget)

        unpriced = _unpriced_models(ctx.cfg)
        if unpriced:
            return _pricing_unknown_response(ctx.cfg, unpriced)

        with ctx.open_db() as db:
            budget = _budget_snapshot(db, ctx.cfg)
            if budget["exceeded"] and not force_budget:
                return JSONResponse(
                    status_code=402,
                    content={
                        "detail": (
                            f"Daily review budget reached (${budget['today_spend_usd']:.4f} / "
                            f"${budget['daily_budget_usd']:.2f}). Add daily budget or confirm override."
                        ),
                        "budget_exceeded": True,
                        "budget": budget,
                    },
                )

        # Rate limit (WC-35) after the budget gate: requests rejected
        # above for validation or budget reasons never reach the
        # expensive review pipeline, so they do not consume quota.
        # Counting here, before the upload is streamed to disk, bounds
        # how many review jobs one client can start per window across
        # both the async (/start) and sync (/upload) entry points.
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
        except HTTPException:
            shutil.rmtree(run_folder, ignore_errors=True)
            raise

        try:
            reservation_estimate, pricing_source = estimate_review_reservation_usd(
                in_path, ctx.cfg, parsed_max_clauses
            )
        except Exception as exc:
            shutil.rmtree(run_folder, ignore_errors=True)
            raise HTTPException(
                status_code=400, detail="Could not read the uploaded .docx file."
            ) from exc
        if pricing_source == "unknown":
            shutil.rmtree(run_folder, ignore_errors=True)
            return _pricing_unknown_response(ctx.cfg, _unpriced_models(ctx.cfg))

        with ctx.open_db() as db:
            reservation_id = reserve_budget(
                db,
                estimate_usd=reservation_estimate,
                base_cap=ctx.cfg.drive_max_spend_usd,
                kind="review",
                allow_override=force_budget,
            )
            if reservation_id is None:
                budget = _budget_snapshot(db, ctx.cfg)
                shutil.rmtree(run_folder, ignore_errors=True)
                return JSONResponse(
                    status_code=402,
                    content={
                        "detail": (
                            f"Daily review budget reached (${budget['today_spend_usd']:.4f} / "
                            f"${budget['daily_budget_usd']:.2f}). Add daily budget or confirm override."
                        ),
                        "budget_exceeded": True,
                        "budget": budget,
                    },
                )

        stem = Path(filename).stem
        out_path = run_folder / f"{stem}_AI_v1.docx"
        ready_path = run_folder / f"{customer_stem}_Customer_Ready.docx"
        return (
            playbook,
            in_path,
            out_path,
            ready_path,
            resolved_value,
            parsed_max_clauses,
            reservation_id,
        )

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
        reservation_id: str | None = None,
    ) -> dict[str, Any]:
        get_primary_usage = getattr(llm, "get_usage", None)
        primary_usage_before = get_primary_usage() if callable(get_primary_usage) else None
        get_triage_usage = getattr(triage_llm, "get_usage", None)
        triage_usage_before = get_triage_usage() if callable(get_triage_usage) else None
        try:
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
                if reservation_id is not None:
                    if callable(get_primary_usage):
                        actual_cost = usage_cost_usd(
                            usage_delta(primary_usage_before, get_primary_usage()), ctx.cfg
                        )
                        if callable(get_triage_usage):
                            actual_cost += usage_cost_usd(
                                usage_delta(triage_usage_before, get_triage_usage()), ctx.cfg
                            )
                    else:
                        actual_cost = usage_cost_usd(manifest.usage, ctx.cfg)
                    settle_reservation(db, reservation_id, actual_cost)
                detail = _serialize_review_detail(manifest, db, ctx.uploads_root, playbook)
                detail["budget"] = _budget_snapshot(db, ctx.cfg)
                return detail
        except Exception:
            if reservation_id is not None:
                with suppress(Exception), ctx.open_db() as db:
                    release_reservation(db, reservation_id)
            raise

    def _release_review_reservation(reservation_id: str) -> None:
        with suppress(Exception), ctx.open_db() as db:
            release_reservation(db, reservation_id)

    @router.post("/api/reviews/upload")
    async def upload_and_review(
        request: Request,
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
        override_budget: str = Form("false"),
    ) -> Any:
        prepared = await _prepare_review_job(
            file, deal_value, max_clauses, override_budget, _client_id(request)
        )
        if isinstance(prepared, JSONResponse):
            return prepared
        (
            playbook,
            in_path,
            out_path,
            ready_path,
            resolved_value,
            parsed_max_clauses,
            reservation_id,
        ) = prepared

        try:
            llm = ctx.make_llm()
            triage_llm = ctx.make_triage_llm()
        except Exception as exc:
            _release_review_reservation(reservation_id)
            raise HTTPException(
                status_code=400, detail=f"LLM client configuration error: {exc}"
            ) from exc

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
                reservation_id=reservation_id,
            )
        except Exception as exc:
            _release_review_reservation(reservation_id)
            raise HTTPException(status_code=500, detail=f"Contract review failed: {exc}") from exc

    @router.post("/api/reviews/start", status_code=202)
    async def start_review_job(
        request: Request,
        file: UploadFile = File(...),
        deal_value: str = Form(""),
        paper_type: Literal["auto", "customer_paper", "our_paper"] = Form("auto"),
        max_clauses: str = Form(""),
        override_budget: str = Form("false"),
    ) -> Any:
        prepared = await _prepare_review_job(
            file, deal_value, max_clauses, override_budget, _client_id(request)
        )
        if isinstance(prepared, JSONResponse):
            return prepared
        (
            playbook,
            in_path,
            out_path,
            ready_path,
            resolved_value,
            parsed_max_clauses,
            reservation_id,
        ) = prepared

        try:
            llm = ctx.make_llm()
            triage_llm = ctx.make_triage_llm()
        except Exception as exc:
            _release_review_reservation(reservation_id)
            raise HTTPException(
                status_code=400, detail=f"LLM client configuration error: {exc}"
            ) from exc

        job_id = f"job-{uuid.uuid4().hex[:10]}"
        started_at = _utc_now()
        initial_steps = _build_review_steps(2, "Starting review…")
        with ctx.jobs_lock:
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
                    reservation_id=reservation_id,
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
                with ctx.jobs_lock:
                    cur_pct = int(ctx.jobs[job_id].get("progress_pct", 0))
                    ctx.jobs[job_id]["status"] = "failed"
                    ctx.jobs[job_id]["stage"] = "Failed"
                    ctx.jobs[job_id]["steps"] = _build_review_steps(
                        cur_pct,
                        str(exc)[:120] or "Review failed",
                        failed=True,
                        live_edit_count=int(ctx.jobs[job_id].get("live_edit_count", 0)),
                    )
                    ctx.jobs[job_id]["completed_at"] = _utc_now()
                    ctx.jobs[job_id]["error"] = str(exc)
                # Error type only (WC-34): exception text can embed
                # provider or prompt fragments and stays out of logs.
                logger.warning(
                    "review job failed",
                    extra={
                        "job_id": job_id,
                        "event": "review_job_failed",
                        "error_type": type(exc).__name__,
                    },
                )

        def _worker() -> None:
            with bind_correlation(job_id=job_id):
                _worker_body()

        thread = threading.Thread(target=_worker, daemon=True)
        try:
            thread.start()
        except Exception:
            _release_review_reservation(reservation_id)
            raise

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
