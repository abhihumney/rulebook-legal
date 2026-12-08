"""Native OOXML (.docx) parsing, surgical Track Changes redlining, and sanitization."""

from rulebook.ooxml.parser import parse_document, parse_docx, parse_pdf
from rulebook.ooxml.redliner import apply_surgical_redlines, compute_word_diff_ratio
from rulebook.ooxml.sanitizer import sanitize_docx

__all__ = [
    "apply_surgical_redlines",
    "compute_word_diff_ratio",
    "parse_document",
    "parse_docx",
    "parse_pdf",
    "sanitize_docx",
]
