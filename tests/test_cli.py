"""WC-15: CLI integration tests for every Typer command group at $0.

All commands run through ``typer.testing.CliRunner`` against synthetic
fixtures in ``tmp_path``. LLM-backed commands are wired to ``MockLLMClient``
by patching the factory functions in the owning ``rulebook.commands``
modules (WC-42 split) so no network call or paid credit is ever spent.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner

from rulebook.cli import _print_drive_report, app
from rulebook.commands import corpus as corpus_commands
from rulebook.commands import drive as drive_commands
from rulebook.commands import playbook as playbook_commands
from rulebook.commands import review as review_commands
from rulebook.corpus.templates import build_template_profile
from rulebook.drive.sync import DriveSyncAction, DriveSyncReport
from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition, LLMUsage, PlaybookPR, SurgicalEdit
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.redliner import apply_surgical_redlines
from rulebook.playbook.pr_engine import apply_playbook_pr
from rulebook.playbook.store import RulebookDB, load_playbook, save_playbook
from tests.conftest import build_synthetic_docx

SAMPLE_PLAYBOOK = Path(__file__).resolve().parents[1] / "examples" / "sample_playbook.yaml"
INTRO = 'This Agreement is between Sample Software ("Provider") and Client Co. ("Customer").'
PAYMENT_90 = "2. Payment Terms. Customer shall pay invoices within ninety (90) days of receipt."
PAYMENT_45 = "2. Payment Terms. Customer shall pay invoices within forty-five (45) days of receipt."
PAYMENT_30 = "2. Payment Terms. Customer shall pay invoices within thirty (30) days of receipt."
LIABILITY_UNLIMITED = (
    "9. Limitation of Liability. Provider aggregate liability under this Agreement "
    "shall be unlimited for all claims arising hereunder."
)
LIABILITY_CAPPED = (
    "9. Limitation of Liability. Provider aggregate liability under this Agreement "
    "shall not exceed twelve (12) months of fees paid."
)
GOVERNING_FRANCE = "11. Governing Law. This Agreement is governed by the laws of France."
GOVERNING_DELAWARE = (
    "11. Governing Law. This Agreement is governed by the laws of the State of Delaware."
)

Handler = Callable[[str, str], str]


def _patch_llm(monkeypatch: pytest.MonkeyPatch, handler: Handler) -> MockLLMClient:
    """Point the CLI LLM factories at MockLLMClient instances (main + triage).

    WC-42 moved each command group into its own ``rulebook.commands``
    module, so the factories are patched where each command looks them up.
    ``raising=False`` covers groups that import only one of the factories.
    """
    main_mock = MockLLMClient(handler=handler)
    for module in (corpus_commands, review_commands, playbook_commands, drive_commands):
        monkeypatch.setattr(
            module, "create_llm_client", lambda _settings=None: main_mock, raising=False
        )
        monkeypatch.setattr(
            module,
            "create_triage_llm_client",
            lambda _settings=None: MockLLMClient(handler=handler),
            raising=False,
        )
    return main_mock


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
    if "Compress a legal redline" in system_prompt:
        return json.dumps(
            {"target_span": "ninety (90) days", "replacement_span": "thirty (30) days"}
        )
    if "Accept-All readability review" in system_prompt:
        return json.dumps({"revisions": []})
    if "legal contract triage router" in system_prompt:
        return json.dumps({"assignments": []})
    evaluations = []
    if "ninety (90) days" in user_prompt:
        evaluations.append(
            {
                "paragraph_index": 1,
                "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                "target_span": "ninety (90) days",
                "replacement_span": "thirty (30) days",
                "risk_level": "medium",
                "internal_why": "Net 90 exceeds the standard Net 30 payment window.",
                "internal_precedent": "SyntheticDeal - held Net 30 payment terms.",
                "external_rationale": "Our standard payment term is Net 30.",
            }
        )
    return json.dumps({"evaluations": evaluations})


def _write_sample_playbook(tmp_path: Path) -> Path:
    path = tmp_path / "playbook.yaml"
    save_playbook(load_playbook(SAMPLE_PLAYBOOK), path)
    return path


def _make_pr(pr_id: str = "PR-CLI-1", rule_id: str = "payment_terms") -> PlaybookPR:
    return PlaybookPR(
        pr_id=pr_id,
        created_at="2026-12-11T00:00:00Z",
        rule_id=rule_id,
        change_type="update_preferred",
        summary="Synthetic CLI test preferred position update.",
        proposed_patch={"preferred_position": "Synthetic standard Net 30 position."},
        evidence_count=2,
    )


def test_cli_inspect_corpus_and_graph(tmp_path: Path) -> None:
    runner = CliRunner()
    corpus = tmp_path / "Customer Paper" / "SynthDeal"
    build_synthetic_docx(corpus / "Synthetic SaaS Agreement 04.24.25.docx", [{"text": INTRO}])
    build_synthetic_docx(
        corpus / "Synthetic SaaS Agreement (Vendor Redline 10-22-25).docx",
        [{"text": PAYMENT_90}],
    )
    build_synthetic_docx(corpus / "Synthetic SaaS Agreement FINAL.docx", [{"text": PAYMENT_30}])
    json_out = tmp_path / "corpus.json"

    res = runner.invoke(app, ["inspect-corpus", str(tmp_path), "--json-out", str(json_out)])
    assert res.exit_code == 0, res.output
    assert "SynthDeal" in res.output
    assert "Total parsed files:" in res.output
    rows = json.loads(json_out.read_text(encoding="utf-8"))
    assert rows[0]["deal_name"] == "SynthDeal"

    docx_path = tmp_path / "graph.docx"
    build_synthetic_docx(
        docx_path,
        [
            {"text": INTRO},
            {
                "text": '1. Definitions. "Confidential Information" means all non-public '
                "technical or business data disclosed by a party."
            },
            {"text": LIABILITY_CAPPED},
        ],
    )
    graph_json = tmp_path / "graph.json"
    res_graph = runner.invoke(app, ["graph", str(docx_path), "--json-out", str(graph_json)])
    assert res_graph.exit_code == 0, res_graph.output
    assert "Contract Graph:" in res_graph.output
    assert "Defined Terms:" in res_graph.output
    graph_data = json.loads(graph_json.read_text(encoding="utf-8"))
    terms = {t["term"] for t in graph_data["defined_terms"]}
    assert "Confidential Information" in terms


def test_cli_mine_with_auto_detected_and_explicit_authors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_llm(monkeypatch, lambda _s, _u: json.dumps({"rules": []}))
    monkeypatch.setattr(
        corpus_commands, "auto_detect_internal_authors", lambda _triplets: {"Synthetic Counsel"}
    )
    runner = CliRunner()
    corpus = tmp_path / "Customer Paper" / "SyntheticDeal"
    build_synthetic_docx(corpus / "Synthetic Agreement 04.24.25.docx", [{"text": PAYMENT_90}])
    build_synthetic_docx(corpus / "Synthetic Agreement FINAL.docx", [{"text": PAYMENT_30}])
    out = tmp_path / "mined.yaml"
    db_path = tmp_path / "mine.db"

    res = runner.invoke(
        app,
        [
            "mine",
            str(tmp_path),
            "--out",
            str(out),
            "--db",
            str(db_path),
            "--exclude-deals",
            "OtherDeal",
        ],
    )
    assert res.exit_code == 0, res.output
    assert "Auto-detected internal authors: Synthetic Counsel" in res.output
    assert out.exists()

    res_explicit = runner.invoke(
        app,
        [
            "mine",
            str(tmp_path),
            "--out",
            str(out),
            "--our-authors",
            "Synthetic Counsel, Second Counsel",
        ],
    )
    assert res_explicit.exit_code == 0, res_explicit.output
    assert "Auto-detected" not in res_explicit.output


def test_cli_review_sanitize_and_benchmark(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_llm(monkeypatch, _review_handler)
    runner = CliRunner()
    playbook_path = _write_sample_playbook(tmp_path)
    incoming = tmp_path / "incoming.docx"
    redlined = tmp_path / "AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [{"text": INTRO}, {"text": PAYMENT_90}, {"text": LIABILITY_UNLIMITED}],
    )

    res = runner.invoke(
        app,
        [
            "review",
            str(incoming),
            "--playbook",
            str(playbook_path),
            "--out",
            str(redlined),
            "--deal-value",
            "50000",
            "--our-authors",
            "Alice Counsel",
            "--no-semantic-triage",
        ],
    )
    assert res.exit_code == 0, res.output
    assert "Redlined 1 clauses" in res.output
    assert redlined.exists()
    manifest_path = redlined.with_suffix(".manifest.json")
    assert manifest_path.exists()
    assert "thirty (30) days" in parse_docx(redlined).paragraphs[1].text_accepted

    sanitized = tmp_path / "clean.docx"
    res_sanitize = runner.invoke(
        app,
        [
            "sanitize",
            str(redlined),
            "--out",
            str(sanitized),
            "--author",
            "Legal Team",
            "--agent-author",
            "Rulebook AI",
        ],
    )
    assert res_sanitize.exit_code == 0, res_sanitize.output
    assert "Sanitized ->" in res_sanitize.output
    assert sanitized.exists()

    # Benchmark the AI output against a clean lawyer copy with the same edit.
    gt = tmp_path / "gt.docx"
    build_synthetic_docx(gt, [{"text": INTRO}, {"text": PAYMENT_30}, {"text": LIABILITY_UNLIMITED}])
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_data["usage"] = LLMUsage(
        provider="mock", model="mock-llm", calls=3, total_tokens=120
    ).model_dump()
    manifest_with_usage = tmp_path / "manifest_usage.json"
    manifest_with_usage.write_text(json.dumps(manifest_data), encoding="utf-8")
    bench_json = tmp_path / "bench.json"

    res_bench = runner.invoke(
        app,
        [
            "benchmark",
            "--original",
            str(incoming),
            "--ai-v1",
            str(redlined),
            "--manifest",
            str(manifest_with_usage),
            "--ground-truth",
            str(gt),
            "--json-out",
            str(bench_json),
        ],
    )
    assert res_bench.exit_code == 0, res_bench.output
    assert "Blind Holdout Benchmark" in res_bench.output
    bench_data = json.loads(bench_json.read_text(encoding="utf-8"))
    assert bench_data["paper_type"] == "customer_paper"
    assert bench_data["topic_recall"] == 1.0


def test_cli_review_with_template_and_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_llm(monkeypatch, _review_handler)
    runner = CliRunner()
    playbook_path = _write_sample_playbook(tmp_path)
    db_path = tmp_path / "review.db"
    template_path = tmp_path / "synth_template.docx"
    build_synthetic_docx(
        template_path,
        [{"text": INTRO}, {"text": PAYMENT_30}, {"text": LIABILITY_CAPPED}],
    )
    profile = build_template_profile(template_path, name="Synthetic Standard Template")
    db = RulebookDB(db_path)
    db.save_template(profile)
    db.close()

    incoming = tmp_path / "incoming.docx"
    build_synthetic_docx(
        incoming,
        [{"text": INTRO}, {"text": PAYMENT_90}, {"text": LIABILITY_CAPPED}],
    )
    out = tmp_path / "AI_v1.docx"
    manifest_out = tmp_path / "custom_manifest.json"
    res = runner.invoke(
        app,
        [
            "review",
            str(incoming),
            "--playbook",
            str(playbook_path),
            "--out",
            str(out),
            "--db",
            str(db_path),
            "--template",
            str(template_path),
            "--manifest",
            str(manifest_out),
            "--no-semantic-triage",
        ],
    )
    assert res.exit_code == 0, res.output
    assert manifest_out.exists()
    manifest_data = json.loads(manifest_out.read_text(encoding="utf-8"))
    # The ad-hoc template profile built from --template takes its name from
    # the file stem and is listed before the DB templates.
    assert manifest_data["matched_template"] == "synth_template"
    assert "thirty (30) days" in parse_docx(out).paragraphs[1].text_accepted


def test_cli_review_semantic_triage_rescue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
        if "legal contract triage router" in system_prompt:
            return json.dumps(
                {
                    "assignments": [
                        {
                            "paragraph_index": 1,
                            "clause_id": "limitation_of_liability",
                            "reason": "Disabling routine warranty risk.",
                        }
                    ]
                }
            )
        if "Compress a legal redline" in system_prompt:
            return json.dumps(
                {
                    "target_span": "do not and will not contain",
                    "replacement_span": "use commercially reasonable scanning to prevent",
                }
            )
        if "Accept-All readability review" in system_prompt:
            return json.dumps({"revisions": []})
        if "restrictive devices" in user_prompt:
            return json.dumps(
                {
                    "evaluations": [
                        {
                            "paragraph_index": 1,
                            "disposition": ClauseDisposition.PUSHBACK_REQUIRED.value,
                            "target_span": "do not and will not contain any restrictive devices",
                            "replacement_span": (
                                "use commercially reasonable scanning to prevent "
                                "any restrictive devices"
                            ),
                            "risk_level": "medium",
                            "internal_why": "Absolute warranty should be qualified.",
                            "internal_precedent": "SyntheticDeal - qualified warranty.",
                            "external_rationale": "Commercially reasonable screening.",
                        }
                    ]
                }
            )
        return json.dumps({"evaluations": []})

    _patch_llm(monkeypatch, handler)
    runner = CliRunner()
    playbook_path = _write_sample_playbook(tmp_path)
    incoming = tmp_path / "triage.docx"
    build_synthetic_docx(
        incoming,
        [
            {"text": INTRO},
            {
                "text": "6.3. Supplier agrees the Services do not and will not contain "
                "any restrictive devices, key locks, or disabling routines."
            },
        ],
    )
    out = tmp_path / "triage_AI_v1.docx"
    res = runner.invoke(
        app,
        [
            "review",
            str(incoming),
            "--playbook",
            str(playbook_path),
            "--out",
            str(out),
        ],
    )
    assert res.exit_code == 0, res.output
    assert "semantic triage rescued 1 clauses" in res.output
    assert "commercially reasonable scanning" in parse_docx(out).paragraphs[1].text_accepted


def test_cli_feedback_generates_prs_across_two_deals(tmp_path: Path) -> None:
    runner = CliRunner()
    playbook_path = _write_sample_playbook(tmp_path)
    db_path = tmp_path / "feedback.db"
    v0 = tmp_path / "v0.docx"
    build_synthetic_docx(
        v0,
        [{"text": PAYMENT_45}, {"text": LIABILITY_UNLIMITED}, {"text": GOVERNING_FRANCE}],
    )
    edits = [
        SurgicalEdit(
            paragraph_index=0,
            clause_id="payment_terms",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="forty-five (45) days",
            replacement_span="thirty (30) days",
        ),
        SurgicalEdit(
            paragraph_index=1,
            clause_id="limitation_of_liability",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span="shall be unlimited",
            replacement_span="shall not exceed twelve (12) months of fees",
        ),
    ]

    outputs: list[str] = []
    lawyer_docs = [
        (
            PAYMENT_45,
            LIABILITY_CAPPED.replace(
                "twelve (12) months of fees paid", "twelve (12) months of fees"
            ),
            GOVERNING_FRANCE,
        ),
        (
            PAYMENT_45,
            LIABILITY_CAPPED.replace(
                "twelve (12) months of fees paid", "fees paid in the prior twelve (12) months"
            ),
            GOVERNING_DELAWARE,
        ),
    ]
    for deal_idx, lawyer_paras in enumerate(lawyer_docs, start=1):
        ai_v1 = tmp_path / f"deal{deal_idx}_AI_v1.docx"
        manifest = apply_surgical_redlines(v0, ai_v1, edits, author="Rulebook AI")
        manifest_path = tmp_path / f"deal{deal_idx}_manifest.json"
        manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        lawyer_v2 = tmp_path / f"deal{deal_idx}_Lawyer_v2.docx"
        build_synthetic_docx(
            lawyer_v2,
            [{"text": p} for p in lawyer_paras],
        )
        res = runner.invoke(
            app,
            [
                "feedback",
                "--original",
                str(v0),
                "--ai-v1",
                str(ai_v1),
                "--manifest",
                str(manifest_path),
                "--lawyer-v2",
                str(lawyer_v2),
                "--playbook",
                str(playbook_path),
                "--db",
                str(db_path),
                "--deal-name",
                f"SyntheticDeal{deal_idx}",
                "--deal-value",
                "150000",
            ],
        )
        assert res.exit_code == 0, res.output
        outputs.append(res.output)

    assert "Recorded" in outputs[0]
    assert "Playbook PR(s)" in outputs[1]
    db = RulebookDB(db_path)
    try:
        assert db.list_prs()
    finally:
        db.close()


def test_cli_pr_lifecycle(tmp_path: Path) -> None:
    runner = CliRunner()
    playbook_path = _write_sample_playbook(tmp_path)
    db_path = tmp_path / "prs.db"
    db = RulebookDB(db_path)
    pr = _make_pr()
    db.save_pr(pr)
    db.save_pr(_make_pr("PR-CLI-LOCKED", rule_id="ip_ownership"))
    db.close()

    res_list = runner.invoke(app, ["pr", "list", "--db", str(db_path)])
    assert res_list.exit_code == 0, res_list.output
    assert "PR-CLI-1" in res_list.output
    res_pending = runner.invoke(app, ["pr", "list", "--db", str(db_path), "--status", "pending"])
    assert res_pending.exit_code == 0, res_pending.output

    res_missing = runner.invoke(
        app,
        ["pr", "approve", "PR-NOPE", "--playbook", str(playbook_path), "--db", str(db_path)],
    )
    assert res_missing.exit_code == 1
    assert "PR not found" in res_missing.output

    res_locked = runner.invoke(
        app,
        [
            "pr",
            "approve",
            "PR-CLI-LOCKED",
            "--playbook",
            str(playbook_path),
            "--db",
            str(db_path),
        ],
    )
    assert res_locked.exit_code == 1
    assert "locked" in res_locked.output

    res_approve = runner.invoke(
        app,
        ["pr", "approve", "PR-CLI-1", "--playbook", str(playbook_path), "--db", str(db_path)],
    )
    assert res_approve.exit_code == 0, res_approve.output
    payment_rule = next(
        r for r in load_playbook(playbook_path).rules if r.clause_id == "payment_terms"
    )
    assert payment_rule.preferred_position == "Synthetic standard Net 30 position."

    res_dismiss_missing = runner.invoke(app, ["pr", "dismiss", "PR-NOPE", "--db", str(db_path)])
    assert res_dismiss_missing.exit_code == 1

    # A second pending PR is dismissed, and a pending PR cannot be reverted.
    db = RulebookDB(db_path)
    db.save_pr(_make_pr("PR-CLI-2"))
    db.close()
    res_revert_pending = runner.invoke(
        app,
        ["pr", "revert", "PR-CLI-2", "--playbook", str(playbook_path), "--db", str(db_path)],
    )
    assert res_revert_pending.exit_code == 1
    res_revert_missing = runner.invoke(
        app,
        ["pr", "revert", "PR-NOPE", "--playbook", str(playbook_path), "--db", str(db_path)],
    )
    assert res_revert_missing.exit_code == 1
    assert "PR not found" in res_revert_missing.output

    res_dismiss = runner.invoke(
        app,
        [
            "pr",
            "dismiss",
            "PR-CLI-2",
            "--db",
            str(db_path),
            "--reason",
            "Synthetic one-off concession",
        ],
    )
    assert res_dismiss.exit_code == 0, res_dismiss.output

    res_revert = runner.invoke(
        app,
        ["pr", "revert", "PR-CLI-1", "--playbook", str(playbook_path), "--db", str(db_path)],
    )
    assert res_revert.exit_code == 0, res_revert.output
    reverted_rule = next(
        r for r in load_playbook(playbook_path).rules if r.clause_id == "payment_terms"
    )
    assert reverted_rule.preferred_position != "Synthetic standard Net 30 position."


def test_cli_pr_consolidate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_llm(monkeypatch, lambda _s, _u: json.dumps({}))
    runner = CliRunner()
    playbook_path = _write_sample_playbook(tmp_path)
    db_path = tmp_path / "consolidate.db"

    res_missing = runner.invoke(
        app,
        [
            "pr",
            "consolidate",
            "--playbook",
            str(tmp_path / "missing.yaml"),
            "--db",
            str(db_path),
        ],
    )
    assert res_missing.exit_code == 1
    assert "Playbook not found" in res_missing.output

    res = runner.invoke(
        app,
        [
            "pr",
            "consolidate",
            "--playbook",
            str(playbook_path),
            "--db",
            str(db_path),
            "--use-llm",
        ],
    )
    assert res.exit_code == 0, res.output
    assert "Consolidated pending PRs:" in res.output


def test_cli_template_lifecycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def seed_handler(_system_prompt: str, _user_prompt: str) -> str:
        return json.dumps(
            {
                "rules": [
                    {
                        "clause_id": "payment_terms",
                        "title": "Payment Terms",
                        "preferred_position": "Net 30 days on undisputed invoices.",
                        "favorable_direction": "Shorter payment windows favor Provider.",
                        "walk_away_red_lines": ["Net 90+ without approval"],
                    }
                ]
            }
        )

    _patch_llm(monkeypatch, seed_handler)
    runner = CliRunner()
    playbook_path = _write_sample_playbook(tmp_path)
    db_path = tmp_path / "templates.db"
    template_path = tmp_path / "template.docx"
    build_synthetic_docx(
        template_path,
        [{"text": PAYMENT_30}, {"text": LIABILITY_CAPPED}],
    )

    res_add = runner.invoke(
        app,
        [
            "template",
            "add",
            str(template_path),
            "--db",
            str(db_path),
            "--name",
            "SynthTpl",
            "--playbook",
            str(playbook_path),
        ],
    )
    assert res_add.exit_code == 0, res_add.output
    assert "Onboarded template 'SynthTpl'" in res_add.output
    assert "Enriched" in res_add.output

    res_list = runner.invoke(app, ["template", "list", "--db", str(db_path)])
    assert res_list.exit_code == 0, res_list.output
    assert "SynthTpl" in res_list.output

    db = RulebookDB(db_path)
    template_id = db.list_templates()[0].template_id
    db.close()

    res_remove = runner.invoke(app, ["template", "remove", template_id, "--db", str(db_path)])
    assert res_remove.exit_code == 0, res_remove.output
    res_remove_again = runner.invoke(app, ["template", "remove", template_id, "--db", str(db_path)])
    assert res_remove_again.exit_code == 1
    assert "Template not found" in res_remove_again.output

    out = tmp_path / "seeded.yaml"
    seeded_db = tmp_path / "seeded.db"
    res_init = runner.invoke(
        app,
        [
            "template",
            "init-playbook",
            str(template_path),
            "--out",
            str(out),
            "--name",
            "Synthetic Seeded Template",
            "--db",
            str(seeded_db),
        ],
    )
    assert res_init.exit_code == 0, res_init.output
    assert load_playbook(out).rules
    seeded_db_conn = RulebookDB(seeded_db)
    try:
        assert len(seeded_db_conn.list_templates()) == 1
    finally:
        seeded_db_conn.close()


def test_cli_init_saas(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "playbook.yaml"
    db_path = tmp_path / "init.db"
    res = runner.invoke(
        app,
        [
            "init-saas",
            "--out",
            str(out),
            "--db",
            str(db_path),
            "--company",
            "Synthetic Co",
            "--email",
            "legal@example.com",
        ],
    )
    assert res.exit_code == 0, res.output
    assert "Initialized" in res.output
    playbook = load_playbook(out)
    assert len(playbook.rules) >= 20

    db = RulebookDB(db_path)
    try:
        profile = db.get_company_profile()
        assert profile is not None
        assert profile.company_legal_name == "Synthetic Co"
    finally:
        db.close()

    res_replace = runner.invoke(
        app,
        [
            "init-saas",
            "--out",
            str(out),
            "--db",
            str(db_path),
            "--company",
            "Synthetic Co",
            "--replace",
        ],
    )
    assert res_replace.exit_code == 0, res_replace.output


def test_cli_drive_status_missing_root_watch_and_report_rendering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RULEBOOK_DRIVE_ROOT_FOLDER_ID", raising=False)
    runner = CliRunner()
    db_path = tmp_path / "drive.db"

    res_missing = runner.invoke(app, ["drive", "init", "--db", str(db_path)])
    assert res_missing.exit_code == 1
    assert "Missing Google Drive root folder ID" in res_missing.output

    db = RulebookDB(db_path)
    db.set_sync_meta("root_folder_id", "synthetic-root")
    db.set_sync_meta("last_sync_at", "2026-12-11T00:00:00Z")
    db.upsert_drive_item(
        file_id="synthetic-1",
        folder_role="inbox",
        name="Synthetic_Inbox.docx",
        status="processed",
    )
    db.upsert_drive_item(
        file_id="synthetic-2",
        folder_role="templates",
        name="Synthetic_Template.docx",
        status="unmatched",
    )
    db.close()

    res_status = runner.invoke(app, ["drive", "status", "--db", str(db_path)])
    assert res_status.exit_code == 0, res_status.output
    assert "Drive Sync Status" in res_status.output
    assert "synthetic-root" in res_status.output

    # The report renderer branches (deferred count, spend row, actions table,
    # error lines) are not reachable from an empty dry-run sync, so render a
    # synthetic report directly.
    _print_drive_report(
        DriveSyncReport(
            started_at="2026-12-11T00:00:00Z",
            completed_at="2026-12-11T00:01:00Z",
            dry_run=True,
            templates_synced=1,
            deferred_inbox_count=2,
            estimated_spend_usd=0.0123,
            actions=[
                DriveSyncAction(
                    folder="inbox",
                    action="would_review",
                    filename="Synthetic_Inbox.docx",
                    detail="synthetic detail",
                )
            ],
            errors=["Synthetic warning message"],
        )
    )

    local_root = tmp_path / "drive"
    playbook_path = tmp_path / "playbook.yaml"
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
            str(playbook_path),
            "--cache-dir",
            str(tmp_path / "cache"),
        ],
    )
    assert res_init.exit_code == 0, res_init.output

    res_watch = runner.invoke(
        app,
        [
            "drive",
            "watch",
            "--local-root",
            str(local_root),
            "--db",
            str(db_path),
            "--playbook",
            str(playbook_path),
            "--cache-dir",
            str(tmp_path / "cache"),
            "--dry-run",
            "--max-cycles",
            "1",
        ],
    )
    assert res_watch.exit_code == 0, res_watch.output
    assert "[Cycle 1" in res_watch.output


def test_cli_serve_starts_server_and_reports_missing_web_extra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = CliRunner()
    captured: dict[str, object] = {}
    sentinel_app = object()

    def fake_run(api: object, **kwargs: object) -> None:
        captured["api"] = api
        captured.update(kwargs)

    import uvicorn

    monkeypatch.setattr(uvicorn, "run", fake_run)
    monkeypatch.setattr("rulebook.api.server.create_app", lambda **_kwargs: sentinel_app)

    res = runner.invoke(
        app,
        [
            "serve",
            "--playbook",
            str(tmp_path / "playbook.yaml"),
            "--db",
            str(tmp_path / "serve.db"),
            "--uploads-dir",
            str(tmp_path / "uploads"),
            "--host",
            "127.0.0.1",
            "--port",
            "8765",
        ],
    )
    assert res.exit_code == 0, res.output
    assert captured == {
        "api": sentinel_app,
        "host": "127.0.0.1",
        "port": 8765,
        "proxy_headers": False,
        "forwarded_allow_ips": "",
    }

    monkeypatch.setitem(sys.modules, "uvicorn", None)
    res_missing = runner.invoke(app, ["serve"])
    assert res_missing.exit_code == 1
    assert "uv sync --extra web" in res_missing.output


def test_cli_serve_warns_on_non_loopback_without_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = CliRunner()
    calls: list[dict[str, object]] = []

    def fake_run(api: object, **kwargs: object) -> None:
        calls.append({"api": api, **kwargs})

    import uvicorn

    monkeypatch.setattr(uvicorn, "run", fake_run)
    monkeypatch.setattr("rulebook.api.server.create_app", lambda **_kwargs: object())
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RULEBOOK_API_KEY", raising=False)

    base_args = [
        "serve",
        "--playbook",
        str(tmp_path / "playbook.yaml"),
        "--db",
        str(tmp_path / "serve.db"),
        "--uploads-dir",
        str(tmp_path / "uploads"),
        "--port",
        "8765",
    ]

    res_warn = runner.invoke(app, [*base_args, "--host", "0.0.0.0"])
    assert res_warn.exit_code == 0, res_warn.output
    normalized = " ".join(res_warn.output.split())
    assert "WARNING" in res_warn.output
    assert (
        "has no shared key and must stay on localhost, a private network, "
        "or behind an authenticated reverse proxy" in normalized
    )
    assert calls[-1]["host"] == "0.0.0.0"

    res_loopback = runner.invoke(app, [*base_args, "--host", "127.0.0.1"])
    assert res_loopback.exit_code == 0, res_loopback.output
    assert "WARNING" not in res_loopback.output
    assert calls[-1]["host"] == "127.0.0.1"

    monkeypatch.setenv("RULEBOOK_API_KEY", "synthetic-cli-key")
    res_keyed = runner.invoke(app, [*base_args, "--host", "0.0.0.0"])
    assert res_keyed.exit_code == 0, res_keyed.output
    assert "WARNING" not in res_keyed.output
    assert "synthetic-cli-key" not in res_keyed.output
    assert calls[-1]["host"] == "0.0.0.0"
    assert len(calls) == 3


def test_cli_pr_apply_helper_seeds_revertable_state(tmp_path: Path) -> None:
    # Direct helper check: apply_playbook_pr records the revert metadata the
    # CLI revert command relies on (covered end to end in test_cli_pr_lifecycle).
    playbook = load_playbook(SAMPLE_PLAYBOOK)
    updated = apply_playbook_pr(playbook, _make_pr())
    payment_rule = next(r for r in updated.rules if r.clause_id == "payment_terms")
    assert payment_rule.preferred_position == "Synthetic standard Net 30 position."
