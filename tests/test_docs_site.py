"""WC-32: the docs site is MkDocs Material and stays in sync with the code.

These guards pin the published structure (``mkdocs.yml`` nav, the
required pages, the GitHub Pages workflow, and the ``[project.urls]``
Documentation URL) and check the prose against the sources of truth it
describes: the Typer command tree, the FastAPI routes, the Pydantic
Playbook models, and ``.env.example``. The strict MkDocs build itself
runs in ``.github/workflows/docs.yml``; no test here needs MkDocs
installed.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import yaml

from rulebook.cli import app
from rulebook.models import FallbackBand, Playbook, PlaybookRule

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://getrulebook.github.io/rulebook-legal/"
INTERNAL_DOCS = ("WORLD_CLASS_PLAN.md", "HANDOVER.md", "IMPLEMENTATION_PLAN.md")


class _DocsSafeLoader(yaml.SafeLoader):
    """SafeLoader that reads MkDocs python/name tags as plain strings.

    ``mkdocs.yml`` uses ``!!python/name:`` only to reference the
    Mermaid fence formatter; guard tests must never construct Python
    objects from config, so the tag is read as its dotted-name text.
    """


def _construct_python_name(loader: yaml.SafeLoader, suffix: str, node: Any) -> str:
    return suffix


_DocsSafeLoader.add_multi_constructor("tag:yaml.org,2002:python/name:", _construct_python_name)


def _load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=_DocsSafeLoader)
    assert isinstance(data, dict)
    return data


def _nav_files(nav: Any) -> list[str]:
    files: list[str] = []
    if isinstance(nav, list):
        for item in nav:
            files.extend(_nav_files(item))
    elif isinstance(nav, dict):
        for value in nav.values():
            if isinstance(value, str):
                files.append(value)
            else:
                files.extend(_nav_files(value))
    return files


def _page(name: str) -> str:
    return (REPO_ROOT / "docs" / name).read_text(encoding="utf-8")


def test_mkdocs_config_publishes_the_site_root() -> None:
    config = _load_yaml(REPO_ROOT / "mkdocs.yml")
    assert config["site_url"] == SITE_URL
    assert config["repo_url"] == "https://github.com/getrulebook/rulebook-legal"
    assert config["docs_dir"] == "docs"
    assert config["theme"]["name"] == "material"
    excluded = config["exclude_docs"]
    for name in INTERNAL_DOCS:
        assert name in excluded
        # Excluded from the site, but still tracked in the repo.
        assert (REPO_ROOT / "docs" / name).exists()


def test_nav_covers_required_structure_and_files_exist() -> None:
    config = _load_yaml(REPO_ROOT / "mkdocs.yml")
    files = _nav_files(config["nav"])
    required = {
        "index.md",
        "quickstart.md",
        "concepts.md",
        "architecture.md",
        "cli.md",
        "api.md",
        "playbook-schema.md",
        "providers-and-privacy.md",
        "PRIVACY_AND_SECURITY.md",
        "google-drive.md",
        "word-addin.md",
        "deployment.md",
        "compatibility.md",
        "accessibility.md",
        "internationalization.md",
        "sustainability.md",
        "PILOT_PROTOCOL.md",
        "troubleshooting.md",
        "faq.md",
        "RELEASING.md",
        "adr/README.md",
        "adr/0001-sqlite-store-and-scaling-ceiling.md",
        "adr/0002-in-memory-review-jobs.md",
        "adr/0003-thread-locked-playbook-writes.md",
        "adr/0004-byo-llm-provider-abstraction.md",
        "adr/0005-openrouter-zdr-default.md",
        "adr/0006-privacy-boundary-local-corpora.md",
        "adr/0007-shared-api-key-authentication.md",
        "adr/0008-database-future-and-postgres-trigger.md",
        "adr/0009-versioned-sqlite-schema-migrations.md",
    }
    assert required <= set(files)
    assert len(files) == len(set(files))
    for name in files:
        assert (REPO_ROOT / "docs" / name).exists(), name


def test_quickstart_covers_all_three_install_paths() -> None:
    text = _page("quickstart.md")
    for needle in ("docker compose up --build", "uv sync", "pipx install rulebook-legal"):
        assert needle in text


def test_cli_page_lists_every_typer_command() -> None:
    names = {cmd.name for cmd in app.registered_commands if cmd.name}
    names.update(grp.name for grp in app.registered_groups if grp.name)
    text = _page("cli.md")
    for name in sorted(names):
        assert f"`{name}`" in text or f"rulebook {name}" in text, name
    for sub in (
        "pr list",
        "pr approve",
        "pr dismiss",
        "pr consolidate",
        "pr revert",
        "template add",
        "template list",
        "template remove",
        "template init-playbook",
        "drive init",
        "drive status",
        "drive sync",
        "drive watch",
    ):
        assert sub in text, sub


def test_api_page_lists_every_fastapi_route() -> None:
    # WC-42: routes live in the per-resource router modules under api/routers/,
    # so the guard reads the whole api package, not only the create_app facade.
    api_source = "\n".join(
        page.read_text(encoding="utf-8")
        for page in sorted((REPO_ROOT / "src" / "rulebook" / "api").rglob("*.py"))
    )
    routes = set(re.findall(r'@[a-z]+\.(?:get|post|put|patch|delete)\("([^"]+)"', api_source))
    assert len(routes) >= 20
    text = _page("api.md")
    for route in sorted(routes):
        assert route in text, route
    assert "8000/docs" in text


def test_playbook_schema_page_matches_models() -> None:
    text = _page("playbook-schema.md")
    for model in (Playbook, PlaybookRule, FallbackBand):
        for field in model.model_fields:
            assert f"`{field}`" in text, f"{model.__name__}.{field}"


def test_providers_page_covers_env_example_keys() -> None:
    env_keys = set(
        re.findall(
            r"^([A-Z][A-Z0-9_]+)=",
            (REPO_ROOT / ".env.example").read_text(encoding="utf-8"),
            flags=re.MULTILINE,
        )
    )
    provider_keys = {
        "RULEBOOK_PROVIDER",
        "RULEBOOK_MODEL",
        "RULEBOOK_TRIAGE_MODEL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_ZDR",
        "RULEBOOK_REASONING_EFFORT",
        "RULEBOOK_OPENROUTER_MAX_TOKENS",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "OLLAMA_BASE_URL",
    }
    assert provider_keys <= env_keys
    text = _page("providers-and-privacy.md")
    for key in sorted(provider_keys):
        assert key in text, key


def test_project_urls_documentation_is_the_docs_site() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    urls = pyproject["project"]["urls"]
    assert urls["Documentation"] == SITE_URL
    assert urls["Repository"] == "https://github.com/getrulebook/rulebook-legal"
    docs_extra = pyproject["project"]["optional-dependencies"]["docs"]
    assert any(str(dep).startswith("mkdocs-material") for dep in docs_extra)


def test_docs_workflow_builds_strict_and_deploys_main_only() -> None:
    workflow = _load_yaml(REPO_ROOT / ".github" / "workflows" / "docs.yml")
    # PyYAML parses the `on:` key as boolean True (YAML 1.1).
    triggers = workflow.get(True) or workflow.get("on")
    assert set(triggers) == {"push", "pull_request", "workflow_dispatch"}
    assert triggers["push"]["branches"] == ["main"]
    assert triggers["pull_request"]["branches"] == ["main"]
    jobs = workflow["jobs"]
    build_steps = jobs["build"]["steps"]
    run_commands = " ".join(step.get("run", "") for step in build_steps)
    assert "mkdocs build --strict" in run_commands
    deploy = jobs["deploy"]
    assert deploy["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    assert deploy["needs"] == "build"
    assert deploy["permissions"] == {"pages": "write", "id-token": "write"}
    assert workflow["permissions"] == {"contents": "read"}
    for job in jobs.values():
        for step in job["steps"]:
            uses = step.get("uses")
            if uses:
                ref = uses.rsplit("@", 1)[-1]
                assert re.fullmatch(r"[0-9a-f]{40}", ref), uses


def test_new_docs_pages_have_no_em_dash_or_broken_relative_links() -> None:
    new_pages = [
        "index.md",
        "quickstart.md",
        "concepts.md",
        "architecture.md",
        "cli.md",
        "api.md",
        "playbook-schema.md",
        "providers-and-privacy.md",
        "google-drive.md",
        "word-addin.md",
        "deployment.md",
        "compatibility.md",
        "accessibility.md",
        "internationalization.md",
        "sustainability.md",
        "PILOT_PROTOCOL.md",
        "troubleshooting.md",
        "faq.md",
        "adr/README.md",
        "adr/0001-sqlite-store-and-scaling-ceiling.md",
        "adr/0002-in-memory-review-jobs.md",
        "adr/0003-thread-locked-playbook-writes.md",
        "adr/0004-byo-llm-provider-abstraction.md",
        "adr/0005-openrouter-zdr-default.md",
        "adr/0006-privacy-boundary-local-corpora.md",
        "adr/0007-shared-api-key-authentication.md",
        "adr/0008-database-future-and-postgres-trigger.md",
        "adr/0009-versioned-sqlite-schema-migrations.md",
    ]
    assert "\u2014" not in (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    for name in new_pages:
        text = _page(name)
        assert "\u2014" not in text, name
        for target in re.findall(r"\]\(([^)]+)\)", text):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            file_part = target.split("#", 1)[0]
            if file_part:
                assert ((REPO_ROOT / "docs" / name).parent / file_part).exists(), (name, target)


def test_architecture_page_covers_surfaces_core_outputs_and_limits() -> None:
    text = _page("architecture.md")
    # One Mermaid diagram with the three layers named on the item.
    assert "```mermaid" in text
    assert "flowchart" in text
    for needle in (
        "Next.js web",
        "Word taskpane",
        "Typer CLI",
        "Drive watch",
        "FastAPI",
        "OOXML parser",
        "Redline agent",
        "BYO-LLM client",
        "Playbook store",
        "SQLite",
        "Track Changes",
        "Sanitizer",
        "Playbook PRs",
    ):
        assert needle in text, needle
    # Honest known-limits note (WC-32a): the three single-instance facts.
    for needle in (
        "Single-instance SQLite",
        "In-memory job registry",
        "Thread-locked Playbook writes",
        "playbook_lock",
    ):
        assert needle in text, needle
    # Source paths named on the page must exist, so the map cannot drift.
    for needle in (
        "src/rulebook/api/server.py",
        "src/rulebook/ooxml/parser.py",
        "src/rulebook/review/redline_agent.py",
        "src/rulebook/llm/client.py",
        "src/rulebook/playbook/store.py",
        "src/rulebook/ooxml/redliner.py",
        "src/rulebook/ooxml/sanitizer.py",
        "src/rulebook/playbook/pr_engine.py",
        "src/rulebook/drive/sync.py",
        "src/rulebook/cli.py",
    ):
        assert needle in text, needle
        assert (REPO_ROOT / needle).exists(), needle
    # The job registry and write lock the page describes still exist
    # (WC-42: they now live on ApiContext in api/context.py).
    api_source = "\n".join(
        page.read_text(encoding="utf-8")
        for page in sorted((REPO_ROOT / "src" / "rulebook" / "api").rglob("*.py"))
    )
    assert "jobs: dict[str, dict[str, Any]]" in api_source
    assert "playbook_lock: threading.Lock" in api_source
    # Mermaid rendering is enabled for the docs build.
    config = _load_yaml(REPO_ROOT / "mkdocs.yml")
    fences = str(config["markdown_extensions"])
    assert "mermaid" in fences


def test_compatibility_page_matches_pinned_versions_and_honest_statuses() -> None:
    text = _page("compatibility.md")
    # Every surface named on WC-32b is covered.
    for needle in (
        "Word for the Web",
        "Word for Mac",
        "Microsoft 365",
        "Office 2021",
        "Office 2024",
        "Chrome",
        "Edge, Firefox, Safari",
        "Python",
        "3.12",
        "3.13",
        "3.14",
        "Node.js",
        "pnpm",
        "LibreOffice",
        "Google Docs",
        "PDF redlining output",
    ):
        assert needle in text, needle
    # The pinned runtime versions agree with the sources of truth.
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["requires-python"] == ">=3.12"
    workflow = _load_yaml(REPO_ROOT / ".github" / "workflows" / "ci.yml")
    jobs = workflow["jobs"]
    matrix = jobs["python"]["strategy"]["matrix"]["python-version"]
    assert matrix == ["3.12", "3.13", "3.14"]
    for version in matrix:
        assert version in text, version
    python_rows = {
        parts[2].strip(): parts[3].strip()
        for line in text.splitlines()
        if line.startswith("| Python |")
        for parts in [line.split("|")]
    }
    for version in matrix:
        assert python_rows.get(version) == "CI-verified", version
    web_steps = jobs["web"]["steps"]
    pnpm_pin = next(
        step["with"]["version"] for step in web_steps if "pnpm/action-setup" in step.get("uses", "")
    )
    node_pin = next(
        step["with"]["node-version"] for step in web_steps if "setup-node" in step.get("uses", "")
    )
    assert pnpm_pin in text
    assert f"Node.js | {node_pin} |" in text
    # Honest status taxonomy: untested rows never imply support.
    for status in ("CI-verified", "Documented path", "Untested", "Not supported"):
        assert status in text, status

    def _line(fragment: str) -> str:
        return next(line for line in text.splitlines() if fragment in line)

    assert "Untested" in _line("Office 2021")
    assert "Untested" in _line("Edge, Firefox, Safari")
    assert "Not supported" in _line("LibreOffice")
    assert "Not supported" in _line("Google Docs")
    assert "Not supported" in _line("PDF redlining output")


def test_accessibility_page_states_target_scope_and_limits() -> None:
    text = _page("accessibility.md")
    for needle in (
        "WCAG 2.1 level AA",
        "axe-core",
        "web/e2e/accessibility.spec.ts",
        "Known limits",
        "Office.js cannot run headless",
    ):
        assert needle in text, needle
    home = _page("index.md")
    assert "(accessibility.md)" in home


def test_readme_links_the_docs_site() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert SITE_URL in readme
