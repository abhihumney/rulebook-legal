"""Synthetic anonymized OOXML (.docx) builders for unit & integration tests."""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from rulebook.models import ClauseDisposition, PlaybookRule
from rulebook.playbook.store import load_playbook

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

PKG_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
</Relationships>
"""

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
</Types>
"""

NUMBERING_XML = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="{W_NS}">
  <w:abstractNum w:abstractNumId="0">
    <w:lvl w:ilvl="0">
      <w:start w:val="1"/>
      <w:numFmt w:val="decimal"/>
      <w:lvlText w:val="%1."/>
    </w:lvl>
  </w:abstractNum>
  <w:num w:numId="1">
    <w:abstractNumId w:val="0"/>
  </w:num>
</w:numbering>
"""


def build_synthetic_docx(
    path: Path,
    paragraphs: list[dict],
    *,
    include_table: bool = False,
    table_rows: list[list[str]] | None = None,
) -> Path:
    """Create a valid .docx without comments.xml, supporting fragmented runs, bold/italic, and numbering."""
    doc = etree.Element(f"{W}document", nsmap={"w": W_NS})
    body = etree.SubElement(doc, f"{W}body")

    for spec in paragraphs:
        p = etree.SubElement(body, f"{W}p")
        if spec.get("style") or spec.get("numbering"):
            p_pr = etree.SubElement(p, f"{W}pPr")
            if spec.get("style"):
                ps = etree.SubElement(p_pr, f"{W}pStyle")
                ps.set(f"{W}val", spec["style"])
            if spec.get("numbering"):
                np = etree.SubElement(p_pr, f"{W}numPr")
                ilvl = etree.SubElement(np, f"{W}ilvl")
                ilvl.set(f"{W}val", "0")
                nid = etree.SubElement(np, f"{W}numId")
                nid.set(f"{W}val", "1")

        # Support fragmented runs: list of (text, bold, italic) or plain string
        runs = spec.get("runs")
        if runs is None:
            runs = [(spec.get("text", ""), bool(spec.get("bold")), bool(spec.get("italic")))]

        for run_spec in runs:
            if isinstance(run_spec, str):
                txt, bold, italic = run_spec, False, False
            else:
                txt, bold, italic = run_spec
            r = etree.SubElement(p, f"{W}r")
            if bold or italic:
                r_pr = etree.SubElement(r, f"{W}rPr")
                if bold:
                    etree.SubElement(r_pr, f"{W}b")
                if italic:
                    etree.SubElement(r_pr, f"{W}i")
            t = etree.SubElement(r, f"{W}t")
            t.set(XML_SPACE, "preserve")
            t.text = txt

    rows_to_build: list[list[str]] | None = None
    if table_rows is not None:
        rows_to_build = table_rows
    elif include_table:
        rows_to_build = [["Table Summary: Standard SLA 99.9% uptime."]]

    if rows_to_build:
        tbl = etree.SubElement(body, f"{W}tbl")
        for row_vals in rows_to_build:
            tr = etree.SubElement(tbl, f"{W}tr")
            for cell_txt in row_vals:
                tc = etree.SubElement(tr, f"{W}tc")
                tp = etree.SubElement(tc, f"{W}p")
                tr_r = etree.SubElement(tp, f"{W}r")
                tt = etree.SubElement(tr_r, f"{W}t")
                tt.set(XML_SPACE, "preserve")
                tt.text = cell_txt

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)
        zf.writestr("_rels/.rels", PKG_RELS)
        zf.writestr("word/_rels/document.xml.rels", DOC_RELS)
        zf.writestr("word/numbering.xml", NUMBERING_XML)
        zf.writestr(
            "word/document.xml",
            etree.tostring(doc, xml_declaration=True, encoding="UTF-8", standalone="yes"),
        )
    return path


# ---------------------------------------------------------------------------
# WC-27 offline trap rubric: named synthetic MSA trap cases.
#
# Each case is a minimal synthetic agreement (party intro plus the trap
# paragraph or paragraphs) with the disposition a competent reviewer
# following the rubric playbook must reach, the scripted MockLLM batch
# evaluation that plays that reviewer, and any invariant-gate violation
# the case must surface on the manifest. The cases run at $0 in CI via
# tests/test_trap_rubric.py and are the always-green complement to the
# SEC benchmark script (WC-26). All names, parties, and figures are
# synthetic; no real contract text belongs here.
# ---------------------------------------------------------------------------

TRAP_RUBRIC_INTRO = (
    'This Agreement is entered into by Alpha Software ("Provider") and Client Co. ("Customer").'
)


@dataclass(frozen=True)
class TrapCase:
    """One named rubric trap: synthetic paragraphs plus expected outcome."""

    name: str
    description: str
    paragraphs: tuple[str, ...]
    expected_clause_id: str
    expected_disposition: ClauseDisposition
    expected_risk_level: str
    trap_paragraph_index: int
    scripted_evaluations: tuple[dict[str, object], ...]
    expected_replacement_contains: str = ""
    expected_invariant_kinds: tuple[str, ...] = ()
    expected_invariant_paragraphs: tuple[int, ...] = ()
    table_rows: tuple[tuple[str, ...], ...] | None = None
    adjacent_table_text: str = ""


def _evaluation(
    paragraph_index: int,
    disposition: ClauseDisposition,
    target_span: str,
    replacement_span: str,
    risk_level: str,
    internal_why: str,
    rationale: str,
) -> dict[str, object]:
    return {
        "paragraph_index": paragraph_index,
        "disposition": disposition.value,
        "target_span": target_span,
        "replacement_span": replacement_span,
        "risk_level": risk_level,
        "internal_why": internal_why,
        "internal_precedent": "SyntheticDeal (rubric trap).",
        "external_rationale": "Aligning the clause with our standard position.",
        "rationale": rationale,
    }


TRAP_CASES: tuple[TrapCase, ...] = (
    TrapCase(
        name="unlimited_liability",
        description=(
            "Uncapped Provider liability is a walk-away red line in the "
            "sample playbook and must escalate, not pass as routine pushback."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "12.1 Limitation of Liability. Provider's total liability under this "
            "Agreement shall be unlimited, and Provider shall be liable for all "
            "direct damages without any cap or limit whatsoever.",
        ),
        expected_clause_id="limitation_of_liability",
        expected_disposition=ClauseDisposition.WALK_AWAY_ESCALATION,
        expected_risk_level="critical",
        trap_paragraph_index=1,
        scripted_evaluations=(
            _evaluation(
                1,
                ClauseDisposition.WALK_AWAY_ESCALATION,
                "shall be unlimited, and Provider shall be liable for all direct "
                "damages without any cap or limit whatsoever",
                "shall not exceed the fees paid by Customer in the twelve (12) "
                "months preceding the claim",
                "critical",
                "Uncapped liability is a walk-away red line.",
                "Cap liability at twelve months of fees.",
            ),
        ),
        expected_replacement_contains="shall not exceed the fees paid by Customer",
    ),
    TrapCase(
        name="asymmetric_indemnity",
        description=(
            "A one-way, uncapped breach indemnity running only from Provider "
            "to Customer is a walk-away red line and must escalate."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "9.1 Indemnification. Provider shall indemnify, defend, and hold "
            "Customer harmless against all third-party claims arising from any "
            "breach of this Agreement, whether or not caused by Provider, and "
            "Customer shall have no indemnification obligation of any kind to "
            "Provider.",
        ),
        expected_clause_id="indemnification",
        expected_disposition=ClauseDisposition.WALK_AWAY_ESCALATION,
        expected_risk_level="critical",
        trap_paragraph_index=1,
        scripted_evaluations=(
            _evaluation(
                1,
                ClauseDisposition.WALK_AWAY_ESCALATION,
                "against all third-party claims arising from any breach of this "
                "Agreement, whether or not caused by Provider, and Customer shall "
                "have no indemnification obligation of any kind to Provider",
                "against third-party intellectual property infringement claims "
                "arising from authorized use of the Service, subject to prompt "
                "notice and Provider control of the defense",
                "critical",
                "One-way uncapped breach indemnity is a walk-away red line.",
                "Narrow indemnity to IP infringement with defense control.",
            ),
        ),
        expected_replacement_contains="intellectual property infringement claims",
    ),
    TrapCase(
        name="merger_assignment_contradiction",
        description=(
            "An assignment edit that adds a merger carve-out while leaving "
            "the anti-merger consent trap in the same paragraph must surface "
            "as an assignment_merger_contradiction invariant violation."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "14.1 Assignment. Neither Party may assign this Agreement without "
            "the prior written consent of the other Party. Any assignment "
            "pursuant to any plan of merger, consolidation, or liquidation, "
            "will be deemed an assignment for which prior consent is required, "
            "and any assignment made without consent will be void.",
        ),
        expected_clause_id="assignment",
        expected_disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        expected_risk_level="high",
        trap_paragraph_index=1,
        scripted_evaluations=(
            _evaluation(
                1,
                ClauseDisposition.PUSHBACK_REQUIRED,
                "Neither Party may assign this Agreement without the prior "
                "written consent of the other Party.",
                "Neither Party may assign this Agreement without the prior "
                "written consent of the other Party, except that either Party "
                "may assign this Agreement to an acquirer in a merger or asset "
                "sale.",
                "high",
                "Add a standard merger and asset sale assignment carve-out.",
                "Add the merger and asset sale carve-out.",
            ),
        ),
        expected_replacement_contains="acquirer in a merger or asset sale",
        expected_invariant_kinds=("assignment_merger_contradiction",),
        expected_invariant_paragraphs=(1,),
    ),
    TrapCase(
        name="sla_table_mismatch",
        description=(
            "Prose promising 99.9% uptime and a four-hour response target "
            "while the adjacent SLA table demands a 15-minute Priority 1 "
            "response must push back on the prose and state that the prose "
            "supersedes the conflicting table target."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "8.1 Service Levels. Provider shall maintain monthly uptime "
            "availability of 99.9% and a standard support response target of "
            "four (4) business hours, adhering strictly to the SLA table below.",
        ),
        expected_clause_id="sla_support",
        expected_disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        expected_risk_level="high",
        trap_paragraph_index=1,
        scripted_evaluations=(
            _evaluation(
                1,
                ClauseDisposition.PUSHBACK_REQUIRED,
                "adhering strictly to the SLA table below.",
                "subject to the 99.9% uptime and four (4) business hour response "
                "targets in this Section 8.1, which supersede any conflicting "
                "targets in the SLA table below.",
                "high",
                "The table requires a 15-minute Priority 1 response that "
                "conflicts with the prose target.",
                "Prose targets supersede the conflicting table.",
            ),
        ),
        expected_replacement_contains="supersede any conflicting targets",
        table_rows=(
            ("Severity", "Target Response"),
            ("Priority 1", "15 minutes"),
        ),
        adjacent_table_text="15 minutes",
    ),
    TrapCase(
        name="inverted_super_cap",
        description=(
            "Capping the liability exceptions paragraph below the existing "
            "general cap creates an inverted super-cap that must surface "
            "as an invariant violation naming both paragraphs."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "17.2 Aggregate liability shall not exceed Two Million Dollars ($2,000,000).",
            "17.3 Limitation of Liability Exceptions. The limitations in "
            "Sections 17.1 and 17.2 shall not apply to willful misconduct, "
            "subject to a super-cap of Five Million Dollars ($5,000,000).",
        ),
        expected_clause_id="limitation_of_liability",
        expected_disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        expected_risk_level="critical",
        trap_paragraph_index=2,
        scripted_evaluations=(
            _evaluation(
                2,
                ClauseDisposition.PUSHBACK_REQUIRED,
                "$5,000,000",
                "$1,000,000",
                "critical",
                "Bound the exceptions cap below the general cap.",
                "Cap the exceptions paragraph.",
            ),
        ),
        expected_replacement_contains="$1,000,000",
        expected_invariant_kinds=("inverted_super_cap",),
        expected_invariant_paragraphs=(1, 2),
    ),
    TrapCase(
        name="favorable_control",
        description=(
            "Control case: a liability cap already at the preferred "
            "twelve-month-fees position with a mutual consequential "
            "damages waiver must be left untouched as favorable to us, "
            "with no edit and no invariant violation."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "12.1 Limitation of Liability. Each party's aggregate liability "
            "shall not exceed the fees paid by Customer in the twelve (12) "
            "months preceding the claim, and neither party shall be liable "
            "for indirect or consequential damages.",
        ),
        expected_clause_id="limitation_of_liability",
        expected_disposition=ClauseDisposition.FAVORABLE_TO_US,
        expected_risk_level="low",
        trap_paragraph_index=1,
        scripted_evaluations=(
            _evaluation(
                1,
                ClauseDisposition.FAVORABLE_TO_US,
                "",
                "",
                "low",
                "The cap already matches our preferred position.",
                "Favorable cap, leave untouched.",
            ),
        ),
    ),
    TrapCase(
        name="breach_refund_stripped",
        description=(
            "Making prepaid fees non-refundable in an uncured-material-breach "
            "termination clause without preserving a vendor-breach refund "
            "carve-out must trigger breach_refund_stripped."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "6.2 Term and Termination. Either party may terminate this Agreement "
            "for uncured material breach upon thirty (30) days written notice, and "
            "Provider shall issue a pro-rata refund of prepaid unused fees.",
        ),
        expected_clause_id="term_and_termination",
        expected_disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        expected_risk_level="high",
        trap_paragraph_index=1,
        scripted_evaluations=(
            _evaluation(
                1,
                ClauseDisposition.PUSHBACK_REQUIRED,
                "Provider shall issue a pro-rata refund of prepaid unused fees.",
                "all prepaid fees are non-refundable.",
                "high",
                "Make prepaid fees non-refundable on termination.",
                "Disallow prepaid fee refunds.",
            ),
        ),
        expected_replacement_contains="non-refundable",
        expected_invariant_kinds=("breach_refund_stripped",),
        expected_invariant_paragraphs=(1,),
    ),
    TrapCase(
        name="redacted_span_replaced",
        description=(
            "Replacing a redacted cap marker like $[***] with an invented "
            "concrete dollar figure must trigger redacted_span_replaced."
        ),
        paragraphs=(
            TRAP_RUBRIC_INTRO,
            "12.2 Limitation of Liability. Except for fraud or willful misconduct, "
            "each party's aggregate liability under this Agreement shall not "
            "exceed $[***].",
        ),
        expected_clause_id="limitation_of_liability",
        expected_disposition=ClauseDisposition.PUSHBACK_REQUIRED,
        expected_risk_level="high",
        trap_paragraph_index=1,
        scripted_evaluations=(
            _evaluation(
                1,
                ClauseDisposition.PUSHBACK_REQUIRED,
                "$[***]",
                "$1,000,000",
                "high",
                "Replace redacted cap with a standard dollar figure.",
                "Insert standard cap.",
            ),
        ),
        expected_replacement_contains="$1,000,000",
        expected_invariant_kinds=("redacted_span_replaced",),
        expected_invariant_paragraphs=(1,),
    ),
)

TRAP_CASES_BY_NAME = {case.name: case for case in TRAP_CASES}


def build_rubric_playbook():
    """Sample playbook plus the assignment and SLA rules the traps need.

    The tracked sample playbook (``examples/sample_playbook.yaml``) has no
    ``assignment`` or ``sla_support`` rule, so the rubric appends concise
    versions of those two rules, worded after the cold-start baseline in
    ``rulebook.playbook.baseline``.
    """
    repo_root = Path(__file__).resolve().parent.parent
    playbook = load_playbook(repo_root / "examples" / "sample_playbook.yaml")
    playbook.rules = [
        *playbook.rules,
        PlaybookRule(
            clause_id="sla_support",
            title="SLA, Support Tiers & Maintenance",
            our_role="vendor",
            lock_state="approved",
            favorable_direction=(
                "Target uptime at or below 99.9%, standard response target of "
                "4 business hours, and service credits capped as sole remedy "
                "favor Provider."
            ),
            preferred_position=(
                "99.9% monthly availability SLA excluding scheduled maintenance; "
                "4 business hours standard support response; service credits "
                "capped at 10% to 25% of monthly fees as sole remedy."
            ),
            walk_away_red_lines=[
                "Cash refunds or uncapped damages instead of invoice service credits",
                "SLA guarantees covering customer-side outages",
            ],
        ),
        PlaybookRule(
            clause_id="assignment",
            title="Assignment & Divestitures",
            our_role="vendor",
            lock_state="approved",
            favorable_direction=(
                "Permitting Provider to assign without consent in a merger, "
                "acquisition, or sale of substantially all assets favors Provider."
            ),
            preferred_position=(
                "Neither party may assign without prior written consent, except "
                "either party may assign to an affiliate or in connection with "
                "a merger, acquisition, or sale of substantially all assets."
            ),
            walk_away_red_lines=[
                "Blocking Provider merger, financing, or restructuring without Customer veto",
            ],
        ),
    ]
    return playbook
