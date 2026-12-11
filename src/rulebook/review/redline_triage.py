"""Semantic routing and unmatched-paragraph triage gates for the redline agent."""

from __future__ import annotations

import concurrent.futures
import json
import warnings
from collections.abc import Callable
from typing import Literal

from rulebook.llm.client import (
    LLMClient,
    complete_json_with_options,
)
from rulebook.models import (
    CommentNode,
    ContractGraph,
    DocumentTree,
    ParagraphNode,
    Playbook,
    PlaybookRule,
    TrackedChange,
)
from rulebook.review.graph import get_clause_context
from rulebook.review.redline_company import _adjacent_table_cells, _adjacent_table_excerpt
from rulebook.review.redline_invariants import _is_mid_sentence_split
from rulebook.review.redline_schemas import _TriageAssignment, _TriageBatchResponse
from rulebook.review.redline_text import _stage_effort


def _general_saas_risk_rule(role: Literal["vendor", "customer"]) -> PlaybookRule:
    """Built-in fallback guardrail rule for material SaaS risks outside the 14 Playbook topics."""
    return PlaybookRule(
        clause_id="general_saas_risk",
        title="General Commercial SaaS Risk Guardrails",
        our_role=role,
        favorable_direction=(
            "Standard mutual commercial protections, Vendor operational control over SaaS infrastructure, "
            "and Effective-Date-anchored committed terms."
        ),
        preferred_position=(
            "Vendor maintains standard SaaS platform-managed encryption and operational control (never "
            "customer-held decryption kill-switches or responsibility for customer-owned endpoints), committed "
            "terms commence on the Effective Date rather than post-acceptance sign-off, regulatory exits are "
            "limited to binding legal prohibitions, and operational commitments exclude uncompensated 24x7 "
            "dedicated staffing, change freezes, or ex parte injunctions on billing disputes."
        ),
        walk_away_red_lines=[
            "Customer-controlled BYOK hardware KMS decryption kill-switches enabling unilateral instant service cutoff.",
            "Vendor obligation to manage or warrant security settings on customer-owned endpoints or workstations.",
            "Committed subscription term clocks gated on subjective post-configuration acceptance sign-off.",
            "Unilateral termination rights triggered by non-binding regulatory 'discouragement' rather than legal prohibition.",
            "Uncompensated 24x7 dedicated engineering standby, change freezes, or ex parte injunctions overriding cure/suspension rights.",
        ],
    )


def _semantic_route_document(
    paragraphs: list[tuple[ParagraphNode, str]],
    current_rules_by_idx: dict[int, list[str]],
    playbook: Playbook,
    llm_client: LLMClient,
    *,
    chunk_size: int = 120,
    on_chunk_done: Callable[[int, int], None] | None = None,
) -> list[_TriageAssignment]:
    """Pillar 1: Whole-document semantic routing & misroute correction."""
    if not paragraphs or not playbook.rules:
        return []

    valid_ids = {r.clause_id for r in playbook.rules} | {"general_saas_risk"}
    rule_catalog = [
        {
            "clause_id": r.clause_id,
            "title": r.title,
            "summary": r.preferred_position[:160],
        }
        for r in playbook.rules
    ]
    rule_catalog.append(
        {
            "clause_id": "general_saas_risk",
            "title": "General Commercial SaaS Risk Guardrails",
            "summary": (
                "Material commercial/operational SaaS traps outside other rules (e.g., BYOK kill-switches, "
                "24x7 standby freezes, ex parte injunctions, acceptance-gated term clocks)."
            ),
        }
    )

    triage_system = (
        "You are a legal contract triage router. Given `playbook_rules` and a compact map of all substantive "
        "contract paragraphs (each showing `current_rules` from initial keyword matching), assign unmatched "
        "paragraphs AND correct any misrouted paragraphs.\n"
        "RULES:\n"
        "1. UNMATCHED (`current_rules: []`): Assign any legally relevant paragraph creating a commercial/legal "
        "obligation, right, remedy, restriction, or risk to its best `clause_id` (and optional `secondary_clause_id` "
        "if it spans two rules), using `general_saas_risk` for material traps outside the listed Playbook rules.\n"
        "2. MISROUTED (`current_rules` is wrong or incomplete): Emit an assignment with `override_existing: true` "
        "when `current_rules` routed to the wrong primary rule (for example, a security/BYOK/encryption/workstation "
        "clause misrouted to `warranties` solely because it said 'warrants' -> set `clause_id: \"data_privacy_security\"`, "
        "`override_existing: true`), or omit `override_existing` (false) to add a missing `secondary_clause_id`.\n"
        "3. OMIT paragraphs whose `current_rules` is already accurate and complete, and OMIT purely administrative "
        "recitals, signature blocks, table-of-contents entries, or harmless boilerplate.\n"
        "4. Only emit `clause_id` and `secondary_clause_id` values verbatim from `playbook_rules`."
    )

    triage_cache_prefix = json.dumps({"playbook_rules": rule_catalog}, indent=2)
    chunks = [paragraphs[i : i + chunk_size] for i in range(0, len(paragraphs), chunk_size)]

    def _run_chunk(chunk: list[tuple[ParagraphNode, str]]) -> list[_TriageAssignment]:
        valid_indices = {p.index for p, _ in chunk}
        payload = {
            "paragraphs": [
                {
                    "paragraph_index": p.index,
                    "section": p.section_number,
                    "heading": p.heading[:80],
                    **({"parent_heading": p.parent_heading[:80]} if p.parent_heading else {}),
                    "current_rules": current_rules_by_idx.get(p.index, []),
                    "text": text[:360],
                }
                for p, text in chunk
            ],
        }
        resp = complete_json_with_options(
            llm_client,
            triage_system,
            json.dumps(payload, indent=2),
            _TriageBatchResponse,
            cache_prefix=triage_cache_prefix,
            reasoning_effort=_stage_effort(llm_client, "semantic_triage"),
        )
        out: list[_TriageAssignment] = []
        for item in resp.assignments:
            if item.paragraph_index not in valid_indices or item.clause_id not in valid_ids:
                continue
            if item.secondary_clause_id and item.secondary_clause_id not in valid_ids:
                item.secondary_clause_id = ""
            if item.secondary_clause_id == item.clause_id:
                item.secondary_clause_id = ""
            out.append(item)
        return out

    all_assignments: list[_TriageAssignment] = []
    total_tr = len(chunks)
    if total_tr <= 1:
        for idx_tr, ch in enumerate(chunks, start=1):
            try:
                all_assignments.extend(_run_chunk(ch))
            except Exception as exc:  # noqa: BLE001 - semantic triage chunk skipped with a warning; other chunks still assign
                warnings.warn(f"Semantic triage chunk skipped due to error: {exc}")
            if on_chunk_done is not None:
                on_chunk_done(idx_tr, total_tr)
    else:
        tr_done = 1
        try:
            all_assignments.extend(_run_chunk(chunks[0]))
        except Exception as exc:  # noqa: BLE001 - semantic triage chunk skipped with a warning; other chunks still assign
            warnings.warn(f"Semantic triage chunk skipped due to error: {exc}")
        if on_chunk_done is not None:
            on_chunk_done(tr_done, total_tr)
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(6, max(1, len(chunks) - 1))
        ) as pool:
            futs = [pool.submit(_run_chunk, ch) for ch in chunks[1:]]
            for fut in concurrent.futures.as_completed(futs):
                tr_done += 1
                try:
                    all_assignments.extend(fut.result())
                except Exception as exc:  # noqa: BLE001 - semantic triage chunk skipped with a warning; other chunks still assign
                    warnings.warn(f"Semantic triage chunk skipped due to error: {exc}")
                if on_chunk_done is not None:
                    on_chunk_done(tr_done, total_tr)
    return all_assignments


def _triage_unmatched_paragraphs(
    unmatched: list[tuple[ParagraphNode, str]],
    playbook: Playbook,
    llm_client: LLMClient,
    chunk_size: int = 35,
    on_chunk_done: Callable[[int, int], None] | None = None,
) -> dict[int, str]:
    """Semantically route substantive non-keyword paragraphs to matching PlaybookRules."""
    if not unmatched or not playbook.rules:
        return {}

    rules_by_id = {r.clause_id: r for r in playbook.rules}
    rule_catalog = [
        {
            "clause_id": r.clause_id,
            "title": r.title,
            "summary": r.preferred_position[:160],
        }
        for r in playbook.rules
    ]
    triage_system = (
        "You are a legal contract triage router. Given a list of Playbook rules and a batch of "
        "substantive contract paragraphs that missed exact keyword matching, assign each legally "
        "relevant paragraph to the SINGLE best-matching clause_id from playbook_rules.\n"
        "RULES:\n"
        "1. Assign a clause_id whenever the paragraph creates a commercial or legal obligation, right, "
        "remedy, restriction, or risk covered by that rule (for example: malicious code or restrictive "
        "devices -> warranties; IP infringement remedies -> indemnification or ip_ownership; business "
        "continuity, audit, subcontracting, or security policies -> data_privacy_security, sla_support, "
        "or assignment).\n"
        "2. OMIT purely administrative recitals, signature blocks, table-of-contents entries, or "
        "boilerplate definitions with no commercial risk.\n"
        "3. Only emit clause_id values that exist verbatim in playbook_rules."
    )

    chunks = [unmatched[i : i + chunk_size] for i in range(0, len(unmatched), chunk_size)]

    def _run_chunk(chunk: list[tuple[ParagraphNode, str]]) -> dict[int, str]:
        valid_indices = {p.index for p, _ in chunk}
        payload = {
            "playbook_rules": rule_catalog,
            "paragraphs": [
                {
                    "paragraph_index": p.index,
                    "section": p.section_number,
                    "heading": p.heading[:80],
                    **({"parent_heading": p.parent_heading[:80]} if p.parent_heading else {}),
                    "text": text[:500],
                }
                for p, text in chunk
            ],
        }
        resp = complete_json_with_options(
            llm_client,
            triage_system,
            json.dumps(payload, indent=2),
            _TriageBatchResponse,
            reasoning_effort=_stage_effort(llm_client, "semantic_triage"),
        )
        out: dict[int, str] = {}
        for item in resp.assignments:
            if item.paragraph_index in valid_indices and item.clause_id in rules_by_id:
                out[item.paragraph_index] = item.clause_id
        return out

    assignments: dict[int, str] = {}
    total_tr = len(chunks)
    if total_tr <= 1:
        for idx_tr, ch in enumerate(chunks, start=1):
            try:
                assignments.update(_run_chunk(ch))
            except Exception as exc:  # noqa: BLE001 - semantic triage chunk skipped with a warning; other chunks still assign
                warnings.warn(f"Semantic triage chunk skipped due to error: {exc}")
            if on_chunk_done is not None:
                on_chunk_done(idx_tr, total_tr)
    else:
        tr_done = 0
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(6, max(1, len(chunks) - 1))
        ) as pool:
            futs = [pool.submit(_run_chunk, ch) for ch in chunks]
            for fut in concurrent.futures.as_completed(futs):
                tr_done += 1
                try:
                    assignments.update(fut.result())
                except Exception as exc:  # noqa: BLE001 - semantic triage chunk skipped with a warning; other chunks still assign
                    warnings.warn(f"Semantic triage chunk skipped due to error: {exc}")
                if on_chunk_done is not None:
                    on_chunk_done(tr_done, total_tr)
    return assignments


def _counterparty_markup_for_paragraph(
    p: ParagraphNode,
    our_authors_norm: set[str] | None,
) -> tuple[list[TrackedChange], list[CommentNode]]:
    """Return tracked changes and comments attributable to the counterparty."""
    if our_authors_norm is None:
        return list(p.tracked_changes), list(p.comments)
    tcs = [tc for tc in p.tracked_changes if tc.author.strip().lower() not in our_authors_norm]
    comments = [c for c in p.comments if c.author.strip().lower() not in our_authors_norm]
    return tcs, comments


def _compact_clause_item(
    p: ParagraphNode,
    text: str,
    graph: ContractGraph,
    doc: DocumentTree,
    *,
    is_our_paper: bool = False,
    cp_tcs: list[TrackedChange] | None = None,
    cp_comments: list[CommentNode] | None = None,
    template_baseline_text: str | None = None,
) -> dict[str, object]:
    ctx = get_clause_context(graph, p.index, doc)
    terms = [
        {"term": dt["term"], "definition": str(dt["definition"])[:220]}
        for dt in ctx.get("defined_terms", [])[:5]  # type: ignore[index]
    ]
    linked = [
        {
            "section": lc["section"],
            "reason": str(lc["reason"])[:120],
            "text": str(lc["text"])[:240],
        }
        for lc in ctx.get("linked_clauses", [])[:3]  # type: ignore[index]
    ]
    item: dict[str, object] = {
        "paragraph_index": p.index,
        "section": p.section_number,
        "clause_text": text,
        "defined_terms": terms,
        "linked_clauses": linked,
    }
    para_by_idx = {dp.index: dp for dp in doc.paragraphs}
    prev_p = para_by_idx.get(p.index - 1)
    next_p = para_by_idx.get(p.index + 1)
    if prev_p is not None and _is_mid_sentence_split(prev_p, p):
        prev_txt = (prev_p.text_accepted or prev_p.text_original).strip()
        item["split_prev_paragraph"] = {
            "paragraph_index": prev_p.index,
            "text": prev_txt[-260:],
        }
    if next_p is not None and _is_mid_sentence_split(p, next_p):
        next_txt = (next_p.text_accepted or next_p.text_original).strip()
        item["split_next_paragraph"] = {
            "paragraph_index": next_p.index,
            "text": next_txt[:260],
        }
    table_excerpt = _adjacent_table_excerpt(doc, p.index)
    if table_excerpt:
        item["adjacent_table_excerpt"] = table_excerpt
    table_cells = _adjacent_table_cells(doc, p.index)
    if table_cells:
        item["adjacent_table_cells"] = table_cells
    if is_our_paper:
        item["our_template_text"] = (
            template_baseline_text
            if template_baseline_text is not None
            else p.text_original.strip()
        )
        item["counterparty_proposed_text"] = p.text_accepted.strip()
        item["counterparty_changes"] = [
            {"type": tc.change_type, "author": tc.author, "text": tc.text[:250]}
            for tc in (cp_tcs or [])[:10]
        ]
        item["counterparty_comments"] = [
            {"author": c.author, "text": c.text[:250]} for c in (cp_comments or [])[:5]
        ]
    return item
