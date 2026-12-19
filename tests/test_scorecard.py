"""Guard tests for the OpenSSF Scorecard workflow (WC-40)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]

BADGE_URL = "https://api.scorecard.dev/projects/github.com/getrulebook/rulebook-legal/badge"
VIEWER_URL = "https://scorecard.dev/viewer/?uri=github.com/getrulebook/rulebook-legal"

# The only steps the Scorecard publishing API allows in the job that
# runs ossf/scorecard-action (see the workflow header comment).
APPROVED_STEP_PREFIXES = (
    "actions/checkout@",
    "actions/upload-artifact@",
    "github/codeql-action/upload-sarif@",
    "ossf/scorecard-action@",
)

SHA_RE = re.compile(r"[0-9a-f]{40}")


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _workflow() -> dict:
    return yaml.safe_load(_read(".github/workflows/scorecard.yml"))


def test_scorecard_workflow_triggers_cover_push_schedule_and_branch_protection() -> None:
    workflow = _workflow()
    # PyYAML parses the `on:` key as boolean True (YAML 1.1).
    triggers = workflow.get(True) or workflow.get("on")
    assert set(triggers) == {"branch_protection_rule", "push", "schedule"}
    assert triggers["push"]["branches"] == ["main"]
    assert triggers["branch_protection_rule"] is None
    schedule = triggers["schedule"]
    assert len(schedule) == 1
    # Weekly, off the top of the hour.
    assert schedule[0]["cron"].endswith("* * 1")
    assert not schedule[0]["cron"].startswith("0 ")


def test_scorecard_workflow_shape_matches_publishing_restrictions() -> None:
    workflow = _workflow()
    # Publishing rejects top-level env/defaults and workflow-level
    # write permissions.
    assert "env" not in workflow
    assert "defaults" not in workflow
    assert workflow["permissions"] == {"contents": "read"}

    jobs = workflow["jobs"]
    assert set(jobs) == {"analysis"}
    job = jobs["analysis"]
    assert job["name"] == "Scorecard analysis"
    assert job["runs-on"] == "ubuntu-latest"
    assert job["if"] == "${{ github.event.repository.default_branch == github.ref_name }}"
    # Only this job may hold id-token: write, and only the two grants
    # the published run needs.
    assert job["permissions"] == {"security-events": "write", "id-token": "write"}
    assert "env" not in job
    assert "defaults" not in job
    assert "container" not in job
    assert "services" not in job


def test_scorecard_steps_are_approved_and_pinned_by_sha() -> None:
    workflow = _workflow()
    steps = workflow["jobs"]["analysis"]["steps"]
    uses_refs = [step["uses"] for step in steps]
    # The publishing API only allows the approved step set, in order.
    assert uses_refs[0].startswith("actions/checkout@")
    assert uses_refs[1].startswith("ossf/scorecard-action@")
    for uses in uses_refs:
        assert uses.startswith(APPROVED_STEP_PREFIXES), uses
        ref = uses.rsplit("@", 1)[-1]
        assert SHA_RE.fullmatch(ref), uses
        # A version comment follows the pin in the raw file, matching
        # the house pin style (Dependabot reads it; lossy YAML parsing
        # drops it, so check the raw text).
        assert re.search(
            rf"{re.escape(ref)} # v\d+\.\d+\.\d+", _read(".github/workflows/scorecard.yml")
        )
    assert not any(step.get("run") for step in steps)


def test_scorecard_step_publishes_sarif_with_credentials_off() -> None:
    steps = _workflow()["jobs"]["analysis"]["steps"]
    by_name = {step["name"]: step for step in steps}
    checkout = by_name["Checkout code"]
    assert checkout["with"] == {"persist-credentials": False}

    analysis = by_name["Run analysis"]
    assert analysis["with"]["results_file"] == "results.sarif"
    assert analysis["with"]["results_format"] == "sarif"
    assert analysis["with"]["publish_results"] is True
    assert analysis["with"]["fail_on_publish_error"] is True

    artifact = by_name["Upload artifact"]
    assert artifact["if"] == "${{ always() }}"
    assert artifact["with"]["path"] == "results.sarif"
    assert artifact["with"]["retention-days"] == 5

    upload = by_name["Upload to code scanning"]
    assert upload["if"] == "${{ always() }}"
    assert upload["with"]["sarif_file"] == "results.sarif"


def test_scorecard_job_is_not_a_required_status_check() -> None:
    # WC-40 (like WC-14 CodeQL and WC-18): the Scorecard job must not
    # silently become a WC-10 required context. The five WC-13 checks
    # stay the required set; branch protection is verified outside
    # this file (gh api), so assert the workflow does not claim
    # otherwise in its header comment.
    text = _read(".github/workflows/scorecard.yml")
    assert "not" in text and "WC-10 required status checks" in text


def test_readme_publishes_the_scorecard_badge_near_the_top() -> None:
    readme = _read("README.md")
    badge = f"[![OpenSSF Scorecard]({BADGE_URL})]({VIEWER_URL})"
    assert badge in readme
    # Badge sits with the title block, before the trust section.
    assert readme.index(badge) < readme.index("## Legal and privacy")


def test_scorecard_files_have_no_em_dash() -> None:
    for path in ("README.md", ".github/workflows/scorecard.yml"):
        assert "\u2014" not in _read(path), path
