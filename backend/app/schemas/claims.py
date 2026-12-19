"""Pydantic v2 contracts. Invariant 1: No Citation, No Claim."""
from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel, Field, field_validator, model_validator
from ..core.enums import ClaimStatus, ClaimTag


class Citation(BaseModel):
    source_file: str = Field(min_length=1)
    page_number: Optional[int] = Field(default=None, ge=1)
    section_id: Optional[str] = None
    raw_excerpt: str = Field(min_length=1)
    unit: Optional[str] = None
    period: Optional[str] = None
    confidence_score: float = Field(ge=0.0, le=1.0)
    validation_status: str = "UNVALIDATED"

    @field_validator("source_file", "raw_excerpt")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v

    @model_validator(mode="after")
    def _needs_locator(self) -> "Citation":
        if self.page_number is None and not (self.section_id and self.section_id.strip()):
            raise ValueError("citation requires page_number or section_id")
        return self


class CalcLineage(BaseModel):
    formula: str = Field(min_length=1)
    inputs: dict[str, float]
    unit: Optional[str] = None
    period: Optional[str] = None
    unrounded_value: Optional[float] = None
    flags: list[str] = Field(default_factory=list)


class ClaimCreate(BaseModel):
    owner_agent: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    claim_type: ClaimTag = ClaimTag.EXTRACTED
    value: Optional[Any] = None
    unit: Optional[str] = None
    period: Optional[str] = None
    citations: list[Citation] = Field(min_length=1)
    calc_lineage: Optional[CalcLineage] = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _calculated_needs_lineage(self) -> "ClaimCreate":
        if self.claim_type == ClaimTag.CALCULATED and self.calc_lineage is None:
            raise ValueError("CALCULATED claims require calc_lineage (Zero-LLM-Arithmetic)")
        return self


class ClaimOut(BaseModel):
    id: str
    case_id: str
    owner_agent: str
    statement: str
    claim_type: ClaimTag
    status: ClaimStatus
    retry_count: int
    failure_reason: Optional[str] = None
    citations: list[Citation]
    confidence: float
    value: Optional[Any] = None
    unit: Optional[str] = None
    period: Optional[str] = None
    calc_lineage: Optional[CalcLineage] = None
    scope: Optional[str] = None
    provenance_label: Optional[str] = None
    metric_key: Optional[str] = None
    created_at: Optional[str] = None


class AuditVerdict(BaseModel):
    auditor_id: str = Field(min_length=1)
    verdict: ClaimStatus
    reason: Optional[str] = None

    @model_validator(mode="after")
    def _legal(self) -> "AuditVerdict":
        if self.verdict not in (ClaimStatus.VERIFIED, ClaimStatus.FAILED, ClaimStatus.ESCALATED):
            raise ValueError("verdict must be VERIFIED, FAILED or ESCALATED")
        if self.verdict != ClaimStatus.VERIFIED and not self.reason:
            raise ValueError("non-VERIFIED verdict requires a reason")
        return self


class CaseCreate(BaseModel):
    name: str = Field(min_length=1)
    issuer: str = Field(min_length=1)


class DocumentMetadataOut(BaseModel):
    doc_id: str
    filename: str
    document_type: str
    version_date: Optional[str] = None
    source_owner: Optional[str] = None
    confidentiality_level: str
    sha256: str
    ingestion_ts: Optional[str] = None
    retrieval_ts: Optional[str] = None
    tier: int
    tier_label: str
    pages: Optional[int] = None
    ocr_pages: list[int] = Field(default_factory=list)
    is_stale: bool = False
    is_synthetic: bool = False
    is_reference_only: bool = False
    non_reliance_caveat: Optional[str] = None


class FactProvenanceOut(BaseModel):
    id: str
    doc_id: Optional[str] = None
    field_name: str
    field: str
    value: Any
    unit: Optional[str] = None
    period: Optional[str] = None
    source_file: str
    page_or_section: str
    page_number: Optional[int] = None
    section_id: Optional[str] = None
    raw_excerpt: str
    bbox: Optional[list[float]] = None
    confidence: float
    validation_status: str
    criticality: str
    tier: Optional[int] = None
