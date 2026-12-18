"""Template routes."""

from __future__ import annotations

import logging
import uuid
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

from rulebook.api.context import ApiContext
from rulebook.api.helpers import (
    _check_playbook_revision,
    _safe_filename,
    _stream_upload_capped,
    _unlink_contained_upload,
)
from rulebook.corpus.templates import (
    build_template_profile,
    enrich_playbook_with_template,
)
from rulebook.playbook.store import load_playbook, save_playbook

# Log records keep the pre-split logger name: log tooling and the
# WC-35 rate-limit guard key off it (see test_rate_limiting.py).
logger = logging.getLogger("rulebook.api.server")


def build_templates_router(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/templates")
    def list_templates() -> list[dict[str, Any]]:
        with ctx.open_db() as db:
            templates = db.list_templates()
        return [
            {
                "template_id": t.template_id,
                "name": t.name,
                "agreement_type": t.agreement_type,
                "our_role": t.our_role,
                "source_path": t.source_path,
                "created_at": t.created_at,
                "paragraph_count": t.paragraph_count,
                "clause_count": len(t.clauses),
                "shingle_count": len(t.shingles),
            }
            for t in templates
        ]

    @router.post("/api/templates/upload")
    async def upload_template(
        request: Request,
        file: UploadFile = File(...),
        name: str = Form(""),
        our_role: Literal["vendor", "customer"] = Form("vendor"),
        agreement_type: str = Form("B2B SaaS Agreement"),
        expected_revision: str = Form(""),
    ) -> dict[str, Any]:
        filename = _safe_filename(file.filename, "template.docx")
        ext = Path(filename).suffix.lower()
        if ext not in {".docx", ".pdf"}:
            raise HTTPException(status_code=400, detail="Templates must be .docx or .pdf files.")

        tpl_dir = ctx.uploads_root / "templates"
        tpl_dir.mkdir(parents=True, exist_ok=True)
        local_path = tpl_dir / f"{uuid.uuid4().hex[:8]}_{filename}"
        await _stream_upload_capped(file, local_path, filename, ctx.cfg.max_upload_bytes)

        try:
            profile = build_template_profile(
                local_path,
                name=name.strip() or Path(filename).stem,
                our_role=our_role,
                agreement_type=agreement_type.strip() or "B2B SaaS Agreement",
            )
        except Exception as exc:  # noqa: BLE001 - report any unreadable upload as a plain-English 400
            _unlink_contained_upload(str(local_path), ctx.uploads_root)
            logger.warning(
                "template parse failed",
                extra={"event": "template_parse_failed", "error_type": type(exc).__name__},
            )
            raise HTTPException(
                status_code=400,
                detail=(
                    "This template could not be read as a valid .docx or .pdf file. "
                    "Check the file and try again."
                ),
            ) from exc

        try:
            with ctx.playbook_write():
                existing_playbook = None
                if ctx.pb_path.exists():
                    existing_playbook = load_playbook(ctx.pb_path)
                    _check_playbook_revision(
                        existing_playbook,
                        request.headers.get("if-match"),
                        expected_revision or None,
                    )
                with ctx.open_db() as db:
                    db.save_template(profile)

                enriched_count = 0
                if existing_playbook is not None:
                    enriched = enrich_playbook_with_template(existing_playbook, profile)
                    if enriched != existing_playbook:
                        save_playbook(enriched, ctx.pb_path)
                    enriched_count = sum(1 for r in enriched.rules if r.standard_language.strip())
        except Exception:
            _unlink_contained_upload(str(local_path), ctx.uploads_root)
            raise

        return {
            "template_id": profile.template_id,
            "name": profile.name,
            "agreement_type": profile.agreement_type,
            "our_role": profile.our_role,
            "source_path": profile.source_path,
            "created_at": profile.created_at,
            "paragraph_count": profile.paragraph_count,
            "clause_count": len(profile.clauses),
            "shingle_count": len(profile.shingles),
            "enriched_rules": enriched_count,
        }

    @router.delete("/api/templates/{template_id}")
    def delete_template(template_id: str) -> dict[str, Any]:
        with ctx.playbook_write(), ctx.open_db() as db:
            profile = db.get_template(template_id)
            if profile is None:
                raise HTTPException(status_code=404, detail=f"Template not found: {template_id}")
            file_removed = _unlink_contained_upload(profile.source_path, ctx.uploads_root)
            deleted = db.delete_template(template_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Template not found: {template_id}")
        return {"deleted": template_id, "file_removed": file_removed}

    return router
