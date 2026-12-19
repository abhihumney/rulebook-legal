"""OOXML (.docx) and PDF structural document parser preserving revisions and comments."""

from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path

from lxml import etree
from pypdf import PdfReader

from rulebook.config import RulebookSettings
from rulebook.models import CommentNode, DocumentTree, ParagraphNode, TrackedChange

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"
W14 = f"{{{W14_NS}}}"
W15_NS = "http://schemas.microsoft.com/office/word/2012/wordml"
W15 = f"{{{W15_NS}}}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

SECTION_PREFIX_RE = re.compile(
    r"^(?:(?:Article|Section|Clause|ARTICLE|SECTION)\s+)?([A-Z]\d+(?:\.\d+)+|[A-Z]\.\d+(?:\.\d+)*|\d+(?:\.\d+)*|[IVX]+|[A-Z])\s*[.):\-]?\s+"
)
SCHEDULE_BANNER_RE = re.compile(
    r"^(SCHEDULE|EXHIBIT|APPENDIX|ANNEX)\s+([A-Z0-9]+)\b", re.IGNORECASE
)
_UNIT_FOLLOWUP_WORDS = frozenset(
    {
        "months",
        "month",
        "days",
        "day",
        "business",
        "hours",
        "hour",
        "minutes",
        "minute",
        "years",
        "year",
        "percent",
        "users",
        "seats",
    }
)


DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
DEFAULT_MAX_DOCX_ZIP_ENTRIES = 1000


def safe_xml_parser() -> etree.XMLParser:
    """Return the shared hardened parser for untrusted OOXML/XML inputs (WC-17).

    Counterparty .docx files are attacker-controlled: entities are never
    resolved or expanded (no billion-laughs / XXE), no network or DTD
    loading occurs, and huge-tree protections stay on.
    """
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        huge_tree=False,
    )


def parse_xml_bytes(data: bytes) -> etree._Element:
    """Parse untrusted XML bytes with :func:`safe_xml_parser`."""
    return etree.fromstring(data, parser=safe_xml_parser())


def resolve_zip_limits(
    max_uncompressed_bytes: int | None,
    max_zip_entries: int | None,
) -> tuple[int, int]:
    """Resolve effective zip-bomb limits, falling back to RulebookSettings."""
    if max_uncompressed_bytes is not None and max_zip_entries is not None:
        return max_uncompressed_bytes, max_zip_entries
    settings = RulebookSettings()
    resolved_bytes = (
        max_uncompressed_bytes
        if max_uncompressed_bytes is not None
        else settings.max_docx_uncompressed_bytes
    )
    resolved_entries = (
        max_zip_entries if max_zip_entries is not None else settings.max_docx_zip_entries
    )
    return resolved_bytes, resolved_entries


def check_zip_limits(
    infos: list[zipfile.ZipInfo],
    max_uncompressed_bytes: int,
    max_zip_entries: int,
) -> None:
    """Reject oversized packages from central-directory metadata before any read."""
    if len(infos) > max_zip_entries:
        raise ValueError(
            f"Invalid .docx file (zip entry count {len(infos)} exceeds "
            f"the limit of {max_zip_entries} entries)"
        )
    total_uncompressed = sum(info.file_size for info in infos)
    if total_uncompressed > max_uncompressed_bytes:
        raise ValueError(
            f"Invalid .docx file (uncompressed size {total_uncompressed} bytes "
            f"exceeds the limit of {max_uncompressed_bytes} bytes; possible zip bomb)"
        )


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def hash_text(text: str) -> str:
    """Return stable short hash for normalized paragraph text."""
    return hashlib.sha256(_norm_ws(text).encode("utf-8")).hexdigest()[:16]


def _extract_run_text(run_el: etree._Element, deleted: bool = False) -> str:
    """Extract text from a single <w:r> element."""
    parts: list[str] = []
    target_tag = f"{W}delText" if deleted else f"{W}t"
    for child in run_el:
        tag = child.tag
        if tag == target_tag:
            if child.text:
                parts.append(child.text)
        elif tag == f"{W}tab":
            parts.append("\t")
        elif tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts)


def extract_paragraph_texts(p_el: etree._Element) -> tuple[str, str]:
    """Return (text_accepted, text_original) for a <w:p> element."""
    accepted_parts: list[str] = []
    original_parts: list[str] = []

    def walk(node: etree._Element, in_ins: bool = False, in_del: bool = False) -> None:
        tag = node.tag
        if tag == f"{W}pPr":
            return
        if tag == f"{W}ins":
            for child in node:
                walk(child, in_ins=True, in_del=in_del)
            return
        if tag == f"{W}del":
            for child in node:
                walk(child, in_ins=in_ins, in_del=True)
            return
        if tag == f"{W}r":
            if in_del:
                txt = _extract_run_text(node, deleted=True)
                if not txt:
                    # Some generators erroneously put <w:t> inside <w:del>; read as fallback.
                    txt = _extract_run_text(node, deleted=False)
                original_parts.append(txt)
            elif in_ins:
                txt = _extract_run_text(node, deleted=False)
                accepted_parts.append(txt)
            else:
                txt = _extract_run_text(node, deleted=False)
                accepted_parts.append(txt)
                original_parts.append(txt)
            return
        for child in node:
            walk(child, in_ins=in_ins, in_del=in_del)

    walk(p_el)
    return "".join(accepted_parts), "".join(original_parts)


def _extract_comment_text(comment_el: etree._Element) -> str:
    paras: list[str] = []
    for p in comment_el.findall(f".//{W}p"):
        t_parts: list[str] = []
        for t in p.findall(f".//{W}t"):
            if t.text:
                t_parts.append(t.text)
        paras.append("".join(t_parts))
    if not paras:
        t_parts = [t.text for t in comment_el.findall(f".//{W}t") if t.text]
        return "".join(t_parts).strip()
    return "\n".join(paras).strip()


def _is_valid_section_token(
    sec: str, matched_prefix: str, is_heading_style: bool, rest: str = ""
) -> bool:
    if not sec:
        return False
    if re.match(r"^[A-Z](?:\d+|\.\d+)(?:\.\d+)*$", sec):
        return True
    # Reject stray large numbers (ZIP codes, street numbers, years like 7700 or 2025) and 0.
    if sec[0].isdigit():
        lead = int(sec.split(".")[0])
        if lead <= 0 or lead > 50:
            return False
        has_punct_or_kw = (
            "." in matched_prefix
            or ")" in matched_prefix
            or any(k in matched_prefix.lower() for k in ("article", "section", "clause"))
        )
        if "." not in sec and not has_punct_or_kw and not is_heading_style:
            first_word = (rest.split()[0].strip(".,;:%") if rest.split() else "").lower()
            if first_word in _UNIT_FOLLOWUP_WORDS or rest.lstrip().startswith("%"):
                return False
        return True
    # Reject bare single-letter matches unless preceded by Exhibit/Schedule/Article/Section or Heading style.
    if len(sec) == 1 and sec.isalpha():
        has_kw = any(
            k in matched_prefix.lower()
            for k in ("article", "section", "clause", "exhibit", "schedule")
        )
        return has_kw or is_heading_style
    return True


def _is_top_level_section(sec: str) -> bool:
    """Return True if sec represents a top-level Article, Section, or Schedule banner."""
    if not sec:
        return False
    if sec.startswith(("Schedule ", "Exhibit ", "Appendix ", "Annex ")):
        return True
    return "." not in sec


def _section_major_keys(sec: str) -> set[str]:
    """Return comparable major section keys (e.g. 'Schedule 5' -> {'S5', '5'}, '9.4' -> {'9'})."""
    s = sec.strip()
    if not s:
        return set()
    if s.startswith("Schedule "):
        tok = s.split(None, 1)[1].strip().upper()
        return {f"S{tok}", tok} if tok else set()
    for prefix in ("Exhibit ", "Appendix ", "Annex "):
        if s.startswith(prefix):
            tok = s[len(prefix) :].strip().upper()
            return {tok} if tok else set()
    head = s.split(".", 1)[0].strip().upper()
    return {head} if head else set()


def _detect_section_and_heading(
    text: str, style_name: str, has_numbering: bool, current_section: str, current_heading: str
) -> tuple[str, str]:
    clean = text.strip()
    if not clean:
        return current_section, current_heading
    if clean[0].islower():
        return current_section, current_heading

    is_heading_style = "heading" in style_name.lower() or "title" in style_name.lower()
    sched_m = SCHEDULE_BANNER_RE.match(clean)
    if sched_m:
        kind = sched_m.group(1).title()
        token = sched_m.group(2).upper()
        return f"{kind} {token}", clean[:80]

    m = SECTION_PREFIX_RE.match(clean)
    if m:
        matched_prefix = m.group(0)
        sec = m.group(1)
        rest = clean[m.end() :].strip()
        has_explicit_punct = any(ch in matched_prefix for ch in (".", ")"))
        if _is_valid_section_token(sec, matched_prefix, is_heading_style, rest) and (
            len(clean) < 120 or is_heading_style or has_numbering or has_explicit_punct
        ):
            if (
                current_section.startswith(("Exhibit ", "Schedule ", "Appendix ", "Annex "))
                and not is_heading_style
                and sec.isdigit()
                and len(clean) >= 120
            ):
                return current_section, current_heading
            heading = rest.split(".")[0][:80] if rest else clean[:80]
            return sec, heading
    if is_heading_style and len(clean) < 120:
        return current_section, clean
    return current_section, current_heading


def parse_docx(
    path: str | Path,
    *,
    max_uncompressed_bytes: int | None = None,
    max_zip_entries: int | None = None,
) -> DocumentTree:
    """Parse a .docx OOXML package into a DocumentTree."""
    path = Path(path)
    limit_bytes, limit_entries = resolve_zip_limits(max_uncompressed_bytes, max_zip_entries)
    with zipfile.ZipFile(path, "r") as zf:
        check_zip_limits(zf.infolist(), limit_bytes, limit_entries)
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            raise ValueError(f"Invalid .docx file (missing word/document.xml): {path}")

        doc_xml = parse_xml_bytes(zf.read("word/document.xml"))
        has_numbering = "word/numbering.xml" in names

        comments_raw: dict[str, CommentNode] = {}
        para_id_to_cid: dict[str, str] = {}
        if "word/comments.xml" in names:
            c_xml = parse_xml_bytes(zf.read("word/comments.xml"))
            for c_el in c_xml.findall(f".//{W}comment"):
                cid = c_el.attrib.get(f"{W}id", "")
                author = c_el.attrib.get(f"{W}author", "")
                date = c_el.attrib.get(f"{W}date", "")
                ctext = _extract_comment_text(c_el)
                upper_c = ctext.lstrip().upper()
                comments_raw[cid] = CommentNode(
                    id=cid,
                    author=author,
                    date=date,
                    text=ctext,
                    paragraph_index=None,
                    is_internal=upper_c.startswith(("[INTERNAL]", "--- INTERNAL")),
                )
                for p_in_c in c_el.findall(f".//{W}p"):
                    para_id = p_in_c.attrib.get(f"{W14}paraId", "")
                    if para_id and cid:
                        para_id_to_cid[para_id] = cid

        if "word/commentsExtended.xml" in names and comments_raw and para_id_to_cid:
            c_ex_xml = parse_xml_bytes(zf.read("word/commentsExtended.xml"))
            for c_ex in c_ex_xml.findall(f".//{W15}commentEx"):
                para_id = c_ex.attrib.get(f"{W15}paraId", "")
                cid = para_id_to_cid.get(para_id, "")
                if not cid or cid not in comments_raw:
                    continue
                done_val = c_ex.attrib.get(f"{W15}done", "").strip().lower()
                comments_raw[cid].resolved = done_val in {"1", "true"}
                parent_para_id = c_ex.attrib.get(f"{W15}paraIdParent", "")
                parent_cid = para_id_to_cid.get(parent_para_id, "") if parent_para_id else ""
                if parent_cid and parent_cid != cid and parent_cid in comments_raw:
                    comments_raw[cid].parent_comment_id = parent_cid

    body = doc_xml.find(f"{W}body")
    if body is None:
        return DocumentTree(source_path=str(path), has_numbering=has_numbering)

    # Walk all <w:p> inside body in document order, tracking whether inside <w:tbl>.
    all_p_elements = doc_xml.findall(f".//{W}body//{W}p")
    tables_count = len(doc_xml.findall(f".//{W}body//{W}tbl"))

    paragraphs: list[ParagraphNode] = []
    all_tracked: list[TrackedChange] = []
    authors_set: set[str] = set()
    current_section = ""
    current_heading = ""
    current_parent_keys: set[str] = set()
    current_parent_heading = ""

    # Determine paragraph elements that live inside tables and map each to (table_index, row, col).
    table_meta_by_p: dict[int, tuple[int, int, int]] = {}
    for t_idx, tbl in enumerate(body.findall(f".//{W}tbl"), start=1):
        rows = tbl.findall(f"./{W}tr") or tbl.findall(f".//{W}tr")
        for r_idx, tr in enumerate(rows):
            cells = tr.findall(f"./{W}tc") or tr.findall(f".//{W}tc")
            for c_idx, tc in enumerate(cells):
                for p in tc.findall(f".//{W}p"):
                    table_meta_by_p.setdefault(id(p), (t_idx, r_idx, c_idx))
    table_p_ids = set(table_meta_by_p.keys())

    for idx, p_el in enumerate(all_p_elements):
        p_pr = p_el.find(f"{W}pPr")
        style_name = ""
        p_has_num = False
        if p_pr is not None:
            p_style = p_pr.find(f"{W}pStyle")
            if p_style is not None:
                style_name = p_style.attrib.get(f"{W}val", "")
            p_has_num = p_pr.find(f"{W}numPr") is not None

        in_table = id(p_el) in table_p_ids
        text_accepted, text_original = extract_paragraph_texts(p_el)
        if not in_table:
            prev_section, prev_heading = current_section, current_heading
            current_section, current_heading = _detect_section_and_heading(
                text_accepted or text_original,
                style_name,
                p_has_num,
                current_section,
                current_heading,
            )
            if current_section != prev_section:
                if _is_top_level_section(current_section):
                    current_parent_keys = _section_major_keys(current_section)
                    current_parent_heading = current_heading
                elif prev_section.startswith(("Exhibit ", "Schedule ", "Appendix ", "Annex ")):
                    pass
                elif current_parent_keys and not (
                    _section_major_keys(current_section) & current_parent_keys
                ):
                    current_parent_keys = set()
                    current_parent_heading = ""
            elif current_heading != prev_heading and style_name.lower().replace(" ", "") in (
                "heading1",
                "title",
            ):
                current_parent_keys = _section_major_keys(current_section)
                current_parent_heading = current_heading

        p_changes: list[TrackedChange] = []
        for ins_el in p_el.findall(f".//{W}ins"):
            author = ins_el.attrib.get(f"{W}author", "")
            if author:
                authors_set.add(author)
            ins_text = "".join(
                _extract_run_text(r, deleted=False) for r in ins_el.findall(f".//{W}r")
            )
            tc = TrackedChange(
                id=ins_el.attrib.get(f"{W}id", ""),
                change_type="ins",
                author=author,
                date=ins_el.attrib.get(f"{W}date", ""),
                text=ins_text,
                paragraph_index=idx,
            )
            p_changes.append(tc)
            all_tracked.append(tc)

        for del_el in p_el.findall(f".//{W}del"):
            author = del_el.attrib.get(f"{W}author", "")
            if author:
                authors_set.add(author)
            del_text_parts = []
            for r in del_el.findall(f".//{W}r"):
                t = _extract_run_text(r, deleted=True)
                if not t:
                    t = _extract_run_text(r, deleted=False)
                del_text_parts.append(t)
            tc = TrackedChange(
                id=del_el.attrib.get(f"{W}id", ""),
                change_type="del",
                author=author,
                date=del_el.attrib.get(f"{W}date", ""),
                text="".join(del_text_parts),
                paragraph_index=idx,
            )
            p_changes.append(tc)
            all_tracked.append(tc)

        p_comments: list[CommentNode] = []
        seen_cids: set[str] = set()
        for marker in list(p_el.findall(f".//{W}commentRangeStart")) + list(
            p_el.findall(f".//{W}commentReference")
        ):
            cid = marker.attrib.get(f"{W}id", "")
            if cid and cid in comments_raw and cid not in seen_cids:
                seen_cids.add(cid)
                cnode = comments_raw[cid]
                if cnode.paragraph_index is None:
                    cnode.paragraph_index = idx
                p_comments.append(cnode)

        tbl_meta = table_meta_by_p.get(id(p_el))
        paragraphs.append(
            ParagraphNode(
                index=idx,
                path=f"body/p[{idx}]",
                section_number=current_section,
                heading=current_heading,
                parent_heading=current_parent_heading,
                text_accepted=text_accepted,
                text_original=text_original,
                text_hash=hash_text(text_accepted),
                is_table_cell=id(p_el) in table_p_ids,
                table_index=tbl_meta[0] if tbl_meta is not None else None,
                table_row=tbl_meta[1] if tbl_meta is not None else None,
                table_col=tbl_meta[2] if tbl_meta is not None else None,
                style_name=style_name,
                has_numbering=p_has_num,
                tracked_changes=p_changes,
                comments=p_comments,
            )
        )

    # Attach modern Word reply comments that only link via paraIdParent (no range marker).
    for cnode in comments_raw.values():
        if cnode.paragraph_index is not None or not cnode.parent_comment_id:
            continue
        cur = cnode
        seen_chain = {cur.id}
        target_idx: int | None = None
        while cur.parent_comment_id and cur.parent_comment_id not in seen_chain:
            parent = comments_raw.get(cur.parent_comment_id)
            if parent is None:
                break
            seen_chain.add(parent.id)
            if parent.paragraph_index is not None:
                target_idx = parent.paragraph_index
                break
            cur = parent
        if target_idx is not None and 0 <= target_idx < len(paragraphs):
            cnode.paragraph_index = target_idx
            existing_ids = {c.id for c in paragraphs[target_idx].comments}
            if cnode.id not in existing_ids:
                paragraphs[target_idx].comments.append(cnode)

    for cnode in comments_raw.values():
        if cnode.author:
            authors_set.add(cnode.author)

    return DocumentTree(
        source_path=str(path),
        paragraphs=paragraphs,
        tables_count=tables_count,
        has_numbering=has_numbering,
        all_authors=sorted(authors_set),
        tracked_changes=all_tracked,
        comments=list(comments_raw.values()),
    )


def parse_pdf(path: str | Path) -> DocumentTree:
    """Parse a .pdf agreement into an approximate DocumentTree by paragraph blocks."""
    path = Path(path)
    reader = PdfReader(str(path))
    paragraphs: list[ParagraphNode] = []
    current_section = ""
    current_heading = ""
    current_parent_keys: set[str] = set()
    current_parent_heading = ""
    idx = 0

    for page_num, page in enumerate(reader.pages):
        raw_text = page.extract_text() or ""
        blocks = [b.strip() for b in re.split(r"\n\s*\n", raw_text) if b.strip()]
        if not blocks and raw_text.strip():
            blocks = [line.strip() for line in raw_text.splitlines() if line.strip()]
        for block in blocks:
            clean = _norm_ws(block)
            prev_section = current_section
            current_section, current_heading = _detect_section_and_heading(
                clean, "", False, current_section, current_heading
            )
            if current_section != prev_section:
                if _is_top_level_section(current_section):
                    current_parent_keys = _section_major_keys(current_section)
                    current_parent_heading = current_heading
                elif prev_section.startswith(("Exhibit ", "Schedule ", "Appendix ", "Annex ")):
                    pass
                elif current_parent_keys and not (
                    _section_major_keys(current_section) & current_parent_keys
                ):
                    current_parent_keys = set()
                    current_parent_heading = ""
            paragraphs.append(
                ParagraphNode(
                    index=idx,
                    path=f"pdf/page[{page_num}]/p[{idx}]",
                    section_number=current_section,
                    heading=current_heading,
                    parent_heading=current_parent_heading,
                    text_accepted=clean,
                    text_original=clean,
                    text_hash=hash_text(clean),
                )
            )
            idx += 1

    return DocumentTree(source_path=str(path), paragraphs=paragraphs)


def parse_document(path: str | Path) -> DocumentTree:
    """Dispatch parser based on file extension (.docx or .pdf)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".docx":
        return parse_docx(path)
    if ext == ".pdf":
        return parse_pdf(path)
    raise ValueError(f"Unsupported agreement format: {path.suffix} ({path})")
