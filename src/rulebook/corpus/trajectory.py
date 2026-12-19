"""Extract negotiation trajectories (v0 -> rounds -> final) and distill Living Playbook."""

from __future__ import annotations

import difflib
import json
import re
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from rulebook.corpus.templates import (
    build_template_profile,
    enrich_playbook_with_template,
    seed_playbook_from_template,
)
from rulebook.llm.client import LLMClient
from rulebook.models import (
    CommentNode,
    DealFile,
    DealTriplet,
    DocumentTree,
    Playbook,
    PlaybookRule,
    TemplateProfile,
    TrajectoryDelta,
)
from rulebook.ooxml.parser import parse_document
from rulebook.ooxml.redliner import compute_word_diff_ratio

CLAUSE_TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "limitation_of_liability": (
        "limitation of liability",
        "aggregate liability",
        "consequential",
        "indirect damages",
        "liability cap",
        r"\bsuper[- ]?caps?\b",
        "unlimited liability",
        "unlimited exposure",
        "unlimited carve-out",
        r"\bcarve[- ]?outs?\b",
        "recoverable direct damages",
        "direct damages",
        "cap, exclude, or limit",
        "cap or limit",
        "mitigate damages",
        "duty to mitigate",
        r"\bmitigation\s+defenses?\b",
        r"\bmitigate\s+(?:any\s+)?(?:losses|costs|expenses|damages)\b",
    ),
    "indemnification": (
        r"\bindemnif\w*",
        "hold harmless",
        r"\bdefend\b",
        r"\bthird[- ]party\b.{0,65}\bclaims?\b",
        "infringement claim",
        "infringement indemnity",
        "defense costs",
        "advancement of defense",
        "defense fees",
    ),
    "ip_ownership": (
        "intellectual property",
        "ownership",
        "proprietary rights",
        "work product",
        "work made for hire",
        "usage data",
        "feedback",
        "license grant",
        "background technology",
        "background ip",
        "deliverable ownership",
        "source code escrow",
        r"\bescrow\b",
    ),
    "data_privacy_security": (
        "personal data",
        "data protection",
        "data privacy",
        "cybersecurity",
        "security incident",
        "information security",
        "data breach",
        "security breach",
        "byok",
        "kms",
        "cryptographic",
        "encryption",
        "workstations",
        "bcsi",
        "gdpr",
        "ccpa",
        "dpa",
        "subprocessor",
        "data localization",
        "cross-border transfer",
    ),
    "payment_terms": (
        r"\bfees?\b",
        r"\binvoic\w*",
        r"\bpayments?\b",
        r"\bnet\s+\d+\b",
        "late fee",
        r"\btax(?:es)?\b",
        "billing",
        "price protection",
        "price increase",
        "setoff",
        "set-off",
        "most-favored",
        "true-down",
    ),
    "term_and_termination": (
        "subscription term",
        "initial term",
        "renewal term",
        r"\bterminat\w*",
        "termination for convenience",
        "for convenience",
        "cure period",
        "survival",
        "auto-renew",
        "automatic renewal",
        "transition assistance",
        "force majeure",
    ),
    "warranties": (
        r"\bwarrant\w*",
        "disclaimer",
        "as is",
        "merchantability",
        "fitness for a particular purpose",
        "highest professional standards",
        "workmanlike",
        "malicious code",
        "time is of the essence",
        "time of the essence",
    ),
    "confidentiality": (
        r"\bconfidential\w*",
        "non-disclosure",
        "proprietary information",
        r"\btrade\s+secrets?\b",
    ),
    "governing_law": (
        "governing law",
        "jurisdiction",
        "venue",
        "arbitration",
        "dispute resolution",
        "legal notices",
    ),
    "publicity": (
        "publicity",
        "press release",
        "logo",
        "trademark",
        "marketing",
        "customer list",
    ),
    "assignment": (
        r"\bassign\w*",
        "change of control",
        "merger",
        "acquisition",
        "successor",
        "divestiture",
    ),
    "sla_support": (
        r"\bservice\s+levels?\b",
        "uptime",
        "availability",
        "sla",
        r"\bsupport\s+tiers?\b",
        r"\bservice\s+credits?\b",
        "scheduled maintenance",
        r"\bmaintenance\s+windows?\b",
        "chronic sla",
        "root cause analysis",
        "response target",
    ),
    "ai_data_usage": (
        "artificial intelligence",
        "machine learning",
        "model training",
        "generative ai",
        r"\bai\s+outputs?\b",
        r"\bai\s+models?\b",
        "large language model",
        "eu ai act",
        "nist ai",
    ),
    "insurance": (
        r"\binsurance\b",
        "commercial general liability",
        "errors and omissions",
        "cyber liability",
        "network security liability",
        "additional insured",
        "waiver of subrogation",
        "certificate of insurance",
        "a.m. best",
        "umbrella liability",
        "workers' compensation",
    ),
    "force_majeure": (
        "force majeure",
        "acts of god",
        "act of god",
        "beyond reasonable control",
        "beyond its reasonable control",
        "natural disaster",
        "civil unrest",
        "labor strike",
    ),
    "audit_rights": (
        "audit rights",
        "right to audit",
        "on-site audit",
        "records audit",
        "compliance audit",
        "audit report",
        "audit expenses",
        "security audit",
        "penetration test",
        "soc 2 report",
    ),
    "export_controls": (
        "export control",
        "export administration",
        "sanctions",
        "ofac",
        "embargo",
        "denied party",
        "restricted party",
        "trade compliance",
        "export administration regulations",
        r"\bitar\b",
    ),
    "non_solicitation": (
        "non-solicitation",
        "nonsolicitation",
        "non solicitation",
        r"\bsolicit\w*\b.{0,45}\b(?:employee|personnel|contractor)",
        "hire or solicit",
        "poach",
    ),
    "bcdr": (
        "business continuity",
        "disaster recovery",
        r"\bbcdr\b",
        r"\brto\b",
        r"\brpo\b",
        "recovery time objective",
        "recovery point objective",
        "failover",
        "backup and recovery",
    ),
    "beta_and_precedence": (
        "beta services",
        "beta feature",
        "evaluation services",
        "free trial",
        "preview feature",
        "pre-release",
        "order of precedence",
        "conflict between",
        "controlling document",
        "supersedes any conflicting",
    ),
}

HIGH_STAKES_SECONDARY_TOPICS: frozenset[str] = frozenset(
    {
        "limitation_of_liability",
        "indemnification",
        "ai_data_usage",
        "warranties",
        "ip_ownership",
        "data_privacy_security",
    }
)

_OPERATIVE_LEAD_VERB_RE = re.compile(
    r"\b(?:shall|must|will|agrees|warrants|represents|covenants|means|includes|is|are|has|have)\b",
    re.IGNORECASE,
)
_INLINE_LEAD_RE = re.compile(
    r"^\s*((?:(?:Article|Section|Clause|ARTICLE|SECTION)\s+)?(?:(?:\d+(?:\.\d+)*|[A-Z]\.\d+|[IVX]+)\s*[.):\-]?\s+)?([^.:;\n]{2,95})([.:\u2014]))\s+(.{30,})$",
    re.DOTALL,
)


def _compile_topic_patterns() -> dict[str, list[re.Pattern[str]]]:
    compiled: dict[str, list[re.Pattern[str]]] = {}
    for topic, patterns in CLAUSE_TOPIC_KEYWORDS.items():
        plist: list[re.Pattern[str]] = []
        for pat in patterns:
            if pat.startswith("\\") or "{" in pat:
                plist.append(re.compile(pat, re.IGNORECASE))
            else:
                plist.append(re.compile(rf"\b{re.escape(pat)}\b", re.IGNORECASE))
        compiled[topic] = plist
    return compiled


_TOPIC_PATTERNS: dict[str, list[re.Pattern[str]]] = _compile_topic_patterns()


def split_inline_lead_in_and_body(text: str) -> tuple[str, str]:
    """Split a paragraph into (inline_lead_in, operative_body) if it has a short title prefix."""
    m = _INLINE_LEAD_RE.match(text)
    if not m:
        return "", text
    lead_full = m.group(1).strip()
    title_words = m.group(2).strip()
    body = m.group(4).strip()
    if not title_words or _OPERATIVE_LEAD_VERB_RE.search(title_words):
        return "", text
    # Avoid matching abbreviations/short uppercase tokens ending in dots like "Inc."
    if len(title_words) < 3 or title_words[0].islower():
        return "", text
    return lead_full, body


def _count_pattern_hits(haystack: str, patterns: list[re.Pattern[str]]) -> int:
    if not haystack:
        return 0
    return sum(1 for pat in patterns if pat.search(haystack))


def classify_clause_topics(
    text: str,
    heading: str = "",
    *,
    parent_heading: str = "",
    max_topics: int = 2,
) -> list[str]:
    """Return ordered matching topics [primary, optional secondary high-stakes topic]."""
    lead_in, body = split_inline_lead_in_and_body(text)
    inherited_heading = "" if lead_in else heading
    p_clean = parent_heading.strip()
    effective_parent = (
        p_clean
        if p_clean
        and p_clean.lower() != inherited_heading.strip().lower()
        and p_clean.lower() not in lead_in.lower()
        else ""
    )

    scores: list[tuple[int, int, int, str]] = []
    for topic, patterns in _TOPIC_PATTERNS.items():
        lead_hits = _count_pattern_hits(lead_in, patterns)
        body_hits = _count_pattern_hits(body, patterns)
        inherited_hits = _count_pattern_hits(inherited_heading, patterns)
        parent_hits = _count_pattern_hits(effective_parent, patterns)
        parent_boost = 2 if parent_hits > 0 else 0
        total = (3 * lead_hits) + parent_boost + body_hits + inherited_hits
        if total > 0:
            scores.append((total, lead_hits, body_hits, topic))

    if not scores:
        return []

    scores.sort(key=lambda item: (item[0], item[2], item[1]), reverse=True)
    primary = scores[0][3]
    chosen = [primary]

    if max_topics > 1:
        for _, lead_hits, body_hits, topic in scores[1:]:
            if topic in HIGH_STAKES_SECONDARY_TOPICS and (
                body_hits >= 2 or (lead_hits >= 2 and body_hits >= 1)
            ):
                chosen.append(topic)
                if len(chosen) >= max_topics:
                    break
    return chosen


def classify_clause_topic(text: str, heading: str = "", *, parent_heading: str = "") -> str:
    """Heading-weighted topic bucket for routing clauses and clustering negotiation deltas."""
    topics = classify_clause_topics(text, heading, parent_heading=parent_heading, max_topics=1)
    return topics[0] if topics else "general"


def _align_initial_vs_final(
    deal_name: str,
    v0: DocumentTree,
    final_doc: DocumentTree,
    *,
    deal_date: str = "",
) -> list[TrajectoryDelta]:
    """Compare clean initial v0 against final executed text to detect concessions/pushbacks."""
    deltas: list[TrajectoryDelta] = []
    final_paras = [p for p in final_doc.paragraphs if len(p.text_accepted.strip()) > 35]
    final_texts = [p.text_accepted for p in final_paras]

    for p0 in v0.paragraphs:
        t0 = p0.text_accepted.strip()
        if len(t0) < 40:
            continue
        # Quick exact-hash match -> unchanged / silent accept if substantive
        matched = None
        best_ratio = 0.0
        for pf in final_paras:
            if pf.text_hash == p0.text_hash:
                matched = pf
                best_ratio = 1.0
                break
        if matched is None and final_texts:
            # Find best fuzzy match among nearby or topical paragraphs
            for pf in final_paras:
                r = difflib.SequenceMatcher(None, t0[:300], pf.text_accepted[:300]).quick_ratio()
                if r > best_ratio:
                    best_ratio = r
                    matched = pf
            if matched is not None:
                best_ratio = difflib.SequenceMatcher(None, t0, matched.text_accepted).ratio()

        if matched is not None and 0.45 <= best_ratio < 0.995:
            tf = matched.text_accepted.strip()
            deltas.append(
                TrajectoryDelta(
                    deal_name=deal_name,
                    section=p0.section_number or matched.section_number,
                    clause_topic=classify_clause_topic(
                        t0, p0.heading, parent_heading=p0.parent_heading
                    ),
                    before_text=t0[:1200],
                    after_text=tf[:1200],
                    final_text=tf[:1200],
                    diff_ratio=compute_word_diff_ratio(t0, tf),
                    delta_type="pushback",
                    deal_date=deal_date,
                )
            )
    return deltas


def _format_paragraph_comments(comments: list[CommentNode]) -> str:
    """Format paragraph comments with thread replies, author tags, and resolved flags."""
    non_empty = [c for c in comments if c.text.strip()]
    if not non_empty:
        return ""

    by_id = {c.id: c for c in non_empty}
    roots: list[CommentNode] = []
    replies_by_root: dict[str, list[CommentNode]] = {}

    for c in non_empty:
        root_id = ""
        cur = c
        seen = {cur.id}
        while cur.parent_comment_id and cur.parent_comment_id not in seen:
            parent = by_id.get(cur.parent_comment_id)
            if parent is None:
                break
            seen.add(parent.id)
            root_id = parent.id
            cur = parent
        if root_id:
            replies_by_root.setdefault(root_id, []).append(c)
        else:
            roots.append(c)

    distinct_authors = {c.author.strip().lower() for c in non_empty if c.author.strip()}
    show_authors = len(distinct_authors) > 1 or bool(replies_by_root)

    parts: list[str] = []
    for root in roots:
        text = root.text.strip()
        prefix = f"{root.author.strip()}: " if show_authors and root.author.strip() else ""
        resolved_tag = " [resolved]" if root.resolved else ""
        parts.append(f"{prefix}{text}{resolved_tag}")
        for reply in replies_by_root.get(root.id, []):
            r_text = reply.text.strip()
            r_author = reply.author.strip()
            r_prefix = f"Reply ({r_author}): " if r_author else "Reply: "
            r_resolved = " [resolved]" if reply.resolved else ""
            parts.append(f"{r_prefix}{r_text}{r_resolved}")

    return " | ".join(parts)


def extract_trajectories(
    triplets: Iterable[DealTriplet],
    *,
    our_authors: set[str] | None = None,
    template_doc: DocumentTree | None = None,
    include_all_comments: bool = False,
) -> list[TrajectoryDelta]:
    """Extract paragraph-level pushbacks, redlines, and comments across DealTriplets."""
    deltas: list[TrajectoryDelta] = []
    our_authors_norm = {a.lower() for a in our_authors} if our_authors else None

    for triplet in triplets:
        if triplet.paper_type == "template":
            continue

        triplet_dates = [
            f.parsed_date
            for f in ([triplet.final_file, triplet.initial_file] + triplet.negotiation_rounds)
            if f is not None and f.parsed_date
        ]
        triplet_date = max(triplet_dates) if triplet_dates else ""

        # 1. Mine native OOXML tracked changes & comments from negotiation rounds, and
        #    defensively from final_file if a commented/redlined .docx landed there.
        markup_files: list[DealFile] = []
        seen_paths: set[str] = set()
        for candidate in triplet.negotiation_rounds:
            if candidate.ext == ".docx" and candidate.path not in seen_paths:
                markup_files.append(candidate)
                seen_paths.add(candidate.path)
        if (
            triplet.final_file is not None
            and triplet.final_file.ext == ".docx"
            and triplet.final_file.path not in seen_paths
            and (
                triplet.final_file.tracked_change_count > 0 or triplet.final_file.comment_count > 0
            )
        ):
            markup_files.append(triplet.final_file)
            seen_paths.add(triplet.final_file.path)

        for rnd in markup_files:
            rnd_date = rnd.parsed_date or triplet_date
            doc = parse_document(rnd.path)
            for p in doc.paragraphs:
                if not p.tracked_changes and not p.comments:
                    continue
                if our_authors_norm is not None:
                    matching_tcs = [
                        tc for tc in p.tracked_changes if tc.author.lower() in our_authors_norm
                    ]
                    matching_comments = [
                        c for c in p.comments if c.author.lower() in our_authors_norm
                    ]
                    if not matching_tcs and not matching_comments:
                        if include_all_comments and p.comments:
                            comment_txt = _format_paragraph_comments(p.comments)
                            if comment_txt:
                                before = p.text_original.strip()
                                after = p.text_accepted.strip()
                                deltas.append(
                                    TrajectoryDelta(
                                        deal_name=triplet.deal_name,
                                        section=p.section_number,
                                        clause_topic=classify_clause_topic(
                                            after or before,
                                            p.heading,
                                            parent_heading=p.parent_heading,
                                        ),
                                        before_text=before[:1200],
                                        after_text=after[:1200],
                                        diff_ratio=0.0,
                                        delta_type="comment",
                                        author=p.comments[0].author,
                                        comment_text=comment_txt[:600],
                                        deal_date=rnd_date,
                                    )
                                )
                        continue
                    thread_comments = p.comments
                else:
                    matching_tcs = p.tracked_changes
                    matching_comments = p.comments
                    thread_comments = p.comments

                before = p.text_original.strip()
                after = p.text_accepted.strip()
                comment_txt = _format_paragraph_comments(thread_comments)
                if before != after and (before or after):
                    author = (
                        matching_tcs[0].author
                        if matching_tcs
                        else (matching_comments[0].author if matching_comments else "")
                    )
                    deltas.append(
                        TrajectoryDelta(
                            deal_name=triplet.deal_name,
                            section=p.section_number,
                            clause_topic=classify_clause_topic(
                                after or before, p.heading, parent_heading=p.parent_heading
                            ),
                            before_text=before[:1200],
                            after_text=after[:1200],
                            diff_ratio=compute_word_diff_ratio(before, after),
                            delta_type="pushback",
                            author=author,
                            comment_text=comment_txt[:600],
                            deal_date=rnd_date,
                        )
                    )
                elif thread_comments and comment_txt:
                    comment_author = (
                        matching_comments[0].author
                        if matching_comments
                        else thread_comments[0].author
                    )
                    deltas.append(
                        TrajectoryDelta(
                            deal_name=triplet.deal_name,
                            section=p.section_number,
                            clause_topic=classify_clause_topic(
                                after or before, p.heading, parent_heading=p.parent_heading
                            ),
                            before_text=before[:1200],
                            after_text=after[:1200],
                            diff_ratio=0.0,
                            delta_type="comment",
                            author=comment_author,
                            comment_text=comment_txt[:600],
                            deal_date=rnd_date,
                        )
                    )

        # 2. Diff initial_v0 vs final_file when available (or template_doc vs final_file for our_paper).
        if triplet.initial_file and triplet.final_file:
            v0_doc = parse_document(triplet.initial_file.path)
            final_doc = parse_document(triplet.final_file.path)
            deltas.extend(
                _align_initial_vs_final(
                    triplet.deal_name,
                    v0_doc,
                    final_doc,
                    deal_date=triplet.final_file.parsed_date or triplet_date,
                )
            )
        elif (
            template_doc is not None
            and triplet.paper_type == "our_paper"
            and not triplet.initial_file
        ):
            target_final = triplet.final_file or (
                triplet.negotiation_rounds[-1] if triplet.negotiation_rounds else None
            )
            if target_final is not None:
                final_doc = parse_document(target_final.path)
                deltas.extend(
                    _align_initial_vs_final(
                        triplet.deal_name,
                        template_doc,
                        final_doc,
                        deal_date=target_final.parsed_date or triplet_date,
                    )
                )

    return deltas


class _MinedRulesResponse(BaseModel):
    rules: list[PlaybookRule] = Field(default_factory=list)


GENERIC_AUTHORS = {"author", "user", "admin", "unknown", "microsoft word", ""}


def auto_detect_internal_authors(
    triplets: Iterable[DealTriplet], *, min_deals: int = 2
) -> set[str]:
    """Identify likely internal legal team authors appearing across >= min_deals deals."""
    counts: Counter[str] = Counter()
    for t in triplets:
        if t.paper_type == "template":
            continue
        for author in set(t.all_authors):
            clean = author.strip()
            if clean and clean.lower() not in GENERIC_AUTHORS:
                counts[clean] += 1
    return {author for author, cnt in counts.items() if cnt >= min_deals}


def _prioritize_deltas(deltas: list[TrajectoryDelta], limit: int = 10) -> list[dict]:
    """Select highest-signal pushbacks/comments, prioritizing recent deals, and trim text."""
    ranked = sorted(
        deltas,
        key=lambda d: (
            d.deal_date or "",
            1 if d.comment_text else 0,
            1 if d.delta_type == "pushback" and 0.0 < d.diff_ratio <= 0.6 else 0,
            -abs(d.diff_ratio - 0.15),
        ),
        reverse=True,
    )
    compact: list[dict] = []
    for d in ranked[:limit]:
        item = d.model_dump()
        item["before_text"] = item["before_text"][:600]
        item["after_text"] = item["after_text"][:600]
        item["final_text"] = item["final_text"][:600]
        item["comment_text"] = item["comment_text"][:400]
        compact.append(item)
    return compact


def normalize_drive_url(source_file: str) -> str:
    """Normalize a Drive URL, gdrive://<id>, or drive:<id> reference to a web URL."""
    raw = source_file.strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        return raw
    if raw.startswith("gdrive://"):
        fid = raw[len("gdrive://") :].strip("/")
        return f"https://drive.google.com/file/d/{fid}/view" if fid else ""
    if raw.startswith("drive:"):
        fid = raw[len("drive:") :].strip()
        return f"https://drive.google.com/file/d/{fid}/view" if fid else ""
    return raw


def best_triplet_source_file(triplet: DealTriplet) -> str:
    """Pick the best clickable Drive URL (or local path fallback) for a DealTriplet."""
    candidates: list[DealFile] = []
    if triplet.final_file is not None:
        candidates.append(triplet.final_file)
    candidates.extend(reversed(triplet.negotiation_rounds))
    if triplet.initial_file is not None:
        candidates.append(triplet.initial_file)
    candidates.extend(triplet.addenda)

    for c in candidates:
        url = normalize_drive_url(c.source_url)
        if url.startswith(("http://", "https://")):
            return url
        if c.drive_file_id:
            return f"https://drive.google.com/file/d/{c.drive_file_id}/view"

    for c in candidates:
        if c.path:
            return c.path
    return ""


def enrich_playbook_precedent_links(
    playbook: Playbook,
    triplets: Iterable[DealTriplet],
) -> tuple[Playbook, int]:
    """Attach clickable Drive URLs (or source paths) to PrecedentRef.source_file."""
    updated: Playbook = playbook.model_copy(deep=True)
    deal_sources: dict[str, str] = {}
    for t in triplets:
        if t.paper_type == "template":
            continue
        src = best_triplet_source_file(t)
        if src:
            deal_sources[t.deal_name.strip().lower()] = src

    updated_count = 0
    for rule in updated.rules:
        for prec in rule.precedents:
            key = prec.deal_id.strip().lower()
            matched_src = deal_sources.get(key, "")
            if not matched_src and key:
                matches = [
                    src
                    for dname, src in deal_sources.items()
                    if dname and (key.startswith(dname) or dname.startswith(key) or dname in key)
                ]
                if len(matches) == 1:
                    matched_src = matches[0]

            if not matched_src:
                continue

            cur = normalize_drive_url(prec.source_file)
            is_new_http = matched_src.startswith(("http://", "https://"))
            cur_is_http = cur.startswith(("http://", "https://"))
            if (is_new_http and matched_src != cur) or (not cur_is_http and not cur):
                prec.source_file = matched_src
                updated_count += 1

    return updated, updated_count


def merge_playbooks(
    base: Playbook,
    incremental: Playbook,
    *,
    merge_fallbacks: bool = True,
    overwrite_baseline_language: bool = True,
) -> Playbook:
    """Incrementally merge newly mined rules/precedents without clobbering locked/approved rules."""
    merged: Playbook = base.model_copy(deep=True)
    by_id = {r.clause_id: r for r in merged.rules}

    for inc_rule in incremental.rules:
        existing = by_id.get(inc_rule.clause_id)
        if existing is None:
            new_copy = inc_rule.model_copy(deep=True)
            merged.rules.append(new_copy)
            by_id[new_copy.clause_id] = new_copy
            continue

        # Merge precedents regardless of lock_state (pure factual citations).
        prec_by_key: dict[tuple[str, str], int] = {
            (p.deal_id.strip().lower(), p.quote.strip()[:80].lower()): idx
            for idx, p in enumerate(existing.precedents)
        }
        for p in inc_rule.precedents:
            pkey = (p.deal_id.strip().lower(), p.quote.strip()[:80].lower())
            if pkey not in prec_by_key:
                prec_by_key[pkey] = len(existing.precedents)
                existing.precedents.append(p.model_copy(deep=True))
            else:
                cur_p = existing.precedents[prec_by_key[pkey]]
                new_src = normalize_drive_url(p.source_file)
                cur_src = normalize_drive_url(cur_p.source_file)
                if new_src.startswith(("http://", "https://")) and not cur_src.startswith(
                    ("http://", "https://")
                ):
                    cur_p.source_file = new_src

        if existing.lock_state != "locked":
            ex_keys = {
                (ex.before_span.strip()[:80], ex.after_span.strip()[:80])
                for ex in existing.surgical_exemplars
            }
            for ex in inc_rule.surgical_exemplars:
                ekey = (ex.before_span.strip()[:80], ex.after_span.strip()[:80])
                if ekey not in ex_keys:
                    ex_keys.add(ekey)
                    existing.surgical_exemplars.append(ex.model_copy(deep=True))

            if merge_fallbacks:
                band_keys = {
                    (b.condition.strip().lower(), b.position.strip().lower())
                    for b in existing.acceptable_range
                }
                for b in inc_rule.acceptable_range:
                    bkey = (b.condition.strip().lower(), b.position.strip().lower())
                    if bkey not in band_keys:
                        band_keys.add(bkey)
                        existing.acceptable_range.append(b.model_copy(deep=True))

            is_baseline_lang = (
                existing.metadata.get("standard_language_source") == "cold_start_baseline"
            )
            if inc_rule.standard_language.strip() and (
                not existing.standard_language.strip()
                or (overwrite_baseline_language and is_baseline_lang)
            ):
                existing.standard_language = inc_rule.standard_language
                existing.metadata["standard_language_source"] = inc_rule.metadata.get(
                    "standard_language_source", "mined_corpus"
                )

    merged.updated_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return merged


def mine_playbook(
    triplets: list[DealTriplet],
    llm_client: LLMClient,
    *,
    our_role: str = "vendor",
    our_authors: set[str] | None = None,
    exclude_deals: set[str] | None = None,
    playbook_name: str = "Rulebook Living Playbook",
    template_doc: DocumentTree | None = None,
    include_all_comments: bool = False,
) -> Playbook:
    """Distill negotiation trajectories into a structured, human-editable Living Playbook."""
    excluded_norm = {d.strip().lower() for d in exclude_deals} if exclude_deals else set()
    active_triplets = [t for t in triplets if t.deal_name.strip().lower() not in excluded_norm]
    resolved_authors: set[str] | None = (
        our_authors if our_authors is not None else auto_detect_internal_authors(active_triplets)
    )
    if resolved_authors == set():
        resolved_authors = None

    template_profiles: list[TemplateProfile] = []
    first_template_doc: DocumentTree | None = None
    for t in active_triplets:
        if t.paper_type != "template":
            continue
        t_file = (
            t.initial_file
            or (t.negotiation_rounds[0] if t.negotiation_rounds else None)
            or t.final_file
        )
        if t_file is not None:
            if first_template_doc is None:
                first_template_doc = parse_document(t_file.path)
            template_profiles.append(
                build_template_profile(
                    t_file.path,
                    name=t.deal_name,
                    our_role="customer" if our_role == "customer" else "vendor",
                )
            )

    deltas = extract_trajectories(
        active_triplets,
        our_authors=resolved_authors,
        template_doc=template_doc or first_template_doc,
        include_all_comments=include_all_comments,
    )
    if not deltas and template_profiles:
        return seed_playbook_from_template(
            template_profiles[0],
            llm_client,
            playbook_name=playbook_name,
        )

    by_topic: dict[str, list[TrajectoryDelta]] = {}
    for d in deltas:
        by_topic.setdefault(d.clause_topic, []).append(d)

    all_rules: list[PlaybookRule] = []
    system_prompt = (
        "You are a senior B2B commercial counsel distilling a structured, machine-executable "
        "contract negotiation playbook from historical negotiation deltas (initial -> redline -> final).\n"
        f"Our party role is: {our_role}.\n"
        "For each clause topic provided, synthesize ONE PlaybookRule with:\n"
        "- clause_id (exact topic slug provided as key)\n"
        "- title\n"
        "- preferred_position (our ideal opening/standard position)\n"
        "- acceptable_range (conditional fallback bands learned from concessions, never treating "
        "rare high-tier concessions as universal defaults)\n"
        "- walk_away_red_lines (positions we never accept)\n"
        "- favorable_direction (plain-English description of what makes a counterparty clause MORE favorable to us than standard, so we leave it untouched)\n"
        "- surgical_exemplars (up to 3 minimal before_span -> after_span pairs)\n"
        "- precedents (deal_id, plain-English clause_heading like 'Payment Terms', date like 'Jan 2025', "
        "outcome, 1-sentence plain-English summary of what we pushed back on and where we landed, and short quote - "
        "NEVER use section sign symbols or em-dashes in summaries)\n"
        "Comments may include threaded replies, [resolved] tags, and both internal and counterparty authors; "
        "use comment_text and author to distinguish counterparty objections from our approved fallback conditions "
        "and internal rationale.\n"
        "Return strict JSON matching the schema."
    )

    # Batch topics (up to 4 topics per LLM call) to stay comfortably inside context limits.
    topics = [t for t in by_topic if t != "general"] or list(by_topic.keys())
    batch_size = 4
    for i in range(0, len(topics), batch_size):
        batch_topics = topics[i : i + batch_size]
        payload = {topic: _prioritize_deltas(by_topic[topic], limit=10) for topic in batch_topics}
        user_prompt = (
            "Distill PlaybookRules for these clause topics from the extracted negotiation deltas:\n"
            + json.dumps(payload, indent=2)
        )
        parsed = llm_client.complete_json(system_prompt, user_prompt, _MinedRulesResponse)
        for rule in parsed.rules:
            rule.our_role = "customer" if our_role == "customer" else "vendor"
            all_rules.append(rule)

    pb = Playbook(
        name=playbook_name,
        our_role="customer" if our_role == "customer" else "vendor",
        updated_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        rules=all_rules,
    )
    for tpl in template_profiles:
        pb = enrich_playbook_with_template(pb, tpl)
    pb, _ = enrich_playbook_precedent_links(pb, active_triplets)
    return pb
