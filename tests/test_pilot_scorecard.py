"""WC-51: shadow-mode pilot protocol and counts-only scorecard.

The protocol (``docs/PILOT_PROTOCOL.md``) requires 3 to 5 closed deals
per pilot team, shadow drafts that are graded but never sent, a
per-edit rubric, invariant false-alarm tracking, pre-recorded decision
thresholds, and a counts-only scorecard. The scorecard is validated
and rendered by ``scripts/pilot_scorecard.py`` against a strict
allowlist schema, so no contract text, names, or filenames can enter
the repo through an extra field.

The tracked example is synthetic (``examples/pilot-scorecard.synthetic.json``,
model `MockLLMClient`, deal codes `D-S1` to `D-S3`): it validates and
renders at $0 and is labelled as an example, never pilot evidence.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = REPO_ROOT / "examples" / "pilot-scorecard.synthetic.json"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "pilot_scorecard", REPO_ROOT / "scripts" / "pilot_scorecard.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _synthetic() -> dict[str, Any]:
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _collapsed(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_synthetic_example_validates_with_expected_totals() -> None:
    module = _load_module()
    data = _synthetic()
    assert module.validate_scorecard(data) == []
    totals = module.compute_totals(data)
    assert totals["deals"] == 3
    assert totals["edit_count"] == 50
    assert totals["accept_as_is"] == 28
    assert totals["accept_modified"] == 10
    assert totals["reject"] == 12
    assert totals["accepted_count"] == 38
    assert totals["acceptance_rate"] == pytest.approx(0.76)
    assert totals["missed_critical"] == 0
    assert totals["missed_non_critical"] == 3
    assert totals["invariant_violations"] == {
        "raised": 6,
        "confirmed": 3,
        "false_alarm": 3,
        "unresolved": 0,
    }
    assert totals["invariant_false_alarm_rate"] == pytest.approx(0.5)
    assert totals["invariant_by_kind"]["split_boundary_orphan"]["raised"] == 4
    assert totals["invariant_by_kind"]["suspension_days_mismatch"]["raised"] == 0
    assert totals["readability_checked"] == 15
    assert totals["readability_unreadable"] == 1
    assert totals["minutes_saved_reported"] == 265
    assert totals["model_cost_usd"] == pytest.approx(1.21)
    assert totals["overall_pass"] is True
    assert data["thresholds"] == module.DEFAULT_THRESHOLDS


def test_synthetic_example_renders_a_passing_scorecard() -> None:
    module = _load_module()
    markdown = module.render_scorecard(_synthetic())
    assert "**Synthetic example only.**" in markdown
    assert "not pilot evidence" in markdown
    assert "| D-S1 | customer_paper | 18,420 | 20 |" in markdown
    assert "| D-S2 | our_paper | 12,110 | 14 |" in markdown
    assert "76.0% (38 of 50)" in markdown
    assert "| split_boundary_orphan | 4 | 1 | 3 | 0 |" in markdown
    assert "| Acceptance rate | 76.0% | at least 70% | PASS |" in markdown
    assert "| Missed critical traps | 0 | at most 0 | PASS |" in markdown
    assert "Overall: **PASS**" in markdown


def test_unknown_fields_are_rejected_so_text_cannot_ride_along() -> None:
    module = _load_module()
    data = _synthetic()
    data["deals"][0]["clause_text"] = "synthetic text that must not validate"
    data["counterparty_name"] = "Synthetic Name"
    errors = module.validate_scorecard(data)
    assert any("unknown field 'clause_text'" in e for e in errors)
    assert any("unknown field 'counterparty_name'" in e for e in errors)
    with pytest.raises(ValueError, match="unknown field"):
        module.render_scorecard(data)


def test_example_keys_stay_inside_the_allowlist() -> None:
    module = _load_module()
    data = _synthetic()
    assert set(data) <= module._TOP_KEYS
    for deal in data["deals"]:
        assert set(deal) == module._DEAL_KEYS
        assert set(deal["dispositions"]) == module._DISPOSITION_KEYS
        assert set(deal["missed_traps"]) == module._MISSED_TRAP_KEYS
        assert set(deal["invariant_violations"]) == module._INVARIANT_KEYS
        assert set(deal["readability_spot_checks"]) == module._READABILITY_KEYS


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["deals"][0]["dispositions"].update(accept_as_is=13),
        lambda d: d["deals"][0]["invariant_violations"].update(raised=9),
        lambda d: d["deals"][0]["invariant_violations"]["by_kind"]["split_boundary_orphan"].update(
            false_alarm=0
        ),
        lambda d: d["deals"][0]["readability_spot_checks"].update(unreadable=99),
        lambda d: d.update(thresholds_recorded_on="2026-12-12"),
        lambda d: d["deals"][1].update(paper_type="customer_paper"),
        lambda d: d["deals"].pop(),
        lambda d: d["deals"][0].update(word_count=-1),
        lambda d: d["deals"][0]["invariant_violations"]["by_kind"].update(
            invented_kind={
                "raised": 0,
                "confirmed": 0,
                "false_alarm": 0,
                "unresolved": 0,
            }
        ),
    ],
)
def test_count_arithmetic_and_shape_errors_are_rejected(mutate: Any) -> None:
    module = _load_module()
    data = copy.deepcopy(_synthetic())
    mutate(data)
    assert module.validate_scorecard(data) != []


def test_threshold_failures_render_fail_even_when_structurally_valid() -> None:
    module = _load_module()
    data = copy.deepcopy(_synthetic())
    data["deals"][0]["missed_traps"]["critical"] = 1
    assert module.validate_scorecard(data) == []
    totals = module.compute_totals(data)
    assert totals["overall_pass"] is False
    assert totals["verdicts"]["missed_critical_traps"] is False
    markdown = module.render_scorecard(data)
    assert "| Missed critical traps | 1 | at most 0 | FAIL |" in markdown
    assert "Overall: **FAIL**" in markdown


def test_unresolved_invariant_violations_fail_the_gate() -> None:
    module = _load_module()
    data = copy.deepcopy(_synthetic())
    block = data["deals"][0]["invariant_violations"]
    block["confirmed"] = 0
    block["unresolved"] = 1
    kind_block = block["by_kind"]["split_boundary_orphan"]
    kind_block["confirmed"] = 0
    kind_block["unresolved"] = 1
    assert module.validate_scorecard(data) == []
    totals = module.compute_totals(data)
    assert totals["verdicts"]["unresolved_invariant_violations"] is False
    assert "| Unresolved invariant violations | 1 | at most 0 | FAIL |" in (
        module.render_scorecard(data)
    )


def test_cli_validate_and_render(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    module = _load_module()
    assert module.main(["validate", str(EXAMPLE)]) == 0
    assert "Scorecard valid: 3 deals, 50 edits, acceptance 76.0%" in capsys.readouterr().out

    out = tmp_path / "rendered.md"
    assert module.main(["render", str(EXAMPLE), "--out", str(out)]) == 0
    assert "Overall: **PASS**" in out.read_text(encoding="utf-8")

    bad = copy.deepcopy(_synthetic())
    bad["deals"][0]["filename"] = "synthetic-filename.docx"
    bad_path = tmp_path / "bad.json"
    bad_path.write_text(json.dumps(bad), encoding="utf-8")
    assert module.main(["validate", str(bad_path)]) == 2
    assert "unknown field 'filename'" in capsys.readouterr().err


def test_protocol_doc_covers_every_scoped_element() -> None:
    text = _collapsed(REPO_ROOT / "docs" / "PILOT_PROTOCOL.md")
    for needle in (
        "3 to 5 closed deals",
        "customer-paper deal",
        "our-paper deal",
        "counterparty draft as received",
        "final lawyer redline",
        "Playbook version in force",
        "outside this repository",
        "never sent",
        "diff review in Word",
        "one generated `.docx` and one sanitized `.docx` in Microsoft Word",
        "Accept as-is",
        "Accept modified",
        "Reject | The edit is wrong",
        "Missed trap",
        "At least 70% of edits accepted as-is or with minor wording changes",
        "Missed critical traps | Zero",
        "Unresolved invariant violations (after lawyer triage) | Zero",
        "false-alarm rate per kind",
        "accept all Track Changes",
        "split boundaries",
        "minutes_saved_reported",
        "$0.10 to $0.85 per agreement",
        "scripts/pilot_scorecard.py",
        "examples/pilot-scorecard.synthetic.json",
        "WC-27",
        "WC-50",
        "WC-52",
        "WC-54",
    ):
        assert needle in text, needle
    assert "thresholds_recorded_on" in text


def test_protocol_doc_links_resolve_and_nav_points_at_it() -> None:
    page = REPO_ROOT / "docs" / "PILOT_PROTOCOL.md"
    text = page.read_text(encoding="utf-8")
    assert "\u2014" not in text
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        file_part = target.split("#", 1)[0]
        if file_part:
            assert (REPO_ROOT / "docs" / file_part).exists(), target
    mkdocs = (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert "PILOT_PROTOCOL.md" in mkdocs
    home = (REPO_ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    assert "(PILOT_PROTOCOL.md)" in home
