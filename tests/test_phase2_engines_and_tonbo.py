"""PHASE 2 GATE: Deterministic Math & Guards, Expanded Mainboard/SME Policy Engine,
Real Tonbo Field & 43-Row Anchor Extraction, and Four Conflict Groups Surfacing."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core import config
from backend.app.core.enums import PolicyResult
from backend.app.engines.calc_financials import (
    FLAG_BASIS_DISCREPANCY,
    FLAG_NEGATIVE_DENOMINATOR,
    FLAG_NEGATIVE_PAT,
    FLAG_NON_ANNUALISED,
    FLAG_NON_COMPARABLE_PERIOD,
    FLAG_STUB_PERIOD,
    PeriodFinancials,
    analyze_financials,
    pat_in_cr,
    pat_margin,
    pat_margin_total_income,
    roe,
    roe_average_nw,
)
from backend.app.engines.calc_valuation import (
    FLAG_NEGATIVE_EPS,
    FLAG_NON_ANNUALISED_EPS,
    PeerMultiple,
    ValuationInputs,
    analyze_valuation,
    implied_pe,
    implied_pe_from_eps,
)
from backend.app.engines.policy_engine import (
    PolicyEvalRequest,
    evaluate_policy,
)
from backend.app.ingestion.anchor_extractor import parse_anchor_intimation_pdf
from backend.app.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return TestClient(create_app("sqlite://"))


def _tonbo_periods() -> list[PeriodFinancials]:
    return [
        PeriodFinancials(
            period="FY24", months=12, days_in_period=365.0, is_annualised=True,
            revenue=4281.89, other_income=37.07, total_income=4318.96,
            ebitda=1123.24, ebit=989.29, pat=685.43, operating_cash_flow=783.33,
            total_debt=963.58, cash_and_equivalents=1156.73, shareholders_equity=2301.30,
            trade_receivables=936.43, inventory=1116.86, trade_payables=203.45, cogs=2199.30,
            basic_eps=62.61, diluted_eps=13.63,
        ),
        PeriodFinancials(
            period="FY25", months=12, days_in_period=365.0, is_annualised=True,
            revenue=4690.80, other_income=53.10, total_income=4743.90,
            ebitda=1390.64, ebit=1124.73, pat=727.57, operating_cash_flow=-1361.19,
            total_debt=781.35, cash_and_equivalents=1019.24, shareholders_equity=4901.38,
            average_shareholders_equity=(2301.30 + 4901.38) / 2.0,
            trade_receivables=2103.12, inventory=1111.44, trade_payables=211.45, cogs=2046.11,
            basic_eps=13.38, diluted_eps=12.70,
        ),
        PeriodFinancials(
            period="FY26", months=12, days_in_period=365.0, is_annualised=True,
            revenue=3626.48, other_income=72.91, total_income=3699.39,
            ebitda=1046.18, ebit=732.83, pat=508.80, operating_cash_flow=-632.16,
            total_debt=1160.64, cash_and_equivalents=386.32, shareholders_equity=5531.59,
            average_shareholders_equity=(4901.38 + 5531.59) / 2.0,
            trade_receivables=2116.63, inventory=2194.85, trade_payables=334.43, cogs=1775.23,
            basic_eps=9.19, diluted_eps=8.88,
        ),
        PeriodFinancials(
            period="3M ended June 30, 2026 [Stub]", months=3, days_in_period=91.0, is_annualised=False,
            revenue=360.08, other_income=13.16, total_income=373.24,
            ebitda=-130.37, ebit=-214.28, pat=-177.37, operating_cash_flow=-146.83,
            total_debt=1297.16, cash_and_equivalents=287.74, shareholders_equity=5385.37,
            average_shareholders_equity=(5531.59 + 5385.37) / 2.0,
            trade_receivables=968.53, inventory=3196.33, trade_payables=463.11, cogs=224.30,
            basic_eps=-3.20, diluted_eps=-3.20,
        ),
    ]


def test_phase2_deterministic_math_stub_guards_and_discrepancies():
    periods = _tonbo_periods()
    rep = analyze_financials(periods)
    by_p = {p.period: p for p in rep.periods}

    # Unrounded values & basis preservation on FY26
    fy26 = by_p["FY26"]
    assert fy26.pat_margin.unrounded_value == pytest.approx((508.80 / 3626.48) * 100.0, rel=1e-12)
    assert fy26.pat_margin.rounded(2) == 14.03
    assert fy26.pat_margin_total_income.unrounded_value == pytest.approx((508.80 / 3699.39) * 100.0, rel=1e-12)
    assert fy26.pat_margin_total_income.rounded(2) == 13.75
    assert fy26.roe.rounded(2) == 9.20
    assert fy26.roe_average_nw.rounded(2) == 9.75

    # Stub period (3M ended June 30, 2026 [Stub], 91 days, non-annualised)
    stub = by_p["3M ended June 30, 2026 [Stub]"]
    assert FLAG_STUB_PERIOD in stub.ebitda_margin.flags
    assert FLAG_NON_ANNUALISED in stub.ebitda_margin.flags
    assert FLAG_NEGATIVE_PAT in stub.pat_margin.flags
    assert stub.working_capital["receivable_days"].inputs["days_in_period"] == 91.0
    assert FLAG_NON_COMPARABLE_PERIOD in rep.transitions[-1].revenue_growth.flags
    assert rep.transitions[-1].revenue_growth.unrounded_value is None

    # Q1 FY27 loss unrounded -17.737 Cr -> -17.74 Cr (preserving -17.73 reference rounding difference)
    loss_cr = pat_in_cr(periods[-1])
    assert loss_cr.unrounded_value == pytest.approx(-17.737, rel=1e-12)
    assert loss_cr.rounded(2) == -17.74
    assert loss_cr.display_unit == "INR Cr"
    assert FLAG_BASIS_DISCREPANCY in rep.all_flags
    disc_kinds = {d["kind"] for d in rep.discrepancies}
    assert {"PAT_MARGIN_BASIS", "NET_WORTH_BASIS", "STUB_LOSS_ROUNDING"} <= disc_kinds

    # Negative EPS / Stub P/E guards: NEVER compute positive P/E from Rs (3.20) or PAT Rs (177.37)M
    pe_neg_pat = implied_pe(40097.47, -177.37, label="Q1_FY27", is_stub=True)
    assert pe_neg_pat.unrounded_value is None
    assert FLAG_NEGATIVE_DENOMINATOR in pe_neg_pat.flags
    assert FLAG_STUB_PERIOD in pe_neg_pat.flags

    pe_neg_eps = implied_pe_from_eps(700.0, -3.20, label="Q1_FY27", is_stub=True)
    assert pe_neg_eps.unrounded_value is None
    assert FLAG_NEGATIVE_EPS in pe_neg_eps.flags
    assert FLAG_NON_ANNUALISED_EPS in pe_neg_eps.flags

    # Valuation: OFS 852.09 / 809.48 vs 852.18 / 809.57, RHP P/E 78.83 / 74.89 vs 78.81 / 74.87, Peer Avg 81.62x
    peers = [
        PeerMultiple(name="Paras Defence and Space Technologies Limited", pe=117.74, ronw_pct=None),
        PeerMultiple(name="Data Patterns (India) Limited", pe=87.29, ronw_pct=17.00),
        PeerMultiple(name="Astra Microwave Products Limited", pe=83.92, ronw_pct=None),
        PeerMultiple(name="Zen Technologies Limited", pe=73.44, ronw_pct=None),
        PeerMultiple(name="Bharat Electronics Limited", pe=45.70, ronw_pct=None),
    ]
    val_rep = analyze_valuation(
        ValuationInputs(
            price_floor=665.0,
            price_cap=700.0,
            post_issue_shares_mn=57.2821,
            ofs_shares=12_174_046,
            employee_discount_per_share=65.0,
            employee_reserved_shares=14_000,
            advertised_ofs_cr_floor=809.48,
            advertised_ofs_cr_cap=852.09,
            pat_mn=508.80,
            ebitda_mn=1046.18,
            net_worth_mn=5531.59,
            total_debt_mn=1160.64,
            cash_mn=386.32,
            financial_period="FY26",
            diluted_eps=8.88,
            reference_pe_floor=74.87,
            reference_pe_cap=78.81,
            peers=peers,
        )
    )
    assert val_rep.cap.market_cap_cr.rounded(2) == 4009.75
    assert val_rep.cap.pe_diluted_eps.rounded(2) == 78.83
    assert val_rep.floor.pe_diluted_eps.rounded(2) == 74.89
    assert val_rep.cap.pe.rounded(2) == 78.81
    assert val_rep.floor.pe.rounded(2) == 74.87
    assert val_rep.cap.ofs_gross_cr.rounded(2) == 852.18
    assert val_rep.cap.ofs_net_cr.rounded(2) == 852.09
    assert val_rep.floor.ofs_gross_cr.rounded(2) == 809.57
    assert val_rep.floor.ofs_net_cr.rounded(2) == 809.48
    assert val_rep.narrow_peers.pe["mean"].rounded(2) == 81.62
    assert val_rep.narrow_peers.pe["median"].rounded(2) == 83.92
    v_kinds = {d["kind"] for d in val_rep.discrepancies}
    assert {"OFS_SIZE_BASIS", "PE_EPS_BASIS", "PEER_MEAN_VS_MEDIAN"} <= v_kinds


def test_phase2_expanded_policy_mainboard_sme_regulatory_and_qualitative():
    # Mainboard Tonbo policy evaluation with Regulatory, Internal, Stop-Loss/MAT, Qualitative, and Routing
    mb_req = PolicyEvalRequest(
        issue_mode="MAINBOARD",
        evaluate_extended_policy=True,
        credit_rating="Crisil BBB+",
        rating_outlook="Stable",
        post_issue_market_cap_cr=4009.75,
        pat_last_3_fys=[685.43, 727.57, 508.80],
        post_issue_free_float_pct=21.2528,
        bank_post_issue_holding_pct=0.5936,
        industry_group_allotment_cr=23.80,
        stop_loss_trigger_pct=5.0,
        stop_loss_armed=True,
        acquisition_price=700.0,
        current_stop_loss_utilization_pct=82.0,
        proposed_bid_cr=595.0,
        expected_allotment_cr=23.80,
        investee_paid_up_capital_cr=11.45642,
        allotted_face_value_cr=0.068,
        bank_paid_up_capital_reserves_cr=19973.0,
        bank_tier1_tier2_capital_cr=21708.57,
        bank_net_worth_cr=19626.95,
        existing_cme_total_cr=902.71,
        existing_mainboard_ipo_cr=0.0,
        track_record_years=22.8,
        has_material_legal_cases=True,
        legal_cases_summary="Singapore High Court civil suit (RHP p. 448) vs Reference 'No Deviation'",
        has_default_last_5y=False,
        has_conflict_of_interest=False,
        is_rbi_defaulter=False,
        listed_on_registered_exchange=True,
    )
    rep = evaluate_policy(mb_req)
    assert rep.issue_mode == "MAINBOARD"
    assert all(r.status == PolicyResult.PASS for r in rep.rules)
    assert rep.overall_status == PolicyResult.MANUAL_REVIEW
    assert rep.overall_status_label == "Manual Review"
    assert "QUAL_2_LEGAL_CASES" in rep.manual_review_rules

    reg_by = {c.limit_name: c for c in rep.regulatory_checks}
    assert reg_by["statutory_br_act_sec_19_2_30pct"].limit_cr == pytest.approx(11.45642 * 0.30, rel=1e-6)
    assert reg_by["regulatory_aggregate_cme_40pct"].limit_cr == pytest.approx(19973.0 * 0.40, rel=1e-6)
    assert reg_by["regulatory_direct_equity_cme_20pct"].limit_cr == pytest.approx(19973.0 * 0.20, rel=1e-6)
    assert reg_by["regulatory_single_borrower_10pct"].limit_cr == pytest.approx(21708.57 * 0.10, rel=1e-6)
    assert reg_by["regulatory_group_borrower_15pct"].limit_cr == pytest.approx(21708.57 * 0.15, rel=1e-6)

    int_by = {c.limit_name: c for c in rep.internal_limit_checks}
    assert int_by["internal_mainboard_single_scrip_10pct_nw"].limit_cr == pytest.approx(19626.95 * 0.10, rel=1e-6)
    assert int_by["internal_mainboard_aggregate_15pct_nw"].limit_cr == pytest.approx(19626.95 * 0.15, rel=1e-6)

    assert rep.stop_loss_monitoring["stop_loss_buffer_per_share"] == pytest.approx(35.0)
    assert rep.stop_loss_monitoring["stop_loss_trigger_price"] == pytest.approx(665.0)
    assert rep.stop_loss_monitoring["mat_triggered"] is True
    assert rep.approval_routing["deviation_required"] is True
    assert "IPO Committee" in rep.approval_routing["routing_summary"]
    assert "CFO" in rep.approval_routing["routing_summary"]
    assert "two Investment Committee" in rep.approval_routing["alternate_authority"]

    # Tech-led 2-year Mainboard profitability option
    tech_req = mb_req.model_copy(update={
        "is_tech_led": True,
        "pat_last_3_fys": [727.57, 508.80],
        "has_material_legal_cases": False,
        "current_stop_loss_utilization_pct": 0.0,
    })
    tech_rep = evaluate_policy(tech_req)
    assert tech_rep.overall_status == PolicyResult.PASS
    assert tech_rep.overall_status_label == "Compliant"

    # SME mode switching: 1.5% Net Worth limit, >= 20% free float, < 5% Bank holding, 2-yr profitability
    sme_req = PolicyEvalRequest(
        issue_mode="SME",
        evaluate_extended_policy=True,
        pat_last_3_fys=[120.0, 180.0],
        post_issue_free_float_pct=22.0,
        bank_post_issue_holding_pct=3.5,
        stop_loss_trigger_pct=5.0,
        stop_loss_armed=True,
        acquisition_price=150.0,
        proposed_bid_cr=50.0,
        bank_net_worth_cr=19626.95,
        track_record_years=3.0,
        has_material_legal_cases=False,
        has_default_last_5y=False,
        has_conflict_of_interest=False,
        is_rbi_defaulter=False,
        listed_on_registered_exchange=True,
    )
    sme_rep = evaluate_policy(sme_req)
    assert sme_rep.overall_status == PolicyResult.PASS
    sme_int = {c.limit_name: c for c in sme_rep.internal_limit_checks}
    assert sme_int["internal_sme_ipo_1_5pct_nw"].limit_cr == pytest.approx(19626.95 * 0.015, rel=1e-6)
    assert "20.0%" in sme_rep.rules[3].threshold_display
    assert "5.0%" in sme_rep.rules[4].threshold_display
    assert "SME IPO Committee" in sme_rep.approval_routing["recommending_committee"]


def test_phase2_anchor_43_rows_extraction():
    pdf_path = Path("usecase 2_IPO Working Note/02_Public_Input_Data/Anchor Intimation Letter.pdf")
    summary = parse_anchor_intimation_pdf(pdf_path)
    assert summary.investor_count == 43
    assert len(summary.allocations) == 43
    assert summary.total_anchor_shares == 3_648_013
    assert summary.allocation_price_inr == pytest.approx(700.0)
    assert summary.total_anchor_value_inr == pytest.approx(2_553_609_100.0)
    assert summary.total_anchor_value_cr == pytest.approx(255.36091)
    assert summary.domestic_mf_shares == 2_105_565
    assert summary.domestic_mf_pct == pytest.approx((2_105_565 / 3_648_013) * 100.0, rel=1e-6)
    assert round(summary.domestic_mf_pct, 2) == 57.72
    assert summary.domestic_mf_houses == 12
    assert summary.domestic_mf_schemes == 25
    assert summary.life_insurance_shares == 285_810
    assert round(summary.life_insurance_pct, 2) == 7.83
    assert summary.life_insurance_companies == 4
    assert summary.life_insurance_schemes == 9
    assert summary.top5_concentration_pct > summary.domestic_mf_pct * 0.4
    assert summary.top10_concentration_pct > summary.top5_concentration_pct

    exp = summary.expected_25x_allotment
    assert exp["is_expected"] is True
    assert exp["expected_allotment_cr"] == pytest.approx(23.80)
    assert exp["expected_shares"] == pytest.approx(340_000.0)
    assert round(exp["expected_post_issue_bank_holding_pct"], 2) == 0.59


def test_phase2_clean_tonbo_end_to_end_extraction_conflicts_and_workbench(client):
    cid = client.post(
        "/api/cases",
        json={"name": "Tonbo Imaging India Limited — Mainboard IPO", "issuer": "Tonbo Imaging India Limited"},
    ).json()["id"]

    load_r = client.post(f"/api/cases/{cid}/load-tonbo-case")
    assert load_r.status_code == 200
    assert len(load_r.json()) == 12

    scan_r = client.post(f"/api/cases/{cid}/conflicts/scan")
    assert scan_r.status_code == 200
    excs = client.get(f"/api/cases/{cid}/exceptions").json()
    groups = {e.get("details", {}).get("conflict_group") for e in excs if e.get("details")}
    assert {
        "GROUP_1_CME_EXPOSURE",
        "GROUP_2_PE_PAT_MARGIN_OFS_STUB",
        "GROUP_3_LEGAL_VS_NO_DEVIATION",
        "GROUP_4_PEER_RONW_BOARD_ROLES",
    } <= groups

    facts = client.get(f"/api/cases/{cid}/facts").json()
    fact_fields = {f["field"] for f in facts}
    assert {
        "issuer_name", "price_band_floor", "price_band_cap", "ofs_shares", "ofs_size",
        "revenue_from_operations", "ebitda", "pat", "shareholders_equity",
        "peer_multiples", "anchor_book_summary", "credit_rating", "cme_existing_exposure_cr",
        "board_of_directors", "legal_disclosures",
    } <= fact_fields

    # Run deterministic pipeline and verify workbench analytics
    run_r = client.post(f"/api/cases/{cid}/pipeline/run", json={"llm_provider": "deterministic"})
    assert run_r.status_code == 200

    wb = client.get(f"/api/cases/{cid}/workbench").json()
    assert wb["is_synthetic_fixture"] is False
    assert wb["issue_params"]["price_band_floor"]["value"] == 665.0
    assert wb["issue_params"]["price_band_cap"]["value"] == 700.0
    assert len(wb["anchor_info"]["allocations"]) == 43
    assert wb["anchor_info"]["summary"]["total_anchor_shares"] == 3_648_013
    assert wb["valuation_report"]["cap"]["market_cap_cr"]["unrounded_value"] == pytest.approx(4009.747, rel=1e-6)
    assert wb["valuation_report"]["narrow_peers"]["pe"]["mean"]["unrounded_value"] == pytest.approx(81.618, rel=1e-6)
    assert wb["policy_report"]["overall_status"] == "MANUAL_REVIEW"

    # Corrected Board roles in entity graph
    graph = client.get(f"/api/cases/{cid}/graph").json()["graph"]
    roles = {n["label"]: n.get("role") for n in graph["nodes"] if n.get("kind") == "Director"}
    assert roles.get("Sonal Shrivastava") == "Chairperson and Independent Director"
    assert roles.get("Cecilia D'Souza") == "Promoter, Executive Director and Chief Commercial Officer"
    assert roles.get("Amit Dilip Shah") == "Nominee Director"
    assert roles.get("Sai Ram Edara") == "Nominee Director"
    assert roles.get("Mathew Cyriac") == "Nominee Director"
