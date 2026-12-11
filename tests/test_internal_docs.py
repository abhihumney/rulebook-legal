"""WC-24: the internal docs stay truthful about public versus pre-public history.

``docs/HANDOVER.md`` is the current-state summary: it must not carry the
pre-public commit hashes or the stale pre-launch gate that predated the
public history starting at ``bbb6b8c``. ``docs/IMPLEMENTATION_PLAN.md`` is
kept as a historical record, so its pre-public hashes stay but must sit
under a banner marking them as pre-public history that does not resolve
on GitHub. ``AGENTS.md`` read-first order must point at the world-class
plan first, then the current state, then the historical record.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HANDOVER = REPO_ROOT / "docs" / "HANDOVER.md"
IMPLEMENTATION_PLAN = REPO_ROOT / "docs" / "IMPLEMENTATION_PLAN.md"
AGENTS = REPO_ROOT / "AGENTS.md"

LINK_RE = re.compile(r"\]\(([^)]+)\)")
HASH_RE = re.compile(r"\b[0-9a-f]{7,40}\b")

PRE_PUBLIC_HASHES = {"eb5fe9c", "20fc1d5", "30d283f"}


def _handover() -> str:
    return HANDOVER.read_text(encoding="utf-8")


def _implementation_plan() -> str:
    return IMPLEMENTATION_PLAN.read_text(encoding="utf-8")


def test_handover_has_no_pre_public_hashes_or_stale_gate() -> None:
    text = _handover()
    for stale in PRE_PUBLIC_HASHES:
        assert stale not in text, stale
    assert "Latest Committed Base" not in text
    assert "(next is WC-20)" not in text
    assert "stays with WC-24" not in text
    assert "tracked as WC-24" not in text


def test_handover_hash_tokens_are_only_the_public_base() -> None:
    assert set(HASH_RE.findall(_handover())) == {"bbb6b8c"}


def test_handover_names_public_base_and_links_the_other_internal_docs() -> None:
    text = _handover()
    assert "bbb6b8c" in text
    assert "v0.2.0-beta" in text
    assert "WORLD_CLASS_PLAN.md" in text
    assert "IMPLEMENTATION_PLAN.md" in text
    assert "pre-public history" in text


def test_implementation_plan_banner_marks_pre_public_history_before_milestones() -> None:
    text = _implementation_plan()
    banner_at = text.index("Historical record (pre-public history)")
    assert banner_at < text.index("## Milestone 1")
    banner = text[banner_at : text.index("## Milestone 1")]
    assert "do not resolve on GitHub" in banner
    assert "bbb6b8c" in banner
    assert "HANDOVER.md" in banner
    assert "WORLD_CLASS_PLAN.md" in banner


def test_implementation_plan_pre_public_hashes_sit_under_the_banner() -> None:
    text = _implementation_plan()
    banner_at = text.index("Historical record (pre-public history)")
    body_hashes = set(HASH_RE.findall(text[text.index("## Milestone 1") :]))
    assert body_hashes == {"20fc1d5", "30d283f"}
    for token in body_hashes:
        assert text.index(token) > banner_at, token


def test_agents_read_first_order_is_plan_then_current_state_then_history() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    world_at = text.index("`docs/WORLD_CLASS_PLAN.md`")
    handover_at = text.index("`docs/HANDOVER.md`")
    implementation_at = text.index("`docs/IMPLEMENTATION_PLAN.md`")
    assert world_at < handover_at < implementation_at
    assert "historical milestone record" in text
    assert "do not resolve on GitHub" in text


def test_handover_referenced_source_paths_exist() -> None:
    for relative in (
        "src/rulebook/playbook/pr_similarity.py",
        "src/rulebook/playbook/pr_engine.py",
        "src/rulebook/review/feedback.py",
        "src/rulebook/api/server.py",
        "src/rulebook/cli.py",
        "src/rulebook/drive/sync.py",
        "web/src/app/prs/page.tsx",
        "web/src/app/word/page.tsx",
        "docs/demo-poster.jpg",
    ):
        assert (REPO_ROOT / relative).exists(), relative


def test_relative_links_in_internal_docs_resolve() -> None:
    for source in (HANDOVER, IMPLEMENTATION_PLAN, AGENTS):
        text = source.read_text(encoding="utf-8")
        for target in LINK_RE.findall(text):
            if target.startswith(("http://", "https://", "#")):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            resolved = (source.parent / path_part).resolve()
            assert resolved.exists(), f"{source.name} links to missing {target}"


def test_internal_docs_have_no_em_dash() -> None:
    for source in (HANDOVER, IMPLEMENTATION_PLAN, AGENTS):
        assert "\u2014" not in source.read_text(encoding="utf-8"), source.name
