"""Deterministic smoke tests for the Atheris OOXML fuzz target."""

from __future__ import annotations

import importlib.util
import io
import random
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

from rulebook.ooxml.sanitizer import sanitize_docx

REPO_ROOT = Path(__file__).resolve().parents[1]
FUZZ_TARGET_PATH = REPO_ROOT / "fuzz" / "fuzz_ooxml.py"
SAMPLE_DOCX_PATH = REPO_ROOT / "examples" / "Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx"


def _load_fuzz_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fuzz_ooxml", FUZZ_TARGET_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_fuzz_target_declares_atheris_import() -> None:
    text = FUZZ_TARGET_PATH.read_text(encoding="utf-8")
    assert "import atheris" in text


def test_sanitize_docx_rejects_missing_document_xml(tmp_path: Path) -> None:
    in_path = tmp_path / "missing_doc.docx"
    out_path = tmp_path / "out.docx"
    in_path.write_bytes(_zip_bytes({"[Content_Types].xml": b"<Types/>"}))
    with pytest.raises(ValueError, match="missing word/document.xml"):
        sanitize_docx(in_path, out_path)


def test_fuzz_ooxml_handles_malformed_and_adversarial_inputs() -> None:
    mod = _load_fuzz_module()
    fuzz_one_input = mod.fuzz_one_input

    xxe_payload = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        b"<w:document><w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>"
    )
    billion_laughs = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
        b"<root>&lol2;</root>"
    )

    payloads = [
        b"",
        b"not a zip or xml payload",
        b"PK\x03\x04truncated",
        xxe_payload,
        billion_laughs,
        _zip_bytes({"[Content_Types].xml": b"<Types/>"}),
        _zip_bytes({"word/document.xml": xxe_payload}),
        _zip_bytes({"word/document.xml": b"<w:document><w:body><w:p"}),
        _zip_bytes(
            {
                "word/document.xml": (
                    b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    b"<w:body><w:p><w:r><w:t>Hello</w:t></w:r></w:p></w:body></w:document>"
                ),
                "word/comments.xml": b"<w:comments><broken",
            }
        ),
        _zip_bytes({f"entry_{i}.txt": b"x" for i in range(65)}),
    ]

    for payload in payloads:
        fuzz_one_input(payload)


def test_fuzz_ooxml_deterministic_mutations_on_sample_docx() -> None:
    mod = _load_fuzz_module()
    fuzz_one_input = mod.fuzz_one_input
    base_bytes = SAMPLE_DOCX_PATH.read_bytes()
    rng = random.Random(20261216)

    fuzz_one_input(base_bytes)
    for _ in range(50):
        mutated = bytearray(base_bytes)
        for _ in range(rng.randint(1, 8)):
            idx = rng.randrange(len(mutated))
            mutated[idx] = rng.randrange(256)
        fuzz_one_input(bytes(mutated))
