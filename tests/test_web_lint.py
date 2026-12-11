"""WC-36: the web lint setup is ESLint flat config, wired into CI.

``next lint`` is removed in Next 16 and deprecated in Next 15, so the
lint script calls ``eslint .`` directly. ``eslint-config-next`` is
pinned to the exact Next version in the lockfile, the CI Web job runs
the lint step, and the formatting decision (ESLint only, no Prettier
gate yet) is documented in CONTRIBUTING.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCKED_NEXT_RE = re.compile(r"^  next@(\d+\.\d+\.\d+):", re.MULTILINE)


def _read(relpath: str) -> str:
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


def _package_json() -> dict:
    return json.loads(_read("web/package.json"))


def test_lint_script_calls_eslint_cli_not_next_lint() -> None:
    package = _package_json()
    assert package["scripts"]["lint"] == "eslint ."
    assert "next lint" not in _read("web/package.json")


def test_eslint_dev_dependencies_match_locked_next() -> None:
    dev_deps = _package_json()["devDependencies"]
    assert dev_deps["eslint"].startswith("^9")
    assert "@eslint/eslintrc" in dev_deps
    locked_next = LOCKED_NEXT_RE.findall(_read("web/pnpm-lock.yaml"))
    assert len(locked_next) == 1
    # The config package is pinned (no range) to the locked Next version.
    assert dev_deps["eslint-config-next"] == locked_next[0]


def test_eslint_flat_config_extends_next_presets_and_ignores_output() -> None:
    config = _read("web/eslint.config.mjs")
    assert "FlatCompat" in config
    assert '"next/core-web-vitals"' in config
    assert '"next/typescript"' in config
    assert '".next/**"' in config
    assert '"next-env.d.ts"' in config


def test_ci_web_job_runs_lint_before_typecheck_and_build() -> None:
    workflow = yaml.safe_load(_read(".github/workflows/ci.yml"))
    steps = workflow["jobs"]["web"]["steps"]
    run_commands = [step.get("run", "") for step in steps]
    assert "pnpm run lint" in run_commands
    assert run_commands.index("pnpm run lint") < run_commands.index("pnpm exec tsc --noEmit")
    assert run_commands.index("pnpm exec tsc --noEmit") < run_commands.index("pnpm build")


def test_security_scan_web_audit_job_configures_no_unused_pnpm_cache() -> None:
    workflow = yaml.safe_load(_read(".github/workflows/security-scan.yml"))
    steps = workflow["jobs"]["web-audit"]["steps"]
    setup_node = [s for s in steps if str(s.get("uses", "")).startswith("actions/setup-node@")]
    assert len(setup_node) == 1
    # The audit job never installs, so a pnpm cache is never populated
    # and the post-job cache save can fail on a missing store path.
    assert "cache" not in setup_node[0].get("with", {})


def test_contributing_documents_lint_gate_and_formatting_decision() -> None:
    contributing = _read("CONTRIBUTING.md")
    assert "pnpm run lint" in contributing
    assert "ESLint only" in contributing
    assert "WC-36" in contributing
