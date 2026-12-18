"""WC-23/WC-25: the README trust block and the privacy threat model.

The README carries a short legal and privacy trust block near the top, and
``docs/PRIVACY_AND_SECURITY.md`` is the fuller threat model it links to.
These guards keep the required disclosures (not legal advice, per-provider
destinations, local storage and deletion, no-auth localhost warning) from
being edited away, and keep the relative links between the two documents
resolving to files that exist.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"
PRIVACY_DOC = REPO_ROOT / "docs" / "PRIVACY_AND_SECURITY.md"

LINK_RE = re.compile(r"\]\(([^)]+)\)")


def _readme() -> str:
    return README.read_text(encoding="utf-8")


def _trust_block() -> str:
    readme = _readme()
    start = readme.index("## Legal and privacy: read this first")
    end = readme.index("## Why Rulebook?")
    return readme[start:end]


def test_trust_block_sits_near_top_of_readme() -> None:
    readme = _readme()
    block_at = readme.index("## Legal and privacy: read this first")
    assert block_at < readme.index("## Why Rulebook?")
    assert block_at < readme.index("## 4-Step Getting Started")


def test_trust_block_states_not_legal_advice_and_lawyer_review() -> None:
    block = _trust_block().lower()
    assert "not legal advice" in block
    assert "lawyer must review every redline" in block


def test_trust_block_covers_each_provider_destination() -> None:
    block = _trust_block()
    for needle in (
        "OPENROUTER_ZDR=true",
        "OPENROUTER_ZDR=false",
        "data_collection",
        "Anthropic",
        "OpenAI",
        "Gemini",
        "OLLAMA_BASE_URL",
        "http://localhost:11434",
    ):
        assert needle in block, needle
    assert "fully local only if" in block


def test_trust_block_covers_storage_deletion_and_no_auth() -> None:
    block = _trust_block()
    for needle in (
        "runs/rulebook.db",
        "runs/web_uploads",
        "playbook.yaml",
        "/data/rulebook.db",
        "docker compose down -v",
        "no built-in per-user authentication",
        "RULEBOOK_API_KEY",
        "127.0.0.1",
    ):
        assert needle in block, needle


def test_readme_links_privacy_doc_and_it_exists() -> None:
    assert "docs/PRIVACY_AND_SECURITY.md" in _readme()
    assert PRIVACY_DOC.exists()


def test_privacy_doc_covers_assets_boundaries_controls_and_gaps() -> None:
    doc = PRIVACY_DOC.read_text(encoding="utf-8")
    for heading in (
        "## Assets",
        "## Trust boundaries",
        "## Controls that exist today",
        "## Known gaps",
    ):
        assert heading in doc, heading
    for needle in ("WC-16", "WC-17", "WC-33", "WC-34", "WC-35", "[INTERNAL]"):
        assert needle in doc, needle


def test_privacy_doc_documents_review_deletion() -> None:
    doc = PRIVACY_DOC.read_text(encoding="utf-8")
    assert "DELETE /api/reviews/{run_id}" in doc
    assert "need the manual purge below" not in doc
    assert "Deletion is still manual for review runs" not in doc
    for needle in (
        "uploaded contract",
        "generated files",
        "manifest row",
        "ready-doc copies",
        "feedback_<run_id>",
        "feedback_items",
        "Playbook PRs",
        "-wal",
        "-shm",
        "docker compose down -v",
    ):
        assert needle in doc, needle


def test_relative_markdown_links_in_trust_docs_resolve() -> None:
    for source in (README, PRIVACY_DOC):
        text = source.read_text(encoding="utf-8")
        for target in LINK_RE.findall(text):
            if target.startswith(("http://", "https://", "#")):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            resolved = (source.parent / path_part).resolve()
            assert resolved.exists(), f"{source.name} links to missing {target}"


def test_trust_docs_have_no_em_dash() -> None:
    for source in (README, PRIVACY_DOC):
        assert "\u2014" not in source.read_text(encoding="utf-8"), source.name
