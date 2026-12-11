"""WC-17: hardened XML parsing and zip-bomb guards for untrusted .docx inputs."""

from __future__ import annotations

import time
import zipfile
from pathlib import Path

import pytest
from lxml import etree

from rulebook.config import RulebookSettings
from rulebook.ooxml.parser import (
    DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES,
    DEFAULT_MAX_DOCX_ZIP_ENTRIES,
    parse_docx,
)
from rulebook.ooxml.redliner import apply_surgical_redlines
from rulebook.ooxml.sanitizer import sanitize_docx
from tests.conftest import CONTENT_TYPES, PKG_RELS, build_synthetic_docx

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

_MINIMAL_DOCUMENT = (
    f'<w:document xmlns:w="{W_NS}"><w:body>'
    "<w:p><w:r><w:t>1. Term. Synthetic clause text.</w:t></w:r></w:p>"
    "</w:body></w:document>"
)


def _write_raw_docx(
    path: Path,
    document_xml: str,
    *,
    extra_entries: dict[str, bytes] | None = None,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)
        zf.writestr("_rels/.rels", PKG_RELS)
        zf.writestr("word/document.xml", document_xml)
        for name, data in (extra_entries or {}).items():
            zf.writestr(name, data)
    return path


def _zip_totals(path: Path) -> tuple[int, int]:
    with zipfile.ZipFile(path, "r") as zf:
        infos = zf.infolist()
    return len(infos), sum(info.file_size for info in infos)


def test_settings_defaults_match_documented_limits() -> None:
    settings = RulebookSettings(_env_file=None)
    assert settings.max_docx_uncompressed_bytes == DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES
    assert settings.max_docx_zip_entries == DEFAULT_MAX_DOCX_ZIP_ENTRIES
    assert DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES == 100 * 1024 * 1024
    assert DEFAULT_MAX_DOCX_ZIP_ENTRIES == 1000


def test_entity_expansion_fixture_is_not_expanded(tmp_path: Path) -> None:
    document_xml = """<?xml version="1.0"?>
<!DOCTYPE w:document [
<!ENTITY a "xxxxxxxxxx">
<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">
<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">
<!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;">
]>
""" + _MINIMAL_DOCUMENT.replace("1. Term. Synthetic clause text.", "PRE &d; POST")
    path = _write_raw_docx(tmp_path / "entities.docx", document_xml)

    start = time.monotonic()
    tree = parse_docx(path)
    elapsed = time.monotonic() - start

    assert elapsed < 2.0
    joined = "\n".join(p.text_accepted for p in tree.paragraphs)
    assert "PRE " in joined
    # The nested entity (10^4 x's) must never materialize in extracted text.
    assert "x" * 100 not in joined


def test_external_entity_is_not_resolved(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("XXE_SECRET_CANARY_9f27b1", encoding="utf-8")
    document_xml = (
        '<?xml version="1.0"?>\n'
        f'<!DOCTYPE w:document [<!ENTITY xxe SYSTEM "file://{secret.as_posix()}">]>\n'
        + _MINIMAL_DOCUMENT.replace("1. Term. Synthetic clause text.", "Value: &xxe;")
    )
    path = _write_raw_docx(tmp_path / "xxe.docx", document_xml)

    tree = parse_docx(path)

    joined = "\n".join(p.text_accepted for p in tree.paragraphs)
    assert "XXE_SECRET_CANARY_9f27b1" not in joined


def test_excessively_deep_xml_is_rejected(tmp_path: Path) -> None:
    deep_body = "<w:p>" * 300 + "</w:p>" * 300
    document_xml = (
        '<?xml version="1.0"?>'
        f'<w:document xmlns:w="{W_NS}"><w:body>{deep_body}</w:body></w:document>'
    )
    path = _write_raw_docx(tmp_path / "deep.docx", document_xml)

    with pytest.raises(etree.XMLSyntaxError):
        parse_docx(path)


def test_zip_entry_count_cap_rejected(tmp_path: Path) -> None:
    extra = {f"word/media/blob{i}.bin": b"x" for i in range(10)}
    path = _write_raw_docx(tmp_path / "many_entries.docx", _MINIMAL_DOCUMENT, extra_entries=extra)

    with pytest.raises(ValueError, match="entry count"):
        parse_docx(path, max_zip_entries=5)


def test_zip_uncompressed_size_cap_rejected(tmp_path: Path) -> None:
    # 1 MiB of zeros compresses to ~1 KiB on disk but counts at full size.
    path = _write_raw_docx(
        tmp_path / "bomb.docx",
        _MINIMAL_DOCUMENT,
        extra_entries={"word/media/big.bin": b"\x00" * (1024 * 1024)},
    )
    assert path.stat().st_size < 64 * 1024

    with pytest.raises(ValueError, match="uncompressed size"):
        parse_docx(path, max_uncompressed_bytes=4096)


def test_zip_limits_at_boundary_accepted(tmp_path: Path) -> None:
    path = build_synthetic_docx(
        tmp_path / "normal.docx", [{"text": "1. Term. Synthetic clause text."}]
    )
    entry_count, total_bytes = _zip_totals(path)

    tree = parse_docx(
        path,
        max_uncompressed_bytes=total_bytes,
        max_zip_entries=entry_count,
    )

    assert tree.paragraphs
    with pytest.raises(ValueError, match="entry count"):
        parse_docx(path, max_zip_entries=entry_count - 1)
    with pytest.raises(ValueError, match="uncompressed size"):
        parse_docx(path, max_uncompressed_bytes=total_bytes - 1)


def test_missing_document_xml_check_preserved(tmp_path: Path) -> None:
    path = tmp_path / "no_document.docx"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES)

    with pytest.raises(ValueError, match=r"missing word/document\.xml"):
        parse_docx(path)


def test_redliner_and_sanitizer_reject_oversized_zip(tmp_path: Path) -> None:
    path = _write_raw_docx(
        tmp_path / "bomb.docx",
        _MINIMAL_DOCUMENT,
        extra_entries={"word/media/big.bin": b"\x00" * (1024 * 1024)},
    )
    redlined_out = tmp_path / "redlined.docx"
    sanitized_out = tmp_path / "sanitized.docx"

    with pytest.raises(ValueError, match="uncompressed size"):
        apply_surgical_redlines(
            path,
            redlined_out,
            [],
            max_uncompressed_bytes=4096,
            max_zip_entries=1000,
        )
    assert not redlined_out.exists()

    with pytest.raises(ValueError, match="uncompressed size"):
        sanitize_docx(
            path,
            sanitized_out,
            max_uncompressed_bytes=4096,
            max_zip_entries=1000,
        )
    assert not sanitized_out.exists()
