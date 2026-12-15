"""GATE 3: 10-agent LangGraph pipeline, Detective graph, Bear challenge, Chair dissent, and Agent 09 Auditor gate."""
import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.agents.auditor_chair import audit_pending_claims, independent_eval_formula
from backend.app.agents.contracts import DraftClaimSpec, ForensicRelationshipData, NewsItemInput, persist_draft_claim
from backend.app.agents.llm_adapter import LLMAdapter
from backend.app.core.enums import ClaimStatus, ClaimTag, PolicyResult
from backend.app.db.models import ClaimRecord
from backend.app.main import create_app
from backend.app.schemas.claims import CalcLineage, Citation
from backend.app.services import claim_service


@pytest.fixture()
def app():
    return create_app("sqlite://")


@pytest.fixture()
def client(app):
    return TestClient(app)


@pytest.fixture()
def tonbo_case(client):
    cid = client.post("/api/cases", json={"name": "Tonbo Gate 3", "issuer": "Tonbo Imaging India Limited"}).json()["id"]
    client.post(f"/api/cases/{cid}/load-tonbo-fixture")
    client.post(f"/api/cases/{cid}/conflicts/scan")
    return cid


def test_gate3_end_to_end_tonbo_pipeline_ocr_gate_graph_and_dissent(client, tonbo_case):
    cid = tonbo_case
    r = client.post(f"/api/cases/{cid}/pipeline/run", json={"llm_provider": "deterministic"})
    assert r.status_code == 200
    body = r.json()

    trace = body["trace"]
    for expected_node in (
        "agent_01_discovery",
        "agent_02_extractor",
        "agent_03_financial",
        "agent_04_valuation",
        "agent_05_policy",
        "agent_06_news",
        "agent_08_sentiment",
        "stage_bc_join",
        "agent_07_detective",
        "bear_challenger",
        "chair_reconciler",
        "agent_10_readiness",
    ):
        assert expected_node in trace

    # OCR invariant: scanned AU Investment Policy without human override MUST return MANUAL_REVIEW
    assert body["policy_overall_status"] == PolicyResult.MANUAL_REVIEW.value

    # Verified claims produced; zero uncited or unverified claims in Agent 10 manifest
    assert body["claims_summary"]["VERIFIED"] >= 10
    assert body["claims_summary"]["DRAFT"] == 0
    assert body["claims_summary"]["FAILED"] == 0
    assert body["claims_summary"]["ESCALATED"] == 0
    manifest = body["deliverable_manifest"]
    assert manifest["ready_for_deliverables"] is True
    assert manifest["verified_count"] == body["claims_summary"]["VERIFIED"]

    # Every stored claim has non-empty citations
    claims = client.get(f"/api/cases/{cid}/claims").json()
    assert all(len(c["citations"]) >= 1 for c in claims)

    # Missing mandatory RHP fields flagged without fabricating values
    excs = client.get(f"/api/cases/{cid}/exceptions").json()
    assert any(e["category"] == "MISSING_FIELD" for e in excs)

    # Detective networkx entity graph persisted & queryable
    g_res = client.get(f"/api/cases/{cid}/graph")
    assert g_res.status_code == 200
    assert len(g_res.json()["graph"]["nodes"]) >= 6

    # Committee Chair dissent logged verbatim (never averaged)
    dissents = client.get(f"/api/cases/{cid}/dissent").json()
    assert len(dissents) >= 2
    assert any("Bear" in d["topic"] or "bear_challenger" in (d["agent_a"], d["agent_b"]) for d in dissents)


def test_gate3_auditor_catches_repairs_and_escalates_seeded_defects(client, tonbo_case):
    cid = tonbo_case
    r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"seed_repairable_error": True, "seed_unrepairable_error": True},
    )
    assert r.status_code == 200
    body = r.json()

    # Repairable defect fixed on retry 1 -> VERIFIED; unrepairable defect -> ESCALATED after max 2 retries
    assert body["audit_rounds"] == 3
    assert body["claims_summary"]["ESCALATED"] == 1
    assert body["claims_summary"]["FAILED"] == 0

    claims = client.get(f"/api/cases/{cid}/claims").json()
    repaired = [c for c in claims if "Repaired FY2024->FY2025 revenue growth" in c["statement"]]
    assert len(repaired) == 1
    assert repaired[0]["status"] == ClaimStatus.VERIFIED.value
    assert repaired[0]["retry_count"] == 1

    escalated = [c for c in claims if c["status"] == ClaimStatus.ESCALATED.value]
    assert len(escalated) == 1
    assert escalated[0]["retry_count"] == 2
    assert "Check 1" in escalated[0]["failure_reason"] and "Check 2" in escalated[0]["failure_reason"]

    # Escalated claim excluded from Agent 10 verified manifest & logged in Exception Register
    assert escalated[0]["id"] not in body["deliverable_manifest"]["verified_claim_ids"]
    excs = client.get(f"/api/cases/{cid}/exceptions").json()
    assert any(e["category"] == "AUDIT_ESCALATION" and e["severity"] == "CRITICAL" for e in excs)

    audit_types = {e["event_type"] for e in client.get(f"/api/cases/{cid}/audit").json()}
    assert {"PIPELINE_STARTED", "CLAIM_REPAIRED", "AUDIT_ESCALATED", "DISSENT_RECORDED", "PIPELINE_COMPLETED"} <= audit_types


def test_gate3_auditor_4_checks_isolation_unit(app, client):
    cid = client.post("/api/cases", json={"name": "Audit Unit", "issuer": "Test Ltd"}).json()["id"]
    with app.state.session_factory() as db:  # type: Session
        # 1. Contextual agent illegally claiming CALCULATED valuation proof -> Scope Check 4 fails
        c_scope = persist_draft_claim(
            db, cid,
            DraftClaimSpec(
                owner_agent="agent_08_sentiment",
                statement="GMP implies Rs 600 valuation",
                claim_type=ClaimTag.CALCULATED,
                value=600.0,
                citations=[Citation(source_file="sentiment_baseline", section_id="GMP", raw_excerpt="GMP 600", confidence_score=0.6)],
                calc_lineage=CalcLineage(formula="a + b", inputs={"a": 500.0, "b": 100.0}, unrounded_value=600.0),
                scope="CONTEXTUAL_ONLY",
            ),
        )
        # 2. OCR-gated policy claim claiming PASS -> Scope/OCR Check 4 fails
        c_ocr = persist_draft_claim(
            db, cid,
            DraftClaimSpec(
                owner_agent="agent_05_policy",
                statement="Policy Rule 2 PASS",
                claim_type=ClaimTag.EXTRACTED,
                citations=[Citation(source_file="AU_Investment_Policy", section_id="RULE_2", raw_excerpt=">= 2000", confidence_score=0.9)],
                audit_metadata={"ocr_gated": True, "policy_status": "PASS"},
            ),
        )
        # 3. Contradictory claims for same (metric_key, period) -> Check 3 fails
        c_k1 = persist_draft_claim(
            db, cid,
            DraftClaimSpec(
                owner_agent="agent_03_financial",
                statement="Revenue growth 20%",
                claim_type=ClaimTag.CALCULATED,
                value=20.0,
                period="FY25",
                citations=[Citation(source_file="pipeline_input", section_id="FIN", raw_excerpt="rev", confidence_score=0.9)],
                calc_lineage=CalcLineage(formula="(120 - 100) / 100 * 100", inputs={}, unrounded_value=20.0),
                scope="CALCULATED_FACT",
                metric_key="rev_growth",
            ),
        )
        c_k2 = persist_draft_claim(
            db, cid,
            DraftClaimSpec(
                owner_agent="agent_04_valuation",
                statement="Revenue growth 35%",
                claim_type=ClaimTag.CALCULATED,
                value=35.0,
                period="FY25",
                citations=[Citation(source_file="pipeline_input", section_id="FIN", raw_excerpt="rev", confidence_score=0.9)],
                calc_lineage=CalcLineage(formula="(135 - 100) / 100 * 100", inputs={}, unrounded_value=35.0),
                scope="CALCULATED_FACT",
                metric_key="rev_growth",
            ),
        )
        for c in (c_scope, c_ocr, c_k1, c_k2):
            claim_service.submit_for_audit(db, c, actor=c.owner_agent)
        res = audit_pending_claims(db, cid)
        db.commit()
        assert c_scope.id in res["failed"]
        assert c_ocr.id in res["failed"]
        assert c_k1.id in res["failed"] and c_k2.id in res["failed"]

    assert independent_eval_formula("(3370.5 - 2616.2) / 2616.2 * 100", {}) == pytest.approx(
        ((3370.5 - 2616.2) / 2616.2) * 100.0
    )


def test_gate3_forensic_5_anomalies_and_human_override_unblocks_policy(client, tonbo_case):
    cid = tonbo_case
    # Confirm OCR policy thresholds via human Override
    docs = client.get(f"/api/cases/{cid}/documents").json()
    pol_doc_id = next(d["doc_id"] for d in docs if "Policy" in d["filename"])
    client.post(
        f"/api/cases/{cid}/overrides",
        json={
            "target_type": "policy_threshold",
            "target_id": pol_doc_id,
            "field": "ALL",
            "old_value": "OCR_UNCONFIRMED",
            "new_value": "CONFIRMED",
            "reviewer": "dcm_head",
            "rationale": "Confirmed all 7 scanned policy rules against original PDF.",
        },
    )

    forensic = ForensicRelationshipData(
        suppliers=[{"name": "Suspect Optics", "shared_directors": ["Ankit Kumar"], "address": "BLR"}],
        lenders=[{"name": "Promoter Finvest", "promoter_linked": True, "repayment_from_ipo_mn": 300.0}],
        auditors=[{"name": "Old Auditor LLP", "status": "RESIGNED", "resigned_pre_ipo": True}],
        rpt_growth_pct=65.0,
        revenue_growth_pct=28.8,
        kmp_exits_pre_ipo=["CFO exited 4 months pre-DRHP"],
        pre_ipo_shareholder_clusters=[{"cluster": "Mauritius SPV trio", "combined_pct": 6.4}],
    )
    r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={
            "forensic_data": forensic.model_dump(),
            "news_items": [
                NewsItemInput(headline="Unnamed blog rumour", source="MarketBlog", source_tier="UNNAMED", is_paid_placement=True).model_dump(),
            ],
        },
    )
    assert r.status_code == 200
    body = r.json()
    # Policy now passes after human OCR confirmation
    assert body["policy_overall_status"] == PolicyResult.PASS.value
    # All 5 forensic anomaly rules triggered
    rules_fired = {a["rule"] for a in body["detective_summary"]["anomalies"]}
    assert rules_fired == {
        "SHARED_DIRECTOR_WITH_COUNTERPARTY",
        "RPT_GROWTH_EXCEEDS_REVENUE",
        "IPO_PROCEEDS_TO_PROMOTER_LENDER",
        "PRE_IPO_AUDITOR_OR_KMP_EXIT",
        "PRE_IPO_SHAREHOLDER_CLUSTER",
    }
    # LABELED_HYPOTHESIS and CITED_FACT both verified cleanly
    claims = client.get(f"/api/cases/{cid}/claims").json()
    assert any("[LABELED_HYPOTHESIS]" in c["statement"] and c["status"] == "VERIFIED" for c in claims)
    assert any("[CITED_FACT]" in c["statement"] and c["status"] == "VERIFIED" for c in claims)
    assert client.get(f"/api/cases/{cid}/pipeline/status").json()["has_entity_graph"] is True


def test_llm_adapter_deterministic_and_missing_key_fallback(monkeypatch):
    llm_det = LLMAdapter(provider="deterministic")
    r1 = llm_det.synthesize("sys", "usr", "fallback ok")
    assert r1.text == "fallback ok" and r1.used_fallback is True

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    llm_oa = LLMAdapter(provider="openai")
    r2 = llm_oa.synthesize("sys", "usr", "safe fallback")
    assert r2.text == "safe fallback" and r2.used_fallback is True
