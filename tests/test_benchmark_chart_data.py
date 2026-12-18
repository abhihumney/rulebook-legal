"""Step 1: tracked expanded-benchmark dataset schema and docs parity guards.

Locks ``charts/data/expanded-20msa-2026-12-12.json`` to the counts-only schema
and to the published 20-row table and totals in ``docs/EVALUATION_RESULTS.md``
so docs and dataset drift apart fail offline at $0.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_PATH = REPO_ROOT / "charts" / "data" / "expanded-20msa-2026-12-12.json"
RESULTS_DOC = REPO_ROOT / "docs" / "EVALUATION_RESULTS.md"

GRADES = ["Good", "Okay", "Bad", "Harmful"]
VERDICTS = ["Send after fixes", "Rework", "Send after verification", "Send as-is"]

TOP_LEVEL_KEYS = {
    "schema_version",
    "id",
    "run_date",
    "provenance",
    "grades",
    "verdicts",
    "totals",
    "agreements",
}

PROVENANCE_KEYS = {
    "provider",
    "model",
    "reasoning_effort",
    "playbook",
    "playbook_sha256_prefix",
    "corpus",
    "grading",
    "pricing",
    "source_run_files",
    "source_run_files_sha256",
    "source_docs",
}

TOTALS_KEYS = {
    "agreements",
    "words",
    "edits",
    "favourable_untouched",
    "batches_completed",
    "batches_total",
    "all_invariants_pass_agreements",
    "edits_per_10k_words",
    "list_cost_usd",
    "list_cost_per_agreement_usd",
    "list_cost_per_10k_words_usd",
    "grade_counts",
    "verdict_counts",
}

AGREEMENT_KEYS = {
    "slug",
    "label",
    "full_name",
    "words",
    "edits",
    "edits_per_10k_words",
    "favourable_untouched",
    "batches_completed",
    "batches_total",
    "list_cost_usd",
    "verdict",
    "grade_counts",
    "invariant_checks",
}

INVARIANT_KEYS = {
    "no_corruptions",
    "batch_completion",
    "favorable_untouched",
    "cross_section_contradictions",
}

# Section 3.2 mapping, ordered as the docs/EVALUATION_RESULTS.md table.
EXPECTED_LABELS = {
    "sabre-dxc-2020": ("Sabre/DXC", "Sabre/DXC MSA (2020)"),
    "vendor-customer-msa-1074760": ("Sun Life", "Sun Life MSA (2013)"),
    "broadridge-penson": ("Broadridge/Penson", "Broadridge/Penson MSA"),
    "ing-cognizant-msa": ("ING/Cognizant", "ING/Cognizant MSA"),
    "washington-gas-accenture": ("Washington Gas", "Washington Gas/Accenture MSA"),
    "metropcs-incomm": ("MetroPCS/InComm", "MetroPCS/InComm MSA"),
    "demandware-msa": ("Demandware", "Demandware MSA"),
    "globallogic-msa": ("GlobalLogic", "GlobalLogic/Motricity MSA"),
    "covance-galectin-msa": ("Covance/Galectin", "Covance/Galectin MSA"),
    "sei-msa-2005": ("SEI", "SEI MSA (2005)"),
    "nsb-bootbarn-saas": ("NSB/Boot Barn", "NSB/Boot Barn SaaS Agreement"),
    "accenture-msa-2015": ("Accenture", "Accenture MSA (2015)"),
    "demandtec": ("DemandTec", "DemandTec Master Agreement"),
    "apptech-msa": ("AppTech", "AppTech MSA"),
    "palantir-standard-2025": ("Palantir terms", "Palantir standard terms (2025)"),
    "crowdengine-msa": ("CrowdEngine", "CrowdEngine MSA"),
    "nacr-private-cloud": ("NACR", "NACR Private Cloud Agreement"),
    "evemeta-brag-saas": ("EveMeta", "EveMeta/Brag House SaaS Agreement"),
    "coreweave-customer": ("CoreWeave", "CoreWeave Customer Agreement"),
    "qad-rxsight-cloud": ("QAD/RxSight", "QAD/RxSight Cloud Services Agreement"),
}

EXPECTED_SOURCE_SHA256 = {
    "runs/batch/launch_pack.json": (
        "0346d47eaef7e3e5eb745fc9daefc03372bccc28cc03356841f7f5c32c548336"
    ),
    "runs/batch/scorecard.json": (
        "7bc35cdc511b6d0b3be9dfa51a77cd16db6040537cfd8da88452c8b3801e7fb4"
    ),
}


def _load_dataset() -> dict[str, Any]:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def _markdown_section(markdown: str, heading: str) -> str:
    start = markdown.index(heading)
    rest = markdown[start + len(heading) :]
    next_heading = rest.find("\n## ")
    return rest if next_heading == -1 else rest[:next_heading]


def _parse_per_document_table(markdown: str) -> list[dict[str, Any]]:
    section = _markdown_section(markdown, "## Per-document results")
    rows: list[dict[str, Any]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != 7 or cells[0] == "Agreement":
            continue
        if set(cells[0]) <= {"-", ":", " "}:
            continue
        agreement, words, edits, favourable, batches, cost, verdict = cells
        completed, total = batches.split("/")
        rows.append(
            {
                "full_name": agreement,
                "words": int(words.replace(",", "")),
                "edits": int(edits.replace(",", "")),
                "favourable_untouched": int(favourable.replace(",", "")),
                "batches_completed": int(completed),
                "batches_total": int(total),
                "list_cost": round(float(cost), 3),
                "verdict": verdict,
            }
        )
    return rows


def test_dataset_parses_with_schema_v1() -> None:
    data = _load_dataset()
    assert set(data) == TOP_LEVEL_KEYS
    assert data["schema_version"] == 1
    assert data["id"] == "expanded-20msa-2026-12-12"
    assert data["run_date"] == "2026-12-12"
    assert data["grades"] == GRADES
    assert data["verdicts"] == VERDICTS
    assert set(data["provenance"]) == PROVENANCE_KEYS
    assert data["provenance"]["source_run_files_sha256"] == EXPECTED_SOURCE_SHA256
    assert set(data["totals"]) == TOTALS_KEYS
    assert len(data["agreements"]) == 20
    assert "\u2014" not in DATASET_PATH.read_text(encoding="utf-8")


def test_agreement_keys_are_exact_whitelist() -> None:
    data = _load_dataset()
    for agreement in data["agreements"]:
        slug = agreement["slug"]
        assert set(agreement) == AGREEMENT_KEYS, slug
        assert set(agreement["grade_counts"]) == set(GRADES), slug
        assert set(agreement["invariant_checks"]) == INVARIANT_KEYS, slug
        assert agreement["verdict"] in VERDICTS, slug


def test_slug_label_and_full_name_mapping() -> None:
    data = _load_dataset()
    agreements = data["agreements"]
    assert [agreement["slug"] for agreement in agreements] == list(EXPECTED_LABELS)
    for agreement in agreements:
        label, full_name = EXPECTED_LABELS[agreement["slug"]]
        assert agreement["label"] == label
        assert agreement["full_name"] == full_name


def test_agreement_rows_are_internally_consistent() -> None:
    data = _load_dataset()
    for agreement in data["agreements"]:
        slug = agreement["slug"]
        assert agreement["words"] > 0, slug
        assert agreement["edits"] > 0, slug
        counts = agreement["grade_counts"]
        assert all(isinstance(value, int) and value >= 0 for value in counts.values()), slug
        assert sum(counts.values()) == agreement["edits"], slug
        assert (
            agreement["edits"]
            == counts["Good"] + counts["Okay"] + counts["Bad"] + counts["Harmful"]
        ), slug
        assert agreement["batches_total"] > 0, slug
        assert agreement["batches_completed"] <= agreement["batches_total"], slug
        assert agreement["edits_per_10k_words"] == round(
            agreement["edits"] / agreement["words"] * 10000, 1
        ), slug
        assert all(isinstance(value, bool) for value in agreement["invariant_checks"].values()), (
            slug
        )


def test_totals_match_agreement_sums() -> None:
    data = _load_dataset()
    totals = data["totals"]
    agreements = data["agreements"]

    assert totals["agreements"] == len(agreements) == 20
    assert totals["words"] == sum(agreement["words"] for agreement in agreements)
    assert totals["edits"] == sum(agreement["edits"] for agreement in agreements)
    assert totals["favourable_untouched"] == sum(
        agreement["favourable_untouched"] for agreement in agreements
    )
    assert totals["batches_completed"] == sum(
        agreement["batches_completed"] for agreement in agreements
    )
    assert totals["batches_total"] == sum(agreement["batches_total"] for agreement in agreements)
    assert totals["list_cost_usd"] == round(
        sum(agreement["list_cost_usd"] for agreement in agreements), 4
    )
    assert totals["edits_per_10k_words"] == round(totals["edits"] / totals["words"] * 10000, 1)
    assert totals["list_cost_per_agreement_usd"] == round(totals["list_cost_usd"] / 20, 4)
    assert totals["list_cost_per_10k_words_usd"] == round(
        totals["list_cost_usd"] / totals["words"] * 10000, 4
    )

    expected_grades = {
        grade: sum(agreement["grade_counts"][grade] for agreement in agreements) for grade in GRADES
    }
    assert totals["grade_counts"] == expected_grades
    expected_verdicts = {
        verdict: sum(1 for agreement in agreements if agreement["verdict"] == verdict)
        for verdict in VERDICTS
    }
    assert totals["verdict_counts"] == expected_verdicts
    assert totals["verdict_counts"]["Send as-is"] == 0
    assert totals["batches_completed"] == 929
    assert totals["batches_total"] == 930
    assert totals["all_invariants_pass_agreements"] == 14
    assert totals["all_invariants_pass_agreements"] == sum(
        1 for agreement in agreements if all(agreement["invariant_checks"].values())
    )


def test_parity_with_published_results_table() -> None:
    data = _load_dataset()
    markdown = RESULTS_DOC.read_text(encoding="utf-8")
    table_rows = _parse_per_document_table(markdown)
    assert len(table_rows) == 20

    by_full_name = {agreement["full_name"]: agreement for agreement in data["agreements"]}
    assert set(by_full_name) == {row["full_name"] for row in table_rows}
    assert [agreement["full_name"] for agreement in data["agreements"]] == [
        row["full_name"] for row in table_rows
    ]

    for row in table_rows:
        full_name = row["full_name"]
        agreement = by_full_name[full_name]
        assert agreement["words"] == row["words"], full_name
        assert agreement["edits"] == row["edits"], full_name
        assert agreement["favourable_untouched"] == row["favourable_untouched"], full_name
        assert agreement["batches_completed"] == row["batches_completed"], full_name
        assert agreement["batches_total"] == row["batches_total"], full_name
        assert round(agreement["list_cost_usd"], 3) == row["list_cost"], full_name
        assert agreement["verdict"] == row["verdict"], full_name


def test_totals_table_mentions_published_figures() -> None:
    markdown = RESULTS_DOC.read_text(encoding="utf-8")
    totals_section = _markdown_section(markdown, "## Corpus totals")

    assert re.search(r"\|\s*Converted words\s*\|\s*476,953\b", totals_section)
    assert re.search(r"\|\s*Edits\s*\|\s*1,519\b", totals_section)
    assert re.search(r"\|\s*Batches\s*\|\s*929 of 930\b", totals_section)
    grades_line = re.search(r"\|\s*Edit grades.*", totals_section)
    assert grades_line is not None
    for figure in ("Good 1,052", "Okay 349", "Bad 117", "Harmful 1"):
        assert figure in grades_line.group(0)
