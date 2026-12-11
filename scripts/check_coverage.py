"""WC-45 coverage ratchet gate for CI.

``pytest-cov`` enforces a single total threshold (``--cov-fail-under``), so
the per-file floors from WC-45 are checked here against the JSON coverage
report that the CI Python job writes next to the XML report:

- total coverage at least 85% (the ``--cov-fail-under=85`` gate in CI uses
  the same number; this script restates it so a local run shows every
  floor in one place),
- the CLI surface at least 85%: since the WC-42 split the commands live in
  ``src/rulebook/cli.py`` (the Typer assembly facade) plus
  ``src/rulebook/commands/*.py`` (the command groups), so the floor applies
  to the aggregate of those files, not the facade alone,
- ``src/rulebook/review/benchmark.py`` at least 80%,
- ``src/rulebook/llm/client.py`` at least 85% (raised with the recorded
  provider-fixture tests in WC-45; the floor is the ratchet, not the
  current measurement).

A missing or malformed report exits 2 so a broken coverage step fails
closed instead of passing. Any floor below its threshold exits 1.

Usage:
    uv run pytest -q --cov=src/rulebook --cov-report=json:.coverage.json
    uv run python scripts/check_coverage.py [.coverage.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

TOTAL_FLOOR_PCT = 85.0
CLI_FLOOR_PCT = 85.0
BENCHMARK_FLOOR_PCT = 80.0
LLM_CLIENT_FLOOR_PCT = 85.0

CLI_FACADE_PATH = "src/rulebook/cli.py"
CLI_COMMANDS_PREFIX = "src/rulebook/commands/"
BENCHMARK_PATH = "src/rulebook/review/benchmark.py"
LLM_CLIENT_PATH = "src/rulebook/llm/client.py"


@dataclass(frozen=True)
class FloorResult:
    name: str
    actual_pct: float | None
    floor_pct: float
    detail: str

    @property
    def passed(self) -> bool:
        return self.actual_pct is not None and self.actual_pct >= self.floor_pct - 1e-9

    def line(self) -> str:
        verdict = "PASS" if self.passed else "FAIL"
        actual = "missing" if self.actual_pct is None else f"{self.actual_pct:.2f}%"
        return (
            f"{verdict}: {self.name} {actual} (floor {self.floor_pct:.0f}%) {self.detail}".rstrip()
        )


def _normalize(path: str) -> str:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def _entry_totals(entry: object) -> tuple[int, int] | None:
    if not isinstance(entry, dict):
        return None
    summary = entry.get("summary")
    if not isinstance(summary, dict):
        return None
    statements = summary.get("num_statements")
    covered = summary.get("covered_lines")
    if not isinstance(statements, int) or not isinstance(covered, int):
        return None
    return covered, statements


def _percent(covered: int, statements: int) -> float:
    if statements <= 0:
        return 100.0
    return 100.0 * covered / statements


def _find_file(files: dict, suffix: str) -> tuple[int, int] | None:
    for key, entry in files.items():
        normalized = _normalize(str(key))
        if normalized == suffix or normalized.endswith("/" + suffix):
            return _entry_totals(entry)
    return None


def evaluate(report: object) -> list[FloorResult]:
    """Check every WC-45 floor against a coverage JSON report dict."""
    if not isinstance(report, dict) or not isinstance(report.get("files"), dict):
        return [
            FloorResult("coverage report", None, TOTAL_FLOOR_PCT, "(no files section)"),
        ]
    files = report["files"]

    total_covered = 0
    total_statements = 0
    usable = 0
    for entry in files.values():
        totals = _entry_totals(entry)
        if totals is None:
            continue
        usable += 1
        total_covered += totals[0]
        total_statements += totals[1]
    total_result = FloorResult(
        "total coverage",
        _percent(total_covered, total_statements) if usable else None,
        TOTAL_FLOOR_PCT,
        f"({total_covered}/{total_statements} statements)" if usable else "",
    )

    cli_covered = 0
    cli_statements = 0
    cli_seen = False
    for key, entry in files.items():
        normalized = _normalize(str(key))
        if normalized == CLI_FACADE_PATH or normalized.startswith(CLI_COMMANDS_PREFIX):
            totals = _entry_totals(entry)
            if totals is None:
                continue
            cli_seen = True
            cli_covered += totals[0]
            cli_statements += totals[1]
    cli_result = FloorResult(
        "CLI coverage (cli.py + commands/)",
        _percent(cli_covered, cli_statements) if cli_seen and cli_statements > 0 else None,
        CLI_FLOOR_PCT,
        f"({cli_covered}/{cli_statements} statements)" if cli_seen else "(no CLI files in report)",
    )

    benchmark_totals = _find_file(files, BENCHMARK_PATH)
    benchmark_result = FloorResult(
        "benchmark.py coverage",
        _percent(*benchmark_totals) if benchmark_totals is not None else None,
        BENCHMARK_FLOOR_PCT,
        f"({benchmark_totals[0]}/{benchmark_totals[1]} statements)"
        if benchmark_totals is not None
        else "(file missing from report)",
    )

    llm_totals = _find_file(files, LLM_CLIENT_PATH)
    llm_result = FloorResult(
        "llm/client.py coverage",
        _percent(*llm_totals) if llm_totals is not None else None,
        LLM_CLIENT_FLOOR_PCT,
        f"({llm_totals[0]}/{llm_totals[1]} statements)"
        if llm_totals is not None
        else "(file missing)",
    )

    return [total_result, cli_result, benchmark_result, llm_result]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check WC-45 coverage floors.")
    parser.add_argument(
        "report",
        nargs="?",
        default=".coverage.json",
        help="path to the coverage JSON report (default: .coverage.json)",
    )
    args = parser.parse_args(argv)

    try:
        raw = Path(args.report).read_text(encoding="utf-8")
        report = json.loads(raw)
    except (OSError, ValueError) as exc:
        print(f"FAIL: cannot read coverage report {args.report}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(report, dict) or not isinstance(report.get("files"), dict):
        print(f"FAIL: coverage report {args.report} has no files section", file=sys.stderr)
        return 2

    results = evaluate(report)
    for result in results:
        print(result.line())
    if all(result.passed for result in results):
        print("Coverage floors passed (WC-45).")
        return 0
    print("Coverage floors FAILED (WC-45).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
