"""Flexible 0 / 1 / 3–5 / 10+ agreement ingestion and merge for customer onboarding."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from rulebook.corpus.scanner import _classify_file, parse_date_from_filename
from rulebook.corpus.templates import (
    build_template_profile,
    enrich_playbook_with_template,
    seed_playbook_from_template,
)
from rulebook.corpus.trajectory import (
    auto_detect_internal_authors,
    classify_clause_topic,
    extract_trajectories,
    merge_playbooks,
    mine_playbook,
)
from rulebook.llm.client import LLMClient
from rulebook.models import (
    CompanyProfile,
    DealFile,
    DealFileRole,
    DealTriplet,
    DocumentTree,
    OnboardingDocument,
    Playbook,
    PrecedentRef,
    SurgicalExemplar,
)
from rulebook.ooxml.parser import parse_document
from rulebook.ooxml.redliner import compute_word_diff_ratio
from rulebook.playbook.store import RulebookDB

_TEMPLATE_HINT_RE = re.compile(
    r"\b(?:template|standard|form|our[_\s\-]*msa|blank)\b", re.IGNORECASE
)
_DEAL_VALUE_RE = re.compile(
    r"(?:^|[\s_\-(\[])(?:\$|usd[\s_\-]*|acv[\s_\-]*)(\d+(?:,\d{3})*(?:\.\d+)?)\s*([km])?(?=$|[\s_\-)\].])",
    re.IGNORECASE,
)
_DEAL_DATE_RE = re.compile(
    r"(?<!\d)(?:20\d{2}[.\-_]\d{1,2}[.\-_]\d{1,2}|\d{1,2}[.\-_](?:[A-Za-z]{3,9}|\d{1,2})[.\-_](?:20\d{2}|\d{2}))(?!\d)"
)
_VERSION_TOKEN_RE = re.compile(
    r"(?:^|(?<=[\s_\-]))(?:v\d+|r\d+|draft|final|clean|executed|signed|redline(?:d)?|edits?|markup|comments?|vendor|customer|internal|msa|saas|agreement)(?=$|[\s_\-])",
    re.IGNORECASE,
)


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def determine_onboarding_tier(
    doc_count: int,
) -> Literal["profile_only", "single_doc", "recommended_deals", "corpus"]:
    """Map uploaded historical document count to onboarding capability tier."""
    if doc_count <= 0:
        return "profile_only"
    if doc_count == 1:
        return "single_doc"
    if doc_count <= 5:
        return "recommended_deals"
    return "corpus"


def guess_doc_kind(filename: str) -> Literal["template", "deal"]:
    """Infer whether an uploaded agreement is a company template or a deal agreement."""
    return "template" if _TEMPLATE_HINT_RE.search(filename or "") else "deal"


def normalize_deal_stem(filename: str) -> str:
    """Normalize a contract filename so multi-version files for one deal pair cleanly."""
    stem = Path(filename).stem
    stem = _DEAL_DATE_RE.sub(" ", stem)
    stem = _DEAL_VALUE_RE.sub(" ", stem)
    stem = _VERSION_TOKEN_RE.sub(" ", stem)
    cleaned = re.sub(r"[^A-Za-z0-9]+", " ", stem).strip()
    return cleaned.title() if cleaned else Path(filename).stem


def _build_deal_triplets_from_parsed(
    deal_entries: list[tuple[Path, str, str, DocumentTree, int]],
    *,
    our_role: Literal["vendor", "customer"],
) -> list[DealTriplet]:
    """Group parsed deal files by normalized deal stem into DealTriplets (newest first)."""
    grouped: dict[str, list[tuple[DealFile, int]]] = {}
    for file_path, orig_name, deal_name, doc_tree, upload_order in deal_entries:
        ext = file_path.suffix.lower()
        paper_type: Literal["customer_paper", "our_paper", "template", "unknown"] = (
            "our_paper" if our_role == "vendor" and "our" in orig_name.lower() else "customer_paper"
        )
        role = _classify_file(
            orig_name,
            ext,
            paper_type,
            len(doc_tree.tracked_changes),
            len(doc_tree.comments),
        )
        parsed_date = parse_date_from_filename(orig_name)
        df = DealFile(
            path=str(file_path),
            filename=orig_name,
            ext=ext,
            role=role,
            parsed_date=parsed_date,
            paper_type=paper_type,
            tracked_change_count=len(doc_tree.tracked_changes),
            comment_count=len(doc_tree.comments),
            authors=doc_tree.all_authors,
        )
        grouped.setdefault(deal_name, []).append((df, upload_order))

    triplets_with_sort: list[tuple[tuple[str, int], DealTriplet]] = []
    for deal_name, items in grouped.items():
        ordered = [
            df
            for df, _ in sorted(
                items,
                key=lambda pair: (pair[0].parsed_date or "9999-99-99", pair[0].filename.lower()),
            )
        ]
        initial_candidates = [f for f in ordered if f.role == DealFileRole.INITIAL_V0]
        final_docx = [f for f in ordered if f.role == DealFileRole.CLEAN_FINAL]
        final_pdf = [f for f in ordered if f.role == DealFileRole.EXECUTED_PDF]
        addenda = [f for f in ordered if f.role == DealFileRole.ADDENDUM]

        initial_file = initial_candidates[0] if initial_candidates else None
        final_file = final_docx[-1] if final_docx else (final_pdf[-1] if final_pdf else None)
        if final_file is None and len(ordered) == 1 and ordered[0].role == DealFileRole.INITIAL_V0:
            # Single clean agreement uploaded without "final" in filename: treat as executed reference.
            final_file = ordered[0]
            initial_file = None

        excluded = {f.path for f in ([initial_file, final_file] + addenda) if f is not None}
        rounds = [f for f in ordered if f.path not in excluded]
        authors = sorted({a for f in ordered for a in f.authors if a})

        dates = [f.parsed_date for f in ordered if f.parsed_date]
        latest_date = max(dates) if dates else ""
        max_order = max(order for _, order in items)

        triplet = DealTriplet(
            deal_name=deal_name,
            paper_type=ordered[0].paper_type if ordered else "customer_paper",
            initial_file=initial_file,
            negotiation_rounds=rounds,
            final_file=final_file,
            addenda=addenda,
            all_authors=authors,
        )
        triplets_with_sort.append(((latest_date, max_order), triplet))

    # Prioritize newest deals first
    triplets_with_sort.sort(key=lambda pair: pair[0], reverse=True)
    return [t for _, t in triplets_with_sort]


def _recency_score(date_str: str, fallback_order: int = 0) -> tuple[str, int]:
    return (date_str or "", fallback_order)


def _deterministic_merge_deals(
    playbook: Playbook,
    triplets: list[DealTriplet],
    deal_docs_by_path: dict[str, DocumentTree],
    *,
    single_doc_house_style: bool = False,
    template_doc: DocumentTree | None = None,
) -> tuple[Playbook, dict[str, int]]:
    """Extract tracked-change exemplars and recency-ordered precedents at $0 LLM cost."""
    updated = playbook.model_copy(deep=True)
    rules_by_id = {r.clause_id: r for r in updated.rules}

    deltas = extract_trajectories(
        triplets,
        template_doc=template_doc,
        include_all_comments=True,
    )
    # Sort deltas newest-first by deal_date
    deltas.sort(
        key=lambda d: (
            d.deal_date or "",
            1 if d.comment_text else 0,
            1 if 0.0 < d.diff_ratio <= 0.6 else 0,
        ),
        reverse=True,
    )

    exemplars_added = 0
    precedents_added = 0
    house_style_updated = 0

    for delta in deltas:
        rule = rules_by_id.get(delta.clause_topic)
        if rule is None:
            continue

        # Attach surgical exemplar on non-locked rules when delta is a clean span change
        if (
            rule.lock_state != "locked"
            and delta.before_text
            and delta.after_text
            and delta.before_text.strip() != delta.after_text.strip()
            and len(rule.surgical_exemplars) < 4
        ):
            ex_keys = {
                (ex.before_span.strip()[:80], ex.after_span.strip()[:80])
                for ex in rule.surgical_exemplars
            }
            ekey = (delta.before_text.strip()[:80], delta.after_text.strip()[:80])
            if ekey not in ex_keys:
                before_s = delta.before_text.strip()[:500]
                after_s = delta.after_text.strip()[:500]
                diff_words = max(
                    1,
                    round(compute_word_diff_ratio(before_s, after_s) * len(before_s.split())),
                )
                rule.surgical_exemplars.append(
                    SurgicalExemplar(
                        before_span=before_s,
                        after_span=after_s,
                        diff_words=diff_words,
                        source_deal=delta.deal_name,
                        notes=delta.comment_text[:180]
                        or f"Extracted from {delta.deal_name} negotiation",
                    )
                )
                exemplars_added += 1

        # Attach factual precedent citation (allowed even on locked rules)
        quote = (delta.after_text or delta.before_text).strip()[:280]
        if quote:
            prec_keys = {
                (p.deal_id.strip().lower(), p.quote.strip()[:80].lower()) for p in rule.precedents
            }
            pkey = (delta.deal_name.strip().lower(), quote[:80].lower())
            if pkey not in prec_keys:
                outcome: Literal[
                    "held_preferred",
                    "accepted_fallback",
                    "conceded",
                    "silent_accept",
                    "comment_note",
                ]
                if delta.delta_type == "pushback":
                    outcome = "accepted_fallback"
                elif delta.delta_type == "concession":
                    outcome = "conceded"
                elif delta.delta_type == "comment":
                    outcome = "comment_note"
                else:
                    outcome = "held_preferred"
                rule.precedents.insert(
                    0,
                    PrecedentRef(
                        deal_id=delta.deal_name,
                        section=delta.section,
                        clause_heading=rule.title,
                        date=delta.deal_date,
                        outcome=outcome,
                        summary=delta.comment_text[:180]
                        or f"Negotiated wording in {delta.deal_name}",
                        quote=quote,
                    ),
                )
                precedents_added += 1

    # Also extract executed clean clauses (newest-first) for precedents & optional 1-doc house style
    for triplet in triplets:
        ref_file = (
            triplet.final_file
            or triplet.initial_file
            or (triplet.negotiation_rounds[-1] if triplet.negotiation_rounds else None)
        )
        if ref_file is None:
            continue
        doc = deal_docs_by_path.get(ref_file.path)
        if doc is None:
            continue
        seen_topics_in_deal: set[str] = set()
        for p in doc.paragraphs:
            txt = (p.text_accepted or p.text_original).strip()
            if len(txt) < 55:
                continue
            topic = classify_clause_topic(txt, p.heading, parent_heading=p.parent_heading)
            rule = rules_by_id.get(topic)
            if rule is None:
                continue

            if (
                single_doc_house_style
                and rule.lock_state != "locked"
                and rule.metadata.get("standard_language_source") == "cold_start_baseline"
            ):
                rule.standard_language = txt[:900]
                rule.metadata["standard_language_source"] = f"doc:{ref_file.filename}"
                house_style_updated += 1

            if topic in seen_topics_in_deal:
                continue
            seen_topics_in_deal.add(topic)
            quote = txt[:280]
            prec_keys = {
                (p_ref.deal_id.strip().lower(), p_ref.quote.strip()[:80].lower())
                for p_ref in rule.precedents
            }
            if (triplet.deal_name.strip().lower(), quote[:80].lower()) not in prec_keys:
                rule.precedents.append(
                    PrecedentRef(
                        deal_id=triplet.deal_name,
                        section=p.section_number,
                        clause_heading=p.heading or rule.title,
                        date=ref_file.parsed_date or "",
                        source_file=ref_file.filename,
                        outcome="silent_accept",
                        summary=f"Executed clause from {triplet.deal_name}",
                        quote=quote,
                    )
                )
                precedents_added += 1

    # Keep precedents sorted newest-first and capped cleanly for large 10+ doc uploads
    for rule in updated.rules:
        if len(rule.precedents) > 1:
            rule.precedents.sort(key=lambda pr: pr.date or "", reverse=True)
        if len(rule.precedents) > 8:
            rule.precedents = rule.precedents[:8]

    updated.updated_at = _utc_now()
    return updated, {
        "exemplars_added": exemplars_added,
        "precedents_added": precedents_added,
        "house_style_updated": house_style_updated,
        "deltas_extracted": len(deltas),
    }


def ingest_onboarding_documents(
    file_specs: list[tuple[Path, str, Literal["template", "deal"]]],
    base_playbook: Playbook,
    profile: CompanyProfile,
    db: RulebookDB,
    *,
    use_ai_mining: bool = False,
    llm_client: LLMClient | None = None,
    progress_callback: Callable[[int, str], None] | None = None,
) -> tuple[Playbook, dict[str, Any]]:
    """Ingest 0, 1, 3-5, or 10+ onboarding agreements and merge cleanly onto baseline Playbook."""

    def _report(pct: int, msg: str) -> None:
        if progress_callback is not None:
            with suppress(Exception):
                progress_callback(pct, msg)

    _report(10, "Parsing uploaded agreements…")
    playbook = base_playbook.model_copy(deep=True)

    templates_registered = 0
    template_docs: list[DocumentTree] = []
    deal_entries: list[tuple[Path, str, str, DocumentTree, int]] = []
    deal_docs_by_path: dict[str, DocumentTree] = {}
    saved_docs: list[OnboardingDocument] = []

    for order_idx, (file_path, orig_name, doc_kind) in enumerate(file_specs):
        doc_tree = parse_document(file_path)
        parsed_date = parse_date_from_filename(orig_name) or ""
        deal_name = (
            Path(orig_name).stem if doc_kind == "template" else normalize_deal_stem(orig_name)
        )
        clause_count = sum(
            1
            for p in doc_tree.paragraphs
            if len((p.text_accepted or p.text_original).strip()) >= 40
        )
        ob_doc = OnboardingDocument(
            doc_id=f"ob-{uuid.uuid4().hex[:8]}",
            filename=orig_name,
            doc_kind=doc_kind,
            local_path=str(file_path),
            deal_name=deal_name,
            parsed_date=parsed_date,
            clause_count=clause_count,
            tracked_changes=len(doc_tree.tracked_changes),
            comment_count=len(doc_tree.comments),
            created_at=_utc_now(),
        )
        db.save_onboarding_doc(ob_doc)
        saved_docs.append(ob_doc)

        if doc_kind == "template":
            tpl = build_template_profile(
                file_path,
                name=Path(orig_name).stem,
                our_role=profile.our_role,
            )
            db.save_template(tpl)
            playbook = enrich_playbook_with_template(playbook, tpl, overwrite_baseline=True)
            template_docs.append(doc_tree)
            templates_registered += 1
        else:
            deal_entries.append((file_path, orig_name, deal_name, doc_tree, order_idx))
            deal_docs_by_path[str(file_path)] = doc_tree

    _report(45, "Extracting negotiation patterns & precedents…")
    triplets = _build_deal_triplets_from_parsed(deal_entries, our_role=profile.our_role)
    merge_stats = {
        "exemplars_added": 0,
        "precedents_added": 0,
        "house_style_updated": 0,
        "deltas_extracted": 0,
    }
    comments_detected = sum(len(d.comments) for d in template_docs) + sum(
        len(d.comments) for _, _, _, d, _ in deal_entries
    )
    first_template_doc = template_docs[0] if template_docs else None
    single_doc_clean = (
        len(file_specs) == 1
        and templates_registered == 0
        and len(deal_entries) == 1
        and len(deal_entries[0][3].tracked_changes) == 0
        and len(deal_entries[0][3].comments) == 0
    )
    if triplets:
        playbook, merge_stats = _deterministic_merge_deals(
            playbook,
            triplets,
            deal_docs_by_path,
            single_doc_house_style=single_doc_clean,
            template_doc=first_template_doc,
        )

    ai_mined_rules = 0
    if use_ai_mining and llm_client is not None and file_specs:
        _report(70, "Running optional AI fallback mining…")
        if triplets:
            detected_authors = auto_detect_internal_authors(triplets, min_deals=2)
            mined_pb = mine_playbook(
                triplets,
                llm_client,
                our_role=profile.our_role,
                our_authors=detected_authors or None,
                template_doc=first_template_doc,
                include_all_comments=True,
            )
            ai_mined_rules = len(mined_pb.rules)
            if mined_pb.rules:
                playbook = merge_playbooks(
                    playbook,
                    mined_pb,
                    merge_fallbacks=True,
                    overwrite_baseline_language=True,
                )
        elif templates_registered > 0:
            first_tpl = db.list_templates()[0]
            seeded_pb = seed_playbook_from_template(first_tpl, llm_client)
            ai_mined_rules = len(seeded_pb.rules)
            if seeded_pb.rules:
                playbook = merge_playbooks(
                    playbook,
                    seeded_pb,
                    merge_fallbacks=True,
                    overwrite_baseline_language=True,
                )

    _report(92, "Indexing precedents & finalizing Playbook…")
    all_docs = db.list_onboarding_docs()
    tier = determine_onboarding_tier(len(all_docs))
    updated_profile = profile.model_copy(
        update={
            "onboarding_completed": True,
            "onboarding_tier": tier,
            "uploaded_docs_count": len(all_docs),
            "updated_at": _utc_now(),
        }
    )
    db.save_company_profile(updated_profile)
    precedent_index_count = db.index_playbook_precedents(playbook)
    _report(100, "Playbook ready")

    return playbook, {
        "tier": tier,
        "uploaded_in_batch": len(file_specs),
        "total_onboarding_docs": len(all_docs),
        "templates_registered": templates_registered,
        "deals_grouped": len(triplets),
        "ai_mined_rules": ai_mined_rules,
        "comments_detected": comments_detected,
        "precedent_index_count": precedent_index_count,
        "docs": [d.model_dump(mode="json") for d in saved_docs],
        **merge_stats,
    }
