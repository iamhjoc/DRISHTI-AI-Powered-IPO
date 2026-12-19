from __future__ import annotations
import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.enums import ClaimStatus
from ..db.models import AuditEvent, CaseFile, ClaimRecord, ExceptionItem, Override
from ..schemas.claims import AuditVerdict, CaseCreate, ClaimCreate, ClaimOut
from ..services import claim_service as svc
from ..services.audit_log import record_event

router = APIRouter()


class ExceptionResolveRequest(BaseModel):
    reviewer: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    chosen_value: Optional[str] = None
    old_value: Optional[str] = None
    override_field: Optional[str] = None
    override_target_type: Optional[str] = None
    create_override: bool = False

    @field_validator("reviewer", "rationale")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v


def get_db(request: Request):
    s = request.app.state.session_factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def _safe_json(raw: Optional[str], default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _out(c: ClaimRecord) -> ClaimOut:
    notes = _safe_json(c.audit_notes, {})
    if not isinstance(notes, dict):
        notes = {}
    return ClaimOut(
        id=c.id,
        case_id=c.case_id,
        owner_agent=c.owner_agent,
        statement=c.statement,
        claim_type=c.claim_type,
        status=c.status,
        retry_count=c.retry_count,
        failure_reason=c.failure_reason,
        citations=_safe_json(c.citations_json, []),
        confidence=c.confidence,
        value=_safe_json(c.value_json, None),
        unit=c.unit,
        period=c.period,
        calc_lineage=_safe_json(c.calc_lineage_json, None),
        scope=notes.get("scope"),
        provenance_label=notes.get("provenance_label"),
        metric_key=notes.get("metric_key"),
        created_at=c.created_at.isoformat() if c.created_at else None,
    )


@router.get("/health")
def health():
    return {"status": "ok", "system": "DRISHTI"}


@router.get("/api/cases")
def list_cases(db: Session = Depends(get_db)):
    rows = db.scalars(select(CaseFile).order_by(CaseFile.created_at.desc()))
    return [
        {
            "id": c.id,
            "name": c.name,
            "issuer": c.issuer,
            "status": c.status,
            "version": c.version,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in rows
    ]


@router.post("/api/cases")
def create_case(body: CaseCreate, db: Session = Depends(get_db)):
    case = CaseFile(name=body.name, issuer=body.issuer)
    db.add(case); db.flush()
    record_event(db, actor="system", event_type="CASE_CREATED", case_id=case.id, entity_type="case", entity_id=case.id)
    return {"id": case.id, "name": case.name, "issuer": case.issuer, "status": case.status, "version": case.version}


@router.get("/api/cases/{case_id}")
def get_case(case_id: str, db: Session = Depends(get_db)):
    case = db.get(CaseFile, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    return {"id": case.id, "name": case.name, "issuer": case.issuer, "status": case.status, "version": case.version}


@router.post("/api/cases/{case_id}/claims", response_model=ClaimOut)
def post_claim(case_id: str, body: ClaimCreate, db: Session = Depends(get_db)):
    if not db.get(CaseFile, case_id):
        raise HTTPException(404, "case not found")
    return _out(svc.create_claim(db, case_id, body))


@router.get("/api/cases/{case_id}/claims", response_model=list[ClaimOut])
def list_claims(case_id: str, status: ClaimStatus | None = None, db: Session = Depends(get_db)):
    q = select(ClaimRecord).where(ClaimRecord.case_id == case_id)
    if status:
        q = q.where(ClaimRecord.status == status.value)
    return [_out(c) for c in db.scalars(q)]


def _claim_or_404(db: Session, claim_id: str) -> ClaimRecord:
    c = db.get(ClaimRecord, claim_id)
    if not c:
        raise HTTPException(404, "claim not found")
    return c


@router.post("/api/claims/{claim_id}/submit", response_model=ClaimOut)
def submit(claim_id: str, db: Session = Depends(get_db)):
    try:
        return _out(svc.submit_for_audit(db, _claim_or_404(db, claim_id), actor="owner_agent"))
    except svc.IllegalTransition as e:
        raise HTTPException(409, str(e))


@router.post("/api/claims/{claim_id}/verdict", response_model=ClaimOut)
def verdict(claim_id: str, body: AuditVerdict, db: Session = Depends(get_db)):
    try:
        return _out(svc.audit_verdict(db, _claim_or_404(db, claim_id), body))
    except svc.IllegalTransition as e:
        raise HTTPException(409, str(e))


@router.get("/api/cases/{case_id}/exceptions")
def exceptions(case_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(ExceptionItem).where(ExceptionItem.case_id == case_id).order_by(ExceptionItem.created_at))
    return [
        {
            "id": e.id,
            "category": e.category,
            "severity": e.severity,
            "description": e.description,
            "status": e.status,
            "details": _safe_json(e.details_json, {}),
            "resolution": e.resolution,
            "resolved_by": e.resolved_by,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in rows
    ]


@router.post("/api/cases/{case_id}/exceptions/{exception_id}/resolve")
def resolve_exception(case_id: str, exception_id: str, body: ExceptionResolveRequest, db: Session = Depends(get_db)):
    case = db.get(CaseFile, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    exc = db.get(ExceptionItem, exception_id)
    if not exc or exc.case_id != case_id:
        raise HTTPException(404, "exception not found")

    details = _safe_json(exc.details_json, {})
    resolution_text = body.rationale.strip()
    if body.chosen_value is not None and body.chosen_value.strip():
        resolution_text = f"Chosen value={body.chosen_value.strip()} | {resolution_text}"

    exc.status = "RESOLVED"
    exc.resolution = resolution_text
    exc.resolved_by = body.reviewer.strip()
    db.flush()

    override_id = None
    if body.create_override or (body.chosen_value is not None and body.chosen_value.strip() != ""):
        case.version += 1
        conflict_field = (
            str(details["conflict_key"]).split("|")[0]
            if isinstance(details, dict) and details.get("conflict_key")
            else None
        )
        fld = (
            body.override_field
            or (details.get("field") if isinstance(details, dict) else None)
            or conflict_field
            or exc.category
        )
        ovr = Override(
            case_id=case_id,
            target_type=body.override_target_type or "exception_resolution",
            target_id=exc.id,
            field=fld,
            old_value=body.old_value,
            new_value=body.chosen_value.strip() if body.chosen_value is not None else "RESOLVED",
            reviewer=body.reviewer.strip(),
            rationale=body.rationale.strip(),
            version=case.version,
        )
        db.add(ovr)
        db.flush()
        override_id = ovr.id
        record_event(
            db,
            actor=body.reviewer.strip(),
            event_type="HUMAN_OVERRIDE_RECORDED",
            case_id=case_id,
            entity_type="override",
            entity_id=ovr.id,
            payload={
                "target_type": ovr.target_type,
                "target_id": ovr.target_id,
                "field": ovr.field,
                "old_value": ovr.old_value,
                "new_value": ovr.new_value,
                "rationale": ovr.rationale,
            },
            version=case.version,
        )

    record_event(
        db,
        actor=body.reviewer.strip(),
        event_type="EXCEPTION_RESOLVED",
        case_id=case_id,
        entity_type="exception",
        entity_id=exc.id,
        payload={
            "category": exc.category,
            "resolution": exc.resolution,
            "override_id": override_id,
        },
        version=case.version,
    )
    return {
        "id": exc.id,
        "case_id": case_id,
        "status": exc.status,
        "resolution": exc.resolution,
        "resolved_by": exc.resolved_by,
        "version": case.version,
        "override_id": override_id,
    }


@router.get("/api/cases/{case_id}/audit")
def audit(case_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditEvent).where(AuditEvent.case_id == case_id).order_by(AuditEvent.id))
    return [{"id": a.id, "ts": a.ts.isoformat(), "actor": a.actor, "event_type": a.event_type,
             "entity_id": a.entity_id, "payload": json.loads(a.payload_json or "{}")} for a in rows]
