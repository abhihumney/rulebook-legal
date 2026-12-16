"""Numeric and logical invariant verification for redline edits."""

from __future__ import annotations

import re

from rulebook.models import (
    ClauseDisposition,
    ContractGraph,
    DocumentTree,
    ParagraphNode,
    PlaybookRule,
    SurgicalEdit,
    UntouchedClauseNote,
)
from rulebook.review.redline_constants import (
    _LIST_LABEL_RE,
    _PAGE_FURNITURE_RE,
    CONFIRMATION_BRACKET_RE,
    HIGH_RISK_CONTRADICTION_RE,
    REDACTED_SPAN_RE,
    TOC_LINE_RE,
)
from rulebook.review.redline_text import _simulate_accepted_paragraph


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
    if _PAGE_FURNITURE_RE.match(prev_t) or _PAGE_FURNITURE_RE.match(next_t):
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
                    if m.group(1) is not None and m.group(2) is None:
                        trailing = sent[m.end() : m.end() + 35]
                        if re.match(
                            r"^(?:'|\u2019|s)?\s*(?:prior\s+|advance\s+|written\s+)*notice\b",
                            trailing,
                            re.IGNORECASE,
                        ):
                            continue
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
        if len(_ft) >= 20:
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

    # 5. Protected-exception capping/removal check (expanded-run finding,
    # 2026-12-12): generations repeatedly brought fraud, willful or
    # intentional misconduct, gross negligence, intentional breach, and
    # death/personal-injury carve-outs under a super-cap, deleted them
    # (including "[Reserved.]" replacements), or flipped "will not apply"
    # to "will apply". Those categories must stay outside negotiated caps.
    _protected_terms: list[tuple[str, re.Pattern[str]]] = [
        (
            "death/personal injury",
            re.compile(r"\b(?:death|personal injury|bodily injury)\b", re.IGNORECASE),
        ),
        ("fraud", re.compile(r"\bfraud\b", re.IGNORECASE)),
        (
            "willful/intentional misconduct",
            re.compile(r"\b(?:willful|wilful|intentional) misconduct\b", re.IGNORECASE),
        ),
        ("intentional breach", re.compile(r"\bintentional breach\b", re.IGNORECASE)),
        ("gross negligence", re.compile(r"\bgross negligence\b", re.IGNORECASE)),
    ]
    _cap_language_re = re.compile(
        r"shall not exceed|will not exceed|not exceed|capped at|super[- ]cap|"
        r"aggregate liability[^.]{0,80}(?:cap|limit|shall not exceed)|"
        r"subject to[^.]{0,60}(?:cap|limitation|super[- ]cap)",
        re.IGNORECASE,
    )

    def _window_has_cap(text: str, term_pat: re.Pattern[str]) -> bool:
        return any(
            _cap_language_re.search(text[m.end() : m.end() + 260]) for m in term_pat.finditer(text)
        )

    _protected_seen: set[tuple[str, int]] = set()
    for p_idx in edit_by_idx:
        orig_t = para_texts.get(p_idx, "")
        acc_t = accepted_by_idx.get(p_idx, "")
        if not orig_t or orig_t == acc_t:
            continue
        for label, term_pat in _protected_terms:
            if not term_pat.search(orig_t):
                continue
            if not term_pat.search(acc_t):
                if ("protected_exception_removed", p_idx) in _protected_seen:
                    continue
                _protected_seen.add(("protected_exception_removed", p_idx))
                violations.append(
                    {
                        "kind": "protected_exception_removed",
                        "paragraph_indices": [p_idx],
                        "detail": (
                            f"Edit removes protected liability exception '{label}' from p={p_idx}; "
                            "fraud, willful/intentional misconduct, gross negligence, intentional "
                            "breach, and death/personal-injury carve-outs must not be deleted."
                        ),
                    }
                )
                continue
            negation_flip = bool(
                re.search(r"(?:will|shall) not apply[^.]{0,120}", orig_t, re.IGNORECASE)
                and not re.search(r"(?:will|shall) not apply", acc_t, re.IGNORECASE)
                and re.search(r"(?:will|shall) apply(?!\s+not)", acc_t, re.IGNORECASE)
            )
            newly_capped = _window_has_cap(acc_t, term_pat) and not _window_has_cap(
                orig_t, term_pat
            )
            if newly_capped or negation_flip:
                if ("protected_exception_capped", p_idx) in _protected_seen:
                    continue
                _protected_seen.add(("protected_exception_capped", p_idx))
                violations.append(
                    {
                        "kind": "protected_exception_capped",
                        "paragraph_indices": [p_idx],
                        "detail": (
                            f"Edit newly caps or applies liability limitations to protected "
                            f"exception '{label}' in p={p_idx}; these carve-outs must remain "
                            "outside negotiated caps."
                        ),
                    }
                )

    # 6. Prepaid-fee refund stripped on termination for vendor uncured
    # material breach (expanded-run finding, 2026-12-12).
    _breach_term_re = re.compile(
        r"\b(?:uncured\s+)?(?:material\s+)?breach\b|\bfor\s+cause\b|"
        r"\b(?:vendor|provider|supplier)(?:'s)?\s+default\b",
        re.IGNORECASE,
    )
    _refund_word_re = re.compile(
        r"\b(?:pro[- ]?rata\s+)?refund(?:s|ed|able)?\b|\breimburse(?:ment)?\s+of\s+prepaid\b",
        re.IGNORECASE,
    )
    _non_refundable_re = re.compile(
        r"\bnon[- ]?refundable\b|\bno\s+refunds?\b|"
        r"\bnot\s+(?:be\s+)?entitled\s+to\s+(?:any\s+)?refund\b|\bwithout\s+(?:any\s+)?refund\b",
        re.IGNORECASE,
    )
    _breach_carveout_re = re.compile(
        r"\b(?:except|other\s+than|unless|excluding|save\s+for)\b[^.]{0,140}\b(?:breach|cause|default)\b|"
        r"\b(?:pro[- ]?rata\s+)?refund(?:s|ed|able)?[^.]{0,120}\b(?:uncured\s+)?(?:material\s+)?breach\b",
        re.IGNORECASE,
    )
    _convenience_re = re.compile(r"\bfor\s+convenience\b", re.IGNORECASE)

    def _has_positive_refund(text: str) -> bool:
        cleaned = _non_refundable_re.sub(" ", text)
        return bool(_refund_word_re.search(cleaned))

    for p_idx in edit_by_idx:
        orig_t = para_texts.get(p_idx, "")
        acc_t = accepted_by_idx.get(p_idx, "")
        if not orig_t or orig_t == acc_t:
            continue
        orig_has_breach = bool(_breach_term_re.search(orig_t))
        acc_has_breach = bool(_breach_term_re.search(acc_t))
        orig_has_refund = _has_positive_refund(orig_t)
        acc_has_refund = _has_positive_refund(acc_t)
        orig_non_ref = bool(_non_refundable_re.search(orig_t))
        acc_non_ref = bool(_non_refundable_re.search(acc_t))
        acc_carves_out_breach = bool(_breach_carveout_re.search(acc_t))

        case_6a = (
            orig_has_breach
            and orig_has_refund
            and not orig_non_ref
            and not acc_carves_out_breach
            and (acc_non_ref or not acc_has_refund)
        )
        unsafe_non_ref_sentence = any(
            _non_refundable_re.search(sent)
            and (_breach_term_re.search(sent) or not _convenience_re.search(sent))
            for sent in re.split(r"(?<=[.;])\s+", acc_t)
        )
        case_6b = (
            acc_has_breach
            and acc_non_ref
            and not orig_non_ref
            and not acc_carves_out_breach
            and unsafe_non_ref_sentence
        )
        if case_6a or case_6b:
            violations.append(
                {
                    "kind": "breach_refund_stripped",
                    "paragraph_indices": [p_idx],
                    "detail": (
                        f"Edit strips or blocks prepaid-fee refund rights on termination for uncured "
                        f"material breach in p={p_idx}; preserve a pro-rata refund carve-out for "
                        "vendor uncured material breach."
                    ),
                }
            )

    # 7. Redacted or blank span replaced with invented concrete figures
    # instead of preserving the redaction marker or using a bracketed
    # confirmation placeholder (expanded-run finding, 2026-12-12; tightened
    # to ignore structural deletions such as striking termination for
    # convenience that invent no concrete figures).
    _concrete_figure_re = re.compile(
        r"\$\s*[\d,]+(?:\.\d+)?(?:\s*(?:million|billion|[MK])\b)?"
        r"|\b\d+(?:\.\d+)?\s*(?:%|percent\b|x\b)"
        r"|\b(?:\d+(?:\.\d+)?|(?:one|two|three|four|five|six|seven|eight|nine|ten|"
        r"twelve|fifteen|twenty|thirty|forty[- ]?five|sixty|ninety|hundred|thousand|million)"
        r"(?:\s*\(\d+\))?)\s*"
        r"(?:business\s+|calendar\s+|consecutive\s+)?"
        r"(?:days?|weeks?|months?|years?|hours?|minutes?|dollars?|times)\b",
        re.IGNORECASE,
    )
    _t4c_target_re = re.compile(
        r"\b(?:for\s+(?:its\s+)?convenience|without\s+cause)\b",
        re.IGNORECASE,
    )
    _breach_cure_repl_re = re.compile(r"\bmaterial\s+breach\b", re.IGNORECASE)
    _money_or_pct_re = re.compile(
        r"\$\s*\d|\b\d+(?:\.\d+)?\s*(?:%|percent\b|x\b)",
        re.IGNORECASE,
    )

    for p_idx, ed in edit_by_idx.items():
        orig_markers = len(REDACTED_SPAN_RE.findall(ed.target_span))
        if orig_markers == 0:
            continue
        kept_markers = len(REDACTED_SPAN_RE.findall(ed.replacement_span))
        confirm_brackets = len(CONFIRMATION_BRACKET_RE.findall(ed.replacement_span))
        if kept_markers + confirm_brackets >= orig_markers:
            continue
        target_figs = {
            " ".join(m.group(0).lower().split())
            for m in _concrete_figure_re.finditer(ed.target_span)
        }
        repl_figs = {
            " ".join(m.group(0).lower().split())
            for m in _concrete_figure_re.finditer(ed.replacement_span)
        }
        new_figs = repl_figs - target_figs
        if not new_figs:
            continue
        if (
            _t4c_target_re.search(ed.target_span)
            and _breach_cure_repl_re.search(ed.replacement_span)
            and not _money_or_pct_re.search(ed.replacement_span)
        ):
            continue
        violations.append(
            {
                "kind": "redacted_span_replaced",
                "paragraph_indices": [p_idx],
                "detail": (
                    f"Edit replaces a redacted or blank span in p={p_idx} with invented "
                    "concrete figures without preserving the redaction marker or a bracketed "
                    "confirmation placeholder (such as [to be confirmed])."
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
