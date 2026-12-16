"""Atheris fuzz harness for untrusted OOXML (.docx / XML) parsing and sanitization.

Run locally with Atheris installed::

    pip install atheris
    uv run python fuzz/fuzz_ooxml.py -atheris_runs=10000

The ``fuzz_one_input`` target can also be exercised deterministically without
Atheris installed (see ``tests/test_fuzz_ooxml.py``).
"""

from __future__ import annotations

import contextlib
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from lxml import etree

from rulebook.ooxml.parser import parse_docx, parse_xml_bytes
from rulebook.ooxml.sanitizer import sanitize_docx

try:
    import atheris  # type: ignore[import-not-found]
except ImportError:
    atheris = None

_EXPECTED_ERRORS = (
    ValueError,
    zipfile.BadZipFile,
    zipfile.LargeZipFile,
    etree.XMLSyntaxError,
    zlib.error,
    EOFError,
    OSError,
)

_FUZZ_MAX_UNCOMPRESSED_BYTES = 2 * 1024 * 1024
_FUZZ_MAX_ZIP_ENTRIES = 64


def fuzz_one_input(data: bytes) -> None:
    """Exercise untrusted XML parsing, .docx parsing, and .docx sanitization."""
    with contextlib.suppress(etree.XMLSyntaxError, ValueError):
        parse_xml_bytes(data)

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        in_path = tmp_path / "input.docx"
        out_path = tmp_path / "output.docx"
        in_path.write_bytes(data)

        with contextlib.suppress(_EXPECTED_ERRORS):
            parse_docx(
                in_path,
                max_uncompressed_bytes=_FUZZ_MAX_UNCOMPRESSED_BYTES,
                max_zip_entries=_FUZZ_MAX_ZIP_ENTRIES,
            )

        with contextlib.suppress(_EXPECTED_ERRORS):
            sanitize_docx(
                in_path,
                out_path,
                max_uncompressed_bytes=_FUZZ_MAX_UNCOMPRESSED_BYTES,
                max_zip_entries=_FUZZ_MAX_ZIP_ENTRIES,
            )


def main() -> None:
    """Entry point for continuous Atheris fuzzing."""
    if atheris is None:
        raise RuntimeError("atheris is required to run continuous fuzzing: pip install atheris")
    atheris.Setup(sys.argv, fuzz_one_input)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
