"""Semantic similarity, noise detection, and plain-English formatting for Playbook PRs."""

from __future__ import annotations

import difflib
import math
import re
from collections import Counter
from typing import Any

from pydantic import BaseModel, Field

from rulebook.llm.client import LLMClient, complete_json_with_options

TOPIC_LABELS: dict[str, str] = {
    "limitation_of_liability": "Limitation of Liability",
    "indemnification": "Indemnification",
    "ip_ownership": "IP Ownership",
    "data_privacy_security": "Data Privacy & Security",
    "payment_terms": "Payment Terms & Taxes",
    "term_and_termination": "Term & Termination",
    "warranties": "Warranties & Disclaimers",
    "confidentiality": "Confidentiality",
    "governing_law": "Governing Law & Venue",
    "publicity": "Publicity & Marketing",
    "assignment": "Assignment & Subcontracting",
    "sla_support": "SLA & Support",
    "ai_data_usage": "AI & Data Usage",
    "insurance": "Insurance Coverage",
    "force_majeure": "Force Majeure",
    "audit_rights": "Audit Rights",
    "export_controls": "Export Controls & Sanctions",
    "non_solicitation": "Non-Solicitation",
    "bcdr": "Business Continuity & DR",
    "beta_and_precedence": "Beta & Order of Precedence",
    "definitions": "Defined Terms",
    "dispute_resolution": "Dispute Resolution",
    "compliance_laws": "Compliance with Laws",
    "notices_boilerplate": "Notices & General Boilerplate",
    "scope_deliverables": "Scope & Deliverables",
    "subcontracting_personnel": "Subcontracting & Personnel",
    "general_template_deviation": "Template Deviation",
    "general": "General Terms",
}

THEME_LABELS: dict[str, str] = {
    "payment_window": "Payment Window",
    "taxes_and_expenses": "Taxes & Expenses",
    "late_fees_interest": "Late Fees & Interest",
    "fees_and_pricing": "Fees & Pricing",
    "consequential_damages": "Consequential Damages Waiver",
    "super_cap_carveouts": "Super-Cap & Carve-Outs",
    "liability_cap": "Liability Cap",
    "ip_infringement_indemnity": "IP Infringement Indemnity",
    "indemnity_procedure": "Indemnity Notice & Control",
    "indemnity_scope": "Indemnity Scope",
    "feedback_usage_data": "Feedback & Usage Data",
    "ownership_work_product": "Work Product & Background IP",
    "license_scope": "License Grant & Scope",
    "breach_notification": "Breach Notification",
    "personal_data_dpa": "Personal Data & DPA",
    "business_continuity": "Business Continuity & DR",
    "security_controls": "Security Controls",
    "termination_for_convenience": "Termination for Convenience",
    "termination_for_cause_cure": "Termination for Cause & Cure",
    "renewal_and_term": "Term & Auto-Renewal",
    "refunds_transition": "Refunds & Transition",
    "malicious_code": "Malicious Code Warranty",
    "warranty_disclaimer": "Warranty Disclaimers",
    "service_performance_warranty": "Performance Warranty",
    "confidentiality_exclusions": "Confidentiality Exclusions",
    "return_destruction": "Return or Destruction of Data",
    "confidentiality_obligations": "Confidentiality Obligations",
    "service_credits": "Service Credits",
    "uptime_sla": "Uptime Commitment",
    "maintenance_support": "Support & Maintenance",
    "dispute_resolution": "Dispute Resolution",
    "governing_law_venue": "Governing Law & Venue",
    "subcontracting": "Subcontracting",
    "assignment_coc": "Assignment & Change of Control",
    "logo_press_release": "Logo & Publicity",
    "ai_model_training": "AI Model Training",
    "definitions": "Defined Terms",
    "insurance": "Insurance Coverage",
    "audit_rights": "Audit Rights",
    "compliance_laws": "Compliance with Laws",
    "force_majeure": "Force Majeure",
    "subcontracting_personnel": "Personnel & Subcontractors",
    "notices_boilerplate": "Notices & Boilerplate",
    "scope_deliverables": "Scope & Deliverables",
}

_GENERIC_THEMES = {"", "other_general", "general"}

_LEGAL_STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "of",
    "to",
    "in",
    "for",
    "on",
    "by",
    "with",
    "at",
    "from",
    "as",
    "is",
    "are",
    "be",
    "been",
    "being",
    "that",
    "this",
    "these",
    "those",
    "such",
    "any",
    "all",
    "each",
    "no",
    "not",
    "nor",
    "but",
    "if",
    "so",
    "than",
    "then",
    "into",
    "upon",
    "under",
    "within",
    "without",
    "between",
    "through",
    "during",
    "prior",
    "after",
    "before",
    "may",
    "will",
    "shall",
    "must",
    "can",
    "could",
    "would",
    "should",
    "hereby",
    "herein",
    "hereof",
    "hereto",
    "hereunder",
    "thereof",
    "thereto",
    "therein",
    "party",
    "parties",
    "agreement",
    "section",
    "clause",
    "article",
    "exhibit",
    "schedule",
    "customer",
    "supplier",
    "provider",
    "vendor",
    "company",
    "client",
    "contractor",
    "services",
    "service",
    "software",
    "platform",
    "products",
    "product",
    "other",
}

_SYNONYM_MAP = {
    "notifies": "notify",
    "notified": "notify",
    "notification": "notify",
    "notice": "notify",
    "invoices": "invoice",
    "invoiced": "invoice",
    "invoicing": "invoice",
    "payments": "pay",
    "payment": "pay",
    "payable": "pay",
    "paid": "pay",
    "indemnifies": "indemnify",
    "indemnified": "indemnify",
    "indemnification": "indemnify",
    "indemnities": "indemnify",
    "indemnity": "indemnify",
    "subcontractors": "subcontract",
    "subcontractor": "subcontract",
    "subcontracting": "subcontract",
    "subcontracts": "subcontract",
    "breaches": "breach",
    "incident": "breach",
    "incidents": "breach",
    "unauthorized": "breach",
    "terminates": "terminate",
    "terminated": "terminate",
    "termination": "terminate",
    "assigns": "assign",
    "assigned": "assign",
    "assignment": "assign",
    "warrants": "warrant",
    "warranties": "warrant",
    "warranty": "warrant",
    "confidentiality": "confidential",
    "liability": "liable",
    "damages": "damage",
    "consequential": "indirect",
    "fees": "fee",
    "taxes": "tax",
    "expenses": "expense",
    "disputes": "dispute",
    "arbitration": "dispute",
    "renew": "renewal",
    "renews": "renewal",
    "renewed": "renewal",
    "deliverables": "deliverable",
    "affiliates": "affiliate",
    "modifies": "modify",
    "modified": "modify",
    "modification": "modify",
    "modifications": "modify",
    "discloses": "disclose",
    "disclosed": "disclose",
    "disclosure": "disclose",
    "destroys": "destroy",
    "destroyed": "destroy",
    "destruction": "destroy",
    "returns": "return",
    "returned": "return",
    "written": "writing",
    "consent": "approval",
    "approved": "approval",
    "approve": "approval",
    "undisputed": "valid",
    "materially": "material",
    "reasonable": "commercial",
    "commercially": "commercial",
}

_NUMBER_WORDS = (
    "zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|"
    "twenty|thirty|forty|forty-five|fifty|sixty|seventy|eighty|ninety|hundred"
)

_DURATION_DAYS_RE = re.compile(
    rf"\b(?:(?:{_NUMBER_WORDS})\s*(?:\(\s*\d+\s*\))?|\d+)\s*(?:calendar\s+|business\s+)?days?\b",
    re.IGNORECASE,
)
_DURATION_MONTHS_RE = re.compile(
    rf"\b(?:(?:{_NUMBER_WORDS})\s*(?:\(\s*\d+\s*\))?|\d+)\s*months?\b",
    re.IGNORECASE,
)
_DURATION_YEARS_RE = re.compile(
    rf"\b(?:(?:{_NUMBER_WORDS})\s*(?:\(\s*\d+\s*\))?|\d+)\s*years?\b",
    re.IGNORECASE,
)
_DURATION_HOURS_RE = re.compile(
    rf"\b(?:(?:{_NUMBER_WORDS})\s*(?:\(\s*\d+\s*\))?|\d+)\s*hours?\b",
    re.IGNORECASE,
)
_CURRENCY_RE = re.compile(
    r"\$\s*[\d,]+(?:\.\d+)?(?:\s*[kmb]\b|\s*(?:million|billion|thousand)\b)?", re.IGNORECASE
)
_LEADING_SECTION_HEADING_RE = re.compile(
    r"^\s*(?:section\s+)?\d+(?:\.\d+)*\.?\s+[A-Z]", re.IGNORECASE
)
_LEADING_SECTION_NUM_RE = re.compile(
    r"^\s*(?:section\s+\d+(?:\.\d+)*|(\d+(?:\.\d+)*)[.)])\s+", re.IGNORECASE
)
_BOILERPLATE_NOISE_RE = re.compile(
    r"(?:\b(?:IN WITNESS WHEREOF|AGREED TO AND ACCEPTED BY|Section Intentionally Not Used|Intentionally Omitted)\b|^\s*(?:By|Name|Title|Date)\s*:)",
    re.IGNORECASE,
)


def truncate_on_word_boundary(text: str, max_len: int = 280) -> str:
    """Collapse whitespace and truncate cleanly at a word boundary without cutting words in half."""
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if len(clean) <= max_len:
        return clean
    cutoff = max(1, max_len - 3)
    slice_head = clean[:cutoff]
    last_space = slice_head.rfind(" ")
    if last_space >= cutoff // 2:
        slice_head = slice_head[:last_space]
    return slice_head.rstrip(" ,;:-") + "..."


def clean_deal_label(raw_deal: str) -> str:
    """Turn a raw filename/deal label into a readable deal title without extension or value tags."""
    s = re.sub(r"\.(?:docx|pdf)$", "", raw_deal.strip(), flags=re.IGNORECASE)
    s = re.sub(r"(?:_AI_v\d+|_Customer_Ready|_Lawyer_v\d+)$", "", s, flags=re.IGNORECASE)
    s = re.sub(
        r"(?:^|[\s_\-(\[])(?:\$|usd[\s_\-]*|acv[\s_\-]*)\d+(?:,\d{3})*(?:\.\d+)?\s*[km]?(?=$|[\s_\-)\].])",
        " ",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"(?:^|[\s_\-(\[])\d+(?:\.\d+)?\s*[km](?=$|[\s_\-)\].])", " ", s, flags=re.IGNORECASE
    )
    s = re.sub(r"[_]+", " ", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" -_.")
    return s or "Recent Deal"


def humanize_topic(clause_id: str) -> str:
    """Convert a snake_case clause_id into plain legal English."""
    key = clause_id.strip().lower()
    if key in TOPIC_LABELS:
        return TOPIC_LABELS[key]
    words = [w for w in re.split(r"[_\s]+", clause_id.strip()) if w]
    return " ".join(w.capitalize() for w in words) or "General Terms"


def humanize_theme(theme: str, rule_id: str = "") -> str:
    """Convert a fine-grained theme ID into plain legal English (empty if generic)."""
    key = theme.strip().lower()
    if key in _GENERIC_THEMES or (rule_id and key == f"{rule_id.strip().lower()}_general"):
        return ""
    if key in THEME_LABELS:
        return THEME_LABELS[key]
    words = [w for w in re.split(r"[_\s]+", theme.strip()) if w]
    return " ".join(w.capitalize() for w in words)


def humanize_condition(condition: str) -> str:
    """Turn machine condition expressions into plain English for legal users."""
    raw = (condition or "").strip()
    if not raw or raw == "any":
        return "for any deal size"
    if raw == "verified_repeated_acceptance":
        return "when counterparty pushes back"
    m = re.match(r"deal_value\s*>=\s*(\d+)", raw)
    if m:
        amt = int(m.group(1))
        return f"for deals ${amt:,}+"
    m_lt = re.match(r"deal_value\s*<\s*(\d+)", raw)
    if m_lt:
        amt = int(m_lt.group(1))
        return f"for deals under ${amt:,}"
    return raw.replace("_", " ")


def is_specific_theme(theme: str, rule_id: str = "") -> bool:
    """Return True if theme carries sub-topic signal rather than a generic fallback."""
    t = (theme or "").strip().lower()
    return t not in _GENERIC_THEMES and not (rule_id and t == f"{rule_id.strip().lower()}_general")


def build_plain_english_summary(
    rule_id: str,
    theme: str,
    change_type: str,
    evidence_count: int,
    supporting_deals: list[str],
    *,
    origin: str = "modified",
    condition: str = "",
) -> str:
    """Build a lawyer-readable summary with zero snake_case identifiers or developer jargon."""
    topic = humanize_topic(rule_id)
    subtopic = humanize_theme(theme, rule_id=rule_id)
    topic_label = (
        f"{topic} ({subtopic})" if subtopic and subtopic.lower() != topic.lower() else topic
    )
    deal_cnt = max(1, len({d.strip() for d in supporting_deals if d.strip()}))
    times_txt = f"{evidence_count} time" if evidence_count == 1 else f"{evidence_count} times"
    deals_txt = f"{deal_cnt} deal" if deal_cnt == 1 else f"{deal_cnt} deals"

    if change_type == "add_acceptable_fallback":
        cond_txt = humanize_condition(condition)
        return (
            f"Counsel kept the counterparty's {topic_label} wording {times_txt} across {deals_txt}. "
            f"Add this as an approved fallback ({cond_txt})."
        )
    if change_type == "add_new_rule":
        return (
            f"Counsel edited {topic_label} {times_txt} across {deals_txt}, which is not yet in your Playbook. "
            f"Add this as a new Playbook policy."
        )
    if change_type == "update_preferred":
        return (
            f"Counsel updated the standard {topic_label} position {times_txt} across {deals_txt}. "
            f"Update your Playbook's preferred position."
        )
    if change_type == "tighten_red_line":
        return (
            f"Counsel flagged a stricter walk-away boundary on {topic_label} {times_txt} across {deals_txt}. "
            f"Add this walk-away limit to your Playbook."
        )
    if origin == "missed":
        return (
            f"Counsel manually edited {topic_label} {times_txt} across {deals_txt} where Rulebook made no edit. "
            f"Save this preferred wording so Rulebook catches it automatically."
        )
    return (
        f"Counsel refined the redline wording on {topic_label} {times_txt} across {deals_txt}. "
        f"Save this preferred phrasing in your Playbook."
    )


def build_proposed_change_description(
    rule_id: str,
    theme: str,
    change_type: str,
    proposed_patch: dict[str, Any],
) -> str:
    """Build a crisp plain-English description of the exact Playbook rule mutation."""
    topic = humanize_topic(rule_id)
    subtopic = humanize_theme(theme, rule_id=rule_id)
    target = f"{topic} - {subtopic}" if subtopic and subtopic.lower() != topic.lower() else topic

    if change_type == "add_acceptable_fallback":
        cond = humanize_condition(str(proposed_patch.get("condition", "any")))
        pos = str(proposed_patch.get("position", "")).strip()
        preview = f' "{pos[:160]}..."' if len(pos) > 160 else (f' "{pos}"' if pos else "")
        return f"Add approved fallback to {target} ({cond}):{preview}".strip()
    if change_type == "add_new_rule":
        return (
            f"Create new Playbook policy for {topic} using counsel's standard wording and example."
        )
    if change_type == "update_preferred":
        pos = str(proposed_patch.get("preferred_position", "")).strip()
        preview = f' "{pos[:160]}..."' if len(pos) > 160 else (f' "{pos}"' if pos else "")
        return f"Update {topic} preferred position:{preview}".strip()
    if change_type == "tighten_red_line":
        rl = str(proposed_patch.get("walk_away_red_line", "")).strip()
        return (
            f'Add walk-away limit to {topic}: "{rl}"' if rl else f"Add walk-away limit to {topic}."
        )
    return f"Add counsel's preferred redline wording example to {target} for future contracts."


def diff_changed_tokens(before: str, after: str) -> str:
    """Return the operative changed tokens between before and after wording."""
    b_words = (before or "").split()
    a_words = (after or "").split()
    sm = difflib.SequenceMatcher(None, b_words, a_words, autojunk=False)
    changed: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            changed.extend(b_words[i1:i2])
            changed.extend(a_words[j1:j2])
    return " ".join(changed).strip()


def canonicalize_clause_text(text: str) -> str:
    """Normalize legal wording into canonical tokens with bucketed durations and currency."""
    if not text:
        return ""
    s = (
        text.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    s = _DURATION_DAYS_RE.sub(" NUM_DAYS ", s)
    s = _DURATION_MONTHS_RE.sub(" NUM_MONTHS ", s)
    s = _DURATION_YEARS_RE.sub(" NUM_YEARS ", s)
    s = _DURATION_HOURS_RE.sub(" NUM_HOURS ", s)
    s = _CURRENCY_RE.sub(" NUM_USD ", s)
    s = re.sub(r"\b\d+(?:\.\d+)?\s*%", " NUM_PCT ", s)
    s = re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", s)

    tokens = re.findall(r"[A-Za-z0-9_]+", s)
    out: list[str] = []
    for tok in tokens:
        if tok in {"NUM_DAYS", "NUM_MONTHS", "NUM_YEARS", "NUM_HOURS", "NUM_USD", "NUM_PCT"}:
            out.append(tok)
            continue
        low = tok.lower()
        if low in _LEGAL_STOPWORDS or (len(low) <= 2 and not low.isdigit()):
            continue
        mapped = _SYNONYM_MAP.get(low, low)
        if mapped in _LEGAL_STOPWORDS:
            continue
        out.append(mapped)
    return " ".join(out)


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    clean = re.sub(r"\s+", " ", text.lower()).strip()
    if len(clean) < n:
        return Counter([clean]) if clean else Counter()
    return Counter(clean[i : i + n] for i in range(len(clean) - n + 1))


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    dot = sum(a[k] * b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def semantic_similarity(
    text_a: str,
    text_b: str,
    *,
    theme_a: str = "",
    theme_b: str = "",
    rule_id: str = "",
) -> float:
    """Compute a [0, 1] semantic similarity score between two clause/diff texts."""
    canon_a = canonicalize_clause_text(text_a)
    canon_b = canonicalize_clause_text(text_b)
    if not canon_a and not canon_b:
        return 0.0
    if canon_a == canon_b and canon_a:
        return 1.0

    toks_a = set(canon_a.split())
    toks_b = set(canon_b.split())
    jaccard = len(toks_a & toks_b) / max(1, len(toks_a | toks_b)) if toks_a or toks_b else 0.0

    gram_a = _char_ngrams(canon_a or text_a, n=3)
    gram_b = _char_ngrams(canon_b or text_b, n=3)
    cos = _cosine_counter(gram_a, gram_b)

    theme_bonus = 0.0
    if theme_a and theme_a == theme_b and is_specific_theme(theme_a, rule_id=rule_id):
        theme_bonus = 0.08

    score = 0.46 * jaccard + 0.46 * cos + theme_bonus
    return min(1.0, round(score, 4))


def _pure_content_similarity(text_a: str, text_b: str) -> float:
    canon_a = canonicalize_clause_text(text_a)
    canon_b = canonicalize_clause_text(text_b)
    if not canon_a and not canon_b:
        return 0.0
    if canon_a == canon_b and canon_a:
        return 1.0
    toks_a = set(canon_a.split())
    toks_b = set(canon_b.split())
    jaccard = len(toks_a & toks_b) / max(1, len(toks_a | toks_b)) if (toks_a or toks_b) else 0.0
    cos = _cosine_counter(
        _char_ngrams(canon_a or text_a, n=3), _char_ngrams(canon_b or text_b, n=3)
    )
    return 0.50 * jaccard + 0.50 * cos


def _operative_signature(before: str, after: str) -> str:
    b = (before or "").strip()
    a = (after or "").strip()
    changed = diff_changed_tokens(b, a)
    parts = [p for p in (changed, a if a else b) if p]
    return " ".join(parts).strip()


def are_semantically_similar(
    a_before: str,
    a_after: str,
    b_before: str,
    b_after: str,
    *,
    theme_a: str = "",
    theme_b: str = "",
    rule_id: str = "",
) -> bool:
    """Return True if two Playbook PR diffs represent the same underlying legal edit pattern."""
    if bool((a_after or "").strip()) != bool((b_after or "").strip()):
        return False

    if theme_a == "definitions" and theme_b == "definitions":
        return True

    sig_a = _operative_signature(a_before, a_after)
    sig_b = _operative_signature(b_before, b_after)
    pure_sim = _pure_content_similarity(sig_a, sig_b)

    same_specific_theme = (
        bool(theme_a) and theme_a == theme_b and is_specific_theme(theme_a, rule_id=rule_id)
    )
    if same_specific_theme:
        return pure_sim >= 0.36
    return pure_sim >= 0.52


def _extract_leading_section(text: str) -> str:
    m = _LEADING_SECTION_NUM_RE.match(text or "")
    if not m:
        return ""
    if m.group(1):
        return m.group(1)
    sec_m = re.search(r"(\d+(?:\.\d+)*)", m.group(0))
    return sec_m.group(1) if sec_m else ""


def is_degenerate_pr_noise(before_span: str, after_span: str, change_type: str) -> bool:
    """Detect degenerate alignment noise from legacy paragraph-index shifts or empty diffs."""
    b = re.sub(r"\s+", " ", (before_span or "")).strip()
    a = re.sub(r"\s+", " ", (after_span or "")).strip()
    if not b and not a:
        return True
    if b.lower() == "none" or a.lower() == "none":
        return True
    if b and a and b.lower() == a.lower():
        return True
    if _BOILERPLATE_NOISE_RE.search(b) or _BOILERPLATE_NOISE_RE.search(a):
        return True

    # Playbook exemplars, new rules, and fallbacks require substantive replacement wording
    if change_type in {"add_surgical_exemplar", "add_new_rule"} and (not b or not a):
        return True
    if change_type == "add_acceptable_fallback" and not a:
        return True

    # Extreme length mismatch with zero shared words (e.g. "are fit" -> "5.3. Customer shall make payment...")
    if b and a and len(b) < 20 and len(a) >= 40 and b.lower() not in a.lower():
        toks_b = set(canonicalize_clause_text(b).split())
        toks_a = set(canonicalize_clause_text(a).split())
        if len(toks_b & toks_a) == 0:
            return True

    # Deleted short heading or section banner with no replacement wording
    if not a and change_type != "tighten_red_line":
        words = b.split()
        if len(b) < 55 and (_LEADING_SECTION_HEADING_RE.match(b) or len(words) <= 6):
            return True

    # Mismatched explicit section numbers (e.g. "3. Technical Support..." -> "1.11 Use Restrictions...")
    sec_b = _extract_leading_section(b)
    sec_a = _extract_leading_section(a)
    if sec_b and sec_a and sec_b != sec_a:
        return True

    # Shifted paragraph matched onto an unrelated short heading
    if b and a and len(a) < 48 and _LEADING_SECTION_HEADING_RE.match(a):
        toks_b = set(canonicalize_clause_text(b).split())
        toks_a = set(canonicalize_clause_text(a).split())
        if toks_b and toks_a and len(toks_b & toks_a) == 0:
            return True

    # Unrelated paragraph pair from legacy paragraph-index drift
    if b and a and len(b) >= 25 and len(a) >= 8:
        canon_b = canonicalize_clause_text(b)
        canon_a = canonicalize_clause_text(a)
        toks_b = set(canon_b.split())
        toks_a = set(canon_a.split())
        tok_jaccard = (
            len(toks_b & toks_a) / max(1, len(toks_b | toks_a)) if (toks_b or toks_a) else 0.0
        )
        char_cos = _cosine_counter(_char_ngrams(canon_b or b, n=3), _char_ngrams(canon_a or a, n=3))
        if tok_jaccard < 0.12 and char_cos < 0.26:
            return True

    return False


class _SemanticMergePairDecision(BaseModel):
    pair_index: int
    same_legal_pattern: bool


class _SemanticMergeBatchResponse(BaseModel):
    decisions: list[_SemanticMergePairDecision] = Field(default_factory=list)


def llm_confirm_semantic_merges(
    candidates: list[tuple[str, str, str, str]],
    llm_client: LLMClient,
) -> list[bool]:
    """Optional single-call LLM judge for borderline semantic PR pairs."""
    if not candidates:
        return []
    lines: list[str] = []
    for idx, (b1, a1, b2, a2) in enumerate(candidates):
        lines.append(
            f"[{idx}] Edit A: before={b1[:160]!r} -> after={a1[:160]!r}\n"
            f"    Edit B: before={b2[:160]!r} -> after={a2[:160]!r}"
        )
    sys_prompt = (
        "You deduplicate legal Playbook update proposals. For each numbered pair of contract edits, "
        "return same_legal_pattern=true ONLY if both edits express the same commercial/legal rule "
        "(e.g., same payment term change, same breach notice window, same liability cap, same consent requirement)."
    )
    user_prompt = "\n".join(lines)
    try:
        resp = complete_json_with_options(
            llm_client,
            sys_prompt,
            user_prompt,
            _SemanticMergeBatchResponse,
            reasoning_effort="low",
        )
        by_idx = {d.pair_index: d.same_legal_pattern for d in resp.decisions}
        return [bool(by_idx.get(i, False)) for i in range(len(candidates))]
    except Exception:  # noqa: BLE001 - semantic merge confirmation is optional; treating pairs as unmerged is safe
        return [False for _ in candidates]
