"""Cross-section contradiction resolution and full-document partner audit gates."""

from __future__ import annotations

import json
import re
import warnings
from typing import cast

from rulebook.corpus.trajectory import (
    split_inline_lead_in_and_body,
)
from rulebook.llm.client import (
    LLMClient,
    complete_json_with_options,
)
from rulebook.models import (
    ClauseDisposition,
    CompanyProfile,
    ContractGraph,
    DocumentTree,
    ParagraphNode,
    PartyRoleMap,
    Playbook,
    PlaybookRule,
    SurgicalEdit,
    UntouchedClauseNote,
)
from rulebook.ooxml.redliner import (
    _find_span_offsets,
    compute_word_diff_ratio,
    normalize_span_boundaries,
)
from rulebook.review.redline_company import (
    _adjacent_table_excerpt,
    _compact_company_profile,
    _is_heading_only_edit,
)
from rulebook.review.redline_invariants import (
    _collect_unedited_related_clauses,
    _verify_numeric_and_logical_invariants,
)
from rulebook.review.redline_readability import _overlaps_sibling_edit, _resolve_qa_revision_spans
from rulebook.review.redline_schemas import _CrossSectionAuditResponse
from rulebook.review.redline_text import (
    _clean_banned_chars,
    _clean_replacement_spacing,
    _simulate_accepted_paragraph,
    _stage_effort,
    _table_group_for_paragraph,
)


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
