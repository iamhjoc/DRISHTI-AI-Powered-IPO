"""GATE 5: React Workbench Backend-for-Frontend Parity & Full 5-Minute Demo Flow Verification."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.app.agents.contracts import ForensicRelationshipData
from backend.app.core import config
from backend.app.main import create_app


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return create_app("sqlite://")


@pytest.fixture()
def client(app):
    return TestClient(app)


def test_gate5_frontend_workbench_structure():
    """Verify all 6 React workbench tabs and Vite/TS scaffold files are present."""
    root = Path(__file__).resolve().parents[1] / "frontend"
    required_files = [
        "package.json",
        "vite.config.ts",
        "tsconfig.json",
        "index.html",
        "src/App.tsx",
        "src/api/client.ts",
        "src/types/drishti.ts",
        "src/components/TopBar.tsx",
        "src/components/TabNav.tsx",
        "src/components/tabs/CaseIngestionTab.tsx",
        "src/components/tabs/CommitteeDebateTab.tsx",
        "src/components/tabs/EvidenceInspectorTab.tsx",
        "src/components/tabs/PolicyMatrixTab.tsx",
        "src/components/tabs/ExceptionsOverrideTab.tsx",
        "src/components/tabs/DeliverablesAuditTab.tsx",
    ]
    for rel in required_files:
        assert (root / rel).is_file(), f"Missing Phase 5 frontend file: {rel}"


def test_gate5_full_5min_demo_flow_and_gating_invariants(client):
    """End-to-end: create case -> ingest fixtures -> conflict scan -> pipeline -> evidence crop -> resolve -> override -> sign-off -> export."""
    # 1. Case creation & GET /api/cases listing
    c_res = client.post("/api/cases", json={"name": "Tonbo Demo Case", "issuer": "Tonbo Imaging India Limited"})
    assert c_res.status_code == 200
    cid = c_res.json()["id"]

    cases_list = client.get("/api/cases").json()
    assert any(c["id"] == cid and c["version"] == 1 for c in cases_list)

    # 2. Load Tonbo synthetic fixtures & scan 6-tier conflicts
    fx = client.post(f"/api/cases/{cid}/load-tonbo-fixture")
    assert fx.status_code == 200
    assert len(fx.json()) == 6

    scan = client.post(f"/api/cases/{cid}/conflicts/scan")
    assert scan.status_code == 200
    assert scan.json()["detected"] >= 1

    # Enriched documents list exposes staleness, OCR pages, and synthetic flag
    docs = client.get(f"/api/cases/{cid}/documents").json()
    assert len(docs) == 6
    assert all(d["is_synthetic"] is True for d in docs)
    stale_docs = [d for d in docs if d["is_stale"]]
    assert len(stale_docs) >= 1 and "stale" in stale_docs[0]["filename"].lower()
    pol_doc = next(d for d in docs if d["tier"] == 4)
    assert len(pol_doc["ocr_pages"]) >= 1

    # 3. Run 10-agent pipeline with forensic anomalies + seeded unrepairable defect
    forensic = ForensicRelationshipData(
        suppliers=[{"name": "Suspect Optics", "shared_directors": ["Ankit Kumar"], "address": "BLR"}],
        lenders=[{"name": "Promoter Finvest", "promoter_linked": True, "repayment_from_ipo_mn": 300.0}],
        rpt_growth_pct=65.0,
        revenue_growth_pct=28.8,
    )
    run_res = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={
            "llm_provider": "deterministic",
            "forensic_data": forensic.model_dump(),
            "seed_unrepairable_error": True,
        },
    )
    assert run_res.status_code == 200

    # 4. Workbench summary enforces Verified-Only + Gating invariants
    wb = client.get(f"/api/cases/{cid}/workbench").json()
    assert wb["is_synthetic_fixture"] is True
    assert wb["version"] == 1
    assert wb["policy_overall_status"] == "MANUAL_REVIEW"
    assert wb["escalated_claims_count"] == 1
    assert len(wb["escalated_claims"]) == 1
    assert len(wb["missing_fields"]) >= 1
    assert wb["verified_claims_count"] >= 10
    assert wb["policy_report"]["rules"][1]["ocr_gated"] is True

    # Claims endpoint includes calc_lineage, scope, metric_key for Evidence Inspector
    claims = client.get(f"/api/cases/{cid}/claims").json()
    calc_claims = [c for c in claims if c["claim_type"] == "CALCULATED" and c["status"] == "VERIFIED"]
    assert len(calc_claims) >= 4
    assert all(c["calc_lineage"] is not None and c["scope"] == "CALCULATED_FACT" for c in calc_claims)

    # Facts & PDF page / bbox crop rendering
    facts = client.get(f"/api/cases/{cid}/facts").json()
    fact_with_bbox = next((f for f in facts if f.get("bbox") and f.get("doc_id")), None)
    assert fact_with_bbox is not None
    full_img = client.get(f"/api/documents/{fact_with_bbox['doc_id']}/pages/{fact_with_bbox['page_number']}/image")
    assert full_img.status_code == 200 and full_img.headers["content-type"] == "image/png"
    bbox_str = ",".join(str(v) for v in fact_with_bbox["bbox"])
    crop_img = client.get(
        f"/api/documents/{fact_with_bbox['doc_id']}/pages/{fact_with_bbox['page_number']}/image?bbox={bbox_str}"
    )
    assert crop_img.status_code == 200 and crop_img.headers["content-type"] == "image/png"
    assert len(crop_img.content) > 0 and len(crop_img.content) < len(full_img.content)

    # Bad bbox rejected cleanly with 422
    bad_crop = client.get(f"/api/documents/{fact_with_bbox['doc_id']}/pages/1/image?bbox=invalid")
    assert bad_crop.status_code == 422

    # Dissent & Graph endpoints preserve verbatim disagreements and CITED_FACT vs LABELED_HYPOTHESIS
    dissents = client.get(f"/api/cases/{cid}/dissent").json()
    assert len(dissents) >= 2
    graph = client.get(f"/api/cases/{cid}/graph").json()
    ev_types = {a["evidence_type"] for a in graph["anomalies"]}
    assert "LABELED_HYPOTHESIS" in ev_types

    # 5. Resolve SOURCE_CONFLICT exception -> bumps version to v2
    excs = client.get(f"/api/cases/{cid}/exceptions").json()
    conflict_exc = next(e for e in excs if e["category"] == "SOURCE_CONFLICT" and e["status"] == "OPEN")
    assert "values" in conflict_exc["details"]

    res_blank = client.post(
        f"/api/cases/{cid}/exceptions/{conflict_exc['id']}/resolve",
        json={"reviewer": "priya", "rationale": "   "},
    )
    assert res_blank.status_code == 422  # mandatory rationale enforced

    res_ok = client.post(
        f"/api/cases/{cid}/exceptions/{conflict_exc['id']}/resolve",
        json={
            "reviewer": "dcm_analyst_priya",
            "rationale": "Tier 1 RHP cap price 480 takes precedence over NSE 486.",
            "chosen_value": "480",
            "old_value": "486",
            "override_field": "price_band_cap",
            "create_override": True,
        },
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["status"] == "RESOLVED"
    assert res_ok.json()["version"] == 2

    # 6. Confirm OCR policy thresholds -> bumps version to v3 and clears MANUAL_REVIEW -> PASS
    ovr_res = client.post(
        f"/api/cases/{cid}/overrides",
        json={
            "target_type": "policy_threshold",
            "target_id": pol_doc["doc_id"],
            "field": "ALL",
            "old_value": "OCR_UNCONFIRMED",
            "new_value": "CONFIRMED",
            "reviewer": "dcm_head_anjali",
            "rationale": "Confirmed all 7 policy thresholds against signed AU Bank PDF.",
        },
    )
    assert ovr_res.status_code == 200 and ovr_res.json()["version"] == 3

    wb3 = client.get(f"/api/cases/{cid}/workbench").json()
    assert wb3["version"] == 3
    assert wb3["policy_overall_status"] == "PASS"

    # 7. Generate v3 deliverables + Sign-Off + verify audit trail & v3 Excel stamp
    gen = client.post(f"/api/cases/{cid}/deliverables/generate")
    assert gen.status_code == 200 and gen.json()["version_label"] == "v3"

    so = client.post(
        f"/api/cases/{cid}/deliverables/sign-off",
        json={
            "reviewer": "ic_chair_vikram",
            "decision": "APPROVED_FOR_COMMITTEE",
            "rationale": "All conflicts resolved and OCR thresholds verified for IC review.",
        },
    )
    assert so.status_code == 200 and so.json()["status"] == "APPROVED_FOR_COMMITTEE"

    xl = client.get(f"/api/cases/{cid}/deliverables/excel")
    assert xl.status_code == 200 and "v3.xlsx" in xl.headers["content-disposition"]
    wb_xl = openpyxl.load_workbook(BytesIO(xl.content), data_only=False)
    assert "Executive_Dashboard" in wb_xl.sheetnames

    audit_events = client.get(f"/api/cases/{cid}/audit").json()
    ev_names = {e["event_type"] for e in audit_events}
    assert {
        "EXCEPTION_RESOLVED",
        "HUMAN_OVERRIDE_RECORDED",
        "DELIVERABLES_GENERATED",
        "HUMAN_SIGN_OFF_RECORDED",
    } <= ev_names
