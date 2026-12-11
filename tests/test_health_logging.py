"""WC-34: liveness endpoint and structured JSON logging.

``GET /healthz`` returns status and version only, touches no
Playbook/database/disk, and stays reachable with an API key
configured (the Compose healthcheck presents no key). Logs are JSON
lines carrying run/job/clause IDs and counts only: the tests drive a
real ``review_document`` run and a Drive sync cycle whose inputs
contain a unique synthetic marker and assert the marker (contract
text / a real-style filename) never reaches a log record, while the
run ID does.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import yaml
from conftest import TRAP_CASES, build_rubric_playbook, build_synthetic_docx
from fastapi.testclient import TestClient

from rulebook import __version__
from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.drive.client import LocalDriveBackend
from rulebook.drive.sync import DriveSyncEngine
from rulebook.llm.client import MockLLMClient
from rulebook.logging_config import (
    CorrelationFilter,
    JsonFormatter,
    bind_correlation,
    configure_logging,
    get_job_id,
    get_run_id,
)
from rulebook.playbook.store import RulebookDB
from rulebook.review.redline_agent import review_document

REPO_ROOT = Path(__file__).resolve().parent.parent
TEST_KEY = "wc34-synthetic-test-key"
MARKER = "SYNTHETICLOGMARKER"


def _make_client(tmp_path: Path, *, api_key: str = "", db_path: Path | None = None) -> TestClient:
    settings = RulebookSettings(_env_file=None, api_key=api_key)
    api = create_app(
        playbook_path=tmp_path / "missing-playbook.yaml",
        db_path=db_path if db_path is not None else tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
        settings=settings,
    )
    return TestClient(api)


def _formatted(record: logging.LogRecord) -> dict:
    return json.loads(JsonFormatter().format(record))


def test_healthz_returns_liveness_only(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": __version__}


def test_healthz_needs_no_playbook_or_database(tmp_path: Path) -> None:
    # The DB path sits under a regular file: opening it would fail, so
    # a 200 proves the handler touches neither database nor Playbook.
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    client = _make_client(tmp_path, db_path=blocker / "rulebook.db")
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_healthz_exempt_from_api_key(tmp_path: Path) -> None:
    client = _make_client(tmp_path, api_key=TEST_KEY)
    assert client.get("/healthz").status_code == 200
    assert client.get("/healthz", headers={"X-API-Key": "wrong-key"}).status_code == 200
    # The exemption is scoped: /api/* still requires the key.
    assert client.get("/api/overview").status_code == 401
    res = client.get("/api/overview", headers={"X-API-Key": TEST_KEY})
    assert res.status_code == 200


def test_compose_healthcheck_uses_healthz() -> None:
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    test_cmd = " ".join(str(part) for part in compose["services"]["api"]["healthcheck"]["test"])
    assert "/healthz" in test_cmd
    assert "/api/overview" not in test_cmd


def test_json_formatter_emits_parseable_line_with_extras(caplog) -> None:
    probe = logging.getLogger("rulebook.test_probe")
    with caplog.at_level(logging.INFO, logger="rulebook.test_probe"):
        probe.info(
            "probe message",
            extra={"run_id": "synthetic-run", "clause_id": "payment_terms"},
        )
    record = next(r for r in caplog.records if r.getMessage() == "probe message")
    payload = _formatted(record)
    assert payload["message"] == "probe message"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "rulebook.test_probe"
    assert payload["run_id"] == "synthetic-run"
    assert payload["clause_id"] == "payment_terms"
    assert payload["timestamp"]


def test_configure_logging_idempotent_and_sets_level() -> None:
    root = logging.getLogger()
    configure_logging("INFO")
    json_handlers = [h for h in root.handlers if isinstance(h.formatter, JsonFormatter)]
    assert len(json_handlers) == 1
    configure_logging("WARNING")
    configure_logging("INFO")
    after = [h for h in root.handlers if isinstance(h.formatter, JsonFormatter)]
    assert len(after) == len(json_handlers)
    assert logging.getLogger("rulebook").level == logging.INFO


def test_bind_correlation_threads_ids_into_records(caplog) -> None:
    probe = logging.getLogger("rulebook.test_probe")
    correlation_filter = CorrelationFilter()
    with bind_correlation(run_id="synthetic-run-1", job_id="job-synthetic"):
        assert get_run_id() == "synthetic-run-1"
        assert get_job_id() == "job-synthetic"
        with caplog.at_level(logging.INFO, logger="rulebook.test_probe"):
            probe.info("inside bound context")
    assert get_run_id() == ""
    assert get_job_id() == ""
    with caplog.at_level(logging.INFO, logger="rulebook.test_probe"):
        probe.info("outside bound context")

    inside = next(r for r in caplog.records if r.getMessage() == "inside bound context")
    outside = next(r for r in caplog.records if r.getMessage() == "outside bound context")
    correlation_filter.filter(inside)
    correlation_filter.filter(outside)
    inside_payload = _formatted(inside)
    assert inside_payload["run_id"] == "synthetic-run-1"
    assert inside_payload["job_id"] == "job-synthetic"
    assert "run_id" not in _formatted(outside)


def _review_handler(system_prompt: str, user_prompt: str) -> str:
    if "Identify which party labels" in system_prompt:
        return json.dumps(
            {
                "us_labels": ["Provider"],
                "counterparty_labels": ["Customer"],
                "agreement_type": "SaaS Agreement",
                "our_role": "vendor",
            }
        )
    try:
        payload = json.loads(user_prompt)
    except (TypeError, ValueError):
        payload = None
    if isinstance(payload, dict) and "rule" in payload and "clauses" in payload:
        return json.dumps({"evaluations": []})
    return json.dumps({"assignments": [], "revisions": [], "new_edits": [], "evaluations": []})


def test_review_logs_carry_run_id_and_no_contract_text(tmp_path: Path, caplog) -> None:
    case = next(c for c in TRAP_CASES if c.name == "unlimited_liability")
    paragraphs = list(case.paragraphs)
    paragraphs[case.trap_paragraph_index] = (
        paragraphs[case.trap_paragraph_index] + f" {MARKER} marker sentence."
    )
    incoming = tmp_path / "synthetic_input.docx"
    redlined = tmp_path / "synthetic_output.docx"
    build_synthetic_docx(incoming, [{"text": text} for text in paragraphs])

    with caplog.at_level(logging.INFO, logger="rulebook.review.redline_agent"):
        manifest = review_document(
            str(incoming),
            str(redlined),
            build_rubric_playbook(),
            MockLLMClient(handler=_review_handler),
            semantic_triage=False,
            max_diff_ratio=0.9,
        )

    formatted = [_formatted(record) for record in caplog.records]
    joined = "\n".join(JsonFormatter().format(record) for record in caplog.records)
    assert MARKER not in joined
    assert "contract text" not in joined.lower()
    assert any(payload.get("run_id") == manifest.run_id for payload in formatted)
    batch_records = [r for r in caplog.records if getattr(r, "event", "") == "batch_completed"]
    assert batch_records, "expected at least one batch_completed log record"
    assert all(getattr(r, "clause_id", "") for r in batch_records)


def test_drive_sync_logs_counts_not_filenames(tmp_path: Path, caplog) -> None:
    drive_root = tmp_path / "gdrive_local"
    backend = LocalDriveBackend(drive_root)
    db = RulebookDB(tmp_path / "rulebook.db")
    tpl_dir = drive_root / "templates"
    tpl_dir.mkdir(parents=True, exist_ok=True)
    build_synthetic_docx(
        tpl_dir / f"{MARKER}_Template.docx",
        [
            {"text": 'This Agreement is between VendorCo ("Provider") and Customer ("Customer").'},
            {
                "text": (
                    "3. Payment Terms. Customer shall pay undisputed invoices "
                    "within thirty (30) days of invoice date."
                )
            },
        ],
    )
    engine = DriveSyncEngine(
        backend,
        root_folder_id=".",
        playbook_path=tmp_path / "playbook.yaml",
        db=db,
        cache_dir=tmp_path / "cache",
        llm_client=MockLLMClient(),
    )
    try:
        with caplog.at_level(logging.INFO, logger="rulebook.drive.sync"):
            report = engine.sync_once()
    finally:
        db.close()

    assert report.templates_synced == 1
    joined = "\n".join(JsonFormatter().format(record) for record in caplog.records)
    assert MARKER not in joined
    completed = [r for r in caplog.records if getattr(r, "event", "") == "drive_sync_completed"]
    assert completed
    assert completed[-1].templates_synced == 1  # type: ignore[attr-defined]


def test_pr_template_states_log_rule() -> None:
    template = (REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    assert "log lines contain no contract text" in template


def test_log_level_default_and_env(monkeypatch) -> None:
    assert RulebookSettings(_env_file=None).log_level == "INFO"
    monkeypatch.setenv("RULEBOOK_LOG_LEVEL", "WARNING")
    assert RulebookSettings(_env_file=None).log_level == "WARNING"
