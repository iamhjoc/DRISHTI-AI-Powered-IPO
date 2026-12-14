from __future__ import annotations
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.enums import ClaimStatus
from ..db.models import AuditEvent, CaseFile, ClaimRecord, ExceptionItem
from ..schemas.claims import AuditVerdict, CaseCreate, ClaimCreate, ClaimOut
from ..services import claim_service as svc
from ..services.audit_log import record_event

router = APIRouter()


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


def _out(c: ClaimRecord) -> ClaimOut:
    return ClaimOut(id=c.id, case_id=c.case_id, owner_agent=c.owner_agent, statement=c.statement,
                    claim_type=c.claim_type, status=c.status, retry_count=c.retry_count,
                    failure_reason=c.failure_reason, citations=json.loads(c.citations_json),
                    confidence=c.confidence)


@router.get("/health")
def health():
    return {"status": "ok", "system": "DRISHTI"}


@router.post("/api/cases")
def create_case(body: CaseCreate, db: Session = Depends(get_db)):
    case = CaseFile(name=body.name, issuer=body.issuer)
    db.add(case); db.flush()
    record_event(db, actor="system", event_type="CASE_CREATED", case_id=case.id, entity_type="case", entity_id=case.id)
    return {"id": case.id, "name": case.name, "issuer": case.issuer, "version": case.version}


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
    rows = db.scalars(select(ExceptionItem).where(ExceptionItem.case_id == case_id))
    return [{"id": e.id, "category": e.category, "severity": e.severity, "description": e.description,
             "status": e.status} for e in rows]


@router.get("/api/cases/{case_id}/audit")
def audit(case_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditEvent).where(AuditEvent.case_id == case_id).order_by(AuditEvent.id))
    return [{"id": a.id, "ts": a.ts.isoformat(), "actor": a.actor, "event_type": a.event_type,
             "entity_id": a.entity_id, "payload": json.loads(a.payload_json or "{}")} for a in rows]
