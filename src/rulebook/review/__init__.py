"""Contract Dependency Graph, 4-gate surgical redliner, and closed-loop Playbook PR feedback."""

from rulebook.review.benchmark import benchmark_against_ground_truth
from rulebook.review.feedback import (
    analyze_feedback,
    analyze_inline_feedback,
    consolidate_prs,
)
from rulebook.review.graph import build_contract_graph, get_clause_context
from rulebook.review.redline_agent import review_document

__all__ = [
    "analyze_feedback",
    "analyze_inline_feedback",
    "benchmark_against_ground_truth",
    "build_contract_graph",
    "consolidate_prs",
    "get_clause_context",
    "review_document",
]
