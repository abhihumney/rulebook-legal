"""One-click sanitizer: strip internal notes/dividers and re-attribute AI edits before sending."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from lxml import etree

from rulebook.ooxml.parser import (
    W,
    _extract_comment_text,
    check_zip_limits,
    parse_docx,
    parse_xml_bytes,
    resolve_zip_limits,
)
from rulebook.ooxml.redliner import HYPERLINK_REL_TYPE, REL_NS, R

EXTERNAL_PREFIX_RE = re.compile(r"^\s*\[EXTERNAL\]\s*", re.IGNORECASE)
INTERNAL_PREFIX_RE = re.compile(r"^\s*\[INTERNAL\]", re.IGNORECASE)
INTERNAL_DIVIDER_RE = re.compile(r"^\s*---\s*INTERNAL\b", re.IGNORECASE)


def _comment_para_text(p_el: etree._Element) -> str:
    return "".join(t.text for t in p_el.findall(f".//{W}t") if t.text)


def sanitize_docx(
    input_docx: str | Path,
    output_docx: str | Path,
    *,
    agent_author: str = "Rulebook AI",
    target_author: str = "Legal Team",
    strip_internal: bool = True,
    strip_external_prefix: bool = True,
    max_uncompressed_bytes: int | None = None,
    max_zip_entries: int | None = None,
) -> dict[str, int]:
    """Strip internal comments/sections, clean [EXTERNAL] prefixes, and re-attribute AI edits."""
    input_docx = Path(input_docx)
    output_docx = Path(output_docx)
    output_docx.parent.mkdir(parents=True, exist_ok=True)

    limit_bytes, limit_entries = resolve_zip_limits(max_uncompressed_bytes, max_zip_entries)
    with zipfile.ZipFile(input_docx, "r") as zf:
        check_zip_limits(zf.infolist(), limit_bytes, limit_entries)
        zf_files = {name: zf.read(name) for name in zf.namelist()}

    if "word/document.xml" not in zf_files:
        raise ValueError(f"Invalid .docx file (missing word/document.xml): {input_docx}")

    doc_xml = parse_xml_bytes(zf_files["word/document.xml"])
    comments_xml = (
        parse_xml_bytes(zf_files["word/comments.xml"]) if "word/comments.xml" in zf_files else None
    )

    removed_comment_ids: set[str] = set()
    internal_sections_stripped = 0
    external_cleaned = 0
    reattributed = 0
    hyperlinks_pruned = 0

    if comments_xml is not None:
        for c_el in list(comments_xml.findall(f".//{W}comment")):
            cid = c_el.attrib.get(f"{W}id", "")
            ctext = _extract_comment_text(c_el)

            if strip_internal:
                # Case 1: Legacy [INTERNAL]-only comment or divider at the very top
                if INTERNAL_PREFIX_RE.match(ctext) or INTERNAL_DIVIDER_RE.match(ctext):
                    if cid:
                        removed_comment_ids.add(cid)
                    parent = c_el.getparent()
                    if parent is not None:
                        parent.remove(c_el)
                    continue

                # Case 2: Unified comment bubble with customer text above --- INTERNAL divider
                c_paras = list(c_el.findall(f"{W}p"))
                div_idx = next(
                    (
                        idx
                        for idx, p_el in enumerate(c_paras)
                        if INTERNAL_DIVIDER_RE.match(_comment_para_text(p_el))
                    ),
                    None,
                )
                if div_idx is not None:
                    for p_el in c_paras[div_idx:]:
                        c_el.remove(p_el)
                    # Trim trailing blank paragraphs above the divider
                    for p_el in reversed(c_paras[:div_idx]):
                        if not _comment_para_text(p_el).strip():
                            c_el.remove(p_el)
                        else:
                            break
                    internal_sections_stripped += 1

                    # If nothing non-empty remains, remove the whole bubble cleanly
                    if not _extract_comment_text(c_el).strip():
                        if cid:
                            removed_comment_ids.add(cid)
                        parent = c_el.getparent()
                        if parent is not None:
                            parent.remove(c_el)
                        continue

            if strip_external_prefix and EXTERNAL_PREFIX_RE.match(_extract_comment_text(c_el)):
                for t_el in c_el.findall(f".//{W}t"):
                    if t_el.text and EXTERNAL_PREFIX_RE.match(t_el.text):
                        t_el.text = EXTERNAL_PREFIX_RE.sub("", t_el.text, count=1)
                        external_cleaned += 1
                        break

            if agent_author and c_el.attrib.get(f"{W}author") == agent_author:
                c_el.set(f"{W}author", target_author)
                initials = "".join(p[0].upper() for p in target_author.split() if p)[:3] or "LT"
                c_el.set(f"{W}initials", initials)
                reattributed += 1

    # Remove comment range markers & commentReference runs for stripped internal-only comments.
    if removed_comment_ids:
        for tag in (f"{W}commentRangeStart", f"{W}commentRangeEnd"):
            for marker in list(doc_xml.findall(f".//{tag}")):
                if marker.attrib.get(f"{W}id", "") in removed_comment_ids:
                    parent = marker.getparent()
                    if parent is not None:
                        parent.remove(marker)

        for ref in list(doc_xml.findall(f".//{W}commentReference")):
            if ref.attrib.get(f"{W}id", "") in removed_comment_ids:
                r_parent = ref.getparent()
                if r_parent is not None and r_parent.tag == f"{W}r":
                    non_meta = [
                        ch for ch in r_parent if ch.tag not in (f"{W}rPr", f"{W}commentReference")
                    ]
                    if not non_meta:
                        p_parent = r_parent.getparent()
                        if p_parent is not None:
                            p_parent.remove(r_parent)
                    else:
                        r_parent.remove(ref)
                elif r_parent is not None:
                    r_parent.remove(ref)

    # Re-attribute <w:ins> and <w:del> authored by agent_author.
    if agent_author:
        for tag in (f"{W}ins", f"{W}del"):
            for rev in doc_xml.findall(f".//{tag}"):
                if rev.attrib.get(f"{W}author") == agent_author:
                    rev.set(f"{W}author", target_author)
                    reattributed += 1

    # Prune orphaned external hyperlink relationships from word/_rels/comments.xml.rels.
    comments_rels_path = "word/_rels/comments.xml.rels"
    if comments_rels_path in zf_files:
        referenced_rids: set[str] = set()
        if comments_xml is not None:
            for hl in comments_xml.findall(f".//{W}hyperlink"):
                rid = hl.attrib.get(f"{R}id", "")
                if rid:
                    referenced_rids.add(rid)
        comments_rels_xml = parse_xml_bytes(zf_files[comments_rels_path])
        for rel_el in list(comments_rels_xml.findall(f"{{{REL_NS}}}Relationship")):
            if rel_el.attrib.get("Type") == HYPERLINK_REL_TYPE:
                rid = rel_el.attrib.get("Id", "")
                if rid not in referenced_rids:
                    comments_rels_xml.remove(rel_el)
                    hyperlinks_pruned += 1
        if len(comments_rels_xml) == 0:
            zf_files.pop(comments_rels_path, None)
        else:
            zf_files[comments_rels_path] = etree.tostring(
                comments_rels_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
            )

    zf_files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    if comments_xml is not None:
        zf_files["word/comments.xml"] = etree.tostring(
            comments_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
        )

    with zipfile.ZipFile(output_docx, "w", compression=zipfile.ZIP_DEFLATED) as out_zf:
        for name, data in zf_files.items():
            out_zf.writestr(name, data)

    parse_docx(
        output_docx,
        max_uncompressed_bytes=limit_bytes,
        max_zip_entries=limit_entries,
    )

    return {
        "internal_comments_removed": len(removed_comment_ids) + internal_sections_stripped,
        "internal_bubbles_deleted": len(removed_comment_ids),
        "internal_sections_stripped": internal_sections_stripped,
        "external_comments_cleaned": external_cleaned,
        "revisions_reattributed": reattributed,
        "hyperlinks_pruned": hyperlinks_pruned,
    }
