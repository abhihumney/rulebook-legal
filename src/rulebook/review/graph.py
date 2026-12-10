"""Contract Dependency Graph: Party Roles, Defined Terms & Cross-Reference/Override Edges."""

from __future__ import annotations

import os
import re
from typing import Literal

from rulebook.llm.client import (
    LLMClient,
    complete_json_with_options,
    resolve_stage_reasoning_effort,
)
from rulebook.models import (
    ContractGraph,
    CrossReferenceEdge,
    DefinedTerm,
    DocumentTree,
    PartyRoleMap,
)

# Patterns for defined terms like: ("Term"), (the "Term"), hereinafter "Term", "Term" means ...
PAREN_TERM_RE = re.compile(
    r'\((?:the\s+|each\s+a\s+|collectively,?\s+the\s+|hereinafter\s+)?["“]([A-Z][A-Za-z0-9\s\-/]{1,45})["”]\)'
)
MEANS_TERM_RE = re.compile(
    r'(?:^|[\s.;:])["“]([A-Z][A-Za-z0-9\s\-/]{1,45})["”]\s+(?:means|shall mean|refers to)\b'
)
CAPITALIZED_PHRASE_RE = re.compile(r"\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,3})\b")

CROSS_REF_RE = re.compile(
    r"(?P<prefix>notwithstanding|subject to|except as set forth in|pursuant to|under|in accordance with|as defined in|section|sections|clause|article|exhibit|schedule)?\s*"
    r"(?:Sections?|Clauses?|Articles?)\s+(\d+(?:\.\d+)*)"
    r"(?:\s*(?:and|,|or|through|-)\s*(\d+(?:\.\d+)*))*",
    re.IGNORECASE,
)

SEMANTIC_RISK_LINKS: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    (
        "liability_vs_indemnity",
        ("limitation of liability", "aggregate liability", "liability cap", "in no event shall"),
        ("indemnif", "hold harmless", "defend", "third-party claim"),
    ),
    (
        "liability_vs_privacy",
        ("limitation of liability", "aggregate liability", "consequential damages"),
        ("personal data", "data breach", "security incident", "confidential"),
    ),
    (
        "ip_vs_confidentiality",
        ("intellectual property", "ownership", "feedback"),
        ("confidential information", "proprietary"),
    ),
]


def _extract_party_roles_heuristic(
    doc: DocumentTree, our_role: Literal["vendor", "customer"]
) -> PartyRoleMap:
    head_text = "\n".join(p.text_accepted for p in doc.paragraphs[:20])
    vendor_labels: list[str] = []
    customer_labels: list[str] = []

    vendor_candidates = ["Vendor", "Provider", "Supplier", "Licensor", "Contractor", "Seller"]
    extra_co = os.environ.get("RULEBOOK_COMPANY_NAME", "").strip()
    if extra_co:
        vendor_candidates.append(extra_co)
    for label in vendor_candidates:
        if re.search(rf'\b["“]?{re.escape(label)}["”]?\b', head_text):
            vendor_labels.append(label)
    for label in ("Customer", "Client", "Subscriber", "Licensee", "Buyer", "Company"):
        if re.search(rf'\b["“]?{label}["”]?\b', head_text):
            customer_labels.append(label)

    if not vendor_labels:
        vendor_labels = ["Provider", "Vendor"]
    if not customer_labels:
        customer_labels = ["Customer", "Client"]

    if our_role == "vendor":
        return PartyRoleMap(
            us_labels=vendor_labels,
            counterparty_labels=customer_labels,
            our_role="vendor",
        )
    return PartyRoleMap(
        us_labels=customer_labels,
        counterparty_labels=vendor_labels,
        our_role="customer",
    )


def build_contract_graph(
    doc: DocumentTree,
    *,
    our_role: Literal["vendor", "customer"] = "vendor",
    llm_client: LLMClient | None = None,
) -> ContractGraph:
    """Construct a Document-level Party Map, Defined Terms Registry, and Cross-Reference Graph."""
    party_map = _extract_party_roles_heuristic(doc, our_role)

    defined_terms: list[DefinedTerm] = []
    seen_terms: set[str] = set()
    section_map: dict[str, list[int]] = {}

    for p in doc.paragraphs:
        if p.section_number:
            section_map.setdefault(p.section_number, []).append(p.index)

        text = p.text_accepted.strip()
        if not text:
            continue

        for pattern in (PAREN_TERM_RE, MEANS_TERM_RE):
            for m in pattern.finditer(text):
                term = m.group(1).strip()
                if term and term.lower() not in seen_terms:
                    seen_terms.add(term.lower())
                    defined_terms.append(
                        DefinedTerm(
                            term=term,
                            definition=text[:600],
                            section=p.section_number,
                            paragraph_index=p.index,
                        )
                    )

    cross_refs: list[CrossReferenceEdge] = []
    for p in doc.paragraphs:
        text = p.text_accepted.strip()
        if not text:
            continue
        for m in CROSS_REF_RE.finditer(text):
            prefix = (m.group("prefix") or "").lower()
            target_sec = m.group(2)
            if not target_sec or target_sec == p.section_number:
                continue
            rel_type: Literal["explicit_ref", "override", "semantic_risk_link"] = (
                "override"
                if any(k in prefix for k in ("notwithstanding", "subject to", "except"))
                else "explicit_ref"
            )
            target_indices = section_map.get(target_sec, [])
            cross_refs.append(
                CrossReferenceEdge(
                    source_paragraph=p.index,
                    source_section=p.section_number,
                    target_section=target_sec,
                    target_paragraph=target_indices[0] if target_indices else None,
                    relation_type=rel_type,
                    excerpt=text[max(0, m.start() - 30) : min(len(text), m.end() + 50)],
                )
            )

    # Semantic high-risk cross-clause edges (e.g., Liability Cap <-> Indemnification / Privacy).
    for _, group_a_kws, group_b_kws in SEMANTIC_RISK_LINKS:
        a_paras = [
            p for p in doc.paragraphs if any(kw in p.text_accepted.lower() for kw in group_a_kws)
        ]
        b_paras = [
            p for p in doc.paragraphs if any(kw in p.text_accepted.lower() for kw in group_b_kws)
        ]
        for pa in a_paras[:4]:
            for pb in b_paras[:4]:
                if pa.index == pb.index:
                    continue
                cross_refs.append(
                    CrossReferenceEdge(
                        source_paragraph=pa.index,
                        source_section=pa.section_number,
                        target_section=pb.section_number,
                        target_paragraph=pb.index,
                        relation_type="semantic_risk_link",
                        excerpt=f"Semantic risk link: Section {pa.section_number} <-> Section {pb.section_number}",
                    )
                )

    if llm_client is not None and doc.paragraphs:
        preamble = "\n".join(
            p.text_accepted for p in doc.paragraphs[:15] if p.text_accepted.strip()
        )
        if preamble:
            try:
                base_effort = str(
                    getattr(getattr(llm_client, "settings", None), "reasoning_effort", "") or ""
                )
                refined = complete_json_with_options(
                    llm_client,
                    "Identify which party labels refer to US vs COUNTERPARTY in this agreement.",
                    f"Our commercial role is: {our_role}.\n\nPreamble:\n{preamble[:3000]}",
                    PartyRoleMap,
                    reasoning_effort=resolve_stage_reasoning_effort(base_effort, "party_map"),
                )
                if refined.us_labels:
                    party_map = refined
            except Exception:  # noqa: BLE001, S110 - LLM party refinement is optional; the heuristic party map remains
                # Deterministic heuristic remains safe fallback.
                pass

    return ContractGraph(
        party_map=party_map,
        defined_terms=defined_terms,
        cross_references=cross_refs,
        section_map=section_map,
    )


def get_clause_context(
    graph: ContractGraph, paragraph_index: int, doc: DocumentTree
) -> dict[str, object]:
    """Return 1-hop dependency context for a clause: used defined terms + linked sections."""
    p = next((x for x in doc.paragraphs if x.index == paragraph_index), None)
    if p is None:
        return {
            "party_map": graph.party_map.model_dump(),
            "defined_terms": [],
            "linked_clauses": [],
        }

    text = p.text_accepted
    used_terms = [
        dt.model_dump()
        for dt in graph.defined_terms
        if re.search(rf"\b{re.escape(dt.term)}\b", text)
    ]

    linked_indices: set[int] = set()
    linked_reasons: dict[int, str] = {}
    for edge in graph.cross_references:
        if edge.source_paragraph == paragraph_index and edge.target_paragraph is not None:
            linked_indices.add(edge.target_paragraph)
            linked_reasons[edge.target_paragraph] = f"{edge.relation_type}: {edge.excerpt}"
        elif edge.target_paragraph == paragraph_index:
            linked_indices.add(edge.source_paragraph)
            linked_reasons[edge.source_paragraph] = f"incoming_{edge.relation_type}: {edge.excerpt}"

    linked_clauses = []
    for idx in sorted(linked_indices):
        lp = next((x for x in doc.paragraphs if x.index == idx), None)
        if lp:
            linked_clauses.append(
                {
                    "paragraph_index": lp.index,
                    "section": lp.section_number,
                    "reason": linked_reasons.get(idx, ""),
                    "text": lp.text_accepted[:800],
                }
            )

    return {
        "party_map": graph.party_map.model_dump(),
        "defined_terms": used_terms[:10],
        "linked_clauses": linked_clauses[:6],
    }
