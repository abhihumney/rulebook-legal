"""WC-45 coverage ratchet (scripts/check_coverage.py + CI wiring).

The script tests use synthetic coverage report dicts, so they run at $0
without re-running the whole suite under coverage. The wiring guards pin
the CI step, the CONTRIBUTING gate row, and the RELEASING gate list to the
same floors.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EM_DASH = chr(0x2014)


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "check_coverage", REPO_ROOT / "scripts" / "check_coverage.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _entry(statements: int, covered: int) -> dict:
    return {
        "summary": {
            "num_statements": statements,
            "covered_lines": covered,
            "percent_covered": 100.0 * covered / statements if statements else 100.0,
        }
    }


def _report(
    *,
    total: tuple[int, int] = (1000, 900),
    cli: tuple[int, int] = (100, 99),
    benchmark: tuple[int, int] = (114, 113),
    llm: tuple[int, int] = (303, 290),
) -> dict:
    """Synthetic report: `total` is (statements, covered) over all files.

    The named files are carved out of the total so the aggregate math in
    the checker is exercised the same way CI exercises it.
    """
    files = {
        "src/rulebook/cli.py": _entry(cli[0], cli[1]),
        "src/rulebook/commands/review.py": _entry(50, 50),
        "src/rulebook/review/benchmark.py": _entry(benchmark[0], benchmark[1]),
        "src/rulebook/llm/client.py": _entry(llm[0], llm[1]),
    }
    named_statements = sum(e["summary"]["num_statements"] for e in files.values())
    named_covered = sum(e["summary"]["covered_lines"] for e in files.values())
    rest_statements = total[0] - named_statements
    rest_covered = total[1] - named_covered
    assert rest_statements >= 0 and rest_covered >= 0
    files["src/rulebook/models.py"] = _entry(rest_statements, rest_covered)
    return {"files": files, "totals": {"percent_covered": 100.0 * total[1] / total[0]}}


def _by_name(results) -> dict:
    return {result.name.split()[0]: result for result in results}


def test_all_floors_pass_on_healthy_report() -> None:
    module = _load_module()
    results = module.evaluate(_report())
    assert all(result.passed for result in results), [r.line() for r in results]
    by_first_word = _by_name(results)
    assert by_first_word["total"].actual_pct == 90.0
    assert by_first_word["CLI"].actual_pct > 99.0


def test_total_below_85_fails() -> None:
    module = _load_module()
    results = _by_name(module.evaluate(_report(total=(1000, 840))))
    assert not results["total"].passed
    assert results["total"].actual_pct == 84.0


def test_cli_floor_uses_facade_plus_commands_aggregate() -> None:
    module = _load_module()
    # Facade at 100% but the commands aggregate drags the combined CLI
    # surface below 85%: the post-split definition must fail this.
    report = _report(cli=(100, 100))
    report["files"]["src/rulebook/commands/review.py"] = _entry(400, 100)
    results = _by_name(module.evaluate(report))
    assert not results["CLI"].passed
    assert results["CLI"].actual_pct == 40.0


def test_benchmark_and_llm_floors_fail_below_threshold() -> None:
    module = _load_module()
    results = _by_name(module.evaluate(_report(benchmark=(100, 79), llm=(200, 160))))
    assert not results["benchmark.py"].passed
    assert results["benchmark.py"].actual_pct == 79.0
    assert not results["llm/client.py"].passed
    assert results["llm/client.py"].actual_pct == 80.0


def test_missing_named_file_fails_closed() -> None:
    module = _load_module()
    report = _report()
    del report["files"]["src/rulebook/review/benchmark.py"]
    results = _by_name(module.evaluate(report))
    assert results["benchmark.py"].actual_pct is None
    assert not results["benchmark.py"].passed


def test_main_exit_codes(tmp_path: Path) -> None:
    module = _load_module()
    good = tmp_path / ".coverage.json"
    good.write_text(json.dumps(_report()), encoding="utf-8")
    assert module.main([str(good)]) == 0

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(_report(total=(1000, 700))), encoding="utf-8")
    assert module.main([str(bad)]) == 1

    assert module.main([str(tmp_path / "missing.json")]) == 2

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json", encoding="utf-8")
    assert module.main([str(malformed)]) == 2

    no_files = tmp_path / "nofiles.json"
    no_files.write_text(json.dumps({"totals": {}}), encoding="utf-8")
    assert module.main([str(no_files)]) == 2


def test_ci_python_job_enforces_total_and_per_file_floors() -> None:
    ci = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "--cov-fail-under=85" in ci
    assert "--cov-fail-under=80" not in ci
    assert "--cov-report=json:.coverage.json" in ci
    assert "scripts/check_coverage.py" in ci
    assert "Check per-file coverage floors (WC-45)" in ci
    # The WC-10 required context name is unchanged by adding the step.
    assert "name: Python ${{ matrix.python-version }}" in ci
    # The XML artifact upload stays (3.12 leg only).
    assert "--cov-report=xml" in ci


def test_contributing_and_releasing_document_the_floors() -> None:
    contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "scripts/check_coverage.py" in contributing
    assert "--cov-fail-under=85" in contributing
    assert "per-file floors" in contributing

    releasing = (REPO_ROOT / "docs/RELEASING.md").read_text(encoding="utf-8")
    assert "--cov-fail-under=85" in releasing
    assert "scripts/check_coverage.py" in releasing
    assert "--cov-fail-under=80" not in releasing


def test_no_em_dash_in_new_gate_files() -> None:
    for relative in (
        "scripts/check_coverage.py",
        "tests/test_coverage_ratchet.py",
        ".github/workflows/ci.yml",
    ):
        text = (REPO_ROOT / relative).read_text(encoding="utf-8")
        assert EM_DASH not in text, relative
