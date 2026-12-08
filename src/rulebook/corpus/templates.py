"""Template onboarding, 5-gram shingle fingerprinting, silent-edit detection, and Day-1 seeding."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from rulebook.llm.client import LLMClient
from rulebook.models import (
    DocumentTree,
    Playbook,
    PlaybookRule,
    TemplateClause,
    TemplateProfile,
)
from rulebook.ooxml.parser import parse_document

TOC_LINE_RE = re.compile(r"(?:\.{4,}|\t)\s*\d+\s*$")
WORD_RE = re.compile(r"[a-z0-9]+")


def _classify_topic_safe(
    text: str, heading: str = "", *, parent_heading: str = ""
) -> str:
    # Local import avoids circular import between templates.py and trajectory.py.
    from rulebook.corpus.trajectory import classify_clause_topic

    return classify_clause_topic(text, heading, parent_heading=parent_heading)


def compute_shingle_hashes(doc: DocumentTree, n: int = 5) -> set[str]:
    """Compute SHA-256 12-hex digests of contiguous lowercase n-grams across a document."""
    tokens: list[str] = []
    for p in doc.paragraphs:
        txt = (p.text_accepted or p.text_original).strip().lower()
        if txt and not TOC_LINE_RE.search(txt):
            tokens.extend(WORD_RE.findall(txt))
    if len(tokens) < n:
        if not tokens:
            return set()
        digest = hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()[:12]
        return {digest}
    return {
        hashlib.sha256(" ".join(tokens[i : i + n]).encode("utf-8")).hexdigest()[:12]
        for i in range(len(tokens) - n + 1)
    }


def build_template_profile(
    path: str | Path,
    *,
    name: str = "",
    our_role: Literal["vendor", "customer"] = "vendor",
    agreement_type: str = "B2B SaaS Agreement",
) -> TemplateProfile:
    """Parse a company's standard .docx/.pdf template into a fingerprint & clause library."""
    path_obj = Path(path)
    doc = parse_document(path_obj)
    clauses: list[TemplateClause] = []
    for p in doc.paragraphs:
        text = p.text_accepted.strip()
        if len(text) < 40 or TOC_LINE_RE.search(text):
            continue
        clauses.append(
            TemplateClause(
                clause_id=_classify_topic_safe(text, p.heading, parent_heading=p.parent_heading),
                section=p.section_number,
                heading=p.heading,
                text=text,
                text_hash=p.text_hash,
            )
        )

    shingles = sorted(compute_shingle_hashes(doc))
    return TemplateProfile(
        template_id=f"tpl-{uuid.uuid4().hex[:8]}",
        name=name.strip() or path_obj.stem,
        agreement_type=agreement_type,
        our_role=our_role,
        source_path=str(path_obj),
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        paragraph_count=len(doc.paragraphs),
        shingles=shingles,
        clauses=clauses,
    )


def match_document_to_templates(
    doc: DocumentTree,
    templates: list[TemplateProfile],
    *,
    threshold: float = 0.35,
) -> tuple[TemplateProfile | None, float]:
    """Return the best matching TemplateProfile when 5-gram containment >= threshold."""
    if not templates:
        return None, 0.0
    doc_shingles = compute_shingle_hashes(doc)
    if not doc_shingles:
        return None, 0.0

    best_tpl: TemplateProfile | None = None
    best_score = 0.0
    for tpl in templates:
        if not tpl.shingles:
            continue
        tpl_set = set(tpl.shingles)
        overlap = len(doc_shingles & tpl_set)
        score = overlap / len(doc_shingles)
        if score > best_score:
            best_score = score
            best_tpl = tpl

    rounded = round(best_score, 4)
    if best_tpl is not None and rounded >= threshold:
        return best_tpl, rounded
    return None, rounded


def detect_silent_template_edits(
    doc: DocumentTree,
    template: TemplateProfile,
) -> dict[int, tuple[str, float]]:
    """Detect paragraphs modified or inserted relative to a matched template without Track Changes.

    Returns mapping: paragraph_index -> (matched_template_text, similarity_ratio).
    Modified template clauses have 0.40 <= similarity < 0.995; net-new insertions have ("", 0.0).
    """
    tpl_hashes = {c.text_hash for c in template.clauses if c.text_hash}
    tpl_clauses = template.clauses
    silent: dict[int, tuple[str, float]] = {}

    for p in doc.paragraphs:
        text = p.text_accepted.strip()
        if len(text) < 40 or TOC_LINE_RE.search(text):
            continue
        if p.text_hash and p.text_hash in tpl_hashes:
            continue

        best_clause: TemplateClause | None = None
        best_ratio = 0.0
        for tc in tpl_clauses:
            qr = difflib.SequenceMatcher(None, text[:260], tc.text[:260]).quick_ratio()
            if qr < 0.45:
                continue
            r = difflib.SequenceMatcher(None, text, tc.text).ratio()
            if r > best_ratio:
                best_ratio = r
                best_clause = tc

        if best_clause is not None and best_ratio >= 0.995:
            continue
        if best_clause is not None and best_ratio >= 0.40:
            silent[p.index] = (best_clause.text, round(best_ratio, 4))
        elif len(text) >= 60:
            silent[p.index] = ("", 0.0)

    return silent


def enrich_playbook_with_template(
    playbook: Playbook,
    template: TemplateProfile,
    *,
    overwrite_baseline: bool = False,
) -> Playbook:
    """Populate PlaybookRule.standard_language deterministically from a TemplateProfile."""
    updated = playbook.model_copy(deep=True)
    by_topic: dict[str, list[TemplateClause]] = {}
    for tc in template.clauses:
        by_topic.setdefault(tc.clause_id, []).append(tc)

    for rule in updated.rules:
        has_lang = bool(rule.standard_language.strip())
        is_baseline = (
            rule.metadata.get("standard_language_source") == "cold_start_baseline"
        )
        if has_lang and not (
            rule.lock_state != "locked" and (overwrite_baseline or is_baseline)
        ):
            continue
        matching = by_topic.get(rule.clause_id, [])
        if not matching:
            continue
        parts: list[str] = []
        total_len = 0
        for tc in matching[:2]:
            snippet = tc.text.strip()
            if total_len + len(snippet) > 900 and parts:
                break
            parts.append(snippet[:900])
            total_len += len(snippet)
        if parts:
            rule.standard_language = "\n\n".join(parts)[:900]
            rule.metadata["standard_language_source"] = f"template:{template.name}"
    return updated


class _SeededRulesResponse(BaseModel):
    rules: list[PlaybookRule] = Field(default_factory=list)


def seed_playbook_from_template(
    template: TemplateProfile,
    llm_client: LLMClient,
    *,
    playbook_name: str = "Rulebook Living Playbook",
) -> Playbook:
    """Synthesize a Day-1 draft Living Playbook directly from an onboarded company template."""
    by_topic: dict[str, list[TemplateClause]] = {}
    for tc in template.clauses:
        by_topic.setdefault(tc.clause_id, []).append(tc)

    topics = [t for t in by_topic if t != "general"] or list(by_topic.keys())
    system_prompt = (
        "You are a senior B2B commercial counsel creating a Day-1 draft Living Playbook from "
        "a company's own standard contract template.\n"
        f"Our party role is: {template.our_role}.\n"
        "For each clause topic provided, synthesize ONE PlaybookRule with:\n"
        "- clause_id (exact topic slug provided as key)\n"
        "- title\n"
        "- lock_state ('draft')\n"
        "- preferred_position (concise summary of the standard position reflected in the template clauses)\n"
        "- favorable_direction (what makes counterparty wording even more favorable to us)\n"
        "- walk_away_red_lines (key risks that directly contradict our standard template)\n"
        "Return strict JSON matching the schema."
    )

    all_rules: list[PlaybookRule] = []
    batch_size = 4
    for i in range(0, len(topics), batch_size):
        batch_topics = topics[i : i + batch_size]
        payload = {
            topic: [
                {"section": tc.section, "heading": tc.heading, "text": tc.text[:700]}
                for tc in by_topic[topic][:4]
            ]
            for topic in batch_topics
        }
        parsed = llm_client.complete_json(
            system_prompt,
            "Synthesize draft PlaybookRules from these standard template clauses:\n"
            + json.dumps(payload, indent=2),
            _SeededRulesResponse,
        )
        for rule in parsed.rules:
            rule.our_role = template.our_role
            rule.lock_state = "draft"
            all_rules.append(rule)

    pb = Playbook(
        version="0.1.0",
        name=playbook_name,
        our_role=template.our_role,
        updated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        rules=all_rules,
    )
    return enrich_playbook_with_template(pb, template)
