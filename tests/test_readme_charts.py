"""Guards for the D3 README plates: Fortune 500 SEC benchmark and How it compares.

Locks the two data files in ``charts/data/`` and the rendered SVG/PNG plates in
``docs/assets/`` to each other, to the README embeds and captions, and to the
hidden benchmark table in ``README.md``.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "docs" / "assets"
README = REPO_ROOT / "README.md"

SEC_DATA = REPO_ROOT / "charts" / "data" / "sec-benchmarks.json"
COMPARE_DATA = REPO_ROOT / "charts" / "data" / "how-it-compares.json"

SEC_SVG = ASSETS_DIR / "sec-benchmarks.svg"
SEC_PNG = ASSETS_DIR / "sec-benchmarks.png"
COMPARE_SVG = ASSETS_DIR / "how-it-compares.svg"
COMPARE_PNG = ASSETS_DIR / "how-it-compares.png"

SVG_NS = "http://www.w3.org/2000/svg"

EXPECTED_SEC_ROWS = {
    "anthem-castlight": {
        "label": "Anthem, Inc. / Castlight Health",
        "rank": "Fortune 20",
        "deal_type": "SaaS MSA",
        "words": 19058,
        "size_detail": "35 pages",
        "edits": 81,
        "avg_diff": 0.280,
        "favourable_untouched": 16,
        "batches_completed": 29,
        "batches_total": 29,
        "run_cost_usd": 0.124,
        "corruptions": 0,
    },
    "capital-one-inspirato": {
        "label": "Capital One Services / Inspirato",
        "rank": "Fortune 100",
        "deal_type": "Banking MSA",
        "words": 17302,
        "size_detail": "19 articles",
        "edits": 77,
        "avg_diff": 0.436,
        "favourable_untouched": 33,
        "batches_completed": 36,
        "batches_total": 36,
        "run_cost_usd": 0.147,
        "corruptions": 0,
    },
    "jpmorgan-composecure": {
        "label": "JPMorgan Chase Bank / CompoSecure",
        "rank": "Fortune 12",
        "deal_type": "Banking MSA",
        "words": 12730,
        "size_detail": "14 articles",
        "edits": 59,
        "avg_diff": 0.371,
        "favourable_untouched": 22,
        "batches_completed": 24,
        "batches_total": 24,
        "run_cost_usd": 0.101,
        "corruptions": 0,
    },
}

EXPECTED_COMPARE_ROWS = [
    {
        "key": "playbook",
        "label": "Playbook",
        "rulebook": "Mined from your negotiation history, or seeded from 0 deals in about 5 minutes",
        "paid": "Built from your standards, templates, and precedents",
    },
    {
        "key": "word",
        "label": "Word workflow",
        "rulebook": "Native Track Changes, lawyer-decision and cleanup queues, one-click internal-note strip",
        "paid": "Native Word review is core here too",
    },
    {
        "key": "documents",
        "label": "Where documents live",
        "rulebook": "Your machine or Docker volume. Only your chosen model provider sees clause text; zero data retention by default, or fully local Ollama",
        "paid": "Vendor-hosted cloud",
    },
    {
        "key": "price",
        "label": "Price",
        "rulebook": "$0 self-hosted. Measured model cost: $0.18 per agreement, about $3.60/month for 20 agreements",
        "paid": "Quotes only; third-party reports of $99 to $1,200 per seat per month",
    },
]


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _svg_root(path: Path) -> ET.Element:
    return ET.fromstring(path.read_text(encoding="utf-8"))


def _svg_text(path: Path) -> str:
    root = _svg_root(path)
    return "\n".join(
        "".join(element.itertext()) for element in root.iter() if _local_name(element.tag) == "text"
    )


def _svg_desc(path: Path) -> str:
    root = _svg_root(path)
    desc = root.find(f"{{{SVG_NS}}}desc")
    assert desc is not None
    return "".join(desc.itertext())


def _image_alt_and_caption(markdown: str, src: str) -> tuple[str, str]:
    pattern = re.compile(
        r"!\[([^\]]*)\]\(" + re.escape(src) + r"\)\s*\n\s*\*([^*\n]+)\*",
    )
    match = pattern.search(markdown)
    assert match is not None, src
    return match.group(1), match.group(2)


def test_new_chart_assets_exist_with_expected_dimensions() -> None:
    for svg, png, dims in (
        (SEC_SVG, SEC_PNG, (2400, 1704)),
        (COMPARE_SVG, COMPARE_PNG, (2400, 1800)),
    ):
        assert svg.is_file(), svg
        assert png.is_file(), png
        assert svg.stat().st_size <= 450 * 1024, svg
        assert png.stat().st_size <= 900 * 1024, png
        assert _png_size(png) == dims, png


def test_new_chart_svgs_are_accessible_and_self_contained() -> None:
    for path in (SEC_SVG, COMPARE_SVG):
        raw = path.read_text(encoding="utf-8")
        root = _svg_root(path)
        assert root.tag == f"{{{SVG_NS}}}svg"
        assert root.attrib.get("role") == "img"
        title = root.find(f"{{{SVG_NS}}}title")
        desc = root.find(f"{{{SVG_NS}}}desc")
        assert title is not None and "".join(title.itertext()).strip()
        assert desc is not None and "".join(desc.itertext()).strip()
        tags = {_local_name(element.tag) for element in root.iter()}
        assert "script" not in tags
        assert "<script" not in raw.lower()
        assert "\u2014" not in raw
        assert "src: url(data:font/woff2;base64," in raw
        urls = re.findall(r"https?://[^\s\"'<>)]+", raw)
        assert set(urls) <= {"http://www.w3.org/2000/svg"}, path.name


def test_sec_benchmarks_dataset_matches_historical_claims() -> None:
    data = _load_json(SEC_DATA)
    assert data["schema_version"] == 1
    assert data["id"] == "sec-filings-benchmark"
    assert [row["slug"] for row in data["agreements"]] == list(EXPECTED_SEC_ROWS)
    for row in data["agreements"]:
        expected = EXPECTED_SEC_ROWS[row["slug"]]
        for key, value in expected.items():
            assert row[key] == value, (row["slug"], key)
    rows = data["agreements"]
    assert sum(row["words"] for row in rows) == 49090
    assert sum(row["edits"] for row in rows) == 217
    assert sum(row["favourable_untouched"] for row in rows) == 71
    assert sum(row["batches_completed"] for row in rows) == 89
    assert sum(row["batches_total"] for row in rows) == 89
    assert round(sum(row["run_cost_usd"] for row in rows), 3) == 0.372
    assert sum(row["corruptions"] for row in rows) == 0
    assert "\u2014" not in SEC_DATA.read_text(encoding="utf-8")


def test_sec_benchmarks_chart_and_readme_table_agree() -> None:
    data = _load_json(SEC_DATA)
    readme = README.read_text(encoding="utf-8")
    rows: list[list[str]] = []
    for line in readme.splitlines():
        if line.startswith("| **") and "**$" in line:
            rows.append([cell.strip() for cell in line.strip("|").split("|")])
    assert len(rows) == 3
    for table_row, agreement in zip(rows, data["agreements"], strict=True):
        assert table_row[0].replace("**", "") == agreement["label"]
        assert table_row[1] == f"{agreement['words']:,} words"
        assert int(table_row[2]) == agreement["edits"]
        assert table_row[3] == f"{agreement['avg_diff']:.3f}"
        assert int(table_row[4]) == agreement["favourable_untouched"]
        assert table_row[5] == f"**${agreement['run_cost_usd']:.3f}**"
        assert int(table_row[6]) == agreement["corruptions"]


def test_sec_benchmarks_svg_shows_all_metrics_and_totals() -> None:
    text = _svg_text(SEC_SVG)
    for needle in (
        "Fortune 500 paper,",
        "redlined clean.",
        "Anthem, Inc. / Castlight Health",
        "Capital One Services / Inspirato",
        "JPMorgan Chase Bank / CompoSecure",
        "19,058 words \u00b7 35 pages",
        "17,302 words \u00b7 19 articles",
        "12,730 words \u00b7 14 articles",
        "AVG DIFF 0.280 \u00b7 BATCHES 29/29",
        "AVG DIFF 0.436 \u00b7 BATCHES 36/36",
        "AVG DIFF 0.371 \u00b7 BATCHES 24/24",
        "$0.124",
        "$0.147",
        "$0.101",
        "49,090 WORDS",
        "217 EDITS",
        "89",
        "71",
        "$0.372",
        "Word Track Changes corruptions",
        "zero on all three",
    ):
        assert needle in text, needle
    desc = _svg_desc(SEC_SVG)
    for needle in (
        "Anthem, Inc. / Castlight Health",
        "Capital One Services / Inspirato",
        "JPMorgan Chase Bank / CompoSecure",
        "49,090 words",
        "217 edits",
        "0 Word Track Changes corruptions",
    ):
        assert needle in desc, needle


def test_how_it_compares_dataset_matches_rows() -> None:
    data = _load_json(COMPARE_DATA)
    assert data["schema_version"] == 1
    assert data["id"] == "how-it-compares"
    assert len(data["rows"]) == 4
    for row, expected in zip(data["rows"], EXPECTED_COMPARE_ROWS, strict=True):
        for key, value in expected.items():
            assert row[key] == value, (row["key"], key)
    price = data["rows"][3]["price"]
    assert price["rulebook_figure"] == "$0.18"
    assert price["paid_figure"] == "$99 to $1,200"
    assert "third-party reports" in price["paid_unit"]
    assert "docs/EVALUATION.md" in data["caveat"]
    assert "\u2014" not in COMPARE_DATA.read_text(encoding="utf-8")


def test_how_it_compares_svg_shows_all_rows_and_price_contrast() -> None:
    text = " ".join(_svg_text(COMPARE_SVG).split())
    for needle in (
        "Built for one job,",
        "on your infrastructure.",
        "RULEBOOK",
        "PAID LEGAL-AI SUITES",
        "Harvey / Spellbook / Legora class",
        "Playbook",
        "Word workflow",
        "Where documents live",
        "Price",
        "Mined from your negotiation history, or seeded from 0 deals in about 5 minutes",
        "Built from your standards, templates, and precedents",
        "Native Track Changes, lawyer-decision and cleanup queues, one-click internal-note strip",
        "Native Word review is core here too",
        "Your machine or Docker volume. Only your chosen model provider sees clause text; zero data retention by default, or fully local Ollama",
        "Vendor-hosted cloud",
        "$0.18",
        "per agreement at list model cost",
        "$0 self-hosted; about $3.60/month for 20 agreements",
        "$99 to $1,200",
        "per seat per month, third-party reports",
        "Quotes only; no published vendor price",
        "prices are third-party reports, not quotes",
        "docs/EVALUATION.md",
    ):
        assert needle in text, needle
    desc = _svg_desc(COMPARE_SVG)
    assert "Harvey, Spellbook, Legora" in desc
    assert "$99 to $1,200 per seat per month" in desc


def test_new_chart_headings_use_geist_and_drop_unused_fraunces_cut() -> None:
    for path, expected_headings in (
        (
            SEC_SVG,
            (
                "Fortune 500 paper,",
                "redlined clean.",
                "Anthem, Inc. / Castlight Health",
                "Capital One Services / Inspirato",
                "JPMorgan Chase Bank / CompoSecure",
            ),
        ),
        (
            COMPARE_SVG,
            (
                "Built for one job,",
                "on your infrastructure.",
                "Playbook",
                "Word workflow",
                "Where documents",
                "Price",
            ),
        ),
    ):
        raw = path.read_text(encoding="utf-8")
        assert "Fraunces" not in raw
        root = _svg_root(path)
        geist_semibold: list[str] = []
        for element in root.iter():
            if _local_name(element.tag) != "text":
                continue
            family = element.attrib.get("font-family")
            assert family in {"Geist", "Geist Mono"}, (path.name, family)
            assert element.attrib.get("font-style") != "italic", path.name
            if family == "Geist" and element.attrib.get("font-weight") == "600":
                geist_semibold.append("".join(element.itertext()).strip())
        heading_text = " ".join(" ".join(geist_semibold).split())
        for needle in expected_headings:
            assert needle in heading_text, (path.name, needle)


def test_readme_embeds_both_charts_with_accurate_captions() -> None:
    readme = README.read_text(encoding="utf-8")
    alt, caption = _image_alt_and_caption(readme, "docs/assets/sec-benchmarks.png")
    combined = f"{alt} {caption}".lower()
    for phrase in (
        "fortune 500",
        "anthem, inc. / castlight health",
        "capital one services / inspirato",
        "jpmorgan chase bank / composecure",
        "19,058 words",
        "81 edits",
        "77 edits",
        "59 edits",
        "49,090 words",
        "217 edits",
        "71 favorable",
        "89 of 89 api batches",
        "$0.372",
        "zero word track changes corruptions",
        "historical maintainer runs",
    ):
        assert phrase in combined, phrase

    alt, caption = _image_alt_and_caption(readme, "docs/assets/how-it-compares.png")
    combined = f"{alt} {caption}".lower()
    for phrase in (
        "paid legal-ai suites",
        "playbook",
        "word workflow",
        "where documents live",
        "price",
        "$0.18",
        "$3.60",
        "$99 to $1,200",
        "third-party reports, not quotes",
        "full 10-row comparison",
        "docs/evaluation.md",
    ):
        assert phrase in combined, phrase
    assert "| | Rulebook | Paid legal-AI suites" not in readme
