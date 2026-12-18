"""Step 4: expanded-benchmark chart asset, caption and SVG integration guards.

Locks the committed D3 plate (``docs/assets/expanded-benchmarks.svg`` and
``.png``) to the tracked counts-only dataset and to the
``docs/EVALUATION_RESULTS.md`` embed (the README links the results doc)
without running Node, pnpm or the network, so the suite stays offline
and $0.
"""

from __future__ import annotations

import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "docs" / "assets"
SVG_PATH = ASSETS_DIR / "expanded-benchmarks.svg"
PNG_PATH = ASSETS_DIR / "expanded-benchmarks.png"
OLD_ASSET_NAME = "expanded-benchmarks-v" + str(4) + ".png"
OLD_ASSET_PATH = ASSETS_DIR / OLD_ASSET_NAME
DATASET_PATH = REPO_ROOT / "charts" / "data" / "expanded-20msa-2026-12-12.json"
CHARTS_README = REPO_ROOT / "charts" / "README.md"
CHARTS_LOCKFILE = REPO_ROOT / "charts" / "pnpm-lock.yaml"
README = REPO_ROOT / "README.md"
RESULTS_DOC = REPO_ROOT / "docs" / "EVALUATION_RESULTS.md"
SVG_NS = "http://www.w3.org/2000/svg"
CAVEAT = "simulated single-agent grading, not lawyer verdicts"
CURRENT_PNG_SIZE = 511_855
CURRENT_WIDTH = 2400
CURRENT_HEIGHT = 1800


def _load_dataset() -> dict[str, Any]:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _image_alt_and_caption(markdown: str, src: str) -> tuple[str, str]:
    pattern = re.compile(
        r"!\[([^\]]*)\]\(" + re.escape(src) + r"\)\s*\n\s*\*([^*\n]+)\*",
    )
    match = pattern.search(markdown)
    assert match is not None, src
    return match.group(1), match.group(2)


def test_chart_assets_and_package_files_exist() -> None:
    for path in (SVG_PATH, PNG_PATH, CHARTS_README, CHARTS_LOCKFILE):
        assert path.is_file(), path
        assert path.stat().st_size > 0, path
    assert not OLD_ASSET_PATH.exists()


def test_svg_hygiene_and_accessibility() -> None:
    raw = SVG_PATH.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    assert root.tag == f"{{{SVG_NS}}}svg"
    assert root.attrib.get("role") == "img"

    title = root.find(f"{{{SVG_NS}}}title")
    desc = root.find(f"{{{SVG_NS}}}desc")
    assert title is not None and "".join(title.itertext()).strip()
    assert desc is not None
    desc_text = "".join(desc.itertext()).lower()
    assert "simulated single-agent grading" in desc_text
    assert "not lawyer verdicts" in desc_text

    tags = {_local_name(element.tag) for element in root.iter()}
    assert "script" not in tags
    assert "<script" not in raw.lower()

    for element in root.iter():
        for name, value in element.attrib.items():
            local = name.rsplit("}", 1)[-1].lower()
            assert not local.startswith("on"), (element.tag, name)
            if local in {"href", "src"}:
                assert value.startswith(("#", "data:")), (element.tag, value)

    urls = set(re.findall(r"https?://[^\s\"'<>)]+", raw))
    assert urls == {SVG_NS}

    style_text = "".join(
        "".join(style.itertext()) for style in root.iter() if _local_name(style.tag) == "style"
    )
    assert style_text.count("@font-face") == 4
    font_payloads = re.findall(r"url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)", style_text)
    assert len(font_payloads) == 4
    assert all(len(payload) > 1000 for payload in font_payloads)


def test_svg_renders_all_marks_and_sorted_agreement_rows() -> None:
    data = _load_dataset()
    root = ET.fromstring(SVG_PATH.read_text(encoding="utf-8"))
    marks = [
        element for element in root.iter() if "mark" in (element.attrib.get("class") or "").split()
    ]
    assert len(marks) == data["totals"]["edits"] == 1519

    for grade in data["grades"]:
        groups = [
            element
            for element in root.iter()
            if element.attrib.get("class") == f"dots-{grade.lower()}"
        ]
        assert len(groups) == 1, grade
        group_marks = sum(
            1 for child in groups[0].iter() if "mark" in (child.attrib.get("class") or "").split()
        )
        assert group_marks == data["totals"]["grade_counts"][grade], grade

    rows = [
        element
        for element in root.iter()
        if "agreement-row" in (element.attrib.get("class") or "").split()
    ]
    assert len(rows) == 20
    expected_order = sorted(
        data["agreements"],
        key=lambda item: (-item["edits_per_10k_words"], -item["words"], item["label"]),
    )
    actual_labels = []
    for row in rows:
        row_texts = ["".join(child.itertext()) for child in row if _local_name(child.tag) == "text"]
        assert row_texts, "agreement row has no label"
        actual_labels.append(row_texts[0])
    expected_labels = [
        agreement["label"] + ("\u2020" if agreement["slug"] == "nsb-bootbarn-saas" else "")
        for agreement in expected_order
    ]
    assert actual_labels == expected_labels


def test_png_signature_dimensions_aspect_ratio_and_size() -> None:
    payload = PNG_PATH.read_bytes()
    assert payload[:8] == b"\x89PNG\r\n\x1a\n"
    assert payload[12:16] == b"IHDR"
    width, height = struct.unpack(">II", payload[16:24])
    assert (width, height) == (CURRENT_WIDTH, CURRENT_HEIGHT) == (2400, 1800)
    svg_root = ET.fromstring(SVG_PATH.read_text(encoding="utf-8"))
    view_box = svg_root.attrib["viewBox"].split()
    view_width, view_height = float(view_box[2]), float(view_box[3])
    assert width * view_height == height * view_width
    assert len(payload) == CURRENT_PNG_SIZE
    assert len(payload) <= 900 * 1024
    assert SVG_PATH.stat().st_size <= 450 * 1024


def test_results_embeds_new_png_with_accurate_captions() -> None:
    path, src = RESULTS_DOC, "assets/expanded-benchmarks.png"
    text = path.read_text(encoding="utf-8")
    assert src in text, path
    assert OLD_ASSET_NAME not in text, path
    assert "markup density" not in text.lower(), path
    alt, caption = _image_alt_and_caption(text, src)
    combined = f"{alt} {caption}".lower()
    for phrase in (
        "edit-quality dot field",
        "one mark per edit",
        "ledger",
        "edits per 10,000 words",
        "grade mix",
        "density",
        "list cost",
        "verdict",
        "meta list pricing",
        CAVEAT,
    ):
        assert phrase in combined, (path, phrase)


def test_readme_links_expanded_results_without_embedding_chart() -> None:
    text = README.read_text(encoding="utf-8")
    assert "docs/EVALUATION_RESULTS.md" in text
    assert "expanded-benchmarks.png" not in text
    assert OLD_ASSET_NAME not in text


def test_svg_text_matches_dataset_labels_and_totals() -> None:
    data = _load_dataset()
    totals = data["totals"]
    root = ET.fromstring(SVG_PATH.read_text(encoding="utf-8"))
    texts = [
        "".join(element.itertext()) for element in root.iter() if _local_name(element.tag) == "text"
    ]
    joined = "\n".join(texts)

    expected_figures = {
        f"{totals['words']:,}",
        f"{totals['edits']:,}",
        f"{totals['favourable_untouched']:,}",
        f"{totals['batches_completed']} / {totals['batches_total']}",
        f"{totals['all_invariants_pass_agreements']} / {totals['agreements']}",
        f"${totals['list_cost_per_agreement_usd']:.2f}",
        f"${totals['list_cost_usd']:.2f}",
        f"{totals['edits_per_10k_words']:.1f}",
    }
    for figure in expected_figures:
        assert figure in joined, figure

    for grade in data["grades"]:
        count = totals["grade_counts"][grade]
        share = f"{count / totals['edits'] * 100:.1f}%"
        assert grade in joined
        assert f"{count:,}" in texts
        assert share in joined, share

    for verdict, count in totals["verdict_counts"].items():
        assert verdict in joined
        assert str(count) in texts, (verdict, count)

    for agreement in data["agreements"]:
        label = agreement["label"]
        if agreement["slug"] == "nsb-bootbarn-saas":
            label += "\u2020"
        assert label in joined, label
        assert str(agreement["edits"]) in texts, agreement["slug"]
        assert f"{agreement['edits_per_10k_words']:.1f}" in texts, agreement["slug"]
        assert f"${agreement['list_cost_usd']:.2f}" in texts, agreement["slug"]
        assert agreement["verdict"] in joined


def test_old_chart_asset_references_are_absent() -> None:
    assert not OLD_ASSET_PATH.exists()
    for path in [README, *sorted((REPO_ROOT / "docs").glob("*.md"))]:
        assert OLD_ASSET_NAME not in path.read_text(encoding="utf-8"), path
