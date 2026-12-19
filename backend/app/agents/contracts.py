"""Shared Pydantic contracts and DB helpers for the 10-agent pipeline."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import config
from ..core.enums import ClaimTag
from ..db.models import ClaimRecord, DocumentArtifact, ExceptionItem, FactRecord
from ..engines.calc_financials import PeriodFinancials
from ..engines.calc_valuation import PeerMultiple
from ..engines.policy_engine import PolicyEvalRequest
from ..ingestion.pdf_parser import PageText, load_pages
from ..schemas.claims import CalcLineage, Citation, ClaimCreate
from ..services import claim_service


class NewsItemInput(BaseModel):
    headline: str
    source: str
    source_tier: Literal["REGULATOR_EXCHANGE", "FINANCIAL_PRESS", "AGGREGATOR", "UNNAMED"] = "FINANCIAL_PRESS"
    published_at: Optional[str] = None
    is_paid_placement: bool = False
    summary: str = ""


class SentimentSignalInput(BaseModel):
    channel: Literal["INSTITUTIONAL_GMP", "CONSUMER_PRODUCT"]
    text: str
    score: float = Field(ge=-1.0, le=1.0)  # -1 bearish/negative .. +1 bullish/positive
    volume: int = Field(default=1, ge=1)
    retrieved_hours_ago: float = 1.0


class ForensicRelationshipData(BaseModel):
    issuer: str = "Tonbo Imaging India Limited"
    promoters: list[str] = Field(default_factory=lambda: ["Arvind Lakshmikumar", "Ankit Kumar"])
    directors: list[dict[str, str]] = Field(default_factory=lambda: [
        {"name": "Arvind Lakshmikumar", "din": "02819011", "role": "Managing Director"},
        {"name": "Ankit Kumar", "din": "05190234", "role": "Whole-time Director"},
        {"name": "R. Subramanian", "din": "07112004", "role": "Independent Director"},
    ])
    auditors: list[dict[str, Any]] = Field(default_factory=lambda: [
        {"name": "B S R & Co. LLP", "status": "CURRENT", "resigned_pre_ipo": False},
    ])
    lenders: list[dict[str, Any]] = Field(default_factory=lambda: [
        {"name": "HDFC Bank Limited", "promoter_linked": False, "repayment_from_ipo_mn": 650.0},
    ])
    customers: list[dict[str, Any]] = Field(default_factory=lambda: [
        {"name": "Ministry of Defence / BEL", "share_pct": 42.0, "shared_directors": [], "address": "Bengaluru"},
    ])
    suppliers: list[dict[str, Any]] = Field(default_factory=lambda: [
        {"name": "Optics Precision Pvt Ltd", "shared_directors": [], "address": "Hyderabad"},
    ])
    litigants: list[dict[str, Any]] = Field(default_factory=lambda: [
        {"name": "Customs Authority", "claim_mn": 18.5, "nature": "Tax/Duty Dispute"},
    ])
    rpt_growth_pct: Optional[float] = None
    revenue_growth_pct: Optional[float] = None
    kmp_exits_pre_ipo: list[str] = Field(default_factory=list)
    pre_ipo_shareholder_clusters: list[dict[str, Any]] = Field(default_factory=list)


class PipelineRunConfig(BaseModel):
    llm_provider: Literal["deterministic", "openai", "gemini", "groq", "anthropic"] = "deterministic"
    issue_mode: Literal["MAINBOARD", "SME"] = "MAINBOARD"
    is_tech_led: bool = False
    # Optional overrides/rich inputs; left None in clean cases unless explicitly provided or extracted.
    periods: Optional[list[PeriodFinancials]] = None
    peers: Optional[list[PeerMultiple]] = None
    pre_issue_shares_mn: Optional[float] = None
    pre_issue_net_worth_mn: Optional[float] = None
    total_debt_mn: Optional[float] = None
    cash_mn: Optional[float] = None
    policy_overrides: Optional[PolicyEvalRequest] = None
    news_items: Optional[list[NewsItemInput]] = None
    sentiment_signals: Optional[list[SentimentSignalInput]] = None
    forensic_data: Optional[ForensicRelationshipData] = None
    # Deterministic testing hooks for Gate 3 audit/repair/escalation
    seed_repairable_error: bool = False
    seed_unrepairable_error: bool = False


PROVENANCE_LABEL_BY_TAG: dict[ClaimTag, Literal["[Verified Fact]", "[System Calculation]", "[AI Narrative]"]] = {
    ClaimTag.EXTRACTED: "[Verified Fact]",
    ClaimTag.CALCULATED: "[System Calculation]",
    ClaimTag.AI_SYNTHESIS: "[AI Narrative]",
}


class DraftClaimSpec(BaseModel):
    owner_agent: str
    statement: str
    claim_type: ClaimTag = ClaimTag.EXTRACTED
    value: Optional[Any] = None
    unit: Optional[str] = None
    period: Optional[str] = None
    citations: list[Citation] = Field(min_length=1)
    calc_lineage: Optional[CalcLineage] = None
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    scope: Literal["CITED_FACT", "CALCULATED_FACT", "CONTEXTUAL_ONLY", "LABELED_HYPOTHESIS"] = "CITED_FACT"
    provenance_label: Optional[Literal["[Verified Fact]", "[System Calculation]", "[AI Narrative]"]] = None
    metric_key: Optional[str] = None
    audit_metadata: dict[str, Any] = Field(default_factory=dict)


def load_case_pages(db: Session, case_id: str) -> dict[str, list[PageText]]:
    """Load parsed PageText list keyed by filename for all documents in a case."""
    docs = list(db.scalars(select(DocumentArtifact).where(DocumentArtifact.case_id == case_id)))
    out: dict[str, list[PageText]] = {}
    for doc in docs:
        meta = json.loads(doc.meta_json or "{}")
        parsed_name = meta.get("parsed")
        if parsed_name:
            p = config.DATA_DIR / "parsed" / parsed_name
            if p.exists():
                out[doc.filename] = load_pages(p)
                continue
        stored = meta.get("stored_path")
        if stored and Path(stored).exists() and str(stored).lower().endswith(".json"):
            txt = Path(stored).read_text(encoding="utf-8", errors="replace")
            out[doc.filename] = [PageText(1, txt, len(txt), "plain")]
    return out


def persist_draft_claim(db: Session, case_id: str, spec: DraftClaimSpec) -> ClaimRecord:
    """Validate via ClaimCreate (Invariant 1 & 2) and store ClaimRecord + scope metadata."""
    cc = ClaimCreate(
        owner_agent=spec.owner_agent,
        statement=spec.statement,
        claim_type=spec.claim_type,
        value=spec.value,
        unit=spec.unit,
        period=spec.period,
        citations=spec.citations,
        calc_lineage=spec.calc_lineage,
        confidence=spec.confidence,
    )
    rec = claim_service.create_claim(db, case_id, cc)
    prov_label = spec.provenance_label or PROVENANCE_LABEL_BY_TAG[spec.claim_type]
    rec.audit_notes = json.dumps({
        "scope": spec.scope,
        "provenance_label": prov_label,
        "metric_key": spec.metric_key,
        **spec.audit_metadata,
    })
    db.flush()
    return rec


def add_exception_once(
    db: Session,
    *,
    case_id: str,
    category: str,
    severity: str,
    description: str,
    dedupe_key: str,
    details: Optional[dict[str, Any]] = None,
) -> Optional[ExceptionItem]:
    existing = {
        json.loads(e.details_json or "{}").get("dedupe_key")
        for e in db.scalars(
            select(ExceptionItem).where(
                ExceptionItem.case_id == case_id,
                ExceptionItem.category == category,
                ExceptionItem.status == "OPEN",
            )
        )
    }
    if dedupe_key in existing:
        return None
    exc = ExceptionItem(
        case_id=case_id,
        category=category,
        severity=severity,
        description=description,
        details_json=json.dumps({"dedupe_key": dedupe_key, **(details or {})}),
    )
    db.add(exc)
    db.flush()
    return exc
