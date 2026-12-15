"""Removing onboarding docs/templates really removes stored files (review #4)."""

from __future__ import annotations

from pathlib import Path

from conftest import build_synthetic_docx
from fastapi.testclient import TestClient

from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.models import OnboardingDocument
from rulebook.playbook.store import RulebookDB


def _client(tmp_path: Path) -> TestClient:
    api = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=RulebookSettings(_env_file=None),
    )
    return TestClient(api)


def _docx(tmp_path: Path, name: str = "Synthetic_Deal.docx") -> Path:
    path = tmp_path / name
    build_synthetic_docx(
        path,
        [
            {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
            {"text": "2. Payment Terms. Customer shall pay invoices within thirty (30) days."},
        ],
    )
    return path


def test_deleting_onboarding_document_deletes_its_stored_file(tmp_path: Path) -> None:
    client = _client(tmp_path)
    doc = _docx(tmp_path)
    with doc.open("rb") as fh:
        response = client.post(
            "/api/onboarding/complete",
            files=[("files", (doc.name, fh, "application/octet-stream"))],
        )
    assert response.status_code == 200, response.text
    docs = client.get("/api/onboarding/docs").json()
    assert len(docs) == 1
    stored = Path(docs[0]["local_path"])
    assert stored.exists()
    assert stored.is_relative_to((tmp_path / "uploads").resolve())

    deleted = client.delete(f"/api/onboarding/docs/{docs[0]['doc_id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["remaining_count"] == 0
    assert deleted.json()["file_removed"] is True
    assert not stored.exists()


def test_deleting_template_deletes_its_stored_file(tmp_path: Path) -> None:
    client = _client(tmp_path)
    template_doc = _docx(tmp_path, "Synthetic_Template.docx")
    with template_doc.open("rb") as fh:
        upload = client.post(
            "/api/templates/upload",
            files={
                "file": (
                    template_doc.name,
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"name": "Synthetic Template", "our_role": "vendor"},
        )
    assert upload.status_code == 200, upload.text
    templates = client.get("/api/templates").json()
    assert len(templates) == 1
    stored = Path(templates[0]["source_path"])
    assert stored.exists()
    assert stored.is_relative_to((tmp_path / "uploads").resolve())

    deleted = client.delete(f"/api/templates/{templates[0]['template_id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["file_removed"] is True
    assert not stored.exists()
    assert client.get("/api/templates").json() == []


def test_delete_refuses_a_path_outside_the_uploads_root(tmp_path: Path) -> None:
    client = _client(tmp_path)
    outside = tmp_path / "outside-secret.docx"
    outside.write_bytes(b"synthetic outside file")

    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        db.save_onboarding_doc(
            OnboardingDocument(
                doc_id="ob-outside",
                filename="outside-secret.docx",
                doc_kind="deal",
                local_path=str(outside),
                deal_name="Synthetic Deal",
                clause_count=1,
                created_at="2026-12-13T00:00:00Z",
            )
        )
    finally:
        db.close()

    response = client.delete("/api/onboarding/docs/ob-outside")
    assert response.status_code == 200, response.text
    assert response.json()["file_removed"] is False
    assert outside.exists()
    assert client.get("/api/onboarding/docs").json() == []


def test_delete_does_not_follow_a_symlink_outside_uploads(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True)
    outside = tmp_path / "outside-secret.docx"
    outside.write_bytes(b"synthetic outside file")
    link = uploads / "escaped.docx"
    link.symlink_to(outside)

    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        db.save_onboarding_doc(
            OnboardingDocument(
                doc_id="ob-symlink",
                filename="escaped.docx",
                doc_kind="deal",
                local_path=str(link),
                deal_name="Synthetic Deal",
                clause_count=1,
                created_at="2026-12-13T00:00:00Z",
            )
        )
    finally:
        db.close()
    client = _client(tmp_path)
    response = client.delete("/api/onboarding/docs/ob-symlink")
    assert response.status_code == 200, response.text
    assert response.json()["file_removed"] is False
    assert outside.exists()


def test_template_delete_keeps_an_external_source_file(tmp_path: Path) -> None:
    client = _client(tmp_path)
    external_source = tmp_path / "original-template.docx"
    build_synthetic_docx(
        external_source,
        [{"text": "2. Payment Terms. Customer shall pay invoices within thirty (30) days."}],
    )
    # Simulate a template registered by CLI from its original path (not a
    # copy inside uploads): deleting the template must not remove that file.
    from rulebook.corpus.templates import build_template_profile

    profile = build_template_profile(external_source, name="External Template")
    db = RulebookDB(tmp_path / "rulebook.db")
    try:
        db.save_template(profile)
    finally:
        db.close()
    response = client.delete(f"/api/templates/{profile.template_id}")
    assert response.status_code == 200, response.text
    assert response.json()["file_removed"] is False
    assert external_source.exists()
