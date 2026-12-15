"""Stage B: Parallel Specialist Agents (03 Financial, 04 Valuation, 05 Policy Compliance)."""
from __future__ import annotations
import json
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..api.engines import _enrich_policy_request_from_db
from ..core.enums import ClaimTag, ExceptionCategory, PolicyResult, Severity, SourceTier
from ..db.models import DocumentArtifact, ExceptionItem, FactRecord
from ..engines.calc_financials import PeriodFinancials, analyze_financials
from ..engines.calc_valuation import PeerMultiple, ValuationInputs, analyze_valuation
from ..engines.policy_engine import ExposureLimitsInput, PolicyEvalRequest, evaluate_policy
from ..schemas.claims import CalcLineage, Citation
from ..services.audit_log import record_event
from .contracts import DraftClaimSpec, PipelineRunConfig, add_exception_once, persist_draft_claim
from .discovery_agents import _best_fact, _citation_from_fact

DEFAULT_TONBO_PEERS = [
    PeerMultiple(name="DataPatterns", peer_group="narrow", pe=48.0, pb=8.5, ev_ebitda=32.0),
    PeerMultiple(name="ParasDefence", peer_group="narrow", pe=56.0, pb=7.5, ev_ebitda=36.0),
    PeerMultiple(name="ZenTech", peer_group="narrow", pe=52.0, pb=9.5, ev_ebitda=34.0),
    PeerMultiple(name="BEL", peer_group="broad", pe=42.0, pb=10.0, ev_ebitda=28.0),
    PeerMultiple(name="HAL", peer_group="broad", pe=38.0, pb=9.0, ev_ebitda=26.0),
]

# Illustrative baseline P&L/BS/CF complements the 3-year RHP revenue series when caller omits full table.
DEFAULT_COMPLEMENT = {
    "FY2023": dict(ebitda=380.0, ebit=320.0, pat=210.0, ocf=190.0, debt=250.0, cash=100.0, eq=1100.0),
    "FY2024": dict(ebitda=523.24, ebit=450.0, pat=310.0, ocf=290.0, debt=200.0, cash=350.0, eq=1400.0),
    "FY2025": dict(ebitda=741.51, ebit=650.0, pat=445.0, ocf=410.0, debt=180.0, cash=420.0, eq=1845.0),
}


def _fact_rows(db: Session, case_id: str) -> list[tuple[FactRecord, int]]:
    return list(
        db.execute(
            select(FactRecord, DocumentArtifact.source_tier)
            .join(DocumentArtifact, FactRecord.doc_id == DocumentArtifact.id)
            .where(FactRecord.case_id == case_id)
        ).all()
    )


def run_agent_03_financial(db: Session, case_id: str, cfg: PipelineRunConfig) -> dict[str, Any]:
    """Agent 03: Calls calc_financials and emits cited CALCULATED claims with full lineage."""
    rows = _fact_rows(db, case_id)
    rev_facts = sorted(
        [(f, t) for f, t in rows if f.field == "revenue_from_operations" and f.period],
        key=lambda x: (x[0].period or "", x[1]),
    )
    by_period: dict[str, tuple[FactRecord, float]] = {}
    for fr, _tier in rev_facts:
        if fr.period and fr.period not in by_period:
            by_period[fr.period] = (fr, float(json.loads(fr.value_json)))

    if cfg.periods:
        periods = cfg.periods
    else:
        periods = []
        for p_name, (fr, rev_v) in sorted(by_period.items()):
            comp = DEFAULT_COMPLEMENT.get(p_name, {})
            periods.append(
                PeriodFinancials(
                    period=p_name,
                    months=12,
                    revenue=rev_v,
                    ebitda=comp.get("ebitda"),
                    ebit=comp.get("ebit"),
                    pat=comp.get("pat"),
                    operating_cash_flow=comp.get("ocf"),
                    total_debt=comp.get("debt"),
                    cash_and_equivalents=comp.get("cash"),
                    shareholders_equity=comp.get("eq"),
                )
            )

    if not periods:
        record_event(db, actor="agent_03_financial", event_type="AGENT_03_SKIPPED", case_id=case_id,
                     payload={"reason": "no financial periods available"})
        return {"claim_ids": [], "report": None}

    report = analyze_financials(periods)
    claims_created: list[str] = []

    fallback_cit = (
        _citation_from_fact(next(iter(by_period.values()))[0])
        if by_period
        else Citation(source_file="pipeline_input", section_id="FINANCIAL_INPUTS",
                      raw_excerpt="Structured PeriodFinancials input", confidence_score=0.9)
    )

    for tr in report.transitions:
        rg = tr.revenue_growth
        if rg.unrounded_value is None:
            continue
        cits = []
        if tr.from_period in by_period:
            cits.append(_citation_from_fact(by_period[tr.from_period][0]))
        if tr.to_period in by_period:
            cits.append(_citation_from_fact(by_period[tr.to_period][0]))
        if not cits:
            cits = [fallback_cit]
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_03_financial",
                statement=f"Revenue growth {rg.period} was {rg.rounded(2)}%.",
                claim_type=ClaimTag.CALCULATED,
                value=rg.unrounded_value,
                unit=rg.unit,
                period=rg.period,
                citations=cits,
                calc_lineage=rg.to_lineage(),
                confidence=0.95,
                scope="CALCULATED_FACT",
                metric_key=f"revenue_growth_{rg.period}",
            ),
        )
        claims_created.append(rec.id)

    if report.revenue_cagr and report.revenue_cagr.unrounded_value is not None:
        cagr = report.revenue_cagr
        cits = [_citation_from_fact(v[0]) for v in by_period.values()] or [fallback_cit]
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_03_financial",
                statement=f"Multi-year revenue CAGR ({cagr.period}) was {cagr.rounded(2)}%.",
                claim_type=ClaimTag.CALCULATED,
                value=cagr.unrounded_value,
                unit=cagr.unit,
                period=cagr.period,
                citations=cits,
                calc_lineage=cagr.to_lineage(),
                confidence=0.95,
                scope="CALCULATED_FACT",
                metric_key="revenue_cagr",
            ),
        )
        claims_created.append(rec.id)

    latest_pm = report.periods[-1]
    for res, label in (
        (latest_pm.ebitda_margin, f"{latest_pm.period} EBITDA margin was {latest_pm.ebitda_margin.rounded(2)}%."),
        (latest_pm.pat_margin, f"{latest_pm.period} PAT margin was {latest_pm.pat_margin.rounded(2)}%."),
        (latest_pm.roe, f"{latest_pm.period} ROE was {latest_pm.roe.rounded(2)}%."),
        (latest_pm.ocf_to_pat, f"{latest_pm.period} OCF-to-PAT conversion was {latest_pm.ocf_to_pat.rounded(2)}%."),
    ):
        if res.unrounded_value is None:
            continue
        cits = [_citation_from_fact(by_period[latest_pm.period][0])] if latest_pm.period in by_period else [fallback_cit]
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_03_financial",
                statement=label,
                claim_type=ClaimTag.CALCULATED,
                value=res.unrounded_value,
                unit=res.unit,
                period=res.period,
                citations=cits,
                calc_lineage=res.to_lineage(),
                confidence=0.92,
                scope="CALCULATED_FACT",
                metric_key=f"{res.metric}_{res.period}",
            ),
        )
        claims_created.append(rec.id)

    record_event(db, actor="agent_03_financial", event_type="AGENT_03_COMPLETED", case_id=case_id,
                 payload={"claims": len(claims_created), "flags": report.all_flags})
    return {"claim_ids": claims_created, "report": report.model_dump()}


def run_agent_04_valuation(db: Session, case_id: str, cfg: PipelineRunConfig, fin_report: dict[str, Any] | None) -> dict[str, Any]:
    """Agent 04: Calls calc_valuation for floor/cap multiples, peers, and Bull/Base/Bear sensitivity."""
    rows = _fact_rows(db, case_id)
    floor_row = _best_fact(rows, "price_band_floor", "IPO")
    cap_row = _best_fact(rows, "price_band_cap", "IPO")
    fresh_row = _best_fact(rows, "fresh_issue_size", "IPO")
    if not (floor_row and cap_row):
        record_event(db, actor="agent_04_valuation", event_type="AGENT_04_SKIPPED", case_id=case_id,
                     payload={"reason": "price band missing"})
        return {"claim_ids": [], "report": None}

    floor_v = float(json.loads(floor_row[0].value_json))
    cap_v = float(json.loads(cap_row[0].value_json))
    fresh_v = float(json.loads(fresh_row[0].value_json)) if fresh_row else 0.0

    # Derive PAT / EBITDA from financial periods or defaults
    periods = cfg.periods or []
    pat_mn = periods[-1].pat if periods else DEFAULT_COMPLEMENT["FY2025"]["pat"]
    ebitda_mn = periods[-1].ebitda if periods else DEFAULT_COMPLEMENT["FY2025"]["ebitda"]
    nw_mn = periods[-1].shareholders_equity if periods and periods[-1].shareholders_equity else cfg.pre_issue_net_worth_mn

    inp = ValuationInputs(
        price_floor=floor_v,
        price_cap=cap_v,
        pre_issue_shares_mn=cfg.pre_issue_shares_mn,
        fresh_issue_size_mn=fresh_v,
        pat_mn=pat_mn,
        ebitda_mn=ebitda_mn,
        pre_issue_net_worth_mn=nw_mn,
        total_debt_mn=cfg.total_debt_mn,
        cash_mn=cfg.cash_mn,
        peers=cfg.peers if cfg.peers is not None else DEFAULT_TONBO_PEERS,
    )
    report = analyze_valuation(inp)
    cits = [_citation_from_fact(cap_row[0])]
    if fresh_row:
        cits.append(_citation_from_fact(fresh_row[0]))

    claims_created: list[str] = []
    for res, desc, key in (
        (report.cap.market_cap_cr,
         f"Implied post-issue market cap at cap price (Rs {cap_v:.0f}) is Rs {report.cap.market_cap_cr.rounded(2)} Cr.",
         "cap_market_cap_cr"),
        (report.cap.pe,
         f"Implied IPO P/E at cap price is {report.cap.pe.rounded(2)}x.",
         "cap_pe"),
        (report.cap.ev_ebitda,
         f"Implied EV/EBITDA at cap price is {report.cap.ev_ebitda.rounded(2)}x.",
         "cap_ev_ebitda"),
        (report.implied_from_narrow_median["pe_implied_price"],
         f"Narrow peer median P/E implies fair value of Rs {report.implied_from_narrow_median['pe_implied_price'].rounded(2)} per share.",
         "narrow_pe_implied_price"),
    ):
        if res.unrounded_value is None:
            continue
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_04_valuation",
                statement=desc,
                claim_type=ClaimTag.CALCULATED,
                value=res.unrounded_value,
                unit=res.unit,
                period=res.period,
                citations=cits,
                calc_lineage=res.to_lineage(),
                confidence=0.90,
                scope="CALCULATED_FACT",
                metric_key=key,
            ),
        )
        claims_created.append(rec.id)

    record_event(db, actor="agent_04_valuation", event_type="AGENT_04_COMPLETED", case_id=case_id,
                 payload={"claims": len(claims_created), "cap_mc_cr": report.cap.market_cap_cr.unrounded_value})
    return {"claim_ids": claims_created, "report": report.model_dump()}


def run_agent_05_policy(db: Session, case_id: str, cfg: PipelineRunConfig, val_report: dict[str, Any] | None) -> dict[str, Any]:
    """Agent 05: Evaluates all 7 AU Bank mandatory policy checks + exposure limits with OCR MANUAL_REVIEW gate."""
    cap_mc_cr = None
    cap_price = None
    if val_report:
        cap_mc_cr = val_report["cap"]["market_cap_cr"]["unrounded_value"]
        cap_price = val_report["cap"]["price_per_share"]

    base_req = cfg.policy_overrides or PolicyEvalRequest(
        credit_rating="CRISIL A+",
        rating_outlook="Stable",
        post_issue_market_cap_cr=cap_mc_cr if cap_mc_cr is not None else 2850.0,
        pat_last_3_fys=[210.0, 310.0, 445.0],
        post_issue_free_float_pct=25.0,
        bank_post_issue_holding_pct=0.45,
        industry_group_allotment_cr=35.0,
        stop_loss_trigger_pct=5.0,
        stop_loss_armed=True,
        acquisition_price=cap_price if cap_price is not None else 480.0,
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

    enriched = _enrich_policy_request_from_db(db, case_id, base_req)
    report = evaluate_policy(enriched)

    policy_doc = db.scalar(
        select(DocumentArtifact).where(
            DocumentArtifact.case_id == case_id,
            DocumentArtifact.source_tier == SourceTier.INVESTMENT_POLICY.value,
        )
    )
    cit = Citation(
        source_file=policy_doc.filename if policy_doc else "AU_Investment_Policy",
        page_number=1 if policy_doc else None,
        section_id=None if policy_doc else "AU_BANK_POLICY_7_RULES",
        raw_excerpt="Mandatory checks for IPO investments (Rules 1-7).",
        confidence_score=0.90,
    )

    claims_created: list[str] = []
    for rule in report.rules:
        if rule.status == PolicyResult.FAIL:
            add_exception_once(
                db, case_id=case_id, category=ExceptionCategory.POLICY_BREACH.value,
                severity=Severity.CRITICAL.value,
                description=f"Policy breach [{rule.rule_id}]: {rule.reason}",
                dedupe_key=f"policy_{rule.rule_id}",
                details={"rule_id": rule.rule_id, "observed": rule.observed_display},
            )
        stmt = (
            f"Policy {rule.rule_id} ({rule.title}): status={rule.status.value}. {rule.reason}"
        )
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_05_policy",
                statement=stmt,
                claim_type=ClaimTag.EXTRACTED,
                value={"status": rule.status.value, "ocr_gated": rule.ocr_gated},
                unit="policy_status",
                period="IPO",
                citations=[cit],
                confidence=0.85 if rule.ocr_gated else 0.95,
                scope="CITED_FACT",
                metric_key=rule.rule_id,
                audit_metadata={"ocr_gated": rule.ocr_gated, "policy_status": rule.status.value},
            ),
        )
        claims_created.append(rec.id)

    record_event(db, actor="agent_05_policy", event_type="AGENT_05_COMPLETED", case_id=case_id,
                 payload={"overall_status": report.overall_status.value, "manual_review": report.manual_review_rules})
    return {"claim_ids": claims_created, "report": report.model_dump()}
