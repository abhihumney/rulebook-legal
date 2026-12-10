"""Benchmark AI_v1.docx against a legal team's real ground-truth redlined .docx."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Literal

from rulebook.corpus.trajectory import classify_clause_topic
from rulebook.models import DocumentTree, ParagraphNode, ReviewManifest
from rulebook.ooxml.parser import _norm_ws, hash_text, parse_docx
from rulebook.ooxml.redliner import compute_word_diff_ratio


def _align_our_paper_paragraphs(
    v0: DocumentTree,
    gt: DocumentTree,
) -> list[tuple[ParagraphNode, ParagraphNode]]:
    """Align incoming counterparty-redlined paragraphs (v0) to our lawyer response (gt)."""
    if len(v0.paragraphs) == len(gt.paragraphs) and v0.paragraphs:
        sample = list(zip(v0.paragraphs, gt.paragraphs, strict=True))[:40]
        sim_hits = sum(
            1
            for p0, pg in sample
            if _norm_ws(p0.text_accepted) == _norm_ws(pg.text_accepted)
            or difflib.SequenceMatcher(
                None, p0.text_accepted[:120], pg.text_accepted[:120]
            ).quick_ratio()
            >= 0.45
        )
        if sim_hits >= max(1, int(0.6 * len(sample))):
            return list(zip(v0.paragraphs, gt.paragraphs, strict=True))

    # Fuzzy alignment fallback when paragraphs were inserted/deleted between rounds.
    aligned: list[tuple[ParagraphNode, ParagraphNode]] = []
    gt_candidates = [
        pg for pg in gt.paragraphs if len((pg.text_accepted or pg.text_original).strip()) >= 20
    ]
    for p0 in v0.paragraphs:
        t0 = _norm_ws(p0.text_accepted or p0.text_original)
        if len(t0) < 20:
            continue
        # Fast exact hash match
        exact = next(
            (pg for pg in gt_candidates if pg.text_hash and pg.text_hash == p0.text_hash),
            None,
        )
        if exact is not None:
            aligned.append((p0, exact))
            continue
        best_pg: ParagraphNode | None = None
        best_r = 0.0
        for pg in gt_candidates:
            tg = _norm_ws(pg.text_accepted or pg.text_original)
            r = difflib.SequenceMatcher(None, t0[:200], tg[:200]).quick_ratio()
            if r > best_r:
                best_r = r
                best_pg = pg
        if best_pg is not None and best_r >= 0.5:
            aligned.append((p0, best_pg))
    return aligned


def benchmark_against_ground_truth(
    original_docx: str | Path,
    ai_v1_docx: str | Path,
    manifest: ReviewManifest,
    ground_truth_docx: str | Path,
    *,
    our_authors: set[str] | None = None,
    paper_type: Literal["auto", "customer_paper", "our_paper"] = "auto",
) -> dict[str, Any]:
    """Compare Rulebook AI_v1 against actual lawyer redlines on the same original agreement."""
    v0 = parse_docx(original_docx)
    ai = parse_docx(ai_v1_docx)
    gt = parse_docx(ground_truth_docx)

    our_authors_norm = {a.lower() for a in our_authors} if our_authors else None

    if paper_type == "auto":
        resolved_paper_type: Literal["customer_paper", "our_paper"] = (
            "our_paper"
            if (manifest.paper_type == "our_paper" or len(v0.tracked_changes) > 0)
            else "customer_paper"
        )
    else:
        resolved_paper_type = paper_type

    gt_edits: list[dict[str, Any]] = []
    cp_marked_count = 0

    if resolved_paper_type == "our_paper":
        cp_marked_count = sum(
            1
            for p in v0.paragraphs
            if len((p.text_accepted or p.text_original).strip()) >= 25
            and (
                (bool(p.tracked_changes) and p.text_original.strip() != p.text_accepted.strip())
                or bool(p.comments)
            )
        )
        for p0, pg in _align_our_paper_paragraphs(v0, gt):
            v0_acc = _norm_ws(p0.text_accepted)
            gt_acc = _norm_ws(pg.text_accepted)
            if len(v0_acc) < 25 and len(gt_acc) < 25:
                continue

            v0_comment_texts = {c.text.strip() for c in p0.comments if c.text.strip()}
            gt_new_comments = [
                c for c in pg.comments if c.text.strip() and c.text.strip() not in v0_comment_texts
            ]
            if our_authors_norm is not None:
                gt_new_comments = [
                    c for c in gt_new_comments if c.author.strip().lower() in our_authors_norm
                ]

            text_changed = v0_acc != gt_acc
            if text_changed or gt_new_comments:
                topic = classify_clause_topic(
                    f"{v0_acc} {gt_acc}".strip(),
                    p0.heading or pg.heading,
                    parent_heading=p0.parent_heading or pg.parent_heading,
                )
                gt_edits.append(
                    {
                        "paragraph_index": pg.index,
                        "v0_paragraph_index": p0.index,
                        "section": p0.section_number or pg.section_number,
                        "topic": topic,
                        "diff_ratio": compute_word_diff_ratio(v0_acc, gt_acc)
                        if text_changed
                        else 0.0,
                        "before_excerpt": v0_acc[:160],
                        "after_excerpt": gt_acc[:160],
                        "comments": [c.text[:120] for c in gt_new_comments],
                    }
                )
    else:
        # Customer paper mode:
        # 1) paragraphs with native tracked changes or comments (filtered by our_authors if given)
        # 2) fallback text diff vs v0 for paragraphs that differ cleanly
        v0_hashes = {p.text_hash for p in v0.paragraphs if p.text_hash}
        v0_by_hash = {p.text_hash: p.index for p in v0.paragraphs if p.text_hash}

        for p in gt.paragraphs:
            t_acc = p.text_accepted.strip()
            t_orig = p.text_original.strip()
            if len(t_acc) < 40 and len(t_orig) < 40:
                continue

            tcs = p.tracked_changes
            comments = p.comments
            if our_authors_norm is not None:
                tcs = [tc for tc in tcs if tc.author.lower() in our_authors_norm]
                comments = [c for c in comments if c.author.lower() in our_authors_norm]

            has_native_edit = bool(tcs) and t_orig != t_acc
            has_comment = bool(comments)

            if has_native_edit:
                topic = classify_clause_topic(
                    t_acc or t_orig, p.heading, parent_heading=p.parent_heading
                )
                orig_hash = hash_text(t_orig) if t_orig else p.text_hash
                v0_idx = (
                    p.index
                    if (
                        p.index < len(v0.paragraphs)
                        and _norm_ws(v0.paragraphs[p.index].text_accepted) == _norm_ws(t_orig)
                    )
                    else v0_by_hash.get(orig_hash, p.index)
                )
                gt_edits.append(
                    {
                        "paragraph_index": p.index,
                        "v0_paragraph_index": v0_idx,
                        "section": p.section_number,
                        "topic": topic,
                        "diff_ratio": compute_word_diff_ratio(t_orig, t_acc),
                        "before_excerpt": t_orig[:160],
                        "after_excerpt": t_acc[:160],
                        "comments": [c.text[:120] for c in comments],
                    }
                )
            elif has_comment:
                topic = classify_clause_topic(t_acc, p.heading, parent_heading=p.parent_heading)
                v0_idx = (
                    p.index
                    if (
                        p.index < len(v0.paragraphs)
                        and _norm_ws(v0.paragraphs[p.index].text_accepted) == _norm_ws(t_acc)
                    )
                    else v0_by_hash.get(p.text_hash, p.index)
                )
                gt_edits.append(
                    {
                        "paragraph_index": p.index,
                        "v0_paragraph_index": v0_idx,
                        "section": p.section_number,
                        "topic": topic,
                        "diff_ratio": 0.0,
                        "before_excerpt": t_acc[:160],
                        "after_excerpt": t_acc[:160],
                        "comments": [c.text[:120] for c in comments],
                    }
                )
            elif (
                p.text_hash not in v0_hashes
                and our_authors_norm is None
                and len(gt.tracked_changes) == 0
            ):
                # Clean redline copy without OOXML track changes: check closest match in v0
                best_r = 0.0
                best_v0 = ""
                best_v0_idx = p.index
                for pv in v0.paragraphs:
                    if len(pv.text_accepted.strip()) < 40:
                        continue
                    r = difflib.SequenceMatcher(
                        None, pv.text_accepted[:250], t_acc[:250]
                    ).quick_ratio()
                    if r > best_r:
                        best_r = r
                        best_v0 = pv.text_accepted.strip()
                        best_v0_idx = pv.index
                if 0.5 <= best_r < 0.99:
                    topic = classify_clause_topic(t_acc, p.heading, parent_heading=p.parent_heading)
                    gt_edits.append(
                        {
                            "paragraph_index": p.index,
                            "v0_paragraph_index": best_v0_idx,
                            "section": p.section_number,
                            "topic": topic,
                            "diff_ratio": compute_word_diff_ratio(best_v0, t_acc),
                            "before_excerpt": best_v0[:160],
                            "after_excerpt": t_acc[:160],
                            "comments": [],
                        }
                    )

    ai_topics = sorted({rec.edit.clause_id for rec in manifest.records})
    gt_topics = sorted({e["topic"] for e in gt_edits if e["topic"] != "general"})
    matched_topics = sorted(set(ai_topics) & set(gt_topics))
    missed_topics = sorted(set(gt_topics) - set(ai_topics))

    topic_recall = round(len(matched_topics) / len(gt_topics), 4) if gt_topics else 1.0

    ai_para_indices = {rec.edit.paragraph_index for rec in manifest.records}
    gt_para_indices = {e["v0_paragraph_index"] for e in gt_edits}
    matched_para_indices = sorted(ai_para_indices & gt_para_indices)
    paragraph_recall = (
        round(len(matched_para_indices) / len(gt_para_indices), 4) if gt_para_indices else 1.0
    )

    ai_ratios = [rec.edit.diff_ratio for rec in manifest.records if rec.edit.diff_ratio > 0]
    gt_ratios = [e["diff_ratio"] for e in gt_edits if e["diff_ratio"] > 0]

    ai_avg_diff = round(sum(ai_ratios) / len(ai_ratios), 4) if ai_ratios else 0.0
    gt_avg_diff = round(sum(gt_ratios) / len(gt_ratios), 4) if gt_ratios else 0.0

    matched_examples = [
        {
            "section": rec.edit.section,
            "topic": rec.edit.clause_id,
            "diff_ratio": rec.edit.diff_ratio,
            "risk_level": rec.edit.risk_level,
            "target_span": rec.edit.target_span[:140],
            "replacement_span": rec.edit.replacement_span[:140],
        }
        for rec in manifest.records
        if rec.edit.clause_id in matched_topics or rec.edit.paragraph_index in gt_para_indices
    ][:5]

    missed_examples = [
        {
            "section": e["section"],
            "topic": e["topic"],
            "diff_ratio": e["diff_ratio"],
            "excerpt": e["before_excerpt"],
        }
        for e in gt_edits
        if e["topic"] in missed_topics
        or (not missed_topics and e["v0_paragraph_index"] not in ai_para_indices)
    ][:5]

    return {
        "paper_type": resolved_paper_type,
        "total_paragraphs": len(v0.paragraphs),
        "ai_parsed_paragraphs": len(ai.paragraphs),
        "triage_matched_count": manifest.triage_matched_count,
        "counterparty_marked_paragraphs": cp_marked_count,
        "ai_edited_clauses": len(manifest.records),
        "ai_untouched_favorable": len(manifest.untouched_favorable),
        "ground_truth_edited_paragraphs": len(gt_edits),
        "matched_paragraphs": len(matched_para_indices),
        "paragraph_recall": paragraph_recall,
        "ai_topics": ai_topics,
        "ground_truth_topics": gt_topics,
        "matched_topics": matched_topics,
        "missed_topics": missed_topics,
        "topic_recall": topic_recall,
        "ai_avg_diff_ratio": ai_avg_diff,
        "ground_truth_avg_diff_ratio": gt_avg_diff,
        "usage": manifest.usage.model_dump(),
        "matched_examples": matched_examples,
        "missed_examples": missed_examples,
    }
