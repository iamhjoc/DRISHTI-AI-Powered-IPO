"""Claim lifecycle state machine (Invariant 3)."""
from __future__ import annotations
import json
from sqlalchemy.orm import Session
from ..core import config
from ..core.enums import ClaimStatus
from ..db.models import ClaimRecord, ExceptionItem
from ..schemas.claims import AuditVerdict, ClaimCreate
from .audit_log import record_event


class IllegalTransition(Exception):
    pass


def create_claim(db: Session, case_id: str, data: ClaimCreate) -> ClaimRecord:
    if not data.citations:  # defence in depth beyond pydantic
        raise ValueError("No Citation, No Claim")
    c = ClaimRecord(
        case_id=case_id, owner_agent=data.owner_agent, statement=data.statement,
        claim_type=data.claim_type.value, value_json=json.dumps(data.value, default=str),
        unit=data.unit, period=data.period,
        citations_json=json.dumps([x.model_dump() for x in data.citations]),
        calc_lineage_json=data.calc_lineage.model_dump_json() if data.calc_lineage else None,
        confidence=data.confidence, status=ClaimStatus.DRAFT.value, retry_count=0)
    db.add(c)
    db.flush()
    record_event(db, actor=data.owner_agent, event_type="CLAIM_CREATED", case_id=case_id,
                 entity_type="claim", entity_id=c.id, payload={"statement": data.statement})
    return c


def submit_for_audit(db: Session, claim: ClaimRecord, actor: str) -> ClaimRecord:
    allowed = {ClaimStatus.DRAFT.value, ClaimStatus.FAILED.value}
    if claim.status not in allowed:
        raise IllegalTransition(f"cannot submit from {claim.status}")
    if claim.status == ClaimStatus.FAILED.value and claim.retry_count >= config.MAX_REPAIR_RETRIES:
        raise IllegalTransition("retry cap reached; claim must be ESCALATED")
    if claim.status == ClaimStatus.FAILED.value:
        claim.retry_count += 1
    claim.status = ClaimStatus.PENDING_AUDIT.value
    record_event(db, actor=actor, event_type="CLAIM_SUBMITTED", case_id=claim.case_id,
                 entity_type="claim", entity_id=claim.id, payload={"retry": claim.retry_count})
    return claim


def audit_verdict(db: Session, claim: ClaimRecord, v: AuditVerdict) -> ClaimRecord:
    if claim.status != ClaimStatus.PENDING_AUDIT.value:
        raise IllegalTransition(f"verdict requires PENDING_AUDIT, got {claim.status}")
    new = v.verdict
    # Bounded repair: a FAILED verdict at retry cap is forced to ESCALATED.
    if new == ClaimStatus.FAILED and claim.retry_count >= config.MAX_REPAIR_RETRIES:
        new = ClaimStatus.ESCALATED
    claim.status = new.value
    claim.failure_reason = v.reason if new != ClaimStatus.VERIFIED else None
    if new == ClaimStatus.ESCALATED:
        db.add(ExceptionItem(case_id=claim.case_id, category="AUDIT_ESCALATION", severity="CRITICAL",
                             description=f"Claim escalated: {claim.statement[:120]}",
                             details_json=json.dumps({"claim_id": claim.id, "reason": v.reason})))
    record_event(db, actor=v.auditor_id, event_type=f"AUDIT_{new.value}", case_id=claim.case_id,
                 entity_type="claim", entity_id=claim.id, payload={"reason": v.reason})
    return claim
