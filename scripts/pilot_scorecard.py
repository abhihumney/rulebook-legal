"""WC-51 counts-only shadow pilot scorecard validation and rendering.

The shadow pilot protocol in ``docs/PILOT_PROTOCOL.md`` keeps every
contract, draft, lawyer redline, and per-edit worksheet outside this
repository (``AGENTS.md`` section 2). The only pilot artifact that may
enter the repo is a counts-only scorecard: deal codes, paper type, word
counts, disposition counts, missed-trap counts, invariant counts by
kind, readability spot-check counts, self-reported minutes saved, and
model cost. This script is the gate for that artifact. It validates a
scorecard JSON file against a strict allowlist schema (any unknown
field is rejected, so contract text, names, or filenames cannot ride
along in an extra key), checks the internal count arithmetic, and
renders the published Markdown scorecard with the pre-recorded
threshold verdicts.

Usage:
    uv run python scripts/pilot_scorecard.py validate examples/pilot-scorecard.synthetic.json
    uv run python scripts/pilot_scorecard.py render examples/pilot-scorecard.synthetic.json

``validate`` exits 0 for a structurally valid scorecard (even when a
threshold verdict is FAIL, which the rendered markdown states plainly)
and 2 for an invalid one. ``render`` prints the Markdown scorecard to
stdout, or writes it with ``--out``. Both commands spend $0 and make no
network or LLM calls.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, TypeGuard

DEFAULT_THRESHOLDS: dict[str, Any] = {
    "min_acceptance_rate": 0.7,
    "max_missed_critical_traps": 0,
    "max_unresolved_invariant_violations": 0,
}

# The deterministic kinds from
# ``_verify_numeric_and_logical_invariants`` (WC-49/WC-50), surfaced on
# the review manifest as ``invariant_violations[].kind``. The scorecard
# records false alarms per kind so WC-52 can decide the invariant
# policy from pilot data.
INVARIANT_KINDS = (
    "inverted_super_cap",
    "assignment_merger_contradiction",
    "suspension_days_mismatch",
    "split_boundary_orphan",
)

PAPER_TYPES = ("customer_paper", "our_paper")

_TOP_KEYS = {
    "schema_version",
    "pilot_code",
    "synthetic_example",
    "recorded_on",
    "thresholds_recorded_on",
    "provider",
    "model",
    "playbook_version",
    "thresholds",
    "deals",
}
_TOP_REQUIRED = _TOP_KEYS - {"synthetic_example"}
_DEAL_KEYS = {
    "deal_code",
    "paper_type",
    "word_count",
    "edit_count",
    "dispositions",
    "missed_traps",
    "invariant_violations",
    "readability_spot_checks",
    "minutes_saved_reported",
    "model_cost_usd",
}
_DISPOSITION_KEYS = {"accept_as_is", "accept_modified", "reject"}
_MISSED_TRAP_KEYS = {"critical", "non_critical"}
_INVARIANT_KEYS = {"raised", "confirmed", "false_alarm", "unresolved", "by_kind"}
_INVARIANT_COUNT_KEYS = {"raised", "confirmed", "false_alarm", "unresolved"}
_READABILITY_KEYS = {"checked", "unreadable"}
_THRESHOLD_KEYS = {
    "min_acceptance_rate",
    "max_missed_critical_traps",
    "max_unresolved_invariant_violations",
}

_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._/:#+\-]{0,79}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_int(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> TypeGuard[int | float]:
    return (isinstance(value, int) and not isinstance(value, bool)) or isinstance(value, float)


def _check_keys(
    obj: dict[str, Any], allowed: set[str], required: set[str], label: str, errors: list[str]
) -> None:
    keys = set(obj)
    for key in sorted(keys - allowed):
        errors.append(f"{label}: unknown field {key!r} is not allowed in a counts-only scorecard")
    for key in sorted(required - keys):
        errors.append(f"{label}: missing required field {key!r}")


def _count(obj: dict[str, Any], key: str, label: str, errors: list[str]) -> int:
    value = obj.get(key)
    if not _is_int(value) or value < 0:
        errors.append(f"{label}.{key} must be a non-negative integer count")
        return 0
    return int(value)


def _parse_date(value: Any, label: str, errors: list[str]) -> date | None:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        errors.append(f"{label} must be an ISO date string (YYYY-MM-DD)")
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        errors.append(f"{label} must be an ISO date string (YYYY-MM-DD)")
        return None


def _validate_invariant_block(
    block: Any, label: str, errors: list[str], allow_by_kind: bool
) -> dict[str, int]:
    """Validate one invariant count block and return its count fields."""
    counts = {key: 0 for key in _INVARIANT_COUNT_KEYS}
    if not isinstance(block, dict):
        errors.append(f"{label} must be an object")
        return counts
    allowed = _INVARIANT_KEYS if allow_by_kind else _INVARIANT_COUNT_KEYS
    _check_keys(
        block, allowed, set(allowed) - ({"by_kind"} if allow_by_kind else set()), label, errors
    )
    for key in sorted(_INVARIANT_COUNT_KEYS):
        if key in block:
            counts[key] = _count(block, key, label, errors)
    if counts["raised"] != counts["confirmed"] + counts["false_alarm"] + counts["unresolved"]:
        errors.append(
            f"{label}: raised must equal confirmed + false_alarm + unresolved "
            f"({counts['raised']} != {counts['confirmed']} + {counts['false_alarm']} "
            f"+ {counts['unresolved']})"
        )
    if allow_by_kind:
        by_kind = block.get("by_kind")
        if not isinstance(by_kind, dict):
            errors.append(f"{label}.by_kind must be an object keyed by invariant kind")
        else:
            kind_counts: dict[str, int] = {key: 0 for key in _INVARIANT_COUNT_KEYS}
            for kind, kind_block in sorted(by_kind.items()):
                if kind not in INVARIANT_KINDS:
                    errors.append(f"{label}.by_kind: unknown invariant kind {kind!r}")
                    continue
                sub = _validate_invariant_block(
                    kind_block, f"{label}.by_kind.{kind}", errors, allow_by_kind=False
                )
                for key in kind_counts:
                    kind_counts[key] += sub[key]
            if by_kind:
                for key in sorted(_INVARIANT_COUNT_KEYS):
                    if kind_counts[key] != counts[key]:
                        errors.append(
                            f"{label}.by_kind: {key} sums to {kind_counts[key]} across "
                            f"kinds but the block total is {counts[key]}"
                        )
            elif counts["raised"] != 0:
                errors.append(f"{label}.by_kind is empty but raised is {counts['raised']}")
    return counts


def validate_scorecard(data: Any) -> list[str]:
    """Return validation errors for a scorecard payload (empty means valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["scorecard must be a JSON object"]

    _check_keys(data, _TOP_KEYS, _TOP_REQUIRED, "scorecard", errors)

    if data.get("schema_version") != 1:
        errors.append("scorecard.schema_version must be 1")
    pilot_code = data.get("pilot_code")
    if not isinstance(pilot_code, str) or not _CODE_RE.match(pilot_code):
        errors.append("scorecard.pilot_code must be a short code (letters, digits, _ or -)")
    if "synthetic_example" in data and not isinstance(data["synthetic_example"], bool):
        errors.append("scorecard.synthetic_example must be a boolean when present")
    for key in ("provider", "model", "playbook_version"):
        value = data.get(key)
        if not isinstance(value, str) or not _LABEL_RE.match(value):
            errors.append(f"scorecard.{key} must be a short label (80 characters or fewer)")
    recorded_on = _parse_date(data.get("recorded_on"), "scorecard.recorded_on", errors)
    thresholds_on = _parse_date(
        data.get("thresholds_recorded_on"), "scorecard.thresholds_recorded_on", errors
    )
    if recorded_on is not None and thresholds_on is not None and thresholds_on > recorded_on:
        errors.append(
            "scorecard.thresholds_recorded_on must be on or before recorded_on "
            "(thresholds are recorded before the pilot starts)"
        )

    thresholds = data.get("thresholds")
    if not isinstance(thresholds, dict):
        errors.append("scorecard.thresholds must be an object")
    else:
        _check_keys(thresholds, _THRESHOLD_KEYS, _THRESHOLD_KEYS, "scorecard.thresholds", errors)
        rate = thresholds.get("min_acceptance_rate")
        if not _is_number(rate) or not 0 <= float(rate) <= 1:
            errors.append("scorecard.thresholds.min_acceptance_rate must be a number in [0, 1]")
        for key in ("max_missed_critical_traps", "max_unresolved_invariant_violations"):
            if key in thresholds:
                _count(thresholds, key, "scorecard.thresholds", errors)

    deals = data.get("deals")
    if not isinstance(deals, list):
        errors.append("scorecard.deals must be a list")
        return errors
    if not 3 <= len(deals) <= 5:
        errors.append(f"scorecard.deals must contain 3 to 5 deals, found {len(deals)}")
    seen_codes: set[str] = set()
    paper_types: set[str] = set()
    total_edits = 0
    for index, deal in enumerate(deals):
        label = f"scorecard.deals[{index}]"
        if not isinstance(deal, dict):
            errors.append(f"{label} must be an object")
            continue
        _check_keys(deal, _DEAL_KEYS, _DEAL_KEYS, label, errors)
        code = deal.get("deal_code")
        if not isinstance(code, str) or not _CODE_RE.match(code):
            errors.append(f"{label}.deal_code must be a short code (letters, digits, _ or -)")
        elif code in seen_codes:
            errors.append(f"{label}.deal_code {code!r} is duplicated")
        else:
            seen_codes.add(code)
        paper = deal.get("paper_type")
        if paper not in PAPER_TYPES:
            errors.append(f"{label}.paper_type must be one of {sorted(PAPER_TYPES)}")
        else:
            paper_types.add(str(paper))
        _count(deal, "word_count", label, errors)
        edit_count = _count(deal, "edit_count", label, errors)
        total_edits += edit_count

        dispositions = deal.get("dispositions")
        if not isinstance(dispositions, dict):
            errors.append(f"{label}.dispositions must be an object")
        else:
            _check_keys(
                dispositions, _DISPOSITION_KEYS, _DISPOSITION_KEYS, f"{label}.dispositions", errors
            )
            disp_total = sum(
                _count(dispositions, key, f"{label}.dispositions", errors)
                for key in sorted(_DISPOSITION_KEYS)
                if key in dispositions
            )
            if disp_total != edit_count:
                errors.append(
                    f"{label}.dispositions sums to {disp_total} but edit_count is {edit_count}"
                )

        missed = deal.get("missed_traps")
        if not isinstance(missed, dict):
            errors.append(f"{label}.missed_traps must be an object")
        else:
            _check_keys(
                missed, _MISSED_TRAP_KEYS, _MISSED_TRAP_KEYS, f"{label}.missed_traps", errors
            )
            for key in sorted(_MISSED_TRAP_KEYS & set(missed)):
                _count(missed, key, f"{label}.missed_traps", errors)

        _validate_invariant_block(
            deal.get("invariant_violations"),
            f"{label}.invariant_violations",
            errors,
            allow_by_kind=True,
        )

        readability = deal.get("readability_spot_checks")
        if not isinstance(readability, dict):
            errors.append(f"{label}.readability_spot_checks must be an object")
        else:
            _check_keys(
                readability,
                _READABILITY_KEYS,
                _READABILITY_KEYS,
                f"{label}.readability_spot_checks",
                errors,
            )
            checked = _count(readability, "checked", f"{label}.readability_spot_checks", errors)
            unreadable = _count(
                readability, "unreadable", f"{label}.readability_spot_checks", errors
            )
            if unreadable > checked:
                errors.append(
                    f"{label}.readability_spot_checks.unreadable ({unreadable}) "
                    f"exceeds checked ({checked})"
                )

        minutes = deal.get("minutes_saved_reported")
        if not _is_number(minutes) or float(minutes) < 0:
            errors.append(f"{label}.minutes_saved_reported must be a non-negative number")
        cost = deal.get("model_cost_usd")
        if not _is_number(cost) or float(cost) < 0:
            errors.append(f"{label}.model_cost_usd must be a non-negative number")

    if len(deals) >= 3 and paper_types != set(PAPER_TYPES):
        errors.append(
            "scorecard.deals must span both paper types "
            f"(customer_paper and our_paper), found {sorted(paper_types)}"
        )
    if isinstance(deals, list) and deals and total_edits == 0:
        errors.append("scorecard.deals contain no edits; an acceptance rate cannot be computed")
    return errors


def ensure_valid(data: Any) -> dict[str, Any]:
    """Return the scorecard dict or raise ValueError listing every error."""
    errors = validate_scorecard(data)
    if errors:
        raise ValueError("Invalid pilot scorecard:\n" + "\n".join(f"- {e}" for e in errors))
    assert isinstance(data, dict)
    return data


def compute_totals(data: dict[str, Any]) -> dict[str, Any]:
    """Aggregate a valid scorecard into totals and threshold verdicts."""
    totals: dict[str, Any] = {
        "deals": len(data["deals"]),
        "edit_count": 0,
        "accept_as_is": 0,
        "accept_modified": 0,
        "reject": 0,
        "missed_critical": 0,
        "missed_non_critical": 0,
        "minutes_saved_reported": 0.0,
        "model_cost_usd": 0.0,
        "readability_checked": 0,
        "readability_unreadable": 0,
    }
    invariant_totals = {key: 0 for key in _INVARIANT_COUNT_KEYS}
    by_kind_totals = {kind: {key: 0 for key in _INVARIANT_COUNT_KEYS} for kind in INVARIANT_KINDS}
    for deal in data["deals"]:
        totals["edit_count"] += int(deal["edit_count"])
        for key in _DISPOSITION_KEYS:
            totals[key] = int(totals.get(key, 0)) + int(deal["dispositions"][key])
        totals["missed_critical"] += int(deal["missed_traps"]["critical"])
        totals["missed_non_critical"] += int(deal["missed_traps"]["non_critical"])
        totals["minutes_saved_reported"] += float(deal["minutes_saved_reported"])
        totals["model_cost_usd"] += float(deal["model_cost_usd"])
        totals["readability_checked"] += int(deal["readability_spot_checks"]["checked"])
        totals["readability_unreadable"] += int(deal["readability_spot_checks"]["unreadable"])
        block = deal["invariant_violations"]
        for key in _INVARIANT_COUNT_KEYS:
            invariant_totals[key] += int(block[key])
        for kind, kind_block in block.get("by_kind", {}).items():
            for key in _INVARIANT_COUNT_KEYS:
                by_kind_totals[kind][key] += int(kind_block[key])
    totals["model_cost_usd"] = round(float(totals["model_cost_usd"]), 4)
    totals["minutes_saved_reported"] = round(float(totals["minutes_saved_reported"]), 2)
    accepted = totals["accept_as_is"] + totals["accept_modified"]
    totals["accepted_count"] = accepted
    totals["acceptance_rate"] = accepted / totals["edit_count"] if totals["edit_count"] else 0.0
    totals["invariant_violations"] = invariant_totals
    totals["invariant_by_kind"] = by_kind_totals
    raised = invariant_totals["raised"]
    totals["invariant_false_alarm_rate"] = (
        invariant_totals["false_alarm"] / raised if raised else 0.0
    )

    thresholds = data["thresholds"]
    verdicts = {
        "acceptance_rate": totals["acceptance_rate"] >= float(thresholds["min_acceptance_rate"]),
        "missed_critical_traps": totals["missed_critical"]
        <= int(thresholds["max_missed_critical_traps"]),
        "unresolved_invariant_violations": invariant_totals["unresolved"]
        <= int(thresholds["max_unresolved_invariant_violations"]),
    }
    totals["verdicts"] = verdicts
    totals["overall_pass"] = all(verdicts.values())
    return totals


def render_scorecard(data: dict[str, Any]) -> str:
    """Render a valid scorecard as the published counts-only Markdown."""
    scorecard = ensure_valid(data)
    totals = compute_totals(scorecard)
    thresholds = scorecard["thresholds"]
    lines: list[str] = [f"# Shadow pilot scorecard: {scorecard['pilot_code']}", ""]
    if scorecard.get("synthetic_example"):
        lines.append(
            "**Synthetic example only.** These counts are illustrative, "
            "generated for the repository example, and are not pilot evidence."
        )
        lines.append("")
    lines += [
        "| Field | Value |",
        "| :--- | :--- |",
        f"| Recorded on | {scorecard['recorded_on']} |",
        f"| Thresholds recorded on | {scorecard['thresholds_recorded_on']} |",
        f"| Provider | {scorecard['provider']} |",
        f"| Model | {scorecard['model']} |",
        f"| Playbook version | {scorecard['playbook_version']} |",
        f"| Deals | {totals['deals']} |",
        "",
        "## Per-deal counts",
        "",
        "| Deal | Paper | Words | Edits | Accept as-is | Accept modified | "
        "Reject | Missed critical | Missed other | Minutes saved (reported) | "
        "Model cost (USD) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for deal in scorecard["deals"]:
        disp = deal["dispositions"]
        missed = deal["missed_traps"]
        lines.append(
            f"| {deal['deal_code']} | {deal['paper_type']} | {int(deal['word_count']):,} "
            f"| {int(deal['edit_count'])} | {int(disp['accept_as_is'])} "
            f"| {int(disp['accept_modified'])} | {int(disp['reject'])} "
            f"| {int(missed['critical'])} | {int(missed['non_critical'])} "
            f"| {float(deal['minutes_saved_reported']):g} "
            f"| {float(deal['model_cost_usd']):.2f} |"
        )
    lines += [
        f"| **Total** | | **{int(sum(int(d['word_count']) for d in scorecard['deals'])):,}** "
        f"| **{totals['edit_count']}** | **{totals['accept_as_is']}** "
        f"| **{totals['accept_modified']}** | **{totals['reject']}** "
        f"| **{totals['missed_critical']}** | **{totals['missed_non_critical']}** "
        f"| **{totals['minutes_saved_reported']:g}** "
        f"| **{totals['model_cost_usd']:.2f}** |",
        "",
        f"Acceptance rate (accept as-is or accept modified, over all edits): "
        f"{totals['acceptance_rate']:.1%} ({totals['accepted_count']} of "
        f"{totals['edit_count']}).",
        "",
        "Readability spot checks at split boundaries: "
        f"{totals['readability_unreadable']} unreadable of "
        f"{totals['readability_checked']} checked.",
        "",
        "## Invariant violations by kind",
        "",
        "| Kind | Raised | Confirmed | False alarm | Unresolved |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    inv = totals["invariant_violations"]
    for kind in INVARIANT_KINDS:
        row = totals["invariant_by_kind"][kind]
        lines.append(
            f"| {kind} | {row['raised']} | {row['confirmed']} "
            f"| {row['false_alarm']} | {row['unresolved']} |"
        )
    lines.append(
        f"| **Total** | **{inv['raised']}** | **{inv['confirmed']}** "
        f"| **{inv['false_alarm']}** | **{inv['unresolved']}** |"
    )
    lines += [
        "",
        f"Invariant false-alarm rate: {totals['invariant_false_alarm_rate']:.1%} "
        f"({inv['false_alarm']} of {inv['raised']} raised).",
        "",
        "## Threshold verdicts (recorded before the pilot)",
        "",
        "| Gate | Actual | Required | Result |",
        "| :--- | :--- | :--- | :--- |",
        f"| Acceptance rate | {totals['acceptance_rate']:.1%} "
        f"| at least {float(thresholds['min_acceptance_rate']):.0%} "
        f"| {'PASS' if totals['verdicts']['acceptance_rate'] else 'FAIL'} |",
        f"| Missed critical traps | {totals['missed_critical']} "
        f"| at most {int(thresholds['max_missed_critical_traps'])} "
        f"| {'PASS' if totals['verdicts']['missed_critical_traps'] else 'FAIL'} |",
        f"| Unresolved invariant violations | {inv['unresolved']} "
        f"| at most {int(thresholds['max_unresolved_invariant_violations'])} "
        f"| {'PASS' if totals['verdicts']['unresolved_invariant_violations'] else 'FAIL'} |",
        "",
        f"Overall: **{'PASS' if totals['overall_pass'] else 'FAIL'}**. Counts only: "
        "no contract text, names, or filenames appear in this scorecard.",
        "",
    ]
    return "\n".join(lines)


def load_scorecard(path: Path) -> Any:
    """Load a scorecard JSON file, pairing I/O and parse errors plainly."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Cannot read scorecard file: {exc.strerror or exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Scorecard file is not valid JSON (line {exc.lineno})") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser(
        "validate", help="Validate a counts-only pilot scorecard JSON file."
    )
    validate_parser.add_argument("path", type=Path)
    render_parser = subparsers.add_parser(
        "render", help="Render a counts-only pilot scorecard as Markdown."
    )
    render_parser.add_argument("path", type=Path)
    render_parser.add_argument(
        "--out", type=Path, help="Write the Markdown to this path instead of stdout."
    )
    args = parser.parse_args(argv)

    try:
        data = load_scorecard(args.path)
        if args.command == "validate":
            scorecard = ensure_valid(data)
            totals = compute_totals(scorecard)
            print(
                f"Scorecard valid: {totals['deals']} deals, {totals['edit_count']} edits, "
                f"acceptance {totals['acceptance_rate']:.1%}, "
                f"overall {'PASS' if totals['overall_pass'] else 'FAIL'} "
                "(see render for the per-gate verdicts)."
            )
            return 0
        markdown = render_scorecard(data)
        if args.out is not None:
            args.out.write_text(markdown, encoding="utf-8")
            print(f"Wrote {args.out}")
        else:
            print(markdown, end="")
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Cannot write scorecard output: {exc.strerror or exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
