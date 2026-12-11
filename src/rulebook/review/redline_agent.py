"""4-Gate Surgical Redlining Agent with Contract Graph context and minimal-diff guardrail."""

from __future__ import annotations

import concurrent.futures
import json
import logging
import re
import threading
import warnings
from collections.abc import Callable
from contextlib import suppress
from typing import Literal, cast

from pydantic import BaseModel, Field

from rulebook.corpus.templates import (
    detect_silent_template_edits,
    match_document_to_templates,
)
from rulebook.corpus.trajectory import (
    classify_clause_topics,
    split_inline_lead_in_and_body,
)
from rulebook.llm.client import (
    LLMClient,
    complete_json_with_options,
    merge_usage,
    resolve_stage_reasoning_effort,
    usage_delta,
)
from rulebook.models import (
    ClauseDisposition,
    CommentNode,
    CompanyProfile,
    ContractGraph,
    DocumentTree,
    FailedBatchNote,
    InvariantViolationNote,
    LLMUsage,
    ParagraphNode,
    PartyRoleMap,
    Playbook,
    PlaybookRule,
    PrecedentRef,
    ReviewManifest,
    SurgicalEdit,
    TemplateProfile,
    TrackedChange,
    UntouchedClauseNote,
)
from rulebook.ooxml.parser import parse_docx
from rulebook.ooxml.redliner import (
    _find_span_offsets,
    apply_surgical_redlines,
    compute_word_diff_ratio,
    normalize_span_boundaries,
)
from rulebook.playbook.store import RulebookDB
from rulebook.review.graph import build_contract_graph, get_clause_context

logger = logging.getLogger(__name__)

SECTION_REF_CHECK_RE = re.compile(r"\bSections?\s+(\d+(?:\.\d+)*)\b", re.IGNORECASE)
TOC_LINE_RE = re.compile(r"(?:\.{4,}|\t)\s*\d+\s*$")
# Enumeration items ("a. ...", "ii. ...") start lowercase but are list
# items, not mid-sentence continuations (WC-49).
_LIST_LABEL_RE = re.compile(r"^(?:[a-z]{1,2}|[ivx]{1,5})\.\s+[A-Z]")
HIGH_RISK_CONTRADICTION_RE = re.compile(
    r"non-infringement|will not violate|harmful code|computer virus|backup media|"
    r"destroy within|attorneys['\u2019] fees|prevailing party|service credits|"
    r"source code escrow|liquidated damages|kill-switch|byok|"
    r"suspend(?:ing)?\s+(?:the\s+)?services|"
    r"section\s+365|automatic\s+stay|section\s+362|physical\s+access\s+to\s+the\s+facilities",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BRACKET_PLACEHOLDER_RE = re.compile(r"\[[A-Za-z][A-Za-z0-9 _/\-]{2,40}\]")
_STANDARD_DRAFTING_BRACKETS = frozenset(
    {
        "deleted",
        "intentionally omitted",
        "intentionally left blank",
        "reserved",
        "omitted",
    }
)


class _BatchClauseEval(BaseModel):
    paragraph_index: int
    disposition: ClauseDisposition
    target_span: str = ""
    replacement_span: str = ""
    risk_level: Literal["low", "medium", "high", "critical"] = "medium"
    internal_why: str = ""
    internal_precedent: str = ""
    internal_bullets: list[str] = Field(default_factory=list)
    external_rationale: str = ""
    precedent_refs: list[str] = Field(default_factory=list)
    rationale: str = ""


class _BatchEvalResponse(BaseModel):
    evaluations: list[_BatchClauseEval] = Field(default_factory=list)


class _TightenDiffResponse(BaseModel):
    target_span: str
    replacement_span: str


class _TriageAssignment(BaseModel):
    paragraph_index: int
    clause_id: str
    secondary_clause_id: str = ""
    override_existing: bool = False
    reason: str = ""


class _TriageBatchResponse(BaseModel):
    assignments: list[_TriageAssignment] = Field(default_factory=list)


class _ReadabilityRevision(BaseModel):
    edit_index: int | None = None
    paragraph_index: int = -1
    target_span: str
    replacement_span: str
    external_comment: str = ""
    fix_reason: str = ""


class _ReadabilityQAResponse(BaseModel):
    revisions: list[_ReadabilityRevision] = Field(default_factory=list)


class _CrossSectionNewEdit(BaseModel):
    paragraph_index: int
    clause_id: str = "general"
    target_span: str
    replacement_span: str
    risk_level: Literal["low", "medium", "high", "critical"] = "high"
    external_comment: str = ""
    fix_reason: str = ""


class _CrossSectionAuditResponse(BaseModel):
    revisions: list[_ReadabilityRevision] = Field(default_factory=list)
    new_edits: list[_CrossSectionNewEdit] = Field(default_factory=list)


class _ReconcileEditResponse(BaseModel):
    target_span: str
    replacement_span: str
    external_rationale: str = ""


def _match_rules_for_paragraph(
    text: str,
    heading: str,
    playbook: Playbook,
    *,
    parent_heading: str = "",
    max_rules: int = 2,
) -> list[PlaybookRule]:
    """Return 1-2 matching PlaybookRules using heading-weighted multi-topic classification."""
    rules_by_id = {r.clause_id: r for r in playbook.rules}
    topics = classify_clause_topics(
        text, heading, parent_heading=parent_heading, max_topics=max_rules
    )
    matched: list[PlaybookRule] = []
    for topic in topics:
        rule = rules_by_id.get(topic)
        if rule is not None and rule not in matched:
            matched.append(rule)
    if matched:
        return matched
    low = f"{parent_heading} {heading} {text}".lower()
    for rule in playbook.rules:
        key = rule.clause_id.replace("_", " ")
        if key in low or rule.title.lower() in low:
            return [rule]
    return []


def _match_rule_for_paragraph(
    text: str, heading: str, playbook: Playbook, *, parent_heading: str = ""
) -> PlaybookRule | None:
    matched = _match_rules_for_paragraph(
        text, heading, playbook, parent_heading=parent_heading, max_rules=1
    )
    return matched[0] if matched else None


def precedent_source_url(source_file: str) -> str | None:
    """Return a clickable http(s) URL from PrecedentRef.source_file, if available."""
    raw = source_file.strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")):
        return raw
    if raw.startswith("gdrive://"):
        fid = raw[len("gdrive://") :].strip("/")
        return f"https://drive.google.com/file/d/{fid}/view" if fid else None
    if raw.startswith("drive:"):
        fid = raw[len("drive:") :].strip()
        return f"https://drive.google.com/file/d/{fid}/view" if fid else None
    return None


def _format_plain_precedents(precedents: list[PrecedentRef], rule: PlaybookRule) -> str:
    parts: list[str] = []
    for pr in precedents[:2]:
        url = precedent_source_url(pr.source_file)
        deal_label = f"[{pr.deal_id}]({url})" if url else pr.deal_id
        label_bits = [deal_label]
        if pr.date:
            label_bits.append(pr.date)
        heading = pr.clause_heading or rule.title
        detail = pr.summary or pr.quote[:110].strip()
        if detail:
            parts.append(f"{' '.join(label_bits)} ({heading}) - {detail}")
        else:
            outcome_map = {
                "held_preferred": "held standard position",
                "accepted_fallback": "accepted fallback",
                "conceded": "conceded on deal",
                "silent_accept": "accepted as written",
            }
            parts.append(
                f"{' '.join(label_bits)} ({heading}) - {outcome_map.get(pr.outcome, pr.outcome)}"
            )
    return "; ".join(parts)


def _clean_banned_chars(text: str) -> str:
    return text.replace("\u00a7", "Section ").replace("\u2014", " - ").replace("  ", " ").strip()


def _clean_replacement_spacing(text: str) -> str:
    """Remove stray spaces before punctuation and collapse accidental double spaces."""
    if not text:
        return ""
    cleaned = re.sub(r"[ \t]+([,;:.])", r"\1", text)
    cleaned = re.sub(r"([(\[])[ \t]+", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]+([)\]])", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


_EXHIBIT_LABEL_RE = re.compile(
    r"\b(Exhibit|Schedule|Appendix|Annex)\s+([A-Z0-9]+)\b", re.IGNORECASE
)
_MID_SENTENCE_CAP_PREFIXES = (
    "Each ",
    "Neither ",
    "Either ",
    "No ",
    "Any ",
    "All ",
    "Such ",
    "The ",
    "This ",
    "That ",
    "If ",
    "Where ",
    "When ",
    "Subject ",
    "Notwithstanding ",
)


def _fix_span_boundary_spacing(
    orig: str, target_span: str, replacement_span: str
) -> tuple[str, str]:
    """Ensure surgical span replacements never leave orphaned spaces before punctuation or stray caps."""
    repl = _clean_replacement_spacing(_clean_banned_chars(replacement_span))
    if not orig or not target_span:
        return target_span, repl
    s = orig.find(target_span)
    if s < 0:
        return target_span, repl
    e = s + len(target_span)

    if s > 0 and orig[s - 1].isspace() and repl and repl[0] in ",;:.!?)":
        s_ws = s
        while s_ws > 0 and orig[s_ws - 1].isspace():
            s_ws -= 1
        s_word = s_ws
        while s_word > 0 and not orig[s_word - 1].isspace():
            s_word -= 1
        if s_word < s_ws:
            target_span = orig[s_word:e]
            repl = orig[s_word:s_ws] + repl
            s = s_word

    if s > 0 and orig[s - 1].isspace() and not repl and (e == len(orig) or orig[e] in ",;:.!?)"):
        s_ws = s
        while s_ws > 0 and orig[s_ws - 1].isspace():
            s_ws -= 1
        s_word = s_ws
        while s_word > 0 and not orig[s_word - 1].isspace():
            s_word -= 1
        if s_word < s_ws:
            target_span = orig[s_word:e]
            repl = orig[s_word:s_ws]
            s = s_word

    if repl.endswith(" ") and e < len(orig) and orig[e] in ",;:.!?)":
        repl = repl.rstrip()

    if s > 0 and (orig[s - 1].isalnum() or orig[s - 1] in ")]}") and repl and repl[0].isalnum():
        s_word = s
        while s_word > 0 and not orig[s_word - 1].isspace():
            s_word -= 1
        target_span = orig[s_word:e]
        repl = orig[s_word:s] + " " + repl
        s = s_word
        e = s + len(target_span)

    if e < len(orig) and repl and repl[-1].isalnum() and orig[e].isalnum():
        e_word = e
        while e_word < len(orig) and not orig[e_word].isspace():
            e_word += 1
        target_span = orig[s:e_word]
        repl = repl + " " + orig[e:e_word]

    if (
        s > 0
        and orig[:s].rstrip().endswith((",", ";"))
        and repl.startswith(_MID_SENTENCE_CAP_PREFIXES)
    ):
        repl = repl[0].lower() + repl[1:]

    return target_span, repl


def _polish_edit_boundaries_and_hygiene(
    edits: list[SurgicalEdit],
    para_texts: dict[int, str],
    doc: DocumentTree,
) -> None:
    """Clean boundary punctuation spacing, mid-sentence capitalization, and self-referential exhibit phrasing."""
    para_by_idx = {p.index: p for p in doc.paragraphs}
    for edit in edits:
        if edit.disposition == ClauseDisposition.MISSING_REQUIRED_CLAUSE or not edit.target_span:
            continue
        orig = para_texts.get(edit.paragraph_index, "")
        if not orig or edit.target_span not in orig:
            continue

        repl = edit.replacement_span
        p_node = para_by_idx.get(edit.paragraph_index)
        ex_label = ""
        for cand in (
            edit.section,
            p_node.parent_heading if p_node else "",
            p_node.heading if p_node else "",
        ):
            m = _EXHIBIT_LABEL_RE.search(cand or "")
            if m:
                ex_label = f"{m.group(1).title()} {m.group(2).upper()}"
                break
        if ex_label:
            self_ref_re = re.compile(
                rf",?\s*(?:which|and)\s+supersedes\s+any\s+conflicting\s+[^.;]*?\bin\s+{re.escape(ex_label)}\b",
                re.IGNORECASE,
            )
            repl = self_ref_re.sub("", repl)

        new_t, new_r = _fix_span_boundary_spacing(orig, edit.target_span, repl)
        if new_t != edit.target_span or new_r != edit.replacement_span:
            edit.target_span = new_t
            edit.replacement_span = new_r
            new_acc = _simulate_accepted_paragraph(orig, new_t, new_r).strip()
            edit.diff_ratio = compute_word_diff_ratio(orig, new_acc)


def _calibrate_edit_risk_levels(
    edits: list[SurgicalEdit],
    doc: DocumentTree,
) -> None:
    """Calibrate risk_level so Bucket 1 holds critical/high decisions and Bucket 2 absorbs routine cleanup."""
    para_by_idx = {p.index: p for p in doc.paragraphs}
    for edit in edits:
        p_node = para_by_idx.get(edit.paragraph_index)
        is_walk_away = edit.disposition == ClauseDisposition.WALK_AWAY_ESCALATION
        if (
            edit.paragraph_index <= 4
            and (p_node is None or not p_node.section_number)
            and not is_walk_away
        ):
            edit.risk_level = "low"
            continue
        if (
            edit.clause_id in {"publicity", "governing_law"}
            and not is_walk_away
            and edit.risk_level in {"critical", "high"}
        ):
            edit.risk_level = "medium"
            continue
        if (
            (edit.section or "").strip() == "1.1"
            and edit.clause_id not in {"ip_ownership", "data_privacy_security"}
            and not is_walk_away
            and edit.risk_level in {"critical", "high"}
        ):
            edit.risk_level = "medium"
            continue
        if (
            edit.is_table_cell
            and edit.clause_id in {"insurance", "payment_terms"}
            and edit.risk_level == "high"
            and not is_walk_away
        ):
            edit.risk_level = "medium"


def _table_group_for_paragraph(p: ParagraphNode) -> str:
    """Build a crisp group label so edits across the same table collapse into one review card."""
    if not p.is_table_cell:
        return ""
    sec = (p.section_number or "").strip()
    parent = (p.parent_heading or p.heading or "").strip()
    exhibit_label = ""
    for cand in (sec, parent):
        m = _EXHIBIT_LABEL_RE.search(cand)
        if m:
            exhibit_label = f"{m.group(1).title()} {m.group(2).upper()}"
            break
    if exhibit_label and (not sec or sec.isdigit()):
        base = exhibit_label
    elif sec and not sec.isdigit():
        base = sec
    elif exhibit_label:
        base = exhibit_label
    elif sec:
        base = sec
    else:
        base = parent[:48] if parent else "Agreement Table"
    base = _clean_banned_chars(base)
    if p.table_index is not None:
        return f"{base} (Table {p.table_index})"
    return f"{base} Table"


def _stage_effort(llm_client: LLMClient, stage: str, *, clause_id: str = "") -> str | None:
    base = str(getattr(getattr(llm_client, "settings", None), "reasoning_effort", "") or "")
    if not base:
        return None
    return resolve_stage_reasoning_effort(base, stage, clause_id=clause_id)


def _format_internal_comment(
    eval_resp: _BatchClauseEval,
    rule: PlaybookRule,
    precedents: list[PrecedentRef],
) -> str:
    why = eval_resp.internal_why.strip()
    if not why:
        bullets = [b.strip() for b in eval_resp.internal_bullets if b.strip()]
        why = (
            "; ".join(bullets[:2])
            if bullets
            else f"{rule.title}: aligns clause with {rule.preferred_position[:140]}"
        )
    # Clean any accidental snake_case rule_id, section sign, or em-dash
    why = _clean_banned_chars(why.replace(rule.clause_id, rule.title))

    past = eval_resp.internal_precedent.strip()
    if not past:
        past = _format_plain_precedents(precedents, rule)
    else:
        has_link = "http://" in past or "https://" in past
        if not has_link:
            unmatched_links: list[str] = []
            for pr in precedents[:2]:
                url = precedent_source_url(pr.source_file)
                if not url:
                    continue
                pattern = re.compile(rf"\b{re.escape(pr.deal_id)}\b", re.IGNORECASE)
                m = pattern.search(past)
                if m:
                    past = f"{past[: m.start()]}[{m.group(0)}]({url}){past[m.end() :]}"
                else:
                    unmatched_links.append(f"[{pr.deal_id}]({url})")
            if unmatched_links:
                past = f"{past} | Signed agreements: {', '.join(unmatched_links)}"
    past = _clean_banned_chars(past.replace(rule.clause_id, rule.title))

    lines = [f"Why: {why}"]
    if past:
        lines.append(f"Past deals: {past}")
    return "\n".join(lines)


def _global_consistency_warnings(edits: list[SurgicalEdit], graph: ContractGraph) -> dict[int, str]:
    """Verify proposed edits do not introduce dangling Section references."""
    warnings_map: dict[int, str] = {}
    if not graph.section_map:
        return warnings_map
    known_sections = set(graph.section_map.keys())
    for edit in edits:
        for m in SECTION_REF_CHECK_RE.finditer(edit.replacement_span):
            sec = m.group(1)
            if sec not in known_sections:
                warnings_map[edit.paragraph_index] = (
                    f"Edit references Section {sec}, which was not detected in document headings."
                )
    return warnings_map


def _simulate_accepted_paragraph(
    original_text: str, target_span: str, replacement_span: str
) -> str:
    """Return how original_text reads if target_span -> replacement_span is accepted."""
    if not target_span:
        return original_text
    offsets = _find_span_offsets(original_text, target_span)
    if offsets is not None:
        s, e, norm_repl = normalize_span_boundaries(
            original_text, offsets[0], offsets[1], replacement_span
        )
        return f"{original_text[:s]}{norm_repl}{original_text[e:]}"
    return original_text


class _BatchAbortedError(RuntimeError):
    """Raised when remaining batches are skipped after a fatal billing/auth error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _classify_batch_error(exc: Exception) -> tuple[str, str, bool]:
    """Return (error_code, human_message, is_fatal_billing_or_auth) for a batch failure."""
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)
    detail_msg = ""
    if resp is not None:
        try:
            body_json = resp.json()
            if isinstance(body_json, dict):
                err_obj = body_json.get("error")
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    detail_msg = str(err_obj["message"]).strip()[:500]
                elif body_json.get("detail"):
                    detail_msg = str(body_json["detail"]).strip()[:500]
        except Exception:  # noqa: BLE001 - best effort error detail extraction; fall back to the raw response text
            raw_txt = getattr(resp, "text", "")
            if isinstance(raw_txt, str) and raw_txt.strip():
                detail_msg = raw_txt.strip()[:500]
    suffix = f": {detail_msg}" if detail_msg else ""

    if status == 402 or (status is None and "402" in str(exc) and "payment" in str(exc).lower()):
        return "402", f"Provider credit/payment limit reached (HTTP 402){suffix}", True
    if status == 401:
        return "401", f"Provider authentication failed (HTTP 401){suffix}", True
    if status == 429:
        return "429", f"LLM provider rate limit reached (HTTP 429){suffix}", False
    if status is not None:
        return str(status), f"LLM provider error (HTTP {status}){suffix}", False
    return "error", (str(exc).strip()[:500] or exc.__class__.__name__), False


def _is_heading_only_edit(original_text: str, target_span: str, replacement_span: str) -> bool:
    """Return True if an edit alters only the inline lead-in heading while leaving body intact."""
    if not target_span:
        return False
    orig_lead, orig_body = split_inline_lead_in_and_body(original_text)
    if not orig_lead or len(orig_body) < 40:
        return False
    accepted = _simulate_accepted_paragraph(original_text, target_span, replacement_span)
    acc_lead, acc_body = split_inline_lead_in_and_body(accepted)
    if acc_lead:
        return acc_body.strip() == orig_body.strip() and acc_lead.strip() != orig_lead.strip()
    return accepted.strip() == orig_body.strip()


def _adjacent_table_excerpt(doc: DocumentTree, p_index: int, max_chars: int = 900) -> str:
    """Extract compact excerpt of an immediately following table within the same section."""
    if p_index < 0 or p_index >= len(doc.paragraphs):
        return ""
    anchor = doc.paragraphs[p_index]
    if anchor.is_table_cell:
        return ""
    anchor_sec = anchor.section_number
    cells: list[str] = []
    started_table = False
    for nxt in doc.paragraphs[p_index + 1 :]:
        txt = nxt.text_accepted.strip()
        if not nxt.is_table_cell:
            if started_table:
                break
            if not txt and (not nxt.section_number or nxt.section_number == anchor_sec):
                continue
            break
        if (
            not started_table
            and anchor_sec
            and nxt.section_number
            and nxt.section_number != anchor_sec
        ):
            break
        started_table = True
        if txt:
            cells.append(txt)
    if not cells:
        return ""
    joined = " | ".join(cells)
    if len(joined) <= max_chars:
        return joined
    cut = joined[:max_chars].rsplit(" | ", 1)[0]
    return (cut or joined[:max_chars]) + " …"


def _adjacent_table_cells(
    doc: DocumentTree, p_index: int, max_cells: int = 36
) -> list[dict[str, object]]:
    """Return structured table cell entries [{paragraph_index, row, col, row_header, col_header, text}] for an immediately following table."""
    if p_index < 0 or p_index >= len(doc.paragraphs):
        return []
    anchor = doc.paragraphs[p_index]
    if anchor.is_table_cell:
        return []
    anchor_sec = anchor.section_number
    raw_nodes: list[tuple[ParagraphNode, str]] = []
    started_table = False
    for nxt in doc.paragraphs[p_index + 1 :]:
        txt = (nxt.text_accepted or nxt.text_original).strip()
        if not nxt.is_table_cell:
            if started_table:
                break
            if not txt and (not nxt.section_number or nxt.section_number == anchor_sec):
                continue
            break
        if (
            not started_table
            and anchor_sec
            and nxt.section_number
            and nxt.section_number != anchor_sec
        ):
            break
        started_table = True
        if txt:
            raw_nodes.append((nxt, txt))
            if len(raw_nodes) >= max_cells:
                break

    col_headers: dict[int, str] = {}
    row_headers: dict[int, str] = {}
    for node, txt in raw_nodes:
        if node.table_row == 0 and node.table_col is not None:
            col_headers.setdefault(node.table_col, txt[:80])
        if node.table_col == 0 and node.table_row is not None:
            row_headers.setdefault(node.table_row, txt[:80])

    cells: list[dict[str, object]] = []
    for node, txt in raw_nodes:
        entry: dict[str, object] = {"paragraph_index": node.index, "text": txt[:240]}
        if node.table_row is not None and node.table_col is not None:
            entry["row"] = node.table_row
            entry["col"] = node.table_col
            if node.table_row > 0:
                if node.table_row in row_headers:
                    entry["row_header"] = row_headers[node.table_row]
                if node.table_col in col_headers:
                    entry["col_header"] = col_headers[node.table_col]
        cells.append(entry)
    return cells


_EMAIL_PLACEHOLDER_RE = re.compile(
    r"\[(?:vendor|provider|supplier|company|customer|our)?\s*(?:legal\s+)?(?:notice\s+)?e-?mail(?:\s+address)?\]",
    re.IGNORECASE,
)
_COMPANY_NAME_PLACEHOLDER_RE = re.compile(
    r"\[(?:vendor|provider|supplier|company)\s+(?:legal\s+)?name\]",
    re.IGNORECASE,
)


def _compact_company_profile(profile: CompanyProfile | None) -> dict[str, object] | None:
    """Serialize concrete CompanyProfile facts for LLM batch and partner audit context."""
    if profile is None:
        return None
    facts: dict[str, object] = {
        "our_role": profile.our_role,
        "preferred_governing_law": profile.preferred_governing_law,
        "acceptable_venues": profile.acceptable_venues,
        "exclude_un_cisg": profile.exclude_un_cisg,
        "liability_cap": profile.liability_cap,
        "super_cap": profile.super_cap,
        "insurance_cgl_limit": profile.insurance_cgl_limit,
        "insurance_cyber_eo_limit": profile.insurance_cyber_eo_limit,
        "payment_terms_preferred": profile.payment_terms_preferred,
        "payment_terms_fallback": profile.payment_terms_fallback,
        "billing_cadence": profile.billing_cadence,
        "security_certifications": profile.security_certifications,
        "no_llm_training_on_customer_data": profile.no_llm_training_on_customer_data,
        "retain_anonymized_telemetry": profile.retain_anonymized_telemetry,
        "sla_uptime": profile.sla_uptime,
        "support_response_standard": profile.support_response_standard,
        "support_response_paid": profile.support_response_paid,
        "sla_credit_cap": profile.sla_credit_cap,
    }
    if profile.company_legal_name.strip():
        facts["company_legal_name"] = profile.company_legal_name.strip()
    if profile.legal_notice_email.strip():
        facts["legal_notice_email"] = profile.legal_notice_email.strip()
    return facts


def _extract_our_notice_email_from_doc(
    doc: DocumentTree | None,
    party_map: PartyRoleMap | None,
) -> str:
    """Extract our existing notice email (e.g. legal@company.com) from the contract when CompanyProfile lacks one."""
    if doc is None:
        return ""

    us_terms: list[str] = []
    cp_terms: list[str] = []
    if party_map is not None:
        for lbl in party_map.us_labels:
            clean = lbl.strip().lower()
            if clean:
                us_terms.append(clean)
                compact = re.sub(r"[^a-z0-9]", "", clean)
                if len(compact) >= 4:
                    us_terms.append(compact)
        for lbl in party_map.counterparty_labels:
            clean = lbl.strip().lower()
            if clean:
                cp_terms.append(clean)
                compact = re.sub(r"[^a-z0-9]", "", clean)
                if len(compact) >= 4:
                    cp_terms.append(compact)

    best_email = ""
    best_score = -999
    last_notice_idx = -100
    for idx, p in enumerate(doc.paragraphs):
        txt = p.text_accepted or p.text_original or ""
        hdg_combo = f"{p.heading} {p.parent_heading} {txt[:50]}".lower()
        if "notice" in hdg_combo and (
            re.match(r"^\s*\d+(?:\.\d+)*\.?\s*notices\b", txt.lower())
            or "notice" in f"{p.heading} {p.parent_heading}".lower()
        ):
            last_notice_idx = idx
        in_notices = (idx - last_notice_idx) <= 18
        prev_window = " ".join(
            (dp.text_accepted or dp.text_original or "")
            for dp in doc.paragraphs[max(0, idx - 2) : idx]
        ).lower()

        for m in EMAIL_RE.finditer(txt):
            email = m.group(0)
            em_l = email.lower()
            domain_root = em_l.split("@", 1)[1].split(".", 1)[0]
            local_before = txt[max(0, m.start() - 180) : m.start()].lower()

            # Reject addresses whose domain or immediate addressee clearly belongs to the counterparty
            if cp_terms and any(len(c) >= 4 and c in domain_root for c in cp_terms):
                continue
            last_us_pos = max((local_before.rfind(u) for u in us_terms if len(u) >= 4), default=-1)
            last_cp_pos = max((local_before.rfind(c) for c in cp_terms if len(c) >= 4), default=-1)
            if last_cp_pos > last_us_pos and last_cp_pos != -1:
                continue

            mentions_us = any(u in local_before or u in prev_window for u in us_terms)
            score = 0
            if in_notices:
                score += 10
            if mentions_us:
                score += 6
            if em_l.startswith(("legal@", "contracts@", "notices@", "notice@")):
                score += 4
            elif em_l.startswith(("privacy@", "security@", "csoc@", "soc@", "esg@", "support@")):
                score -= 5
            if score > best_score and (
                mentions_us
                or (in_notices and em_l.startswith(("legal@", "contracts@", "notices@")))
            ):
                best_score = score
                best_email = email

    return best_email if best_score >= 6 else ""


def _substitute_company_placeholders(
    edits: list[SurgicalEdit],
    company_profile: CompanyProfile | None,
    para_texts: dict[int, str] | None = None,
    *,
    doc: DocumentTree | None = None,
    party_map: PartyRoleMap | None = None,
) -> int:
    """Deterministically replace bracketed legal email/company placeholders with CompanyProfile or doc facts."""
    email = company_profile.legal_notice_email.strip() if company_profile is not None else ""
    if not email:
        email = _extract_our_notice_email_from_doc(doc, party_map)
    legal_name = company_profile.company_legal_name.strip() if company_profile is not None else ""
    if not email and not legal_name:
        return 0

    replaced = 0
    for edit in edits:
        if not edit.replacement_span:
            continue
        updated_span = edit.replacement_span
        if email:
            updated_span = _EMAIL_PLACEHOLDER_RE.sub(email, updated_span)
        if legal_name:
            updated_span = _COMPANY_NAME_PLACEHOLDER_RE.sub(legal_name, updated_span)
        if updated_span != edit.replacement_span:
            edit.replacement_span = updated_span
            if para_texts and edit.paragraph_index in para_texts:
                orig = para_texts[edit.paragraph_index]
                new_acc = _simulate_accepted_paragraph(orig, edit.target_span, updated_span)
                edit.diff_ratio = compute_word_diff_ratio(orig, new_acc)
            replaced += 1
    return replaced


def _enforce_party_labels(
    edits: list[SurgicalEdit],
    para_texts: dict[int, str],
    party_map: PartyRoleMap | None,
) -> int:
    """Replace drifted generic role labels ('Customer', 'Vendor') with the contract's PartyRoleMap names."""
    if party_map is None:
        return 0

    cp_lower = {lbl.strip().lower() for lbl in party_map.counterparty_labels if lbl.strip()}
    cp_primary = ""
    if not (cp_lower & {"customer", "client", "buyer"}):
        cp_primary = next(
            (
                lbl.strip()
                for lbl in party_map.counterparty_labels
                if lbl.strip()
                and lbl.strip().lower() not in {"customer", "client", "buyer", "company"}
            ),
            "",
        )

    us_lower = {lbl.strip().lower() for lbl in party_map.us_labels if lbl.strip()}
    us_primary = ""
    if not (us_lower & {"vendor", "supplier", "provider"}):
        us_primary = next(
            (
                lbl.strip()
                for lbl in party_map.us_labels
                if lbl.strip() and lbl.strip().lower() not in {"vendor", "supplier", "provider"}
            ),
            "",
        )

    if not cp_primary and not us_primary:
        return 0

    fixed = 0
    for edit in edits:
        if not edit.replacement_span:
            continue
        orig = para_texts.get(edit.paragraph_index, "")
        updated = edit.replacement_span

        if (
            cp_primary
            and not re.search(r"\bCustomers?\b", orig)
            and not re.search(r"\bCustomers?\b", edit.target_span)
        ):
            updated = re.sub(
                r"\bCustomer('s|s')?\b",
                lambda m: f"{cp_primary}{m.group(1) or ''}",
                updated,
            )

        if us_primary:
            for gen in ("Vendor", "Supplier"):
                if not re.search(rf"\b{gen}\b", orig) and not re.search(
                    rf"\b{gen}\b", edit.target_span
                ):
                    updated = re.sub(
                        rf"\b{gen}('s|s')?\b",
                        lambda m: f"{us_primary}{m.group(1) or ''}",
                        updated,
                    )

        if updated != edit.replacement_span:
            edit.replacement_span = updated
            if orig:
                new_acc = _simulate_accepted_paragraph(orig, edit.target_span, updated)
                edit.diff_ratio = compute_word_diff_ratio(orig, new_acc)
            fixed += 1
    return fixed


def _flag_foreign_emails(
    edits: list[SurgicalEdit],
    doc: DocumentTree,
    *,
    allowed_emails: set[str] | None = None,
) -> None:
    """Warn internally if any proposed edit injects an external email not present in the contract."""
    doc_emails = {
        m.group(0).lower()
        for p in doc.paragraphs
        for m in EMAIL_RE.finditer(p.text_accepted or p.text_original or "")
    }
    if allowed_emails:
        doc_emails |= {e.strip().lower() for e in allowed_emails if e and e.strip()}
    for edit in edits:
        if not edit.replacement_span:
            continue
        foreign = [
            m.group(0)
            for m in EMAIL_RE.finditer(edit.replacement_span)
            if m.group(0).lower() not in doc_emails
        ]
        if foreign:
            uniq = ", ".join(dict.fromkeys(foreign))
            warn_line = (
                f"• Warning: Proposed edit introduces external email ({uniq}) not present "
                "in this agreement - verify before sending."
            )
            if warn_line not in edit.internal_comment:
                edit.internal_comment = (
                    f"{edit.internal_comment}\n{warn_line}".strip()
                    if edit.internal_comment
                    else warn_line
                )


def _flag_bracket_placeholders(edits: list[SurgicalEdit]) -> None:
    """Warn internally if any proposed edit introduces a bracketed fill-in placeholder."""
    for edit in edits:
        if not edit.replacement_span:
            continue
        placeholders = [
            m.group(0)
            for m in BRACKET_PLACEHOLDER_RE.finditer(edit.replacement_span)
            if m.group(0)[1:-1].strip().lower() not in _STANDARD_DRAFTING_BRACKETS
        ]
        if placeholders:
            uniq = ", ".join(dict.fromkeys(placeholders))
            warn_line = f"• Action needed: Fill in bracketed placeholder ({uniq}) before sending."
            if warn_line not in edit.internal_comment:
                edit.internal_comment = (
                    f"{edit.internal_comment}\n{warn_line}".strip()
                    if edit.internal_comment
                    else warn_line
                )


def _reconcile_multi_rule_edits(
    candidate_edits: list[SurgicalEdit],
    untouched_favorable: list[UntouchedClauseNote],
    doc: DocumentTree,
    llm_client: LLMClient,
) -> list[SurgicalEdit]:
    """Deduplicate untouched notes and reconcile overlapping multi-rule edits per paragraph."""
    edited_indices = {e.paragraph_index for e in candidate_edits}
    untouched_favorable[:] = [
        u for u in untouched_favorable if u.paragraph_index not in edited_indices
    ]

    para_texts = {
        p.index: (p.text_accepted.strip() or p.text_original.strip()) for p in doc.paragraphs
    }
    by_para: dict[int, list[SurgicalEdit]] = {}
    for edit in candidate_edits:
        by_para.setdefault(edit.paragraph_index, []).append(edit)

    risk_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    reconciled: list[SurgicalEdit] = []

    for p_idx in sorted(by_para.keys()):
        group = by_para[p_idx]
        if len(group) == 1:
            reconciled.append(group[0])
            continue

        orig = para_texts.get(p_idx, "")
        with_offsets: list[tuple[int, int, SurgicalEdit]] = []
        for ed in group:
            off = _find_span_offsets(orig, ed.target_span) if ed.target_span else None
            if off is None:
                with_offsets.append((-1, -1, ed))
            else:
                with_offsets.append((off[0], off[1], ed))

        # Check if all actionable spans are valid and pairwise disjoint
        valid_spans = [(s, e, ed) for s, e, ed in with_offsets if s >= 0]
        valid_spans.sort(key=lambda item: (item[0], item[1]))
        all_disjoint = len(valid_spans) == len(group) and all(
            valid_spans[i][1] <= valid_spans[i + 1][0] for i in range(len(valid_spans) - 1)
        )
        if all_disjoint:
            reconciled.extend(ed for _, _, ed in valid_spans)
            continue

        # Synthesize overlapping multi-rule edits into one coherent edit
        group_sorted = sorted(
            group,
            key=lambda e: (
                risk_rank.get(e.risk_level, 0),
                1 if e.target_span else 0,
            ),
            reverse=True,
        )
        primary = group_sorted[0]
        secondaries = group_sorted[1:]

        merged_why_lines = [primary.internal_comment] if primary.internal_comment else []
        for sec in secondaries:
            if sec.internal_comment and sec.internal_comment not in merged_why_lines:
                merged_why_lines.append(
                    f"[{sec.clause_id.replace('_', ' ').title()}] {sec.internal_comment}"
                )
        combined_internal = "\n".join(merged_why_lines).strip()

        actionable_with_spans = [e for e in group_sorted if e.target_span and e.target_span in orig]
        if len(actionable_with_spans) >= 2 and orig:
            rec_prompt = {
                "original_paragraph": orig,
                "competing_redlines": [
                    {
                        "rule": e.clause_id,
                        "risk_level": e.risk_level,
                        "target_span": e.target_span,
                        "replacement_span": e.replacement_span,
                        "legal_intent": e.internal_comment or e.rationale,
                    }
                    for e in actionable_with_spans
                ],
            }
            try:
                rec_resp = complete_json_with_options(
                    llm_client,
                    "Synthesize overlapping legal redlines from multiple playbook rules into ONE clear, "
                    "non-contradictory edit on original_paragraph. Pick an exact verbatim target_span from "
                    "original_paragraph and a replacement_span satisfying ALL rules cleanly.",
                    json.dumps(rec_prompt, indent=2),
                    _ReconcileEditResponse,
                    reasoning_effort=_stage_effort(llm_client, "reconcile"),
                )
                rt = rec_resp.target_span.strip()
                rr = _clean_replacement_spacing(_clean_banned_chars(rec_resp.replacement_span))
                if rt and rt in orig and not _is_heading_only_edit(orig, rt, rr):
                    rt, rr = _fix_span_boundary_spacing(orig, rt, rr)
                    new_acc = _simulate_accepted_paragraph(orig, rt, rr)
                    primary.target_span = rt
                    primary.replacement_span = rr
                    primary.diff_ratio = compute_word_diff_ratio(orig, new_acc)
                    if rec_resp.external_rationale.strip():
                        primary.external_comment = _clean_banned_chars(rec_resp.external_rationale)
            except Exception as exc:  # noqa: BLE001 - reconciliation is skipped with a warning; the original edits are kept
                warnings.warn(f"Multi-rule edit reconciliation skipped for p{p_idx}: {exc}")

        primary.internal_comment = combined_internal
        reconciled.append(primary)

    return reconciled


def _resolve_qa_revision_spans(
    orig: str,
    old_target: str,
    old_repl: str,
    new_target: str,
    new_repl: str,
) -> tuple[str, str] | None:
    """Ensure a QA revision on an already-edited paragraph preserves prior redlines."""
    new_t = new_target.strip()
    new_r = new_repl.strip()
    if not new_t or new_t not in orig or new_t == new_r:
        return None

    old_off = _find_span_offsets(orig, old_target) if old_target else None
    if old_off is None or old_target == old_repl:
        return new_t, new_r

    old_s, old_e = old_off
    new_s = orig.find(new_t)
    new_e = new_s + len(new_t)

    # Case 1: New span encloses old span -> verify it didn't silently revert old edit.
    if new_s <= old_s and new_e >= old_e:
        if (
            len(old_target) >= 25
            and old_target in new_r
            and (not old_repl or old_repl not in new_r)
        ):
            return None
        return new_t, new_r

    # Case 2: Strictly disjoint -> auto-merge both edits into one enclosing span.
    if new_e <= old_s or new_s >= old_e:
        if old_s < new_s:
            s1, e1, r1 = old_s, old_e, old_repl
            s2, e2, r2 = new_s, new_e, new_r
        else:
            s1, e1, r1 = new_s, new_e, new_r
            s2, e2, r2 = old_s, old_e, old_repl

        ns1, ne1, nr1 = normalize_span_boundaries(orig, s1, e1, r1)
        ns2, ne2, nr2 = normalize_span_boundaries(orig, s2, e2, r2)
        if ne1 > ns2:
            return None
        middle = orig[ne1:ns2]
        if (
            not middle
            and nr1
            and nr2
            and (nr1[-1].isalnum() or nr1[-1] in ")]}")
            and nr2[0].isalnum()
        ):
            middle = " "
        merged_target = orig[ns1:ne2]
        merged_repl = f"{nr1}{middle}{nr2}"
        if merged_target and merged_target in orig and merged_target != merged_repl:
            return merged_target, merged_repl
        return None

    # Case 3: Partial overlap or strict subset -> reject to avoid dropping prior edit.
    return None


def _overlaps_sibling_edit(
    orig: str,
    target_span: str,
    edit: SurgicalEdit,
    all_edits: list[SurgicalEdit],
) -> bool:
    """Return True if target_span overlaps another SurgicalEdit on the same paragraph."""
    res_off = _find_span_offsets(orig, target_span)
    if res_off is None:
        return False
    for other in all_edits:
        if other is edit or other.paragraph_index != edit.paragraph_index or not other.target_span:
            continue
        other_off = _find_span_offsets(orig, other.target_span)
        if other_off is not None and res_off[0] < other_off[1] and other_off[0] < res_off[1]:
            return True
    return False


def _review_accepted_readability(
    candidate_edits: list[SurgicalEdit],
    para_texts: dict[int, str],
    llm_client: LLMClient,
    *,
    party_map: PartyRoleMap | None = None,
    doc: DocumentTree | None = None,
    chunk_size: int = 20,
    on_chunk_done: Callable[[int, int], None] | None = None,
) -> int:
    """Gate 5 QA: verify all accepted redlines read clearly, logically, and coherently."""
    indexed_actionable = [
        (idx, e)
        for idx, e in enumerate(candidate_edits)
        if e.disposition != ClauseDisposition.MISSING_REQUIRED_CLAUSE
        and e.paragraph_index in para_texts
        and bool(e.target_span)
    ]
    if not indexed_actionable:
        return 0

    qa_system_prompt = (
        "You are a senior commercial contracts partner performing a final Accept-All readability review "
        "(Word 'No Markup' view) before sending redlines to the customer.\n"
        "For each item, read `accepted_paragraph` word-for-word as the customer and opposing counsel will see it "
        "once all tracked changes are accepted.\n"
        "CHECK EVERY ITEM FOR:\n"
        "1. Dangling or self-contradictory fragments: e.g. 'Customer may not terminate this Agreement for "
        "convenience at any time upon ten (10) days prior written notice'. When prohibiting or removing a right, "
        "remove its dependent notice periods, timing triggers, or refund mechanics too.\n"
        "2. Contradictory inline headings/lead-ins: When an edit reverses a clause's meaning, update any "
        "contradictory inline title at the start of the paragraph (e.g. '2.1 Unlimited Liability.' -> "
        "'2.1 Limitation of Liability.'; '4.1 Work Made for Hire.' -> '4.1 Intellectual Property Ownership.'; "
        "'6.1 Termination for Convenience.' -> '6.1 No Termination for Convenience.').\n"
        "3. Grammar, article agreement, punctuation, and clunky repetition: e.g. fix awkward splicing like "
        "'any and all claims ... arising out of any third-party ... claim', broken articles, or double punctuation.\n"
        "4. Party & entity alignment: Ensure party labels match `party_map` and NEVER introduce foreign emails, "
        "unrelated product names, or third-party company names.\n"
        "5. Customer comprehension & comment alignment: Ensure a business reader understands the obligation on the "
        "first read, and that the edited wording does not contradict other sections in `edited_sections_summary`.\n"
        "6. Preserve legal protection: Keep our exact commercial/playbook position from `legal_intent` - NEVER "
        "weaken our fallback or risk protection, and NEVER revert a body redline into a heading-only edit.\n"
        "7. Grammar, conjunctions, self-references & defined terms: Restore missing conjunctions after deletions "
        "(e.g., 'preserve all forensic evidence, cooperate fully' -> 'preserve all forensic evidence, and cooperate fully'), "
        "fix mid-sentence stray capitalization (e.g., ', Each Party's' -> ', each Party's'), remove self-referential "
        "'supersedes ... in Exhibit X' when the paragraph is already inside Exhibit X, and never leave newly introduced "
        "undefined capitalized terms without context.\n"
        "RULES:\n"
        "- Return revisions ONLY for items that have a readability, logic, heading, party-name, or grammar issue. "
        "OMIT items that already read cleanly.\n"
        "- Identify each revision by `edit_index` (and `paragraph_index`).\n"
        "- For each revision, `target_span` MUST be an EXACT verbatim substring of `original_paragraph`, and "
        "`replacement_span` MUST produce a crystal-clear, natural, grammatically sound `accepted_paragraph` "
        "(keeping edits as concise as possible while prioritizing clarity).\n"
        "- CRITICAL - PRESERVE EXISTING REDLINES: Any revision you return for an `edit_index` REPLACES that edit's "
        "`current_target_span`/`current_replacement_span`. If you revise another sentence, modifier, or inline heading "
        "on an already-edited paragraph, your `target_span` MUST enclose BOTH `current_target_span` AND the newly "
        "revised text (verbatim from `original_paragraph`), and your `replacement_span` MUST preserve all existing "
        "redlines already present in `accepted_paragraph` - NEVER silently drop or revert a prior edit.\n"
        "- Update `external_comment` only if the revised text requires adjusting the customer-facing explanation "
        "(otherwise leave empty string)."
    )

    edited_summary = [
        {
            "section": e.section or f"para {e.paragraph_index}",
            "clause": e.clause_id,
            "intent": (e.external_comment or e.rationale or e.internal_comment)[:140],
        }
        for _, e in indexed_actionable[:100]
    ]

    qa_cache_obj: dict[str, object] = {
        "edited_sections_summary": edited_summary,
    }
    if party_map is not None:
        qa_cache_obj["party_map"] = party_map.model_dump()
    qa_cache_prefix = json.dumps(qa_cache_obj, indent=2)

    chunks = [
        indexed_actionable[i : i + chunk_size]
        for i in range(0, len(indexed_actionable), chunk_size)
    ]

    para_by_idx = {p.index: p for p in doc.paragraphs} if doc is not None else {}
    accepted_by_idx: dict[int, str] = {}
    if doc is not None:
        edit_by_para = {e.paragraph_index: e for _, e in indexed_actionable}
        for p_node in doc.paragraphs:
            orig_t = para_texts.get(
                p_node.index, (p_node.text_accepted or p_node.text_original).strip()
            )
            ed_for_p = edit_by_para.get(p_node.index)
            accepted_by_idx[p_node.index] = (
                _simulate_accepted_paragraph(
                    orig_t, ed_for_p.target_span, ed_for_p.replacement_span
                )
                if ed_for_p is not None
                else orig_t
            )

    def _run_qa_chunk(
        chunk: list[tuple[int, SurgicalEdit]],
    ) -> list[tuple[SurgicalEdit, _ReadabilityRevision]]:
        by_edit_idx = {edit_idx: e for edit_idx, e in chunk}
        by_para_idx: dict[int, SurgicalEdit] = {}
        for _, e in chunk:
            by_para_idx.setdefault(e.paragraph_index, e)
        redlines_list: list[dict[str, object]] = []
        for edit_idx, e in chunk:
            r_entry: dict[str, object] = {
                "edit_index": edit_idx,
                "paragraph_index": e.paragraph_index,
                "section": e.section,
                "clause_id": e.clause_id,
                "original_paragraph": para_texts[e.paragraph_index],
                "accepted_paragraph": _simulate_accepted_paragraph(
                    para_texts[e.paragraph_index],
                    e.target_span,
                    e.replacement_span,
                ),
                "current_target_span": e.target_span,
                "current_replacement_span": e.replacement_span,
                "legal_intent": e.internal_comment or e.rationale,
                "external_comment": e.external_comment,
            }
            cur_p = para_by_idx.get(e.paragraph_index)
            if cur_p is not None:
                prev_p = para_by_idx.get(e.paragraph_index - 1)
                next_p = para_by_idx.get(e.paragraph_index + 1)
                if prev_p is not None and _is_mid_sentence_split(prev_p, cur_p):
                    r_entry["split_prev_accepted"] = accepted_by_idx.get(prev_p.index, "")[-260:]
                if next_p is not None and _is_mid_sentence_split(cur_p, next_p):
                    r_entry["split_next_accepted"] = accepted_by_idx.get(next_p.index, "")[:260]
            redlines_list.append(r_entry)
        payload: dict[str, object] = {"redlines": redlines_list}
        resp = complete_json_with_options(
            llm_client,
            qa_system_prompt,
            json.dumps(payload, indent=2),
            _ReadabilityQAResponse,
            cache_prefix=qa_cache_prefix,
            reasoning_effort=_stage_effort(llm_client, "readability_qa"),
        )
        matched: list[tuple[SurgicalEdit, _ReadabilityRevision]] = []
        for rev in resp.revisions:
            ed = by_edit_idx.get(rev.edit_index) if rev.edit_index is not None else None
            if ed is None:
                ed = by_para_idx.get(rev.paragraph_index)
            if ed is not None:
                matched.append((ed, rev))
        return matched

    all_revisions: list[tuple[SurgicalEdit, _ReadabilityRevision]] = []
    total_qa = len(chunks)
    if total_qa <= 1:
        for idx_qa, ch in enumerate(chunks, start=1):
            try:
                all_revisions.extend(_run_qa_chunk(ch))
            except Exception as exc:  # noqa: BLE001 - readability QA chunk skipped with a warning; other chunks still apply
                warnings.warn(f"Readability QA chunk skipped due to error: {exc}")
            if on_chunk_done is not None:
                on_chunk_done(idx_qa, total_qa)
    else:
        qa_done = 1
        try:
            all_revisions.extend(_run_qa_chunk(chunks[0]))
        except Exception as exc:  # noqa: BLE001 - readability QA chunk skipped with a warning; other chunks still apply
            warnings.warn(f"Readability QA chunk skipped due to error: {exc}")
        if on_chunk_done is not None:
            on_chunk_done(qa_done, total_qa)
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(6, max(1, len(chunks) - 1))
        ) as pool:
            futs = [pool.submit(_run_qa_chunk, ch) for ch in chunks[1:]]
            for fut in concurrent.futures.as_completed(futs):
                qa_done += 1
                try:
                    all_revisions.extend(fut.result())
                except Exception as exc:  # noqa: BLE001 - readability QA chunk skipped with a warning; other chunks still apply
                    warnings.warn(f"Readability QA chunk skipped due to error: {exc}")
                if on_chunk_done is not None:
                    on_chunk_done(qa_done, total_qa)

    polished = 0
    for edit, rev in all_revisions:
        orig = para_texts.get(edit.paragraph_index, "")
        resolved_spans = _resolve_qa_revision_spans(
            orig,
            edit.target_span,
            edit.replacement_span,
            rev.target_span,
            rev.replacement_span,
        )
        if resolved_spans is None:
            continue
        new_target, new_repl = resolved_spans
        if _is_heading_only_edit(orig, new_target, new_repl):
            continue
        if _overlaps_sibling_edit(orig, new_target, edit, candidate_edits):
            continue
        new_accepted = _simulate_accepted_paragraph(orig, new_target, new_repl).strip()
        if not new_accepted:
            continue
        edit.target_span = new_target
        edit.replacement_span = new_repl
        edit.diff_ratio = compute_word_diff_ratio(orig, new_accepted)
        if rev.external_comment.strip():
            edit.external_comment = rev.external_comment.strip()
        polished += 1
    return polished


def _section_major_prefix(section: str) -> str:
    """Return normalized top-level section key (e.g., '9.3' -> '9', 'S3.2' -> 'S3')."""
    s = section.strip()
    if not s:
        return ""
    if s.lower().startswith("schedule "):
        tok = s.split(None, 1)[1].strip()
        return f"S{tok}" if tok else s
    return s.split(".", 1)[0].strip()


def _is_mid_sentence_split(prev_p: ParagraphNode, next_p: ParagraphNode) -> bool:
    """Return True if prev_p and next_p form a single sentence split across a page break."""
    if prev_p.is_table_cell or next_p.is_table_cell:
        return False
    if next_p.index != prev_p.index + 1:
        return False
    if not prev_p.section_number or next_p.section_number != prev_p.section_number:
        return False
    prev_t = (prev_p.text_accepted or prev_p.text_original).strip()
    next_t = (next_p.text_accepted or next_p.text_original).strip()
    if not prev_t or not next_t:
        return False
    if _LIST_LABEL_RE.match(next_t):
        return False
    return next_t[0].islower() or not prev_t.rstrip().endswith(
        (".", ";", ":", "?", "!", ")", '"', "'")
    )


def _attach_split_continuations(
    grouped_paragraphs: dict[str, tuple[PlaybookRule, list[tuple[ParagraphNode, str]]]],
    doc: DocumentTree,
    attached_table_cell_indices: set[int],
) -> None:
    """Pair page-break split continuation paragraphs (e.g. mid-sentence orphan p+1) with their parent."""
    para_by_idx = {p.index: p for p in doc.paragraphs}
    for _, p_list in grouped_paragraphs.values():
        seen = {p.index for p, _ in p_list}
        added = False
        for p, _ in list(p_list):
            next_p = para_by_idx.get(p.index + 1)
            if next_p is None:
                continue
            if next_p.index in attached_table_cell_indices or next_p.index in seen:
                continue
            next_text = next_p.text_accepted.strip()
            if len(next_text) < 40 or TOC_LINE_RE.search(next_text):
                continue
            if _is_mid_sentence_split(p, next_p):
                p_list.append((next_p, next_text))
                seen.add(next_p.index)
                added = True
        if added:
            p_list.sort(key=lambda item: item[0].index)


def _verify_numeric_and_logical_invariants(
    candidate_edits: list[SurgicalEdit],
    para_texts: dict[int, str],
    doc: DocumentTree,
) -> list[dict[str, object]]:
    """Deterministic post-redline checks for inverted caps, M&A self-contradictions, suspension mismatch, and broken splits."""
    violations: list[dict[str, object]] = []
    para_by_idx = {p.index: p for p in doc.paragraphs}
    edit_by_idx: dict[int, SurgicalEdit] = {}
    for e in candidate_edits:
        if e.disposition != ClauseDisposition.MISSING_REQUIRED_CLAUSE and e.target_span:
            edit_by_idx.setdefault(e.paragraph_index, e)

    accepted_by_idx: dict[int, str] = {}
    for p in doc.paragraphs:
        orig_t = para_texts.get(p.index, (p.text_accepted or p.text_original).strip())
        ed = edit_by_idx.get(p.index)
        accepted_by_idx[p.index] = (
            _simulate_accepted_paragraph(orig_t, ed.target_span, ed.replacement_span).strip()
            if ed is not None
            else orig_t
        )

    def _parse_dollars(text: str) -> list[float]:
        vals: list[float] = []
        for m in re.finditer(
            r"\$\s*([\d,]+(?:\.\d+)?)(?:\s*(million|billion)\b|([MK])\b)?",
            text,
            re.IGNORECASE,
        ):
            try:
                num = float(m.group(1).replace(",", ""))
            except ValueError:
                continue
            unit = (m.group(2) or m.group(3) or "").lower()
            if unit in ("million", "m"):
                num *= 1_000_000.0
            elif unit in ("billion",):
                num *= 1_000_000_000.0
            elif unit == "k":
                num *= 1_000.0
            if num >= 10_000.0:
                vals.append(num)
        return vals

    # 1. Inverted Super-Cap Check (super-cap < general liability cap)
    lol_majors = {
        _section_major_prefix(e.section)
        for e in edit_by_idx.values()
        if e.clause_id == "limitation_of_liability" and e.section
    }
    lol_majors.discard("")
    general_caps: list[tuple[int, float]] = []
    super_caps: list[tuple[int, float]] = []
    for p in doc.paragraphs:
        ed = edit_by_idx.get(p.index)
        sec_maj = _section_major_prefix(p.section_number)
        in_lol = (ed is not None and ed.clause_id == "limitation_of_liability") or (
            bool(sec_maj) and sec_maj in lol_majors
        )
        if not in_lol:
            continue
        acc = accepted_by_idx.get(p.index, "")
        dollars = _parse_dollars(acc)
        if not dollars:
            continue
        is_super = bool(
            re.search(r"shall not apply|super[- ]?cap|exceptions to limitation", acc, re.IGNORECASE)
        )
        if is_super:
            super_caps.append((p.index, min(dollars)))
        elif re.search(
            r"\b(?:aggregate|total|direct)\s+(?:liability|damages)\b|not to exceed|shall not exceed",
            acc,
            re.IGNORECASE,
        ):
            general_caps.append((p.index, max(dollars)))

    if general_caps and super_caps:
        gen_idx, max_gen = max(general_caps, key=lambda x: x[1])
        sup_idx, min_sup = min(super_caps, key=lambda x: x[1])
        if min_sup < max_gen:
            violations.append(
                {
                    "kind": "inverted_super_cap",
                    "paragraph_indices": sorted({gen_idx, sup_idx}),
                    "detail": (
                        f"Inverted liability cap: general cap ceiling (${max_gen:,.0f}) in p={gen_idx} "
                        f"exceeds super-cap (${min_sup:,.0f}) in p={sup_idx}; super-cap must be >= general cap."
                    ),
                }
            )

    # 2. Assignment M&A Self-Contradiction Check
    for p_idx, ed in edit_by_idx.items():
        acc = accepted_by_idx.get(p_idx, "")
        if ed.clause_id != "assignment" and not (
            "assign" in acc.lower() and ("merger" in acc.lower() or "asset sale" in acc.lower())
        ):
            continue
        has_ma_carveout = bool(
            re.search(
                r"may assign[^.]{0,200}(?:acquirer|merger|asset sale|consolidation)",
                acc,
                re.IGNORECASE,
            )
        )
        has_anti_merger_trap = bool(
            re.search(
                r"(?:plan of merger|consolidation|operation of law)[^.]{0,160}"
                r"(?:consent is required|for which prior(?:\s+written)?\s+consent\s+is\s+required|"
                r"assignment made without consent will be void)",
                acc,
                re.IGNORECASE,
            )
        )
        if has_ma_carveout and has_anti_merger_trap:
            violations.append(
                {
                    "kind": "assignment_merger_contradiction",
                    "paragraph_indices": [p_idx],
                    "detail": (
                        f"Assignment paragraph p={p_idx} permits M&A/asset-sale assignment in one sentence "
                        "while leaving a conflicting anti-merger consent requirement in another sentence."
                    ),
                }
            )

    # 3. Non-Payment Suspension Day-Count Mismatch
    susp_days: list[tuple[int, int]] = []
    for p in doc.paragraphs:
        acc = accepted_by_idx.get(p.index, "")
        if not re.search(r"\bsuspend(?:ing|ed)?\b|\bsuspension\b", acc, re.IGNORECASE):
            continue
        for sent in re.split(r"(?<=[.;])\s+", acc):
            if not re.search(r"\bsuspend(?:ing|ed)?\b|\bsuspension\b", sent, re.IGNORECASE):
                continue
            for m in re.finditer(
                r"(?:overdue|past due|outstanding|unpaid|more than|at least|after notice|for)\s+"
                r"(?:[a-z\-]+\s+\()?(\d+)\)?\s*(?:calendar\s+|business\s+)?days?\b|"
                r"\b(\d+)\)?\s*(?:calendar\s+|business\s+)?days?\b[^.]{0,40}\b(?:overdue|past due|outstanding|unpaid)",
                sent,
                re.IGNORECASE,
            ):
                raw_n = m.group(1) or m.group(2)
                if raw_n:
                    days_val = int(raw_n)
                    if 5 <= days_val <= 180:
                        susp_days.append((p.index, days_val))
    distinct_days = {d for _, d in susp_days}
    if len(distinct_days) >= 2 and (
        any(idx in edit_by_idx for idx, _ in susp_days)
        or any(e.clause_id in {"payment_terms", "dispute_resolution"} for e in edit_by_idx.values())
    ):
        first_by_day: dict[int, int] = {}
        for idx, d in susp_days:
            first_by_day.setdefault(d, idx)
        parts = [f"{d}d (p={idx})" for d, idx in sorted(first_by_day.items())]
        violations.append(
            {
                "kind": "suspension_days_mismatch",
                "paragraph_indices": sorted(first_by_day.values()),
                "detail": f"Conflicting non-payment suspension periods across clauses: {', '.join(parts)}.",
            }
        )

    # 4. Mid-Sentence Split-Boundary Orphan Check
    # Repeated page furniture (the same long paragraph verbatim on many
    # pages, e.g. an SEC HTML confidentiality banner flattened into the
    # body by conversion) sits between split halves and is never prose
    # continuation, so pairs touching it are not split pairs (WC-49).
    _furniture_counts: dict[str, int] = {}
    for _fp in doc.paragraphs:
        _ft = " ".join((_fp.text_accepted or _fp.text_original).split())
        if len(_ft) >= 80:
            _furniture_counts[_ft] = _furniture_counts.get(_ft, 0) + 1
    furniture_texts = {t for t, n in _furniture_counts.items() if n >= 3}
    for p in doc.paragraphs:
        next_p = para_by_idx.get(p.index + 1)
        if next_p is None or not _is_mid_sentence_split(p, next_p):
            continue
        if (
            " ".join((p.text_accepted or p.text_original).split()) in furniture_texts
            or " ".join((next_p.text_accepted or next_p.text_original).split()) in furniture_texts
        ):
            continue
        if p.index not in edit_by_idx and next_p.index not in edit_by_idx:
            continue
        acc_p = accepted_by_idx.get(p.index, "").rstrip()
        acc_next = accepted_by_idx.get(next_p.index, "").lstrip()
        if not acc_p or not acc_next:
            continue
        orig_p = para_texts.get(p.index, (p.text_accepted or p.text_original).strip()).rstrip()
        orig_next = para_texts.get(
            next_p.index, (next_p.text_accepted or next_p.text_original).strip()
        ).lstrip()
        orig_p_incomplete = not orig_p.endswith((".", ";", ":", "?", "!", ")", '"', "'"))

        lowercase_break = acc_p.endswith((".", "!", "?")) and acc_next[0].islower()
        unedited_second_half_orphan = (
            (orig_p_incomplete or (orig_next and orig_next[0].islower()))
            and p.index in edit_by_idx
            and next_p.index not in edit_by_idx
            and acc_p.endswith((".", "!", "?"))
        )
        if lowercase_break or unedited_second_half_orphan:
            violations.append(
                {
                    "kind": "split_boundary_orphan",
                    "paragraph_indices": [p.index, next_p.index],
                    "detail": (
                        f"Page-break split across p={p.index} and p={next_p.index}: p={p.index} ends a "
                        f"sentence while continuation p={next_p.index} starts with an unaligned fragment "
                        f"({acc_next[:45]!r})."
                    ),
                }
            )

    return violations


def _collect_unedited_related_clauses(
    candidate_edits: list[SurgicalEdit],
    untouched_favorable: list[UntouchedClauseNote] | None,
    doc: DocumentTree,
    graph: ContractGraph | None,
    grouped_paragraphs: dict[str, tuple[PlaybookRule, list[tuple[ParagraphNode, str]]]] | None,
    max_items: int = 45,
) -> list[tuple[ParagraphNode, str, int]]:
    """Select high-signal unedited paragraphs related to edited sections or schedules."""
    edited_indices = {e.paragraph_index for e in candidate_edits}
    fav_indices = {u.paragraph_index for u in (untouched_favorable or [])}
    edited_majors = {_section_major_prefix(e.section) for e in candidate_edits if e.section}
    edited_majors.discard("")
    edited_exact = {e.section.strip() for e in candidate_edits if e.section}
    edited_topics = {e.clause_id for e in candidate_edits if e.clause_id}
    para_by_idx = {p.index: p for p in doc.paragraphs}
    para_sec_by_idx = {p.index: p.section_number.strip() for p in doc.paragraphs}

    linked_indices: set[int] = set()
    if graph is not None:
        for edge in graph.cross_references:
            tgt_sec = edge.target_section.strip()
            tgt_maj = _section_major_prefix(tgt_sec)
            if tgt_sec in edited_exact or (tgt_maj and tgt_maj in edited_majors):
                linked_indices.add(edge.source_paragraph)
            if edge.source_paragraph in edited_indices and edge.target_paragraph is not None:
                linked_indices.add(edge.target_paragraph)

    para_to_topics: dict[int, set[str]] = {}
    if grouped_paragraphs:
        for cid, (_, plist) in grouped_paragraphs.items():
            for p_node, _ in plist:
                para_to_topics.setdefault(p_node.index, set()).add(cid)

    escrow_edited = any(
        "escrow" in f"{e.target_span} {e.replacement_span} {e.section} {e.rationale}".lower()
        for e in candidate_edits
    ) or any(
        e.paragraph_index < len(doc.paragraphs)
        and "escrow" in (doc.paragraphs[e.paragraph_index].text_accepted or "").lower()
        for e in candidate_edits
        if 0 <= e.paragraph_index < len(doc.paragraphs)
    )

    candidates: list[tuple[int, ParagraphNode, str]] = []
    for p in doc.paragraphs:
        if p.index in edited_indices or p.index in fav_indices or p.is_table_cell:
            continue
        txt = (p.text_accepted or p.text_original).strip()
        if len(txt) < 60 or TOC_LINE_RE.search(txt):
            continue
        sec = p.section_number.strip()
        maj = _section_major_prefix(sec)
        topics_for_p = para_to_topics.get(p.index, set())
        topic = next(iter(topics_for_p), "")
        is_continuation = (
            (
                (p.index - 1) in edited_indices
                and bool(sec)
                and para_sec_by_idx.get(p.index - 1) == sec
                and _is_mid_sentence_split(para_by_idx[p.index - 1], p)
            )
            or (
                (p.index + 1) in edited_indices
                and (p.index + 1) in para_by_idx
                and _is_mid_sentence_split(p, para_by_idx[p.index + 1])
            )
            or (
                (p.index - 1) in edited_indices
                and bool(sec)
                and para_sec_by_idx.get(p.index - 1) == sec
            )
        )
        is_def_heading = "definition" in f"{p.heading} {p.parent_heading}".lower()

        # Tiered priority prevents Section 1 definitions from starving downstream contradiction traps
        priority: int | None = None
        if is_continuation or HIGH_RISK_CONTRADICTION_RE.search(txt):
            priority = 0
        elif p.index in linked_indices or (escrow_edited and "escrow" in txt.lower()):
            priority = 1
        elif (maj and maj in edited_majors and maj != "1" and not is_def_heading) or (
            sec.startswith(("S", "Schedule", "Exhibit")) and bool(topics_for_p & edited_topics)
        ):
            priority = 2
        elif maj and maj in edited_majors:
            priority = 3
        if priority is not None:
            candidates.append((priority, p, topic or "general"))

    candidates.sort(key=lambda item: (item[0], item[1].index))
    return [(p, topic, prio) for prio, p, topic in candidates[:max_items]]


def _resolve_cross_section_contradictions(
    candidate_edits: list[SurgicalEdit],
    para_texts: dict[int, str],
    doc: DocumentTree,
    llm_client: LLMClient,
    *,
    party_map: PartyRoleMap | None = None,
    graph: ContractGraph | None = None,
    untouched_favorable: list[UntouchedClauseNote] | None = None,
    grouped_paragraphs: dict[str, tuple[PlaybookRule, list[tuple[ParagraphNode, str]]]]
    | None = None,
) -> int:
    """Audit redlined + related unedited clauses together to resolve cross-section contradictions."""
    indexed_actionable = [
        (idx, e)
        for idx, e in enumerate(candidate_edits)
        if e.disposition != ClauseDisposition.MISSING_REQUIRED_CLAUSE
        and e.paragraph_index in para_texts
        and bool(e.target_span)
    ]
    if len(indexed_actionable) < 2:
        return 0

    unedited_related = _collect_unedited_related_clauses(
        candidate_edits, untouched_favorable, doc, graph, grouped_paragraphs
    )
    invariant_violations = _verify_numeric_and_logical_invariants(candidate_edits, para_texts, doc)
    if invariant_violations:
        existing_u = {p.index for p, _, _ in unedited_related}
        para_by_idx_all = {p.index: p for p in doc.paragraphs}
        edited_idx_set = {e.paragraph_index for e in candidate_edits}
        for v in invariant_violations:
            for pidx in cast(list[int], v.get("paragraph_indices") or []):
                if (
                    pidx not in edited_idx_set
                    and pidx not in existing_u
                    and pidx in para_by_idx_all
                ):
                    unedited_related.append((para_by_idx_all[pidx], "general", 0))
                    existing_u.add(pidx)

    audit_system_prompt = (
        "You are a senior commercial contracts partner conducting a final cross-document consistency audit "
        "across ALL redlined paragraphs AND related unedited sibling/schedule paragraphs before sending this "
        "agreement to the counterparty.\n"
        "Because clauses were redlined in separate topic batches, an edited section may conflict with another "
        "edited section, its adjacent table, its own inline heading, OR an unedited sibling/schedule clause.\n"
        "HUNT SPECIFICALLY FOR:\n"
        "1. Edited vs. Edited / Table / Heading conflicts (`revisions`):\n"
        "   - Conflicting timelines/SLAs/controls between main body and schedules (e.g., Section 11 24h/72h vs "
        "Schedule 3 72h/15d, or schedule prose contradicting `adjacent_table_excerpt` without a supersede sentence).\n"
        "   - Conflicting indemnity/liability carve-outs (e.g., Section 7 excluding AI Outputs from indemnity while "
        "Section 9 still indemnifies AI Outputs; or Section 10 capping Section 9 while leaving an ambiguous uncapped "
        "IP carve-out instead of limiting uncapped IP liability to direct infringement of the other Party's IP; "
        "or service credits excluded from the liability cap when SLA already makes credits sole and exclusive remedy).\n"
        "   - Source code escrow mismatches between main body and schedules: if a Schedule (e.g., S5.3) removes or "
        "rejects source code escrow while a main-body clause (e.g., 4.5 or 4.8) still mandates source code escrow "
        "deposits (or vice versa), harmonize BOTH clauses so the main body does not override the Schedule under Order of Precedence.\n"
        "   - Conflicting non-payment suspension timelines (e.g., Payment Terms giving a 30-day suspension right while "
        "Dispute Resolution / Continued Services still says 90 days), unrequested prevailing-party attorneys' fees in "
        "enforcement clauses, or orphaned mid-sentence page-break continuation paragraphs.\n"
        "   - Conflicting data destruction / backup-purge timelines (e.g., 30-day active production deletion excluding "
        "routine backups while a sibling destruction clause mandates 45-day/135-day backup-media purge with certification).\n"
        "   - Contradictory express warranties: express non-infringement warranties left intact after disclaiming "
        "non-infringement in the disclaimer (point IP claims solely to IP indemnity) or harmful-code warranties "
        "imposing uncapped Customer personnel restoration costs 'in addition to any other remedies'.\n"
        "   - Contradictory inline paragraph headings whose title opposes the edited body (e.g., '2.7 Strict Prohibition "
        "on Unilateral Platform Suspension.' after suspension rights were restored).\n"
        "2. Unedited Sibling / Schedule Contradictions (`new_edits` on `unedited_related_clauses`):\n"
        "   - Propose a surgical new edit on an unedited clause ONLY when it directly contradicts, undermines, or "
        "re-imports a risk rejected in `edited_clauses` - for example: unedited 9.4 requiring quarterly legal-fee "
        "advancement or waiving comparative fault/mitigation after 9.3 gave us sole defense control and 10.4 imposed "
        "mitigation; unedited 4.5 or S5.3 still mandating source code escrow after the corresponding escrow clause "
        "was deleted; unedited 6.3/9.2.9 mandating 45-day/135-day backup purge or 10-Business-Day subpoena notice "
        "conflicting with 6.1/9.2.7; unedited 11.2.2 express non-infringement warranty contradicting 11.4 disclaimer "
        "or unedited 11.2.10 uncapped harmful-code restoration; unedited 17.4 orphan continuation with 90-day "
        "suspension / prevailing-party attorneys' fees conflicting with 6.1's 30-day suspension; unedited 11.5 granting "
        "Customer termination for convenience with full refund on subprocessor objections contradicting 4.2; unedited "
        "S3.2/S4.2 requiring Client-held BYOK KMS keys or 24h patching after 11.2/11.4 removed BYOK or relaxed patching SLAs.\n"
        "RULES:\n"
        "- Return `revisions` and `new_edits` ONLY when there is a concrete cross-section contradiction, table mismatch, "
        "or contradictory inline heading. OMIT items that are already consistent.\n"
        "- Identify each revision by `edit_index` (and `paragraph_index`), and each new edit by `paragraph_index` and `clause_id`.\n"
        "- Every `target_span` MUST be an EXACT verbatim substring of that clause's `original_paragraph`, and "
        "`replacement_span` MUST harmonize cleanly while preserving our commercial protections.\n"
        "- CRITICAL - PRESERVE EXISTING REDLINES: Any revision in `revisions` for an `edit_index` REPLACES that "
        "edit's `current_target_span`/`current_replacement_span`. If you revise another sentence, modifier, or inline "
        "heading on an already-edited paragraph, your `target_span` MUST enclose BOTH `current_target_span` AND the "
        "newly revised text (verbatim from `original_paragraph`), and your `replacement_span` MUST preserve all existing "
        "redlines already present in `accepted_paragraph` - NEVER silently drop or revert a prior edit.\n"
        "- Include a concise `fix_reason` naming the conflicting section (e.g., 'Aligned 9.4 with 9.3 defense control').\n"
        "- Resolve every item listed in `detected_invariant_violations` if present.\n"
        "- NEVER revert an existing body redline into a heading-only edit, and never propose heading-only new edits."
    )

    edits_payload: list[dict[str, object]] = []
    for edit_idx, e in indexed_actionable[:120]:
        orig = para_texts[e.paragraph_index]
        entry: dict[str, object] = {
            "edit_index": edit_idx,
            "paragraph_index": e.paragraph_index,
            "section": e.section,
            "clause_id": e.clause_id,
            "original_paragraph": orig if len(orig) <= 1400 else f"{orig[:1400]}...",
            "accepted_paragraph": _simulate_accepted_paragraph(
                orig, e.target_span, e.replacement_span
            ),
            "current_target_span": e.target_span,
            "current_replacement_span": e.replacement_span,
        }
        tbl_ex = _adjacent_table_excerpt(doc, e.paragraph_index, max_chars=450)
        if tbl_ex:
            entry["adjacent_table_excerpt"] = tbl_ex
        edits_payload.append(entry)

    payload: dict[str, object] = {"edited_clauses": edits_payload}
    unedited_by_idx: dict[int, tuple[ParagraphNode, str, str]] = {}
    if unedited_related:
        unedited_payload: list[dict[str, object]] = []
        for p_node, topic, _ in unedited_related:
            orig_u = para_texts.get(
                p_node.index, (p_node.text_accepted or p_node.text_original).strip()
            )
            unedited_by_idx[p_node.index] = (p_node, orig_u, topic)
            u_entry: dict[str, object] = {
                "paragraph_index": p_node.index,
                "section": p_node.section_number,
                "clause_id": topic,
                "original_paragraph": orig_u if len(orig_u) <= 1100 else f"{orig_u[:1100]}...",
            }
            u_tbl = _adjacent_table_excerpt(doc, p_node.index, max_chars=400)
            if u_tbl:
                u_entry["adjacent_table_excerpt"] = u_tbl
            unedited_payload.append(u_entry)
        payload["unedited_related_clauses"] = unedited_payload

    if party_map is not None:
        payload["party_map"] = party_map.model_dump()
    if invariant_violations:
        payload["detected_invariant_violations"] = invariant_violations

    try:
        resp = complete_json_with_options(
            llm_client,
            audit_system_prompt,
            json.dumps(payload, indent=2),
            _CrossSectionAuditResponse,
            reasoning_effort=_stage_effort(llm_client, "cross_section_qa"),
        )
    except Exception as exc:  # noqa: BLE001 - cross-section pass skipped with a warning; pre-audit edits are kept
        warnings.warn(f"Cross-section consistency pass skipped due to error: {exc}")
        return 0

    by_edit_idx = dict(indexed_actionable)
    by_para_idx: dict[int, SurgicalEdit] = {}
    for _, e in indexed_actionable:
        by_para_idx.setdefault(e.paragraph_index, e)

    resolved = 0
    for rev in resp.revisions:
        edit = by_edit_idx.get(rev.edit_index) if rev.edit_index is not None else None
        if edit is None:
            edit = by_para_idx.get(rev.paragraph_index)
        if edit is None:
            continue
        orig = para_texts.get(edit.paragraph_index, "")
        resolved_spans = _resolve_qa_revision_spans(
            orig,
            edit.target_span,
            edit.replacement_span,
            rev.target_span,
            rev.replacement_span,
        )
        if resolved_spans is None:
            continue
        new_target, new_repl = resolved_spans
        if _is_heading_only_edit(orig, new_target, new_repl):
            continue
        if _overlaps_sibling_edit(orig, new_target, edit, candidate_edits):
            continue
        new_accepted = _simulate_accepted_paragraph(orig, new_target, new_repl).strip()
        if not new_accepted:
            continue
        edit.target_span = new_target
        edit.replacement_span = new_repl
        edit.diff_ratio = compute_word_diff_ratio(orig, new_accepted)
        if rev.external_comment.strip():
            edit.external_comment = rev.external_comment.strip()
        if rev.fix_reason.strip():
            note = f"• Cross-section consistency fix: {rev.fix_reason.strip()}"
            if note not in edit.internal_comment:
                edit.internal_comment = (
                    f"{edit.internal_comment}\n{note}".strip() if edit.internal_comment else note
                )
        resolved += 1

    fav_indices = {u.paragraph_index for u in (untouched_favorable or [])}
    edited_indices = {e.paragraph_index for e in candidate_edits}
    added_new = 0
    for ne in resp.new_edits:
        if (
            ne.paragraph_index in edited_indices
            or ne.paragraph_index in fav_indices
            or ne.paragraph_index not in unedited_by_idx
        ):
            continue
        p_node, orig_u, inferred_topic = unedited_by_idx[ne.paragraph_index]
        new_target = ne.target_span.strip()
        new_repl = _clean_replacement_spacing(_clean_banned_chars(ne.replacement_span))
        if not new_target or new_target not in orig_u or new_target == new_repl:
            continue
        lead_part, body_part = split_inline_lead_in_and_body(orig_u)
        is_standalone_banner = (
            not p_node.is_table_cell
            and len(orig_u) < 120
            and (
                not lead_part
                or (
                    len(body_part) < 90
                    and bool(
                        re.match(
                            r"^(?:EXHIBIT|SCHEDULE|SECTION|ARTICLE|APPENDIX|ATTACHMENT|ANNEX)\b",
                            orig_u.strip(),
                            re.IGNORECASE,
                        )
                    )
                )
            )
        )
        if not is_standalone_banner and _is_heading_only_edit(orig_u, new_target, new_repl):
            continue
        new_acc = _simulate_accepted_paragraph(orig_u, new_target, new_repl).strip()
        if not new_acc and not is_standalone_banner:
            continue
        reason = ne.fix_reason.strip() or "Aligned with related edited section."
        clause_topic = ne.clause_id.strip() or inferred_topic or "general"
        candidate_edits.append(
            SurgicalEdit(
                paragraph_index=p_node.index,
                paragraph_hash=p_node.text_hash,
                section=p_node.section_number,
                clause_id=clause_topic,
                disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                target_span=new_target,
                replacement_span=new_repl,
                diff_ratio=compute_word_diff_ratio(orig_u, new_acc),
                is_table_cell=p_node.is_table_cell,
                table_group=_table_group_for_paragraph(p_node),
                internal_comment=f"Why: Cross-section consistency fix - {_clean_banned_chars(reason)}",
                external_comment=_clean_banned_chars(ne.external_comment),
                risk_level=ne.risk_level,
                rationale=reason,
            )
        )
        edited_indices.add(p_node.index)
        resolved += 1
        added_new += 1

    if added_new:
        candidate_edits.sort(key=lambda e: e.paragraph_index)

    return resolved


def _apply_disjoint_edits_to_text(orig: str, edits: list[SurgicalEdit]) -> str:
    """Apply one or more edits on the same original paragraph for Accept-All preview."""
    if not edits:
        return orig
    if len(edits) == 1:
        return _simulate_accepted_paragraph(orig, edits[0].target_span, edits[0].replacement_span)
    located: list[tuple[int, int, str]] = []
    for ed in edits:
        if not ed.target_span:
            continue
        off = _find_span_offsets(orig, ed.target_span)
        if off is not None:
            s, e, nr = normalize_span_boundaries(orig, off[0], off[1], ed.replacement_span)
            located.append((s, e, nr))
    if not located:
        return orig
    located.sort(key=lambda item: (item[0], item[1]), reverse=True)
    text = orig
    prev_s = len(orig) + 1
    for s, e, nr in located:
        if e <= prev_s:
            text = f"{text[:s]}{nr}{text[e:]}"
            prev_s = s
    return text


def _build_full_accepted_document_lines(
    doc: DocumentTree,
    candidate_edits: list[SurgicalEdit],
    untouched_favorable: list[UntouchedClauseNote] | None = None,
    *,
    max_total_chars: int = 160_000,
) -> tuple[str, list[dict[str, object]]]:
    """Render the complete Accept-All document with paragraph tags for Partner pre-send audit."""
    edits_by_para: dict[int, list[tuple[int, SurgicalEdit]]] = {}
    for edit_idx, e in enumerate(candidate_edits):
        if e.disposition != ClauseDisposition.MISSING_REQUIRED_CLAUSE and e.target_span:
            edits_by_para.setdefault(e.paragraph_index, []).append((edit_idx, e))

    fav_indices = {u.paragraph_index for u in (untouched_favorable or [])}
    lines: list[str] = []
    edited_spans_ref: list[dict[str, object]] = []

    for p in doc.paragraphs:
        orig = (p.text_accepted or p.text_original).strip()
        if not orig:
            continue
        sec_label = p.section_number or "-"
        if p.index in edits_by_para:
            pairs = edits_by_para[p.index]
            eds = [e for _, e in pairs]
            accepted = _apply_disjoint_edits_to_text(orig, eds)
            e_ids = ",".join(str(ei) for ei, _ in pairs)
            c_ids = ",".join(dict.fromkeys(e.clause_id for e in eds))
            lines.append(f"[p{p.index} | sec={sec_label} | EDITED e={e_ids} ({c_ids})] {accepted}")
            for ei, e in pairs:
                edited_spans_ref.append(
                    {
                        "edit_index": ei,
                        "paragraph_index": e.paragraph_index,
                        "section": e.section,
                        "clause_id": e.clause_id,
                        "original_paragraph": orig if len(orig) <= 1400 else f"{orig[:1400]}...",
                        "current_target_span": e.target_span,
                        "current_replacement_span": e.replacement_span,
                    }
                )
        elif p.index in fav_indices:
            lines.append(f"[p{p.index} | sec={sec_label} | FAVORABLE - DO NOT EDIT] {orig}")
        elif p.is_table_cell:
            grid_tag = (
                f" r{p.table_row}c{p.table_col}"
                if p.table_row is not None and p.table_col is not None
                else ""
            )
            lines.append(f"[p{p.index} | sec={sec_label} | TABLE_CELL{grid_tag}] {orig}")
        else:
            lines.append(f"[p{p.index} | sec={sec_label} | UNEDITED] {orig}")

    joined = "\n".join(lines)
    if len(joined) > max_total_chars:
        compact_lines: list[str] = []
        for line in lines:
            if "| UNEDITED]" in line and len(line) > 850:
                compact_lines.append(line[:850] + "...")
            else:
                compact_lines.append(line)
        joined = "\n".join(compact_lines)[:max_total_chars]

    return joined, edited_spans_ref


def _full_document_partner_audit(
    candidate_edits: list[SurgicalEdit],
    para_texts: dict[int, str],
    doc: DocumentTree,
    playbook: Playbook,
    llm_client: LLMClient,
    *,
    party_map: PartyRoleMap | None = None,
    untouched_favorable: list[UntouchedClauseNote] | None = None,
    company_profile: CompanyProfile | None = None,
) -> int:
    """Pillar 3: Zero-context whole-document Senior Partner Pre-Send Audit."""
    if not doc.paragraphs:
        return 0

    full_doc_str, edited_spans_ref = _build_full_accepted_document_lines(
        doc, candidate_edits, untouched_favorable
    )
    if not full_doc_str.strip():
        return 0

    playbook_summary = [
        {
            "clause_id": r.clause_id,
            "title": r.title,
            "preferred_position": r.preferred_position[:260],
            "walk_away_red_lines": [w[:160] for w in r.walk_away_red_lines[:6]],
        }
        for r in playbook.rules
    ]

    partner_system_prompt = (
        "You are a zero-context Senior Commercial Contracts Partner conducting the final whole-document "
        "Pre-Send Audit of an entire Accept-All agreement before it goes to the counterparty.\n"
        "You are reading the COMPLETE agreement (`full_accepted_document`) from cover header and definitions "
        "through Section 16 and all Schedules & Tables, alongside `playbook_summary` and `edited_spans_reference`.\n"
        "HUNT SPECIFICALLY FOR:\n"
        "1. MISSED TRAPS IN `UNEDITED` PARAGRAPHS (`new_edits`): Catch any unedited clause or sentence that "
        "violates `playbook_summary` or universal B2B SaaS risk guardrails (e.g., customer-held BYOK KMS keys "
        "with instant decryption kill-switch, vendor responsibility for customer-managed endpoints/workstations, "
        "unilateral termination for mere regulatory 'discouragement', uncompensated 24x7 dedicated staffing or "
        "change freezes, ex parte injunctions or prevailing-party attorneys' fees on billing disputes, conflicting "
        "non-payment suspension windows (e.g. 30 days vs 90 days), uncontradicted non-infringement warranties conflicting "
        "with warranty disclaimers, uncapped harmful-code Customer personnel restoration remedies, conflicting data "
        "destruction / backup-purge timelines (e.g. 30-day active purge vs 45/135-day backup-media destruction), "
        "service credits carved out of the liability cap, or orphaned mid-sentence page-break continuation paragraphs. "
        "NEVER edit any `[FAVORABLE - DO NOT EDIT]` paragraph.\n"
        "2. DEFINITION & TERM-CLOCK DRIFT: Verify defined terms (e.g., 'Initial Term', 'Production Acceptance "
        "Date', 'Transition Period', 'Force Majeure Event', 'Service Credits', 'Escrow Deposit') align with edited "
        "commercial sections (for instance, if billing starts on the Effective Date, 'Initial Term' must not start "
        "on post-acceptance sign-off).\n"
        "3. MAIN-BODY <-> SCHEDULE <-> TABLE CONTRADICTIONS: Fix conflicting `[TABLE_CELL]` entries (such as "
        "'Unlimited Authorized Users', 'Perpetual', '<= 24 Hours', '25% cash refund', 'Unlimited pen tests'), "
        "fix collapsed or inverted SLA severity rows so P1/P2/P3/P4 maintain distinct tiered response times, "
        "credit percentages increase monotonically as monthly uptime worsens (smallest credit for the mildest dip, "
        "largest credit for the worst outage tier, NEVER inverted), and 'hourly updates' appear only on P1/P2 rows, "
        "fix missed security-schedule operational traps (ISO 27001 certification, semi-annual CREST pen-tests, 48-hour "
        "Critical/High vulnerability patching, 'suspected' 24-hour breach triggers), and harmonize conflicting unedited "
        "schedule subsections so the entire contract is 100% consistent.\n"
        "4. STALE REFERENCES, ORPHANED BANNERS & CONTRADICTORY HEADINGS: Remove leftover references to deleted concepts (e.g., "
        "'escrow verification' after source code escrow was removed, 'Business Day' state holiday drift after changing "
        "governing law state, or terminated sections in survival lists), "
        'delete (using `replacement_span: ""`) or mark `[Intentionally Omitted]` any orphaned standalone Exhibit/Schedule '
        "header banner whose entire body of clauses has been deleted, and update contradictory top-level article banners "
        "(e.g., 'SECTION 3. FEES, ACCEPTANCE-GATED INVOICING...') to match the edited sections.\n"
        "5. PRESERVE EXISTING REDLINES: Any revision in `revisions` for an `edit_index` REPLACES that edit's "
        "`current_target_span`/`current_replacement_span` from `edited_spans_reference`. Your `target_span` MUST "
        "enclose BOTH `current_target_span` AND the newly revised text (verbatim from `original_paragraph`), and "
        "your `replacement_span` MUST preserve all existing redlines - NEVER silently drop or revert a prior edit.\n"
        "RULES:\n"
        "- Return `revisions` and `new_edits` ONLY for genuine remaining misses, contradictions, or stale "
        "references. OMIT paragraphs that are already clean and consistent.\n"
        "- Every `target_span` MUST be an EXACT verbatim substring of that paragraph's original text (never copy "
        "tag prefixes like '[p12 | ...]' into `target_span`).\n"
        "- NEVER propose heading-only edits on operative body clauses (standalone top-level section banners may "
        "be updated).\n"
        "- Include a concise `fix_reason` naming the conflicting section or missed risk."
    )

    payload: dict[str, object] = {
        "full_accepted_document": full_doc_str,
        "edited_spans_reference": edited_spans_ref,
        "playbook_summary": playbook_summary,
    }
    if party_map is not None:
        payload["party_map"] = party_map.model_dump()
    profile_facts = _compact_company_profile(company_profile)
    if profile_facts is not None:
        payload["company_profile"] = profile_facts

    resp = complete_json_with_options(
        llm_client,
        partner_system_prompt,
        json.dumps(payload, indent=2),
        _CrossSectionAuditResponse,
        reasoning_effort=_stage_effort(llm_client, "partner_audit"),
    )

    by_edit_idx = {
        idx: e
        for idx, e in enumerate(candidate_edits)
        if e.disposition != ClauseDisposition.MISSING_REQUIRED_CLAUSE and e.target_span
    }
    by_para_idx: dict[int, SurgicalEdit] = {}
    for e in by_edit_idx.values():
        by_para_idx.setdefault(e.paragraph_index, e)

    resolved = 0
    for rev in resp.revisions:
        edit = by_edit_idx.get(rev.edit_index) if rev.edit_index is not None else None
        if edit is None:
            edit = by_para_idx.get(rev.paragraph_index)
        if edit is None:
            continue
        orig = para_texts.get(edit.paragraph_index, "")
        resolved_spans = _resolve_qa_revision_spans(
            orig,
            edit.target_span,
            edit.replacement_span,
            rev.target_span,
            rev.replacement_span,
        )
        if resolved_spans is None:
            continue
        new_target, new_repl = resolved_spans
        if _is_heading_only_edit(orig, new_target, new_repl):
            continue
        if _overlaps_sibling_edit(orig, new_target, edit, candidate_edits):
            continue
        new_accepted = _simulate_accepted_paragraph(orig, new_target, new_repl).strip()
        if not new_accepted:
            continue
        edit.target_span = new_target
        edit.replacement_span = new_repl
        edit.diff_ratio = compute_word_diff_ratio(orig, new_accepted)
        if rev.external_comment.strip():
            edit.external_comment = rev.external_comment.strip()
        if rev.fix_reason.strip():
            note = f"• Partner pre-send audit fix: {rev.fix_reason.strip()}"
            if note not in edit.internal_comment:
                edit.internal_comment = (
                    f"{edit.internal_comment}\n{note}".strip() if edit.internal_comment else note
                )
        resolved += 1

    fav_indices = {u.paragraph_index for u in (untouched_favorable or [])}
    edited_indices = {e.paragraph_index for e in candidate_edits}
    para_by_idx = {p.index: p for p in doc.paragraphs}
    valid_clause_ids = {r.clause_id for r in playbook.rules} | {"general_saas_risk", "general"}

    added_new = 0
    for ne in resp.new_edits:
        if ne.paragraph_index in edited_indices or ne.paragraph_index in fav_indices:
            continue
        p_node = para_by_idx.get(ne.paragraph_index)
        if p_node is None:
            continue
        orig_u = para_texts.get(
            p_node.index, (p_node.text_accepted or p_node.text_original).strip()
        )
        new_target = ne.target_span.strip()
        new_repl = _clean_replacement_spacing(_clean_banned_chars(ne.replacement_span))
        if not new_target or new_target not in orig_u or new_target == new_repl:
            continue
        lead_part, body_part = split_inline_lead_in_and_body(orig_u)
        is_standalone_banner = (
            not p_node.is_table_cell
            and len(orig_u) < 120
            and (
                not lead_part
                or (
                    len(body_part) < 90
                    and bool(
                        re.match(
                            r"^(?:EXHIBIT|SCHEDULE|SECTION|ARTICLE|APPENDIX|ATTACHMENT|ANNEX)\b",
                            orig_u.strip(),
                            re.IGNORECASE,
                        )
                    )
                )
            )
        )
        if not is_standalone_banner and _is_heading_only_edit(orig_u, new_target, new_repl):
            continue
        new_acc = _simulate_accepted_paragraph(orig_u, new_target, new_repl).strip()
        if not new_acc and not is_standalone_banner:
            continue
        reason = ne.fix_reason.strip() or "Resolved remaining trap during Partner pre-send audit."
        raw_cid = ne.clause_id.strip()
        clause_topic = raw_cid if raw_cid in valid_clause_ids else "general_saas_risk"
        candidate_edits.append(
            SurgicalEdit(
                paragraph_index=p_node.index,
                paragraph_hash=p_node.text_hash,
                section=p_node.section_number,
                clause_id=clause_topic,
                disposition=ClauseDisposition.PUSHBACK_REQUIRED,
                target_span=new_target,
                replacement_span=new_repl,
                diff_ratio=compute_word_diff_ratio(orig_u, new_acc),
                is_table_cell=p_node.is_table_cell,
                table_group=_table_group_for_paragraph(p_node),
                internal_comment=f"Why: Partner pre-send audit - {_clean_banned_chars(reason)}",
                external_comment=_clean_banned_chars(ne.external_comment),
                risk_level=ne.risk_level,
                rationale=reason,
            )
        )
        edited_indices.add(p_node.index)
        resolved += 1
        added_new += 1

    if added_new:
        candidate_edits.sort(key=lambda e: e.paragraph_index)

    return resolved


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


def review_document(
    docx_path: str,
    output_docx: str,
    playbook: Playbook,
    llm_client: LLMClient,
    *,
    db: RulebookDB | None = None,
    company_profile: CompanyProfile | None = None,
    deal_value: float | None = None,
    our_role: Literal["vendor", "customer"] | None = None,
    paper_type: Literal["auto", "customer_paper", "our_paper"] = "auto",
    our_authors: set[str] | None = None,
    templates: list[TemplateProfile] | None = None,
    semantic_triage: bool = True,
    triage_llm_client: LLMClient | None = None,
    readability_qa: bool = True,
    full_document_audit: bool = True,
    max_diff_ratio: float = 0.35,
    author: str = "Rulebook AI",
    max_clauses: int | None = None,
    progress_callback: Callable[[int, str], None] | None = None,
    on_batch_edits: Callable[[list[SurgicalEdit]], None] | None = None,
) -> ReviewManifest:
    """Run the 4-Gate Contract Graph + Topic-Batched Surgical OOXML Redlining pipeline."""
    _last_pct = 0
    _prog_lock = threading.Lock()

    def _report(pct: int, stage: str) -> None:
        nonlocal _last_pct
        if progress_callback is None:
            return
        clamped = max(0, min(99, int(pct)))
        with _prog_lock:
            clamped = max(clamped, _last_pct)
            _last_pct = clamped
        with suppress(Exception):
            progress_callback(clamped, stage)

    role: Literal["vendor", "customer"] = our_role or playbook.our_role
    active_profile: CompanyProfile | None = (
        company_profile
        if company_profile is not None
        else (db.get_company_profile() if db is not None else None)
    )
    compact_profile = _compact_company_profile(active_profile)
    get_primary_usage = getattr(llm_client, "get_usage", None)
    usage_before: LLMUsage | None = get_primary_usage() if callable(get_primary_usage) else None

    triage_client = triage_llm_client or llm_client
    separate_triage = triage_llm_client is not None and triage_llm_client is not llm_client
    get_triage_usage = getattr(triage_client, "get_usage", None)
    triage_usage_before: LLMUsage | None = (
        get_triage_usage() if (separate_triage and callable(get_triage_usage)) else None
    )

    _report(5, "Reading agreement structure…")
    doc: DocumentTree = parse_docx(docx_path)
    # Counts only (WC-34): paragraph count, never document text. The
    # manifest run ID does not exist yet; it is logged at completion.
    logger.info(
        "review started",
        extra={"event": "review_started", "paragraphs": len(doc.paragraphs)},
    )
    _report(12, "Mapping parties & defined terms…")
    graph: ContractGraph = build_contract_graph(doc, our_role=role, llm_client=llm_client)
    _report(18, "Matching templates & routing clauses…")

    active_templates = (
        templates if templates is not None else (db.list_templates() if db is not None else [])
    )
    matched_tpl, tpl_sim = match_document_to_templates(doc, active_templates)

    resolved_paper_type: Literal["customer_paper", "our_paper"]
    if paper_type == "auto":
        resolved_paper_type = (
            "our_paper"
            if (matched_tpl is not None or len(doc.tracked_changes) > 0)
            else "customer_paper"
        )
    else:
        resolved_paper_type = paper_type

    customer_system_prompt = (
        "You are an expert commercial B2B contracts lawyer performing a surgical first-pass redline "
        "on a batch of clauses sharing one playbook rule.\n"
        f"Our commercial role is: {role}.\n"
        "STRICT RULES:\n"
        "1. ASYMMETRIC FAVORABILITY GATE: Using PartyRoleMap and favorable_direction, if a clause "
        "already favors US (even if worded differently from our template), include it in evaluations "
        "with disposition FAVORABLE_TO_US and empty spans.\n"
        "2. TOLERANCE GATE: ONLY if the counterparty's existing draft already sits within acceptable_range "
        "(considering deal_value if given), OMIT it from evaluations so the output stays concise.\n"
        "3. SURGICAL MINIMAL DIFF & TURN-1 PREFERRED-FIRST DISCIPLINE: For clauses needing redlines "
        "(PUSHBACK_REQUIRED or WALK_AWAY_ESCALATION), pick an exact substring target_span from that clause's "
        "clause_text and provide replacement_span that shifts legal meaning cleanly. On this initial first-pass "
        "review, ALWAYS open with `preferred_position` in `replacement_span` and hold `acceptable_range` "
        "fallbacks in reserve (e.g., open with No Termination for Convenience rather than conceding a Year-3 exit "
        "unprompted), noting fallback authority only inside `internal_why` for our lawyer. NEVER draft vague numeric "
        "or dollar ranges (such as '$2,000,000 to $5,000,000' or '3 to 5 years') into operative contract "
        "`replacement_span` text - always commit to a single concrete baseline figure (e.g., '$5,000,000') in contract "
        "prose and note any acceptable range or active COI verification only inside `internal_why`. Evaluate EVERY clause "
        "in `clauses` from first to last without skipping later subsections or Schedule clauses.\n"
        "4. NO COSMETIC HEADING-ONLY EDITS: NEVER modify only the section heading/adjective (e.g., removing "
        "'Broad' from '9.1 Broad Supplier General Indemnification.') while leaving a risky operative body intact. "
        "Always redline the operative obligations in the body text.\n"
        "5. ADJACENT TABLES: If a clause includes `adjacent_table_excerpt` or `adjacent_table_cells` showing SLA "
        "targets, response times, license limits, security controls, or service credits that conflict with your "
        "redlined prose, emit direct surgical evaluations targeting those conflicting table cell `paragraph_index` "
        "entries (with exact verbatim `target_span` from each cell's `text`) AND state in the anchor clause prose "
        "that your updated terms supersede any conflicting terms in that table (noting the conflict in `internal_why`). "
        "For multi-row SLA, Support Severity, or Credit tables, NEVER stamp identical response times or uptime "
        "thresholds into every severity row: use each cell's `row_header` (e.g., Priority 1 vs Priority 2 vs Priority 3) "
        "and `col_header` to produce distinct, monotonically tiered commitments: response times lengthen from P1 to P4 "
        "(restricting 'hourly updates' strictly to Priority 1 and at most Priority 2, never Priority 3 or Priority 4), "
        "monthly uptime thresholds step down from P1 to P4, and Service Credit percentages MUST increase monotonically "
        "as monthly uptime worsens (smallest credit such as 3% for the mildest uptime dip, stepping up to the largest "
        "capped credit such as 10% for the worst outage tier like '< 99.0%', NEVER inverted). Never put chronic "
        "termination exclusively inside a lower-severity P3/P4 row. Keep prose uptime targets consistent with table "
        "thresholds, and NEVER write 'supersedes ... in Exhibit X' when editing inside Exhibit X itself.\n"
        "6. PARTY, DOMAIN & DEFINED TERMS ALIGNMENT: Strictly use the party labels in `party_map` and terminology "
        "already used in the contract. NEVER copy third-party company names, emails (e.g., from past precedents), or "
        "unrelated product-specific operational jargon (such as 'log scrubbing functions' or 'log contents') into a "
        "contract for a different product domain unless the contract itself or `company_profile` uses those terms. "
        "NEVER introduce a newly capitalized undefined term (such as 'Entitlements', 'Usage Data', or 'Customer Property') "
        "unless it already appears in `defined_terms` or is defined inline on first use (otherwise use plain lowercase "
        "phrasing such as 'applicable usage limits in the Order Form'). When `company_profile` is present, insert exact "
        "values from `company_profile` (such as `legal_notice_email`, `company_legal_name`, COI limits, caps, and "
        "governing law) directly rather than leaving bracketed placeholders like `[Vendor Legal Email]`.\n"
        "7. ACCEPT-ALL READABILITY & COHERENCE (CRITICAL):\n"
        "   - Always mentally substitute replacement_span for target_span into the full clause_text and read "
        "the complete resulting paragraph aloud as if all Track Changes were accepted.\n"
        "   - NEVER leave dangling conditions, notice periods, or modifiers that contradict the edited "
        "obligation (e.g., NEVER write 'Customer may not terminate this Agreement for convenience at any time "
        "upon ten (10) days prior written notice' - remove 'at any time upon ten (10) days prior written notice' too).\n"
        "   - If the edit reverses the meaning of an inline paragraph title/lead-in (e.g., '2.1 Unlimited Liability.', "
        "'4.1 Work Made for Hire.', '6.1 Termination for Convenience.'), include that lead-in in target_span "
        "and update it cleanly in replacement_span so the title matches the body.\n"
        "   - Write natural, easy-to-comprehend commercial English without clunky word repetition "
        "(e.g., 'claims ... arising out of any ... claim') or broken grammar, and preserve sentence continuity across "
        "page-break-split paragraphs (p and p+1) so the next paragraph never starts mid-sentence lowercase. Legal clarity "
        "and customer readability ALWAYS override minimizing word count.\n"
        "8. PLAIN-ENGLISH COMMENTS:\n"
        "   - internal_why: 1 crisp plain-English sentence explaining the commercial risk and our fallback limit. "
        "NEVER use code identifiers (like 'payment_terms'), section sign symbols, or em-dashes.\n"
        "   - internal_precedent: 1 plain-English line citing past deals from retrieved_precedents or rule.precedents "
        "(e.g., 'BD SaaS Addendum (Payment Terms) - pushed back from Net 90 and settled on Net 60'). "
        "NEVER output section sign shorthand like 'AA B' or em-dashes; always spell out 'Section '.\n"
        "   - external_rationale: 1 polite, clear commercial sentence for the counterparty ONLY when a substantive "
        "pushback needs explanation (leave empty string for minor wording tweaks).\n"
        "9. COMMERCIAL PRAGMATISM & SECURITY COVERAGE:\n"
        "   - Publicity: On enterprise customer paper, mutual prior written consent for press releases, logos, and "
        "case studies is acceptable (mark WITHIN_ACCEPTABLE_RANGE or FAVORABLE_TO_US); NEVER replace mutual consent "
        "with a unilateral right to publish Customer's name or case studies without consent.\n"
        "   - Governing Law: Keep governing-law edits proportionate; NEVER inject aggressive prevailing-party "
        "attorneys' fees shifting when the customer's draft omitted fee-shifting, and harmonize any state-specific "
        "banking holiday reference in 'Business Day' if changing governing law state.\n"
        "   - Super-Cap Scaling: When `deal_value` is known, ensure any bounded super-cap in Limitation of Liability "
        "is meaningfully higher than the general cap (e.g., express as 3x annual fees or at least 1.5x the general cap "
        "rather than hardcoding '$1,000,000' when 2x annual fees is already near $1,000,000).\n"
        "   - Warranties & Indemnity: Never leave an express non-infringement warranty intact when disclaiming "
        "non-infringement in the warranty disclaimer (point IP infringement claims solely to IP indemnification), "
        "subject any harmful-code restoration remedy to the Limitation of Liability cap (no uncapped Customer "
        "personnel cost reimbursement), and rely on the Limitation of Liability super-cap rather than inserting an "
        "unusual separate per-claim cap on attorneys' fees alone inside a mutual indemnification intro.\n"
        "   - Security Incident & Exhibits: Under data_privacy_security, ALWAYS tighten 'suspected or confirmed' "
        "incident triggers to 'confirmed' unauthorized access to Customer Data and tighten 24-hour notice clocks to "
        "'without undue delay, and no later than seventy-two (72) hours after confirmation' (unless playbook requires "
        "tighter); ALSO catch rigid security-exhibit traps (mandatory ISO 27001 in addition to SOC 2 Type II, "
        "semi-annual CREST penetration tests, 48-hour Critical/High or 15-day Medium vulnerability remediation SLAs, "
        "and 15-day executive-certified purge deadlines).\n"
        "10. RISK_LEVEL RUBRIC (STRICTLY CALIBRATED):\n"
        "   - 'critical': Walk-away existential traps ONLY (uncapped/asymmetric liability cap, unilateral consequential "
        "damages, work-made-for-hire IP assignment, termination for convenience, MFN parity/rebates, source code escrow, "
        "M&A assignment veto, BYOK HSM kill-switch, uncapped indemnity or counterparty defense control, perpetual "
        "error-free warranty, liquidated damages).\n"
        "   - 'high': Material commercial/operational pushbacks requiring lawyer sign-off (Net 90 to Net 30, 0% "
        "multi-year price cap, 180-day free transition, 24h suspected breach notice, unlimited onsite pen-tests, "
        "90-day subprocessor veto, inflated insurance limits, punitive SLA/cash credits, blanket AI/telemetry bans, "
        "rigid security-exhibit certification/48h-patching SLAs).\n"
        "   - 'medium': Routine playbook alignment safe for fast batch approval (governing law/venue, publicity, order "
        "of precedence, non-existential definitions, standard Force Majeure harmonization, affiliate compliance wording, "
        "exhibit/table cross-reference sync).\n"
        "   - 'low': Cosmetic or header/notice synchronization (cover-page metadata, minor phrasing harmonization)."
    )

    our_paper_system_prompt = (
        "You are an expert commercial B2B contracts lawyer reviewing COUNTERPARTY REDLINES made on "
        "OUR standard agreement template.\n"
        f"Our commercial role is: {role}.\n"
        "Each clause provides our_template_text (original wording before counterparty edits), "
        "counterparty_proposed_text (same as clause_text), counterparty_changes, and counterparty_comments.\n"
        "STRICT RULES:\n"
        "1. FAVORABLE / BENIGN MARKUP GATE: If the counterparty's changes are benign (typo/formatting, "
        "entity name clarification, harmless cross-reference) or favor US, include the clause with "
        "disposition FAVORABLE_TO_US and empty spans so we accept it untouched.\n"
        "2. TOLERANCE GATE: If the counterparty's edit falls within acceptable_range (considering deal_value "
        "if given), OMIT it from evaluations.\n"
        "3. SURGICAL COUNTER-REDLINE: For unacceptable counterparty edits (PUSHBACK_REQUIRED or WALK_AWAY_ESCALATION), "
        "pick target_span as an exact substring from clause_text (counterparty_proposed_text) and provide "
        "replacement_span that restores our template wording from our_template_text or proposes a playbook-aligned "
        "fallback compromise. If the counterparty deleted critical words, anchor target_span on the adjacent phrase "
        "in clause_text and re-insert the restored or compromise language in replacement_span.\n"
        "4. NO COSMETIC HEADING-ONLY EDITS & TABLE/PARTY ALIGNMENT: Never modify only a heading without fixing "
        "risky body text (unless the counterparty only changed the heading). If `adjacent_table_excerpt` conflicts "
        "with your counter-redline, state explicitly that the prose supersedes the table. Strictly use `party_map` "
        "labels and never copy foreign emails or third-party company/product names from precedent examples. When "
        "`company_profile` is present, insert exact `legal_notice_email` and company figures rather than bracketed "
        "placeholders.\n"
        "5. ACCEPT-ALL READABILITY & COHERENCE (CRITICAL):\n"
        "   - Always mentally substitute replacement_span for target_span into the full clause_text and read "
        "the complete resulting paragraph aloud as if all Track Changes were accepted.\n"
        "   - NEVER leave dangling conditions, notice periods, or modifiers that contradict the edited "
        "obligation, and update any contradictory inline paragraph title/lead-in if our counter-redline flips "
        "the clause's meaning.\n"
        "   - Write natural, easy-to-comprehend commercial English without clunky word repetition or broken "
        "grammar. Legal clarity and customer readability ALWAYS override minimizing word count.\n"
        "6. PLAIN-ENGLISH COMMENTS:\n"
        "   - internal_why: 1 crisp plain-English sentence explaining why the counterparty's markup creates risk "
        "and how our counter-redline restores protection. NEVER use code identifiers, section sign symbols, or em-dashes.\n"
        "   - internal_precedent: 1 plain-English line citing past deals from retrieved_precedents or rule.precedents.\n"
        "   - external_rationale: 1 polite, clear commercial sentence explaining our response to the counterparty's "
        "edit or comment (leave empty string for minor wording tweaks).\n"
        "7. RISK_LEVEL RUBRIC: Reserve 'critical' for walk-away existential risks (LoL, IP, T4C, MFN, escrow, "
        "uncapped indemnity, BYOK kill-switch), 'high' for material commercial/security pushbacks, 'medium' for "
        "routine playbook alignment and exhibit sync, and 'low' for minor cosmetic harmonization."
    )

    system_prompt = (
        our_paper_system_prompt if resolved_paper_type == "our_paper" else customer_system_prompt
    )

    rules_by_id = {r.clause_id: r for r in playbook.rules}
    our_authors_norm = (
        {a.strip().lower() for a in our_authors if a.strip()} if our_authors else None
    )

    # Group substantive clauses by matched PlaybookRule on main thread.
    grouped_paragraphs: dict[str, tuple[PlaybookRule, list[tuple[ParagraphNode, str]]]] = {}
    cp_markup_by_idx: dict[int, tuple[list[TrackedChange], list[CommentNode]]] = {}
    silent_baseline_by_idx: dict[int, str] = {}
    attached_table_cell_indices: set[int] = set()
    unmatched_for_triage: list[tuple[ParagraphNode, str]] = []
    triage_matched_count = 0

    if resolved_paper_type == "our_paper":
        marked_paras: list[tuple[ParagraphNode, str]] = []
        for p in doc.paragraphs:
            cp_tcs, cp_comments = _counterparty_markup_for_paragraph(p, our_authors_norm)
            has_cp_text_diff = bool(cp_tcs) and p.text_original.strip() != p.text_accepted.strip()
            has_cp_comment = bool(cp_comments)
            if not (has_cp_text_diff or has_cp_comment):
                continue
            text = p.text_accepted.strip() or p.text_original.strip()
            if len(text) < 25 or TOC_LINE_RE.search(text):
                continue
            cp_markup_by_idx[p.index] = (cp_tcs, cp_comments)
            marked_paras.append((p, text))

        if not marked_paras and matched_tpl is not None:
            silent_edits = detect_silent_template_edits(doc, matched_tpl)
            for p in doc.paragraphs:
                if p.index not in silent_edits:
                    continue
                text = p.text_accepted.strip()
                baseline_txt, _ = silent_edits[p.index]
                silent_baseline_by_idx[p.index] = baseline_txt
                cp_markup_by_idx[p.index] = (
                    [
                        TrackedChange(
                            id="silent",
                            change_type="ins",
                            author="Counterparty",
                            text=(
                                "Modified without Track Changes relative to standard template."
                                if baseline_txt
                                else "Added clause not present in standard template."
                            ),
                            paragraph_index=p.index,
                        )
                    ],
                    [],
                )
                marked_paras.append((p, text))

        if not marked_paras:
            warnings.warn(
                "paper_type='our_paper' selected, but no counterparty tracked changes, comments, "
                "or silent template deviations were detected; falling back to full substantive clause review."
            )
            resolved_paper_type = "customer_paper"
            system_prompt = customer_system_prompt
        else:
            for p, text in marked_paras:
                baseline_txt = silent_baseline_by_idx.get(p.index, p.text_original.strip())
                combined_txt = f"{baseline_txt} {p.text_accepted.strip()}".strip()
                matched_rules = _match_rules_for_paragraph(
                    combined_txt, p.heading, playbook, parent_heading=p.parent_heading
                )
                if not matched_rules:
                    unmatched_for_triage.append((p, text))
                else:
                    for rule in matched_rules:
                        if rule.clause_id not in grouped_paragraphs:
                            grouped_paragraphs[rule.clause_id] = (rule, [])
                        grouped_paragraphs[rule.clause_id][1].append((p, text))

            triaged_map: dict[int, str] = {}
            if semantic_triage and unmatched_for_triage:
                _report(19, "Triaging additional clauses…")
                triaged_map = _triage_unmatched_paragraphs(
                    unmatched_for_triage,
                    playbook,
                    triage_client,
                    on_chunk_done=lambda d, tot: _report(
                        18 + round(6 * d / max(1, tot)),
                        f"Triaging additional clauses ({d} of {tot})…",
                    ),
                )

            general_rule = PlaybookRule(
                clause_id="general_template_deviation",
                title="Template Deviation Review",
                our_role=role,
                favorable_direction=(
                    "Benign clarifications, typo fixes, or edits that narrow our obligations or expand our rights."
                ),
                preferred_position=(
                    "Preserve our standard template wording unless the counterparty edit is commercially "
                    "reasonable and low risk."
                ),
            )
            for p, text in unmatched_for_triage:
                cid = triaged_map.get(p.index)
                if cid and cid in rules_by_id:
                    rule = rules_by_id[cid]
                    triage_matched_count += 1
                else:
                    rule = general_rule
                if rule.clause_id not in grouped_paragraphs:
                    grouped_paragraphs[rule.clause_id] = (rule, [])
                grouped_paragraphs[rule.clause_id][1].append((p, text))

    if resolved_paper_type == "customer_paper":
        # Collect table cells attached to substantive non-table anchors so they are evaluated in context.
        for p in doc.paragraphs:
            if p.is_table_cell:
                continue
            text = p.text_accepted.strip()
            if len(text) < 60 or TOC_LINE_RE.search(text):
                continue
            for cell in _adjacent_table_cells(doc, p.index):
                attached_table_cell_indices.add(int(cast(int, cell["paragraph_index"])))

        substantive_for_routing: list[tuple[ParagraphNode, str]] = []
        initial_rules_by_idx: dict[int, list[str]] = {}
        para_text_by_idx: dict[int, tuple[ParagraphNode, str]] = {}

        for p in doc.paragraphs:
            if p.index in attached_table_cell_indices:
                continue
            text = p.text_accepted.strip()
            if len(text) < 60 or TOC_LINE_RE.search(text):
                continue
            substantive_for_routing.append((p, text))
            para_text_by_idx[p.index] = (p, text)
            matched_rules = _match_rules_for_paragraph(
                text, p.heading, playbook, parent_heading=p.parent_heading
            )
            if not matched_rules:
                initial_rules_by_idx[p.index] = []
                unmatched_for_triage.append((p, text))
                continue
            initial_rules_by_idx[p.index] = [r.clause_id for r in matched_rules]
            for rule in matched_rules:
                if rule.clause_id not in grouped_paragraphs:
                    grouped_paragraphs[rule.clause_id] = (rule, [])
                grouped_paragraphs[rule.clause_id][1].append((p, text))

        should_run_semantic_router = semantic_triage and (
            bool(unmatched_for_triage)
            or (len(playbook.rules) >= 2 and len(substantive_for_routing) >= 3)
        )
        if should_run_semantic_router:
            _report(19, "Triaging and semantically routing clauses…")
            routed_assignments = _semantic_route_document(
                substantive_for_routing,
                initial_rules_by_idx,
                playbook,
                triage_client,
                on_chunk_done=lambda d, tot: _report(
                    18 + round(6 * d / max(1, tot)),
                    f"Triaging and semantically routing clauses ({d} of {tot})…",
                ),
            )
            general_saas_rule: PlaybookRule | None = None

            def _resolve_rule_by_id(cid: str) -> PlaybookRule | None:
                nonlocal general_saas_rule
                if cid in rules_by_id:
                    return rules_by_id[cid]
                if cid == "general_saas_risk":
                    if general_saas_rule is None:
                        general_saas_rule = _general_saas_risk_rule(role)
                    return general_saas_rule
                return None

            def _attach_to_rule(cid: str, p_node: ParagraphNode, p_text: str) -> bool:
                rule_obj = _resolve_rule_by_id(cid)
                if rule_obj is None:
                    return False
                if rule_obj.clause_id not in grouped_paragraphs:
                    grouped_paragraphs[rule_obj.clause_id] = (rule_obj, [])
                existing_plist = grouped_paragraphs[rule_obj.clause_id][1]
                if not any(ep.index == p_node.index for ep, _ in existing_plist):
                    existing_plist.append((p_node, p_text))
                    return True
                return False

            for item in routed_assignments:
                pair = para_text_by_idx.get(item.paragraph_index)
                if pair is None:
                    continue
                p_node, p_text = pair
                was_unmatched = not initial_rules_by_idx.get(p_node.index)
                if item.override_existing:
                    target_cids = [item.clause_id]
                    if item.secondary_clause_id:
                        target_cids.append(item.secondary_clause_id)
                    if any(_resolve_rule_by_id(c) is not None for c in target_cids):
                        for _, plist in grouped_paragraphs.values():
                            plist[:] = [(ep, et) for ep, et in plist if ep.index != p_node.index]
                        added_any = False
                        for c in target_cids:
                            if _attach_to_rule(c, p_node, p_text):
                                added_any = True
                        if added_any:
                            triage_matched_count += 1
                else:
                    added_primary = _attach_to_rule(item.clause_id, p_node, p_text)
                    added_secondary = (
                        _attach_to_rule(item.secondary_clause_id, p_node, p_text)
                        if item.secondary_clause_id
                        else False
                    )
                    if was_unmatched and (added_primary or added_secondary):
                        triage_matched_count += 1

    _attach_split_continuations(grouped_paragraphs, doc, attached_table_cell_indices)

    # Optional sampling for fast spot-checks (round-robin across topics up to max_clauses).
    if max_clauses is not None and max_clauses > 0:
        sampled: dict[str, tuple[PlaybookRule, list[tuple[ParagraphNode, str]]]] = {}
        topic_queues = {cid: list(p_list) for cid, (_, p_list) in grouped_paragraphs.items()}
        picked = 0
        seen_para_indices: set[int] = set()
        while picked < max_clauses and any(topic_queues.values()):
            for cid in list(topic_queues.keys()):
                q = topic_queues[cid]
                while q and q[0][0].index in seen_para_indices:
                    q.pop(0)
                if not q:
                    continue
                item_pair = q.pop(0)
                seen_para_indices.add(item_pair[0].index)
                rule = grouped_paragraphs[cid][0]
                if cid not in sampled:
                    sampled[cid] = (rule, [])
                sampled[cid][1].append(item_pair)
                picked += 1
                if picked >= max_clauses:
                    break
        grouped_paragraphs = sampled

    # Build topic batches (max 8 clauses per batch) and pre-fetch precedents on main thread.
    batches: list[
        tuple[PlaybookRule, list[PrecedentRef], list[tuple[ParagraphNode, str, dict[str, object]]]]
    ] = []
    chunk_size = 8
    for clause_id, (rule, p_list) in grouped_paragraphs.items():
        combined_sample = " ".join(t[:200] for _, t in p_list[:5])
        precedents = (
            db.search_precedents(clause_id, combined_sample, limit=3) if db is not None else []
        )
        if not precedents:
            precedents = list(rule.precedents[:3])
        else:
            rule_prec_by_deal = {
                rp.deal_id.strip().lower(): rp for rp in rule.precedents if rp.source_file
            }
            for pr in precedents:
                if not pr.source_file:
                    fallback_pr = rule_prec_by_deal.get(pr.deal_id.strip().lower())
                    if fallback_pr is not None:
                        pr.source_file = fallback_pr.source_file
        for i in range(0, len(p_list), chunk_size):
            chunk = p_list[i : i + chunk_size]
            items = []
            for p, text in chunk:
                cp_tcs, cp_comments = cp_markup_by_idx.get(p.index, ([], []))
                items.append(
                    (
                        p,
                        text,
                        _compact_clause_item(
                            p,
                            text,
                            graph,
                            doc,
                            is_our_paper=(resolved_paper_type == "our_paper"),
                            cp_tcs=cp_tcs,
                            cp_comments=cp_comments,
                            template_baseline_text=silent_baseline_by_idx.get(p.index),
                        ),
                    )
                )
            batches.append((rule, precedents, items))

    # Immutable agreement-level prefix shared verbatim across all topic batches for OpenRouter prompt cache hits.
    agreement_outline: list[str] = []
    seen_outline: set[str] = set()
    for p in doc.paragraphs:
        if p.is_table_cell:
            continue
        p_txt = (p.text_accepted or p.text_original).strip()
        if not p_txt or len(p_txt) > 120:
            continue
        is_hdr = (
            "heading" in (p.style_name or "").lower()
            or "title" in (p.style_name or "").lower()
            or bool(
                re.match(
                    r"^(?:SECTION|ARTICLE|EXHIBIT|SCHEDULE|APPENDIX|ANNEX)\b", p_txt, re.IGNORECASE
                )
            )
        )
        if is_hdr and p_txt not in seen_outline:
            seen_outline.add(p_txt)
            agreement_outline.append(p_txt)
            if len(agreement_outline) >= 30:
                break

    shared_prefix_obj: dict[str, object] = {
        "deal_value": deal_value,
        "party_map": graph.party_map.model_dump(),
    }
    if agreement_outline:
        shared_prefix_obj["agreement_outline"] = agreement_outline
    if compact_profile is not None:
        shared_prefix_obj["company_profile"] = compact_profile
    if graph.defined_terms:
        shared_prefix_obj["defined_terms"] = [
            {"term": dt.term, "definition": dt.definition[:180], "section": dt.section}
            for dt in graph.defined_terms[:25]
        ]
    shared_batch_prefix = json.dumps(shared_prefix_obj, indent=2)

    def _evaluate_batch(
        batch: tuple[
            PlaybookRule, list[PrecedentRef], list[tuple[ParagraphNode, str, dict[str, object]]]
        ],
    ) -> tuple[str, int, list[SurgicalEdit], list[UntouchedClauseNote]]:
        if fatal_abort.is_set():
            raise _BatchAbortedError(
                fatal_info.get("code", "aborted"),
                fatal_info.get("message", "Aborted after fatal provider error"),
            )
        rule, precedents, items = batch
        para_lookup: dict[int, tuple[ParagraphNode, str]] = {}
        for p, text, item in items:
            para_lookup[p.index] = (p, text)
            adjacent_cells = cast(list[dict[str, object]], item.get("adjacent_table_cells") or [])
            for cell in adjacent_cells:
                c_idx = int(cast(int, cell["paragraph_index"]))
                if 0 <= c_idx < len(doc.paragraphs):
                    c_node = doc.paragraphs[c_idx]
                    c_text = (c_node.text_accepted or c_node.text_original).strip()
                    if c_text:
                        para_lookup.setdefault(c_idx, (c_node, c_text))
        user_payload = {
            "rule": rule.model_dump(),
            "retrieved_precedents": [pr.model_dump() for pr in precedents],
            "clauses": [item for _, _, item in items],
        }
        batch_resp = complete_json_with_options(
            llm_client,
            system_prompt,
            json.dumps(user_payload, indent=2),
            _BatchEvalResponse,
            cache_prefix=shared_batch_prefix,
            reasoning_effort=_stage_effort(llm_client, "batch_eval", clause_id=rule.clause_id),
        )

        batch_edits: list[SurgicalEdit] = []
        batch_fav: list[UntouchedClauseNote] = []
        pending_candidates: list[dict[str, object]] = []

        for ev in batch_resp.evaluations:
            match = para_lookup.get(ev.paragraph_index)
            if match is None:
                continue
            p, text = match

            if ev.disposition == ClauseDisposition.FAVORABLE_TO_US:
                batch_fav.append(
                    UntouchedClauseNote(
                        paragraph_index=p.index,
                        section=p.section_number,
                        clause_id=rule.clause_id,
                        disposition=ev.disposition,
                        reason=ev.rationale or "Favorable to our side; left untouched.",
                    )
                )
                continue

            if ev.disposition == ClauseDisposition.WITHIN_ACCEPTABLE_RANGE:
                continue

            target_span = ev.target_span.strip()
            replacement_span = _clean_replacement_spacing(_clean_banned_chars(ev.replacement_span))
            if not target_span or target_span not in text:
                if (
                    replacement_span
                    and len(text) > 150
                    and len(replacement_span) < 0.55 * len(text)
                ):
                    locate_prompt = (
                        "Return the EXACT substring target_span from the original clause that should be "
                        "replaced by replacement_span.\n\n"
                        f"Original clause:\n{text}\n\nReplacement:\n{replacement_span}"
                    )
                    located = complete_json_with_options(
                        llm_client,
                        "Locate exact target_span substring.",
                        locate_prompt,
                        _TightenDiffResponse,
                        reasoning_effort=_stage_effort(llm_client, "locate_span"),
                    )
                    if located.target_span and located.target_span in text:
                        target_span = located.target_span
                        if located.replacement_span:
                            replacement_span = _clean_replacement_spacing(
                                _clean_banned_chars(located.replacement_span)
                            )
                    else:
                        continue
                else:
                    target_span = text

            accepted_text = _simulate_accepted_paragraph(text, target_span, replacement_span)
            diff_ratio = compute_word_diff_ratio(text, accepted_text)
            pending_candidates.append(
                {
                    "ev": ev,
                    "p": p,
                    "text": text,
                    "target_span": target_span,
                    "replacement_span": replacement_span,
                    "accepted_text": accepted_text,
                    "diff_ratio": diff_ratio,
                }
            )

        # Gate 2 Guardrail: Run overly broad rewrite tightening concurrently across candidate edits in the batch.
        def _tighten_candidate(item: dict[str, object]) -> tuple[str, str, float]:
            c_text = str(item["text"])
            c_target = str(item["target_span"])
            c_repl = str(item["replacement_span"])
            c_acc = str(item["accepted_text"])
            c_ratio = float(item["diff_ratio"])  # type: ignore[arg-type]
            tighten_prompt = (
                f"Your suggested edit had paragraph word diff ratio {c_ratio:.2f} (> {max_diff_ratio:.2f}). "
                "Compress ONLY unnecessary rewrites while keeping the full accepted paragraph grammatically "
                "clean, logically coherent, and easy for the customer to read. NEVER keep dangling conditions, "
                "notice periods, or contradictory words just to reduce the diff ratio. If narrowing the edit "
                "would make the accepted paragraph awkward, ambiguous, or contradictory, return the cleaner "
                "wording unchanged.\n\n"
                f"Original clause:\n{c_text}\n\n"
                f"Resulting accepted paragraph:\n{c_acc}\n\n"
                f"Previous target_span:\n{c_target}\n\n"
                f"Previous replacement_span:\n{c_repl}"
            )
            tightened = complete_json_with_options(
                llm_client,
                "Compress a legal redline to clear, minimal operative word changes.",
                tighten_prompt,
                _TightenDiffResponse,
                reasoning_effort=_stage_effort(llm_client, "tighten_diff"),
            )
            if tightened.target_span and tightened.target_span in c_text:
                t_repl = _clean_replacement_spacing(_clean_banned_chars(tightened.replacement_span))
                if not _is_heading_only_edit(c_text, tightened.target_span, t_repl):
                    new_accepted = _simulate_accepted_paragraph(
                        c_text, tightened.target_span, t_repl
                    )
                    new_ratio = compute_word_diff_ratio(c_text, new_accepted)
                    if new_ratio < c_ratio:
                        return tightened.target_span, t_repl, new_ratio
            return c_target, c_repl, c_ratio

        tighten_indices = [
            idx
            for idx, item in enumerate(pending_candidates)
            if not bool(cast(ParagraphNode, item["p"]).is_table_cell)
            and cast(_BatchClauseEval, item["ev"]).disposition
            != ClauseDisposition.MISSING_REQUIRED_CLAUSE
            and bool(item["replacement_span"])
            and float(cast(float, item["diff_ratio"])) > max_diff_ratio
        ]
        if len(tighten_indices) == 1:
            idx0 = tighten_indices[0]
            nt, nr, nratio = _tighten_candidate(pending_candidates[idx0])
            pending_candidates[idx0]["target_span"] = nt
            pending_candidates[idx0]["replacement_span"] = nr
            pending_candidates[idx0]["diff_ratio"] = nratio
        elif len(tighten_indices) > 1:
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(4, len(tighten_indices))
            ) as t_pool:
                t_futs = {
                    t_pool.submit(_tighten_candidate, pending_candidates[idx]): idx
                    for idx in tighten_indices
                }
                for t_fut in concurrent.futures.as_completed(t_futs):
                    idx = t_futs[t_fut]
                    nt, nr, nratio = t_fut.result()
                    pending_candidates[idx]["target_span"] = nt
                    pending_candidates[idx]["replacement_span"] = nr
                    pending_candidates[idx]["diff_ratio"] = nratio

        for item in pending_candidates:
            ev = item["ev"]  # type: ignore[assignment]
            p = item["p"]  # type: ignore[assignment]
            text = str(item["text"])
            target_span = str(item["target_span"])
            replacement_span = str(item["replacement_span"])
            diff_ratio = float(item["diff_ratio"])  # type: ignore[arg-type]

            # Anti-heading-only guardrail (allow our_paper if counterparty only changed the heading).
            allow_our_heading_fix = False
            if resolved_paper_type == "our_paper":
                baseline_txt = silent_baseline_by_idx.get(p.index, p.text_original.strip())
                _, base_body = split_inline_lead_in_and_body(baseline_txt)
                _, cur_body = split_inline_lead_in_and_body(text)
                if base_body and cur_body and base_body.strip() == cur_body.strip():
                    allow_our_heading_fix = True

            extra_heading_note = ""
            if (
                not allow_our_heading_fix
                and ev.disposition != ClauseDisposition.MISSING_REQUIRED_CLAUSE
                and _is_heading_only_edit(text, target_span, replacement_span)
            ):
                retry_prompt = (
                    "Your suggested edit only altered the inline heading/title and left the risky "
                    "operative body untouched. Redline the OPERATIVE BODY text of the clause so our "
                    "commercial/legal position is enforced in the clause body (and update the heading only "
                    "if needed for consistency). Provide an exact verbatim `target_span` from Original clause "
                    "and a clear `replacement_span`.\n\n"
                    f"Rule: {rule.title} - {rule.preferred_position[:250]}\n\n"
                    f"Original clause:\n{text}\n\n"
                    f"Rejected heading-only target_span:\n{target_span}\n\n"
                    f"Rejected replacement_span:\n{replacement_span}"
                )
                retried = complete_json_with_options(
                    llm_client,
                    "Redline operative clause body - replace a heading-only edit.",
                    retry_prompt,
                    _TightenDiffResponse,
                    reasoning_effort=_stage_effort(llm_client, "heading_retry"),
                )
                rt = retried.target_span.strip()
                rr = _clean_replacement_spacing(_clean_banned_chars(retried.replacement_span))
                if rt and rt in text and not _is_heading_only_edit(text, rt, rr):
                    target_span = rt
                    replacement_span = rr
                    diff_ratio = compute_word_diff_ratio(
                        text, _simulate_accepted_paragraph(text, rt, rr)
                    )
                elif ev.disposition == ClauseDisposition.WALK_AWAY_ESCALATION:
                    target_span = ""
                    replacement_span = ""
                    diff_ratio = 0.0
                    extra_heading_note = "Walk-away clause flagged for lawyer review (comment-only; manual operative body edit needed)."
                else:
                    continue

            if ev.precedent_refs:
                prec_labels = ev.precedent_refs
            else:
                prec_labels = []
                for pr in precedents[:2]:
                    base_lbl = f"{pr.deal_id} ({pr.clause_heading or rule.title})".strip()
                    url = precedent_source_url(pr.source_file)
                    prec_labels.append(f"{base_lbl} - {url}" if url else base_lbl)
            internal_comment = _format_internal_comment(ev, rule, precedents)
            if extra_heading_note:
                internal_comment = f"{internal_comment}\n• {extra_heading_note}".strip()
            external_comment = _clean_banned_chars(ev.external_rationale)

            if target_span and target_span in text:
                target_span, replacement_span = _fix_span_boundary_spacing(
                    text, target_span, replacement_span
                )
                diff_ratio = compute_word_diff_ratio(
                    text, _simulate_accepted_paragraph(text, target_span, replacement_span)
                )

            batch_edits.append(
                SurgicalEdit(
                    paragraph_index=p.index,
                    paragraph_hash=p.text_hash,
                    section=p.section_number,
                    clause_id=rule.clause_id,
                    disposition=ev.disposition,
                    target_span=target_span,
                    replacement_span=replacement_span,
                    diff_ratio=diff_ratio,
                    is_table_cell=p.is_table_cell,
                    table_group=_table_group_for_paragraph(p),
                    internal_comment=internal_comment,
                    external_comment=external_comment,
                    precedent_refs=prec_labels,
                    risk_level=ev.risk_level,
                    rationale=ev.rationale,
                )
            )

        return rule.clause_id, len(items), batch_edits, batch_fav

    candidate_edits: list[SurgicalEdit] = []
    untouched_favorable: list[UntouchedClauseNote] = []
    failed_batches: list[FailedBatchNote] = []
    completed_batches = 0
    fatal_abort = threading.Event()
    fatal_info: dict[str, str] = {}
    total_batches = len(batches)
    _report(
        24,
        f"Checking Playbook (0 of {total_batches} clause groups)…"
        if total_batches > 0
        else "Checking Playbook…",
    )

    def _emit_batch_success(
        done_num: int,
        cid: str,
        n_clauses: int,
        b_edits: list[SurgicalEdit],
        b_fav: list[UntouchedClauseNote],
    ) -> None:
        nonlocal completed_batches
        completed_batches += 1
        candidate_edits.extend(b_edits)
        if on_batch_edits is not None and b_edits:
            with suppress(Exception):
                on_batch_edits(list(b_edits))
        untouched_favorable.extend(b_fav)
        # Clause IDs and counts only (WC-34): batch clause text and
        # proposed edits are contract content and stay out of logs.
        logger.info(
            "review batch completed: [%d/%d] %s (%d clauses) -> %d edits, %d favorable",
            done_num,
            total_batches,
            cid,
            n_clauses,
            len(b_edits),
            len(b_fav),
            extra={
                "clause_id": cid,
                "event": "batch_completed",
                "batch_done": done_num,
                "batch_total": total_batches,
            },
        )

    if total_batches <= 1:
        for idx, b in enumerate(batches, start=1):
            cid = b[0].clause_id
            n_cl = len(b[2])
            try:
                cid, n_clauses, b_edits, b_fav = _evaluate_batch(b)
                _emit_batch_success(idx, cid, n_clauses, b_edits, b_fav)
            except Exception as exc:  # noqa: BLE001 - batch failure is recorded in failed_batches with a warning, not propagated
                if isinstance(exc, _BatchAbortedError):
                    code, msg, is_fatal = exc.code, exc.message, True
                else:
                    code, msg, is_fatal = _classify_batch_error(exc)
                    warnings.warn(f"Skipping batch {cid} due to error: {msg}")
                logger.warning(
                    "review batch skipped",
                    extra={
                        "clause_id": cid,
                        "event": "batch_failed",
                        "error_code": code,
                        "error_type": type(exc).__name__,
                    },
                )
                failed_batches.append(
                    FailedBatchNote(
                        clause_id=cid,
                        clause_count=n_cl,
                        error_code=code,
                        error_message=msg,
                    )
                )
                if is_fatal:
                    fatal_info = {"code": code, "message": msg}
                    fatal_abort.set()
            _report(
                24 + round(58 * idx / max(1, total_batches)),
                f"Checking Playbook ({idx} of {total_batches} clause groups)…",
            )
    else:
        # Wave-1 warm-up: warm 1 batch per distinct reasoning_effort tier in parallel so KV cache is warm across tiers.
        _lpt_rank = {"max": 5, "xhigh": 4, "high": 3, "medium": 2, "low": 1, "minimal": 0}
        warmup_indices: list[int] = []
        seen_tiers: set[str] = set()
        for b_idx, b in enumerate(batches):
            tier = _stage_effort(llm_client, "batch_eval", clause_id=b[0].clause_id) or ""
            if tier not in seen_tiers:
                seen_tiers.add(tier)
                warmup_indices.append(b_idx)
        warmup_set = set(warmup_indices)
        warmup_batches = [batches[i] for i in warmup_indices]
        wave2_batches = sorted(
            [b for i, b in enumerate(batches) if i not in warmup_set],
            key=lambda b: (
                _lpt_rank.get(
                    (
                        _stage_effort(llm_client, "batch_eval", clause_id=b[0].clause_id) or ""
                    ).lower(),
                    3,
                ),
                len(b[2]),
            ),
            reverse=True,
        )

        done = 0

        def _run_wave(
            wave: list[
                tuple[
                    PlaybookRule,
                    list[PrecedentRef],
                    list[tuple[ParagraphNode, str, dict[str, object]]],
                ]
            ],
        ) -> None:
            nonlocal done, fatal_info
            if not wave or fatal_abort.is_set():
                return
            if len(wave) == 1:
                b = wave[0]
                cid = b[0].clause_id
                n_cl = len(b[2])
                done += 1
                try:
                    cid, n_clauses, b_edits, b_fav = _evaluate_batch(b)
                    _emit_batch_success(done, cid, n_clauses, b_edits, b_fav)
                except Exception as exc:  # noqa: BLE001 - batch failure is recorded in failed_batches with a warning, not propagated
                    if isinstance(exc, _BatchAbortedError):
                        code, msg, is_fatal = exc.code, exc.message, True
                    else:
                        code, msg, is_fatal = _classify_batch_error(exc)
                        warnings.warn(f"Skipping batch {cid} due to error: {msg}")
                    logger.warning(
                        "review batch skipped",
                        extra={
                            "clause_id": cid,
                            "event": "batch_failed",
                            "error_code": code,
                            "error_type": type(exc).__name__,
                        },
                    )
                    failed_batches.append(
                        FailedBatchNote(
                            clause_id=cid,
                            clause_count=n_cl,
                            error_code=code,
                            error_message=msg,
                        )
                    )
                    if is_fatal:
                        fatal_info = {"code": code, "message": msg}
                        fatal_abort.set()
                _report(
                    24 + round(58 * done / max(1, total_batches)),
                    f"Checking Playbook ({done} of {total_batches} clause groups)…",
                )
                return

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(wave))) as pool:
                future_map = {
                    pool.submit(_evaluate_batch, b): (b[0].clause_id, len(b[2])) for b in wave
                }
                for fut in concurrent.futures.as_completed(future_map):
                    done += 1
                    cid, n_cl = future_map[fut]
                    try:
                        cid, n_clauses, b_edits, b_fav = fut.result()
                        _emit_batch_success(done, cid, n_clauses, b_edits, b_fav)
                    except (Exception, concurrent.futures.CancelledError) as exc:  # noqa: BLE001 - batch failure is recorded in failed_batches with a warning, not propagated
                        if isinstance(exc, concurrent.futures.CancelledError):
                            code = fatal_info.get("code", "aborted")
                            msg = fatal_info.get("message", "Aborted after fatal provider error")
                        elif isinstance(exc, _BatchAbortedError):
                            code, msg = exc.code, exc.message
                        else:
                            code, msg, is_fatal = _classify_batch_error(exc)
                            warnings.warn(f"Skipping batch {cid} due to error: {msg}")
                            if is_fatal and not fatal_abort.is_set():
                                fatal_info = {"code": code, "message": msg}
                                fatal_abort.set()
                                for pending_fut in future_map:
                                    pending_fut.cancel()
                        logger.warning(
                            "review batch skipped",
                            extra={
                                "clause_id": cid,
                                "event": "batch_failed",
                                "error_code": code,
                                "error_type": type(exc).__name__,
                            },
                        )
                        failed_batches.append(
                            FailedBatchNote(
                                clause_id=cid,
                                clause_count=n_cl,
                                error_code=code,
                                error_message=msg,
                            )
                        )
                    _report(
                        24 + round(58 * done / max(1, total_batches)),
                        f"Checking Playbook ({done} of {total_batches} clause groups)…",
                    )

        _run_wave(warmup_batches)
        _run_wave(wave2_batches)

    if total_batches > 0 and completed_batches == 0:
        first_err = failed_batches[0].error_message if failed_batches else "Unknown provider error"
        raise RuntimeError(
            f"Contract review failed: 0 of {total_batches} clause groups completed. {first_err}"
        )

    review_status: Literal["completed", "incomplete"] = (
        "incomplete" if failed_batches else "completed"
    )

    candidate_edits.sort(key=lambda e: e.paragraph_index)
    untouched_favorable.sort(key=lambda u: u.paragraph_index)

    # Reconcile multi-rule hits on identical paragraphs & drop edited items from untouched_favorable.
    if candidate_edits:
        candidate_edits = _reconcile_multi_rule_edits(
            candidate_edits, untouched_favorable, doc, llm_client
        )

    para_texts = {
        p.index: (p.text_accepted.strip() or p.text_original.strip()) for p in doc.paragraphs
    }

    # Gate 5 QA: Verify all accepted redlines read clearly, logically, and coherently.
    if readability_qa and candidate_edits:
        _report(82, "Checking Accept-All readability…")
        polished = _review_accepted_readability(
            candidate_edits,
            para_texts,
            llm_client,
            party_map=graph.party_map,
            doc=doc,
            on_chunk_done=lambda d, tot: _report(
                82 + round(8 * d / max(1, tot)),
                "Checking Accept-All readability…",
            ),
        )
        if polished:
            logger.info(
                "readability QA polished %d edit(s) for Accept-All clarity",
                polished,
                extra={"event": "readability_qa", "polished": polished},
            )
        if len(candidate_edits) >= 2:
            _report(91, "Checking cross-section consistency…")
            resolved = _resolve_cross_section_contradictions(
                candidate_edits,
                para_texts,
                doc,
                llm_client,
                party_map=graph.party_map,
                graph=graph,
                untouched_favorable=untouched_favorable,
                grouped_paragraphs=grouped_paragraphs,
            )
            if resolved:
                logger.info(
                    "cross-section QA resolved %d contradiction(s)",
                    resolved,
                    extra={"event": "cross_section_qa", "resolved": resolved},
                )
        if (
            full_document_audit
            and resolved_paper_type == "customer_paper"
            and len(doc.paragraphs) >= 6
        ):
            _report(92, "Running Partner pre-send audit…")
            try:
                partner_fixes = _full_document_partner_audit(
                    candidate_edits,
                    para_texts,
                    doc,
                    playbook,
                    llm_client,
                    party_map=graph.party_map,
                    untouched_favorable=untouched_favorable,
                    company_profile=active_profile,
                )
                if partner_fixes:
                    logger.info(
                        "partner audit caught %d missed issue(s) across full document",
                        partner_fixes,
                        extra={"event": "partner_audit", "partner_fixes": partner_fixes},
                    )
            except Exception as exc:  # noqa: BLE001 - partner audit skipped with a warning; pre-audit edits are kept
                logger.warning(
                    "partner pre-send audit skipped",
                    extra={"event": "partner_audit_skipped", "error_type": type(exc).__name__},
                )
                warnings.warn(f"Partner pre-send audit skipped due to error: {exc}")
    doc_notice_email = _extract_our_notice_email_from_doc(doc, graph.party_map)
    _substitute_company_placeholders(
        candidate_edits,
        active_profile,
        para_texts,
        doc=doc,
        party_map=graph.party_map,
    )
    _enforce_party_labels(candidate_edits, para_texts, graph.party_map)
    _polish_edit_boundaries_and_hygiene(candidate_edits, para_texts, doc)
    _calibrate_edit_risk_levels(candidate_edits, doc)
    allowed_emails_set = {
        em
        for em in (
            active_profile.legal_notice_email.strip() if active_profile is not None else "",
            doc_notice_email,
        )
        if em
    }
    _flag_foreign_emails(candidate_edits, doc, allowed_emails=allowed_emails_set or None)
    _flag_bracket_placeholders(candidate_edits)
    remaining_invariants = _verify_numeric_and_logical_invariants(candidate_edits, para_texts, doc)
    invariant_violation_notes = [
        InvariantViolationNote(
            kind=str(inv.get("kind", "")),
            paragraph_indices=[int(i) for i in cast(list[int], inv.get("paragraph_indices") or [])],
            detail=str(inv.get("detail", "")),
        )
        for inv in remaining_invariants
    ]
    if remaining_invariants:
        edits_by_para: dict[int, list[SurgicalEdit]] = {}
        for ed in candidate_edits:
            edits_by_para.setdefault(ed.paragraph_index, []).append(ed)
        for inv in remaining_invariants:
            detail_msg = str(inv.get("detail", ""))
            warn_line = f"• Warning: {detail_msg}"
            for pidx in cast(list[int], inv.get("paragraph_indices") or []):
                for ed in edits_by_para.get(pidx, []):
                    if warn_line not in ed.internal_comment:
                        ed.internal_comment = (
                            f"{ed.internal_comment}\n{warn_line}".strip()
                            if ed.internal_comment
                            else warn_line
                        )
    _report(93, "Verifying section references…")

    # Global consistency check across proposed edits.
    consistency_warnings = _global_consistency_warnings(candidate_edits, graph)
    for edit in candidate_edits:
        if edit.paragraph_index in consistency_warnings:
            edit.internal_comment += f"\n• Warning: {consistency_warnings[edit.paragraph_index]}"

    usage_after = get_primary_usage() if callable(get_primary_usage) else None
    run_usage = usage_delta(usage_before, usage_after)
    if separate_triage and callable(get_triage_usage):
        triage_after = get_triage_usage()
        triage_delta = usage_delta(triage_usage_before, triage_after)
        run_usage = merge_usage(run_usage, triage_delta)

    _report(95, "Writing Word Track Changes & comments…")
    manifest = apply_surgical_redlines(
        docx_path,
        output_docx,
        candidate_edits,
        author=author,
        playbook_version=playbook.version,
        deal_value=deal_value,
        our_role=role,
        paper_type=resolved_paper_type,
        matched_template=matched_tpl.name if matched_tpl else "",
        template_similarity=tpl_sim,
        triage_matched_count=triage_matched_count,
        usage=run_usage,
        untouched_favorable=untouched_favorable,
        review_status=review_status,
        total_batches=total_batches,
        completed_batches=completed_batches,
        failed_batches=failed_batches,
        invariant_violations=invariant_violation_notes,
    )
    logger.info(
        "review completed",
        extra={
            "run_id": manifest.run_id,
            "event": "review_completed",
            "status": review_status,
            "edit_count": len(candidate_edits),
            "failed_batches": len(failed_batches),
            "invariant_violations": len(invariant_violation_notes),
        },
    )
    _report(97, "Saving review results…")
    if db is not None:
        db.save_manifest(manifest)
    return manifest
