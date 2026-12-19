"""Playbook rule matching and precedent formatting for the redline agent."""

from __future__ import annotations

from rulebook.corpus.trajectory import (
    classify_clause_topics,
)
from rulebook.models import (
    Playbook,
    PlaybookRule,
    PrecedentRef,
)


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
                "comment_note": "negotiation comment",
            }
            parts.append(
                f"{' '.join(label_bits)} ({heading}) - {outcome_map.get(pr.outcome, pr.outcome)}"
            )
    return "; ".join(parts)
