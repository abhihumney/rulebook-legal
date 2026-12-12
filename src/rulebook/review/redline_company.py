"""Company-profile substitution, party-label, and placeholder gates."""

from __future__ import annotations

import re

from rulebook.corpus.trajectory import (
    split_inline_lead_in_and_body,
)
from rulebook.models import (
    CompanyProfile,
    DocumentTree,
    ParagraphNode,
    PartyRoleMap,
    SurgicalEdit,
)
from rulebook.ooxml.redliner import (
    compute_word_diff_ratio,
)
from rulebook.review.redline_constants import (
    _STANDARD_DRAFTING_BRACKETS,
    BRACKET_PLACEHOLDER_RE,
    EMAIL_RE,
)
from rulebook.review.redline_text import _simulate_accepted_paragraph


def _classify_batch_error(exc: Exception) -> tuple[str, str, bool]:
    """Return (error_code, human_message, is_fatal_billing_or_auth) for a batch failure."""
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)
    detail_msg = ""
    if resp is not None:
        try:
            body_json = resp.json()
            if isinstance(body_json, dict):
                err_obj = body_json.get("error")
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    detail_msg = str(err_obj["message"]).strip()[:500]
                elif body_json.get("detail"):
                    detail_msg = str(body_json["detail"]).strip()[:500]
        except Exception:  # noqa: BLE001 - best effort error detail extraction; fall back to the raw response text
            raw_txt = getattr(resp, "text", "")
            if isinstance(raw_txt, str) and raw_txt.strip():
                detail_msg = raw_txt.strip()[:500]
    suffix = f": {detail_msg}" if detail_msg else ""

    if status == 402 or (status is None and "402" in str(exc) and "payment" in str(exc).lower()):
        return "402", f"Provider credit/payment limit reached (HTTP 402){suffix}", True
    if status == 401:
        return "401", f"Provider authentication failed (HTTP 401){suffix}", True
    if status == 429:
        return "429", f"LLM provider rate limit reached (HTTP 429){suffix}", False
    if status is not None:
        return str(status), f"LLM provider error (HTTP {status}){suffix}", False
    return "error", (str(exc).strip()[:500] or exc.__class__.__name__), False


def _is_heading_only_edit(original_text: str, target_span: str, replacement_span: str) -> bool:
    """Return True if an edit alters only the inline lead-in heading while leaving body intact."""
    if not target_span:
        return False
    orig_lead, orig_body = split_inline_lead_in_and_body(original_text)
    if not orig_lead or len(orig_body) < 40:
        return False
    accepted = _simulate_accepted_paragraph(original_text, target_span, replacement_span)
    acc_lead, acc_body = split_inline_lead_in_and_body(accepted)
    if acc_lead:
        return acc_body.strip() == orig_body.strip() and acc_lead.strip() != orig_lead.strip()
    return accepted.strip() == orig_body.strip()


def _adjacent_table_excerpt(doc: DocumentTree, p_index: int, max_chars: int = 900) -> str:
    """Extract compact excerpt of an immediately following table within the same section."""
    if p_index < 0 or p_index >= len(doc.paragraphs):
        return ""
    anchor = doc.paragraphs[p_index]
    if anchor.is_table_cell:
        return ""
    anchor_sec = anchor.section_number
    cells: list[str] = []
    started_table = False
    for nxt in doc.paragraphs[p_index + 1 :]:
        txt = nxt.text_accepted.strip()
        if not nxt.is_table_cell:
            if started_table:
                break
            if not txt and (not nxt.section_number or nxt.section_number == anchor_sec):
                continue
            break
        if (
            not started_table
            and anchor_sec
            and nxt.section_number
            and nxt.section_number != anchor_sec
        ):
            break
        started_table = True
        if txt:
            cells.append(txt)
    if not cells:
        return ""
    joined = " | ".join(cells)
    if len(joined) <= max_chars:
        return joined
    cut = joined[:max_chars].rsplit(" | ", 1)[0]
    return (cut or joined[:max_chars]) + " …"


def _adjacent_table_cells(
    doc: DocumentTree, p_index: int, max_cells: int = 36
) -> list[dict[str, object]]:
    """Return structured table cell entries [{paragraph_index, row, col, row_header, col_header, text}] for an immediately following table."""
    if p_index < 0 or p_index >= len(doc.paragraphs):
        return []
    anchor = doc.paragraphs[p_index]
    if anchor.is_table_cell:
        return []
    anchor_sec = anchor.section_number
    raw_nodes: list[tuple[ParagraphNode, str]] = []
    started_table = False
    for nxt in doc.paragraphs[p_index + 1 :]:
        txt = (nxt.text_accepted or nxt.text_original).strip()
        if not nxt.is_table_cell:
            if started_table:
                break
            if not txt and (not nxt.section_number or nxt.section_number == anchor_sec):
                continue
            break
        if (
            not started_table
            and anchor_sec
            and nxt.section_number
            and nxt.section_number != anchor_sec
        ):
            break
        started_table = True
        if txt:
            raw_nodes.append((nxt, txt))
            if len(raw_nodes) >= max_cells:
                break

    col_headers: dict[int, str] = {}
    row_headers: dict[int, str] = {}
    for node, txt in raw_nodes:
        if node.table_row == 0 and node.table_col is not None:
            col_headers.setdefault(node.table_col, txt[:80])
        if node.table_col == 0 and node.table_row is not None:
            row_headers.setdefault(node.table_row, txt[:80])

    cells: list[dict[str, object]] = []
    for node, txt in raw_nodes:
        entry: dict[str, object] = {"paragraph_index": node.index, "text": txt[:240]}
        if node.table_row is not None and node.table_col is not None:
            entry["row"] = node.table_row
            entry["col"] = node.table_col
            if node.table_row > 0:
                if node.table_row in row_headers:
                    entry["row_header"] = row_headers[node.table_row]
                if node.table_col in col_headers:
                    entry["col_header"] = col_headers[node.table_col]
        cells.append(entry)
    return cells


_EMAIL_PLACEHOLDER_RE = re.compile(
    r"\[(?:vendor|provider|supplier|company|customer|our)?\s*(?:legal\s+)?(?:notice\s+)?e-?mail(?:\s+address)?\]",
    re.IGNORECASE,
)
_COMPANY_NAME_PLACEHOLDER_RE = re.compile(
    r"\[(?:vendor|provider|supplier|company)\s+(?:legal\s+)?name\]",
    re.IGNORECASE,
)
# Baseline playbook defaults (legal@company.com) must never reach a sent
# markup as if they were the company's real notice address (Run 1 finding).
_PLACEHOLDER_DOMAIN_EMAIL_RE = re.compile(
    r"\b[\w.+-]+@(?:company\.com|example\.com|acme\.example)\b",
    re.IGNORECASE,
)


def _compact_company_profile(profile: CompanyProfile | None) -> dict[str, object] | None:
    """Serialize concrete CompanyProfile facts for LLM batch and partner audit context."""
    if profile is None:
        return None
    facts: dict[str, object] = {
        "our_role": profile.our_role,
        "preferred_governing_law": profile.preferred_governing_law,
        "acceptable_venues": profile.acceptable_venues,
        "exclude_un_cisg": profile.exclude_un_cisg,
        "liability_cap": profile.liability_cap,
        "super_cap": profile.super_cap,
        "insurance_cgl_limit": profile.insurance_cgl_limit,
        "insurance_cyber_eo_limit": profile.insurance_cyber_eo_limit,
        "payment_terms_preferred": profile.payment_terms_preferred,
        "payment_terms_fallback": profile.payment_terms_fallback,
        "billing_cadence": profile.billing_cadence,
        "security_certifications": profile.security_certifications,
        "no_llm_training_on_customer_data": profile.no_llm_training_on_customer_data,
        "retain_anonymized_telemetry": profile.retain_anonymized_telemetry,
        "sla_uptime": profile.sla_uptime,
        "support_response_standard": profile.support_response_standard,
        "support_response_paid": profile.support_response_paid,
        "sla_credit_cap": profile.sla_credit_cap,
    }
    if profile.company_legal_name.strip():
        facts["company_legal_name"] = profile.company_legal_name.strip()
    if profile.legal_notice_email.strip():
        facts["legal_notice_email"] = profile.legal_notice_email.strip()
    return facts


def _extract_our_notice_email_from_doc(
    doc: DocumentTree | None,
    party_map: PartyRoleMap | None,
) -> str:
    """Extract our existing notice email (e.g. legal@company.com) from the contract when CompanyProfile lacks one."""
    if doc is None:
        return ""

    us_terms: list[str] = []
    cp_terms: list[str] = []
    if party_map is not None:
        for lbl in party_map.us_labels:
            clean = lbl.strip().lower()
            if clean:
                us_terms.append(clean)
                compact = re.sub(r"[^a-z0-9]", "", clean)
                if len(compact) >= 4:
                    us_terms.append(compact)
        for lbl in party_map.counterparty_labels:
            clean = lbl.strip().lower()
            if clean:
                cp_terms.append(clean)
                compact = re.sub(r"[^a-z0-9]", "", clean)
                if len(compact) >= 4:
                    cp_terms.append(compact)

    best_email = ""
    best_score = -999
    last_notice_idx = -100
    for idx, p in enumerate(doc.paragraphs):
        txt = p.text_accepted or p.text_original or ""
        hdg_combo = f"{p.heading} {p.parent_heading} {txt[:50]}".lower()
        if "notice" in hdg_combo and (
            re.match(r"^\s*\d+(?:\.\d+)*\.?\s*notices\b", txt.lower())
            or "notice" in f"{p.heading} {p.parent_heading}".lower()
        ):
            last_notice_idx = idx
        in_notices = (idx - last_notice_idx) <= 18
        prev_window = " ".join(
            (dp.text_accepted or dp.text_original or "")
            for dp in doc.paragraphs[max(0, idx - 2) : idx]
        ).lower()

        for m in EMAIL_RE.finditer(txt):
            email = m.group(0)
            em_l = email.lower()
            domain_root = em_l.split("@", 1)[1].split(".", 1)[0]
            local_before = txt[max(0, m.start() - 180) : m.start()].lower()

            # Reject addresses whose domain or immediate addressee clearly belongs to the counterparty
            if cp_terms and any(len(c) >= 4 and c in domain_root for c in cp_terms):
                continue
            last_us_pos = max((local_before.rfind(u) for u in us_terms if len(u) >= 4), default=-1)
            last_cp_pos = max((local_before.rfind(c) for c in cp_terms if len(c) >= 4), default=-1)
            if last_cp_pos > last_us_pos and last_cp_pos != -1:
                continue

            mentions_us = any(u in local_before or u in prev_window for u in us_terms)
            score = 0
            if in_notices:
                score += 10
            if mentions_us:
                score += 6
            if em_l.startswith(("legal@", "contracts@", "notices@", "notice@")):
                score += 4
            elif em_l.startswith(("privacy@", "security@", "csoc@", "soc@", "esg@", "support@")):
                score -= 5
            if score > best_score and (
                mentions_us
                or (in_notices and em_l.startswith(("legal@", "contracts@", "notices@")))
            ):
                best_score = score
                best_email = email

    return best_email if best_score >= 6 else ""


def _substitute_company_placeholders(
    edits: list[SurgicalEdit],
    company_profile: CompanyProfile | None,
    para_texts: dict[int, str] | None = None,
    *,
    doc: DocumentTree | None = None,
    party_map: PartyRoleMap | None = None,
) -> int:
    """Deterministically replace bracketed legal email/company placeholders with CompanyProfile or doc facts."""
    email = company_profile.legal_notice_email.strip() if company_profile is not None else ""
    if not email:
        email = _extract_our_notice_email_from_doc(doc, party_map)
    legal_name = company_profile.company_legal_name.strip() if company_profile is not None else ""
    # A resolved address on a placeholder domain (the cold-start baseline
    # default is legal@company.com) is no address at all: treat it as
    # missing so the scrub below replaces it in replacement spans.
    if email and _PLACEHOLDER_DOMAIN_EMAIL_RE.search(email):
        email = ""

    replaced = 0
    for edit in edits:
        if not edit.replacement_span:
            continue
        updated_span = edit.replacement_span
        if email:
            updated_span = _EMAIL_PLACEHOLDER_RE.sub(email, updated_span)
        else:
            updated_span = _PLACEHOLDER_DOMAIN_EMAIL_RE.sub(
                "[notice email to be confirmed]", updated_span
            )
        if legal_name:
            updated_span = _COMPANY_NAME_PLACEHOLDER_RE.sub(legal_name, updated_span)
        if updated_span != edit.replacement_span:
            edit.replacement_span = updated_span
            if para_texts and edit.paragraph_index in para_texts:
                orig = para_texts[edit.paragraph_index]
                new_acc = _simulate_accepted_paragraph(orig, edit.target_span, updated_span)
                edit.diff_ratio = compute_word_diff_ratio(orig, new_acc)
            replaced += 1
    return replaced


def _enforce_party_labels(
    edits: list[SurgicalEdit],
    para_texts: dict[int, str],
    party_map: PartyRoleMap | None,
) -> int:
    """Replace drifted generic role labels ('Customer', 'Vendor') with the contract's PartyRoleMap names."""
    if party_map is None:
        return 0

    cp_lower = {lbl.strip().lower() for lbl in party_map.counterparty_labels if lbl.strip()}
    cp_primary = ""
    if not (cp_lower & {"customer", "client", "buyer"}):
        cp_primary = next(
            (
                lbl.strip()
                for lbl in party_map.counterparty_labels
                if lbl.strip()
                and lbl.strip().lower() not in {"customer", "client", "buyer", "company"}
            ),
            "",
        )

    us_lower = {lbl.strip().lower() for lbl in party_map.us_labels if lbl.strip()}
    us_primary = ""
    if not (us_lower & {"vendor", "supplier", "provider"}):
        us_primary = next(
            (
                lbl.strip()
                for lbl in party_map.us_labels
                if lbl.strip() and lbl.strip().lower() not in {"vendor", "supplier", "provider"}
            ),
            "",
        )

    if not cp_primary and not us_primary:
        return 0

    fixed = 0
    for edit in edits:
        if not edit.replacement_span:
            continue
        orig = para_texts.get(edit.paragraph_index, "")
        updated = edit.replacement_span

        if (
            cp_primary
            and not re.search(r"\bCustomers?\b", orig)
            and not re.search(r"\bCustomers?\b", edit.target_span)
        ):
            updated = re.sub(
                r"\bCustomer('s|s')?\b",
                lambda m: f"{cp_primary}{m.group(1) or ''}",
                updated,
            )

        if us_primary:
            for gen in ("Vendor", "Supplier"):
                if not re.search(rf"\b{gen}\b", orig) and not re.search(
                    rf"\b{gen}\b", edit.target_span
                ):
                    updated = re.sub(
                        rf"\b{gen}('s|s')?\b",
                        lambda m: f"{us_primary}{m.group(1) or ''}",
                        updated,
                    )

        if updated != edit.replacement_span:
            edit.replacement_span = updated
            if orig:
                new_acc = _simulate_accepted_paragraph(orig, edit.target_span, updated)
                edit.diff_ratio = compute_word_diff_ratio(orig, new_acc)
            fixed += 1
    return fixed


def _flag_foreign_emails(
    edits: list[SurgicalEdit],
    doc: DocumentTree,
    *,
    allowed_emails: set[str] | None = None,
) -> None:
    """Warn internally if any proposed edit injects an external email not present in the contract."""
    doc_emails = {
        m.group(0).lower()
        for p in doc.paragraphs
        for m in EMAIL_RE.finditer(p.text_accepted or p.text_original or "")
    }
    if allowed_emails:
        doc_emails |= {e.strip().lower() for e in allowed_emails if e and e.strip()}
    for edit in edits:
        if not edit.replacement_span:
            continue
        foreign = [
            m.group(0)
            for m in EMAIL_RE.finditer(edit.replacement_span)
            if m.group(0).lower() not in doc_emails
        ]
        if foreign:
            uniq = ", ".join(dict.fromkeys(foreign))
            warn_line = (
                f"• Warning: Proposed edit introduces external email ({uniq}) not present "
                "in this agreement - verify before sending."
            )
            if warn_line not in edit.internal_comment:
                edit.internal_comment = (
                    f"{edit.internal_comment}\n{warn_line}".strip()
                    if edit.internal_comment
                    else warn_line
                )


def _flag_bracket_placeholders(edits: list[SurgicalEdit]) -> None:
    """Warn internally if any proposed edit introduces a bracketed fill-in placeholder."""
    for edit in edits:
        if not edit.replacement_span:
            continue
        placeholders = [
            m.group(0)
            for m in BRACKET_PLACEHOLDER_RE.finditer(edit.replacement_span)
            if m.group(0)[1:-1].strip().lower() not in _STANDARD_DRAFTING_BRACKETS
        ]
        if placeholders:
            uniq = ", ".join(dict.fromkeys(placeholders))
            warn_line = f"• Action needed: Fill in bracketed placeholder ({uniq}) before sending."
            if warn_line not in edit.internal_comment:
                edit.internal_comment = (
                    f"{edit.internal_comment}\n{warn_line}".strip()
                    if edit.internal_comment
                    else warn_line
                )
