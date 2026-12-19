"""Core Pydantic v2 data models across the Rulebook pipeline."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

from rulebook import __version__

# ---------------------------------------------------------------------------
# OOXML / Document Models
# ---------------------------------------------------------------------------


class TrackedChange(BaseModel):
    """A single native OOXML tracked insertion or deletion."""

    id: str
    change_type: Literal["ins", "del"]
    author: str = ""
    date: str = ""
    text: str = ""
    paragraph_index: int


class CommentNode(BaseModel):
    """An OOXML comment anchored to one or more paragraphs."""

    id: str
    author: str = ""
    date: str = ""
    text: str = ""
    paragraph_index: int | None = None
    is_internal: bool = False
    parent_comment_id: str | None = None
    resolved: bool = False


class ParagraphNode(BaseModel):
    """A parsed paragraph from a .docx or .pdf document."""

    index: int
    path: str
    section_number: str = ""
    heading: str = ""
    parent_heading: str = ""
    text_accepted: str = ""
    text_original: str = ""
    text_hash: str = ""
    is_table_cell: bool = False
    table_index: int | None = None
    table_row: int | None = None
    table_col: int | None = None
    style_name: str = ""
    has_numbering: bool = False
    tracked_changes: list[TrackedChange] = Field(default_factory=list)
    comments: list[CommentNode] = Field(default_factory=list)


class DocumentTree(BaseModel):
    """Structured representation of a parsed .docx or .pdf agreement."""

    source_path: str
    paragraphs: list[ParagraphNode] = Field(default_factory=list)
    tables_count: int = 0
    has_numbering: bool = False
    all_authors: list[str] = Field(default_factory=list)
    tracked_changes: list[TrackedChange] = Field(default_factory=list)
    comments: list[CommentNode] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Corpus & Negotiation Trajectory Models
# ---------------------------------------------------------------------------


class DealFileRole(str, Enum):
    """Role of a file within a negotiation deal folder."""

    INITIAL_V0 = "initial_v0"
    INTERNAL_REVIEW = "internal_review"
    OUR_REDLINE = "our_redline"
    COUNTERPARTY_REDLINE = "counterparty_redline"
    CLEAN_FINAL = "clean_final"
    EXECUTED_PDF = "executed_pdf"
    ADDENDUM = "addendum"
    UNKNOWN = "unknown"


class DealFile(BaseModel):
    """Metadata and OOXML summary for one agreement file in a deal folder."""

    path: str
    filename: str
    ext: str
    role: DealFileRole = DealFileRole.UNKNOWN
    parsed_date: str | None = None
    paper_type: Literal["customer_paper", "our_paper", "template", "unknown"] = "unknown"
    tracked_change_count: int = 0
    comment_count: int = 0
    authors: list[str] = Field(default_factory=list)
    source_url: str = ""
    drive_file_id: str = ""


class DealTriplet(BaseModel):
    """A deal's negotiation files grouped into initial, rounds, and final."""

    deal_name: str
    paper_type: Literal["customer_paper", "our_paper", "template", "unknown"] = "unknown"
    initial_file: DealFile | None = None
    negotiation_rounds: list[DealFile] = Field(default_factory=list)
    final_file: DealFile | None = None
    addenda: list[DealFile] = Field(default_factory=list)
    all_authors: list[str] = Field(default_factory=list)


class TrajectoryDelta(BaseModel):
    """An extracted clause-level negotiation delta across initial -> redline -> final."""

    deal_name: str
    section: str = ""
    clause_topic: str = "general"
    before_text: str
    after_text: str
    final_text: str = ""
    diff_ratio: float = 0.0
    delta_type: Literal["pushback", "concession", "silent_accept", "comment"] = "pushback"
    author: str = ""
    comment_text: str = ""
    deal_date: str = ""


# ---------------------------------------------------------------------------
# Company Onboarding & Cold-Start Profile Models
# ---------------------------------------------------------------------------


class CompanyProfile(BaseModel):
    """Factual commercial & legal defaults for 5-minute company onboarding."""

    company_legal_name: str = ""
    our_role: Literal["vendor", "customer"] = "vendor"
    legal_notice_email: str = ""
    preferred_governing_law: str = "Delaware"
    acceptable_venues: list[str] = Field(default_factory=lambda: ["California", "New York"])
    exclude_un_cisg: bool = True
    liability_cap: str = "1x 12-month fees"
    super_cap: str = "2x 12-month fees (max $1M) for security/indemnity"
    insurance_cgl_limit: str = "$1M per occurrence / $2M aggregate"
    insurance_cyber_eo_limit: str = "$5M Cyber & Tech E&O"
    payment_terms_preferred: str = "Net 30"
    payment_terms_fallback: str = "Net 60"
    billing_cadence: str = "Annual in advance"
    security_certifications: list[str] = Field(default_factory=lambda: ["SOC 2 Type II"])
    no_llm_training_on_customer_data: bool = True
    retain_anonymized_telemetry: bool = True
    sla_uptime: str = "99.9%"
    support_response_standard: str = "4 business hours"
    support_response_paid: str = "1 hour (Paid Platinum)"
    sla_credit_cap: str = "10%–25% of monthly subscription fees"
    onboarding_completed: bool = False
    onboarding_tier: Literal[
        "none", "profile_only", "single_doc", "recommended_deals", "corpus"
    ] = "none"
    uploaded_docs_count: int = 0
    updated_at: str = ""


class OnboardingDocument(BaseModel):
    """Metadata for a template or historical agreement uploaded during onboarding."""

    doc_id: str
    filename: str
    doc_kind: Literal["template", "deal"] = "deal"
    local_path: str = ""
    deal_name: str = ""
    parsed_date: str = ""
    clause_count: int = 0
    tracked_changes: int = 0
    comment_count: int = 0
    created_at: str = ""


# ---------------------------------------------------------------------------
# Living Playbook Models
# ---------------------------------------------------------------------------


class FallbackBand(BaseModel):
    """A conditional fallback position within acceptable commercial range."""

    condition: str = "any"
    position: str
    max_limit: str = ""


class SurgicalExemplar(BaseModel):
    """A proven minimal-edit span pair mined from real negotiations or lawyer edits."""

    before_span: str
    after_span: str
    diff_words: int = 0
    source_deal: str = ""
    notes: str = ""


class PrecedentRef(BaseModel):
    """Citation pointing back to an actual negotiated or executed deal clause."""

    deal_id: str
    section: str = ""
    clause_heading: str = ""
    date: str = ""
    source_file: str = ""
    deal_tier: str = "standard"
    outcome: Literal[
        "held_preferred", "accepted_fallback", "conceded", "silent_accept", "comment_note"
    ] = "held_preferred"
    summary: str = ""
    quote: str = ""


class PlaybookRule(BaseModel):
    """A single clause rule inside the Git-versioned Living Playbook."""

    clause_id: str
    title: str
    our_role: Literal["vendor", "customer"] = "vendor"
    lock_state: Literal["draft", "approved", "locked"] = "approved"
    favorable_direction: str = ""
    preferred_position: str
    standard_language: str = ""
    acceptable_range: list[FallbackBand] = Field(default_factory=list)
    walk_away_red_lines: list[str] = Field(default_factory=list)
    surgical_exemplars: list[SurgicalExemplar] = Field(default_factory=list)
    precedents: list[PrecedentRef] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TemplateClause(BaseModel):
    """A substantive clause extracted from an onboarded company template."""

    clause_id: str
    section: str = ""
    heading: str = ""
    text: str
    text_hash: str = ""


class TemplateProfile(BaseModel):
    """Fingerprint and baseline clause library for an onboarded company template."""

    template_id: str
    name: str
    agreement_type: str = "B2B SaaS Agreement"
    our_role: Literal["vendor", "customer"] = "vendor"
    source_path: str = ""
    created_at: str = ""
    paragraph_count: int = 0
    shingles: list[str] = Field(default_factory=list)
    clauses: list[TemplateClause] = Field(default_factory=list)


class Playbook(BaseModel):
    """The complete Living Playbook YAML schema."""

    # Stamp newly created playbooks with the creating release (WC-02); the
    # loaded YAML value is preserved on save, so existing files are untouched.
    version: str = __version__
    name: str = "Rulebook Living Playbook"
    our_role: Literal["vendor", "customer"] = "vendor"
    updated_at: str = ""
    rules: list[PlaybookRule] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Contract Dependency Graph Models
# ---------------------------------------------------------------------------


class PartyRoleMap(BaseModel):
    """Mapping between agreement party labels and our side vs counterparty."""

    us_labels: list[str] = Field(default_factory=list)
    counterparty_labels: list[str] = Field(default_factory=list)
    agreement_type: str = "B2B SaaS Agreement"
    our_role: Literal["vendor", "customer"] = "vendor"


class DefinedTerm(BaseModel):
    """A capitalized defined term extracted from the contract."""

    term: str
    definition: str
    section: str = ""
    paragraph_index: int


class CrossReferenceEdge(BaseModel):
    """A dependency or override edge between sections/paragraphs."""

    source_paragraph: int
    source_section: str = ""
    target_section: str = ""
    target_paragraph: int | None = None
    relation_type: Literal["explicit_ref", "override", "semantic_risk_link"] = "explicit_ref"
    excerpt: str = ""


class ContractGraph(BaseModel):
    """Document-level dependency graph for cross-clause reasoning."""

    party_map: PartyRoleMap = Field(default_factory=PartyRoleMap)
    defined_terms: list[DefinedTerm] = Field(default_factory=list)
    cross_references: list[CrossReferenceEdge] = Field(default_factory=list)
    section_map: dict[str, list[int]] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Review & Run Manifest Models
# ---------------------------------------------------------------------------


class ClauseDisposition(str, Enum):
    """Four-gate classification of a clause's commercial risk."""

    FAVORABLE_TO_US = "FAVORABLE_TO_US"
    WITHIN_ACCEPTABLE_RANGE = "WITHIN_ACCEPTABLE_RANGE"
    PUSHBACK_REQUIRED = "PUSHBACK_REQUIRED"
    MISSING_REQUIRED_CLAUSE = "MISSING_REQUIRED_CLAUSE"
    WALK_AWAY_ESCALATION = "WALK_AWAY_ESCALATION"


class SurgicalEdit(BaseModel):
    """A single surgical redline edit and two-layer comment bundle."""

    paragraph_index: int
    paragraph_hash: str = ""
    section: str = ""
    clause_id: str
    disposition: ClauseDisposition
    target_span: str = ""
    replacement_span: str = ""
    diff_ratio: float = 0.0
    is_table_cell: bool = False
    table_group: str = ""
    internal_comment: str = ""
    external_comment: str = ""
    precedent_refs: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high", "critical"] = "medium"
    rationale: str = ""


class ReviewRevisionRecord(BaseModel):
    """Links emitted OOXML revision/comment IDs back to a SurgicalEdit."""

    revision_ids: list[str] = Field(default_factory=list)
    comment_ids: list[str] = Field(default_factory=list)
    edit: SurgicalEdit


class UntouchedClauseNote(BaseModel):
    """Record of a clause intentionally left untouched (favorable or acceptable)."""

    paragraph_index: int
    section: str = ""
    clause_id: str
    disposition: ClauseDisposition
    reason: str = ""


class LLMUsage(BaseModel):
    """Aggregated token usage and estimated USD cost for a review run."""

    provider: str = ""
    model: str = ""
    triage_model: str = ""
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0
    estimated_cost_usd: float = 0.0
    cost_source: Literal["provider_reported", "estimated_table", "unknown"] = "unknown"


class FailedBatchNote(BaseModel):
    """Record of a playbook batch that failed or was aborted during review."""

    clause_id: str
    clause_count: int = 0
    error_code: str = ""
    error_message: str = ""


class InvariantViolationNote(BaseModel):
    """A remaining post-redline invariant violation the lawyer must resolve.

    Populated from the deterministic checks in
    ``review/redline_agent._verify_numeric_and_logical_invariants`` after
    cross-section resolution: inverted liability caps, assignment/M&A
    self-contradictions, suspension-day mismatches, and split-boundary
    orphans. Surfaced in the API and web UI as a hard gate (WC-50); the
    same text is also appended to the affected edits' Word comments.
    """

    kind: str
    paragraph_indices: list[int] = Field(default_factory=list)
    detail: str = ""


class DroppedEditNote(BaseModel):
    """An edit withheld from the output document, with the reason and wording.

    Populated under ``RULEBOOK_INVARIANT_POLICY=block`` (WC-52) when an
    edit participates in a deterministic invariant violation, and by the
    large-document edit budget when a markup exceeds the per-10k-words
    cap. The proposed spans and rationale are retained so a lawyer can
    review what was almost sent instead of seeing a silent omission.
    """

    paragraph_index: int
    clause_id: str = ""
    section: str = ""
    kind: str = ""
    detail: str = ""
    target_span: str = ""
    replacement_span: str = ""
    rationale: str = ""


class ReviewManifest(BaseModel):
    """Full audit manifest connecting AI_v1.docx revisions to rules and precedents."""

    run_id: str
    created_at: str
    source_docx: str
    output_docx: str
    playbook_version: str
    deal_value: float | None = None
    our_role: Literal["vendor", "customer"] = "vendor"
    paper_type: Literal["customer_paper", "our_paper"] = "customer_paper"
    matched_template: str = ""
    template_similarity: float = 0.0
    triage_matched_count: int = 0
    review_status: Literal["completed", "incomplete"] = "completed"
    total_batches: int = 0
    completed_batches: int = 0
    failed_batches: list[FailedBatchNote] = Field(default_factory=list)
    invariant_violations: list[InvariantViolationNote] = Field(default_factory=list)
    dropped_edits: list[DroppedEditNote] = Field(default_factory=list)
    usage: LLMUsage = Field(default_factory=LLMUsage)
    records: list[ReviewRevisionRecord] = Field(default_factory=list)
    untouched_favorable: list[UntouchedClauseNote] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Feedback & Playbook PR Models
# ---------------------------------------------------------------------------


class FeedbackClassification(str, Enum):
    """Outcome of comparing AI_v1.docx against Lawyer_v2.docx."""

    ACCEPTED_AS_IS = "ACCEPTED_AS_IS"
    ACCEPTED_MODIFIED = "ACCEPTED_MODIFIED"
    REJECTED = "REJECTED"
    LAWYER_ADDED_MISSED = "LAWYER_ADDED_MISSED"


class FeedbackItem(BaseModel):
    """Per-clause feedback signal extracted after lawyer review."""

    rule_id: str
    paragraph_index: int
    classification: FeedbackClassification
    ai_target_span: str = ""
    ai_replacement_span: str = ""
    lawyer_final_text: str = ""
    deal_name: str = ""
    deal_value: float | None = None


class PlaybookPR(BaseModel):
    """Human-approved proposal to update the Living Playbook (anti-poisoning)."""

    pr_id: str
    created_at: str
    status: Literal["pending", "auto_accepted", "approved", "dismissed"] = "pending"
    rule_id: str
    theme: str = ""
    change_type: Literal[
        "add_acceptable_fallback",
        "add_surgical_exemplar",
        "update_preferred",
        "add_new_rule",
        "tighten_red_line",
    ]
    summary: str
    proposed_patch: dict[str, Any] = Field(default_factory=dict)
    supporting_deals: list[str] = Field(default_factory=list)
    evidence_count: int = 1
    dismiss_reason: str = ""
    auto_accepted: bool = False
    applied_at: str = ""
    revert_meta: dict[str, Any] = Field(default_factory=dict)
