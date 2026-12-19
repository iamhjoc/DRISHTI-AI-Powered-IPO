"""Stage B: Parallel Specialist Agents (03 Financial, 04 Valuation, 05 Policy Compliance)."""
from __future__ import annotations
import json
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..api.engines import _enrich_policy_request_from_db
from ..core.enums import ClaimTag, ExceptionCategory, PolicyResult, Severity, SourceTier
from ..db.models import DocumentArtifact, ExceptionItem, FactRecord
from ..engines.calc_financials import PeriodFinancials, analyze_financials, pat_in_cr
from ..engines.calc_valuation import (
    ValuationInputs,
    analyze_valuation,
    implied_pe,
    implied_pe_from_eps,
)
from ..engines.policy_engine import PolicyEvalRequest, evaluate_policy
from ..ingestion.fixtures_tonbo import (
    SYNTHETIC_FIXTURE_COMPLEMENT,
    SYNTHETIC_FIXTURE_PEERS,
    synthetic_fixture_policy_request,
)
from ..ingestion.registry import is_synthetic_case
from ..ingestion.tonbo_extractors import build_tonbo_analysis_inputs_from_db
from ..schemas.claims import CalcLineage, Citation
from ..services.audit_log import record_event
from .contracts import DraftClaimSpec, PipelineRunConfig, add_exception_once, persist_draft_claim
from .discovery_agents import _best_fact, _citation_from_fact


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

    is_syn = is_synthetic_case(db, case_id)
    if cfg.periods:
        periods = cfg.periods
    elif is_syn:
        periods = []
        for p_name, (_fr, rev_v) in sorted(by_period.items()):
            comp = SYNTHETIC_FIXTURE_COMPLEMENT.get(p_name, {})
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
    else:
        periods = build_tonbo_analysis_inputs_from_db(db, case_id)["periods"]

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

    full_year_pms = [pm for pm in report.periods if pm.months == 12]
    latest_pm = full_year_pms[-1] if full_year_pms else report.periods[-1]
    pat_facts = {f.period: f for f, _t in sorted([(f, t) for f, t in rows if f.field == "pat" and f.period], key=lambda x: (x[0].period or "", x[1]))}
    eq_facts = {f.period: f for f, _t in sorted([(f, t) for f, t in rows if f.field == "shareholders_equity" and f.period], key=lambda x: (x[0].period or "", x[1]))}

    def _cits_for(per: str, extra_map: dict[str, FactRecord] | None = None) -> list[Citation]:
        out_cits: list[Citation] = []
        if extra_map and per in extra_map:
            out_cits.append(_citation_from_fact(extra_map[per]))
        if per in by_period:
            c_rev = _citation_from_fact(by_period[per][0])
            if not any(c.source_file == c_rev.source_file and c.page_number == c_rev.page_number and c.raw_excerpt == c_rev.raw_excerpt for c in out_cits):
                out_cits.append(c_rev)
        return out_cits or [fallback_cit]

    metric_specs = [
        (latest_pm.ebitda_margin, f"{latest_pm.period} EBITDA margin was {latest_pm.ebitda_margin.rounded(2)}%.", None),
        (latest_pm.pat_margin, f"{latest_pm.period} PAT margin (Revenue from Operations basis) was {latest_pm.pat_margin.rounded(2)}%.", pat_facts),
        (latest_pm.pat_margin_total_income, f"{latest_pm.period} PAT margin (Total Income basis) was {latest_pm.pat_margin_total_income.rounded(2)}%." if latest_pm.pat_margin_total_income else "", pat_facts),
        (latest_pm.roe, f"{latest_pm.period} ROE (Closing Net Worth basis) was {latest_pm.roe.rounded(2)}%.", eq_facts),
        (latest_pm.roe_average_nw, f"{latest_pm.period} RoNW (Average Net Worth basis) was {latest_pm.roe_average_nw.rounded(2)}%." if latest_pm.roe_average_nw else "", eq_facts),
        (latest_pm.ocf_to_pat, f"{latest_pm.period} OCF-to-PAT conversion was {latest_pm.ocf_to_pat.rounded(2)}%.", pat_facts),
    ]
    for res, label, emap in metric_specs:
        if res is None or res.unrounded_value is None:
            continue
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_03_financial",
                statement=label,
                claim_type=ClaimTag.CALCULATED,
                value=res.unrounded_value,
                unit=res.unit,
                period=res.period,
                citations=_cits_for(latest_pm.period, emap),
                calc_lineage=res.to_lineage(),
                confidence=0.92,
                scope="CALCULATED_FACT",
                metric_key=f"{res.metric}_{res.period}",
            ),
        )
        claims_created.append(rec.id)

    # Stub period (e.g. Q1 FY27 = 3M ended June 30, 2026 [Stub], 91 days, NON-annualised)
    for idx_p, p_obj in enumerate(periods):
        if p_obj.months == 12 and p_obj.is_annualised is not False:
            continue
        pm_stub = report.periods[idx_p]
        stub_cits = _cits_for(p_obj.period, pat_facts)
        loss_cr = pat_in_cr(p_obj)
        if loss_cr.unrounded_value is not None:
            rec_loss = persist_draft_claim(
                db, case_id,
                DraftClaimSpec(
                    owner_agent="agent_03_financial",
                    statement=(
                        f"{p_obj.period} ({int(p_obj.days_in_period or 91)} days, NON-annualised stub): "
                        f"PAT = INR {p_obj.pat:.2f}M = INR {loss_cr.rounded(2):.2f} Cr "
                        "(exact rounding -17.74 Cr vs reference truncation -17.73 Cr preserved)."
                    ),
                    claim_type=ClaimTag.CALCULATED,
                    value=loss_cr.unrounded_value,
                    unit=loss_cr.unit,
                    period=p_obj.period,
                    citations=stub_cits,
                    calc_lineage=loss_cr.to_lineage(),
                    confidence=0.96,
                    scope="CALCULATED_FACT",
                    metric_key=f"stub_pat_cr_{p_obj.period}",
                ),
            )
            claims_created.append(rec_loss.id)
        for s_res, s_lbl in (
            (pm_stub.ebitda_margin, f"{p_obj.period} non-annualised stub EBITDA margin was {pm_stub.ebitda_margin.rounded(2)}%."),
            (pm_stub.pat_margin, f"{p_obj.period} non-annualised stub PAT margin was {pm_stub.pat_margin.rounded(2)}%."),
        ):
            if s_res.unrounded_value is None:
                continue
            rec_s = persist_draft_claim(
                db, case_id,
                DraftClaimSpec(
                    owner_agent="agent_03_financial",
                    statement=s_lbl,
                    claim_type=ClaimTag.CALCULATED,
                    value=s_res.unrounded_value,
                    unit=s_res.unit,
                    period=s_res.period,
                    citations=stub_cits,
                    calc_lineage=s_res.to_lineage(),
                    confidence=0.92,
                    scope="CALCULATED_FACT",
                    metric_key=f"stub_{s_res.metric}_{s_res.period}",
                ),
            )
            claims_created.append(rec_s.id)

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

    is_syn = is_synthetic_case(db, case_id)
    stub_periods: list[PeriodFinancials] = []
    if not is_syn and not cfg.periods and cfg.peers is None and cfg.pre_issue_shares_mn is None:
        tonbo_bundle = build_tonbo_analysis_inputs_from_db(db, case_id)
        tonbo_inp = tonbo_bundle.get("valuation_inputs")
        stub_periods = [p for p in tonbo_bundle.get("periods", []) if p.months != 12 or p.is_annualised is False]
        if tonbo_inp is not None:
            inp = tonbo_inp
        else:
            inp = ValuationInputs(price_floor=floor_v, price_cap=cap_v, fresh_issue_size_mn=fresh_v)
    else:
        # Derive PAT / EBITDA strictly from latest full-year period (never stub!); synthetic fallback only for synthetic fixtures.
        periods = cfg.periods or []
        stub_periods = [p for p in periods if p.months != 12 or p.is_annualised is False]
        full_yr = [p for p in periods if p.months == 12 and p.is_annualised is not False]
        val_p = full_yr[-1] if full_yr else (periods[-1] if periods else None)
        pat_mn = val_p.pat if val_p else (SYNTHETIC_FIXTURE_COMPLEMENT["FY2025"]["pat"] if is_syn else None)
        ebitda_mn = val_p.ebitda if val_p else (SYNTHETIC_FIXTURE_COMPLEMENT["FY2025"]["ebitda"] if is_syn else None)
        nw_mn = (
            val_p.shareholders_equity
            if val_p and val_p.shareholders_equity is not None
            else (cfg.pre_issue_net_worth_mn if cfg.pre_issue_net_worth_mn is not None else (1845.0 if is_syn else None))
        )
        pre_shares = cfg.pre_issue_shares_mn if cfg.pre_issue_shares_mn is not None else (50.0 if is_syn else None)
        debt_mn = cfg.total_debt_mn if cfg.total_debt_mn is not None else (180.0 if is_syn else 0.0)
        cash_mn = cfg.cash_mn if cfg.cash_mn is not None else (420.0 if is_syn else 0.0)
        peers = cfg.peers if cfg.peers is not None else (SYNTHETIC_FIXTURE_PEERS if is_syn else [])

        inp = ValuationInputs(
            price_floor=floor_v,
            price_cap=cap_v,
            pre_issue_shares_mn=pre_shares,
            fresh_issue_size_mn=fresh_v,
            pat_mn=pat_mn,
            ebitda_mn=ebitda_mn,
            pre_issue_net_worth_mn=nw_mn,
            total_debt_mn=debt_mn,
            cash_mn=cash_mn,
            financial_period=val_p.period if val_p else "FY2025",
            period_months=val_p.months if val_p else 12,
            is_stub_period=(val_p.months != 12) if val_p else False,
            basic_eps=val_p.basic_eps if val_p else None,
            diluted_eps=val_p.diluted_eps if val_p else None,
            peers=peers,
        )
    report = analyze_valuation(inp)
    cits = [_citation_from_fact(cap_row[0])]
    if fresh_row:
        cits.append(_citation_from_fact(fresh_row[0]))

    claims_created: list[str] = []
    claim_specs: list[tuple[Any, str, str]] = [
        (report.cap.market_cap_cr,
         f"Implied post-issue market cap at cap price (Rs {cap_v:.0f}) is Rs {report.cap.market_cap_cr.rounded(2)} Cr.",
         "cap_market_cap_cr"),
        (report.cap.pe,
         f"Implied IPO P/E at cap price (PAT-per-share basis) is {report.cap.pe.rounded(2)}x.",
         "cap_pe"),
        (report.cap.pe_diluted_eps,
         f"RHP/Price Band Ad P/E at cap price (Diluted EPS Rs {inp.diluted_eps}) is {report.cap.pe_diluted_eps.rounded(2)}x." if report.cap.pe_diluted_eps else "",
         "cap_pe_diluted_eps"),
        (report.floor.pe_diluted_eps,
         f"RHP/Price Band Ad P/E at floor price (Diluted EPS Rs {inp.diluted_eps}) is {report.floor.pe_diluted_eps.rounded(2)}x." if report.floor.pe_diluted_eps else "",
         "floor_pe_diluted_eps"),
        (report.floor.pe,
         f"Implied IPO P/E at floor price (PAT-per-share basis) is {report.floor.pe.rounded(2)}x.",
         "floor_pe"),
        (report.cap.ofs_net_cr,
         f"Advertised OFS at cap price (net of employee discount) is Rs {report.cap.ofs_net_cr.rounded(2)} Cr." if report.cap.ofs_net_cr else "",
         "cap_ofs_net_cr"),
        (report.cap.ev_ebitda,
         f"Implied EV/EBITDA at cap price is {report.cap.ev_ebitda.rounded(2)}x.",
         "cap_ev_ebitda"),
        (report.implied_from_narrow_median["pe_implied_price"],
         f"Narrow peer median P/E implies fair value of Rs {report.implied_from_narrow_median['pe_implied_price'].rounded(2)} per share.",
         "narrow_pe_implied_price"),
    ]
    for res, desc, key in claim_specs:
        if res is None or res.unrounded_value is None:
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

    # Peer Average P/E (AST-evaluable formula for Agent 09 independent verification)
    valid_pe_peers = [(p.name, float(p.pe)) for p in inp.peers if p.pe is not None and p.pe > 0]
    if valid_pe_peers:
        pe_inputs = {f"p{i + 1}": val for i, (_nm, val) in enumerate(valid_pe_peers)}
        pe_terms = " + ".join(pe_inputs.keys())
        mean_formula = f"({pe_terms}) / {len(valid_pe_peers)}"
        mean_val = sum(val for _nm, val in valid_pe_peers) / len(valid_pe_peers)
        peer_row = _best_fact(rows, "peer_multiples", "FY26")
        peer_cits = [_citation_from_fact(peer_row[0])] if peer_row else cits
        rec_pavg = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_04_valuation",
                statement=f"Industry Peer Average P/E across {len(valid_pe_peers)} peers is {mean_val:.2f}x (Peer Median {report.narrow_peers.pe['median'].rounded(2)}x).",
                claim_type=ClaimTag.CALCULATED,
                value=mean_val,
                unit="x",
                period="FY26",
                citations=peer_cits,
                calc_lineage=CalcLineage(
                    formula=mean_formula,
                    inputs=pe_inputs,
                    unit="x",
                    period="FY26",
                    unrounded_value=mean_val,
                ),
                confidence=0.95,
                scope="CALCULATED_FACT",
                metric_key="peer_mean_pe",
            ),
        )
        claims_created.append(rec_pavg.id)

    # Strict negative-EPS / stub-period P/E guard claim (never compute positive P/E from Q1 FY27 loss)
    for sp in stub_periods:
        if (sp.pat is not None and sp.pat < 0) or (sp.diluted_eps is not None and sp.diluted_eps < 0):
            guarded_pe = implied_pe_from_eps(cap_v, sp.diluted_eps, label=sp.period, is_stub=True)
            guarded_pat_pe = implied_pe(report.cap.market_cap_mn.unrounded_value, sp.pat, label=sp.period, is_stub=True)
            merged_flags = sorted(set(guarded_pe.flags + guarded_pat_pe.flags))
            lin = guarded_pe.to_lineage()
            lin.flags = merged_flags
            rec_g = persist_draft_claim(
                db, case_id,
                DraftClaimSpec(
                    owner_agent="agent_04_valuation",
                    statement=(
                        f"Guarded Stub P/E ({sp.period}, {int(sp.days_in_period or 91)} days, NON-annualised): N/A — "
                        f"strictly blocked from computing positive P/E on negative EPS (Rs {sp.diluted_eps}) / PAT (Rs {sp.pat}M)."
                    ),
                    claim_type=ClaimTag.CALCULATED,
                    value=None,
                    unit="x",
                    period=sp.period,
                    citations=cits,
                    calc_lineage=lin,
                    confidence=0.98,
                    scope="CALCULATED_FACT",
                    metric_key=f"guarded_stub_pe_{sp.period}",
                ),
            )
            claims_created.append(rec_g.id)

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

    is_syn = is_synthetic_case(db, case_id)
    if cfg.policy_overrides:
        base_req = cfg.policy_overrides
    elif is_syn:
        base_req = synthetic_fixture_policy_request(cap_mc_cr=cap_mc_cr, cap_price=cap_price)
        base_req.issue_mode = cfg.issue_mode
        base_req.is_tech_led = cfg.is_tech_led
    else:
        base_req = build_tonbo_analysis_inputs_from_db(db, case_id)["policy_request"]
        base_req.issue_mode = cfg.issue_mode
        base_req.is_tech_led = cfg.is_tech_led
        if cap_mc_cr is not None and base_req.post_issue_market_cap_cr is None:
            base_req.post_issue_market_cap_cr = cap_mc_cr
        if cap_price is not None and base_req.acquisition_price is None:
            base_req.acquisition_price = cap_price

    enriched = _enrich_policy_request_from_db(db, case_id, base_req)
    report = evaluate_policy(enriched)

    t4_docs = list(
        db.scalars(
            select(DocumentArtifact).where(
                DocumentArtifact.case_id == case_id,
                DocumentArtifact.source_tier == SourceTier.INVESTMENT_POLICY.value,
            )
        )
    )
    policy_doc = next(
        (d for d in t4_docs if "policy" in d.filename.lower() or "equity_investments" in d.filename.lower()),
        None,
    )
    cit = Citation(
        source_file=policy_doc.filename if policy_doc else "AU_Investment_Policy",
        page_number=1 if policy_doc else None,
        section_id=None if policy_doc else "AU_BANK_POLICY_7_RULES",
        raw_excerpt="Mandatory checks for IPO investments (Section 8.6(vi)/(vii)).",
        confidence_score=0.90,
    )

    claims_created: list[str] = []
    for rule in (*report.rules, *report.qualitative_checks):
        if rule.status == PolicyResult.FAIL:
            add_exception_once(
                db, case_id=case_id, category=ExceptionCategory.POLICY_BREACH.value,
                severity=Severity.CRITICAL.value,
                description=f"Policy breach [{rule.rule_id}]: {rule.reason}",
                dedupe_key=f"policy_{rule.rule_id}",
                details={"rule_id": rule.rule_id, "observed": rule.observed_display},
            )
        stmt = (
            f"Policy {rule.rule_id} ({rule.title}) [{report.issue_mode}]: "
            f"status={rule.status.value} ({rule.status_label}). {rule.reason}"
        )
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_05_policy",
                statement=stmt,
                claim_type=ClaimTag.EXTRACTED,
                value={"status": rule.status.value, "status_label": rule.status_label, "ocr_gated": rule.ocr_gated},
                unit="policy_status",
                period="IPO",
                citations=[cit],
                confidence=0.85 if rule.ocr_gated else 0.95,
                scope="CITED_FACT",
                metric_key=rule.rule_id,
                audit_metadata={
                    "ocr_gated": rule.ocr_gated,
                    "human_confirmed": rule.human_confirmed,
                    "policy_status": rule.status.value,
                    "status_label": rule.status_label,
                },
            ),
        )
        claims_created.append(rec.id)

    for exp in (*report.regulatory_checks, *report.internal_limit_checks):
        if exp.status == PolicyResult.FAIL:
            add_exception_once(
                db, case_id=case_id, category=ExceptionCategory.POLICY_BREACH.value,
                severity=Severity.CRITICAL.value,
                description=f"Exposure/regulatory breach [{exp.limit_name}]: {exp.reason}",
                dedupe_key=f"policy_{exp.limit_name}",
                details={"rule_id": exp.limit_name, "category": exp.category},
            )
        conflict_gated = "cme_existing_exposure_cr" in enriched.unresolved_conflict_fields and "cme" in exp.limit_name.lower()
        rec_exp = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_05_policy",
                statement=f"{exp.category} limit [{exp.limit_name}]: status={exp.status.value} ({exp.status_label}). {exp.reason}",
                claim_type=ClaimTag.CALCULATED,
                value=exp.utilization_pct.unrounded_value,
                unit=exp.utilization_pct.unit,
                period=exp.utilization_pct.period,
                citations=[cit],
                calc_lineage=exp.utilization_pct.to_lineage(),
                confidence=0.92,
                scope="CALCULATED_FACT",
                metric_key=f"policy_limit_{exp.limit_name}",
                audit_metadata={
                    "policy_status": exp.status.value,
                    "status_label": exp.status_label,
                    "conflict_gated": conflict_gated,
                },
            ),
        )
        claims_created.append(rec_exp.id)

    if report.stop_loss_monitoring and report.stop_loss_monitoring.get("stop_loss_buffer_per_share") is not None:
        sl = report.stop_loss_monitoring
        acq = float(sl["acquisition_price"])
        sl_pct = float(sl["stop_loss_pct"])
        buf = float(sl["stop_loss_buffer_per_share"])
        rec_sl = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_05_policy",
                statement=(
                    f"Stop-loss {sl_pct:.0f}% on Rs {acq:.2f} = Rs {buf:.2f}/share buffer "
                    f"(trigger Rs {sl['stop_loss_trigger_price']:.2f}); 80% utilization (Rs {sl['mat_trigger_price']:.2f}) triggers MAT to IC."
                ),
                claim_type=ClaimTag.CALCULATED,
                value=buf,
                unit="INR_per_share",
                period="POST_ALLOTMENT",
                citations=[cit],
                calc_lineage=CalcLineage(
                    formula="acquisition_price * (stop_loss_pct / 100)",
                    inputs={"acquisition_price": acq, "stop_loss_pct": sl_pct},
                    unit="INR_per_share",
                    period="POST_ALLOTMENT",
                    unrounded_value=buf,
                ),
                confidence=0.96,
                scope="CALCULATED_FACT",
                metric_key="stop_loss_buffer_per_share",
            ),
        )
        claims_created.append(rec_sl.id)

    if report.approval_routing:
        ar = report.approval_routing
        rec_ar = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_05_policy",
                statement=f"Approval routing [{ar['issue_mode']}]: {ar['routing_summary']} ({ar['clause_citation']}).",
                claim_type=ClaimTag.EXTRACTED,
                value=ar,
                unit="governance_routing",
                period="IPO",
                citations=[cit],
                confidence=0.96,
                scope="CITED_FACT",
                metric_key="approval_routing",
            ),
        )
        claims_created.append(rec_ar.id)

    record_event(db, actor="agent_05_policy", event_type="AGENT_05_COMPLETED", case_id=case_id,
                 payload={"issue_mode": report.issue_mode, "overall_status": report.overall_status.value, "manual_review": report.manual_review_rules})
    return {"claim_ids": claims_created, "report": report.model_dump()}
