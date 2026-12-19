from __future__ import annotations
import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.enums import ExceptionCategory, PolicyResult, Severity, SourceTier
from ..db.models import CaseFile, DocumentArtifact, ExceptionItem, Override
from ..engines.calc_financials import FinancialAnalysisReport, PeriodFinancials, analyze_financials
from ..engines.calc_valuation import ValuationInputs, ValuationReport, analyze_valuation
from ..engines.policy_engine import (
    RULE_IDS,
    PolicyEvalReport,
    PolicyEvalRequest,
    ThresholdSource,
    evaluate_policy,
)
from ..services.audit_log import record_event
from .routes import get_db

router = APIRouter()


def _case_or_404(db: Session, case_id: str) -> CaseFile:
    case = db.get(CaseFile, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    return case


class FinancialAnalyzeRequest(BaseModel):
    periods: list[PeriodFinancials] = Field(min_length=1)


class OverrideCreate(BaseModel):
    target_type: str = Field(min_length=1)
    target_id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    reviewer: str = Field(min_length=1)
    rationale: str = Field(min_length=1)

    @field_validator("target_type", "target_id", "field", "reviewer", "rationale")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v


@router.post("/api/cases/{case_id}/financials/analyze", response_model=FinancialAnalysisReport)
def analyze_case_financials(case_id: str, body: FinancialAnalyzeRequest, db: Session = Depends(get_db)):
    _case_or_404(db, case_id)
    report = analyze_financials(body.periods)
    record_event(
        db,
        actor="financial_engine",
        event_type="FINANCIAL_ANALYSIS_RUN",
        case_id=case_id,
        entity_type="case",
        entity_id=case_id,
        payload={"periods": [p.period for p in body.periods], "flags": report.all_flags},
    )
    return report


@router.post("/api/cases/{case_id}/valuation/analyze", response_model=ValuationReport)
def analyze_case_valuation(case_id: str, body: ValuationInputs, db: Session = Depends(get_db)):
    _case_or_404(db, case_id)
    report = analyze_valuation(body)
    record_event(
        db,
        actor="valuation_engine",
        event_type="VALUATION_ANALYSIS_RUN",
        case_id=case_id,
        entity_type="case",
        entity_id=case_id,
        payload={
            "price_floor": body.price_floor,
            "price_cap": body.price_cap,
            "flags": report.all_flags,
        },
    )
    return report


def _enrich_policy_request_from_db(db: Session, case_id: str, body: PolicyEvalRequest) -> PolicyEvalRequest:
    """Attach OCR provenance from ingested Investment Policy artifacts and human Override confirmations."""
    req = body.model_copy(deep=True)

    policy_docs = list(
        db.scalars(
            select(DocumentArtifact).where(
                DocumentArtifact.case_id == case_id,
                DocumentArtifact.source_tier == SourceTier.INVESTMENT_POLICY.value,
            )
        )
    )
    ocr_doc_ids: set[str] = set()
    ocr_tokens: list[str] = []
    for doc in policy_docs:
        meta = json.loads(doc.meta_json or "{}")
        if meta.get("ocr_pages"):
            ocr_doc_ids.add(doc.id)

    open_excs = list(
        db.scalars(
            select(ExceptionItem).where(
                ExceptionItem.case_id == case_id,
                ExceptionItem.status == "OPEN",
            )
        )
    )
    conflict_fields = set(req.unresolved_conflict_fields)
    for exc in open_excs:
        details = json.loads(exc.details_json or "{}")
        if exc.category == ExceptionCategory.LOW_CONFIDENCE_OCR.value and details.get("doc_id") in ocr_doc_ids:
            ocr_tokens.extend(details.get("tokens") or [])
        elif exc.category == ExceptionCategory.SOURCE_CONFLICT.value and details.get("field"):
            conflict_fields.add(details["field"])
        elif (
            exc.category == ExceptionCategory.POLICY_BREACH.value
            and details.get("conflict_group") == "GROUP_3_LEGAL_VS_NO_DEVIATION"
            and details.get("field")
        ):
            conflict_fields.add(details["field"])
    req.unresolved_conflict_fields = sorted(conflict_fields)

    overrides = list(
        db.scalars(
            select(Override).where(
                Override.case_id == case_id,
                Override.target_type == "policy_threshold",
            ).order_by(Override.timestamp)
        )
    )
    confirmed_by_field = {o.field: o for o in overrides}
    global_override = confirmed_by_field.get("ALL")

    if ocr_doc_ids:
        for rule_id in RULE_IDS:
            existing_src = req.threshold_sources.get(rule_id) or req.threshold_sources.get("ALL")
            src = existing_src.model_copy(deep=True) if existing_src else ThresholdSource()
            src.is_ocr_sourced = True
            if ocr_tokens and not src.suspicious_tokens:
                src.suspicious_tokens = sorted(set(ocr_tokens))
            ovr = confirmed_by_field.get(rule_id) or global_override
            if ovr is not None:
                src.human_confirmed = True
                src.confirmed_by = ovr.reviewer
                src.confirmation_rationale = ovr.rationale
            req.threshold_sources[rule_id] = src
    elif confirmed_by_field:
        for rule_id in RULE_IDS:
            ovr = confirmed_by_field.get(rule_id) or global_override
            if ovr is not None:
                src = (req.threshold_sources.get(rule_id) or ThresholdSource()).model_copy(deep=True)
                src.human_confirmed = True
                src.confirmed_by = ovr.reviewer
                src.confirmation_rationale = ovr.rationale
                req.threshold_sources[rule_id] = src

    return req


@router.post("/api/cases/{case_id}/policy", response_model=PolicyEvalReport)
def evaluate_case_policy(case_id: str, body: PolicyEvalRequest, db: Session = Depends(get_db)):
    _case_or_404(db, case_id)
    enriched = _enrich_policy_request_from_db(db, case_id, body)
    report = evaluate_policy(enriched)

    existing_breaches = {
        json.loads(e.details_json or "{}").get("rule_id")
        for e in db.scalars(
            select(ExceptionItem).where(
                ExceptionItem.case_id == case_id,
                ExceptionItem.category == ExceptionCategory.POLICY_BREACH.value,
                ExceptionItem.status == "OPEN",
            )
        )
    }
    for rule in (*report.rules, *report.qualitative_checks):
        if rule.status == PolicyResult.FAIL and rule.rule_id not in existing_breaches:
            db.add(
                ExceptionItem(
                    case_id=case_id,
                    category=ExceptionCategory.POLICY_BREACH.value,
                    severity=Severity.CRITICAL.value,
                    description=f"Policy breach [{rule.rule_id}]: {rule.reason}",
                    details_json=json.dumps({"rule_id": rule.rule_id, "observed": rule.observed_display}),
                )
            )
    for exp in (*report.exposure_checks, *report.regulatory_checks, *report.internal_limit_checks):
        exp_key = f"EXPOSURE_{exp.limit_name}"
        if exp.status == PolicyResult.FAIL and exp_key not in existing_breaches:
            db.add(
                ExceptionItem(
                    case_id=case_id,
                    category=ExceptionCategory.POLICY_BREACH.value,
                    severity=Severity.CRITICAL.value,
                    description=f"Exposure limit breach [{exp.limit_name}]: {exp.reason}",
                    details_json=json.dumps({"rule_id": exp_key}),
                )
            )

    record_event(
        db,
        actor="policy_engine",
        event_type="POLICY_EVALUATED",
        case_id=case_id,
        entity_type="case",
        entity_id=case_id,
        payload={
            "overall_status": report.overall_status.value,
            "manual_review_rules": report.manual_review_rules,
            "failed_rules": report.failed_rules,
        },
    )
    return report


@router.post("/api/cases/{case_id}/overrides")
def create_override(case_id: str, body: OverrideCreate, db: Session = Depends(get_db)):
    case = _case_or_404(db, case_id)
    case.version += 1
    ovr = Override(
        case_id=case_id,
        target_type=body.target_type,
        target_id=body.target_id,
        field=body.field,
        old_value=body.old_value,
        new_value=body.new_value,
        reviewer=body.reviewer,
        rationale=body.rationale,
        version=case.version,
    )
    db.add(ovr)
    db.flush()
    record_event(
        db,
        actor=body.reviewer,
        event_type="HUMAN_OVERRIDE_RECORDED",
        case_id=case_id,
        entity_type="override",
        entity_id=ovr.id,
        payload={
            "target_type": body.target_type,
            "target_id": body.target_id,
            "field": body.field,
            "old_value": body.old_value,
            "new_value": body.new_value,
            "rationale": body.rationale,
        },
        version=case.version,
    )
    return {
        "id": ovr.id,
        "case_id": case_id,
        "target_type": ovr.target_type,
        "field": ovr.field,
        "reviewer": ovr.reviewer,
        "rationale": ovr.rationale,
        "version": ovr.version,
    }


@router.get("/api/cases/{case_id}/overrides")
def list_overrides(case_id: str, db: Session = Depends(get_db)):
    _case_or_404(db, case_id)
    rows = db.scalars(select(Override).where(Override.case_id == case_id).order_by(Override.timestamp))
    return [
        {
            "id": o.id,
            "target_type": o.target_type,
            "target_id": o.target_id,
            "field": o.field,
            "old_value": o.old_value,
            "new_value": o.new_value,
            "reviewer": o.reviewer,
            "rationale": o.rationale,
            "version": o.version,
            "timestamp": o.timestamp.isoformat(),
        }
        for o in rows
    ]
