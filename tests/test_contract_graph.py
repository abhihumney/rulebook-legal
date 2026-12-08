"""Tests for the Contract Dependency Graph (Defined Terms, Party Roles, Cross-References)."""

from __future__ import annotations

from pathlib import Path

from rulebook.ooxml.parser import parse_docx
from rulebook.review.graph import build_contract_graph, get_clause_context
from tests.conftest import build_synthetic_docx


def test_contract_graph_extracts_defined_terms_and_cross_clause_overrides(tmp_path: Path) -> None:
    doc_path = tmp_path / "msa.docx"
    build_synthetic_docx(
        doc_path,
        [
            {
                "text": 'This Master Services Agreement is between CloudCo Inc. ("Provider") and Buyer Corp. ("Customer").'
            },
            {
                "text": '1. Definitions. "Confidential Information" means all non-public technical or business data disclosed by a party.'
            },
            {
                "text": "9. Limitation of Liability. Except as set forth in Section 14, neither party's aggregate liability shall exceed 12 months fees."
            },
            {
                "text": "14. Indemnification. Notwithstanding Section 9, Provider shall indemnify Customer without limit for any breach of Confidential Information."
            },
        ],
    )

    doc = parse_docx(doc_path)
    graph = build_contract_graph(doc, our_role="vendor")

    assert "Provider" in graph.party_map.us_labels
    assert "Customer" in graph.party_map.counterparty_labels

    term_names = {dt.term for dt in graph.defined_terms}
    assert "Provider" in term_names
    assert "Customer" in term_names
    assert "Confidential Information" in term_names

    # Verify cross-reference & override edges between Section 9 and Section 14
    edges = graph.cross_references
    assert any(
        e.source_section == "14" and e.target_section == "9" and e.relation_type == "override"
        for e in edges
    )
    assert any(e.relation_type == "semantic_risk_link" for e in edges)

    # Verify 1-hop context for Section 14 includes both "Confidential Information" and Section 9
    ctx_14 = get_clause_context(graph, 3, doc)
    ctx_terms = {dt["term"] for dt in ctx_14["defined_terms"]}
    assert "Confidential Information" in ctx_terms
    linked_secs = {lc["section"] for lc in ctx_14["linked_clauses"]}
    assert "9" in linked_secs
