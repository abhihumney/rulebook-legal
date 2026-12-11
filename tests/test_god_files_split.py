"""WC-42: the four former god files stay split and under the size ceiling.

``redline_agent.py`` keeps ``review_document`` plus re-exports,
``api/server.py`` keeps ``create_app`` assembly, ``cli.py`` keeps Typer
assembly, and the Word page keeps composition over its hook/component.
Behavior is covered by the existing suites; this guard pins the file
shape so the split cannot silently regrow.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

FORMER_GOD_FILES = (
    "src/rulebook/review/redline_agent.py",
    "src/rulebook/api/server.py",
    "src/rulebook/cli.py",
    "web/src/app/word/page.tsx",
)

SPLIT_MODULES = (
    "src/rulebook/review/redline_constants.py",
    "src/rulebook/review/redline_schemas.py",
    "src/rulebook/review/redline_matching.py",
    "src/rulebook/review/redline_text.py",
    "src/rulebook/review/redline_company.py",
    "src/rulebook/review/redline_invariants.py",
    "src/rulebook/review/redline_readability.py",
    "src/rulebook/review/redline_cross_section.py",
    "src/rulebook/review/redline_triage.py",
    "src/rulebook/api/context.py",
    "src/rulebook/api/helpers.py",
    "src/rulebook/api/routers/overview.py",
    "src/rulebook/api/routers/reviews.py",
    "src/rulebook/api/routers/playbook.py",
    "src/rulebook/api/routers/templates.py",
    "src/rulebook/api/routers/prs.py",
    "src/rulebook/api/routers/onboarding.py",
    "src/rulebook/commands/corpus.py",
    "src/rulebook/commands/review.py",
    "src/rulebook/commands/playbook.py",
    "src/rulebook/commands/drive.py",
    "src/rulebook/commands/serve.py",
    "web/src/components/word/useWordTaskpane.ts",
    "web/src/components/word/WordWorkbenchNode.tsx",
    "web/src/lib/wordWorkbench.ts",
)


def _line_count(relative: str) -> int:
    return len((REPO_ROOT / relative).read_text(encoding="utf-8").splitlines())


def test_former_god_files_are_under_1500_lines() -> None:
    for relative in FORMER_GOD_FILES:
        assert _line_count(relative) < 1500, relative


def test_no_source_file_exceeds_1500_lines() -> None:
    offenders = []
    for base, pattern in ((REPO_ROOT / "src", "*.py"), (REPO_ROOT / "web" / "src", "*.tsx")):
        for path in sorted(base.rglob(pattern)):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            count = len(path.read_text(encoding="utf-8").splitlines())
            if count >= 1500:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: {count}")
    for path in sorted((REPO_ROOT / "web" / "src").rglob("*.ts")):
        if "node_modules" in path.parts:
            continue
        count = len(path.read_text(encoding="utf-8").splitlines())
        if count >= 1500:
            offenders.append(f"{path.relative_to(REPO_ROOT)}: {count}")
    assert offenders == []


def test_split_modules_exist() -> None:
    for relative in SPLIT_MODULES:
        assert (REPO_ROOT / relative).exists(), relative


def test_api_facade_still_serves_all_route_groups(tmp_path) -> None:
    from fastapi.testclient import TestClient

    from rulebook.api.server import create_app

    app = create_app(
        playbook_path=tmp_path / "playbook.yaml",
        db_path=tmp_path / "rulebook.db",
        uploads_dir=tmp_path / "uploads",
    )
    client = TestClient(app)
    for expected in (
        "/healthz",
        "/api/overview",
        "/api/reviews",
        "/api/playbook",
        "/api/templates",
        "/api/prs",
        "/api/onboarding/profile",
    ):
        response = client.get(expected)
        assert response.status_code == 200, (expected, response.status_code)


def test_redline_facade_still_exports_gate_helpers() -> None:
    from rulebook.review import redline_agent

    for name in (
        "review_document",
        "_verify_numeric_and_logical_invariants",
        "_is_mid_sentence_split",
        "_resolve_cross_section_contradictions",
        "_semantic_route_document",
    ):
        assert callable(getattr(redline_agent, name)), name


def test_word_page_composes_hook_and_workbench_component() -> None:
    page = (REPO_ROOT / "web" / "src" / "app" / "word" / "page.tsx").read_text(encoding="utf-8")
    assert "useWordTaskpane()" in page
    assert "<WordWorkbenchNode" in page
    hook = (REPO_ROOT / "web" / "src" / "components" / "word" / "useWordTaskpane.ts").read_text(
        encoding="utf-8"
    )
    assert "export function useWordTaskpane" in hook
    lib = (REPO_ROOT / "web" / "src" / "lib" / "wordWorkbench.ts").read_text(encoding="utf-8")
    assert "export function groupRecordsIntoWorkbenchItems" in lib
