"""Parameterized 20-clause cold-start Series A/B B2B SaaS Playbook generator."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from rulebook.models import CompanyProfile, FallbackBand, Playbook, PlaybookRule

COLD_START_CLAUSE_IDS: tuple[str, ...] = (
    "payment_terms",
    "term_and_termination",
    "warranties",
    "ip_ownership",
    "data_privacy_security",
    "indemnification",
    "limitation_of_liability",
    "sla_support",
    "assignment",
    "confidentiality",
    "ai_data_usage",
    "governing_law",
    "insurance",
    "publicity",
    "force_majeure",
    "audit_rights",
    "export_controls",
    "non_solicitation",
    "bcdr",
    "beta_and_precedence",
)


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_text(raw: str, fallback: str) -> str:
    val = (raw or "").strip()
    return val if val else fallback


def _join_list(items: list[str], fallback: str) -> str:
    cleaned = [item.strip() for item in items if item and item.strip()]
    if not cleaned:
        return fallback
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} or {cleaned[1]}"
    return ", ".join(cleaned[:-1]) + f", or {cleaned[-1]}"


def _baseline_meta() -> dict[str, object]:
    return {
        "source": "cold_start_baseline",
        "standard_language_source": "cold_start_baseline",
        "profile_parameterized": True,
    }


def build_cold_start_playbook(profile: CompanyProfile) -> Playbook:
    """Generate a ready-to-run 20-clause SaaS Playbook parameterized by CompanyProfile."""
    role: Literal["vendor", "customer"] = profile.our_role
    is_vendor = role == "vendor"

    company = _clean_text(
        profile.company_legal_name,
        "Provider" if is_vendor else "Customer",
    )
    email = _clean_text(profile.legal_notice_email, "legal@company.com")
    gov_law = _clean_text(profile.preferred_governing_law, "Delaware")
    venues_text = _join_list(profile.acceptable_venues, "California or New York")
    cisg_clause = (
        " The United Nations Convention on Contracts for the International Sale of Goods (UN CISG) is expressly excluded."
        if profile.exclude_un_cisg
        else ""
    )

    cap = _clean_text(profile.liability_cap, "1x 12-month fees")
    super_cap = _clean_text(profile.super_cap, "2x 12-month fees (max $1M) for security/indemnity")
    cgl_limit = _clean_text(profile.insurance_cgl_limit, "$1M per occurrence / $2M aggregate")
    cyber_limit = _clean_text(profile.insurance_cyber_eo_limit, "$5M Cyber & Tech E&O")

    pay_pref = _clean_text(profile.payment_terms_preferred, "Net 30")
    pay_fallback = _clean_text(profile.payment_terms_fallback, "Net 60")
    billing_cadence = _clean_text(profile.billing_cadence, "Annual in advance")

    certs = _join_list(profile.security_certifications, "SOC 2 Type II")
    ai_clause = (
        f"{company} will not use Customer Data to train or fine-tune foundation or third-party AI/LLM models."
        if profile.no_llm_training_on_customer_data
        else f"{company} processes Customer Data solely in accordance with documented AI processing controls."
    )
    telemetry_clause = (
        f" {company} may collect and retain aggregated, anonymized usage telemetry to operate, secure, and improve the Service."
        if profile.retain_anonymized_telemetry
        else ""
    )

    sla_uptime = _clean_text(profile.sla_uptime, "99.9%")
    resp_std = _clean_text(profile.support_response_standard, "4 business hours")
    resp_paid = _clean_text(profile.support_response_paid, "1 hour (Paid Platinum)")
    credit_cap = _clean_text(profile.sla_credit_cap, "10%–25% of monthly subscription fees")

    pb_name = (
        f"{profile.company_legal_name.strip()} Living Playbook"
        if profile.company_legal_name.strip()
        else "Rulebook SaaS Living Playbook"
    )

    if is_vendor:
        rules = [
            PlaybookRule(
                clause_id="payment_terms",
                title="Payment Terms, Taxes & Renewals",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Shorter payment windows than {pay_pref} (e.g., Net 15 or due on receipt), upfront {billing_cadence.lower()} invoicing, non-refundable fee clauses without carve-outs, and clear tax exclusions favor {company}.",
                preferred_position=f"Fees are invoiced {billing_cadence.lower()} and payable {pay_pref} from invoice date, exclusive of taxes; late undisputed amounts accrue standard interest and non-payment permits suspension after notice.",
                standard_language=f"Customer shall pay all undisputed fees {billing_cadence.lower()} within {pay_pref} from the invoice date. All fees are non-cancelable, non-refundable (except as expressly set forth herein), and exclusive of applicable taxes.",
                acceptable_range=[
                    FallbackBand(
                        condition="deal_value >= 100000",
                        position=f"Extend payment window up to {pay_fallback} for enterprise procurement.",
                        max_limit=pay_fallback,
                    ),
                    FallbackBand(
                        condition="any",
                        position="30-day written notice to dispute fees in good faith before late interest or suspension.",
                        max_limit="Good-faith dispute carve-out only",
                    ),
                ],
                walk_away_red_lines=[
                    "Payment contingent on Customer end-client collection or post-deployment acceptance",
                    "Right of set-off against unrelated agreements",
                    "Payment terms exceeding Net 90 or unconditional free extensions",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="term_and_termination",
                title="Term, Termination, Cure & Refunds",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Committed initial subscription term without termination for convenience, at least 30-day cure period, and no pro-rata refunds on customer convenience exit favor {company}.",
                preferred_position="Committed initial and renewal terms per the Order Form; termination permitted only for uncured material breach after thirty (30) days written notice; no termination for convenience; preserve any existing pro-rata refund right if Customer terminates for Provider's uncured material breach (never strip a breach refund, and never grant refunds for convenience).",
                standard_language="This Agreement commences on the Effective Date and continues for the Initial Term set forth in the Order Form, automatically renewing for successive one-year periods unless either party provides written notice of non-renewal at least thirty (30) days prior to renewal. Either party may terminate for material breach uncured thirty (30) days after written notice.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Remove auto-renewal in favor of mutual written renewal or 60-day non-renewal notice.",
                        max_limit="Explicit written renewal",
                    ),
                    FallbackBand(
                        condition="any",
                        position="Pro-rata refund of prepaid unused fees only upon termination by Customer for Provider's uncured material breach.",
                        max_limit="Breach refund only (never convenience)",
                    ),
                ],
                walk_away_red_lines=[
                    "Customer termination for convenience with pro-rata refund of annual prepaid fees",
                    "Unilateral termination for regulatory 'discouragement' or internal policy change",
                    "Term start date delayed until post-deployment Customer acceptance sign-off",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="warranties",
                title="Warranties & Disclaimers",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Material conformance to Documentation only and full disclaimer of implied warranties (merchantability, fitness, non-infringement) favor {company}.",
                preferred_position=f"{company} warrants that the Service will materially conform to its Documentation during the Subscription Term, with re-performance or breach termination as exclusive remedy; all implied warranties are disclaimed.",
                standard_language=f"{company} warrants that during the Subscription Term the Service will perform materially in accordance with the Documentation. EXCEPT AS EXPRESSLY PROVIDED HEREIN, THE SERVICE IS PROVIDED 'AS IS' AND {company.upper()} DISCLAIMS ALL IMPLIED WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND NON-INFRINGEMENT.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Add mutual corporate authority warranty and commercially reasonable anti-malware screening warranty.",
                        max_limit="Commercially reasonable malware controls",
                    ),
                ],
                walk_away_red_lines=[
                    "Unqualified warranty that the Service will be error-free or uninterrupted",
                    "Time-is-of-the-essence warranty on SaaS delivery",
                    "Warranties covering third-party hardware, customer networks, or open-source modifications",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="ip_ownership",
                title="IP Ownership, Usage Data & Escrow",
                our_role=role,
                lock_state="locked",
                favorable_direction=f"Clear reservation of {company}'s background technology, Platform IP, improvements, and anonymized usage data favors {company}.",
                preferred_position=f"{company} retains all right, title, and interest in the Platform, software, documentation, and aggregated/anonymized telemetry; Customer retains all ownership of Customer Data; no source code escrow.",
                standard_language=f"{company} and its licensors own and retain all right, title, and interest in and to the Service, software, improvements, and documentation. Customer retains all right, title, and interest in and to Customer Data.{telemetry_clause}",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Confirm feedback license is non-exclusive and excludes Customer Confidential Information.",
                        max_limit="No assignment of core Platform IP",
                    ),
                ],
                walk_away_red_lines=[
                    "Work-made-for-hire or assignment of SaaS platform IP or derivatives to Customer",
                    "Mandatory source code escrow deposit for standard multi-tenant SaaS",
                    "Perpetual or irrevocable license to SaaS software post-termination",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="data_privacy_security",
                title="Data Privacy, Security, Subprocessors & BYOK",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Alignment with {certs} controls, 72-hour post-confirmation incident notice, and general subprocessor authorization with notice favor {company}.",
                preferred_position=f"{company} maintains administrative, technical, and physical safeguards aligned with {certs}, notifies Customer within 72 hours after confirming a Security Incident, and utilizes vetted subprocessors under written data-protection terms.",
                standard_language=f"{company} maintains an information security program certified or attested under {certs}. Upon confirming a Security Incident affecting Customer Personal Data, {company} will notify Customer without undue delay and within seventy-two (72) hours. Customer provides general authorization for subprocessors listed in {company}'s trust portal.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="48-hour post-confirmation notice for verified Personal Data breaches and 15–30 day advance notice for new subprocessors.",
                        max_limit="48 hours post-confirmation",
                    ),
                ],
                walk_away_red_lines=[
                    "Customer-held BYOK KMS keys with unilateral instant decryption kill-switch",
                    "Provider responsibility for Customer-managed endpoints, workstations, or networks",
                    "Immediate or <24h breach notification upon unconfirmed suspicion",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="indemnification",
                title="Indemnification & Defense Control",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Narrow IP-infringement indemnity only, sole defense control for {company}, and broad Customer indemnity for Customer Data/misuse favor {company}.",
                preferred_position=f"{company} defends and indemnifies Customer against third-party US/EU IP infringement claims arising from authorized use of the Service, subject to prompt notice, sole defense control, and standard mitigation options.",
                standard_language=f"{company} will defend Customer against any third-party claim alleging that authorized use of the Service directly infringes a third party's intellectual property rights and pay resulting damages finally awarded, provided Customer gives prompt written notice, sole control of defense and settlement, and reasonable cooperation.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position=f"Mutual indemnity for bodily injury, tangible property damage, or gross negligence, subject to {super_cap}.",
                        max_limit=super_cap,
                    ),
                ],
                walk_away_red_lines=[
                    "Uncapped general breach indemnity by Provider",
                    "Advancement of Customer external legal defense fees prior to final adjudication",
                    "Loss of sole control over defense or settlement of IP claims",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="limitation_of_liability",
                title="Limitation of Liability & Super-Caps",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Mutual consequential damages waiver and an aggregate liability cap at or below {cap} favor {company}.",
                preferred_position=f"Each party's aggregate liability is capped at {cap}; mutual waiver of indirect, consequential, incidental, and lost-profit damages; any heightened super-cap strictly bounded at {super_cap}.",
                standard_language=f"EXCEPT FOR PAYMENT OBLIGATIONS AND INFRINGEMENT OF INTELLECTUAL PROPERTY RIGHTS, NEITHER PARTY WILL BE LIABLE FOR INDIRECT, INCIDENTAL, SPECIAL, OR CONSEQUENTIAL DAMAGES. EACH PARTY'S TOTAL AGGREGATE LIABILITY ARISING OUT OF THIS AGREEMENT WILL NOT EXCEED {cap.upper()}.",
                acceptable_range=[
                    FallbackBand(
                        condition="deal_value >= 100000",
                        position=f"Accept heightened super-cap for data breach or confidentiality/IP indemnity up to {super_cap}.",
                        max_limit=super_cap,
                    ),
                ],
                walk_away_red_lines=[
                    "Uncapped general liability or uncapped data/security breach liability for Provider",
                    "Asymmetric consequential damages waiver protecting only Customer",
                    "Waiver of Customer's duty to mitigate damages",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="sla_support",
                title="SLA, Support Tiers & Maintenance",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Target uptime at or below {sla_uptime}, standard response target of {resp_std} ({resp_paid} for paid Platinum), and service credits capped at {credit_cap} as sole remedy favor {company}.",
                preferred_position=f"{sla_uptime} monthly availability SLA excluding scheduled maintenance and force majeure; {resp_std} standard support response ({resp_paid} on paid Platinum tier); service credits capped at {credit_cap} as sole remedy.",
                standard_language=f"{company} will use commercially reasonable efforts to maintain {sla_uptime} monthly uptime availability, excluding scheduled maintenance windows. Standard support response target is {resp_std} (with {resp_paid} available under a paid Platinum support add-on). Cumulative SLA credits in any billing month shall not exceed {credit_cap} and constitute Customer's sole and exclusive remedy.",
                acceptable_range=[
                    FallbackBand(
                        condition="deal_value >= 100000",
                        position="Allow termination right without penalty only after chronic SLA failure (e.g., 3 consecutive months below threshold).",
                        max_limit="Chronic SLA exit without cash damages",
                    ),
                ],
                walk_away_red_lines=[
                    "Cash refunds or uncapped damages instead of invoice service credits",
                    "Uncompensated 24x7 dedicated engineering staffing or change freezes",
                    "SLA guarantees covering customer-side internet, browser, or third-party outages",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="assignment",
                title="Assignment & Divestitures",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Permitting {company} to assign without consent in a merger, acquisition, or sale of substantially all assets favors {company}.",
                preferred_position="Neither party may assign without prior written consent, except either party may assign to an affiliate or in connection with a merger, acquisition, corporate reorganization, or sale of substantially all assets.",
                standard_language="Neither party may assign this Agreement without the other party's prior written consent, except that either party may assign this Agreement without consent to an Affiliate or in connection with a merger, acquisition, or sale of all or substantially all of its assets, provided the assignee assumes all obligations hereunder.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Require written notice within 30 days after M&A assignment and prohibit assignment to a direct competitor.",
                        max_limit="Direct-competitor restriction",
                    ),
                ],
                walk_away_red_lines=[
                    "Blocking Provider M&A, financing, or corporate restructuring without Customer veto",
                    "Free perpetual post-divestiture transition licenses for spun-out entities",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="confidentiality",
                title="Confidentiality & Data Purge",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Mutual confidentiality obligations with standard 3–5 year survival (trade secrets protected while secret), standard carve-outs, and routine backup retention favor {company}.",
                preferred_position="Mutual confidentiality for 3 years post-termination (trade secrets as long as protected by law), standard public/prior/independent exceptions, and return or deletion of Customer Data subject to automated backup retention.",
                standard_language="Each party will protect the other's Confidential Information using at least reasonable care and use it solely to perform under this Agreement for three (3) years following termination (and indefinitely for trade secrets). Upon written request after termination, each party will delete Confidential Information, except copies retained in automated archival backups subject to ongoing confidentiality.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Extend general confidentiality survival to 5 years post-termination and provide deletion certification upon request.",
                        max_limit="5-year survival + routine backup carve-out",
                    ),
                ],
                walk_away_red_lines=[
                    "Immediate manual purge of immutable disaster-recovery backups",
                    "One-way confidentiality protecting only Customer",
                    "Waiver of equitable-relief carve-out or compelled-disclosure notice protection",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="ai_data_usage",
                title="AI Governance & Training Data",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Clear commitment on LLM training restrictions while preserving anonymized operational telemetry and disclaimed probabilistic AI outputs favors {company}.",
                preferred_position=f"{ai_clause}{telemetry_clause} Customer remains responsible for reviewing AI-assisted outputs prior to production or regulated reliance.",
                standard_language=f"{ai_clause}{telemetry_clause} Customer acknowledges that AI-assisted features are probabilistic and agrees to apply appropriate human review before relying on generated outputs.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Provide annual subprocessors list update and explicit opt-out controls for optional AI features.",
                        max_limit="No Customer Data used to train shared foundation models",
                    ),
                ],
                walk_away_red_lines=[
                    "7-year custom model explainability APIs or source-weight disclosure mandates",
                    "Strict liability or guaranteed 100% factual accuracy warranty for generative AI outputs",
                    "Restriction preventing aggregated, de-identified security/performance telemetry",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="governing_law",
                title="Governing Law, Venue & Legal Notices",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Governing law of {gov_law} (or acceptable venues {venues_text}) with UN CISG excluded and legal notices delivered to {email} favors {company}.",
                preferred_position=f"Governed by {gov_law} law (acceptable fallback: {venues_text}), excluding conflict-of-laws rules{' and UN CISG' if profile.exclude_un_cisg else ''}; formal legal notices to {company} must be sent to {email}.",
                standard_language=f"This Agreement is governed by the laws of the State of {gov_law}, without regard to conflict-of-laws principles.{cisg_clause} Formal legal notices to {company} shall be sent in writing to {email} and are deemed received upon confirmed electronic transmission or courier delivery.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position=f"Accept {venues_text} governing law and federal/state courts therein.",
                        max_limit=venues_text,
                    ),
                ],
                walk_away_red_lines=[
                    "Application of UN CISG to SaaS subscriptions",
                    "Mandatory foreign local court venue for standard US B2B SaaS agreements",
                    "Notice clauses omitting email delivery to legal counsel",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="insurance",
                title="Insurance Coverage & COI Limits",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Insurance requirements aligned with active COI limits ({cgl_limit} CGL; {cyber_limit}) and certificates provided upon request favor {company}.",
                preferred_position=f"{company} maintains Commercial General Liability of {cgl_limit} and Cyber & Tech E&O of {cyber_limit}, evidenced by standard COI upon request.",
                standard_language=f"During the Subscription Term, {company} will maintain commercially reasonable insurance coverage, including Commercial General Liability ({cgl_limit}) and Cyber and Technology Errors & Omissions ({cyber_limit}), and will furnish a Certificate of Insurance upon Customer's reasonable written request.",
                acceptable_range=[
                    FallbackBand(
                        condition="deal_value >= 100000",
                        position="Provide 30 days' notice of policy cancellation and include standard blanket additional-insured endorsement under CGL where commercially available.",
                        max_limit=f"Capped at active COI limits ({cgl_limit} CGL; {cyber_limit})",
                    ),
                ],
                walk_away_red_lines=[
                    "Mandatory insurance limits exceeding active COI coverage without deal sign-off",
                    "Waiver of subrogation or primary non-contributory endorsements across all lines unconditionally",
                    "Naming Customer as additional insured on Cyber/Tech E&O policies",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="publicity",
                title="Publicity & Logo Rights",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Allowing {company} to list Customer's name and standard logo on its website and investor/sales decks (subject to brand guidelines) favors {company}.",
                preferred_position=f"{company} may identify Customer by name and logo in customer lists and marketing materials in accordance with Customer's brand guidelines; press releases require mutual written approval.",
                standard_language=f"{company} may include Customer's name and logo in its published customer lists and website solely to identify Customer as a user of the Service, subject to Customer's standard trademark guidelines. Any press release or case study requires Customer's prior written consent.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Require Customer's prior written consent (email sufficient) before any logo or name usage.",
                        max_limit="Prior written opt-in for logo use",
                    ),
                ],
                walk_away_red_lines=[
                    "Financial liquidated damages for inadvertent logo display",
                    "Restriction prohibiting internal confidential reference checks or investor reporting",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="force_majeure",
                title="Force Majeure",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Mutual force majeure relief excluding payment obligations for Services already rendered favors {company}.",
                preferred_position="Neither party is liable for delays caused by events beyond reasonable control (excluding payment obligations); either party may terminate if force majeure persists beyond 30–60 days.",
                standard_language="Neither party shall be liable for any failure or delay in performance (other than Customer's payment obligations for Services delivered) due to causes beyond its reasonable control, including acts of God, natural disasters, war, terrorism, civil unrest, or widespread telecommunications failures. If such event continues for more than thirty (30) consecutive days, either party may terminate the affected Order Form upon written notice.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Allow pro-rata refund of prepaid unused fees only if Provider terminates or Customer terminates after 30+ days of total outage due to force majeure.",
                        max_limit="Termination after 30 days with unused-period refund",
                    ),
                ],
                walk_away_red_lines=[
                    "Force majeure excusing Customer from paying fees for Services already delivered",
                    "Requiring Provider to guarantee zero downtime during widespread cloud/grid outages",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="audit_rights",
                title="Audit Rights & Security Assessments",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Satisfying security audits via {certs} reports and written questionnaires rather than disruptive on-site audits favors {company}.",
                preferred_position=f"Audit rights satisfied annually via {company}'s latest {certs} report and security summaries; any supplemental audit capped at once per year on 30 days' notice at Customer's sole expense during business hours.",
                standard_language=f"{company} will provide Customer annually with its current {certs} audit report or equivalent third-party security attestation under NDA, which shall satisfy Customer's routine audit requirements. If legally mandated by a regulator or following a confirmed Security Incident, Customer may conduct a reasonable audit no more than once annually upon thirty (30) days' written notice, during normal business hours, and at Customer's sole expense.",
                acceptable_range=[
                    FallbackBand(
                        condition="deal_value >= 150000",
                        position="Allow one annual remote security questionnaire review plus on-site regulator-mandated audit at Customer's expense.",
                        max_limit="1x/year, 30 days notice, Customer expense",
                    ),
                ],
                walk_away_red_lines=[
                    "Unrestricted or unannounced on-site physical/network audits",
                    "Customer penetration testing against shared multi-tenant production infrastructure",
                    "Audits conducted at Provider's expense without a confirmed material breach",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="export_controls",
                title="Export Controls & Sanctions",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Mutual compliance with applicable US/EU export laws and Customer warranty that it is not on any restricted/OFAC list favors {company}.",
                preferred_position="Mutual compliance with applicable export control and sanctions laws (EAR, OFAC); Customer represents it is not located in an embargoed jurisdiction or on any denied-party list.",
                standard_language="Each party shall comply with all applicable export control and economic sanctions laws and regulations, including those administered by the U.S. Department of Commerce (EAR) and Office of Foreign Assets Control (OFAC). Customer represents and warrants that neither Customer nor its Authorized Users are located in an embargoed country or listed on any government restricted-party list.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Limit Customer representation to knowledge-qualified sanctions compliance and include immediate suspension right if sanctions trigger.",
                        max_limit="Immediate suspension on sanctions match",
                    ),
                ],
                walk_away_red_lines=[
                    "Requiring Provider to indemnify Customer for Customer's export-control violations",
                    "Prohibiting Provider from suspending access upon a confirmed OFAC/sanctions match",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="non_solicitation",
                title="Non-Solicitation",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Omitting non-solicitation or limiting it to mutual targeted solicitation for 12 months with a general job-posting carve-out favors {company}.",
                preferred_position="Avoid broad non-solicitation covenants; if required, make mutual for twelve (12) months limited to personnel directly involved in the engagement, excluding general public job advertisements.",
                standard_language="During the Subscription Term and for twelve (12) months thereafter, neither party shall knowingly solicit for employment any employee of the other party who was directly involved in performing or receiving Services hereunder; provided, however, that general solicitations via public job boards or recruiting firms not specifically targeted at the other party's employees shall not constitute a breach.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Mutual 12-month non-solicitation of directly assigned personnel with standard general-solicitation carve-out.",
                        max_limit="12 months mutual with public-posting carve-out",
                    ),
                ],
                walk_away_red_lines=[
                    "One-way non-solicitation binding only Provider",
                    "Liquidated damages penalties (e.g., 100% of annual salary) or restriction on general hiring",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="bcdr",
                title="Business Continuity & Disaster Recovery",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Maintaining a commercially reasonable BCDR plan tested annually without rigid hardware-specific or sub-hour RTO/RPO guarantees favors {company}.",
                preferred_position=f"{company} maintains and tests a commercially reasonable Business Continuity and Disaster Recovery (BCDR) plan at least annually to minimize service disruption, without material degradation during the Term.",
                standard_language=f"{company} maintains and tests at least annually a commercially reasonable Business Continuity and Disaster Recovery (BCDR) plan designed to maintain continuity of the Service and protect Customer Data against catastrophic loss, and shall not materially reduce overall BCDR protections during the Subscription Term.",
                acceptable_range=[
                    FallbackBand(
                        condition="deal_value >= 150000",
                        position="Commit to commercially reasonable target RTO <= 24 hours and RPO <= 24 hours for production multi-tenant cloud services.",
                        max_limit="RTO/RPO 24 hours target",
                    ),
                ],
                walk_away_red_lines=[
                    "Dedicated single-tenant cold-standby replication or customer-dictated RTO/RPO < 1 hour without enterprise add-on fees",
                    "Mandatory disclosure of proprietary disaster-recovery runbooks or vendor infrastructure diagrams",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="beta_and_precedence",
                title="Beta / Evaluation Services & Order of Precedence",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Providing Beta/Evaluation features 'as is' without SLA/indemnity and establishing Order Form > MSA > DPA/Schedules precedence (while keeping DPA supreme for privacy) favors {company}.",
                preferred_position="Beta or free evaluation features are provided 'as is' without warranties, SLAs, or indemnity and may be discontinued anytime; conflicts resolve in order: Order Form (commercial terms) -> DPA (privacy) -> MSA -> Schedules.",
                standard_language="Any Beta or evaluation features are provided 'AS IS' without warranty, SLA, or indemnification obligations and may be modified or discontinued at any time. In the event of conflict between documents, the following order of precedence applies: (1) the applicable Order Form (solely for commercial quantities, fees, and term), (2) the DPA (solely for Personal Data protection), (3) this Agreement, and (4) any attached Schedules.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Specify that an Order Form only overrides the MSA where it expressly references the superseded MSA section.",
                        max_limit="Express override required on Order Forms",
                    ),
                ],
                walk_away_red_lines=[
                    "Subjecting free Beta or pilot features to full production SLA credits and IP indemnity",
                    "Allowing Customer purchase-order boilerplate terms to supersede the MSA",
                ],
                metadata=_baseline_meta(),
            ),
        ]
    else:
        # Customer / Procurement role baseline
        rules = [
            PlaybookRule(
                clause_id="payment_terms",
                title="Payment Terms, Taxes & Renewals",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Longer payment terms ({pay_pref} or {pay_fallback}), invoicing only upon delivery/activation, and right to withhold disputed invoices favor {company}.",
                preferred_position=f"Undisputed invoices payable {pay_pref} (fallback {pay_fallback}) in arrears or upon service activation; {company} may withhold disputed amounts in good faith without suspension; no unilateral renewal price hikes.",
                standard_language=f"{company} shall pay undisputed invoices within {pay_pref} of receipt of a valid invoice. {company} may withhold payment of any invoiced amount disputed in good faith without incurring late fees or suspension of the Service.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position=f"Accept {billing_cadence.lower()} invoicing with {pay_fallback} payment window and written 30-day breach/dispute cure.",
                        max_limit=pay_fallback,
                    ),
                ],
                walk_away_red_lines=[
                    "Auto-debit or unilateral fee increases upon renewal without cap",
                    "Immediate service suspension for good-faith billing disputes",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="term_and_termination",
                title="Term, Termination, Cure & Refunds",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"No silent auto-renewal, right to terminate for uncured breach with pro-rata refund of prepaid unused fees, and post-termination data export favor {company}.",
                preferred_position=f"No automatic renewal without {company}'s written notice; termination for uncured material breach after 30 days with pro-rata refund of prepaid unused fees and 30-day transition data export.",
                standard_language=f"This Agreement shall not automatically renew unless mutually agreed in writing. {company} may terminate for Provider's uncured material breach upon thirty (30) days' written notice and receive a pro-rata refund of any prepaid, unused fees.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Accept auto-renewal with 60-day opt-out notice window and full transition data export.",
                        max_limit="60-day opt-out window",
                    ),
                ],
                walk_away_red_lines=[
                    "Forfeiture of prepaid fees upon termination for Provider's uncured breach",
                    "Immediate deletion of Customer Data without a post-termination export window",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="warranties",
                title="Warranties & Disclaimers",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Express Documentation conformance, professional services, and anti-malware warranties favor {company}.",
                preferred_position="Provider warrants material conformance to Documentation, industry-standard anti-malware controls, and qualified personnel; breach remedies include prompt fix or pro-rata refund.",
                standard_language="Provider warrants that the Service will materially conform to the Documentation throughout the Term, will be free of known malicious code, and will not be materially degraded in core functionality.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Accept standard implied-warranty disclaimer where express conformance and security warranties remain intact.",
                        max_limit="Express conformance + anti-malware warranty",
                    ),
                ],
                walk_away_red_lines=[
                    "Complete 'AS IS' disclaimer removing all Documentation conformance warranties",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="ip_ownership",
                title="IP Ownership, Usage Data & Escrow",
                our_role=role,
                lock_state="locked",
                favorable_direction=f"Unqualified ownership by {company} of all Customer Data, outputs, and deliverables favors {company}.",
                preferred_position=f"{company} retains exclusive ownership of all Customer Data and generated outputs; Provider receives only a limited license to host and process Customer Data solely to deliver the Service.",
                standard_language=f"{company} retains all right, title, and interest in and to all Customer Data and outputs generated therefrom. Provider is granted solely a limited, non-exclusive license during the Term to process Customer Data strictly as necessary to provide the Service.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Permit strictly de-identified aggregate operational metrics if Customer cannot be re-identified.",
                        max_limit="Strictly de-identified aggregate telemetry only",
                    ),
                ],
                walk_away_red_lines=[
                    "Any ownership claim by Provider over Customer Data or Customer deliverables",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="data_privacy_security",
                title="Data Privacy, Security, Subprocessors & BYOK",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Verified {certs} compliance, prompt security-incident notice (24–48 hours), and prior subprocessor notice with objection rights favor {company}.",
                preferred_position=f"Provider maintains {certs} safeguards, notifies {company} within 48 hours of confirming a Security Incident, and provides advance notice and objection rights for new subprocessors.",
                standard_language=f"Provider shall maintain {certs} security controls and notify {company} within forty-eight (48) hours of confirming any Security Incident affecting Customer Data, with 30 days' advance notice of any new subprocessor.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Accept 72-hour breach notice after confirmation for non-critical incidents.",
                        max_limit="72 hours post-confirmation",
                    ),
                ],
                walk_away_red_lines=[
                    "Unrestricted right to lower security posture or add subprocessors without notice",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="indemnification",
                title="Indemnification & Defense Control",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Broad IP infringement and data-breach/gross-negligence indemnification by Provider favors {company}.",
                preferred_position="Provider defends and indemnifies Customer against third-party IP infringement, gross negligence, and willful misconduct claims, with obligation to procure rights, replace, or refund prepaid unused fees.",
                standard_language=f"Provider shall defend, indemnify, and hold harmless {company} from third-party claims alleging that the Service infringes third-party intellectual property rights or arising from Provider's gross negligence or willful misconduct.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position=f"Allow Provider defense control provided no admission of fault or non-monetary obligation binds {company} without consent.",
                        max_limit="Mutual consent for non-monetary settlements",
                    ),
                ],
                walk_away_red_lines=[
                    "Zero IP infringement indemnity from Provider",
                    "Settlement binding Customer to admission of fault without Customer consent",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="limitation_of_liability",
                title="Limitation of Liability & Super-Caps",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Higher Provider liability cap ({cap}) with super-cap ({super_cap}) for data breach, confidentiality, and IP indemnity favors {company}.",
                preferred_position=f"Mutual consequential damages waiver; general liability capped at {cap}; heightened super-cap of {super_cap} for data breach, confidentiality, and IP indemnification.",
                standard_language=f"EACH PARTY'S GENERAL AGGREGATE LIABILITY SHALL NOT EXCEED {cap.upper()}, EXCEPT THAT LIABILITY ARISING FROM DATA BREACH, CONFIDENTIALITY BREACH, OR IP INDEMNIFICATION SHALL BE SUBJECT TO A SUPER-CAP OF {super_cap.upper()}.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position=f"Accept 12-month fees general cap when {super_cap} applies to security and IP indemnity.",
                        max_limit=cap,
                    ),
                ],
                walk_away_red_lines=[
                    "Total Provider liability capped below 12 months' fees for data breach or IP infringement",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="sla_support",
                title="SLA, Support Tiers & Maintenance",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Guaranteed {sla_uptime} uptime, {resp_std} ({resp_paid} urgent) response, and termination right for chronic SLA misses favor {company}.",
                preferred_position=f"Minimum {sla_uptime} monthly uptime, {resp_std} standard support response ({resp_paid} urgent), SLA credits up to {credit_cap}, and penalty-free termination on chronic SLA failure.",
                standard_language=f"Provider guarantees {sla_uptime} monthly uptime availability and {resp_std} standard support response ({resp_paid} for urgent priority tickets), with invoice credits up to {credit_cap} and termination rights with pro-rata refund upon chronic SLA failure.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Accept 3 consecutive months below SLA threshold as chronic failure trigger.",
                        max_limit="3 consecutive SLA breaches",
                    ),
                ],
                walk_away_red_lines=[
                    "Zero uptime SLA commitment or unlimited unilateral maintenance windows",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="assignment",
                title="Assignment & Divestitures",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Permitting {company} to assign to affiliates or in M&A while requiring notice of Provider M&A favors {company}.",
                preferred_position=f"{company} may assign to affiliates or in M&A without consent; Provider must notify {company} upon change of control and may not assign to a direct competitor of {company}.",
                standard_language=f"{company} may assign this Agreement to an Affiliate or successor without consent. Provider may assign in connection with a merger or acquisition upon written notice, provided the assignee is not a direct competitor of {company}.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Mutual M&A assignment right with written notice.",
                        max_limit="Mutual M&A assignment",
                    ),
                ],
                walk_away_red_lines=[
                    "Prohibiting Customer internal reorganization or affiliate use",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="confidentiality",
                title="Confidentiality & Data Purge",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"5-year confidentiality survival, strict protection of Customer Data, and prompt deletion certification upon exit favor {company}.",
                preferred_position="Mutual confidentiality for 5 years post-termination (indefinite for trade secrets and Personal Data) with written deletion confirmation within 30 days of termination.",
                standard_language="Each party will protect the other's Confidential Information for five (5) years following termination (and indefinitely for trade secrets and Personal Data) and certify deletion of Customer Data within thirty (30) days of written request after termination.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Allow automated backup retention provided backups remain encrypted and unaccessed until normal expiry.",
                        max_limit="Encrypted immutable backup carve-out",
                    ),
                ],
                walk_away_red_lines=[
                    "Provider right to retain or monetize Customer Confidential Information post-termination",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="ai_data_usage",
                title="AI Governance & Training Data",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Express prohibition on using Customer Data or prompts to train shared or third-party AI models favors {company}.",
                preferred_position=f"Strict prohibition on training or fine-tuning any shared/third-party AI/LLM models using {company}'s Customer Data, prompts, or outputs.",
                standard_language=f"Provider shall not use, and shall ensure its subprocessors do not use, {company}'s Customer Data, prompts, or outputs to train, fine-tune, or improve any foundation or third-party artificial intelligence or machine learning models.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Permit aggregated system performance metrics containing zero Customer Data or prompt text.",
                        max_limit="Zero Customer Data or prompt retention for training",
                    ),
                ],
                walk_away_red_lines=[
                    "Broad license allowing Provider to train shared LLMs on Customer Data",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="governing_law",
                title="Governing Law, Venue & Legal Notices",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Governing law of {gov_law} (or {venues_text}) with UN CISG excluded and legal notices copied to {email} favors {company}.",
                preferred_position=f"Governed by {gov_law} law (fallback: {venues_text}){', UN CISG excluded' if profile.exclude_un_cisg else ''}; legal notices to {company} sent to {email}.",
                standard_language=f"This Agreement is governed by the laws of the State of {gov_law}.{cisg_clause} Formal legal notices to {company} shall be sent to {email}.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position=f"Accept {venues_text} as neutral US commercial venue.",
                        max_limit=venues_text,
                    ),
                ],
                walk_away_red_lines=[
                    "Foreign non-US venue without mutual consent",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="insurance",
                title="Insurance Coverage & COI Limits",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Requiring Provider to maintain at least {cgl_limit} CGL and {cyber_limit} with COI delivery favors {company}.",
                preferred_position=f"Provider maintains {cgl_limit} Commercial General Liability and {cyber_limit} Cyber & Tech E&O and provides an updated COI upon request.",
                standard_language=f"Provider shall maintain Commercial General Liability ({cgl_limit}) and Cyber & Technology E&O ({cyber_limit}) coverage throughout the Term and provide a Certificate of Insurance upon {company}'s request.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Accept standard blanket endorsements and annual COI renewal proof.",
                        max_limit=f"{cgl_limit} CGL; {cyber_limit}",
                    ),
                ],
                walk_away_red_lines=[
                    "No Cyber/Tech E&O insurance coverage by SaaS provider handling Customer Data",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="publicity",
                title="Publicity & Logo Rights",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Requiring {company}'s prior written consent before any logo, name, or press release usage favors {company}.",
                preferred_position=f"Provider may not use {company}'s name, trademarks, or logo in marketing or press releases without {company}'s prior written consent.",
                standard_language="Neither party may issue a press release or use the other party's name, logo, or trademarks in marketing materials without the other party's prior written consent.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Allow revocable permission for website logo list only after go-live with written email approval.",
                        max_limit="Revocable written approval",
                    ),
                ],
                walk_away_red_lines=[
                    "Automatic irrevocable right to use Customer trademarks in marketing",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="force_majeure",
                title="Force Majeure",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Requiring prompt notice, mitigation efforts, and penalty-free termination with refund after 30 days of force majeure outage favors {company}.",
                preferred_position="Force majeure requires prompt notice and mitigation; if outage exceeds 30 days, Customer may terminate with a pro-rata refund of prepaid unused fees.",
                standard_language=f"Neither party is liable for delays beyond reasonable control, provided the affected party gives prompt notice and uses commercially reasonable mitigation efforts. If an outage prevents material performance for thirty (30) days, {company} may terminate and receive a pro-rata refund of prepaid unused fees.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Allow 45 days before force majeure termination trigger.",
                        max_limit="45-day force majeure termination",
                    ),
                ],
                walk_away_red_lines=[
                    "Customer forced to pay ongoing fees during prolonged >30-day force majeure outage",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="audit_rights",
                title="Audit Rights & Security Assessments",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Annual access to {certs} reports plus audit rights after a Security Incident or regulator mandate favor {company}.",
                preferred_position=f"Annual delivery of {certs} reports plus audit rights upon reasonable notice following a Security Incident or regulatory inquiry.",
                standard_language=f"Provider will supply annual {certs} reports upon request and permit {company} or an independent auditor to audit security compliance upon reasonable notice following a Security Incident or regulatory mandate.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Limit routine audits to annual SOC 2 review plus written questionnaire unless a breach occurs.",
                        max_limit="SOC 2 + for-cause audit",
                    ),
                ],
                walk_away_red_lines=[
                    "Zero audit visibility even after a confirmed data breach",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="export_controls",
                title="Export Controls & Sanctions",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Mutual compliance with export control laws and Provider confirmation that no sanctioned entities process Customer Data favor {company}.",
                preferred_position="Mutual compliance with US/EU export control and sanctions laws (EAR, OFAC); Provider confirms no sanctioned subprocessor or restricted jurisdiction hosts Customer Data.",
                standard_language="Each party shall comply with applicable export control and economic sanctions laws (including EAR and OFAC). Provider represents that it will not host or process Customer Data in any embargoed jurisdiction.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Standard mutual export-control compliance covenant.",
                        max_limit="Mutual compliance",
                    ),
                ],
                walk_away_red_lines=[
                    "Hosting Customer Data in embargoed jurisdictions",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="non_solicitation",
                title="Non-Solicitation",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Mutual 12-month non-solicitation of directly assigned personnel with general job-posting carve-out favors {company}.",
                preferred_position="Mutual 12-month non-solicitation of personnel directly involved in the engagement, carving out general job advertisements.",
                standard_language="During the Term and for twelve (12) months thereafter, neither party shall directly solicit for employment any personnel of the other party directly assigned to this engagement, excluding general public job postings.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Delete non-solicitation entirely on mutual request.",
                        max_limit="Mutual deletion",
                    ),
                ],
                walk_away_red_lines=[
                    "One-way restriction binding only Customer",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="bcdr",
                title="Business Continuity & Disaster Recovery",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Maintained and annually tested BCDR plan with clear recovery targets favors {company}.",
                preferred_position="Provider maintains and tests an enterprise BCDR plan at least annually with defined recovery objectives and prompt disaster notification.",
                standard_language="Provider maintains and tests at least annually a documented Business Continuity and Disaster Recovery plan designed to restore critical production services within twenty-four (24) hours without material degradation during the Term.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Accept summary BCDR test attestation annually under NDA.",
                        max_limit="Annual BCDR test summary",
                    ),
                ],
                walk_away_red_lines=[
                    "Right to discontinue disaster-recovery backups mid-term",
                ],
                metadata=_baseline_meta(),
            ),
            PlaybookRule(
                clause_id="beta_and_precedence",
                title="Beta / Evaluation Services & Order of Precedence",
                our_role=role,
                lock_state="approved",
                favorable_direction=f"Requiring Customer opt-in for Beta features and giving DPA/MSA priority over conflicting clickwrap or online URL terms favor {company}.",
                preferred_position=f"Beta features are optional only; Order Form > DPA > MSA > online policies (and online URL terms cannot reduce {company}'s negotiated rights).",
                standard_language=f"Beta features require {company}'s explicit opt-in. In any conflict, the DPA controls for data privacy, followed by this Agreement and the Order Form; Provider's unilateral online policies shall not materially diminish {company}'s negotiated protections.",
                acceptable_range=[
                    FallbackBand(
                        condition="any",
                        position="Standard Order Form -> DPA -> MSA precedence.",
                        max_limit="No unilateral online URL downgrades",
                    ),
                ],
                walk_away_red_lines=[
                    "Allowing Provider to unilaterally override negotiated MSA terms via online URL updates",
                ],
                metadata=_baseline_meta(),
            ),
        ]

    return Playbook(
        name=pb_name,
        our_role=role,
        updated_at=_utc_now(),
        rules=rules,
    )


def apply_profile_to_playbook(
    existing: Playbook | None,
    profile: CompanyProfile,
    *,
    mode: Literal["merge", "replace"] = "merge",
) -> tuple[Playbook, dict[str, int]]:
    """Apply CompanyProfile to a Playbook (merge keeps custom/locked rules; replace resets)."""
    baseline = build_cold_start_playbook(profile)
    if existing is None or not existing.rules or mode == "replace":
        return baseline, {
            "added": len(baseline.rules),
            "refreshed": 0,
            "preserved": 0,
            "total": len(baseline.rules),
        }

    updated = existing.model_copy(deep=True)
    updated.our_role = profile.our_role
    if profile.company_legal_name.strip() and updated.name in {
        "",
        "Rulebook Living Playbook",
        "Rulebook SaaS Living Playbook",
    }:
        updated.name = f"{profile.company_legal_name.strip()} Living Playbook"
    updated.updated_at = _utc_now()

    by_id = {r.clause_id: idx for idx, r in enumerate(updated.rules)}
    added = 0
    refreshed = 0
    preserved = 0

    for base_rule in baseline.rules:
        idx = by_id.get(base_rule.clause_id)
        if idx is None:
            updated.rules.append(base_rule)
            by_id[base_rule.clause_id] = len(updated.rules) - 1
            added += 1
            continue

        cur = updated.rules[idx]
        if cur.lock_state == "locked":
            preserved += 1
            continue

        if cur.metadata.get("source") == "cold_start_baseline":
            # Refresh parameterized baseline wording while preserving precedents, exemplars, and house template language.
            keep_lang = (
                cur.standard_language
                if cur.metadata.get("standard_language_source")
                not in (None, "", "cold_start_baseline")
                and cur.standard_language.strip()
                else base_rule.standard_language
            )
            keep_lang_src = (
                cur.metadata.get("standard_language_source")
                if keep_lang != base_rule.standard_language
                else "cold_start_baseline"
            )
            new_rule = base_rule.model_copy(
                update={
                    "lock_state": cur.lock_state,
                    "standard_language": keep_lang,
                    "surgical_exemplars": cur.surgical_exemplars,
                    "precedents": cur.precedents,
                    "metadata": {
                        **cur.metadata,
                        **base_rule.metadata,
                        "standard_language_source": keep_lang_src,
                    },
                }
            )
            updated.rules[idx] = new_rule
            refreshed += 1
        else:
            preserved += 1

    # Count any non-baseline custom rules in existing playbook
    baseline_ids = {r.clause_id for r in baseline.rules}
    preserved += sum(1 for r in updated.rules if r.clause_id not in baseline_ids)

    return updated, {
        "added": added,
        "refreshed": refreshed,
        "preserved": preserved,
        "total": len(updated.rules),
    }
