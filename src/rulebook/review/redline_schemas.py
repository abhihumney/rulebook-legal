"""Typed LLM response schemas for the redline agent gates."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from rulebook.models import (
    ClauseDisposition,
)


class _BatchClauseEval(BaseModel):
    paragraph_index: int
    disposition: ClauseDisposition
    target_span: str = ""
    replacement_span: str = ""
    risk_level: Literal["low", "medium", "high", "critical"] = "medium"
    internal_why: str = ""
    internal_precedent: str = ""
    internal_bullets: list[str] = Field(default_factory=list)
    external_rationale: str = ""
    precedent_refs: list[str] = Field(default_factory=list)
    rationale: str = ""


class _BatchEvalResponse(BaseModel):
    evaluations: list[_BatchClauseEval] = Field(default_factory=list)


class _TightenDiffResponse(BaseModel):
    target_span: str
    replacement_span: str


class _TriageAssignment(BaseModel):
    paragraph_index: int
    clause_id: str
    secondary_clause_id: str = ""
    override_existing: bool = False
    reason: str = ""


class _TriageBatchResponse(BaseModel):
    assignments: list[_TriageAssignment] = Field(default_factory=list)


class _ReadabilityRevision(BaseModel):
    edit_index: int | None = None
    paragraph_index: int = -1
    target_span: str
    replacement_span: str
    external_comment: str = ""
    fix_reason: str = ""


class _ReadabilityQAResponse(BaseModel):
    revisions: list[_ReadabilityRevision] = Field(default_factory=list)


class _CrossSectionNewEdit(BaseModel):
    paragraph_index: int
    clause_id: str = "general"
    target_span: str
    replacement_span: str
    risk_level: Literal["low", "medium", "high", "critical"] = "high"
    external_comment: str = ""
    fix_reason: str = ""


class _CrossSectionAuditResponse(BaseModel):
    revisions: list[_ReadabilityRevision] = Field(default_factory=list)
    new_edits: list[_CrossSectionNewEdit] = Field(default_factory=list)


class _ReconcileEditResponse(BaseModel):
    target_span: str
    replacement_span: str
    external_rationale: str = ""
