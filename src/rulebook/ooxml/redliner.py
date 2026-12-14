"""Surgical native OOXML Track Changes writer and word-level diff engine."""

from __future__ import annotations

import copy
import difflib
import re
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from lxml import etree

from rulebook import __version__
from rulebook.models import (
    ClauseDisposition,
    DroppedEditNote,
    FailedBatchNote,
    InvariantViolationNote,
    LLMUsage,
    ReviewManifest,
    ReviewRevisionRecord,
    SurgicalEdit,
)
from rulebook.ooxml.parser import (
    W_NS,
    XML_SPACE,
    W,
    check_zip_limits,
    parse_docx,
    parse_xml_bytes,
    resolve_zip_limits,
)

CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
R = f"{{{R_NS}}}"
COMMENTS_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"
)
COMMENTS_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
HYPERLINK_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
STYLES_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"
BAD_STYLES_CONTENT_TYPE = "application/vnd.openxmlformats-package.styles+xml"

TOKEN_RE = re.compile(r"\S+|\s+")
INTERNAL_DIVIDER = "--- INTERNAL (auto-removed before sending) ---"
_LEGACY_TAG_RE = re.compile(r"^\s*\[(?:INTERNAL|EXTERNAL)\]\s*", re.IGNORECASE)
_LINK_TOKEN_RE = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)|(https?://[^\s<>)\]]+)")


def compute_word_diff_ratio(before: str, after: str) -> float:
    """Compute word-level change ratio in [0.0, 1.0] between two spans."""
    b_words = re.findall(r"\S+", before)
    a_words = re.findall(r"\S+", after)
    if not b_words and not a_words:
        return 0.0
    if not b_words:
        return 1.0
    sm = difflib.SequenceMatcher(None, b_words, a_words)
    unchanged = sum(block.size for block in sm.get_matching_blocks())
    total = max(len(b_words), len(a_words))
    return round(max(0.0, min(1.0, 1.0 - (unchanged / total))), 4)


def _find_max_id(doc_xml: etree._Element, comments_xml: etree._Element | None) -> int:
    max_id = 0
    for root in (doc_xml, comments_xml):
        if root is None:
            continue
        for el in root.iter():
            raw = el.attrib.get(f"{W}id")
            if raw is not None:
                try:
                    val = int(raw)
                    max_id = max(max_id, val)
                except ValueError:
                    pass
    return max_id


def _make_run(
    text: str, r_pr: etree._Element | None = None, deleted: bool = False
) -> etree._Element:
    r = etree.Element(f"{W}r")
    if r_pr is not None:
        r.append(copy.deepcopy(r_pr))
    t_tag = f"{W}delText" if deleted else f"{W}t"
    t = etree.SubElement(r, t_tag)
    if text.startswith(" ") or text.endswith(" ") or "\t" in text or "  " in text:
        t.set(XML_SPACE, "preserve")
    t.text = text
    return r


def _run_visible_text(r_el: etree._Element) -> str:
    parts: list[str] = []
    for child in r_el:
        if child.tag == f"{W}t" and child.text:
            parts.append(child.text)
        elif child.tag == f"{W}tab":
            parts.append("\t")
        elif child.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts)


@dataclass
class _VisibleSegment:
    """A direct <w:r> or <w:ins> child of <w:p> contributing to text_accepted."""

    el: etree._Element
    start: int
    end: int
    text: str
    char_rpr: list[etree._Element | None]
    ins_meta: dict[str, str] | None = None


def _make_ins_wrapper(
    run_el: etree._Element,
    author: str,
    date_iso: str,
    rev_id: str,
) -> etree._Element:
    ins_el = etree.Element(f"{W}ins")
    ins_el.set(f"{W}id", rev_id)
    if author:
        ins_el.set(f"{W}author", author)
    if date_iso:
        ins_el.set(f"{W}date", date_iso)
    ins_el.append(run_el)
    return ins_el


def _extract_visible_segments(p_el: etree._Element) -> list[_VisibleSegment]:
    """Collect direct <w:r> and <w:ins> children of <w:p> matching text_accepted."""
    segments: list[_VisibleSegment] = []
    cursor = 0
    for child in list(p_el):
        if child.tag == f"{W}r":
            txt = _run_visible_text(child)
            if txt:
                r_pr = child.find(f"{W}rPr")
                segments.append(
                    _VisibleSegment(
                        el=child,
                        start=cursor,
                        end=cursor + len(txt),
                        text=txt,
                        char_rpr=[r_pr] * len(txt),
                        ins_meta=None,
                    )
                )
                cursor += len(txt)
        elif child.tag == f"{W}ins":
            parts: list[str] = []
            char_rpr: list[etree._Element | None] = []
            for sub in child.iter():
                if sub.tag == f"{W}del":
                    continue
                if sub.tag == f"{W}r":
                    # Skip runs nested inside <w:del>
                    anc_del = False
                    parent = sub.getparent()
                    while parent is not None and parent is not child:
                        if parent.tag == f"{W}del":
                            anc_del = True
                            break
                        parent = parent.getparent()
                    if anc_del:
                        continue
                    txt = _run_visible_text(sub)
                    if txt:
                        r_pr = sub.find(f"{W}rPr")
                        parts.append(txt)
                        char_rpr.extend([r_pr] * len(txt))
            full_ins = "".join(parts)
            if full_ins:
                segments.append(
                    _VisibleSegment(
                        el=child,
                        start=cursor,
                        end=cursor + len(full_ins),
                        text=full_ins,
                        char_rpr=char_rpr,
                        ins_meta={
                            "id": child.attrib.get(f"{W}id", ""),
                            "author": child.attrib.get(f"{W}author", ""),
                            "date": child.attrib.get(f"{W}date", ""),
                        },
                    )
                )
                cursor += len(full_ins)
    return segments


def _find_span_offsets(full_text: str, target_span: str) -> tuple[int, int] | None:
    if not target_span:
        return None
    idx = full_text.find(target_span)
    if idx != -1:
        return idx, idx + len(target_span)

    # Whitespace-flexible match
    tokens = re.escape(target_span.strip()).split(r"\ ")
    pattern = r"\s+".join(t for t in tokens if t)
    if pattern:
        m = re.search(pattern, full_text)
        if m:
            return m.start(), m.end()

    # Case-insensitive fallback
    idx_ci = full_text.lower().find(target_span.lower())
    if idx_ci != -1:
        return idx_ci, idx_ci + len(target_span)
    return None


def normalize_span_boundaries(
    full_text: str, span_start: int, span_end: int, replacement_span: str
) -> tuple[int, int, str]:
    """Adjust span boundaries and replacement spacing to avoid punctuation/whitespace artifacts."""
    replacement_span = re.sub(r"(?<=[A-Za-z0-9)\"']) +([,.;:])", r"\1", replacement_span)
    replacement_span = re.sub(r" {2,}", " ", replacement_span)

    if (
        span_start > 0
        and full_text[span_start - 1] in (" ", "\t")
        and (
            (replacement_span and replacement_span[0] in ",.;:)]}")
            or (
                replacement_span == ""
                and span_end < len(full_text)
                and full_text[span_end] in " \t,.;:)]}"
            )
        )
    ):
        span_start -= 1

    if (
        replacement_span.endswith(" ")
        and span_end < len(full_text)
        and full_text[span_end] in " \t,.;:)]}"
    ):
        replacement_span = replacement_span[:-1]

    # Symmetric word-boundary spacing guards: prevent word collisions like "cureand"
    # when replacing a punctuation-prefixed/suffixed span with alphanumeric text.
    if replacement_span:
        if span_start > 0:
            prev_ch = full_text[span_start - 1]
            orig_first = full_text[span_start] if span_start < span_end else ""
            if (
                (prev_ch.isalnum() or prev_ch in ")]}")
                and replacement_span[0].isalnum()
                and not (prev_ch.isalnum() and orig_first.isalnum())
            ):
                replacement_span = f" {replacement_span}"

        if span_end < len(full_text):
            next_ch = full_text[span_end]
            orig_last = full_text[span_end - 1] if span_end > span_start else ""
            needs_trailing_space = (
                next_ch.isalnum()
                and (replacement_span[-1].isalnum() or replacement_span[-1] in ")]}")
                and not (orig_last.isalnum() and next_ch.isalnum())
            ) or (
                orig_last in (" ", "\t")
                and (next_ch.isalnum() or next_ch in "([{")
                and (replacement_span[-1].isalnum() or replacement_span[-1] in ")]},.;:")
            )
            if needs_trailing_space:
                replacement_span = f"{replacement_span} "

    return span_start, span_end, replacement_span


def _normalize_relationships_xml(raw: bytes | None) -> etree._Element:
    """Ensure OPC .rels XML uses canonical REL_NS and strictly unique Relationship Ids."""
    if raw is None:
        return etree.Element("Relationships", nsmap={None: REL_NS})

    parsed = parse_xml_bytes(raw)
    children = [
        el
        for el in parsed
        if isinstance(el.tag, str) and etree.QName(el).localname == "Relationship"
    ]
    seen_ids = [el.attrib.get("Id", "") for el in children]
    has_dups = len(seen_ids) != len(set(seen_ids)) or any(not rid for rid in seen_ids)
    needs_ns_fix = parsed.tag != f"{{{REL_NS}}}Relationships" or any(
        el.tag != f"{{{REL_NS}}}Relationship" for el in children
    )
    if not needs_ns_fix and not has_dups:
        return parsed

    existing_nums: list[int] = []
    for rid in seen_ids:
        m = re.fullmatch(r"rId(\d+)", rid)
        if m:
            existing_nums.append(int(m.group(1)))
    next_num = (max(existing_nums) + 1) if existing_nums else 1

    rebuilt = etree.Element("Relationships", nsmap={None: REL_NS})
    used_ids: set[str] = set()
    for el in children:
        attrs = dict(el.attrib)
        rid = attrs.get("Id", "")
        if not rid or rid in used_ids:
            while f"rId{next_num}" in used_ids:
                next_num += 1
            rid = f"rId{next_num}"
            next_num += 1
            attrs["Id"] = rid
        used_ids.add(rid)
        rel = etree.SubElement(rebuilt, f"{{{REL_NS}}}Relationship")
        for k, v in attrs.items():
            rel.set(k, v)
    return rebuilt


def _ensure_comments_infrastructure(
    zf_files: dict[str, bytes],
) -> tuple[etree._Element, etree._Element, etree._Element, etree._Element]:
    """Load or create word/comments.xml, [Content_Types].xml, document.xml.rels, and comments.xml.rels."""
    if "word/comments.xml" in zf_files:
        comments_xml = parse_xml_bytes(zf_files["word/comments.xml"])
        if "r" not in (comments_xml.nsmap or {}):
            merged_ns = {**(comments_xml.nsmap or {}), "w": W_NS, "r": R_NS}
            rebuilt = etree.Element(f"{W}comments", nsmap=merged_ns)
            for k, v in comments_xml.attrib.items():
                rebuilt.set(k, v)
            for child in list(comments_xml):
                rebuilt.append(child)
            comments_xml = rebuilt
    else:
        comments_xml = etree.Element(f"{W}comments", nsmap={"w": W_NS, "r": R_NS})

    ct_xml = parse_xml_bytes(zf_files["[Content_Types].xml"])
    has_ct = False
    for el in ct_xml.findall(f"{{{CT_NS}}}Override"):
        part_name = el.attrib.get("PartName")
        if part_name == "/word/comments.xml":
            has_ct = True
        elif (
            part_name == "/word/styles.xml"
            and el.attrib.get("ContentType") == BAD_STYLES_CONTENT_TYPE
        ):
            el.set("ContentType", STYLES_CONTENT_TYPE)
    if not has_ct:
        ov = etree.SubElement(ct_xml, f"{{{CT_NS}}}Override")
        ov.set("PartName", "/word/comments.xml")
        ov.set("ContentType", COMMENTS_CONTENT_TYPE)

    rels_path = "word/_rels/document.xml.rels"
    rels_xml = _normalize_relationships_xml(zf_files.get(rels_path))

    has_rel = any(
        el.attrib.get("Type") == COMMENTS_REL_TYPE
        for el in rels_xml.findall(f"{{{REL_NS}}}Relationship")
    )
    if not has_rel:
        existing_nums: list[int] = []
        used_rids: set[str] = set()
        for el in rels_xml.findall(f"{{{REL_NS}}}Relationship"):
            rid = el.attrib.get("Id", "")
            if rid:
                used_rids.add(rid)
            m = re.match(r"rId(\d+)", rid)
            if m:
                existing_nums.append(int(m.group(1)))
        next_num = (max(existing_nums) + 1) if existing_nums else 1
        while f"rId{next_num}" in used_rids:
            next_num += 1
        next_rid = f"rId{next_num}"
        rel = etree.SubElement(rels_xml, f"{{{REL_NS}}}Relationship")
        rel.set("Id", next_rid)
        rel.set("Type", COMMENTS_REL_TYPE)
        rel.set("Target", "comments.xml")

    comments_rels_path = "word/_rels/comments.xml.rels"
    comments_rels_xml = _normalize_relationships_xml(zf_files.get(comments_rels_path))

    return comments_xml, ct_xml, rels_xml, comments_rels_xml


def _register_comment_hyperlink(comments_rels_xml: etree._Element, url: str) -> str:
    """Register an external hyperlink relationship in word/_rels/comments.xml.rels."""
    existing_nums: list[int] = []
    for el in comments_rels_xml.findall(f"{{{REL_NS}}}Relationship"):
        if el.attrib.get("Type") == HYPERLINK_REL_TYPE and el.attrib.get("Target") == url:
            return str(el.attrib.get("Id", "rId1"))
        rid = el.attrib.get("Id", "")
        m = re.match(r"rId(\d+)", rid)
        if m:
            existing_nums.append(int(m.group(1)))
    next_rid = f"rId{(max(existing_nums) + 1) if existing_nums else 1}"
    rel = etree.SubElement(comments_rels_xml, f"{{{REL_NS}}}Relationship")
    rel.set("Id", next_rid)
    rel.set("Type", HYPERLINK_REL_TYPE)
    rel.set("Target", url)
    rel.set("TargetMode", "External")
    return next_rid


def _make_hyperlink_node(label: str, r_id: str) -> etree._Element:
    """Build a styled OOXML <w:hyperlink r:id='...'> element for comment text."""
    hl = etree.Element(f"{W}hyperlink")
    hl.set(f"{R}id", r_id)
    r_pr = etree.Element(f"{W}rPr")
    color = etree.SubElement(r_pr, f"{W}color")
    color.set(f"{W}val", "0563C1")
    u = etree.SubElement(r_pr, f"{W}u")
    u.set(f"{W}val", "single")
    hl.append(_make_run(label, r_pr))
    return hl


def _append_comment(
    comments_xml: etree._Element,
    comment_id: str,
    author: str,
    date_iso: str,
    text: str,
    comments_rels_xml: etree._Element | None = None,
) -> None:
    initials = "".join(part[0].upper() for part in author.split() if part)[:3] or "RB"
    c_el = etree.SubElement(comments_xml, f"{W}comment")
    c_el.set(f"{W}id", comment_id)
    c_el.set(f"{W}author", author)
    c_el.set(f"{W}date", date_iso)
    c_el.set(f"{W}initials", initials)
    for line in text.splitlines() or [""]:
        p = etree.SubElement(c_el, f"{W}p")
        if comments_rels_xml is None:
            p.append(_make_run(line))
            continue

        pos = 0
        for m in _LINK_TOKEN_RE.finditer(line):
            if m.start() > pos:
                p.append(_make_run(line[pos : m.start()]))

            if m.group(1) is not None and m.group(2) is not None:
                label = m.group(1)
                url = m.group(2)
                trailing = ""
            else:
                raw_url = m.group(3) or ""
                url = raw_url.rstrip(".,;:!?")
                trailing = raw_url[len(url) :]
                label = url

            if url:
                rid = _register_comment_hyperlink(comments_rels_xml, url)
                p.append(_make_hyperlink_node(label, rid))
            elif m.group(0):
                p.append(_make_run(m.group(0)))

            if trailing:
                p.append(_make_run(trailing))
            pos = m.end()

        if pos == 0:
            p.append(_make_run(line))
        elif pos < len(line):
            p.append(_make_run(line[pos:]))


def _apply_span_diff_to_paragraph(
    p_el: etree._Element,
    target_span: str,
    replacement_span: str,
    author: str,
    date_iso: str,
    next_id_fn: Callable[[], int],
) -> tuple[list[str], etree._Element | None, etree._Element | None]:
    """Splice minimal word-level <w:ins>/<w:del> elements into p_el.

    Returns (revision_ids, first_anchor_el, last_anchor_el).
    """
    # Strip proofErr markers inside p_el so split runs stay contiguous and clean.
    for pe in list(p_el.findall(f"{W}proofErr")):
        p_el.remove(pe)

    segments = _extract_visible_segments(p_el)
    if not segments:
        return [], None, None

    full_text = "".join(seg.text for seg in segments)
    offsets = _find_span_offsets(full_text, target_span)
    if offsets is None:
        return [], None, None
    span_start, span_end = offsets
    span_start, span_end, replacement_span = normalize_span_boundaries(
        full_text, span_start, span_end, replacement_span
    )
    matched_exact = full_text[span_start:span_end]

    # Locate overlapping visible segments (<w:r> or <w:ins>) and determine insertion index.
    overlapping = [seg for seg in segments if seg.end > span_start and seg.start < span_end]
    if not overlapping:
        return [], None, None

    first_seg = overlapping[0]
    last_seg = overlapping[-1]

    insert_pos = list(p_el).index(first_seg.el)
    prefix_text = first_seg.text[: max(0, span_start - first_seg.start)]
    suffix_text = last_seg.text[max(0, span_end - last_seg.start) :]
    first_rpr = first_seg.char_rpr[0] if first_seg.char_rpr else None
    last_rpr = last_seg.char_rpr[-1] if last_seg.char_rpr else None

    # Rescue any comment/bookmark markers or non-text runs inside removed <w:ins> segments.
    rescued_markers: list[etree._Element] = []
    for seg in overlapping:
        if seg.el.tag == f"{W}ins":
            for child in list(seg.el):
                if child.tag != f"{W}r" or not _run_visible_text(child):
                    rescued_markers.append(child)
        p_el.remove(seg.el)

    new_nodes: list[etree._Element] = list(rescued_markers)
    if prefix_text:
        p_run = _make_run(prefix_text, first_rpr)
        if first_seg.ins_meta is not None:
            new_nodes.append(
                _make_ins_wrapper(
                    p_run,
                    first_seg.ins_meta.get("author", ""),
                    first_seg.ins_meta.get("date", ""),
                    str(next_id_fn()),
                )
            )
        else:
            new_nodes.append(p_run)

    # Build character->rPr and character->ins_meta lookups over matched_exact.
    char_rpr: list[etree._Element | None] = []
    char_ins_meta: list[dict[str, str] | None] = []
    for seg in overlapping:
        ov_s = max(span_start, seg.start)
        ov_e = min(span_end, seg.end)
        local_s = max(0, ov_s - seg.start)
        local_e = max(local_s, ov_e - seg.start)
        for idx_c in range(local_s, local_e):
            char_rpr.append(seg.char_rpr[idx_c] if idx_c < len(seg.char_rpr) else None)
            char_ins_meta.append(seg.ins_meta)

    def rpr_at(char_idx: int) -> etree._Element | None:
        if not char_rpr:
            return first_rpr
        clamped = max(0, min(len(char_rpr) - 1, char_idx))
        return char_rpr[clamped]

    old_tokens = TOKEN_RE.findall(matched_exact)
    new_tokens = TOKEN_RE.findall(replacement_span)
    sm = difflib.SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    raw_ops = sm.get_opcodes()

    # Merge adjacent change ops separated only by a whitespace-only equal token
    # so Word shows one clean deletion + insertion (e.g. "ninety (90)" -> "thirty (30)").
    merged_ops: list[tuple[str, int, int, int, int]] = []
    idx_op = 0
    while idx_op < len(raw_ops):
        tag, i1, i2, j1, j2 = raw_ops[idx_op]
        if (
            tag != "equal"
            and idx_op + 2 < len(raw_ops)
            and raw_ops[idx_op + 1][0] == "equal"
            and raw_ops[idx_op + 2][0] != "equal"
            and "".join(old_tokens[raw_ops[idx_op + 1][1] : raw_ops[idx_op + 1][2]]).strip() == ""
        ):
            # Merge current + whitespace equal + next change op (and any further chain)
            end_i2 = raw_ops[idx_op + 2][2]
            end_j2 = raw_ops[idx_op + 2][4]
            idx_op += 3
            while (
                idx_op + 1 < len(raw_ops)
                and raw_ops[idx_op][0] == "equal"
                and raw_ops[idx_op + 1][0] != "equal"
                and "".join(old_tokens[raw_ops[idx_op][1] : raw_ops[idx_op][2]]).strip() == ""
            ):
                end_i2 = raw_ops[idx_op + 1][2]
                end_j2 = raw_ops[idx_op + 1][4]
                idx_op += 2
            merged_ops.append(("replace", i1, end_i2, j1, end_j2))
            continue
        merged_ops.append((tag, i1, i2, j1, j2))
        idx_op += 1

    revision_ids: list[str] = []
    anchor_nodes: list[etree._Element] = []
    old_char_cursor = 0

    for op_tag, i1, i2, j1, j2 in merged_ops:
        old_seg = "".join(old_tokens[i1:i2])
        new_seg = "".join(new_tokens[j1:j2])
        seg_rpr = rpr_at(old_char_cursor)

        if op_tag == "equal":
            # Split equal segment by counterparty <w:ins> provenance if needed.
            seg_len = len(old_seg)
            sub_start = 0
            while sub_start < seg_len:
                c_idx = (
                    min(len(char_ins_meta) - 1, old_char_cursor + sub_start) if char_ins_meta else 0
                )
                cur_meta = char_ins_meta[c_idx] if char_ins_meta else None
                sub_end = sub_start + 1
                while sub_end < seg_len:
                    nxt_idx = (
                        min(len(char_ins_meta) - 1, old_char_cursor + sub_end)
                        if char_ins_meta
                        else 0
                    )
                    nxt_meta = char_ins_meta[nxt_idx] if char_ins_meta else None
                    if nxt_meta != cur_meta:
                        break
                    sub_end += 1
                sub_txt = old_seg[sub_start:sub_end]
                sub_rpr = rpr_at(old_char_cursor + sub_start)
                node = _make_run(sub_txt, sub_rpr)
                if cur_meta is not None:
                    node = _make_ins_wrapper(
                        node,
                        cur_meta.get("author", ""),
                        cur_meta.get("date", ""),
                        str(next_id_fn()),
                    )
                new_nodes.append(node)
                anchor_nodes.append(node)
                sub_start = sub_end
        elif op_tag in ("delete", "replace"):
            if old_seg:
                del_id = str(next_id_fn())
                revision_ids.append(del_id)
                del_el = etree.Element(f"{W}del")
                del_el.set(f"{W}id", del_id)
                del_el.set(f"{W}author", author)
                del_el.set(f"{W}date", date_iso)
                del_el.append(_make_run(old_seg, seg_rpr, deleted=True))
                new_nodes.append(del_el)
                anchor_nodes.append(del_el)
            if op_tag == "replace" and new_seg:
                ins_id = str(next_id_fn())
                revision_ids.append(ins_id)
                ins_el = etree.Element(f"{W}ins")
                ins_el.set(f"{W}id", ins_id)
                ins_el.set(f"{W}author", author)
                ins_el.set(f"{W}date", date_iso)
                ins_el.append(_make_run(new_seg, seg_rpr, deleted=False))
                new_nodes.append(ins_el)
                anchor_nodes.append(ins_el)
        elif op_tag == "insert" and new_seg:
            ins_id = str(next_id_fn())
            revision_ids.append(ins_id)
            ins_el = etree.Element(f"{W}ins")
            ins_el.set(f"{W}id", ins_id)
            ins_el.set(f"{W}author", author)
            ins_el.set(f"{W}date", date_iso)
            ins_el.append(_make_run(new_seg, seg_rpr, deleted=False))
            new_nodes.append(ins_el)
            anchor_nodes.append(ins_el)

        old_char_cursor += len(old_seg)

    if suffix_text:
        s_run = _make_run(suffix_text, last_rpr)
        if last_seg.ins_meta is not None:
            new_nodes.append(
                _make_ins_wrapper(
                    s_run,
                    last_seg.ins_meta.get("author", ""),
                    last_seg.ins_meta.get("date", ""),
                    str(next_id_fn()),
                )
            )
        else:
            new_nodes.append(s_run)

    for offset, node in enumerate(new_nodes):
        p_el.insert(insert_pos + offset, node)

    first_anchor = anchor_nodes[0] if anchor_nodes else new_nodes[0]
    last_anchor = anchor_nodes[-1] if anchor_nodes else new_nodes[-1]
    return revision_ids, first_anchor, last_anchor


def _attach_comments_around(
    p_el: etree._Element,
    first_anchor: etree._Element | None,
    last_anchor: etree._Element | None,
    comments_xml: etree._Element,
    edit: SurgicalEdit,
    author: str,
    date_iso: str,
    next_id_fn: Callable[[], int],
    comments_rels_xml: etree._Element | None = None,
) -> list[str]:
    """Attach ONE unified comment bubble combining customer rationale and internal notes."""
    comment_ids: list[str] = []

    ext_txt = _LEGACY_TAG_RE.sub("", edit.external_comment).strip() if edit.external_comment else ""
    int_txt = _LEGACY_TAG_RE.sub("", edit.internal_comment).strip() if edit.internal_comment else ""

    if ext_txt and int_txt:
        combined = f"{ext_txt}\n\n{INTERNAL_DIVIDER}\n{int_txt}"
    elif int_txt:
        combined = f"{INTERNAL_DIVIDER}\n{int_txt}"
    elif ext_txt:
        combined = ext_txt
    else:
        return comment_ids

    comment_payloads = [combined]

    children = list(p_el)
    if first_anchor is None or first_anchor not in children:
        # Anchor across the whole paragraph content after <w:pPr>.
        start_idx = 1 if (children and children[0].tag == f"{W}pPr") else 0
        end_idx = len(children)
    else:
        start_idx = children.index(first_anchor)
        end_idx = (
            (children.index(last_anchor) + 1) if (last_anchor in children) else (start_idx + 1)
        )

    for payload in comment_payloads:
        cid = str(next_id_fn())
        comment_ids.append(cid)
        _append_comment(
            comments_xml,
            cid,
            author,
            date_iso,
            payload,
            comments_rels_xml=comments_rels_xml,
        )

        c_start = etree.Element(f"{W}commentRangeStart")
        c_start.set(f"{W}id", cid)
        p_el.insert(start_idx, c_start)
        end_idx += 1

        c_end = etree.Element(f"{W}commentRangeEnd")
        c_end.set(f"{W}id", cid)
        p_el.insert(end_idx, c_end)
        end_idx += 1

        c_ref_run = etree.Element(f"{W}r")
        c_ref = etree.SubElement(c_ref_run, f"{W}commentReference")
        c_ref.set(f"{W}id", cid)
        p_el.insert(end_idx, c_ref_run)
        end_idx += 1

    return comment_ids


def apply_surgical_redlines(
    input_docx: str | Path,
    output_docx: str | Path,
    edits: list[SurgicalEdit],
    *,
    author: str = "Rulebook AI",
    playbook_version: str = __version__,
    deal_value: float | None = None,
    our_role: str = "vendor",
    paper_type: Literal["customer_paper", "our_paper"] = "customer_paper",
    matched_template: str = "",
    template_similarity: float = 0.0,
    triage_matched_count: int = 0,
    usage: LLMUsage | None = None,
    timestamp: str | None = None,
    untouched_favorable: list | None = None,
    review_status: Literal["completed", "incomplete"] = "completed",
    total_batches: int = 0,
    completed_batches: int = 0,
    failed_batches: list[FailedBatchNote] | None = None,
    invariant_violations: list[InvariantViolationNote] | None = None,
    dropped_edits: list[DroppedEditNote] | None = None,
    max_uncompressed_bytes: int | None = None,
    max_zip_entries: int | None = None,
) -> ReviewManifest:
    """Apply SurgicalEdits to a .docx file as native OOXML Track Changes and comments."""
    input_docx = Path(input_docx)
    output_docx = Path(output_docx)
    output_docx.parent.mkdir(parents=True, exist_ok=True)

    date_iso = timestamp or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    limit_bytes, limit_entries = resolve_zip_limits(max_uncompressed_bytes, max_zip_entries)
    with zipfile.ZipFile(input_docx, "r") as zf:
        check_zip_limits(zf.infolist(), limit_bytes, limit_entries)
        zf_files = {name: zf.read(name) for name in zf.namelist()}

    doc_xml = parse_xml_bytes(zf_files["word/document.xml"])
    comments_xml, ct_xml, rels_xml, comments_rels_xml = _ensure_comments_infrastructure(zf_files)

    id_counter = _find_max_id(doc_xml, comments_xml)

    def next_id() -> int:
        nonlocal id_counter
        id_counter += 1
        return id_counter

    body = doc_xml.find(f"{W}body")
    if body is None:
        raise ValueError(f"Document has no <w:body>: {input_docx}")

    p_elements = doc_xml.findall(f".//{W}body//{W}p")
    # Also map normalized accepted text for fallback matching if indices shifted.
    parsed_before = parse_docx(
        input_docx,
        max_uncompressed_bytes=limit_bytes,
        max_zip_entries=limit_entries,
    )
    hash_to_idx = {p.text_hash: p.index for p in parsed_before.paragraphs if p.text_hash}

    records: list[ReviewRevisionRecord] = []
    # Process missing-clause insertions in reverse paragraph order so earlier indices stay valid.
    actionable_edits = [
        e
        for e in edits
        if e.disposition
        in {
            ClauseDisposition.PUSHBACK_REQUIRED,
            ClauseDisposition.WALK_AWAY_ESCALATION,
            ClauseDisposition.MISSING_REQUIRED_CLAUSE,
        }
    ]

    span_edits = [
        e for e in actionable_edits if e.disposition != ClauseDisposition.MISSING_REQUIRED_CLAUSE
    ]
    missing_edits = sorted(
        [e for e in actionable_edits if e.disposition == ClauseDisposition.MISSING_REQUIRED_CLAUSE],
        key=lambda e: e.paragraph_index,
        reverse=True,
    )

    for edit in span_edits:
        target_idx = edit.paragraph_index
        if target_idx < 0 or target_idx >= len(p_elements):
            if edit.paragraph_hash and edit.paragraph_hash in hash_to_idx:
                target_idx = hash_to_idx[edit.paragraph_hash]
            else:
                continue

        p_el = p_elements[target_idx]
        rev_ids, first_anchor, last_anchor = _apply_span_diff_to_paragraph(
            p_el,
            edit.target_span,
            edit.replacement_span,
            author,
            date_iso,
            next_id,
        )
        if not rev_ids and edit.target_span:
            # Fallback: search all paragraphs for target_span if index/hash didn't match.
            for candidate_p in p_elements:
                candidate_segs = _extract_visible_segments(candidate_p)
                candidate_txt = "".join(seg.text for seg in candidate_segs)
                if _find_span_offsets(candidate_txt, edit.target_span) is not None:
                    p_el = candidate_p
                    rev_ids, first_anchor, last_anchor = _apply_span_diff_to_paragraph(
                        p_el,
                        edit.target_span,
                        edit.replacement_span,
                        author,
                        date_iso,
                        next_id,
                    )
                    break

        comment_ids = _attach_comments_around(
            p_el,
            first_anchor,
            last_anchor,
            comments_xml,
            edit,
            author,
            date_iso,
            next_id,
            comments_rels_xml=comments_rels_xml,
        )
        if rev_ids or comment_ids:
            records.append(
                ReviewRevisionRecord(revision_ids=rev_ids, comment_ids=comment_ids, edit=edit)
            )

    for edit in missing_edits:
        anchor_idx = max(0, min(len(p_elements) - 1, edit.paragraph_index)) if p_elements else 0
        new_p = etree.Element(f"{W}p")
        ins_id = str(next_id())
        ins_el = etree.SubElement(new_p, f"{W}ins")
        ins_el.set(f"{W}id", ins_id)
        ins_el.set(f"{W}author", author)
        ins_el.set(f"{W}date", date_iso)
        ins_el.append(_make_run(edit.replacement_span))

        if p_elements:
            anchor_p = p_elements[anchor_idx]
            parent = anchor_p.getparent()
            if parent is not None:
                pos = list(parent).index(anchor_p) + 1
                parent.insert(pos, new_p)
            else:
                body.append(new_p)
        else:
            body.append(new_p)

        comment_ids = _attach_comments_around(
            new_p,
            ins_el,
            ins_el,
            comments_xml,
            edit,
            author,
            date_iso,
            next_id,
            comments_rels_xml=comments_rels_xml,
        )
        records.append(
            ReviewRevisionRecord(revision_ids=[ins_id], comment_ids=comment_ids, edit=edit)
        )

    failed_list = list(failed_batches or [])
    if failed_list and p_elements:
        anchor_p = next(
            (
                p
                for p in p_elements
                if "".join(seg.text for seg in _extract_visible_segments(p)).strip()
            ),
            p_elements[0],
        )
        skipped_names = list(
            dict.fromkeys(
                fb.clause_id.replace("_", " ").title() for fb in failed_list if fb.clause_id
            )
        )
        first_err = next((fb.error_message for fb in failed_list if fb.error_message), "")
        warn_lines = [
            "WARNING: INCOMPLETE AI REVIEW - DO NOT TREAT AS FULL REVIEW.",
            f"Only {completed_batches} of {total_batches} clause group(s) were reviewed.",
            f"Skipped / unreviewed sections: {', '.join(skipped_names) or 'Unknown'}.",
        ]
        if first_err:
            warn_lines.append(f"Cause: {first_err}")
        warn_lines.append(
            "Action required: Manually review the skipped sections above or re-run after resolving the provider error."
        )
        warn_edit = SurgicalEdit(
            paragraph_index=0,
            clause_id="incomplete_review_warning",
            disposition=ClauseDisposition.WALK_AWAY_ESCALATION,
            internal_comment="\n".join(warn_lines),
            external_comment="",
            risk_level="critical",
        )
        _attach_comments_around(
            anchor_p,
            None,
            None,
            comments_xml,
            warn_edit,
            author,
            date_iso,
            next_id,
            comments_rels_xml=comments_rels_xml,
        )

    if len(body) == 0 or body[-1].tag != f"{W}sectPr":
        sect_pr = etree.SubElement(body, f"{W}sectPr")
        pg_sz = etree.SubElement(sect_pr, f"{W}pgSz")
        pg_sz.set(f"{W}w", "12240")
        pg_sz.set(f"{W}h", "15840")
        pg_mar = etree.SubElement(sect_pr, f"{W}pgMar")
        pg_mar.set(f"{W}top", "1440")
        pg_mar.set(f"{W}right", "1440")
        pg_mar.set(f"{W}bottom", "1440")
        pg_mar.set(f"{W}left", "1440")
        pg_mar.set(f"{W}header", "720")
        pg_mar.set(f"{W}footer", "720")
        pg_mar.set(f"{W}gutter", "0")

    zf_files["word/document.xml"] = etree.tostring(
        doc_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    zf_files["word/comments.xml"] = etree.tostring(
        comments_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    zf_files["[Content_Types].xml"] = etree.tostring(
        ct_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    zf_files["word/_rels/document.xml.rels"] = etree.tostring(
        rels_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    if len(comments_rels_xml) > 0 or "word/_rels/comments.xml.rels" in zf_files:
        zf_files["word/_rels/comments.xml.rels"] = etree.tostring(
            comments_rels_xml, xml_declaration=True, encoding="UTF-8", standalone="yes"
        )

    with zipfile.ZipFile(output_docx, "w", compression=zipfile.ZIP_DEFLATED) as out_zf:
        for name, data in zf_files.items():
            out_zf.writestr(name, data)

    # Validate output docx opens and parses cleanly.
    parse_docx(output_docx)

    return ReviewManifest(
        run_id=str(uuid.uuid4())[:12],
        created_at=date_iso,
        source_docx=str(input_docx),
        output_docx=str(output_docx),
        playbook_version=playbook_version,
        deal_value=deal_value,
        our_role="customer" if our_role == "customer" else "vendor",
        paper_type=paper_type,
        matched_template=matched_template,
        template_similarity=template_similarity,
        triage_matched_count=triage_matched_count,
        review_status=review_status,
        total_batches=total_batches,
        completed_batches=completed_batches,
        failed_batches=failed_list,
        invariant_violations=invariant_violations or [],
        dropped_edits=dropped_edits or [],
        usage=usage or LLMUsage(),
        records=records,
        untouched_favorable=untouched_favorable or [],
    )
