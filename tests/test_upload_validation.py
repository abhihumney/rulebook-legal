"""Upload validation, failure cleanup, and review deletion (P0-2, P0-3)."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition, Playbook, PlaybookRule, ReviewManifest
from rulebook.playbook.store import RulebookDB, save_playbook
from tests.conftest import build_synthetic_docx


def _build_mock_llm() -> MockLLMClient:
    def handler(system_prompt: str, user_prompt: str) -> str:
        if "Identify which party labels" in system_prompt:
            return json.dumps(
                {
                    "us_labels": ["Provider"],
                    "counterparty_labels": ["Customer"],
                    "agreement_type": "SaaS Agreement",
                    "our_role": "vendor",
                }
            )
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "ninety (90) days",
                    "replacement_span": "thirty (30) days",
                }
            )
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "ninety (90) days",
                        "replacement_span": "thirty (30) days",
                        "risk_level": "high",
                        "internal_why": "Net 90 exceeds our standard Net 30 payment window.",
                        "internal_precedent": "SyntheticCorp (Payment Terms) - held Net 30.",
                        "external_rationale": "Our standard payment window is Net 30.",
                    }
                ]
            }
        )

    return MockLLMClient(handler=handler)


def _wait_no_run_folders(uploads: Path, timeout: float = 2.0) -> list[Path]:
    """Wait for the background worker's post-failure cleanup to finish."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        leftovers = list(uploads.glob("run_*"))
        if not leftovers:
            return []
        time.sleep(0.02)
    return list(uploads.glob("run_*"))


def _save_playbook(tmp_path: Path) -> Path:
    pb_path = tmp_path / "playbook.yaml"
    save_playbook(
        Playbook(
            name="Synthetic Vendor Playbook",
            our_role="vendor",
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    lock_state="approved",
                    preferred_position="Net 30 from invoice date.",
                )
            ],
        ),
        pb_path,
    )
    return pb_path


def _client(
    tmp_path: Path,
    *,
    llm_factory: object = _build_mock_llm,
    triage_llm_factory: object = lambda: None,
) -> TestClient:
    pb_path = _save_playbook(tmp_path)
    api = create_app(
        playbook_path=pb_path,
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=RulebookSettings(_env_file=None),
        llm_factory=llm_factory,  # type: ignore[arg-type]
        triage_llm_factory=triage_llm_factory,  # type: ignore[arg-type]
    )
    return TestClient(api)


def _synthetic_docx(tmp_path: Path, name: str = "Synthetic_MSA.docx") -> Path:
    path = tmp_path / name
    build_synthetic_docx(
        path,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
        ],
    )
    return path


def test_estimate_corrupt_docx_returns_plain_english_400(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/api/reviews/estimate",
        files={"file": ("corrupt.docx", b"not a real docx package", "application/octet-stream")},
        data={"paper_type": "auto"},
    )
    assert response.status_code == 400, response.text
    detail = response.json()["detail"]
    assert "valid .docx" in detail
    assert "Re-save it from Microsoft Word" in detail


def test_template_upload_corrupt_docx_returns_400_and_leaves_no_file(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/api/templates/upload",
        files={"file": ("corrupt.docx", b"not a real docx package", "application/octet-stream")},
        data={"name": "Synthetic Template", "our_role": "vendor"},
    )
    assert response.status_code == 400, response.text
    assert "valid .docx or .pdf" in response.json()["detail"]
    templates_dir = tmp_path / "uploads" / "templates"
    assert not templates_dir.exists() or not any(p.is_file() for p in templates_dir.rglob("*"))
    assert client.get("/api/templates").json() == []


def test_template_upload_stale_revision_returns_409_and_leaves_no_file(tmp_path: Path) -> None:
    client = _client(tmp_path)
    template_doc = _synthetic_docx(tmp_path, "Synthetic_Template.docx")
    with template_doc.open("rb") as fh:
        response = client.post(
            "/api/templates/upload",
            files={
                "file": (
                    template_doc.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={
                "name": "Synthetic Template",
                "our_role": "vendor",
                "expected_revision": "stale-revision",
            },
        )
    assert response.status_code == 409, response.text
    templates_dir = tmp_path / "uploads" / "templates"
    assert not templates_dir.exists() or not any(p.is_file() for p in templates_dir.rglob("*"))
    assert client.get("/api/templates").json() == []


def test_review_start_and_sync_upload_llm_factory_error_cleans_run_folder(
    tmp_path: Path,
) -> None:
    def failing_factory() -> MockLLMClient:
        raise RuntimeError("Synthetic factory failure")

    client = _client(tmp_path, llm_factory=failing_factory)
    incoming = _synthetic_docx(tmp_path)
    uploads_dir = tmp_path / "uploads"

    with incoming.open("rb") as fh:
        start_resp = client.post(
            "/api/reviews/start",
            files={
                "file": (
                    incoming.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert start_resp.status_code == 400, start_resp.text
    assert list(uploads_dir.glob("run_*")) == []

    with incoming.open("rb") as fh:
        upload_resp = client.post(
            "/api/reviews/upload",
            files={
                "file": (
                    incoming.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert upload_resp.status_code == 400, upload_resp.text
    assert list(uploads_dir.glob("run_*")) == []


def test_sync_upload_corrupt_docx_returns_400_and_cleans_run_folder(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/api/reviews/upload",
        files={"file": ("corrupt.docx", b"not a real docx package", "application/octet-stream")},
        data={"paper_type": "auto"},
    )
    assert response.status_code == 400, response.text
    assert "valid .docx" in response.json()["detail"]
    uploads_dir = tmp_path / "uploads"
    assert list(uploads_dir.glob("run_*")) == []


def test_async_review_job_failure_cleans_run_folder(tmp_path: Path) -> None:
    def failing_handler(system_prompt: str, user_prompt: str) -> str:
        raise RuntimeError("Synthetic provider failure")

    def failing_llm() -> MockLLMClient:
        return MockLLMClient(handler=failing_handler)

    client = _client(tmp_path, llm_factory=failing_llm)
    incoming = _synthetic_docx(tmp_path)
    uploads_dir = tmp_path / "uploads"

    def _start_and_poll() -> dict | None:
        with incoming.open("rb") as fh:
            start_resp = client.post(
                "/api/reviews/start",
                files={
                    "file": (
                        incoming.name,
                        fh,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                data={"paper_type": "auto"},
            )
        assert start_resp.status_code == 202, start_resp.text
        job_id = start_resp.json()["job_id"]
        for _ in range(100):
            poll = client.get(f"/api/reviews/jobs/{job_id}")
            assert poll.status_code == 200
            body = poll.json()
            if body["status"] in ("completed", "incomplete", "failed"):
                return body
            time.sleep(0.05)
        return None

    # The warning is emitted on the worker thread, so capture it from before
    # the POST starts the job through the terminal job poll.
    with pytest.warns(UserWarning, match="Skipping batch"):
        final_job = _start_and_poll()
    assert final_job is not None
    assert final_job["status"] == "failed", final_job
    assert _wait_no_run_folders(uploads_dir) == []
    assert client.get("/api/reviews").json() == []


def test_delete_review_removes_row_files_and_sync_meta(tmp_path: Path) -> None:
    client = _client(tmp_path)
    incoming = _synthetic_docx(tmp_path, "Acme_MSA_$250k.docx")
    with incoming.open("rb") as fh:
        upload_resp = client.post(
            "/api/reviews/upload",
            files={
                "file": (
                    incoming.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"paper_type": "auto"},
        )
    assert upload_resp.status_code == 200, upload_resp.text
    run_id = upload_resp.json()["run_id"]
    assert any(r["run_id"] == run_id for r in client.get("/api/reviews").json())
    assert client.get(f"/api/reviews/{run_id}").status_code == 200

    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        manifest = db.get_manifest(run_id)
        assert manifest is not None
        run_folder = Path(manifest.source_docx).parent
        ready_meta = db.get_sync_meta(f"ready_docx:{run_id}")
    finally:
        db.close()
    assert run_folder.exists()
    assert ready_meta
    feedback_dir = tmp_path / "uploads" / f"feedback_{run_id}"
    feedback_dir.mkdir(parents=True)
    (feedback_dir / "Lawyer_v2.docx").write_bytes(b"synthetic feedback")

    delete_resp = client.delete(f"/api/reviews/{run_id}")
    assert delete_resp.status_code == 200, delete_resp.text
    assert delete_resp.json() == {"deleted": run_id, "files_removed": True}
    assert not run_folder.exists()
    assert not feedback_dir.exists()
    assert client.get("/api/reviews").json() == []
    assert client.get(f"/api/reviews/{run_id}").status_code == 404
    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        assert db.get_manifest(run_id) is None
        assert db.get_sync_meta(f"ready_docx:{run_id}") == ""
    finally:
        db.close()


def test_delete_review_unknown_id_returns_404(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.delete("/api/reviews/does-not-exist")
    assert response.status_code == 404, response.text


def test_delete_review_rejects_crafted_run_ids(tmp_path: Path) -> None:
    client = _client(tmp_path)
    for crafted in ["bad..id", "bad%5Cid"]:
        response = client.delete(f"/api/reviews/{crafted}")
        assert response.status_code == 400, (crafted, response.status_code, response.text)
        assert "Invalid review run id" in response.json()["detail"]
    slash_resp = client.delete("/api/reviews/bad%2Fid")
    assert slash_resp.status_code in (400, 404)
    assert client.get("/api/reviews").json() == []


def test_delete_review_containment_refuses_outside_and_root_folders(tmp_path: Path) -> None:
    client = _client(tmp_path)
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    outside_dir = tmp_path / "outside-review"
    outside_dir.mkdir()
    outside_source = outside_dir / "Synthetic.docx"
    outside_output = outside_dir / "Synthetic_AI_v1.docx"
    outside_source.write_bytes(b"synthetic source")
    outside_output.write_bytes(b"synthetic output")
    root_source = uploads_dir / "root_source.docx"
    root_output = uploads_dir / "root_output.docx"
    root_source.write_bytes(b"synthetic root source")
    root_output.write_bytes(b"synthetic root output")

    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        db.save_manifest(
            ReviewManifest(
                run_id="outside-run",
                created_at="2026-12-18T00:00:00Z",
                source_docx=str(outside_source),
                output_docx=str(outside_output),
                playbook_version="0.3.0b1",
            )
        )
        db.save_manifest(
            ReviewManifest(
                run_id="root-run",
                created_at="2026-12-18T00:00:00Z",
                source_docx=str(root_source),
                output_docx=str(root_output),
                playbook_version="0.3.0b1",
            )
        )
    finally:
        db.close()

    outside_resp = client.delete("/api/reviews/outside-run")
    assert outside_resp.status_code == 200, outside_resp.text
    assert outside_resp.json() == {"deleted": "outside-run", "files_removed": False}
    assert outside_dir.exists()
    assert outside_source.exists()
    assert outside_output.exists()

    root_resp = client.delete("/api/reviews/root-run")
    assert root_resp.status_code == 200, root_resp.text
    assert root_resp.json() == {"deleted": "root-run", "files_removed": False}
    assert uploads_dir.exists()
    assert root_source.exists()
    assert root_output.exists()

    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        assert db.get_manifest("outside-run") is None
        assert db.get_manifest("root-run") is None
    finally:
        db.close()
