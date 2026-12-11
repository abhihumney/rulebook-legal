"""Replacement-text hygiene, risk calibration, and comment formatting gates."""

from __future__ import annotations

import re

from rulebook.llm.client import (
    LLMClient,
    resolve_stage_reasoning_effort,
)
from rulebook.models import (
    ClauseDisposition,
    ContractGraph,
    DocumentTree,
    ParagraphNode,
    PlaybookRule,
    PrecedentRef,
    SurgicalEdit,
)
from rulebook.ooxml.redliner import (
    _find_span_offsets,
    compute_word_diff_ratio,
    normalize_span_boundaries,
)
from rulebook.review.redline_constants import SECTION_REF_CHECK_RE
from rulebook.review.redline_matching import (
    _format_plain_precedents,
    precedent_source_url,
)
from rulebook.review.redline_schemas import _BatchClauseEval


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
