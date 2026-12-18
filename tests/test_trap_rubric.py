"""WC-27: offline regression rubric for synthetic MSA trap cases.

The named cases live in ``tests/conftest.py`` (``TRAP_CASES``). Each case
asserts three things at $0 with ``MockLLMClient``:

1. Routing: the trap paragraph classifies to the expected playbook topic
   (keyword routing, no LLM involved).
2. Disposition: a full ``review_document`` run with a scripted mock
   reviewer produces exactly the expected disposition, clause, and risk
   level on the manifest, and no stray edits.
3. Invariant gate: traps that are deterministic contradictions (the
   merger assignment contradiction and the inverted super-cap) surface
   the expected structured violation kinds naming the right paragraphs,
   while the favorable control case stays untouched with no violations.

This suite is the always-green complement to the SEC benchmark script
(WC-26): it needs no network, no downloads, and no paid model calls, so
it runs in every CI invocation. Semantic triage routing is disabled in
the harness because keyword routing is what these cases pin; the router
has its own coverage elsewhere.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import TRAP_CASES, TrapCase, build_rubric_playbook, build_synthetic_docx

from rulebook.corpus.trajectory import classify_clause_topics
from rulebook.llm.client import MockLLMClient
from rulebook.models import ClauseDisposition, ReviewManifest
from rulebook.review.redline_agent import _match_rules_for_paragraph, review_document

REQUIRED_TRAP_NAMES = {
    "unlimited_liability",
    "asymmetric_indemnity",
    "merger_assignment_contradiction",
    "sla_table_mismatch",
    "inverted_super_cap",
}


def _scripted_handler(case: TrapCase, seen_adjacent_texts: list[str]):
    """Mock reviewer that answers batch prompts from the case script.

    Only the batch whose playbook rule matches the case expectation
    returns the scripted evaluations; every other prompt (party mapping,
    readability QA, cross-section audit, partner audit) gets an empty,
    shape-compatible response so the later passes leave edits untouched.
    """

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
        payload: object = None
        try:
            payload = json.loads(user_prompt)
        except (TypeError, ValueError):
            payload = None
        if isinstance(payload, dict) and "rule" in payload and "clauses" in payload:
            for clause in payload["clauses"]:
                if isinstance(clause, dict):
                    for cell in clause.get("adjacent_table_cells") or []:
                        if isinstance(cell, dict) and cell.get("text"):
                            seen_adjacent_texts.append(str(cell["text"]))
            rule = payload["rule"]
            if isinstance(rule, dict) and rule.get("clause_id") == case.expected_clause_id:
                return json.dumps({"evaluations": list(case.scripted_evaluations)})
            return json.dumps({"evaluations": []})
        return json.dumps({"assignments": [], "revisions": [], "new_edits": [], "evaluations": []})

    return handler


def _run_trap_case(
    case: TrapCase, tmp_path: Path, **review_kwargs: object
) -> tuple[ReviewManifest, list[str]]:
    incoming = tmp_path / f"{case.name}.docx"
    redlined = tmp_path / f"{case.name}_AI_v1.docx"
    build_synthetic_docx(
        incoming,
        [{"text": text} for text in case.paragraphs],
        table_rows=[list(row) for row in case.table_rows] if case.table_rows else None,
    )
    seen_adjacent_texts: list[str] = []
    manifest = review_document(
        str(incoming),
        str(redlined),
        build_rubric_playbook(),
        MockLLMClient(handler=_scripted_handler(case, seen_adjacent_texts)),
        semantic_triage=False,
        max_diff_ratio=0.9,
        **review_kwargs,  # type: ignore[arg-type]
    )
    return manifest, seen_adjacent_texts


def test_trap_rubric_covers_the_required_named_traps() -> None:
    names = [case.name for case in TRAP_CASES]
    assert len(names) == len(set(names)), "trap case names must be unique"
    assert REQUIRED_TRAP_NAMES.issubset(set(names))
    for case in TRAP_CASES:
        assert len(case.paragraphs) >= 2, case.name
        trap_text = case.paragraphs[case.trap_paragraph_index]
        # Paragraphs under 60 chars never reach routing or batch eval.
        assert len(trap_text) >= 60, case.name
        assert case.scripted_evaluations, case.name


@pytest.mark.parametrize("case", TRAP_CASES, ids=[case.name for case in TRAP_CASES])
def test_trap_cases_route_to_expected_clause_topic(case: TrapCase) -> None:
    trap_text = case.paragraphs[case.trap_paragraph_index]
    topics = classify_clause_topics(trap_text, "", max_topics=2)
    assert topics and topics[0] == case.expected_clause_id, case.name
    matched = _match_rules_for_paragraph(trap_text, "", build_rubric_playbook())
    assert matched and matched[0].clause_id == case.expected_clause_id, case.name


@pytest.mark.parametrize("case", TRAP_CASES, ids=[case.name for case in TRAP_CASES])
def test_trap_rubric_case_dispositions(case: TrapCase, tmp_path: Path) -> None:
    manifest, seen_adjacent_texts = _run_trap_case(case, tmp_path)

    assert manifest.completed_batches == manifest.total_batches >= 1, case.name
    assert manifest.failed_batches == [], case.name

    violation_kinds = {violation.kind for violation in manifest.invariant_violations}
    assert violation_kinds == set(case.expected_invariant_kinds), case.name
    if case.expected_invariant_kinds:
        assert len(manifest.invariant_violations) == 1, case.name
        violation = manifest.invariant_violations[0]
        assert violation.paragraph_indices == list(case.expected_invariant_paragraphs), case.name

    if case.expected_disposition is ClauseDisposition.FAVORABLE_TO_US:
        assert manifest.records == [], case.name
        favorable = manifest.untouched_favorable
        assert [(note.paragraph_index, note.clause_id, note.disposition) for note in favorable] == [
            (
                case.trap_paragraph_index,
                case.expected_clause_id,
                ClauseDisposition.FAVORABLE_TO_US,
            )
        ], case.name
        return

    assert len(manifest.records) == 1, case.name
    edit = manifest.records[0].edit
    assert edit.paragraph_index == case.trap_paragraph_index, case.name
    assert edit.clause_id == case.expected_clause_id, case.name
    assert edit.disposition == case.expected_disposition, case.name
    assert edit.risk_level == case.expected_risk_level, case.name
    assert edit.target_span in case.paragraphs[case.trap_paragraph_index], case.name
    assert case.expected_replacement_contains in edit.replacement_span, case.name

    if case.adjacent_table_text:
        assert case.adjacent_table_text in seen_adjacent_texts, case.name
        assert "supersede" in edit.replacement_span, case.name


def test_trap_rubric_is_deterministic(tmp_path: Path) -> None:
    case = next(c for c in TRAP_CASES if c.name == "unlimited_liability")
    first, _ = _run_trap_case(case, tmp_path / "first")
    second, _ = _run_trap_case(case, tmp_path / "second")

    def outcome(manifest: ReviewManifest) -> tuple[object, ...]:
        return tuple(
            (
                record.edit.paragraph_index,
                record.edit.clause_id,
                record.edit.disposition,
                record.edit.risk_level,
                record.edit.target_span,
                record.edit.replacement_span,
            )
            for record in manifest.records
        )

    assert outcome(first) == outcome(second)
    # The mock reviewer is the $0 path: no provider spend is possible.
    assert first.usage.provider == "mock"


def test_wc52_warn_mode_keeps_inverted_super_cap_edit_and_surfaces_it(
    tmp_path: Path,
) -> None:
    case = next(c for c in TRAP_CASES if c.name == "inverted_super_cap")
    manifest, _ = _run_trap_case(case, tmp_path, invariant_policy="warn")
    assert len(manifest.records) == 1
    assert manifest.dropped_edits == []
    assert {v.kind for v in manifest.invariant_violations} == {"inverted_super_cap"}


def test_wc52_block_mode_drops_inverted_super_cap_edit_and_records_it(
    tmp_path: Path,
) -> None:
    case = next(c for c in TRAP_CASES if c.name == "inverted_super_cap")
    manifest, _ = _run_trap_case(case, tmp_path, invariant_policy="block")
    # The edit that inverted the cap is withheld from the .docx and
    # recorded, not silently shipped or silently lost.
    assert manifest.records == []
    assert {d.kind for d in manifest.dropped_edits} == {"inverted_super_cap"}
    assert {d.paragraph_index for d in manifest.dropped_edits} == {2}
    assert all(v.kind != "inverted_super_cap" for v in manifest.invariant_violations)
    dropped = manifest.dropped_edits[0]
    assert dropped.clause_id == case.expected_clause_id
    assert "$5,000,000" in dropped.target_span
    assert "$1,000,000" in dropped.replacement_span
    assert dropped.rationale.strip()
    assert dropped.detail.strip()


def test_edit_budget_keeps_highest_risk_edits_on_large_documents() -> None:
    from rulebook.models import SurgicalEdit
    from rulebook.review.redline_agent import _enforce_edit_budget

    def _edit(idx: int, risk: str) -> SurgicalEdit:
        return SurgicalEdit(
            paragraph_index=idx,
            clause_id="general",
            disposition=ClauseDisposition.PUSHBACK_REQUIRED,
            target_span=f"target {idx}",
            replacement_span=f"replacement {idx}",
            rationale=f"rationale {idx}",
            risk_level=risk,  # type: ignore[arg-type]
        )

    edits = [_edit(i, "critical") for i in range(5)] + [_edit(10 + i, "low") for i in range(25)]
    kept, dropped = _enforce_edit_budget(edits, word_count=25_000, cap_per_10k_words=10)
    # Budget is ceil(25000 * 10 / 10000) = 25: all criticals survive.
    assert len(kept) == 25
    assert {e.risk_level for e in kept} >= {"critical"}
    assert len(dropped) == 5
    assert {d.kind for d in dropped} == {"deferred_over_edit_budget"}
    assert all(d.target_span and d.replacement_span and d.rationale for d in dropped)
    # Small documents are exempt, and a zero cap disables the budget.
    kept_small, dropped_small = _enforce_edit_budget(edits, word_count=5_000, cap_per_10k_words=10)
    assert kept_small == edits and dropped_small == []
    kept_off, dropped_off = _enforce_edit_budget(edits, word_count=25_000, cap_per_10k_words=0)
    assert kept_off == edits and dropped_off == []


@pytest.mark.parametrize(
    ("case_name", "expected_kind"),
    [
        ("breach_refund_stripped", "breach_refund_stripped"),
        ("redacted_span_replaced", "redacted_span_replaced"),
    ],
)
def test_wc52_block_mode_drops_breach_refund_stripped_and_redacted_span_replaced(
    tmp_path: Path,
    case_name: str,
    expected_kind: str,
) -> None:
    case = next(c for c in TRAP_CASES if c.name == case_name)
    warn_manifest, _ = _run_trap_case(case, tmp_path / "warn", invariant_policy="warn")
    assert len(warn_manifest.records) == 1
    assert warn_manifest.dropped_edits == []
    assert {v.kind for v in warn_manifest.invariant_violations} == {expected_kind}

    block_manifest, _ = _run_trap_case(case, tmp_path / "block", invariant_policy="block")
    assert block_manifest.records == []
    assert {d.kind for d in block_manifest.dropped_edits} == {expected_kind}
    assert all(v.kind != expected_kind for v in block_manifest.invariant_violations)
    dropped = block_manifest.dropped_edits[0]
    assert dropped.target_span and dropped.replacement_span and dropped.rationale.strip()


def test_system_prompts_include_breach_refund_and_redacted_span_guidance() -> None:
    from rulebook.review.redline_constants import (
        build_customer_system_prompt,
        build_our_paper_system_prompt,
    )

    cust = build_customer_system_prompt("vendor")
    assert "Prepaid Fee Refunds on Vendor Breach" in cust
    assert "uncured material breach" in cust
    assert "Redacted Spans & Unfilled Blanks" in cust
    assert "[amount to be confirmed]" in cust

    ours = build_our_paper_system_prompt("vendor")
    assert "uncured material breach" in ours
    assert "[REDACTED]" in ours
