"""GATE 0: uncited claim rejected; cited claim traverses PENDING_AUDIT -> VERIFIED; audit log is append-only."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from backend.app.main import create_app
from backend.app.schemas.claims import ClaimCreate, Citation

CITE = {"source_file": "Tonbo_RHP.pdf", "page_number": 212, "raw_excerpt": "Revenue from operations ₹ 3,370.5 million",
        "unit": "INR_mn", "period": "FY25", "confidence_score": 0.95}


@pytest.fixture()
def client():
    app = create_app("sqlite://")
    return TestClient(app)


@pytest.fixture()
def case_id(client):
    return client.post("/api/cases", json={"name": "Tonbo IPO", "issuer": "Tonbo Imaging India Limited"}).json()["id"]


def claim(**kw):
    base = {"owner_agent": "agent_03", "statement": "FY25 revenue was ₹3,370.5 mn", "citations": [CITE]}
    base.update(kw)
    return base


# ---- schema-level rejection ----
def test_uncited_claim_rejected_by_schema():
    with pytest.raises(ValidationError):
        ClaimCreate(owner_agent="a", statement="x", citations=[])


def test_citation_requires_locator_and_excerpt():
    with pytest.raises(ValidationError):
        Citation(source_file="f.pdf", raw_excerpt="x", confidence_score=0.9)
    with pytest.raises(ValidationError):
        Citation(source_file="f.pdf", page_number=1, raw_excerpt="  ", confidence_score=0.9)


def test_calculated_claim_requires_lineage():
    with pytest.raises(ValidationError):
        ClaimCreate(owner_agent="a", statement="x", claim_type="CALCULATED", citations=[CITE])


# ---- API-level rejection ----
def test_uncited_claim_rejected_by_api(client, case_id):
    r = client.post(f"/api/cases/{case_id}/claims", json=claim(citations=[]))
    assert r.status_code == 422
    r = client.post(f"/api/cases/{case_id}/claims", json={k: v for k, v in claim().items() if k != "citations"})
    assert r.status_code == 422


# ---- lifecycle ----
def test_cited_claim_traverses_to_verified(client, case_id):
    c = client.post(f"/api/cases/{case_id}/claims", json=claim()).json()
    assert c["status"] == "DRAFT"
    assert client.post(f"/api/claims/{c['id']}/submit").json()["status"] == "PENDING_AUDIT"
    v = client.post(f"/api/claims/{c['id']}/verdict", json={"auditor_id": "agent_09", "verdict": "VERIFIED"})
    assert v.status_code == 200 and v.json()["status"] == "VERIFIED"
    assert len(client.get(f"/api/cases/{case_id}/claims?status=VERIFIED").json()) == 1


def test_cannot_verify_without_pending_audit(client, case_id):
    c = client.post(f"/api/cases/{case_id}/claims", json=claim()).json()
    r = client.post(f"/api/claims/{c['id']}/verdict", json={"auditor_id": "agent_09", "verdict": "VERIFIED"})
    assert r.status_code == 409


def test_failed_requires_reason(client, case_id):
    c = client.post(f"/api/cases/{case_id}/claims", json=claim()).json()
    client.post(f"/api/claims/{c['id']}/submit")
    r = client.post(f"/api/claims/{c['id']}/verdict", json={"auditor_id": "agent_09", "verdict": "FAILED"})
    assert r.status_code == 422


def test_max_two_retries_then_escalate(client, case_id):
    c = client.post(f"/api/cases/{case_id}/claims", json=claim()).json()
    cid = c["id"]
    fail = {"auditor_id": "agent_09", "verdict": "FAILED", "reason": "page mismatch"}
    client.post(f"/api/claims/{cid}/submit")
    assert client.post(f"/api/claims/{cid}/verdict", json=fail).json()["status"] == "FAILED"
    client.post(f"/api/claims/{cid}/submit")  # retry 1
    assert client.post(f"/api/claims/{cid}/verdict", json=fail).json()["status"] == "FAILED"
    client.post(f"/api/claims/{cid}/submit")  # retry 2
    out = client.post(f"/api/claims/{cid}/verdict", json=fail).json()
    assert out["status"] == "ESCALATED" and out["retry_count"] == 2
    exc = client.get(f"/api/cases/{case_id}/exceptions").json()
    assert exc and exc[0]["category"] == "AUDIT_ESCALATION"


# ---- audit log ----
def test_audit_trail_records_lifecycle(client, case_id):
    c = client.post(f"/api/cases/{case_id}/claims", json=claim()).json()
    client.post(f"/api/claims/{c['id']}/submit")
    client.post(f"/api/claims/{c['id']}/verdict", json={"auditor_id": "agent_09", "verdict": "VERIFIED"})
    types = [e["event_type"] for e in client.get(f"/api/cases/{case_id}/audit").json()]
    assert types == ["CASE_CREATED", "CLAIM_CREATED", "CLAIM_SUBMITTED", "AUDIT_VERIFIED"]


def test_audit_events_append_only(client, case_id):
    from backend.app.db.models import AuditEvent
    s = client.app.state.session_factory()
    ev = s.query(AuditEvent).first()
    ev.actor = "tamper"
    with pytest.raises(RuntimeError):
        s.flush()
    s.rollback()
    ev = s.query(AuditEvent).first()
    s.delete(ev)
    with pytest.raises(RuntimeError):
        s.flush()
    s.rollback(); s.close()
