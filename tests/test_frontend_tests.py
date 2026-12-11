"""WC-37: frontend unit tests and the browser smoke test are wired up.

Vitest covers the pure web logic (wordDiff, wordBridge helpers, format,
wordWorkbench grouping helpers, and the api client helpers) at $0. One
Playwright Chromium smoke spec
renders the dashboard with the API mocked at the network layer, so CI
stays LLM-free. Office.js cannot run headless, so the Word bridge stays
unit-tested here and in ``tests/test_word_addin.py`` from the Python side.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB = REPO_ROOT / "web"


def _read(relpath: str) -> str:
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


def _package_json() -> dict:
    return json.loads(_read("web/package.json"))


def test_package_scripts_run_vitest_and_playwright() -> None:
    package = _package_json()
    assert package["scripts"]["test"] == "vitest run"
    assert package["scripts"]["test:e2e"] == "playwright test"
    assert "vitest" in package["devDependencies"]
    assert "@playwright/test" in package["devDependencies"]


def test_vitest_config_and_unit_files_cover_the_pure_logic_modules() -> None:
    config = _read("web/vitest.config.mts")
    assert "src/**/*.test.ts" in config
    assert 'environment: "node"' in config
    for module in ("wordDiff", "wordBridge", "format", "wordWorkbench"):
        test_text = _read(f"web/src/lib/{module}.test.ts")
        assert f'from "./{module}"' in test_text, module


def test_playwright_config_targets_chromium_and_a_built_server() -> None:
    config = _read("web/playwright.config.ts")
    assert 'testDir: "./e2e"' in config
    assert "chromium" in config
    assert "next start -p 3100" in config
    assert "127.0.0.1:3100" in config


def test_smoke_spec_mocks_the_api_and_uses_the_synthetic_sample() -> None:
    spec = _read("web/e2e/smoke.spec.ts")
    # The API is mocked in the browser, never a live backend or LLM.
    assert "page.route" in spec
    assert "/api/reviews/estimate" in spec
    assert "No Playwright mock for" in spec
    # Onboarding redirect, estimate flow, and playbook rendering.
    assert "redirects to onboarding on an empty database" in spec
    assert "uploads the synthetic sample" in spec
    assert "renders playbook rules on the playbook page" in spec
    # The tracked synthetic sample, not a generated or real contract file.
    assert "Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx" in spec
    assert "OPENROUTER" not in spec
    assert (WEB / "e2e" / "smoke.spec.ts").exists()


def test_ci_web_job_runs_unit_and_smoke_after_build() -> None:
    workflow = yaml.safe_load(_read(".github/workflows/ci.yml"))
    steps = workflow["jobs"]["web"]["steps"]
    run_commands = [step.get("run", "") for step in steps]
    assert "pnpm run test" in run_commands
    assert "pnpm exec playwright install --with-deps chromium" in run_commands
    assert "pnpm run test:e2e" in run_commands
    assert run_commands.index("pnpm run lint") < run_commands.index("pnpm run test")
    assert run_commands.index("pnpm run test") < run_commands.index("pnpm exec tsc --noEmit")
    assert run_commands.index("pnpm build") < run_commands.index("pnpm run test:e2e")


def test_playwright_outputs_are_ignored_everywhere() -> None:
    gitignore = _read(".gitignore")
    assert "web/test-results/" in gitignore
    assert "web/playwright-report/" in gitignore
    eslint = _read("web/eslint.config.mjs")
    assert "test-results/**" in eslint
    assert "playwright-report/**" in eslint
    dockerignore = _read("web/.dockerignore")
    assert "test-results/" in dockerignore
    assert "playwright-report/" in dockerignore


def test_contributing_documents_the_frontend_gates() -> None:
    contributing = _read("CONTRIBUTING.md")
    assert "pnpm run test" in contributing
    assert "pnpm run test:e2e" in contributing
    assert "WC-37" in contributing
