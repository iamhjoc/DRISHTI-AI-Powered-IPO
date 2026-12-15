"""GATE 2: Deterministic financial, valuation, and 7-rule AU Bank policy engines + APIs."""
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.app.core.enums import ClaimTag, PolicyResult
from backend.app.engines.calc_financials import (
    FLAG_DIV_BY_ZERO,
    FLAG_MISSING_INPUT,
    FLAG_NEGATIVE_DENOMINATOR,
    FLAG_NEGATIVE_NET_DEBT,
    FLAG_NEGATIVE_PAT,
    FLAG_NON_COMPARABLE_PERIOD,
    FLAG_PROFIT_CASH_DIVERGENCE,
    FLAG_PROXY_REVENUE_FOR_COGS,
    FLAG_STUB_PERIOD,
    PeriodFinancials,
    analyze_financials,
    debt_to_equity,
    ebitda_margin,
    margin_bridge,
    net_debt,
    net_debt_to_ebitda,
    ocf_conversion,
    pat_margin,
    revenue_cagr,
    revenue_growth,
    roce,
    roe,
    working_capital_days,
)
from backend.app.engines.calc_valuation import (
    FLAG_EXCLUDED_NON_POSITIVE_PEER,
    FLAG_NO_VALID_PEERS,
    PeerMultiple,
    ValuationInputs,
    analyze_valuation,
    implied_ev_ebitda,
    implied_pb,
    implied_pe,
    peer_summary,
)
from backend.app.engines.policy_engine import (
    ExposureLimitsInput,
    PolicyEvalRequest,
    ThresholdSource,
    evaluate_exposure_limits,
    evaluate_policy,
)
from backend.app.main import create_app
from backend.app.schemas.claims import Citation, ClaimCreate


@pytest.fixture()
def client():
    return TestClient(create_app("sqlite://"))


def _fy(period, rev, ebitda, ebit, pat, ocf, debt, cash, eq, ar=300.0, inv=200.0, ap=150.0, cogs=1500.0, months=12):
    return PeriodFinancials(
        period=period, months=months, revenue=rev, ebitda=ebitda, ebit=ebit, pat=pat,
        operating_cash_flow=ocf, total_debt=debt, cash_and_equivalents=cash,
        shareholders_equity=eq, trade_receivables=ar, inventory=inv, trade_payables=ap, cogs=cogs,
    )


# ==================== 1. FINANCIAL ENGINE ====================

def test_financial_unrounded_lineage_and_claim_schema_compat():
    p1 = _fy("FY2024", 2616.2, 523.24, 450.0, 310.0, 290.0, 200.0, 350.0, 1400.0)
    p2 = _fy("FY2025", 3370.5, 741.51, 650.0, 445.0, 410.0, 180.0, 420.0, 1845.0)
    rg = revenue_growth(p2, p1)
    expected = ((3370.5 - 2616.2) / 2616.2) * 100.0
    assert rg.unrounded_value == pytest.approx(expected, rel=1e-12)
    assert rg.rounded(2) == round(expected, 2)
    assert rg.unrounded_value != rg.rounded(2)  # unrounded preserved

    # Compatible with ClaimCreate CALCULATED lineage invariant
    claim = ClaimCreate(
        owner_agent="agent_03_financial",
        statement="FY2025 revenue growth was 28.83%",
        claim_type=ClaimTag.CALCULATED,
        value=rg.unrounded_value,
        unit=rg.unit,
        period=rg.period,
        citations=[Citation(source_file="RHP.pdf", page_number=2, raw_excerpt="Revenue...", confidence_score=0.95)],
        calc_lineage=rg.to_lineage(),
    )
    assert claim.calc_lineage.unrounded_value == rg.unrounded_value


def test_financial_edge_cases_div_zero_and_negative_denominators():
    zero_p = _fy("FY2025", 0.0, 0.0, 0.0, 0.0, 10.0, 100.0, 50.0, 0.0)
    zero_ce = zero_p.model_copy(update={"capital_employed": 0.0})
    for res in (
        ebitda_margin(zero_p),
        pat_margin(zero_p),
        roe(zero_p),
        roce(zero_ce),
        debt_to_equity(zero_p),
        net_debt_to_ebitda(zero_p),
        ocf_conversion(zero_p)["ocf_to_pat"],
        revenue_growth(_fy("FY26", 100, 10, 8, 5, 5, 0, 0, 10), zero_p),
        revenue_cagr(zero_p, _fy("FY26", 100, 10, 8, 5, 5, 0, 0, 10), 1.0),
    ):
        assert res.unrounded_value is None
        assert FLAG_DIV_BY_ZERO in res.flags

    neg_den = _fy("FY2025", 1000.0, -50.0, -70.0, -100.0, 20.0, 400.0, 50.0, -200.0)
    neg_ce = neg_den.model_copy(update={"capital_employed": -50.0})
    assert roe(neg_den).unrounded_value is None and FLAG_NEGATIVE_DENOMINATOR in roe(neg_den).flags
    assert roce(neg_ce).unrounded_value is None and FLAG_NEGATIVE_DENOMINATOR in roce(neg_ce).flags
    assert debt_to_equity(neg_den).unrounded_value is None and FLAG_NEGATIVE_DENOMINATOR in debt_to_equity(neg_den).flags
    assert net_debt_to_ebitda(neg_den).unrounded_value is None and FLAG_NEGATIVE_DENOMINATOR in net_debt_to_ebitda(neg_den).flags
    assert ocf_conversion(neg_den)["ocf_to_pat"].unrounded_value is None
    assert FLAG_NEGATIVE_DENOMINATOR in ocf_conversion(neg_den)["ocf_to_pat"].flags

    # Negative PAT over positive revenue yields valid negative margin + flag
    pm = pat_margin(neg_den)
    assert pm.unrounded_value == pytest.approx(-10.0)
    assert FLAG_NEGATIVE_PAT in pm.flags


def test_non_comparable_stub_periods_and_profit_cash_divergence():
    fy25 = _fy("FY2025", 3370.5, 741.51, 650.0, 445.0, 410.0, 180.0, 420.0, 1845.0, months=12)
    stub_9m = _fy("9MFY2026", 2800.0, 600.0, 520.0, 350.0, -40.0, 150.0, 300.0, 2195.0, months=9)

    rg = revenue_growth(stub_9m, fy25)
    assert rg.unrounded_value is None
    assert FLAG_NON_COMPARABLE_PERIOD in rg.flags

    cagr = revenue_cagr(fy25, stub_9m, 0.75)
    assert cagr.unrounded_value is None and FLAG_NON_COMPARABLE_PERIOD in cagr.flags

    mb = margin_bridge(stub_9m, fy25)
    assert FLAG_NON_COMPARABLE_PERIOD in mb["ebitda_margin_change_bps"].flags

    assert FLAG_STUB_PERIOD in roe(stub_9m).flags
    assert FLAG_NEGATIVE_NET_DEBT in net_debt(fy25).flags

    ocf_res = ocf_conversion(stub_9m)["ocf_to_pat"]
    assert FLAG_PROFIT_CASH_DIVERGENCE in ocf_res.flags
    assert ocf_res.unrounded_value < 0.0


def test_working_capital_days_and_full_financial_report():
    p_no_cogs = _fy("FY2025", 3650.0, 700.0, 600.0, 400.0, 380.0, 100.0, 50.0, 1500.0,
                    ar=365.0, inv=200.0, ap=100.0, cogs=None)
    wc = working_capital_days(p_no_cogs)
    assert wc["receivable_days"].unrounded_value == pytest.approx(36.5)
    assert FLAG_PROXY_REVENUE_FOR_COGS in wc["inventory_days"].flags
    assert wc["net_working_capital_days"].unrounded_value == pytest.approx((365.0 + 200.0 - 100.0) / 3650.0 * 365.0)

    periods = [
        _fy("FY2023", 2140.8, 380.0, 320.0, 210.0, 190.0, 250.0, 100.0, 1100.0),
        _fy("FY2024", 2616.2, 523.24, 450.0, 310.0, 290.0, 200.0, 350.0, 1400.0),
        _fy("FY2025", 3370.5, 741.51, 650.0, 445.0, 410.0, 180.0, 420.0, 1845.0),
    ]
    report = analyze_financials(periods)
    assert len(report.periods) == 3
    assert len(report.transitions) == 2
    expected_cagr = ((3370.5 / 2140.8) ** 0.5 - 1.0) * 100.0
    assert report.revenue_cagr.unrounded_value == pytest.approx(expected_cagr, rel=1e-12)


# ==================== 2. VALUATION ENGINE ====================

def test_valuation_floor_cap_peers_and_sensitivity():
    peers = [
        PeerMultiple(name="DataPatterns", peer_group="narrow", pe=48.0, pb=8.5, ev_ebitda=32.0),
        PeerMultiple(name="ParasDefence", peer_group="narrow", pe=56.0, pb=7.5, ev_ebitda=36.0),
        PeerMultiple(name="ZenTech", peer_group="narrow", pe=52.0, pb=9.5, ev_ebitda=34.0),
        PeerMultiple(name="LossMaker", peer_group="narrow", pe=-12.0, pb=3.0, ev_ebitda=-5.0),
        PeerMultiple(name="BEL", peer_group="broad", pe=42.0, pb=10.0, ev_ebitda=28.0),
        PeerMultiple(name="HAL", peer_group="broad", pe=38.0, pb=9.0, ev_ebitda=26.0),
    ]
    inp = ValuationInputs(
        price_floor=455.0,
        price_cap=480.0,
        pre_issue_shares_mn=50.0,
        fresh_issue_size_mn=4500.0,
        pat_mn=445.0,
        ebitda_mn=741.51,
        pre_issue_net_worth_mn=1845.0,
        total_debt_mn=180.0,
        cash_mn=420.0,
        peers=peers,
    )
    rep = analyze_valuation(inp)

    cap_shares = 50.0 + (4500.0 / 480.0)
    cap_mc_mn = 480.0 * cap_shares
    assert rep.cap.market_cap_mn.unrounded_value == pytest.approx(cap_mc_mn, rel=1e-12)
    assert rep.cap.market_cap_cr.unrounded_value == pytest.approx(cap_mc_mn / 10.0, rel=1e-12)
    assert rep.cap.enterprise_value_mn.unrounded_value == pytest.approx(cap_mc_mn + 180.0 - 420.0, rel=1e-12)
    assert rep.cap.pe.unrounded_value == pytest.approx(cap_mc_mn / 445.0, rel=1e-12)
    assert rep.cap.pb.unrounded_value == pytest.approx(cap_mc_mn / (1845.0 + 4500.0), rel=1e-12)

    # LossMaker excluded from P/E and EV/EBITDA with explicit flag
    assert rep.narrow_peers.pe["median"].unrounded_value == pytest.approx(52.0)
    assert FLAG_EXCLUDED_NON_POSITIVE_PEER in rep.narrow_peers.pe["median"].flags
    assert rep.broad_peers.pe["median"].unrounded_value == pytest.approx(40.0)

    # Implied price from narrow P/E median = 52 * 445 / cap_shares
    assert rep.implied_from_narrow_median["pe_implied_price"].unrounded_value == pytest.approx(
        (52.0 * 445.0) / cap_shares, rel=1e-12
    )
    # Sensitivity has Bear, Base, Bull across multiples
    scenarios = {(s.scenario, s.basis_multiple): s for s in rep.sensitivity}
    assert scenarios[("Bear", "pe")].implied_price.unrounded_value < scenarios[("Base", "pe")].implied_price.unrounded_value
    assert scenarios[("Bull", "pe")].implied_price.unrounded_value > scenarios[("Base", "pe")].implied_price.unrounded_value


def test_valuation_negative_denominators_and_no_valid_peers():
    assert FLAG_NEGATIVE_DENOMINATOR in implied_pe(1000.0, -50.0).flags
    assert FLAG_DIV_BY_ZERO in implied_ev_ebitda(1000.0, 0.0).flags
    assert FLAG_NEGATIVE_DENOMINATOR in implied_pb(1000.0, -10.0).flags
    ps = peer_summary([PeerMultiple(name="Bad", peer_group="narrow", pe=-4.0, pb=0.0, ev_ebitda=-2.0)], group="narrow")
    assert ps["pe"]["median"].unrounded_value is None
    assert FLAG_NO_VALID_PEERS in ps["pe"]["median"].flags


# ==================== 3. AU BANK 7-RULE POLICY ENGINE ====================

def _compliant_policy_req() -> PolicyEvalRequest:
    return PolicyEvalRequest(
        credit_rating="CRISIL A+",
        rating_outlook="Stable",
        post_issue_market_cap_cr=2850.0,
        pat_last_3_fys=[210.0, 310.0, 445.0],
        post_issue_free_float_pct=25.0,
        bank_post_issue_holding_pct=0.45,
        industry_group_allotment_cr=35.0,
        stop_loss_trigger_pct=5.0,
        stop_loss_armed=True,
        acquisition_price=480.0,
        exposure_limits=ExposureLimitsInput(
            proposed_allotment_cr=35.0,
            existing_issuer_exposure_cr=0.0,
            issuer_limit_cr=50.0,
            existing_group_exposure_cr=10.0,
            group_limit_cr=50.0,
            existing_annual_cme_cr=200.0,
            annual_cme_limit_cr=500.0,
        ),
    )


def test_policy_all_7_rules_and_exposure_pass():
    rep = evaluate_policy(_compliant_policy_req())
    assert rep.overall_status == PolicyResult.PASS
    assert len(rep.rules) == 7
    assert all(r.status == PolicyResult.PASS for r in rep.rules)
    assert len(rep.exposure_checks) == 3
    assert all(e.status == PolicyResult.PASS for e in rep.exposure_checks)
    grp = next(e for e in rep.exposure_checks if e.limit_name == "group_exposure")
    assert grp.post_deal_exposure_cr.unrounded_value == pytest.approx(45.0)
    assert grp.utilization_pct.unrounded_value == pytest.approx(90.0)
    assert grp.headroom_cr.unrounded_value == pytest.approx(5.0)


def test_policy_all_7_rule_boundaries_and_failures():
    # Rule 1 FAIL (< BBB-) vs CONDITIONAL (Negative outlook)
    r1_fail = evaluate_policy(_compliant_policy_req().model_copy(update={"credit_rating": "BB+"}))
    assert r1_fail.rules[0].status == PolicyResult.FAIL
    r1_cond = evaluate_policy(_compliant_policy_req().model_copy(update={"credit_rating": "BBB-", "rating_outlook": "Negative"}))
    assert r1_cond.rules[0].status == PolicyResult.CONDITIONAL and r1_cond.overall_status == PolicyResult.CONDITIONAL

    # Rule 2 FAIL (< 2000 Cr)
    r2_fail = evaluate_policy(_compliant_policy_req().model_copy(update={"post_issue_market_cap_cr": 1999.99}))
    assert r2_fail.rules[1].status == PolicyResult.FAIL

    # Rule 3 FAIL (loss in 1 of 3 years) vs MANUAL_REVIEW (< 3 years)
    r3_fail = evaluate_policy(_compliant_policy_req().model_copy(update={"pat_last_3_fys": [210.0, -5.0, 445.0]}))
    assert r3_fail.rules[2].status == PolicyResult.FAIL
    r3_short = evaluate_policy(_compliant_policy_req().model_copy(update={"pat_last_3_fys": [310.0, 445.0]}))
    assert r3_short.rules[2].status == PolicyResult.MANUAL_REVIEW

    # Rule 4 FAIL (< 10%)
    r4_fail = evaluate_policy(_compliant_policy_req().model_copy(update={"post_issue_free_float_pct": 9.99}))
    assert r4_fail.rules[3].status == PolicyResult.FAIL

    # Rule 5 FAIL (strict < 1%, so 1.0% must FAIL)
    r5_fail = evaluate_policy(_compliant_policy_req().model_copy(update={"bank_post_issue_holding_pct": 1.0}))
    assert r5_fail.rules[4].status == PolicyResult.FAIL

    # Rule 6 FAIL (> 50 Cr)
    r6_fail = evaluate_policy(_compliant_policy_req().model_copy(update={"industry_group_allotment_cr": 50.01}))
    assert r6_fail.rules[5].status == PolicyResult.FAIL

    # Rule 7 FAIL (> 5%) and CONDITIONAL (unarmed)
    r7_fail = evaluate_policy(_compliant_policy_req().model_copy(update={"stop_loss_trigger_pct": 5.5}))
    assert r7_fail.rules[6].status == PolicyResult.FAIL
    r7_cond = evaluate_policy(_compliant_policy_req().model_copy(update={"stop_loss_armed": False}))
    assert r7_cond.rules[6].status == PolicyResult.CONDITIONAL
    assert r7_cond.rules[6].lineage.unrounded_value == pytest.approx(480.0 * 0.95)


def test_policy_ocr_threshold_requires_manual_review_unless_human_confirmed():
    req = _compliant_policy_req().model_copy(update={
        "threshold_sources": {
            "RULE_2_MARKET_CAP": ThresholdSource(
                threshold_value=2000.0,
                is_ocr_sourced=True,
                ocr_confidence=0.98,
                suspicious_tokens=["2,0o0"],
                human_confirmed=False,
            )
        }
    })
    rep = evaluate_policy(req)
    assert rep.rules[1].status == PolicyResult.MANUAL_REVIEW
    assert rep.rules[1].ocr_gated is True
    assert "OCR_THRESHOLD_UNCONFIRMED" in rep.rules[1].flags
    assert "SUSPICIOUS_OCR_TOKEN" in rep.rules[1].flags
    assert rep.overall_status == PolicyResult.MANUAL_REVIEW  # Never PASS when OCR unconfirmed!

    # Once human-confirmed, it transitions to PASS
    req.threshold_sources["RULE_2_MARKET_CAP"].human_confirmed = True
    req.threshold_sources["RULE_2_MARKET_CAP"].confirmed_by = "dcm_head"
    rep_ok = evaluate_policy(req)
    assert rep_ok.rules[1].status == PolicyResult.PASS
    assert rep_ok.overall_status == PolicyResult.PASS


def test_exposure_limit_breach_and_zero_limit():
    breach = evaluate_exposure_limits(ExposureLimitsInput(
        proposed_allotment_cr=45.0,
        existing_issuer_exposure_cr=0.0,
        issuer_limit_cr=50.0,
        existing_group_exposure_cr=15.0,
        group_limit_cr=50.0,
        existing_annual_cme_cr=460.0,
        annual_cme_limit_cr=500.0,
    ))
    by = {e.limit_name: e for e in breach}
    assert by["issuer_exposure"].status == PolicyResult.PASS
    assert by["group_exposure"].status == PolicyResult.FAIL
    assert by["group_exposure"].headroom_cr.unrounded_value == pytest.approx(-10.0)
    assert by["annual_cme_exposure"].status == PolicyResult.FAIL

    zero_lim = evaluate_exposure_limits(ExposureLimitsInput(
        proposed_allotment_cr=10.0, issuer_limit_cr=0.0, group_limit_cr=50.0, annual_cme_limit_cr=500.0
    ))
    assert zero_lim[0].status == PolicyResult.MANUAL_REVIEW
    assert FLAG_DIV_BY_ZERO in zero_lim[0].utilization_pct.flags


# ==================== 4. PHASE 2 API & TONBO INTEGRATION ====================

def test_phase2_api_financials_valuation_and_ocr_policy_flow(client):
    cid = client.post("/api/cases", json={"name": "Tonbo Phase 2", "issuer": "Tonbo Imaging India Limited"}).json()["id"]
    load_res = client.post(f"/api/cases/{cid}/load-tonbo-fixture").json()
    policy_doc_id = next(r["doc_id"] for r in load_res if "Policy" in r["file"])

    # Financials API
    fin_r = client.post(f"/api/cases/{cid}/financials/analyze", json={
        "periods": [
            {"period": "FY2023", "revenue": 2140.8, "ebitda": 380.0, "ebit": 320.0, "pat": 210.0,
             "operating_cash_flow": 190.0, "total_debt": 250.0, "cash_and_equivalents": 100.0, "shareholders_equity": 1100.0},
            {"period": "FY2024", "revenue": 2616.2, "ebitda": 523.24, "ebit": 450.0, "pat": 310.0,
             "operating_cash_flow": 290.0, "total_debt": 200.0, "cash_and_equivalents": 350.0, "shareholders_equity": 1400.0},
            {"period": "FY2025", "revenue": 3370.5, "ebitda": 741.51, "ebit": 650.0, "pat": 445.0,
             "operating_cash_flow": 410.0, "total_debt": 180.0, "cash_and_equivalents": 420.0, "shareholders_equity": 1845.0},
        ]
    })
    assert fin_r.status_code == 200
    assert fin_r.json()["revenue_cagr"]["unrounded_value"] == pytest.approx(((3370.5 / 2140.8) ** 0.5 - 1.0) * 100.0)

    # Valuation API
    val_r = client.post(f"/api/cases/{cid}/valuation/analyze", json={
        "price_floor": 455.0, "price_cap": 480.0, "pre_issue_shares_mn": 50.0, "fresh_issue_size_mn": 4500.0,
        "pat_mn": 445.0, "ebitda_mn": 741.51, "pre_issue_net_worth_mn": 1845.0,
        "total_debt_mn": 180.0, "cash_mn": 420.0,
        "peers": [{"name": "DataPatterns", "peer_group": "narrow", "pe": 48.0, "pb": 8.5, "ev_ebitda": 32.0}],
    })
    assert val_r.status_code == 200
    assert val_r.json()["cap"]["market_cap_cr"]["unrounded_value"] > 2000.0

    # Policy API: ingested Tonbo fixture has scanned OCR policy PDF -> all 7 rules MUST return MANUAL_REVIEW
    payload = _compliant_policy_req().model_dump()
    pol_r1 = client.post(f"/api/cases/{cid}/policy", json=payload)
    assert pol_r1.status_code == 200
    body1 = pol_r1.json()
    assert body1["overall_status"] == "MANUAL_REVIEW"
    assert len(body1["manual_review_rules"]) == 7

    # Blank rationale override must be rejected (422)
    bad_ovr = client.post(f"/api/cases/{cid}/overrides", json={
        "target_type": "policy_threshold", "target_id": policy_doc_id, "field": "ALL",
        "reviewer": "dcm_head", "rationale": "   ",
    })
    assert bad_ovr.status_code == 422

    # Human reviewer confirms OCR thresholds via Override (version bumps, facts untouched)
    facts_before = client.get(f"/api/cases/{cid}/facts").json()
    ovr = client.post(f"/api/cases/{cid}/overrides", json={
        "target_type": "policy_threshold", "target_id": policy_doc_id, "field": "ALL",
        "old_value": "OCR_UNCONFIRMED", "new_value": "CONFIRMED",
        "reviewer": "dcm_head", "rationale": "Verified all 7 thresholds directly against scanned policy p.1",
    })
    assert ovr.status_code == 200 and ovr.json()["version"] == 2
    assert client.get(f"/api/cases/{cid}/facts").json() == facts_before

    pol_r2 = client.post(f"/api/cases/{cid}/policy", json=payload)
    assert pol_r2.status_code == 200
    assert pol_r2.json()["overall_status"] == "PASS"

    # Policy breach creates idempotent POLICY_BREACH exception + audit trail
    fail_payload = _compliant_policy_req().model_copy(update={"post_issue_market_cap_cr": 1500.0}).model_dump()
    assert client.post(f"/api/cases/{cid}/policy", json=fail_payload).json()["overall_status"] == "FAIL"
    assert client.post(f"/api/cases/{cid}/policy", json=fail_payload).json()["overall_status"] == "FAIL"
    breaches = [e for e in client.get(f"/api/cases/{cid}/exceptions").json() if e["category"] == "POLICY_BREACH"]
    assert len(breaches) == 1

    audit_types = {e["event_type"] for e in client.get(f"/api/cases/{cid}/audit").json()}
    assert {"FINANCIAL_ANALYSIS_RUN", "VALUATION_ANALYSIS_RUN", "POLICY_EVALUATED", "HUMAN_OVERRIDE_RECORDED"} <= audit_types
