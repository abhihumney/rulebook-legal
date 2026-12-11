"""Multi-rule reconciliation and accepted-readability QA gates."""

from __future__ import annotations

import concurrent.futures
import json
import warnings
from collections.abc import Callable

from rulebook.llm.client import (
    LLMClient,
    complete_json_with_options,
)
from rulebook.models import (
    ClauseDisposition,
    DocumentTree,
    PartyRoleMap,
    SurgicalEdit,
    UntouchedClauseNote,
)
from rulebook.ooxml.redliner import (
    _find_span_offsets,
    compute_word_diff_ratio,
    normalize_span_boundaries,
)
from rulebook.review.redline_company import _is_heading_only_edit
from rulebook.review.redline_invariants import _is_mid_sentence_split
from rulebook.review.redline_schemas import (
    _ReadabilityQAResponse,
    _ReadabilityRevision,
    _ReconcileEditResponse,
)
from rulebook.review.redline_text import (
    _clean_banned_chars,
    _clean_replacement_spacing,
    _fix_span_boundary_spacing,
    _simulate_accepted_paragraph,
    _stage_effort,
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
