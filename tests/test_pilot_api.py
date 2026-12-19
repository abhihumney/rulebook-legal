"""Tests for the guided lawyer pilot API router and parity with pilot_scorecard.py."""

from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from rulebook.api.routers.pilot import (
    ALL_INVARIANT_KINDS,
    EXTENDED_INVARIANT_KINDS,
    V1_INVARIANT_KINDS,
    _count_docx_words,
    validate_v1_scorecard,
)
from rulebook.api.server import create_app
from rulebook.config import RulebookSettings
from rulebook.models import (
    DroppedEditNote,
    InvariantViolationNote,
    LLMUsage,
    Playbook,
    PlaybookRule,
    ReviewManifest,
    ReviewRevisionRecord,
    SurgicalEdit,
)
from rulebook.playbook.store import RulebookDB, save_playbook

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = REPO_ROOT / "examples" / "pilot-scorecard.synthetic.json"


def _load_cli_scorecard():
    spec = importlib.util.spec_from_file_location(
        "pilot_scorecard_cli", REPO_ROOT / "scripts" / "pilot_scorecard.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_minimal_docx(path: Path, body_text: str, deleted_text: str = "") -> None:
    del_xml = (
        f'<w:del w:id="1" w:author="Test"><w:r><w:delText>{deleted_text}</w:delText></w:r></w:del>'
        if deleted_text
        else ""
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{body_text}</w:t></w:r>{del_xml}</w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml.encode("utf-8"))


def _seed_app(tmp_path: Path):
    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    pb = Playbook(
        name="Northstar Playbook",
        version="2026.12",
        our_role="vendor",
        updated_at="2026-12-19T00:00:00Z",
        rules=[
            PlaybookRule(
                clause_id="limitation_of_liability",
                title="Limitation of Liability",
                preferred_position="Cap liability at 12 months fees.",
            )
        ],
    )
    save_playbook(pb, pb_path)
    cfg = RulebookSettings(
        provider="openrouter",
        model="google/gemini-3.5-flash-lite",
        triage_model="google/gemini-3.5-flash-lite",
    )
    app = create_app(
        playbook_path=pb_path,
        db_path=db_path,
        uploads_dir=uploads,
        settings=cfg,
    )
    return app, db_path, uploads, pb_path


def _insert_review(
    db_path: Path,
    uploads: Path,
    run_id: str,
    paper_type: str = "customer_paper",
    *,
    provider: str = "openrouter",
    model: str = "google/gemini-3.5-flash-lite",
    playbook_version: str = "2026.12",
    body_text: str = "one two three four five six",
    cost_usd: float = 0.25,
    cost_source: str = "estimated_table",
    invariants: list[InvariantViolationNote] | None = None,
    dropped: list[DroppedEditNote] | None = None,
    edit_count: int = 2,
    review_status: str = "completed",
) -> None:
    run_dir = uploads / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    src = run_dir / f"SECRET_CLIENT_{run_id}.docx"
    out = run_dir / f"SECRET_CLIENT_{run_id}_AI_v1.docx"
    _write_minimal_docx(src, body_text, deleted_text="ignored deleted words")
    _write_minimal_docx(out, body_text)
    records = [
        ReviewRevisionRecord(
            edit=SurgicalEdit(
                paragraph_index=i,
                section=f"8.{i + 1}",
                clause_id="limitation_of_liability",
                disposition="PUSHBACK_REQUIRED",
                target_span="unlimited liability",
                replacement_span="12 months fees",
                internal_comment="[INTERNAL] cap risk",
                external_comment="Align with market cap.",
                risk_level="critical" if i == 0 else "medium",
                rationale="Playbook standard cap.",
            )
        )
        for i in range(edit_count)
    ]
    manifest = ReviewManifest(
        run_id=run_id,
        created_at="2026-12-19T10:00:00Z",
        source_docx=str(src),
        output_docx=str(out),
        playbook_version=playbook_version,
        deal_value=987654.0,
        our_role="vendor",
        paper_type=paper_type,  # type: ignore[arg-type]
        review_status=review_status,  # type: ignore[arg-type]
        invariant_violations=invariants or [],
        dropped_edits=dropped or [],
        usage=LLMUsage(
            provider=provider,
            model=model,
            estimated_cost_usd=cost_usd,
            cost_source=cost_source,
        ),
        records=records,
    )
    db = RulebookDB(db_path)
    try:
        db.save_manifest(manifest)
    finally:
        db.close()


def test_validator_parity_with_cli_script() -> None:
    cli = _load_cli_scorecard()
    sample = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert validate_v1_scorecard(sample) == []
    assert cli.validate_scorecard(sample) == []
    assert V1_INVARIANT_KINDS == cli.INVARIANT_KINDS
    assert set(EXTENDED_INVARIANT_KINDS).isdisjoint(V1_INVARIANT_KINDS)
    assert len(ALL_INVARIANT_KINDS) == 8

    # Reject unknown fields (text smuggling) and NaN.
    bad = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    bad["deals"][0]["clause_text"] = "nope"
    assert validate_v1_scorecard(bad)
    assert cli.validate_scorecard(bad)

    bad_nan = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    bad_nan["deals"][0]["minutes_saved_reported"] = float("nan")
    assert validate_v1_scorecard(bad_nan)


def test_word_counter_enforces_uploads_containment_and_skips_deletions(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    inside = uploads / "deal.docx"
    outside = tmp_path / "outside.docx"
    _write_minimal_docx(inside, "alpha beta gamma", deleted_text="old removed text")
    _write_minimal_docx(outside, "secret outside text")
    assert _count_docx_words("r1", str(inside), uploads) == 3
    assert _count_docx_words("r2", str(outside), uploads) is None
    assert _count_docx_words("r3", str(uploads / "missing.docx"), uploads) is None


def test_pilot_lifecycle_blocks_false_pass_and_leaks_zero_contract_text(tmp_path: Path) -> None:
    app, db_path, uploads, _ = _seed_app(tmp_path)
    _insert_review(
        db_path,
        uploads,
        "run-1",
        "customer_paper",
        invariants=[
            InvariantViolationNote(
                kind="split_boundary_orphan",
                paragraph_indices=[3],
                detail="SUPER_SECRET_CONTRACT_PHRASE_DO_NOT_LEAK",
            )
        ],
        dropped=[
            DroppedEditNote(
                paragraph_index=5,
                clause_id="indemnification",
                section="7.1",
                kind="protected_exception_removed",
                detail="ANOTHER_SECRET_DO_NOT_LEAK $420,000",
                target_span="SECRET_TARGET_SPAN",
                replacement_span="SECRET_REPLACEMENT",
                rationale="SECRET_RATIONALE",
            ),
            DroppedEditNote(
                paragraph_index=9,
                kind="deferred_over_edit_budget",
                detail="Deferred over cap",
            ),
        ],
    )
    _insert_review(db_path, uploads, "run-2", "our_paper")
    _insert_review(db_path, uploads, "run-3", "customer_paper")

    client = TestClient(app)
    initial = client.get("/api/pilot")
    assert initial.status_code == 200
    body = initial.json()
    assert len(body["reviews"]) == 3
    r1 = next(r for r in body["reviews"] if r["run_id"] == "run-1")
    assert r1["word_count"] == 6
    assert r1["flag_count"] == 2  # 1 remaining + 1 withheld blocking edit
    assert r1["deferred_budget_count"] == 1

    # Save 3 deals where the extended safety flag (drop:0) is left unresolved.
    ws: dict[str, Any] = {
        "pilot_code": "PILOT-1",
        "locked": True,
        "locked_on": "2026-12-19",
        "provider": "openrouter",
        "model": "google/gemini-3.5-flash-lite",
        "playbook_version": "2026.12",
        "playbook_revision": body["defaults"]["playbook_revision"],
        "thresholds": {
            "min_acceptance_rate": 0.7,
            "max_missed_critical_traps": 0,
            "max_unresolved_invariant_violations": 0,
        },
        "word_check_done": True,
        "deals": [
            {
                "id": "d1",
                "deal_code": "D1",
                "run_id": "run-1",
                "paper_type": "customer_paper",
                "word_count": 6,
                "pass_a_completed": True,
                "edit_grades": {"0": "accept_as_is", "1": "accept_modified"},
                "flag_triage": {"inv:0": "false_alarm"},  # drop:0 left unresolved!
                "readability_checked": 2,
                "readability_unreadable": 0,
                "minutes_saved_reported": 45,
            },
            {
                "id": "d2",
                "deal_code": "D2",
                "run_id": "run-2",
                "paper_type": "our_paper",
                "word_count": 6,
                "pass_a_completed": True,
                "edit_grades": {"0": "accept_as_is", "1": "reject"},
                "readability_checked": 1,
                "readability_unreadable": 0,
                "minutes_saved_reported": 30,
            },
            {
                "id": "d3",
                "deal_code": "D3",
                "run_id": "run-3",
                "paper_type": "customer_paper",
                "word_count": 6,
                "pass_a_completed": True,
                "edit_grades": {"0": "accept_as_is", "1": "accept_as_is"},
                "readability_checked": 1,
                "readability_unreadable": 0,
                "minutes_saved_reported": 60,
            },
        ],
    }
    saved = client.put("/api/pilot", json=ws)
    assert saved.status_code == 200
    rev = saved.json()["revision"]

    # Optimistic concurrency rejects stale revision.
    stale = client.put("/api/pilot", json={**ws, "expected_revision": "stale-rev"})
    assert stale.status_code == 409

    # Extended unresolved flag MUST block PASS even though v1 JSON is valid.
    exp = client.post("/api/pilot/export")
    assert exp.status_code == 200
    exp_body = exp.json()
    assert exp_body["v1_scorecard_valid"] is True
    assert exp_body["verdict"] == "NOT_YET_READY"
    assert exp_body["totals"]["extended_flags"]["unresolved"] == 1

    # Strict privacy check: zero contract text, names, filenames, or deal values leaked.
    serialized = json.dumps(exp_body)
    for secret in (
        "SUPER_SECRET_CONTRACT_PHRASE_DO_NOT_LEAK",
        "ANOTHER_SECRET_DO_NOT_LEAK",
        "SECRET_TARGET_SPAN",
        "SECRET_REPLACEMENT",
        "SECRET_RATIONALE",
        "SECRET_CLIENT_",
        "987654",
        "420,000",
        "run-1",
    ):
        assert secret not in serialized

    # Verify CLI validator accepts the exported v1 scorecard JSON.
    cli = _load_cli_scorecard()
    assert cli.validate_scorecard(exp_body["scorecard"]) == []

    # Resolving the withheld blocking edit flips verdict to PASS.
    ws["deals"][0]["flag_triage"]["drop:0"] = "confirmed"
    ws["expected_revision"] = rev
    assert client.put("/api/pilot", json=ws).status_code == 200
    exp2 = client.post("/api/pilot/export").json()
    assert exp2["verdict"] == "PASS"
    assert "additional safety check flag" in exp2["executive_summary"]
    assert "additional safety check flag" in exp2["markdown"]

    # Reset is idempotent.
    assert client.delete("/api/pilot").status_code == 200
    assert client.delete("/api/pilot").status_code == 200


def test_mock_and_incomplete_runs_block_pass(tmp_path: Path) -> None:
    app, db_path, uploads, _ = _seed_app(tmp_path)
    _insert_review(db_path, uploads, "m1", "customer_paper", provider="mock", model="MockLLMClient")
    _insert_review(db_path, uploads, "m2", "our_paper", review_status="incomplete")
    _insert_review(db_path, uploads, "m3", "customer_paper")
    client = TestClient(app)
    ws = {
        "pilot_code": "PILOT-MOCK",
        "locked": True,
        "locked_on": "2026-12-19",
        "provider": "openrouter",
        "model": "google/gemini-3.5-flash-lite",
        "playbook_version": "2026.12",
        "word_check_done": True,
        "deals": [
            {
                "id": "d1",
                "deal_code": "D1",
                "run_id": "m1",
                "paper_type": "customer_paper",
                "word_count": 6,
                "pass_a_completed": True,
                "edit_grades": {"0": "accept_as_is", "1": "accept_as_is"},
            },
            {
                "id": "d2",
                "deal_code": "D2",
                "run_id": "m2",
                "paper_type": "our_paper",
                "word_count": 6,
                "pass_a_completed": True,
                "edit_grades": {"0": "accept_as_is", "1": "accept_as_is"},
            },
            {
                "id": "d3",
                "deal_code": "D3",
                "run_id": "m3",
                "paper_type": "customer_paper",
                "word_count": 6,
                "pass_a_completed": True,
                "edit_grades": {"0": "accept_as_is", "1": "accept_as_is"},
            },
        ],
    }
    assert client.put("/api/pilot", json=ws).status_code == 200
    res = client.post("/api/pilot/export").json()
    assert res["verdict"] == "NOT_YET_READY"
    assert any("Simulated rehearsal" in msg for msg in res["readiness_issues"])
    assert any("Incomplete reviews" in msg for msg in res["readiness_issues"])


def test_pilot_routes_respect_api_key_when_configured(tmp_path: Path) -> None:
    pb_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    cfg = RulebookSettings(api_key="test-secret-key")
    app = create_app(playbook_path=pb_path, db_path=db_path, uploads_dir=uploads, settings=cfg)
    client = TestClient(app)
    assert client.get("/api/pilot").status_code == 401
    assert client.get("/api/pilot", headers={"X-API-Key": "test-secret-key"}).status_code == 200
