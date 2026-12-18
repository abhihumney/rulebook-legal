"""WC-18 dependency security audit gate for CI.

The security-scan workflow runs three audits and feeds their JSON reports
to this script, which decides the exit code:

- Python: ``pip-audit`` against a requirements file exported from the
  frozen ``uv.lock`` (``uv export --frozen --all-extras``). pip-audit JSON
  carries no severity, so each unique vulnerability's GHSA alias is looked
  up on the OSV API and ``database_specific.severity`` is used.
- Web and Charts: ``pnpm audit --json`` in ``web/`` and ``charts/``. The
  report metadata carries per-severity counts and each advisory carries
  its own severity.

Policy (WC-18): a CRITICAL finding fails the check; findings below
critical are reported as workflow warnings and do not fail it. A Python
vulnerability whose severity cannot be determined (no GHSA alias, or the
OSV lookup fails) also fails, because warning on an unknown severity
could let a critical finding through. Malformed or unreadable audit
reports exit 2 so a broken audit fails closed instead of passing.

Usage:
    uv run python scripts/security_audit.py python pip-audit.json
    uv run python scripts/security_audit.py web pnpm-audit.json
    uv run python scripts/security_audit.py charts pnpm-audit.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

OSV_VULN_URL = "https://api.osv.dev/v1/vulns/{vuln_id}"
UNKNOWN_SEVERITY = "UNKNOWN"


@dataclass(frozen=True)
class PipVuln:
    name: str
    version: str
    vuln_id: str
    aliases: tuple[str, ...] = ()
    fix_versions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Finding:
    package: str
    version: str
    vuln_id: str
    severity: str
    fix_versions: tuple[str, ...] = ()

    def label(self) -> str:
        text = f"{self.severity} {self.package}=={self.version} {self.vuln_id}"
        if self.fix_versions:
            text += f" (fix: {', '.join(self.fix_versions)})"
        return text


FetchEntry = Callable[[str], dict | None]


def collect_pip_vulns(report: dict) -> list[PipVuln]:
    """Return the unique vulnerabilities in a pip-audit JSON report.

    pip-audit repeats each vulnerability once per advisory source, so
    entries are deduplicated by (package, version, id) with aliases and
    fix versions merged.
    """
    merged: dict[tuple[str, str, str], PipVuln] = {}
    for dep in report["dependencies"]:
        name = str(dep["name"])
        version = str(dep["version"])
        for vuln in dep.get("vulns") or []:
            vuln_id = str(vuln["id"])
            key = (name, version, vuln_id)
            aliases = tuple(dict.fromkeys(str(a) for a in vuln.get("aliases") or []))
            fix_versions = tuple(dict.fromkeys(str(v) for v in vuln.get("fix_versions") or []))
            existing = merged.get(key)
            if existing is None:
                merged[key] = PipVuln(name, version, vuln_id, aliases, fix_versions)
            else:
                merged[key] = PipVuln(
                    name,
                    version,
                    vuln_id,
                    tuple(dict.fromkeys((*existing.aliases, *aliases))),
                    tuple(dict.fromkeys((*existing.fix_versions, *fix_versions))),
                )
    return list(merged.values())


def severity_from_osv_entry(entry: dict | None) -> str | None:
    """Extract the GHSA severity from one OSV entry, if it carries one."""
    if not entry:
        return None
    database_specific = entry.get("database_specific") or {}
    severity = database_specific.get("severity")
    if severity is None:
        return None
    severity = str(severity).upper()
    return "MODERATE" if severity == "MEDIUM" else severity


def resolve_severity(vuln: PipVuln, fetch_entry: FetchEntry) -> str:
    """Resolve a pip-audit vulnerability to a severity via its GHSA alias."""
    candidates = dict.fromkeys((vuln.vuln_id, *vuln.aliases))
    for candidate in candidates:
        if not candidate.startswith("GHSA-"):
            continue
        severity = severity_from_osv_entry(fetch_entry(candidate))
        if severity is not None:
            return severity
    return UNKNOWN_SEVERITY


def fetch_osv_entry(vuln_id: str, *, attempts: int = 3) -> dict | None:
    """Fetch one OSV entry by id, retrying transient network failures."""
    url = OSV_VULN_URL.format(vuln_id=vuln_id)
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=15) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            last_error: Exception = exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_error = exc
        if attempt + 1 < attempts:
            time.sleep(2**attempt)
    print(f"warning: OSV lookup failed for {vuln_id}: {last_error}", file=sys.stderr)
    return None


def evaluate_pip_audit(
    report: dict, fetch_entry: FetchEntry = fetch_osv_entry
) -> tuple[list[Finding], list[Finding]]:
    """Split pip-audit vulnerabilities into (blocking, warnings) findings."""
    blocking: list[Finding] = []
    warnings: list[Finding] = []
    for vuln in collect_pip_vulns(report):
        severity = resolve_severity(vuln, fetch_entry)
        finding = Finding(
            package=vuln.name,
            version=vuln.version,
            vuln_id=vuln.vuln_id,
            severity=severity,
            fix_versions=vuln.fix_versions,
        )
        if severity in {"CRITICAL", UNKNOWN_SEVERITY}:
            blocking.append(finding)
        else:
            warnings.append(finding)
    return blocking, warnings


def evaluate_pnpm_audit(
    report: dict, *, ecosystem: str = "web"
) -> tuple[list[Finding], list[Finding], dict]:
    """Split pnpm audit advisories into (blocking, warnings, metadata)."""
    vulnerabilities = report["metadata"]["vulnerabilities"]
    counts = {
        level: int(vulnerabilities[level])
        for level in ("info", "low", "moderate", "high", "critical")
    }
    blocking: list[Finding] = []
    warnings: list[Finding] = []
    for advisory in (report.get("advisories") or {}).values():
        findings = advisory.get("findings") or [{}]
        severity = str(advisory.get("severity", UNKNOWN_SEVERITY)).upper()
        if severity == "MEDIUM":
            severity = "MODERATE"
        patched = str(advisory.get("patched_versions") or "")
        finding = Finding(
            package=str(advisory.get("module_name") or "unknown"),
            version=str(findings[0].get("version") or ""),
            vuln_id=str(advisory.get("github_advisory_id") or advisory.get("id") or "pnpm audit"),
            severity=severity,
            fix_versions=(patched,) if patched else (),
        )
        if severity == "CRITICAL":
            blocking.append(finding)
        else:
            warnings.append(finding)
    if counts["critical"] > 0 and not blocking:
        # Metadata says critical findings exist but no advisory parsed as
        # critical; fail closed with a synthetic finding.
        blocking.append(Finding(f"{ecosystem} dependencies", "", "pnpm audit", "CRITICAL"))
    return blocking, warnings, counts


def _emit(findings: list[Finding], level: str) -> None:
    for finding in findings:
        print(f"::{level}::{finding.label()}")


def _run_python(report_path: Path) -> int:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    blocking, warnings = evaluate_pip_audit(report)
    audited = len(report["dependencies"])
    print(
        f"Python audit: {audited} dependencies audited, "
        f"{len(blocking) + len(warnings)} unique vulnerabilities "
        f"({len(blocking)} blocking, {len(warnings)} warnings)"
    )
    _emit(warnings, "warning")
    _emit(blocking, "error")
    return 1 if blocking else 0


def _run_pnpm(kind: str, report_path: Path) -> int:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    blocking, warnings, counts = evaluate_pnpm_audit(report, ecosystem=kind)
    summary = ", ".join(f"{level}={counts[level]}" for level in counts)
    print(f"{kind.capitalize()} audit (pnpm): vulnerabilities {summary}")
    _emit(warnings, "warning")
    _emit(blocking, "error")
    return 1 if blocking else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="kind", required=True)
    for kind, help_text in (
        ("python", "pip-audit JSON report to evaluate."),
        ("web", "pnpm audit JSON report to evaluate (web/)."),
        ("charts", "pnpm audit JSON report to evaluate (charts/)."),
    ):
        subparser = subparsers.add_parser(kind, help=help_text)
        subparser.add_argument("report", type=Path, help="Path to the audit JSON report.")
    args = parser.parse_args(argv)
    try:
        if args.kind == "python":
            return _run_python(args.report)
        return _run_pnpm(args.kind, args.report)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: could not evaluate {args.kind} audit report: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
