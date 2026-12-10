"""Closed-loop feedback analyzer: diff AI_v1 vs Lawyer_v2 -> Semantic Clustered Playbook PRs."""

from __future__ import annotations

import difflib
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from rulebook.corpus.trajectory import classify_clause_topic
from rulebook.llm.client import LLMClient
from rulebook.models import (
    FeedbackClassification,
    FeedbackItem,
    ParagraphNode,
    Playbook,
    PlaybookPR,
    ReviewManifest,
)
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.redliner import compute_word_diff_ratio
from rulebook.playbook.pr_engine import was_pattern_reverted
from rulebook.playbook.pr_similarity import (
    are_semantically_similar,
    build_plain_english_summary,
    build_proposed_change_description,
    clean_deal_label,
    diff_changed_tokens,
    is_degenerate_pr_noise,
    llm_confirm_semantic_merges,
    semantic_similarity,
    truncate_on_word_boundary,
)
from rulebook.playbook.store import RulebookDB

FEEDBACK_THEME_KEYWORDS: dict[str, list[tuple[str, tuple[str, ...]]]] = {
    "payment_terms": [
        ("payment_window", ("net ", "days", "invoice", "due date", "undisputed", "disputed")),
        ("taxes_and_expenses", ("tax", "vat", "gst", "withholding", "expense", "reimburs")),
        ("late_fees_interest", ("late", "interest", "overdue", "suspend")),
        ("fees_and_pricing", ("fee", "price", "pricing", "rate", "discount", "cpi", "uplift")),
    ],
    "limitation_of_liability": [
        (
            "consequential_damages",
            ("consequential", "indirect", "special", "punitive", "lost profits"),
        ),
        (
            "super_cap_carveouts",
            (
                "super cap",
                "carve-out",
                "uncapped",
                "gross negligence",
                "willful misconduct",
                "fraud",
            ),
        ),
        ("liability_cap", ("aggregate liability", "cap", "exceed", "months", "fees paid")),
    ],
    "indemnification": [
        (
            "ip_infringement_indemnity",
            (
                "infring",
                "intellectual property",
                "patent",
                "copyright",
                "replace or modify",
                "procure",
            ),
        ),
        ("indemnity_procedure", ("prompt notice", "sole control", "settlement", "cooperat")),
        (
            "indemnity_scope",
            ("indemnif", "defend", "hold harmless", "third-party", "bodily injury"),
        ),
    ],
    "ip_ownership": [
        (
            "feedback_usage_data",
            ("feedback", "usage data", "telemetry", "aggregated", "anonymized"),
        ),
        (
            "ownership_work_product",
            (
                "work product",
                "deliverable",
                "pre-existing",
                "background ip",
                "retain",
                "solely own",
            ),
        ),
        (
            "license_scope",
            ("license", "non-exclusive", "royalty-free", "perpetual", "worldwide", "sublicense"),
        ),
    ],
    "data_privacy_security": [
        (
            "breach_notification",
            ("breach", "security incident", "unauthorized access", "notify", "hours"),
        ),
        (
            "personal_data_dpa",
            (
                "personal data",
                "personal information",
                "gdpr",
                "ccpa",
                "dpa",
                "data processing",
                "subprocessor",
            ),
        ),
        (
            "business_continuity",
            ("business continuity", "disaster recovery", "backup", "bcp", "resilience"),
        ),
        (
            "security_controls",
            ("soc 2", "iso 27001", "encryption", "penetration", "vulnerability", "security"),
        ),
    ],
    "term_and_termination": [
        ("termination_for_convenience", ("convenience", "without cause", "prior written notice")),
        ("termination_for_cause_cure", ("material breach", "cure", "insolvency", "for cause")),
        (
            "renewal_and_term",
            ("auto-renew", "renewal", "initial term", "renewal term", "notice of non-renewal"),
        ),
        ("refunds_transition", ("refund", "pro-rata", "pro rata", "transition", "wind-down")),
    ],
    "warranties": [
        (
            "malicious_code",
            ("malicious", "virus", "malware", "restrictive device", "time bomb", "backdoor"),
        ),
        (
            "warranty_disclaimer",
            (
                "disclaimer",
                "as is",
                "merchantability",
                "fitness for a particular purpose",
                "implied",
            ),
        ),
        (
            "service_performance_warranty",
            ("warrant", "documentation", "materially conform", "professional", "workmanlike"),
        ),
    ],
    "confidentiality": [
        (
            "confidentiality_exclusions",
            (
                "publicly available",
                "independently developed",
                "compelled",
                "subpoena",
                "court order",
            ),
        ),
        ("return_destruction", ("return or destroy", "destruction", "archival", "retain")),
        (
            "confidentiality_obligations",
            ("confidential", "standard of care", "disclose", "need to know"),
        ),
    ],
    "sla_support": [
        ("service_credits", ("service credit", "credit", "sole and exclusive remedy")),
        ("uptime_sla", ("uptime", "availability", "99.", "downtime", "sla")),
        ("maintenance_support", ("maintenance", "support", "response time", "severity", "patch")),
    ],
    "governing_law": [
        (
            "dispute_resolution",
            ("arbitration", "mediation", "jams", "aaa", "jury trial", "escalat"),
        ),
        ("governing_law_venue", ("governed by", "laws of", "venue", "jurisdiction", "courts")),
    ],
    "assignment": [
        ("subcontracting", ("subcontract", "affiliate", "third party")),
        ("assignment_coc", ("assign", "change of control", "merger", "acquisition", "consent")),
    ],
    "publicity": [
        (
            "logo_press_release",
            ("logo", "trademark", "press release", "publicity", "customer list", "marketing"),
        ),
    ],
    "ai_data_usage": [
        (
            "ai_model_training",
            ("train", "model", "machine learning", "artificial intelligence", "generative"),
        ),
    ],
    "general": [
        ("definitions", ("means", "shall mean", "defined", "affiliate", "authorized user")),
        ("insurance", ("insurance", "coverage", "policy", "certificate of insurance", "umbrella")),
        ("audit_rights", ("audit", "inspect", "records", "books")),
        (
            "compliance_laws",
            ("compliance", "applicable law", "anti-bribery", "fcpa", "export", "sanctions"),
        ),
        ("force_majeure", ("force majeure", "act of god", "beyond reasonable control")),
        ("subcontracting_personnel", ("personnel", "background check", "subcontractor", "staff")),
        (
            "notices_boilerplate",
            ("notice", "entire agreement", "severability", "waiver", "counterparts", "amendment"),
        ),
        (
            "scope_deliverables",
            ("statement of work", "sow", "attachment", "integration", "training", "deliverable"),
        ),
    ],
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _expected_ai_paragraph_text(v0_text: str, target_span: str, replacement_span: str) -> str:
    if target_span and target_span in v0_text:
        return v0_text.replace(target_span, replacement_span, 1)
    return replacement_span or v0_text


def _text_similarity(a: str, b: str) -> float:
    na = _norm(a).lower()
    nb = _norm(b).lower()
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na[:400], nb[:400], autojunk=False).ratio()


def _extract_aligned_before_after(
    v0_text: str,
    target_span: str,
    lawyer_text: str,
) -> tuple[str, str]:
    """Ensure before/after spans sit at the same granularity for clean inline diffs."""
    v0_clean = _norm(v0_text)
    t_clean = _norm(target_span)
    l_clean = _norm(lawyer_text)
    if not v0_clean or not l_clean:
        return t_clean or v0_clean, l_clean

    # If target_span covers essentially the whole paragraph, compare full paragraphs
    if not t_clean or len(t_clean) >= 0.8 * len(v0_clean):
        return v0_clean, l_clean

    # If target_span is a localized sub-span in v0_text, trim matching outer words
    # between v0_text and lawyer_text so after matches target_span's scope.
    v_words = v0_clean.split()
    l_words = l_clean.split()
    sm = difflib.SequenceMatcher(None, v_words, l_words, autojunk=False)
    opcodes = sm.get_opcodes()
    if not opcodes:
        return t_clean, l_clean

    lead_eq = opcodes[0][2] if opcodes[0][0] == "equal" else 0
    trail_eq = (len(v_words) - opcodes[-1][1]) if opcodes[-1][0] == "equal" else 0
    if lead_eq + trail_eq > 0 and lead_eq < len(v_words) and lead_eq < len(l_words):
        v_end = len(v_words) - trail_eq if trail_eq else len(v_words)
        l_end = len(l_words) - trail_eq if trail_eq else len(l_words)
        before_trimmed = " ".join(v_words[lead_eq:v_end]).strip()
        after_trimmed = " ".join(l_words[lead_eq:l_end]).strip()
        if before_trimmed or after_trimmed:
            return before_trimmed or t_clean, after_trimmed

    return v0_clean, l_clean


_EXACT_WORD_KWS = frozenset(
    {
        "late",
        "interest",
        "tax",
        "vat",
        "gst",
        "fee",
        "cap",
        "sla",
        "dpa",
        "bcp",
        "sow",
        "audit",
        "logo",
    }
)


def _keyword_matches(kw: str, hay: str) -> bool:
    clean_kw = kw.strip().lower()
    if not clean_kw:
        return False
    if clean_kw in _EXACT_WORD_KWS:
        return bool(re.search(rf"\b{re.escape(clean_kw)}\b", hay))
    return bool(re.search(rf"(?<!\w){re.escape(clean_kw)}", hay))


def _extract_feedback_theme(item: FeedbackItem) -> str:
    """Determine a fine-grained sub-theme for clustering feedback into deduplicated Playbook PRs."""
    changed = diff_changed_tokens(item.ai_target_span, item.lawyer_final_text)
    full_hay = f"{item.ai_target_span} {item.ai_replacement_span} {item.lawyer_final_text}".lower()
    changed_low = changed.lower()

    candidates = FEEDBACK_THEME_KEYWORDS.get(item.rule_id, [])
    if not candidates and item.rule_id != "general":
        candidates = FEEDBACK_THEME_KEYWORDS["general"]

    for hay in (changed_low, full_hay):
        if not hay.strip():
            continue
        best_theme = ""
        best_hits = 0
        for theme_name, kws in candidates:
            hits = sum(1 for kw in kws if _keyword_matches(kw, hay))
            if hits > best_hits:
                best_hits = hits
                best_theme = theme_name
        if best_hits > 0:
            return best_theme

    if item.rule_id == "general":
        return "other_general"
    return f"{item.rule_id}_general"


def _select_best_exemplar(group: list[FeedbackItem]) -> FeedbackItem:
    """Pick the most surgical, representative FeedbackItem from a cluster."""

    def _score(it: FeedbackItem) -> tuple[int, float, int]:
        ratio = compute_word_diff_ratio(it.ai_target_span, it.lawyer_final_text)
        surgical = 1 if (0.0 < ratio <= 0.6) else 0
        dist_ideal = -abs(ratio - 0.18)
        len_score = -abs(len(it.lawyer_final_text) - 180)
        return (surgical, dist_ideal, len_score)

    return max(group, key=_score)


def _example_snippets(group: list[FeedbackItem], limit: int = 5) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for it in group:
        b = truncate_on_word_boundary(it.ai_target_span, 240)
        a = truncate_on_word_boundary(it.lawyer_final_text, 240)
        key = f"{b.lower()}=>{a.lower()}"[:180]
        if key in seen or (not b and not a):
            continue
        seen.add(key)
        out.append(
            {
                "deal": clean_deal_label(it.deal_name) if it.deal_name else "",
                "paragraph_index": str(it.paragraph_index),
                "before": b,
                "after": a,
            }
        )
        if len(out) >= limit:
            break
    return out


def _pr_before_after(pr: PlaybookPR) -> tuple[str, str]:
    patch = pr.proposed_patch or {}
    before = str(patch.get("before_span") or "")
    after = str(
        patch.get("after_span")
        or patch.get("position")
        or patch.get("preferred_position")
        or patch.get("walk_away_red_line")
        or ""
    )
    if not before and not after and isinstance(patch.get("examples"), list) and patch["examples"]:
        first = patch["examples"][0]
        if isinstance(first, dict):
            before = str(first.get("before") or "")
            after = str(first.get("after") or "")
    return before, after


def _merge_examples(
    existing_examples: list[dict[str, str]],
    incoming_examples: list[dict[str, str]],
    limit: int = 5,
) -> list[dict[str, str]]:
    merged: list[dict[str, str]] = []
    seen: set[str] = set()
    for ex in [*existing_examples, *incoming_examples]:
        if not isinstance(ex, dict):
            continue
        b = truncate_on_word_boundary(str(ex.get("before", "")), 240)
        a = truncate_on_word_boundary(str(ex.get("after", "")), 240)
        if not b and not a:
            continue
        sig = f"{b.lower()}=>{a.lower()}"[:180]
        if sig in seen:
            continue
        seen.add(sig)
        merged.append(
            {
                "deal": str(ex.get("deal", "")),
                "paragraph_index": str(ex.get("paragraph_index", "")),
                "before": b,
                "after": a,
            }
        )
        if len(merged) >= limit:
            break
    return merged


def _find_semantic_pending_match(
    db: RulebookDB,
    *,
    rule_id: str,
    change_type: str,
    theme: str,
    before_span: str,
    after_span: str,
) -> PlaybookPR | None:
    candidates = db.find_pending_prs_for_rule(rule_id, change_type)
    if not candidates:
        return None
    best_match: PlaybookPR | None = None
    best_score = -1.0
    for cand in candidates:
        cb, ca = _pr_before_after(cand)
        if are_semantically_similar(
            cb,
            ca,
            before_span,
            after_span,
            theme_a=cand.theme,
            theme_b=theme,
            rule_id=rule_id,
        ):
            score = semantic_similarity(
                f"{cb} {ca}",
                f"{before_span} {after_span}",
                theme_a=cand.theme,
                theme_b=theme,
                rule_id=rule_id,
            )
            if score > best_score:
                best_score = score
                best_match = cand
    if best_match is not None:
        return best_match
    # Only fall back to exact non-generic theme match if no text similarity triggered
    return next(
        (
            c
            for c in candidates
            if theme
            and c.theme == theme
            and not theme.endswith("_general")
            and theme != "other_general"
        ),
        None,
    )


def _upsert_or_create_pr(
    db: RulebookDB | None,
    *,
    now: str,
    rule_id: str,
    theme: str,
    change_type: Literal[
        "add_acceptable_fallback",
        "add_surgical_exemplar",
        "update_preferred",
        "add_new_rule",
        "tighten_red_line",
    ],
    origin: str,
    condition: str,
    proposed_patch: dict[str, Any],
    supporting_deals: list[str],
    evidence_count: int,
    absolute_count: bool = False,
) -> PlaybookPR:
    clean_deals = sorted({clean_deal_label(d) for d in supporting_deals if d and d.strip()})
    patch_with_desc = dict(proposed_patch)
    patch_with_desc["origin"] = origin
    patch_with_desc["proposed_change_text"] = build_proposed_change_description(
        rule_id, theme, change_type, patch_with_desc
    )
    b_new = str(patch_with_desc.get("before_span") or "")
    a_new = str(
        patch_with_desc.get("after_span")
        or patch_with_desc.get("position")
        or patch_with_desc.get("preferred_position")
        or ""
    )

    if db is not None:
        existing = _find_semantic_pending_match(
            db,
            rule_id=rule_id,
            change_type=change_type,
            theme=theme,
            before_span=b_new,
            after_span=a_new,
        )
        if existing is not None:
            prev_deals = {clean_deal_label(d) for d in existing.supporting_deals if d and d.strip()}
            merged_deals = sorted(prev_deals | set(clean_deals))
            if absolute_count:
                new_count = max(existing.evidence_count, evidence_count)
            else:
                new_count = existing.evidence_count + evidence_count
            merged_patch = dict(existing.proposed_patch)
            if "examples" in patch_with_desc or "examples" in merged_patch:
                merged_patch["examples"] = _merge_examples(
                    list(merged_patch.get("examples", [])),
                    list(patch_with_desc.get("examples", [])),
                )
            merged_patch["origin"] = origin
            merged_patch["proposed_change_text"] = build_proposed_change_description(
                rule_id, existing.theme or theme, change_type, merged_patch
            )
            existing.supporting_deals = merged_deals
            existing.evidence_count = new_count
            existing.proposed_patch = merged_patch
            existing.summary = build_plain_english_summary(
                rule_id,
                existing.theme or theme,
                change_type,
                new_count,
                merged_deals,
                origin=origin,
                condition=str(merged_patch.get("condition") or condition),
            )
            db.save_pr(existing)
            return existing

    summary = build_plain_english_summary(
        rule_id,
        theme,
        change_type,
        evidence_count,
        clean_deals,
        origin=origin,
        condition=condition,
    )
    pr = PlaybookPR(
        pr_id=f"pr-{uuid.uuid4().hex[:8]}",
        created_at=now,
        status="pending",
        rule_id=rule_id,
        theme=theme,
        change_type=change_type,
        summary=summary,
        proposed_patch=patch_with_desc,
        supporting_deals=clean_deals,
        evidence_count=evidence_count,
    )
    if db is not None:
        if was_pattern_reverted(pr, db):
            return pr
        db.save_pr(pr)
    return pr


def _find_aligned_lawyer_paragraph(
    target_para: ParagraphNode,
    expected_ai_text: str,
    lawyer_paragraphs: list[ParagraphNode],
    used_indices: set[int],
    min_index_hint: int,
) -> ParagraphNode | None:
    """Find the best monotonic 1-to-1 matching paragraph in Lawyer_v2 when indices shifted."""
    best_p: ParagraphNode | None = None
    best_score = 0.0
    ref_text = target_para.text_accepted
    for cand in lawyer_paragraphs:
        if cand.index in used_indices:
            continue
        if cand.is_table_cell != target_para.is_table_cell:
            continue
        if cand.index < min_index_hint - 3:
            continue
        if cand.index > min_index_hint + 30:
            break
        s0 = _text_similarity(ref_text, cand.text_accepted)
        s_ai = _text_similarity(expected_ai_text, cand.text_accepted)
        score = max(s0, s_ai)
        if target_para.section_number and cand.section_number == target_para.section_number:
            score += 0.12
        if score >= 0.48 and score > best_score:
            best_score = score
            best_p = cand
    return best_p


def _emit_prs_from_items(
    items: list[FeedbackItem],
    playbook: Playbook,
    *,
    db: RulebookDB | None,
    deal_label: str,
    repeat_threshold: int,
    origin_hint: str = "modified",
) -> list[PlaybookPR]:
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    prs: list[PlaybookPR] = []
    known_rule_ids = {r.clause_id for r in playbook.rules}

    rule_ids_in_batch = sorted({it.rule_id for it in items})
    for rule_id in rule_ids_in_batch:
        if db is not None:
            all_for_rule = db.get_feedback_for_rule(rule_id)
        else:
            all_for_rule = [it for it in items if it.rule_id == rule_id]

        # 1. Cluster REJECTED items by semantic similarity / theme with anti-poisoning threshold.
        rej_clusters: list[tuple[str, list[FeedbackItem]]] = []
        for it in all_for_rule:
            if it.classification != FeedbackClassification.REJECTED:
                continue
            theme = _extract_feedback_theme(it)
            placed = False
            for _idx_c, (c_theme, c_list) in enumerate(rej_clusters):
                rep = c_list[0]
                if are_semantically_similar(
                    rep.ai_target_span,
                    rep.lawyer_final_text,
                    it.ai_target_span,
                    it.lawyer_final_text,
                    theme_a=c_theme,
                    theme_b=theme,
                    rule_id=rule_id,
                ):
                    c_list.append(it)
                    placed = True
                    break
            if not placed:
                rej_clusters.append((theme, [it]))

        for theme, cluster in rej_clusters:
            if len(cluster) < repeat_threshold:
                continue
            deals = sorted({clean_deal_label(it.deal_name) for it in cluster if it.deal_name})
            values = [it.deal_value for it in cluster if it.deal_value is not None]
            cond = f"deal_value >= {int(min(values))}" if values else "verified_repeated_acceptance"
            sample = _select_best_exemplar(cluster)
            pr = _upsert_or_create_pr(
                db,
                now=now,
                rule_id=rule_id,
                theme=theme,
                change_type="add_acceptable_fallback",
                origin="rejected",
                condition=cond,
                proposed_patch={
                    "condition": cond,
                    "before_span": truncate_on_word_boundary(
                        sample.ai_replacement_span or sample.ai_target_span, 280
                    ),
                    "after_span": truncate_on_word_boundary(sample.lawyer_final_text, 280),
                    "position": truncate_on_word_boundary(sample.lawyer_final_text, 280),
                    "max_limit": "Accepted after repeated counsel override",
                    "theme": theme,
                    "examples": _example_snippets(cluster),
                },
                supporting_deals=deals,
                evidence_count=len(cluster),
                absolute_count=True,
            )
            prs.append(pr)

        # 2. Cluster ACCEPTED_MODIFIED items semantically within rule_id.
        mod_clusters: list[tuple[str, list[FeedbackItem]]] = []
        for it in items:
            if (
                it.rule_id != rule_id
                or it.classification != FeedbackClassification.ACCEPTED_MODIFIED
            ):
                continue
            theme = _extract_feedback_theme(it)
            placed = False
            for c_theme, c_list in mod_clusters:
                rep = c_list[0]
                if are_semantically_similar(
                    rep.ai_target_span,
                    rep.lawyer_final_text,
                    it.ai_target_span,
                    it.lawyer_final_text,
                    theme_a=c_theme,
                    theme_b=theme,
                    rule_id=rule_id,
                ):
                    c_list.append(it)
                    placed = True
                    break
            if not placed:
                mod_clusters.append((theme, [it]))

        for theme, cluster in mod_clusters:
            best = _select_best_exemplar(cluster)
            pr = _upsert_or_create_pr(
                db,
                now=now,
                rule_id=rule_id,
                theme=theme,
                change_type="add_surgical_exemplar",
                origin=origin_hint,
                condition="",
                proposed_patch={
                    "before_span": truncate_on_word_boundary(best.ai_target_span, 280),
                    "after_span": truncate_on_word_boundary(best.lawyer_final_text, 280),
                    "diff_words": 0,
                    "source_deal": clean_deal_label(deal_label),
                    "examples": _example_snippets(cluster),
                },
                supporting_deals=[deal_label],
                evidence_count=len(cluster),
            )
            prs.append(pr)

        # 3. Cluster LAWYER_ADDED_MISSED items semantically within rule_id.
        missed_clusters: list[tuple[str, list[FeedbackItem]]] = []
        for it in items:
            if (
                it.rule_id != rule_id
                or it.classification != FeedbackClassification.LAWYER_ADDED_MISSED
            ):
                continue
            theme = _extract_feedback_theme(it)
            placed = False
            for c_theme, c_list in missed_clusters:
                rep = c_list[0]
                if are_semantically_similar(
                    rep.ai_target_span,
                    rep.lawyer_final_text,
                    it.ai_target_span,
                    it.lawyer_final_text,
                    theme_a=c_theme,
                    theme_b=theme,
                    rule_id=rule_id,
                ):
                    c_list.append(it)
                    placed = True
                    break
            if not placed:
                missed_clusters.append((theme, [it]))

        for theme, cluster in missed_clusters:
            best = _select_best_exemplar(cluster)
            effective_rule_id = theme if rule_id == "general" else rule_id
            change_type: Literal["add_new_rule", "add_surgical_exemplar"] = (
                "add_new_rule"
                if effective_rule_id not in known_rule_ids
                else "add_surgical_exemplar"
            )
            examples = _example_snippets(cluster)
            if change_type == "add_new_rule":
                patch: dict[str, Any] = {
                    "clause_id": effective_rule_id,
                    "title": effective_rule_id.replace("_", " ").title(),
                    "our_role": playbook.our_role,
                    "lock_state": "draft",
                    "before_span": truncate_on_word_boundary(best.ai_target_span, 280),
                    "after_span": truncate_on_word_boundary(best.lawyer_final_text, 280),
                    "preferred_position": truncate_on_word_boundary(best.lawyer_final_text, 280),
                    "surgical_exemplars": [
                        {
                            "before_span": truncate_on_word_boundary(ex["before"], 280),
                            "after_span": truncate_on_word_boundary(ex["after"], 280),
                            "source_deal": clean_deal_label(deal_label),
                        }
                        for ex in examples
                    ],
                    "examples": examples,
                }
            else:
                patch = {
                    "before_span": truncate_on_word_boundary(best.ai_target_span, 280),
                    "after_span": truncate_on_word_boundary(best.lawyer_final_text, 280),
                    "source_deal": clean_deal_label(deal_label),
                    "examples": examples,
                }
            pr = _upsert_or_create_pr(
                db,
                now=now,
                rule_id=effective_rule_id,
                theme=theme,
                change_type=change_type,
                origin="missed",
                condition="",
                proposed_patch=patch,
                supporting_deals=[deal_label],
                evidence_count=len(cluster),
            )
            prs.append(pr)

    # Deduplicate same pr_id in return list while keeping count order
    seen_ids: dict[str, PlaybookPR] = {}
    for p in prs:
        seen_ids[p.pr_id] = p
    out = list(seen_ids.values())
    out.sort(key=lambda p: (-p.evidence_count, p.rule_id, p.theme))
    return out


def analyze_feedback(
    original_docx: str | Path,
    ai_v1_docx: str | Path,
    manifest: ReviewManifest,
    lawyer_v2_docx: str | Path,
    playbook: Playbook,
    *,
    db: RulebookDB | None = None,
    deal_name: str = "",
    deal_value: float | None = None,
    repeat_threshold: int = 2,
    run_id: str = "",
) -> tuple[list[FeedbackItem], list[PlaybookPR]]:
    """Diff v0 vs AI_v1 vs Lawyer_v2 and emit semantically clustered PlaybookPR proposals."""
    v0_doc = parse_docx(original_docx)
    ai_doc = parse_docx(ai_v1_docx)
    lawyer_doc = parse_docx(lawyer_v2_docx)

    deal_label = clean_deal_label(deal_name or Path(original_docx).stem)
    v0_by_idx = {p.index: p for p in v0_doc.paragraphs}
    ai_by_idx = {p.index: p for p in ai_doc.paragraphs}
    lawyer_by_idx = {p.index: p for p in lawyer_doc.paragraphs}
    same_para_count = len(v0_doc.paragraphs) == len(lawyer_doc.paragraphs)

    items: list[FeedbackItem] = []
    touched_v0_indices: set[int] = set()
    used_lawyer_indices: set[int] = set()
    last_lawyer_idx = 0

    for rec in manifest.records:
        edit = rec.edit
        idx = edit.paragraph_index
        touched_v0_indices.add(idx)

        p0 = v0_by_idx.get(idx)
        p_ai = ai_by_idx.get(idx)
        if p0 is None:
            continue

        expected_ai_text = (
            p_ai.text_accepted
            if p_ai is not None
            else _expected_ai_paragraph_text(
                p0.text_accepted, edit.target_span, edit.replacement_span
            )
        )

        p_law = lawyer_by_idx.get(idx)
        if p_law is not None and p_law.index not in used_lawyer_indices:
            sim0 = _text_similarity(p0.text_accepted, p_law.text_accepted)
            sim_ai = _text_similarity(expected_ai_text, p_law.text_accepted)
            direct_score = max(sim0, sim_ai)
            if not same_para_count and direct_score < 0.75:
                aligned = _find_aligned_lawyer_paragraph(
                    p0,
                    expected_ai_text,
                    lawyer_doc.paragraphs,
                    used_lawyer_indices,
                    max(last_lawyer_idx, idx),
                )
                if aligned is not None:
                    a_score = max(
                        _text_similarity(p0.text_accepted, aligned.text_accepted),
                        _text_similarity(expected_ai_text, aligned.text_accepted),
                    )
                    if a_score > direct_score + 0.08:
                        p_law = aligned
                elif direct_score < 0.45:
                    p_law = None
        else:
            p_law = _find_aligned_lawyer_paragraph(
                p0,
                expected_ai_text,
                lawyer_doc.paragraphs,
                used_lawyer_indices,
                max(last_lawyer_idx, idx),
            )

        if p_law is None:
            continue

        used_lawyer_indices.add(p_law.index)
        last_lawyer_idx = max(last_lawyer_idx, p_law.index)

        v0_norm = _norm(p0.text_accepted)
        ai_norm = _norm(expected_ai_text)
        lawyer_norm = _norm(p_law.text_accepted)

        if lawyer_norm == ai_norm:
            classification = FeedbackClassification.ACCEPTED_AS_IS
            before_span, after_span = edit.target_span, p_law.text_accepted.strip()
        elif lawyer_norm == v0_norm:
            classification = FeedbackClassification.REJECTED
            before_span, after_span = edit.target_span, p_law.text_accepted.strip()
        else:
            classification = FeedbackClassification.ACCEPTED_MODIFIED
            before_span, after_span = _extract_aligned_before_after(
                p0.text_accepted, edit.target_span, p_law.text_accepted
            )

        items.append(
            FeedbackItem(
                rule_id=edit.clause_id,
                paragraph_index=idx,
                classification=classification,
                ai_target_span=before_span,
                ai_replacement_span=edit.replacement_span,
                lawyer_final_text=after_span,
                deal_name=deal_label,
                deal_value=deal_value,
            )
        )

    # Detect clauses where AI made NO edit, but counsel edited in Lawyer_v2.
    for idx, p0 in v0_by_idx.items():
        if idx in touched_v0_indices:
            continue
        p_law = lawyer_by_idx.get(idx)
        if p_law is None or p_law.index in used_lawyer_indices:
            if not same_para_count:
                p_law = _find_aligned_lawyer_paragraph(
                    p0,
                    p0.text_accepted,
                    lawyer_doc.paragraphs,
                    used_lawyer_indices,
                    idx,
                )
            else:
                continue
        if p_law is None:
            continue

        v0_clean = _norm(p0.text_accepted)
        law_clean = _norm(p_law.text_accepted)
        if v0_clean == law_clean or len(v0_clean) <= 25:
            continue

        sim = _text_similarity(v0_clean, law_clean)
        if not same_para_count and sim < 0.42:
            # Skip shifted/unmatched paragraphs rather than emitting alignment noise
            continue

        used_lawyer_indices.add(p_law.index)
        before_span, after_span = _extract_aligned_before_after(v0_clean, v0_clean, law_clean)
        if is_degenerate_pr_noise(before_span, after_span, "add_surgical_exemplar"):
            continue
        topic = classify_clause_topic(
            p0.text_accepted, p0.heading, parent_heading=p0.parent_heading
        )
        items.append(
            FeedbackItem(
                rule_id=topic,
                paragraph_index=idx,
                classification=FeedbackClassification.LAWYER_ADDED_MISSED,
                ai_target_span=before_span,
                ai_replacement_span="",
                lawyer_final_text=after_span,
                deal_name=deal_label,
                deal_value=deal_value,
            )
        )

    effective_items = items
    if db is not None:
        inserted = db.record_feedback(items, run_id=run_id)
        if run_id:
            effective_items = inserted

    if not effective_items:
        return items, []

    prs = _emit_prs_from_items(
        effective_items,
        playbook,
        db=db,
        deal_label=deal_label,
        repeat_threshold=repeat_threshold,
        origin_hint="modified",
    )
    return items, prs


def analyze_inline_feedback(
    manifest: ReviewManifest,
    edits: list[dict[str, Any]],
    playbook: Playbook,
    *,
    db: RulebookDB | None = None,
    deal_name: str = "",
    deal_value: float | None = None,
    repeat_threshold: int = 2,
    run_id: str = "",
) -> tuple[list[FeedbackItem], list[PlaybookPR]]:
    """Capture inline Word taskpane edits/dismissals into the semantic PR learning loop."""
    deal_label = clean_deal_label(deal_name or Path(manifest.source_docx).stem)
    by_para = {rec.edit.paragraph_index: rec.edit for rec in manifest.records}

    items: list[FeedbackItem] = []
    for entry in edits:
        p_idx = int(entry.get("paragraph_index", -1))
        action = str(entry.get("action", "modified")).strip().lower()
        clause_id = str(entry.get("clause_id") or "")
        rec_edit = by_para.get(p_idx)
        if rec_edit is not None:
            clause_id = clause_id or rec_edit.clause_id
        if not clause_id:
            continue

        orig_target = _norm(
            str(entry.get("target_span") or (rec_edit.target_span if rec_edit else ""))
        )
        ai_repl = _norm(
            str(entry.get("ai_replacement_span") or (rec_edit.replacement_span if rec_edit else ""))
        )
        lawyer_wording = _norm(str(entry.get("lawyer_replacement_span") or ""))

        if action == "rejected":
            items.append(
                FeedbackItem(
                    rule_id=clause_id,
                    paragraph_index=p_idx,
                    classification=FeedbackClassification.REJECTED,
                    ai_target_span=orig_target,
                    ai_replacement_span=ai_repl,
                    lawyer_final_text=orig_target,
                    deal_name=deal_label,
                    deal_value=deal_value,
                )
            )
        elif action == "modified":
            # Filter out comment-only tweaks where clause wording did not change
            if not lawyer_wording or lawyer_wording in (ai_repl, orig_target):
                continue
            items.append(
                FeedbackItem(
                    rule_id=clause_id,
                    paragraph_index=p_idx,
                    classification=FeedbackClassification.ACCEPTED_MODIFIED,
                    ai_target_span=orig_target,
                    ai_replacement_span=ai_repl,
                    lawyer_final_text=lawyer_wording,
                    deal_name=deal_label,
                    deal_value=deal_value,
                )
            )

    if not items:
        return [], []

    effective_items = items
    if db is not None:
        inserted = db.record_feedback(items, run_id=run_id)
        if run_id:
            effective_items = inserted

    if not effective_items:
        return items, []

    prs = _emit_prs_from_items(
        effective_items,
        playbook,
        db=db,
        deal_label=deal_label,
        repeat_threshold=repeat_threshold,
        origin_hint="modified",
    )
    return items, prs


def consolidate_prs(
    db: RulebookDB,
    playbook: Playbook,
    *,
    playbook_path: Path | None = None,
    auto_accept_threshold: int = 3,
    llm_client: LLMClient | None = None,
) -> dict[str, Any]:
    """Consolidate duplicate/noisy pending Playbook PRs semantically and auto-accept >=3x deals."""
    from rulebook.playbook.pr_engine import maybe_auto_accept_prs

    pending = db.list_prs(status="pending")
    before_count = len(pending)
    if not pending:
        return {
            "before_count": 0,
            "after_count": 0,
            "merged_count": 0,
            "cleaned_noise_count": 0,
            "auto_accepted_count": 0,
        }

    cleaned_noise_count = 0
    active: list[PlaybookPR] = []

    for pr in pending:
        patch = dict(pr.proposed_patch or {})
        raw_examples = patch.get("examples")
        if isinstance(raw_examples, list):
            clean_examples = [
                ex
                for ex in raw_examples
                if isinstance(ex, dict)
                and not is_degenerate_pr_noise(
                    str(ex.get("before", "")),
                    str(ex.get("after", "")),
                    pr.change_type,
                )
            ]
            patch["examples"] = clean_examples
        else:
            clean_examples = []

        b, a = _pr_before_after(pr)
        if is_degenerate_pr_noise(b, a, pr.change_type):
            if clean_examples:
                best_ex = clean_examples[0]
                patch["before_span"] = str(best_ex.get("before", ""))
                patch["after_span"] = str(best_ex.get("after", ""))
                pr.proposed_patch = patch
                b, a = patch["before_span"], patch["after_span"]
            else:
                pr.status = "dismissed"
                pr.dismiss_reason = "Auto-cleaned legacy alignment noise"
                db.save_pr(pr)
                cleaned_noise_count += 1
                continue
        else:
            pr.proposed_patch = patch

        # Re-classify legacy generic rule_id or mis-matched word-substring theme rows
        reclassified = classify_clause_topic(f"{b} {a}") if (b or a) else ""
        if pr.rule_id == "general" and reclassified and reclassified != "general":
            pr.rule_id = reclassified
        sample_item = FeedbackItem(
            rule_id=pr.rule_id,
            paragraph_index=0,
            classification=FeedbackClassification.ACCEPTED_MODIFIED,
            ai_target_span=b,
            ai_replacement_span="",
            lawyer_final_text=a or b,
        )
        recomputed_theme = _extract_feedback_theme(sample_item)
        if not pr.theme or pr.theme == "other_general" or pr.theme == "late_fees_interest":
            if (
                pr.theme == "late_fees_interest"
                and recomputed_theme != "late_fees_interest"
                and reclassified
                and reclassified != "general"
            ):
                pr.rule_id = reclassified
                sample_item.rule_id = reclassified
                recomputed_theme = _extract_feedback_theme(sample_item)
            pr.theme = recomputed_theme
        active.append(pr)

    # Group by (rule_id, change_type) and cluster semantically
    by_bucket: dict[tuple[str, str], list[PlaybookPR]] = {}
    for pr in active:
        by_bucket.setdefault((pr.rule_id, pr.change_type), []).append(pr)

    survivors: list[PlaybookPR] = []
    merged_count = 0
    borderline_pairs: list[tuple[PlaybookPR, PlaybookPR, str, str, str, str]] = []

    for (rule_id, _change_type), bucket in sorted(by_bucket.items()):
        bucket.sort(key=lambda p: (-p.evidence_count, p.created_at))
        clusters: list[list[PlaybookPR]] = []
        for pr in bucket:
            b_cur, a_cur = _pr_before_after(pr)
            placed = False
            for cluster in clusters:
                lead = cluster[0]
                b_lead, a_lead = _pr_before_after(lead)
                if are_semantically_similar(
                    b_lead,
                    a_lead,
                    b_cur,
                    a_cur,
                    theme_a=lead.theme,
                    theme_b=pr.theme,
                    rule_id=rule_id,
                ):
                    cluster.append(pr)
                    placed = True
                    break
                if llm_client is not None:
                    sim = semantic_similarity(
                        f"{b_lead} {a_lead}",
                        f"{b_cur} {a_cur}",
                        theme_a=lead.theme,
                        theme_b=pr.theme,
                        rule_id=rule_id,
                    )
                    if 0.22 <= sim < 0.42:
                        borderline_pairs.append((lead, pr, b_lead, a_lead, b_cur, a_cur))
            if not placed:
                clusters.append([pr])

        # Optional LLM tie-breaker for borderline pairs
        if llm_client is not None and borderline_pairs:
            decisions = llm_confirm_semantic_merges(
                [(b1, a1, b2, a2) for _, _, b1, a1, b2, a2 in borderline_pairs],
                llm_client,
            )
            for (lead, dup, *_), should_merge in zip(borderline_pairs, decisions, strict=True):
                if not should_merge:
                    continue
                lead_cluster = next((c for c in clusters if lead in c), None)
                dup_cluster = next((c for c in clusters if dup in c), None)
                if (
                    lead_cluster is not None
                    and dup_cluster is not None
                    and lead_cluster is not dup_cluster
                ):
                    lead_cluster.extend(dup_cluster)
                    clusters.remove(dup_cluster)
            borderline_pairs.clear()

        for cluster in clusters:
            cluster.sort(key=lambda p: (-p.evidence_count, p.created_at))
            lead = cluster[0]
            total_evidence = sum(p.evidence_count for p in cluster)
            all_deals = sorted(
                {
                    clean_deal_label(d)
                    for p in cluster
                    for d in p.supporting_deals
                    if d and d.strip()
                }
            )
            all_examples: list[dict[str, str]] = []
            for p in cluster:
                patch_p = p.proposed_patch or {}
                exs = patch_p.get("examples")
                if isinstance(exs, list) and exs:
                    all_examples.extend(exs)
                else:
                    pb, pa = _pr_before_after(p)
                    if pb or pa:
                        all_examples.append(
                            {
                                "deal": clean_deal_label(p.supporting_deals[0])
                                if p.supporting_deals
                                else "",
                                "paragraph_index": "",
                                "before": pb[:240],
                                "after": pa[:240],
                            }
                        )
            merged_examples = _merge_examples([], all_examples, limit=5)

            lead_patch = dict(lead.proposed_patch or {})
            if merged_examples:
                lead_patch["examples"] = merged_examples
                if not lead_patch.get("before_span") and merged_examples[0].get("before"):
                    lead_patch["before_span"] = merged_examples[0]["before"]
                if not lead_patch.get("after_span") and merged_examples[0].get("after"):
                    lead_patch["after_span"] = merged_examples[0]["after"]
            origin = str(
                lead_patch.get("origin")
                or ("missed" if "missed" in lead.summary.lower() else "modified")
            )
            lead_patch["origin"] = origin
            lead_patch["proposed_change_text"] = build_proposed_change_description(
                lead.rule_id, lead.theme, lead.change_type, lead_patch
            )
            lead.proposed_patch = lead_patch
            lead.supporting_deals = all_deals
            lead.evidence_count = total_evidence
            lead.summary = build_plain_english_summary(
                lead.rule_id,
                lead.theme,
                lead.change_type,
                total_evidence,
                all_deals,
                origin=origin,
                condition=str(lead_patch.get("condition") or ""),
            )
            db.save_pr(lead)
            for dup in cluster[1:]:
                db.delete_pr(dup.pr_id)
                merged_count += 1
            survivors.append(lead)

    _, auto_accepted = maybe_auto_accept_prs(
        playbook,
        survivors,
        db,
        playbook_path=playbook_path,
        threshold=auto_accept_threshold,
    )
    after_pending = len(db.list_prs(status="pending"))
    return {
        "before_count": before_count,
        "after_count": after_pending,
        "merged_count": merged_count,
        "cleaned_noise_count": cleaned_noise_count,
        "auto_accepted_count": len(auto_accepted),
    }
