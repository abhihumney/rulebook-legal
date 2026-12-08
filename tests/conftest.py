"""Synthetic anonymized OOXML (.docx) builders for unit & integration tests."""

from __future__ import annotations

import zipfile
from pathlib import Path

from lxml import etree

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

    if include_table:
        tbl = etree.SubElement(body, f"{W}tbl")
        tr = etree.SubElement(tbl, f"{W}tr")
        tc = etree.SubElement(tr, f"{W}tc")
        tp = etree.SubElement(tc, f"{W}p")
        tr_r = etree.SubElement(tp, f"{W}r")
        tt = etree.SubElement(tr_r, f"{W}t")
        tt.text = "Table Summary: Standard SLA 99.9% uptime."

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
