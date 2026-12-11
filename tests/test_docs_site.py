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
SITE_URL = "https://abhihumney.github.io/rulebook-legal/"
INTERNAL_DOCS = ("WORLD_CLASS_PLAN.md", "HANDOVER.md", "IMPLEMENTATION_PLAN.md")


def _load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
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
    assert config["repo_url"] == "https://github.com/abhihumney/rulebook-legal"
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
        "cli.md",
        "api.md",
        "playbook-schema.md",
        "providers-and-privacy.md",
        "PRIVACY_AND_SECURITY.md",
        "google-drive.md",
        "word-addin.md",
        "deployment.md",
        "troubleshooting.md",
        "faq.md",
        "RELEASING.md",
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
    server = (REPO_ROOT / "src" / "rulebook" / "api" / "server.py").read_text(encoding="utf-8")
    routes = set(re.findall(r'@api\.(?:get|post|put|patch|delete)\("([^"]+)"', server))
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
    assert urls["Repository"] == "https://github.com/abhihumney/rulebook-legal"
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
        "cli.md",
        "api.md",
        "playbook-schema.md",
        "providers-and-privacy.md",
        "google-drive.md",
        "word-addin.md",
        "deployment.md",
        "troubleshooting.md",
        "faq.md",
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
                assert (REPO_ROOT / "docs" / file_part).exists(), (name, target)


def test_readme_links_the_docs_site() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert SITE_URL in readme
