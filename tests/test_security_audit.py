"""WC-18: dependency security audit gate (scripts/security_audit.py).

All audit reports here are synthetic fixtures and the OSV lookup is
injected, so these tests run at $0 with no network access.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_security_audit_module():
    spec = importlib.util.spec_from_file_location(
        "security_audit", REPO_ROOT / "scripts" / "security_audit.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolve annotations through sys.modules[cls.__module__].
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _pip_report(*vulns: dict) -> dict:
    return {
        "dependencies": [
            {"name": "example-pkg", "version": "1.0.0", "vulns": list(vulns)},
        ],
        "fixes": [],
    }


def _fake_fetch(severities: dict[str, str]):
    def fetch(vuln_id: str) -> dict | None:
        severity = severities.get(vuln_id)
        if severity is None:
            return None
        return {"id": vuln_id, "database_specific": {"severity": severity}}

    return fetch


def test_clean_pip_audit_passes_without_lookups() -> None:
    module = _load_security_audit_module()

    def fail_fetch(vuln_id: str) -> dict | None:
        raise AssertionError(f"unexpected OSV lookup for {vuln_id}")

    blocking, warnings = module.evaluate_pip_audit(_pip_report(), fetch_entry=fail_fetch)
    assert blocking == []
    assert warnings == []


def test_duplicate_pip_vulns_are_deduplicated() -> None:
    module = _load_security_audit_module()
    vuln = {
        "id": "PYSEC-2099-1",
        "aliases": ["GHSA-aaaa-bbbb-cccc"],
        "fix_versions": ["1.0.1"],
    }
    report = _pip_report(vuln, dict(vuln))
    vulns = module.collect_pip_vulns(report)
    assert len(vulns) == 1
    assert vulns[0].aliases == ("GHSA-aaaa-bbbb-cccc",)
    assert vulns[0].fix_versions == ("1.0.1",)


def test_critical_pip_vuln_blocks_via_ghsa_alias() -> None:
    module = _load_security_audit_module()
    report = _pip_report(
        {
            "id": "PYSEC-2099-2",
            "aliases": ["CVE-2099-0001", "GHSA-dddd-eeee-ffff"],
            "fix_versions": ["2.0.0"],
        }
    )
    blocking, warnings = module.evaluate_pip_audit(
        report, fetch_entry=_fake_fetch({"GHSA-dddd-eeee-ffff": "CRITICAL"})
    )
    assert warnings == []
    assert len(blocking) == 1
    assert blocking[0].severity == "CRITICAL"
    assert blocking[0].label() == ("CRITICAL example-pkg==1.0.0 PYSEC-2099-2 (fix: 2.0.0)")


def test_non_critical_pip_vulns_warn_only() -> None:
    module = _load_security_audit_module()
    report = _pip_report(
        {"id": "PYSEC-2099-3", "aliases": ["GHSA-gggg-hhhh-iiii"], "fix_versions": []},
        {"id": "PYSEC-2099-4", "aliases": ["GHSA-jjjj-kkkk-llll"], "fix_versions": []},
    )
    fetch = _fake_fetch({"GHSA-gggg-hhhh-iiii": "HIGH", "GHSA-jjjj-kkkk-llll": "MODERATE"})
    blocking, warnings = module.evaluate_pip_audit(report, fetch_entry=fetch)
    assert blocking == []
    assert [finding.severity for finding in warnings] == ["HIGH", "MODERATE"]


def test_pip_vuln_without_severity_blocks_fail_closed() -> None:
    module = _load_security_audit_module()
    report = _pip_report({"id": "PYSEC-2099-5", "aliases": ["CVE-2099-0002"], "fix_versions": []})
    blocking, warnings = module.evaluate_pip_audit(report, fetch_entry=_fake_fetch({}))
    assert warnings == []
    assert len(blocking) == 1
    assert blocking[0].severity == "UNKNOWN"


def _pnpm_report(counts: dict, advisories: dict | None = None) -> dict:
    vulnerabilities = {"info": 0, "low": 0, "moderate": 0, "high": 0, "critical": 0}
    vulnerabilities.update(counts)
    return {
        "advisories": advisories or {},
        "metadata": {"vulnerabilities": vulnerabilities},
    }


def _pnpm_advisory(severity: str) -> dict:
    return {
        "findings": [{"version": "4.17.20"}],
        "id": 111,
        "title": "Synthetic Advisory",
        "module_name": "example-js-pkg",
        "vulnerable_versions": "<4.17.21",
        "patched_versions": ">=4.17.21",
        "severity": severity,
        "github_advisory_id": "GHSA-mmmm-nnnn-oooo",
    }


def test_clean_pnpm_audit_passes() -> None:
    module = _load_security_audit_module()
    blocking, warnings, counts = module.evaluate_pnpm_audit(_pnpm_report({}))
    assert blocking == []
    assert warnings == []
    assert counts["critical"] == 0


def test_pnpm_critical_blocks_and_high_warns() -> None:
    module = _load_security_audit_module()
    report = _pnpm_report(
        {"high": 1, "critical": 1},
        {
            "111": {**_pnpm_advisory("high"), "id": 111},
            "222": {**_pnpm_advisory("critical"), "id": 222},
        },
    )
    blocking, warnings, _counts = module.evaluate_pnpm_audit(report)
    assert [finding.severity for finding in blocking] == ["CRITICAL"]
    assert [finding.severity for finding in warnings] == ["HIGH"]
    assert blocking[0].package == "example-js-pkg"
    assert blocking[0].fix_versions == (">=4.17.21",)


def test_pnpm_high_only_does_not_block() -> None:
    module = _load_security_audit_module()
    report = _pnpm_report({"high": 1}, {"111": _pnpm_advisory("high")})
    blocking, warnings, _counts = module.evaluate_pnpm_audit(report)
    assert blocking == []
    assert len(warnings) == 1


def test_pnpm_critical_count_without_advisory_still_blocks() -> None:
    module = _load_security_audit_module()
    blocking, _warnings, _counts = module.evaluate_pnpm_audit(_pnpm_report({"critical": 2}))
    assert len(blocking) == 1
    assert blocking[0].severity == "CRITICAL"


def test_main_exit_codes_for_web_reports(tmp_path: Path) -> None:
    module = _load_security_audit_module()
    clean = tmp_path / "pnpm-clean.json"
    clean.write_text(json.dumps(_pnpm_report({})), encoding="utf-8")
    assert module.main(["web", str(clean)]) == 0

    critical = tmp_path / "pnpm-critical.json"
    critical.write_text(
        json.dumps(_pnpm_report({"critical": 1}, {"1": _pnpm_advisory("critical")})),
        encoding="utf-8",
    )
    assert module.main(["web", str(critical)]) == 1

    malformed = tmp_path / "pnpm-malformed.json"
    malformed.write_text('{"unexpected": true}', encoding="utf-8")
    assert module.main(["web", str(malformed)]) == 2

    missing = tmp_path / "does-not-exist.json"
    assert module.main(["web", str(missing)]) == 2


def test_main_python_clean_report_needs_no_network(tmp_path: Path) -> None:
    module = _load_security_audit_module()
    report = tmp_path / "pip-audit.json"
    report.write_text(json.dumps(_pip_report()), encoding="utf-8")
    assert module.main(["python", str(report)]) == 0


def test_security_scan_workflow_pins_actions_by_sha() -> None:
    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "security-scan.yml").read_text(encoding="utf-8")
    )
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert set(jobs) == {"python-audit", "web-audit"}
    for job in jobs.values():
        for step in job["steps"]:
            uses = step.get("uses")
            if uses:
                ref = uses.rsplit("@", 1)[-1]
                assert len(ref) == 40 and all(char in "0123456789abcdef" for char in ref), uses
