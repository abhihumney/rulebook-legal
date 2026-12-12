"""Shared compiled patterns for the redline agent gates."""

from __future__ import annotations

import re

SECTION_REF_CHECK_RE = re.compile(r"\bSections?\s+(\d+(?:\.\d+)*)\b", re.IGNORECASE)
TOC_LINE_RE = re.compile(r"(?:\.{4,}|\t)\s*\d+\s*$")
# Enumeration items ("a. ...", "ii. ...") start lowercase but are list
# items, not mid-sentence continuations (WC-49).
_LIST_LABEL_RE = re.compile(r"^(?:[a-z]{1,2}|[ivx]{1,5})\.\s*(?:\|\s*)?[A-Z\u201c\"'\u2018]")
HIGH_RISK_CONTRADICTION_RE = re.compile(
    r"non-infringement|will not violate|harmful code|computer virus|backup media|"
    r"destroy within|attorneys['\u2019] fees|prevailing party|service credits|"
    r"source code escrow|liquidated damages|kill-switch|byok|"
    r"suspend(?:ing)?\s+(?:the\s+)?services|"
    r"section\s+365|automatic\s+stay|section\s+362|physical\s+access\s+to\s+the\s+facilities",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BRACKET_PLACEHOLDER_RE = re.compile(r"\[[A-Za-z][A-Za-z0-9 _/\-]{2,40}\]")
_STANDARD_DRAFTING_BRACKETS = frozenset(
    {
        "deleted",
        "intentionally omitted",
        "intentionally left blank",
        "reserved",
        "omitted",
    }
)
