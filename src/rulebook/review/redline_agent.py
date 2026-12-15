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

from rulebook.corpus.templates import (
    detect_silent_template_edits,
    match_document_to_templates,
)
from rulebook.corpus.trajectory import (
    split_inline_lead_in_and_body,
)
from rulebook.llm.client import (
    LLMClient,
    complete_json_with_options,
    merge_usage,
    usage_delta,
)
from rulebook.models import (
    ClauseDisposition,
    CommentNode,
    CompanyProfile,
    ContractGraph,
    DocumentTree,
    DroppedEditNote,
    FailedBatchNote,
    InvariantViolationNote,
    LLMUsage,
    ParagraphNode,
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
    apply_surgical_redlines,
    compute_word_diff_ratio,
)
from rulebook.playbook.store import RulebookDB
from rulebook.review.graph import build_contract_graph

# WC-42 split: the gate helpers live in the redline_* modules beside this
# facade. review_document stays here, and every name that used to live in
# this module is re-exported so existing imports keep working unchanged.
from rulebook.review.redline_company import (
    _COMPANY_NAME_PLACEHOLDER_RE as _COMPANY_NAME_PLACEHOLDER_RE,
)
from rulebook.review.redline_company import _EMAIL_PLACEHOLDER_RE as _EMAIL_PLACEHOLDER_RE
from rulebook.review.redline_company import (
    _adjacent_table_cells,
    _classify_batch_error,
    _compact_company_profile,
    _enforce_party_labels,
    _extract_our_notice_email_from_doc,
    _flag_bracket_placeholders,
    _flag_foreign_emails,
    _is_heading_only_edit,
    _substitute_company_placeholders,
)
from rulebook.review.redline_constants import _LIST_LABEL_RE as _LIST_LABEL_RE
from rulebook.review.redline_constants import (
    _STANDARD_DRAFTING_BRACKETS as _STANDARD_DRAFTING_BRACKETS,
)
from rulebook.review.redline_constants import BRACKET_PLACEHOLDER_RE as BRACKET_PLACEHOLDER_RE
from rulebook.review.redline_constants import EMAIL_RE as EMAIL_RE
from rulebook.review.redline_constants import (
    HIGH_RISK_CONTRADICTION_RE as HIGH_RISK_CONTRADICTION_RE,
)
from rulebook.review.redline_constants import SECTION_REF_CHECK_RE as SECTION_REF_CHECK_RE
from rulebook.review.redline_constants import TOC_LINE_RE
from rulebook.review.redline_cross_section import (
    _apply_disjoint_edits_to_text as _apply_disjoint_edits_to_text,
)
from rulebook.review.redline_cross_section import (
    _build_full_accepted_document_lines as _build_full_accepted_document_lines,
)
from rulebook.review.redline_cross_section import (
    _full_document_partner_audit,
    _resolve_cross_section_contradictions,
)
from rulebook.review.redline_invariants import (
    _attach_split_continuations,
    _verify_numeric_and_logical_invariants,
)
from rulebook.review.redline_invariants import (
    _collect_unedited_related_clauses as _collect_unedited_related_clauses,
)
from rulebook.review.redline_invariants import _is_mid_sentence_split as _is_mid_sentence_split
from rulebook.review.redline_invariants import _section_major_prefix as _section_major_prefix
from rulebook.review.redline_matching import _format_plain_precedents as _format_plain_precedents
from rulebook.review.redline_matching import _match_rule_for_paragraph as _match_rule_for_paragraph
from rulebook.review.redline_matching import _match_rules_for_paragraph, precedent_source_url
from rulebook.review.redline_readability import _overlaps_sibling_edit as _overlaps_sibling_edit
from rulebook.review.redline_readability import (
    _reconcile_multi_rule_edits,
    _review_accepted_readability,
)
from rulebook.review.redline_readability import (
    _resolve_qa_revision_spans as _resolve_qa_revision_spans,
)
from rulebook.review.redline_schemas import (
    _BatchClauseEval,
    _BatchEvalResponse,
    _TightenDiffResponse,
)
from rulebook.review.redline_schemas import _CrossSectionAuditResponse as _CrossSectionAuditResponse
from rulebook.review.redline_schemas import _CrossSectionNewEdit as _CrossSectionNewEdit
from rulebook.review.redline_schemas import _ReadabilityQAResponse as _ReadabilityQAResponse
from rulebook.review.redline_schemas import _ReadabilityRevision as _ReadabilityRevision
from rulebook.review.redline_schemas import _ReconcileEditResponse as _ReconcileEditResponse
from rulebook.review.redline_schemas import _TriageAssignment as _TriageAssignment
from rulebook.review.redline_schemas import _TriageBatchResponse as _TriageBatchResponse
from rulebook.review.redline_text import _EXHIBIT_LABEL_RE as _EXHIBIT_LABEL_RE
from rulebook.review.redline_text import _MID_SENTENCE_CAP_PREFIXES as _MID_SENTENCE_CAP_PREFIXES
from rulebook.review.redline_text import (
    _BatchAbortedError,
    _calibrate_edit_risk_levels,
    _clean_banned_chars,
    _clean_replacement_spacing,
    _fix_span_boundary_spacing,
    _format_internal_comment,
    _global_consistency_warnings,
    _polish_edit_boundaries_and_hygiene,
    _simulate_accepted_paragraph,
    _stage_effort,
    _table_group_for_paragraph,
)
from rulebook.review.redline_triage import (
    _compact_clause_item,
    _counterparty_markup_for_paragraph,
    _general_saas_risk_rule,
    _semantic_route_document,
    _triage_unmatched_paragraphs,
)

logger = logging.getLogger(__name__)

# WC-52: deterministic violation kinds that block mode drops edits for.
# Split-boundary orphans, suspension mismatches, and assignment
# contradictions stay warn-and-surface in both modes (their precision
# on converted real-world documents is not yet at blocking grade).
_BLOCKING_INVARIANT_KINDS = frozenset(
    {"inverted_super_cap", "protected_exception_capped", "protected_exception_removed"}
)

_RISK_WEIGHT = {"critical": 4, "high": 3, "medium": 2, "low": 1}


def _enforce_edit_budget(
    candidate_edits: list[SurgicalEdit],
    word_count: int,
    cap_per_10k_words: int,
) -> tuple[list[SurgicalEdit], list[DroppedEditNote]]:
    """Large-document markup budget (expanded-run over-editing fix).

    Documents of at least 20,000 words keep at most
    ``cap_per_10k_words`` edits per 10k words, highest-risk first
    (critical walkaways first, then smaller diffs). Deferred edits are
    recorded as dropped_edits with kind ``deferred_over_edit_budget``
    instead of being silently lost. A cap of 0 disables the budget.
    """
    if cap_per_10k_words <= 0 or word_count < 20_000:
        return candidate_edits, []
    budget = -(-word_count * cap_per_10k_words // 10_000)  # ceil
    if len(candidate_edits) <= budget:
        return candidate_edits, []

    def _rank(i_ed: tuple[int, SurgicalEdit]) -> tuple[int, float, int]:
        idx, ed = i_ed
        return (-_RISK_WEIGHT.get(ed.risk_level, 2), ed.diff_ratio, idx)

    ranked = sorted(enumerate(candidate_edits), key=_rank)
    keep_idx = {idx for idx, _ in ranked[:budget]}
    kept = [ed for i, ed in enumerate(candidate_edits) if i in keep_idx]
    dropped = [
        DroppedEditNote(
            paragraph_index=ed.paragraph_index,
            clause_id=ed.clause_id,
            section=ed.section,
            kind="deferred_over_edit_budget",
            detail=(
                f"Deferred by large-document edit budget ({cap_per_10k_words} edits per "
                f"10k words on a {word_count:,}-word document); highest-risk edits were "
                "kept for this markup round."
            ),
            target_span=ed.target_span,
            replacement_span=ed.replacement_span,
            rationale=ed.rationale,
        )
        for i, ed in enumerate(candidate_edits)
        if i not in keep_idx
    ]
    return kept, dropped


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
    invariant_policy: Literal["warn", "block"] = "warn",
    max_edits_per_10k_words: int = 50,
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
    # Large-document edit budget first (over-editing triage), then the
    # WC-52 invariant policy: in block mode, edits participating in a
    # blocking violation are dropped to a fixpoint and recorded, never
    # silently shipped. Deferred/dropped edits are width-first by risk.
    _word_count = sum(len(t.split()) for t in para_texts.values())
    candidate_edits, dropped_edits = _enforce_edit_budget(
        candidate_edits, _word_count, max_edits_per_10k_words
    )
    remaining_invariants = _verify_numeric_and_logical_invariants(candidate_edits, para_texts, doc)
    if invariant_policy == "block":
        for _ in range(5):
            blocking = [
                inv
                for inv in remaining_invariants
                if str(inv.get("kind", "")) in _BLOCKING_INVARIANT_KINDS
            ]
            if not blocking:
                break
            kind_by_para: dict[int, str] = {}
            detail_by_para: dict[int, str] = {}
            for inv in blocking:
                for pidx in cast(list[int], inv.get("paragraph_indices") or []):
                    kind_by_para.setdefault(int(pidx), str(inv.get("kind", "")))
                    detail_by_para.setdefault(int(pidx), str(inv.get("detail", "")))
            participating = [ed for ed in candidate_edits if ed.paragraph_index in kind_by_para]
            if not participating:
                break
            dropped_edits.extend(
                DroppedEditNote(
                    paragraph_index=ed.paragraph_index,
                    clause_id=ed.clause_id,
                    section=ed.section,
                    kind=kind_by_para.get(ed.paragraph_index, ""),
                    detail=detail_by_para.get(ed.paragraph_index, ""),
                    target_span=ed.target_span,
                    replacement_span=ed.replacement_span,
                    rationale=ed.rationale,
                )
                for ed in participating
            )
            candidate_edits = [
                ed for ed in candidate_edits if ed.paragraph_index not in kind_by_para
            ]
            remaining_invariants = _verify_numeric_and_logical_invariants(
                candidate_edits, para_texts, doc
            )
        if dropped_edits:
            logger.info(
                "invariant policy block dropped %d edit(s)",
                len(dropped_edits),
                extra={"event": "invariant_block", "dropped": len(dropped_edits)},
            )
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
        dropped_edits=dropped_edits,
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
