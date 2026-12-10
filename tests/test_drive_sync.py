"""Offline tests for Milestone 4: Google Drive connector, 6-folder sync, and clickable precedents."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from lxml import etree
from typer.testing import CliRunner

from rulebook.cli import app
from rulebook.drive.client import (
    DOCX_MIME,
    FOLDER_MIME,
    GOOGLE_DOC_MIME,
    WATCHED_FOLDERS,
    GoogleDriveClient,
    LocalDriveBackend,
)
from rulebook.drive.sync import DriveSyncEngine, _clean_deal_stem, parse_deal_value_from_filename
from rulebook.llm.client import MockLLMClient
from rulebook.models import (
    ClauseDisposition,
    Playbook,
    PlaybookRule,
    PrecedentRef,
)
from rulebook.ooxml.parser import W, parse_docx
from rulebook.ooxml.redliner import REL_NS, R
from rulebook.playbook.store import RulebookDB, load_playbook, save_playbook
from tests.conftest import build_synthetic_docx


def test_sqlite_precedents_migration_and_source_file_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    # Create legacy v0.1.x schema without clause_heading, source_file, or summary.
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE precedents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            clause_id TEXT NOT NULL,
            deal_id TEXT NOT NULL,
            section TEXT DEFAULT '',
            date TEXT DEFAULT '',
            deal_tier TEXT DEFAULT 'standard',
            outcome TEXT DEFAULT 'held_preferred',
            quote TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE precedents_fts USING fts5(
            clause_id, deal_id, quote, content='precedents', content_rowid='id'
        );
        CREATE TRIGGER precedents_ai AFTER INSERT ON precedents BEGIN
            INSERT INTO precedents_fts(rowid, clause_id, deal_id, quote)
            VALUES (new.id, new.clause_id, new.deal_id, new.quote);
        END;
        """
    )
    conn.commit()
    conn.close()

    db = RulebookDB(db_path)
    try:
        cols = {r["name"] for r in db.conn.execute("PRAGMA table_info(precedents)").fetchall()}
        assert {"clause_heading", "source_file", "summary"} <= cols

        pb = Playbook(
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    preferred_position="Net 30",
                    precedents=[
                        PrecedentRef(
                            deal_id="SyntheticCorp",
                            section="3",
                            clause_heading="Payment Terms",
                            date="2026-01-15",
                            source_file="https://drive.google.com/file/d/drive_prec_1/view",
                            outcome="held_preferred",
                            summary="Held Net 30 on undisputed invoices.",
                            quote="Customer shall pay undisputed invoices within thirty (30) days.",
                        )
                    ],
                )
            ]
        )
        indexed = db.index_playbook_precedents(pb)
        assert indexed == 1

        hits = db.search_precedents("payment_terms", "undisputed invoices thirty days")
        assert len(hits) == 1
        assert hits[0].deal_id == "SyntheticCorp"
        assert hits[0].source_file == "https://drive.google.com/file/d/drive_prec_1/view"
        assert hits[0].clause_heading == "Payment Terms"
        assert hits[0].summary == "Held Net 30 on undisputed invoices."
    finally:
        db.close()


def test_google_drive_client_mocked_service_operations(tmp_path: Path) -> None:
    # Build a fake googleapiclient service object for unit testing without network calls.
    mock_service = MagicMock()
    files_api = mock_service.files.return_value

    # ensure_folder: first returns empty -> creates folder; second returns existing folder
    files_api.list.return_value.execute.side_effect = [
        {"files": []},
        {"files": [{"id": "fld-existing", "name": "inbox", "mimeType": FOLDER_MIME}]},
        # list_files(recursive=True) root page + subfolder page
        {
            "files": [
                {
                    "id": "sub-1",
                    "name": "Customer Paper",
                    "mimeType": FOLDER_MIME,
                    "trashed": False,
                },
                {
                    "id": "doc-1",
                    "name": "Master Agreement",
                    "mimeType": GOOGLE_DOC_MIME,
                    "modifiedTime": "2026-12-01T10:00:00Z",
                    "webViewLink": "https://docs.google.com/document/d/doc-1/edit",
                    "parents": ["root-prec"],
                    "trashed": False,
                },
            ]
        },
        {
            "files": [
                {
                    "id": "docx-2",
                    "name": "Synthetic_Final.docx",
                    "mimeType": DOCX_MIME,
                    "modifiedTime": "2026-12-02T10:00:00Z",
                    "md5Checksum": "abc123",
                    "parents": ["sub-1"],
                    "trashed": False,
                },
                {
                    "id": "temp-ignore",
                    "name": "~$Locked.docx",
                    "mimeType": DOCX_MIME,
                    "parents": ["sub-1"],
                    "trashed": False,
                },
            ]
        },
        # upload_file lookup (no existing file) -> create
        {"files": []},
        # upload_file lookup (existing file found) -> update
        {"files": [{"id": "up-1", "name": "Out.docx"}]},
    ]
    files_api.create.return_value.execute.side_effect = [
        {"id": "fld-new"},
        {
            "id": "up-1",
            "name": "Out.docx",
            "mimeType": DOCX_MIME,
            "webViewLink": "https://drive.google.com/file/d/up-1/view",
        },
    ]
    files_api.update.return_value.execute.return_value = {
        "id": "up-1",
        "name": "Out.docx",
        "mimeType": DOCX_MIME,
        "md5Checksum": "newmd5",
        "webViewLink": "https://drive.google.com/file/d/up-1/view",
    }

    client = GoogleDriveClient(service=mock_service)
    assert client.ensure_folder("templates", "root-id") == "fld-new"
    assert client.ensure_folder("inbox", "root-id") == "fld-existing"

    listed = client.list_files("root-prec", recursive=True)
    assert [m.relative_path for m in listed] == [
        "Customer Paper/Synthetic_Final.docx",
        "Master Agreement",
    ]
    assert listed[0].drive_url() == "https://drive.google.com/file/d/docx-2/view"
    assert listed[1].drive_url() == "https://docs.google.com/document/d/doc-1/edit"

    # Test download_file (Google Doc export + binary .docx download)
    sample_docx = tmp_path / "sample.docx"
    build_synthetic_docx(sample_docx, [{"text": "1. Payment Terms. Net 30."}])
    sample_bytes = sample_docx.read_bytes()

    class _FakeDownloader:
        def __init__(self, buf: io.BytesIO, request) -> None:  # type: ignore[no-untyped-def]
            self.buf = buf
            self.request = request

        def next_chunk(self) -> tuple[None, bool]:
            self.buf.write(sample_bytes)
            return None, True

    with patch("googleapiclient.http.MediaIoBaseDownload", _FakeDownloader):
        exported = client.download_file(listed[1], tmp_path / "dl" / "Master Agreement")
        assert exported.suffix == ".docx"
        assert exported.exists()
        files_api.export_media.assert_called_once_with(fileId="doc-1", mimeType=DOCX_MIME)

        downloaded = client.download_file(listed[0], tmp_path / "dl" / "Synthetic_Final.docx")
        assert downloaded.exists()
        files_api.get_media.assert_called_once_with(fileId="docx-2", supportsAllDrives=True)

    # Test upload_file create & in-place update
    with patch("googleapiclient.http.MediaFileUpload", lambda p, **kw: SimpleNamespace(path=p)):
        created_meta = client.upload_file(sample_docx, "fld-review", name="Out.docx")
        assert created_meta.file_id == "up-1"
        updated_meta = client.upload_file(sample_docx, "fld-review", name="Out.docx")
        assert updated_meta.file_id == "up-1"
        assert updated_meta.md5_checksum == "newmd5"


def test_google_drive_client_auth_modes(tmp_path: Path) -> None:
    sa_file = tmp_path / "sa.json"
    sa_file.write_text('{"type": "service_account"}', encoding="utf-8")
    secrets_file = tmp_path / "client_secret.json"
    secrets_file.write_text('{"installed": {"client_id": "x"}}', encoding="utf-8")
    token_file = tmp_path / "drive_token.json"

    with (
        patch("google.oauth2.service_account.Credentials.from_service_account_file") as mock_sa,
        patch("googleapiclient.discovery.build") as mock_build,
    ):
        mock_sa.return_value = MagicMock()
        mock_build.return_value = MagicMock()
        client = GoogleDriveClient(auth_mode="service_account", service_account_file=sa_file)
        _ = client.service
        mock_sa.assert_called_once()
        mock_build.assert_called_once()

    fake_creds = MagicMock(valid=True, expired=False)
    fake_creds.to_json.return_value = '{"token": "ok"}'
    with (
        patch("google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file") as mock_flow,
        patch("googleapiclient.discovery.build") as mock_build,
    ):
        mock_flow.return_value.run_local_server.return_value = fake_creds
        mock_build.return_value = MagicMock()
        oauth_client = GoogleDriveClient(
            auth_mode="oauth",
            oauth_client_secrets=secrets_file,
            oauth_token_file=token_file,
        )
        _ = oauth_client.service
        mock_flow.assert_called_once()
        assert token_file.exists()


def test_drive_sync_engine_full_six_folder_workflow_and_clickable_precedents(
    tmp_path: Path,
) -> None:
    drive_root = tmp_path / "gdrive_local"
    cache_dir = tmp_path / "cache"
    playbook_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"

    backend = LocalDriveBackend(drive_root)
    db = RulebookDB(db_path)

    llm_calls = {"count": 0}

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        llm_calls["count"] += 1
        if "Distill PlaybookRules" in user_prompt:
            return json.dumps(
                {
                    "rules": [
                        {
                            "clause_id": "payment_terms",
                            "title": "Payment Terms",
                            "our_role": "vendor",
                            "lock_state": "approved",
                            "favorable_direction": "Shorter payment windows (Net 15 or Net 30) favor Provider.",
                            "preferred_position": "Customer shall pay undisputed invoices within thirty (30) days.",
                            "acceptable_range": [
                                {
                                    "condition": "deal_value >= 100000",
                                    "position": "Net 45",
                                    "max_limit": "Net 45",
                                }
                            ],
                            "walk_away_red_lines": ["Net 90+ payment terms"],
                            "surgical_exemplars": [],
                            "precedents": [
                                {
                                    "deal_id": "SyntheticCorp",
                                    "section": "3",
                                    "clause_heading": "Payment Terms",
                                    "date": "2026-01-15",
                                    "source_file": "",
                                    "outcome": "held_preferred",
                                    "summary": "Pushed back from Net 90 and held Net 30.",
                                    "quote": "Customer shall pay undisputed invoices within thirty (30) days.",
                                }
                            ],
                        }
                    ]
                }
            )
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
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "ninety (90) days",
                    "replacement_span": "thirty (30) days",
                }
            )
        # Batched clause evaluation for /inbox doc
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "ninety (90) days",
                        "replacement_span": "thirty (30) days",
                        "risk_level": "high",
                        "internal_why": "Net-90 exceeds our standard Net-30 payment window.",
                        "internal_precedent": "SyntheticCorp (Payment Terms) - held Net 30.",
                        "external_rationale": "Our standard terms require Net-30 payment.",
                    }
                ]
            }
        )

    mock_llm = MockLLMClient(handler=mock_handler)
    engine = DriveSyncEngine(
        backend,
        root_folder_id=".",
        playbook_path=playbook_path,
        db=db,
        cache_dir=cache_dir,
        llm_client=mock_llm,
    )

    try:
        folders = engine.init_folders()
        assert set(folders.keys()) == set(WATCHED_FOLDERS)
        for name in WATCHED_FOLDERS:
            assert (drive_root / name).is_dir()

        # 1. Drop template in /templates + deal triplet in /precedents
        tpl_path = drive_root / "templates" / "Vendor_Standard_Template.docx"
        build_synthetic_docx(
            tpl_path,
            [
                {
                    "text": 'This Agreement is between VendorCo ("Provider") and Customer ("Customer").'
                },
                {
                    "text": "3. Payment Terms. Customer shall pay undisputed invoices within thirty (30) days of invoice date."
                },
            ],
        )

        prec_dir = drive_root / "precedents" / "Customer Paper" / "SyntheticCorp"
        build_synthetic_docx(
            prec_dir / "SyntheticCorp_v0_2026-01-05.docx",
            [
                {
                    "text": "3. Payment Terms. Customer shall pay undisputed invoices within ninety (90) days of invoice date."
                },
            ],
        )
        build_synthetic_docx(
            prec_dir / "SyntheticCorp_Final_2026-01-15.docx",
            [
                {
                    "text": "3. Payment Terms. Customer shall pay undisputed invoices within thirty (30) days of invoice date."
                },
            ],
        )

        rep1 = engine.sync_once()
        assert rep1.templates_synced == 1
        assert rep1.precedents_synced == 2
        assert rep1.precedents_mined_deals == ["SyntheticCorp"]
        assert rep1.precedent_links_updated >= 1

        # Template stored in SQLite with Drive URL
        tpls = db.list_templates()
        assert len(tpls) == 1
        assert tpls[0].source_path.startswith("https://drive.google.com/file/d/local-")

        # Playbook saved with clickable PrecedentRef.source_file pointing to Final agreement
        pb = load_playbook(playbook_path)
        assert len(pb.rules) == 1
        prec_url = pb.rules[0].precedents[0].source_file
        assert prec_url.startswith("https://drive.google.com/file/d/local-")
        assert pb.rules[0].standard_language.startswith("3. Payment Terms")

        # 2. Second sync_once with no changes -> 0 LLM calls, 0 items synced
        calls_before = llm_calls["count"]
        rep2 = engine.sync_once()
        assert llm_calls["count"] == calls_before
        assert rep2.templates_synced == 0
        assert rep2.precedents_synced == 0

        # 3. Drop incoming MSA into /inbox -> auto-review + clickable link + sanitize
        inbox_doc = drive_root / "inbox" / "BetaCorp_MSA.docx"
        build_synthetic_docx(
            inbox_doc,
            [
                {
                    "text": 'This Agreement is entered into by VendorCo ("Provider") and BetaCorp ("Customer").'
                },
                {
                    "text": "3. Payment Terms. Customer shall pay undisputed invoices within ninety (90) days of receipt."
                },
            ],
        )

        rep3 = engine.sync_once()
        assert rep3.inbox_reviewed == 1
        assert rep3.ready_uploaded == 1

        ai_v1_drive = drive_root / "for-legal-review" / "BetaCorp_MSA_AI_v1.docx"
        ready_drive = drive_root / "ready-to-send" / "BetaCorp_MSA_Customer_Ready.docx"
        assert ai_v1_drive.exists()
        assert ready_drive.exists()

        # Verify clickable <w:hyperlink> in AI_v1.docx comments.xml -> word/_rels/comments.xml.rels
        with zipfile.ZipFile(ai_v1_drive, "r") as zf:
            assert "word/_rels/comments.xml.rels" in zf.namelist()
            c_xml = etree.fromstring(zf.read("word/comments.xml"))
            hls = c_xml.findall(f".//{W}hyperlink")
            assert len(hls) >= 1
            rid = hls[0].attrib.get(f"{R}id", "")
            rels_xml = etree.fromstring(zf.read("word/_rels/comments.xml.rels"))
            targets = {
                el.attrib.get("Id"): el.attrib.get("Target")
                for el in rels_xml.findall(f"{{{REL_NS}}}Relationship")
            }
            assert targets.get(rid) == prec_url

        # Verify sanitized Customer_Ready.docx has 0 internal comments and 0 Drive URLs
        with zipfile.ZipFile(ready_drive, "r") as zf:
            assert "word/_rels/comments.xml.rels" not in zf.namelist()
            assert prec_url not in zf.read("word/comments.xml").decode("utf-8")
        assert (
            parse_docx(ready_drive).comments[0].text == "Our standard terms require Net-30 payment."
        )

        # 4. Drop generic-named Lawyer_v2.docx into /reviewed-by-legal (tests Tier-2 shingle match!)
        lawyer_v2 = drive_root / "reviewed-by-legal" / "Lawyer_v2.docx"
        build_synthetic_docx(
            lawyer_v2,
            [
                {
                    "text": 'This Agreement is entered into by VendorCo ("Provider") and BetaCorp ("Customer").'
                },
                # Lawyer settled on Net 45 instead of AI's Net 30 -> ACCEPTED_MODIFIED -> Playbook PR!
                {
                    "text": "3. Payment Terms. Customer shall pay undisputed invoices within forty-five (45) days of receipt."
                },
            ],
        )

        rep4 = engine.sync_once()
        assert rep4.feedback_processed == 1
        assert rep4.prs_generated >= 1
        pending_prs = db.list_prs(status="pending")
        assert len(pending_prs) >= 1
        assert pending_prs[0].rule_id == "payment_terms"

        # 5. Lock payment_terms rule, drop a second deal in /precedents, confirm locked rule is NOT overwritten
        pb_locked = load_playbook(playbook_path)
        pb_locked.rules[0].lock_state = "locked"
        pb_locked.rules[0].preferred_position = "LOCKED STANDARD NET 30"
        save_playbook(pb_locked, playbook_path)

        prec_dir_2 = drive_root / "precedents" / "Customer Paper" / "GammaInc"
        build_synthetic_docx(
            prec_dir_2 / "GammaInc_v0.docx",
            [{"text": "3. Payment Terms. Customer shall pay invoices within sixty (60) days."}],
        )
        build_synthetic_docx(
            prec_dir_2 / "GammaInc_Final.docx",
            [{"text": "3. Payment Terms. Customer shall pay invoices within thirty (30) days."}],
        )
        rep5 = engine.sync_once()
        assert rep5.precedents_mined_deals == ["GammaInc"]
        pb_after = load_playbook(playbook_path)
        assert pb_after.rules[0].preferred_position == "LOCKED STANDARD NET 30"

        # 6. Delete template from /templates -> removed from RulebookDB
        tpl_path.unlink()
        rep6 = engine.sync_once()
        assert rep6.templates_removed == 1
        assert db.list_templates() == []
    finally:
        db.close()


def test_drive_cli_init_dry_run_sync_and_status(tmp_path: Path) -> None:
    runner = CliRunner()
    local_root = tmp_path / "drive"
    db_path = tmp_path / "rulebook.db"
    pb_path = tmp_path / "playbook.yaml"
    cache_dir = tmp_path / "cache"

    res_init = runner.invoke(
        app,
        [
            "drive",
            "init",
            "--local-root",
            str(local_root),
            "--db",
            str(db_path),
            "--playbook",
            str(pb_path),
            "--cache-dir",
            str(cache_dir),
        ],
    )
    assert res_init.exit_code == 0, res_init.output
    for name in WATCHED_FOLDERS:
        assert (local_root / name).is_dir()

    build_synthetic_docx(
        local_root / "templates" / "Sample_Template.docx",
        [{"text": "1. Payment Terms. Customer shall pay within 30 days."}],
    )

    res_dry = runner.invoke(
        app,
        [
            "drive",
            "sync",
            "--local-root",
            str(local_root),
            "--db",
            str(db_path),
            "--playbook",
            str(pb_path),
            "--cache-dir",
            str(cache_dir),
            "--dry-run",
        ],
    )
    assert res_dry.exit_code == 0, res_dry.output
    assert "DRY RUN" in res_dry.output
    assert "would_sync" in res_dry.output

    res_status = runner.invoke(
        app,
        ["drive", "status", "--db", str(db_path)],
    )
    assert res_status.exit_code == 0, res_status.output
    assert "Drive Sync Status" in res_status.output


def test_drive_sync_rate_limit_and_daily_spend_guardrails(tmp_path: Path) -> None:
    drive_root = tmp_path / "gdrive_guard"
    cache_dir = tmp_path / "cache_guard"
    playbook_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"

    save_playbook(
        Playbook(
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    preferred_position="Customer shall pay within thirty (30) days.",
                )
            ]
        ),
        playbook_path,
    )

    backend = LocalDriveBackend(drive_root)
    db = RulebookDB(db_path)
    llm_calls = {"count": 0}

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
        llm_calls["count"] += 1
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
                        "risk_level": "medium",
                        "internal_why": "Standard is Net-30.",
                        "external_rationale": "Standard Net-30 terms.",
                    }
                ]
            }
        )

    engine = DriveSyncEngine(
        backend,
        root_folder_id=".",
        playbook_path=playbook_path,
        db=db,
        cache_dir=cache_dir,
        llm_client=MockLLMClient(handler=mock_handler),
    )

    try:
        engine.init_folders()
        for idx in range(1, 4):
            build_synthetic_docx(
                drive_root / "inbox" / f"Deal_{idx}.docx",
                [
                    {"text": 'Between VendorCo ("Provider") and Client ("Customer").'},
                    {
                        "text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."
                    },
                ],
            )

        # Cycle 1: max_files_per_cycle=2 reviews 2 and defers 1.
        rep1 = engine.sync_once(max_files_per_cycle=2, max_spend_usd=0.0)
        assert rep1.inbox_reviewed == 2
        assert rep1.deferred_inbox_count == 1
        assert any(a.action == "deferred_rate_limit" for a in rep1.actions)

        # Cycle 2: picks up the deferred 3rd file.
        rep2 = engine.sync_once(max_files_per_cycle=2, max_spend_usd=0.0)
        assert rep2.inbox_reviewed == 1
        assert rep2.deferred_inbox_count == 0

        # Cycle 3: daily spend cap reached -> 0 reviewed, 0 LLM calls.
        build_synthetic_docx(
            drive_root / "inbox" / "Deal_4.docx",
            [
                {"text": 'Between VendorCo ("Provider") and Client ("Customer").'},
                {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
            ],
        )
        db.set_sync_meta(engine._today_spend_key(), "1.500000")
        calls_before = llm_calls["count"]
        rep3 = engine.sync_once(max_files_per_cycle=5, max_spend_usd=1.0)
        assert llm_calls["count"] == calls_before
        assert rep3.inbox_reviewed == 0
        assert rep3.deferred_inbox_count == 1
        assert any(a.action == "deferred_spend_cap" for a in rep3.actions)
    finally:
        db.close()


def test_parse_deal_value_from_filename_and_customer_ready_strip(tmp_path: Path) -> None:
    assert parse_deal_value_from_filename("Acme_MSA_$250k.docx") == (250000.0, "Acme_MSA")
    assert parse_deal_value_from_filename("Acme MSA ($1.5M).docx") == (1500000.0, "Acme MSA")
    assert parse_deal_value_from_filename("Acme_MSA_USD75,000.docx") == (75000.0, "Acme_MSA")
    assert parse_deal_value_from_filename("Acme_MSA_ACV_300k.docx") == (300000.0, "Acme_MSA")
    assert parse_deal_value_from_filename("Acme_MSA_150k.docx") == (150000.0, "Acme_MSA")
    assert parse_deal_value_from_filename("Acme_MSA_2026-04-24_v2.docx") == (
        None,
        "Acme_MSA_2026-04-24_v2",
    )
    assert parse_deal_value_from_filename("Section_9_Order_Form_100.docx") == (
        None,
        "Section_9_Order_Form_100",
    )
    assert parse_deal_value_from_filename("$250k.docx") == (250000.0, "Contract")

    drive_root = tmp_path / "gdrive_val"
    cache_dir = tmp_path / "cache_val"
    playbook_path = tmp_path / "playbook.yaml"
    db_path = tmp_path / "rulebook.db"

    save_playbook(
        Playbook(
            rules=[
                PlaybookRule(
                    clause_id="payment_terms",
                    title="Payment Terms",
                    preferred_position="Customer shall pay within thirty (30) days.",
                )
            ]
        ),
        playbook_path,
    )

    backend = LocalDriveBackend(drive_root)
    db = RulebookDB(db_path)

    def mock_handler(system_prompt: str, user_prompt: str) -> str:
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
        assert '"deal_value": 250000.0' in user_prompt
        return json.dumps(
            {
                "evaluations": [
                    {
                        "paragraph_index": 1,
                        "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                        "target_span": "ninety (90) days",
                        "replacement_span": "thirty (30) days",
                        "risk_level": "medium",
                        "internal_why": "Standard is Net-30.",
                        "external_rationale": "Standard Net-30 terms.",
                    }
                ]
            }
        )

    engine = DriveSyncEngine(
        backend,
        root_folder_id=".",
        playbook_path=playbook_path,
        db=db,
        cache_dir=cache_dir,
        llm_client=MockLLMClient(handler=mock_handler),
    )

    try:
        engine.init_folders()
        build_synthetic_docx(
            drive_root / "inbox" / "Acme_MSA_$250k.docx",
            [
                {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
                {"text": "2. Payment Terms. Customer shall pay invoices within ninety (90) days."},
            ],
        )

        rep1 = engine.sync_once()
        assert rep1.inbox_reviewed == 1
        assert rep1.ready_uploaded == 1

        manifests = db.list_manifests()
        assert len(manifests) == 1
        assert manifests[0].deal_value == 250000.0

        assert (drive_root / "for-legal-review" / "Acme_MSA_$250k_AI_v1.docx").exists()
        assert (drive_root / "ready-to-send" / "Acme_MSA_Customer_Ready.docx").exists()
        assert not any("$250k" in p.name for p in (drive_root / "ready-to-send").iterdir())

        # Lawyer drops Acme_MSA_Lawyer_v2.docx (without $250k) -> matches & refreshes stripped Customer_Ready
        build_synthetic_docx(
            drive_root / "reviewed-by-legal" / "Acme_MSA_Lawyer_v2.docx",
            [
                {"text": 'Between VendorCo ("Provider") and Acme ("Customer").'},
                {
                    "text": "2. Payment Terms. Customer shall pay invoices within forty-five (45) days."
                },
            ],
        )
        rep2 = engine.sync_once()
        assert rep2.feedback_processed == 1
        assert rep2.prs_generated >= 1
        assert (drive_root / "ready-to-send" / "Acme_MSA_Customer_Ready.docx").exists()
        assert not any("$250k" in p.name for p in (drive_root / "ready-to-send").iterdir())
    finally:
        db.close()


def test_clean_deal_stem_strips_workflow_suffixes_without_redos() -> None:
    # Normal workflow suffixes keep the pre-fix stripping behaviour,
    # including multi-token suffixes.
    assert _clean_deal_stem("Acme_MSA_Lawyer_v2.docx") == "acme_msa"
    assert _clean_deal_stem("Acme_MSA_Lawyer_Final.docx") == "acme_msa"
    assert _clean_deal_stem("Acme_AI_v1_Reviewed.docx") == "acme"
    assert _clean_deal_stem("Acme_MSA_reviewed.docx") == "acme_msa"
    assert _clean_deal_stem("Acme_Customer Ready.docx") == "acme"
    assert _clean_deal_stem("Acme_final_clean.docx") == "acme"
    assert _clean_deal_stem("Acme_MSA.docx") == "acme_msa"

    # WC-14 CodeQL py/redos regression: a tab-heavy crafted name made the
    # old regex backtrack exponentially (213 chars exceeded a 3s timer).
    # With a non-matching tail the suffix is left in place and normalized.
    crafted = "\tlawyer" + "\t\tlawyer" * 30 + "!.docx"
    assert _clean_deal_stem(crafted) == "_".join(["lawyer"] * 31)
    # A fully matching tab-separated suffix still strips completely.
    assert _clean_deal_stem("Acme" + "\tlawyer" * 30 + ".docx") == "acme"
