"""PHASE 5 GATE: Final Workbench Polish, Docs (README / Technical Note / Evaluation Report) & End-to-End Parity."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core import config
from backend.app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return create_app("sqlite://")


@pytest.fixture()
def client(app):
    return TestClient(app)


def _setup_tonbo(client: TestClient, *, issue_mode: str = "MAINBOARD") -> str:
    cid = client.post(
        "/api/cases",
        json={
            "name": "Tonbo Imaging India Limited — Mainboard IPO",
            "issuer": "Tonbo Imaging India Limited",
        },
    ).json()["id"]
    load_r = client.post(f"/api/cases/{cid}/load-tonbo-case")
    assert load_r.status_code == 200, load_r.text
    assert len(load_r.json()) == 12
    scan_r = client.post(f"/api/cases/{cid}/conflicts/scan")
    assert scan_r.status_code == 200
    run_r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": issue_mode},
    )
    assert run_r.status_code == 200, run_r.text
    return cid


def test_phase5_tab5_exceptions_conflicts_mandatory_rationale_and_non_overwrite(client):
    cid = _setup_tonbo(client, issue_mode="MAINBOARD")

    wb = client.get(f"/api/cases/{cid}/workbench").json()
    es = wb["exception_summary"]
    assert "missing_fields_breakdown" in es
    assert "stale_snapshots" in es
    assert "low_confidence_ocr" in es
    assert "stub_and_negative_calc_flags" in es
    assert "policy_non_pass_items" in es

    groups = {g["conflict_group"]: g for g in es["conflict_groups"]}
    for gkey in (
        "GROUP_1_CME_EXPOSURE",
        "GROUP_2_PE_PAT_MARGIN_OFS_STUB",
        "GROUP_3_LEGAL_VS_NO_DEVIATION",
        "GROUP_4_PEER_RONW_BOARD_ROLES",
    ):
        assert gkey in groups
        assert groups[gkey]["unresolved"] is True
        assert groups[gkey]["status"] == "OPEN"

    # Mandatory rationale required for exception resolution and direct overrides
    grp1_id = groups["GROUP_1_CME_EXPOSURE"]["exception_id"]
    blank_res = client.post(
        f"/api/cases/{cid}/exceptions/{grp1_id}/resolve",
        json={"reviewer": "dcm_analyst", "rationale": "   ", "chosen_value": "902.71"},
    )
    assert blank_res.status_code == 422

    docs = client.get(f"/api/cases/{cid}/documents").json()
    blank_ovr = client.post(
        f"/api/cases/{cid}/overrides",
        json={
            "target_type": "fact_field",
            "target_id": docs[0]["doc_id"],
            "field": "cme_existing_exposure_cr",
            "old_value": "2345.66",
            "new_value": "902.71",
            "reviewer": "dcm_analyst",
            "rationale": "",
        },
    )
    assert blank_ovr.status_code == 422

    # Valid resolution with rationale does NOT overwrite original FactRecords
    facts_before = client.get(f"/api/cases/{cid}/facts").json()
    cme_before = next(f for f in facts_before if f["field"] == "cme_existing_exposure_cr")

    ok_res = client.post(
        f"/api/cases/{cid}/exceptions/{grp1_id}/resolve",
        json={
            "reviewer": "cfo_treasury",
            "rationale": "Tier 4 CME PPTX Rs 902.71 Cr (Sep 30, 2026) supersedes Tier 6 reference note.",
            "chosen_value": "902.71",
            "old_value": "2345.66",
            "create_override": True,
        },
    )
    assert ok_res.status_code == 200 and ok_res.json()["version"] == 2

    facts_after = client.get(f"/api/cases/{cid}/facts").json()
    cme_after = next(f for f in facts_after if f["field"] == "cme_existing_exposure_cr")
    assert cme_after == cme_before

    # Tab 5 TSX surfaces all exception categories, conflict groups, rationale, and page inspection
    tab5_src = (ROOT / "frontend/src/components/tabs/ExceptionsOverrideTab.tsx").read_text(encoding="utf-8")
    for expected in (
        "Source Conflict Groups",
        "UNRESOLVED",
        "Missing Fields (Critical vs Non-Critical)",
        "Stale Snapshots (Retrieval Timestamp)",
        "Low-Confidence / Scanned OCR Excerpts",
        "Negative-Denominator Guards",
        "Policy Breached / Conditional / Manual Review Items",
        "Mandatory Resolution Rationale",
        "never mutated",
    ):
        assert expected in tab5_src


def test_phase5_tab6_deliverables_labels_gmp_routing_and_no_auto_approval(client):
    cid = _setup_tonbo(client, issue_mode="MAINBOARD")
    wb = client.get(f"/api/cases/{cid}/workbench").json()

    # Deliverables endpoints cover all 4 families
    d = wb["deliverables"]
    for k in (
        "excel",
        "ic_note_docx",
        "ic_note_pdf",
        "exceptions_xlsx",
        "exceptions_pdf",
        "exceptions_json",
        "audit_json",
        "audit_csv",
    ):
        assert k in d

    # GMP snapshot metadata & non-reliance caveat surfaced in workbench
    ms = wb["market_snapshot"]
    assert ms is not None
    assert ms["retrieval_ts"] is not None
    assert ms["non_reliance_caveat"]

    # Approval routing & zero automated approval
    ar = wb["policy_report"]["approval_routing"]
    assert "IPO Committee -> CFO" in ar["routing_summary"]
    assert "Deviations" in ar["deviation_power"] or "deviations" in ar["deviation_power"]
    assert "two Investment Committee" in ar["alternate_authority"]
    assert wb["case_status"] != "APPROVED_FOR_COMMITTEE"

    tab6_src = (ROOT / "frontend/src/components/tabs/DeliverablesAuditTab.tsx").read_text(encoding="utf-8")
    for expected in (
        "Tonbo_IPO_Working.xlsx",
        "Tonbo_IC_Note_Draft",
        "Tonbo_Exception_Report",
        "Tonbo_Audit_Trail",
        "[Verified Fact]",
        "[System Calculation]",
        "[AI Narrative]",
        "Retrieval Timestamp:",
        "Non-Reliance Caveat:",
        "IPO Committee -> CFO",
        "any two IC members",
        "zero automated investment decisions",
    ):
        assert expected in tab6_src


def test_phase5_ingestion_policy_mode_dedup_43_anchors_and_q1_stub_guard(client):
    cid = _setup_tonbo(client, issue_mode="MAINBOARD")

    # SHA-256 deduplication: reloading Tonbo files adds zero duplicates
    reload_r = client.post(f"/api/cases/{cid}/load-tonbo-case")
    assert reload_r.status_code == 200
    assert all(item["duplicate"] is True for item in reload_r.json())

    # File-level & field-level metadata
    docs = client.get(f"/api/cases/{cid}/documents").json()
    assert len(docs) == 12
    assert all(d["sha256"] and d["document_type"] and d["ingestion_ts"] for d in docs)

    facts = client.get(f"/api/cases/{cid}/facts").json()
    assert all(f["field_name"] and f["page_or_section"] for f in facts)

    wb = client.get(f"/api/cases/{cid}/workbench").json()
    # 43 Anchor rows & aggregates + 25x expected allotment
    anc = wb["anchor_info"]
    assert len(anc["allocations"]) == 43
    anc_sum = anc["summary"]
    assert anc_sum["total_anchor_shares"] == 3_648_013
    assert anc_sum["total_anchor_value_cr"] == pytest.approx(255.36091, rel=1e-6)
    assert anc_sum["qib_anchor_share_pct"] == 60.0
    assert anc_sum["domestic_mf_shares"] == 2_105_565
    assert round(anc_sum["domestic_mf_pct"], 2) == 57.72
    assert anc_sum["domestic_mf_houses"] == 12
    assert anc_sum["domestic_mf_schemes"] == 25
    assert anc_sum["life_insurance_shares"] == 285_810
    assert round(anc_sum["life_insurance_pct"], 2) == 7.83
    assert anc_sum["life_insurance_companies"] == 4
    assert anc_sum["life_insurance_schemes"] == 9
    assert anc_sum["top5_concentration_pct"] > 0
    assert anc_sum["top10_concentration_pct"] > anc_sum["top5_concentration_pct"]
    exp = anc_sum["expected_25x_allotment"]
    assert exp["is_expected"] is True
    assert exp["expected_allotment_cr"] == pytest.approx(23.80, rel=1e-6)
    assert round(exp["expected_shares"], 0) == 340_000
    assert round(exp["expected_post_issue_bank_holding_pct"], 2) == 0.59

    # Q1 FY27 non-annualised stub guard (91 days; Rev 360.08M, PAT -177.37M, EPS -3.20; no positive P/E)
    q1 = next(p for p in wb["financial_periods"] if p["period"] == "3M ended June 30, 2026 [Stub]")
    assert q1["months"] == 3
    assert q1["days_in_period"] == 91.0
    assert q1["is_annualised"] is False
    assert q1["revenue"] == pytest.approx(360.08, rel=1e-4)
    assert q1["pat"] == pytest.approx(-177.37, rel=1e-4)
    assert q1["diluted_eps"] == pytest.approx(-3.20, rel=1e-4)

    # SME mode routing reflected in workbench policy_report
    sme_r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": "SME"},
    )
    assert sme_r.status_code == 200
    wb_sme = client.get(f"/api/cases/{cid}/workbench").json()
    assert wb_sme["policy_report"]["issue_mode"] == "SME"
    assert "SME IPO Committee" in wb_sme["policy_report"]["approval_routing"]["recommending_committee"]

    # Frontend Tabs 3 & 4 expose anchor book, Q1 stub guard, Mainboard/SME limits & routing
    tab3_src = (ROOT / "frontend/src/components/tabs/EvidenceInspectorTab.tsx").read_text(encoding="utf-8")
    assert "Anchor Book (" in tab3_src and "Financial Stub Guard (" in tab3_src
    assert "NO STUB ANNUALISATION" in tab3_src
    tab4_src = (ROOT / "frontend/src/components/tabs/PolicyMatrixTab.tsx").read_text(encoding="utf-8")
    assert "Regulatory (BR Act Sec 19(2)" in tab4_src
    assert "Stop-Loss" in tab4_src and "Approval Routing" in tab4_src


def test_phase5_readme_technical_note_and_evaluation_report_compliance():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "usecase 2_IPO Working Note/" in readme
    assert "backend/app/builders/" in readme
    assert "uvicorn backend.app.main:app" in readme
    assert "npm run dev" in readme
    assert "templates/" not in readme
    # Verified Tonbo EBITDA margins (old 18.2% -> 14.6% error removed)
    assert "18.2%" not in readme and "14.6%" not in readme
    for ebitda_pct in ("26.23%", "29.65%", "28.85%", "(36.21)%"):
        assert ebitda_pct in readme

    tech = (ROOT / "docs/TECHNICAL_NOTE.md").read_text(encoding="utf-8")
    for expected in (
        "Six-Tier",
        "rapidocr-onnxruntime",
        "CalcResult",
        "RBAC",
        "AuditEvent",
        "Productionisation Roadmap",
    ):
        assert expected in tech

    ev_rep = (ROOT / "docs/EVALUATION_REPORT.md").read_text(encoding="utf-8")
    criteria_weights = [
        ("Extraction Accuracy", "20%", ">= 95%"),
        ("Numerical Accuracy", "20%", "100%"),
        ("Source Traceability", "15%", "100%"),
        ("Policy Compliance", "15%", None),
        ("Output Completeness", "10%", ">= 90%"),
        ("Productivity", "10%", ">= 60% time reduction"),
        ("Usability & Auditability", "10%", None),
    ]
    total_w = 0
    for name, w, target in criteria_weights:
        assert name in ev_rep
        assert w in ev_rep
        total_w += int(w.rstrip("%"))
        if target:
            assert target in ev_rep
    assert total_w == 100

    # Latency, Failure Cases & Known Limitations covered; zero unmeasured pass-rate claims
    assert "Latency" in ev_rep
    assert "Failure Cases" in ev_rep
    assert "Known Limitations" in ev_rep
    assert "Not yet measured (to be filled after user's manual run)" in ev_rep
    assert not re.search(r"\b\d+\s*/\s*\d+\s+passed\b", ev_rep, re.I)
