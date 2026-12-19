"""PHASE 3 GATE: LangGraph 10-Agent Pipeline, Real Tonbo Wiring, Policy Routing, Forensic Graph, Bear & Blind Auditor."""
from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from backend.app.agents.auditor_chair import audit_pending_claims
from backend.app.agents.contracts import DraftClaimSpec, persist_draft_claim
from backend.app.core import config
from backend.app.core.enums import ClaimStatus, ClaimTag, PolicyResult
from backend.app.main import create_app
from backend.app.schemas.claims import CalcLineage, Citation
from backend.app.services import claim_service


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return create_app("sqlite://")


@pytest.fixture()
def client(app):
    return TestClient(app)


def _create_and_load_clean_tonbo(client: TestClient) -> str:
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
    return cid


def test_phase3_clean_tonbo_pipeline_anchor_financial_valuation_and_guards(client):
    cid = _create_and_load_clean_tonbo(client)

    run_r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": "MAINBOARD"},
    )
    assert run_r.status_code == 200, run_r.text
    body = run_r.json()

    # All 10 agents + Bear + Chair ran cleanly with zero failed or escalated claims
    for node in (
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
        assert node in body["trace"]

    assert body["claims_summary"]["FAILED"] == 0
    assert body["claims_summary"]["ESCALATED"] == 0
    assert body["claims_summary"]["VERIFIED"] >= 25

    claims = client.get(f"/api/cases/{cid}/claims").json()
    by_key = {c["metric_key"]: c for c in claims if c.get("metric_key")}

    # Zero synthetic bleed on clean Tonbo path
    combined = json.dumps(body) + json.dumps(claims)
    for syn in ("CRISIL A+", "2850.0", "DataPatterns", "Arvind Lakshmikumar", "Tonbo_RHP_fixture.pdf"):
        assert syn not in combined

    # Provenance labels present on every claim
    assert all(c.get("provenance_label") in {"[Verified Fact]", "[System Calculation]", "[AI Narrative]"} for c in claims)

    # Anchor 43 rows + 25x expected allotment
    assert by_key["anchor_total_value_cr"]["value"] == pytest.approx(255.36091, rel=1e-6)
    assert round(by_key["anchor_domestic_mf_pct"]["value"], 2) == 57.72
    assert "12 MFs / 25 schemes" in by_key["anchor_domestic_mf_pct"]["statement"]
    assert round(by_key["anchor_life_insurance_pct"]["value"], 2) == 7.83
    assert "4 insurers / 9 schemes" in by_key["anchor_life_insurance_pct"]["statement"]
    assert by_key["anchor_top5_concentration_pct"]["value"] > 20.0
    assert by_key["anchor_top10_concentration_pct"]["value"] > by_key["anchor_top5_concentration_pct"]["value"]
    assert round(by_key["expected_25x_bank_holding_pct"]["value"], 2) == 0.59
    assert "EXPECTED" in by_key["expected_25x_bank_holding_pct"]["statement"]
    assert "23.80 Cr" in by_key["expected_25x_bank_holding_pct"]["statement"]

    # Financial dual-basis preservation + Q1 FY27 non-annualised 91-day stub
    assert round(by_key["pat_margin_FY26"]["value"], 2) == 14.03
    assert round(by_key["pat_margin_total_income_FY26"]["value"], 2) == 13.75
    assert round(by_key["roe_FY26"]["value"], 2) == 9.20
    assert round(by_key["roe_average_nw_FY26"]["value"], 2) == 9.75
    stub_loss = by_key["stub_pat_cr_3M ended June 30, 2026 [Stub]"]
    assert stub_loss["value"] == pytest.approx(-17.737, rel=1e-6)
    assert "NON-annualised" in stub_loss["statement"]
    assert "-17.74 Cr" in stub_loss["statement"] and "-17.73 Cr" in stub_loss["statement"]

    # Valuation preservation & negative-EPS/stub P/E guard
    assert by_key["cap_market_cap_cr"]["value"] == pytest.approx(4009.747, rel=1e-6)
    assert round(by_key["cap_pe_diluted_eps"]["value"], 2) == 78.83
    assert round(by_key["floor_pe_diluted_eps"]["value"], 2) == 74.89
    assert round(by_key["cap_pe"]["value"], 2) == 78.81
    assert round(by_key["floor_pe"]["value"], 2) == 74.87
    assert round(by_key["ofs_gross_cap_cr"]["value"], 2) == 852.18
    assert round(by_key["cap_ofs_net_cr"]["value"], 2) == 852.09
    assert round(by_key["peer_mean_pe"]["value"], 2) == 81.62

    guarded_stub = by_key["guarded_stub_pe_3M ended June 30, 2026 [Stub]"]
    assert guarded_stub["value"] is None
    assert "NEGATIVE_EPS" in guarded_stub["calc_lineage"]["flags"]
    assert "NON_ANNUALISED_EPS" in guarded_stub["calc_lineage"]["flags"]
    assert "STUB_PERIOD" in guarded_stub["calc_lineage"]["flags"]

    # Board roles & Peer RoNW (RHP p. 141)
    assert "Sonal Shrivastava (Chairperson and Independent Director)" in by_key["board_of_directors"]["statement"]
    assert "Cecilia D'Souza (Promoter, Executive Director and Chief Commercial Officer)" in by_key["board_of_directors"]["statement"]
    assert "Data Patterns (India) Limited (P/E 87.29x, RoNW 17.0)" in by_key["peer_multiples"]["statement"]
    assert "Bharat Electronics Limited (P/E 45.7x, RoNW NA)" in by_key["peer_multiples"]["statement"]


def test_phase3_policy_mode_routing_limits_conflicts_and_non_overwrite(client):
    cid = _create_and_load_clean_tonbo(client)

    run_r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": "MAINBOARD"},
    )
    assert run_r.status_code == 200
    pol = run_r.json()["policy_report"]
    assert pol["issue_mode"] == "MAINBOARD"
    assert pol["overall_status"] == PolicyResult.MANUAL_REVIEW.value
    assert pol["overall_status_label"] == "Manual Review"
    assert "QUAL_2_LEGAL_CASES" in pol["manual_review_rules"]

    reg_by = {c["limit_name"]: c for c in pol["regulatory_checks"]}
    assert reg_by["statutory_br_act_sec_19_2_30pct"]["status_label"] == "Compliant"
    assert reg_by["regulatory_aggregate_cme_40pct"]["limit_cr"] == pytest.approx(19973.0 * 0.40, rel=1e-6)
    assert reg_by["regulatory_aggregate_cme_40pct"]["status_label"] == "Manual Review"
    assert reg_by["regulatory_direct_equity_cme_20pct"]["limit_cr"] == pytest.approx(19973.0 * 0.20, rel=1e-6)
    assert reg_by["regulatory_single_borrower_10pct"]["limit_cr"] == pytest.approx(21708.57 * 0.10, rel=1e-6)
    assert reg_by["regulatory_group_borrower_15pct"]["limit_cr"] == pytest.approx(21708.57 * 0.15, rel=1e-6)

    int_by = {c["limit_name"]: c for c in pol["internal_limit_checks"]}
    assert int_by["internal_mainboard_single_scrip_10pct_nw"]["limit_cr"] == pytest.approx(19626.95 * 0.10, rel=1e-6)
    assert int_by["internal_mainboard_aggregate_15pct_nw"]["status_label"] == "Manual Review"

    assert pol["stop_loss_monitoring"]["stop_loss_buffer_per_share"] == pytest.approx(35.0)
    assert pol["stop_loss_monitoring"]["mat_utilization_threshold_pct"] == 80.0
    assert "IPO Committee -> CFO" in pol["approval_routing"]["routing_summary"]
    assert "two Investment Committee" in pol["approval_routing"]["alternate_authority"]

    # All 4 conflict groups visible & OPEN
    excs_before = client.get(f"/api/cases/{cid}/exceptions").json()
    open_groups = {e.get("details", {}).get("conflict_group") for e in excs_before if e["status"] == "OPEN"}
    assert {
        "GROUP_1_CME_EXPOSURE",
        "GROUP_2_PE_PAT_MARGIN_OFS_STUB",
        "GROUP_3_LEGAL_VS_NO_DEVIATION",
        "GROUP_4_PEER_RONW_BOARD_ROLES",
    } <= open_groups

    # Snapshot original FactRecords before resolving Group 1 conflict
    facts_before = client.get(f"/api/cases/{cid}/facts").json()
    cme_fact_before = next(f for f in facts_before if f["field"] == "cme_existing_exposure_cr")

    grp1_exc = next(e for e in excs_before if e.get("details", {}).get("conflict_group") == "GROUP_1_CME_EXPOSURE")
    res_r = client.post(
        f"/api/cases/{cid}/exceptions/{grp1_exc['id']}/resolve",
        json={
            "reviewer": "treasury_head",
            "rationale": "Tier 4 Treasury PPTX Rs 902.71 Cr (Sep 30, 2026) governs over Tier 6 reference note.",
            "chosen_value": "902.71",
            "old_value": "2345.66",
            "create_override": True,
        },
    )
    assert res_r.status_code == 200 and res_r.json()["version"] == 2

    # Source FactRecord must NEVER be overwritten; re-running pipeline must NOT reopen resolved conflict
    facts_after = client.get(f"/api/cases/{cid}/facts").json()
    cme_fact_after = next(f for f in facts_after if f["field"] == "cme_existing_exposure_cr")
    assert cme_fact_after == cme_fact_before

    # Route by SME mode and verify Group 1 stays RESOLVED & SME thresholds apply
    sme_r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": "SME"},
    )
    assert sme_r.status_code == 200
    sme_pol = sme_r.json()["policy_report"]
    assert sme_pol["issue_mode"] == "SME"
    sme_int = {c["limit_name"]: c for c in sme_pol["internal_limit_checks"]}
    assert sme_int["internal_sme_ipo_1_5pct_nw"]["limit_cr"] == pytest.approx(19626.95 * 0.015, rel=1e-6)
    assert "20.0%" in sme_pol["rules"][3]["threshold_display"]
    assert "5.0%" in sme_pol["rules"][4]["threshold_display"]
    assert "SME IPO Committee" in sme_pol["approval_routing"]["recommending_committee"]

    excs_after = client.get(f"/api/cases/{cid}/exceptions").json()
    grp1_after = [e for e in excs_after if e.get("details", {}).get("conflict_group") == "GROUP_1_CME_EXPOSURE"]
    assert len(grp1_after) == 1 and grp1_after[0]["status"] == "RESOLVED"


def test_phase3_forensic_graph_bear_dissent_and_blind_auditor_gates(app, client):
    cid = _create_and_load_clean_tonbo(client)
    run_r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": "MAINBOARD"},
    )
    assert run_r.status_code == 200
    body = run_r.json()

    # Zero automated final investment approval or execution
    manifest = body["deliverable_manifest"]
    assert manifest["decision_support_only"] is True
    assert manifest["automated_investment_approval"] is False
    assert len(manifest["unresolved_conflict_groups"]) == 4

    # Entity graph populated with real Tonbo entities & cited litigation nexus
    graph = client.get(f"/api/cases/{cid}/graph").json()
    node_labels = {n.get("label") for n in graph["graph"]["nodes"]}
    assert {
        "Tonbo Imaging India Limited",
        "Kalyanasundaram and Associates",
        "HDFC Bank Limited",
        "Axis Bank Limited",
        "Sonal Shrivastava",
        "Cecilia D'Souza",
        "CEAQ Technologies Pte. Ltd. (CEAQ Singapore)",
        "Harshad Ajit Lahoti (Singapore High Court Suit)",
    } <= node_labels
    assert any(a["rule"] == "INSIDER_AND_COUNTERPARTY_LITIGATION_NEXUS" for a in graph["anomalies"])

    # Bear challenger & verbatim Committee Chair dissent (never averaged)
    assert body["bear_summary"]["bear_price"] is not None
    assert any("profit-to-cash divergence" in r.lower() for r in body["bear_summary"]["ranked_risks"])
    dissents = client.get(f"/api/cases/{cid}/dissent").json()
    assert len(dissents) >= 4
    topics = {d["topic"] for d in dissents}
    assert any("Earnings Quality" in t for t in topics)
    assert any("Governance & Exposure Conflicts" in t for t in topics)

    # Blind Auditor Check 1/2/3/4 unit verification
    with app.state.session_factory() as db:
        # 1. Sole Tier 6 Reference Note citation -> Check 1 fails
        c_t6 = persist_draft_claim(
            db, cid,
            DraftClaimSpec(
                owner_agent="agent_02_extractor",
                statement="Tier 6 reference claim",
                claim_type=ClaimTag.EXTRACTED,
                citations=[Citation(source_file="Tonbo imaging India limited.docx", page_number=1, raw_excerpt="No Deviation", confidence_score=0.5)],
            ),
        )
        # 2. Positive P/E computed from negative stub EPS -> Check 2 fails
        c_neg_pe = persist_draft_claim(
            db, cid,
            DraftClaimSpec(
                owner_agent="agent_04_valuation",
                statement="Invalid positive P/E on stub loss",
                claim_type=ClaimTag.CALCULATED,
                value=10.0,
                citations=[Citation(source_file="pipeline_input", section_id="VAL", raw_excerpt="EPS -3.20", confidence_score=0.8)],
                calc_lineage=CalcLineage(
                    formula="abs(price_per_share / diluted_eps)",
                    inputs={"price_per_share": 32.0, "diluted_eps": -3.20},
                    unit="x",
                    period="Q1_FY27",
                    unrounded_value=10.0,
                    flags=["NEGATIVE_EPS", "STUB_PERIOD"],
                ),
                metric_key="invalid_stub_pe",
            ),
        )
        # 3. Provenance label mismatch & auto-approval claim -> Check 4 fails
        c_auto = persist_draft_claim(
            db, cid,
            DraftClaimSpec(
                owner_agent="agent_05_policy",
                statement="FINAL INVESTMENT APPROVAL GRANTED automatically",
                claim_type=ClaimTag.AI_SYNTHESIS,
                citations=[Citation(source_file="AU_Investment_Policy", section_id="POLICY", raw_excerpt="approval", confidence_score=0.5)],
                provenance_label="[Verified Fact]",
            ),
        )
        for c in (c_t6, c_neg_pe, c_auto):
            claim_service.submit_for_audit(db, c, actor=c.owner_agent)
        res = audit_pending_claims(db, cid)
        db.commit()
        assert c_t6.id in res["failed"]
        assert c_neg_pe.id in res["failed"]
        assert c_auto.id in res["failed"]
        assert "Tier 6" in (db.get(type(c_t6), c_t6.id).failure_reason or "")
        assert "Check 2" in (db.get(type(c_neg_pe), c_neg_pe.id).failure_reason or "")
        assert "Check 4" in (db.get(type(c_auto), c_auto.id).failure_reason or "")
