"""Pure deterministic financial analysis engine (Invariant 2: Zero LLM arithmetic).

All functions operate on unrounded floats and return CalcResult with full formula lineage
(formula, inputs, unit, period, unrounded_value, flags). Rounding happens only at display/export.
"""
from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel, Field
from ..schemas.claims import CalcLineage


# Standard edge-case flags
FLAG_DIV_BY_ZERO = "DIV_BY_ZERO"
FLAG_NEGATIVE_DENOMINATOR = "NEGATIVE_DENOMINATOR"
FLAG_NON_COMPARABLE_PERIOD = "NON_COMPARABLE_PERIOD"
FLAG_STUB_PERIOD = "STUB_PERIOD"
FLAG_NON_ANNUALISED = "NON_ANNUALISED"
FLAG_MISSING_INPUT = "MISSING_INPUT"
FLAG_PROFIT_CASH_DIVERGENCE = "PROFIT_CASH_DIVERGENCE"
FLAG_NEGATIVE_NET_DEBT = "NEGATIVE_NET_DEBT"
FLAG_NEGATIVE_PAT = "NEGATIVE_PAT"
FLAG_PROXY_REVENUE_FOR_COGS = "PROXY_REVENUE_FOR_COGS"
FLAG_BASIS_DISCREPANCY = "BASIS_DISCREPANCY"

UNIT_DISPLAY_MAP = {
    "INR_mn": "INR Million",
    "INR_cr": "INR Cr",
    "INR_per_share": "INR",
    "INR": "INR",
    "pct": "%",
    "bps": "bps",
    "days": "days",
    "x": "x",
    "ratio": "ratio",
    "notches": "notches",
}


class CalcResult(BaseModel):
    metric: str
    formula: str
    inputs: dict[str, float] = Field(default_factory=dict)
    unit: str
    currency: str = "INR"
    display_unit: Optional[str] = None
    basis: Optional[str] = None
    period: str
    unrounded_value: Optional[float] = None
    flags: list[str] = Field(default_factory=list)

    def model_post_init(self, __context: Any) -> None:
        if self.display_unit is None:
            self.display_unit = UNIT_DISPLAY_MAP.get(self.unit, self.unit)

    def rounded(self, digits: int = 2) -> Optional[float]:
        """Display/export helper; never mutates unrounded_value."""
        if self.unrounded_value is None:
            return None
        return round(self.unrounded_value, digits)

    def to_lineage(self) -> CalcLineage:
        return CalcLineage(
            formula=self.formula,
            inputs=dict(self.inputs),
            unit=self.unit,
            period=self.period,
            unrounded_value=self.unrounded_value,
            flags=list(self.flags),
        )


class PeriodFinancials(BaseModel):
    period: str = Field(min_length=1)
    months: int = Field(default=12, ge=1, le=24)
    days_in_period: Optional[float] = None
    currency: str = "INR"
    unit: str = "INR Million"
    is_annualised: Optional[bool] = None
    revenue: Optional[float] = None
    other_income: Optional[float] = None
    total_income: Optional[float] = None
    ebitda: Optional[float] = None
    ebit: Optional[float] = None
    pat: Optional[float] = None
    operating_cash_flow: Optional[float] = None
    total_debt: Optional[float] = None
    cash_and_equivalents: Optional[float] = None
    shareholders_equity: Optional[float] = None
    average_shareholders_equity: Optional[float] = None
    capital_employed: Optional[float] = None
    trade_receivables: Optional[float] = None
    inventory: Optional[float] = None
    trade_payables: Optional[float] = None
    cogs: Optional[float] = None
    basic_eps: Optional[float] = None
    diluted_eps: Optional[float] = None


class PeriodMetrics(BaseModel):
    period: str
    months: int
    ebitda_margin: CalcResult
    pat_margin: CalcResult
    pat_margin_total_income: Optional[CalcResult] = None
    roe: CalcResult
    roe_average_nw: Optional[CalcResult] = None
    roce: CalcResult
    net_debt: CalcResult
    debt_to_equity: CalcResult
    net_debt_to_ebitda: CalcResult
    ocf_to_pat: CalcResult
    ocf_to_ebitda: CalcResult
    working_capital: dict[str, CalcResult]


class PeriodTransition(BaseModel):
    from_period: str
    to_period: str
    revenue_growth: CalcResult
    margin_bridge: dict[str, CalcResult]


class FinancialAnalysisReport(BaseModel):
    periods: list[PeriodMetrics]
    transitions: list[PeriodTransition]
    revenue_cagr: Optional[CalcResult] = None
    all_flags: list[str] = Field(default_factory=list)
    lineage: list[CalcResult] = Field(default_factory=list)
    discrepancies: list[dict[str, Any]] = Field(default_factory=list)


def _safe_ratio(
    metric: str,
    formula: str,
    numerator: Optional[float],
    denominator: Optional[float],
    num_name: str,
    den_name: str,
    unit: str,
    period: str,
    scale: float = 1.0,
    extra_flags: Optional[list[str]] = None,
    allow_negative_denominator: bool = False,
    basis: Optional[str] = None,
) -> CalcResult:
    flags = list(extra_flags or [])
    inputs: dict[str, float] = {}
    if numerator is not None:
        inputs[num_name] = float(numerator)
    if denominator is not None:
        inputs[den_name] = float(denominator)
    if numerator is None or denominator is None:
        flags.append(FLAG_MISSING_INPUT)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit=unit, basis=basis, period=period,
                          unrounded_value=None, flags=sorted(set(flags)))
    den = float(denominator)
    num = float(numerator)
    if den == 0.0:
        flags.append(FLAG_DIV_BY_ZERO)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit=unit, basis=basis, period=period,
                          unrounded_value=None, flags=sorted(set(flags)))
    if den < 0.0 and not allow_negative_denominator:
        flags.append(FLAG_NEGATIVE_DENOMINATOR)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit=unit, basis=basis, period=period,
                          unrounded_value=None, flags=sorted(set(flags)))
    return CalcResult(
        metric=metric,
        formula=formula,
        inputs=inputs,
        unit=unit,
        basis=basis,
        period=period,
        unrounded_value=(num / den) * scale,
        flags=sorted(set(flags)),
    )


def _stub_flags(p: PeriodFinancials) -> list[str]:
    if p.months != 12 or p.is_annualised is False:
        return [FLAG_STUB_PERIOD, FLAG_NON_ANNUALISED]
    return []


def revenue_growth(curr: PeriodFinancials, prev: PeriodFinancials) -> CalcResult:
    period_label = f"{prev.period}->{curr.period}"
    formula = "(curr_revenue - prev_revenue) / prev_revenue * 100"
    flags: list[str] = []
    inputs: dict[str, float] = {}
    if curr.revenue is not None:
        inputs["curr_revenue"] = float(curr.revenue)
    if prev.revenue is not None:
        inputs["prev_revenue"] = float(prev.revenue)
    if curr.months != prev.months:
        flags.append(FLAG_NON_COMPARABLE_PERIOD)
        inputs["curr_months"] = float(curr.months)
        inputs["prev_months"] = float(prev.months)
        return CalcResult(metric="revenue_growth", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    if curr.revenue is None or prev.revenue is None:
        flags.append(FLAG_MISSING_INPUT)
        return CalcResult(metric="revenue_growth", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    if prev.revenue == 0.0:
        flags.append(FLAG_DIV_BY_ZERO)
        return CalcResult(metric="revenue_growth", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    if prev.revenue < 0.0:
        flags.append(FLAG_NEGATIVE_DENOMINATOR)
        return CalcResult(metric="revenue_growth", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    val = ((float(curr.revenue) - float(prev.revenue)) / float(prev.revenue)) * 100.0
    return CalcResult(metric="revenue_growth", formula=formula, inputs=inputs, unit="pct",
                      period=period_label, unrounded_value=val, flags=sorted(set(flags)))


def revenue_cagr(start: PeriodFinancials, end: PeriodFinancials, years: float) -> CalcResult:
    period_label = f"{start.period}->{end.period}"
    formula = "((end_revenue / start_revenue) ** (1 / years) - 1) * 100"
    flags: list[str] = []
    inputs: dict[str, float] = {"years": float(years)}
    if start.revenue is not None:
        inputs["start_revenue"] = float(start.revenue)
    if end.revenue is not None:
        inputs["end_revenue"] = float(end.revenue)
    if start.months != end.months:
        flags.append(FLAG_NON_COMPARABLE_PERIOD)
        return CalcResult(metric="revenue_cagr", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    if start.revenue is None or end.revenue is None:
        flags.append(FLAG_MISSING_INPUT)
        return CalcResult(metric="revenue_cagr", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    if years <= 0.0:
        flags.append(FLAG_DIV_BY_ZERO if years == 0.0 else FLAG_NEGATIVE_DENOMINATOR)
        return CalcResult(metric="revenue_cagr", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    if start.revenue == 0.0:
        flags.append(FLAG_DIV_BY_ZERO)
        return CalcResult(metric="revenue_cagr", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    if start.revenue < 0.0 or end.revenue < 0.0:
        flags.append(FLAG_NEGATIVE_DENOMINATOR)
        return CalcResult(metric="revenue_cagr", formula=formula, inputs=inputs, unit="pct",
                          period=period_label, unrounded_value=None, flags=sorted(set(flags)))
    val = ((float(end.revenue) / float(start.revenue)) ** (1.0 / float(years)) - 1.0) * 100.0
    return CalcResult(metric="revenue_cagr", formula=formula, inputs=inputs, unit="pct",
                      period=period_label, unrounded_value=val, flags=sorted(set(flags)))


def ebitda_margin(p: PeriodFinancials) -> CalcResult:
    extra = _stub_flags(p)
    return _safe_ratio(
        "ebitda_margin", "ebitda / revenue * 100",
        p.ebitda, p.revenue, "ebitda", "revenue", "pct", p.period, scale=100.0, extra_flags=extra,
        basis="Revenue from Operations",
    )


def pat_margin(p: PeriodFinancials) -> CalcResult:
    extra = _stub_flags(p)
    if p.pat is not None and p.pat < 0.0:
        extra.append(FLAG_NEGATIVE_PAT)
    return _safe_ratio(
        "pat_margin", "pat / revenue * 100",
        p.pat, p.revenue, "pat", "revenue", "pct", p.period, scale=100.0, extra_flags=extra,
        basis="Revenue from Operations",
    )


def pat_margin_total_income(p: PeriodFinancials) -> CalcResult:
    extra = _stub_flags(p)
    if p.pat is not None and p.pat < 0.0:
        extra.append(FLAG_NEGATIVE_PAT)
    tot_inc = p.total_income
    if tot_inc is None and p.revenue is not None and p.other_income is not None:
        tot_inc = float(p.revenue) + float(p.other_income)
    return _safe_ratio(
        "pat_margin_total_income", "pat / total_income * 100",
        p.pat, tot_inc, "pat", "total_income", "pct", p.period, scale=100.0, extra_flags=extra,
        basis="Total Income",
    )


def margin_bridge(curr: PeriodFinancials, prev: PeriodFinancials) -> dict[str, CalcResult]:
    period_label = f"{prev.period}->{curr.period}"
    non_comp = [FLAG_NON_COMPARABLE_PERIOD] if curr.months != prev.months else []
    curr_em = ebitda_margin(curr)
    prev_em = ebitda_margin(prev)
    curr_pm = pat_margin(curr)
    prev_pm = pat_margin(prev)

    def _bps_diff(metric: str, c: CalcResult, pr: CalcResult, name: str) -> CalcResult:
        flags = sorted(set(non_comp + ([FLAG_MISSING_INPUT] if c.unrounded_value is None or pr.unrounded_value is None else [])))
        inputs: dict[str, float] = {}
        if c.unrounded_value is not None:
            inputs[f"curr_{name}_pct"] = c.unrounded_value
        if pr.unrounded_value is not None:
            inputs[f"prev_{name}_pct"] = pr.unrounded_value
        val = None if (c.unrounded_value is None or pr.unrounded_value is None) else (c.unrounded_value - pr.unrounded_value) * 100.0
        return CalcResult(
            metric=metric,
            formula=f"(curr_{name}_pct - prev_{name}_pct) * 100",
            inputs=inputs,
            unit="bps",
            period=period_label,
            unrounded_value=val,
            flags=flags,
        )

    def _abs_delta(metric: str, c_val: Optional[float], p_val: Optional[float], name: str) -> CalcResult:
        flags = list(non_comp)
        inputs: dict[str, float] = {}
        if c_val is not None:
            inputs[f"curr_{name}"] = float(c_val)
        if p_val is not None:
            inputs[f"prev_{name}"] = float(p_val)
        if c_val is None or p_val is None:
            flags.append(FLAG_MISSING_INPUT)
            val = None
        else:
            val = float(c_val) - float(p_val)
        return CalcResult(
            metric=metric,
            formula=f"curr_{name} - prev_{name}",
            inputs=inputs,
            unit="INR_mn",
            period=period_label,
            unrounded_value=val,
            flags=sorted(set(flags)),
        )

    return {
        "ebitda_margin_change_bps": _bps_diff("ebitda_margin_change_bps", curr_em, prev_em, "ebitda_margin"),
        "pat_margin_change_bps": _bps_diff("pat_margin_change_bps", curr_pm, prev_pm, "pat_margin"),
        "revenue_delta": _abs_delta("revenue_delta", curr.revenue, prev.revenue, "revenue"),
        "ebitda_delta": _abs_delta("ebitda_delta", curr.ebitda, prev.ebitda, "ebitda"),
        "pat_delta": _abs_delta("pat_delta", curr.pat, prev.pat, "pat"),
    }


def roe(p: PeriodFinancials) -> CalcResult:
    extra = _stub_flags(p)
    if p.pat is not None and p.pat < 0.0:
        extra.append(FLAG_NEGATIVE_PAT)
    return _safe_ratio(
        "roe", "pat / shareholders_equity * 100",
        p.pat, p.shareholders_equity, "pat", "shareholders_equity", "pct", p.period, scale=100.0, extra_flags=extra,
        basis="Closing Net Worth",
    )


def roe_average_nw(p: PeriodFinancials) -> CalcResult:
    extra = _stub_flags(p)
    if p.pat is not None and p.pat < 0.0:
        extra.append(FLAG_NEGATIVE_PAT)
    return _safe_ratio(
        "roe_average_nw", "pat / average_shareholders_equity * 100",
        p.pat, p.average_shareholders_equity, "pat", "average_shareholders_equity", "pct", p.period,
        scale=100.0, extra_flags=extra, basis="Average Net Worth",
    )


def pat_in_cr(p: PeriodFinancials) -> CalcResult:
    extra = _stub_flags(p)
    if p.pat is not None and p.pat < 0.0:
        extra.append(FLAG_NEGATIVE_PAT)
    if p.pat is None:
        return CalcResult(
            metric="pat_cr", formula="pat_mn / 10", inputs={}, unit="INR_cr",
            period=p.period, unrounded_value=None, flags=sorted(set(extra + [FLAG_MISSING_INPUT])),
        )
    val = float(p.pat) / 10.0
    return CalcResult(
        metric="pat_cr", formula="pat_mn / 10", inputs={"pat_mn": float(p.pat)},
        unit="INR_cr", period=p.period, unrounded_value=val, flags=sorted(set(extra)),
    )


def roce(p: PeriodFinancials) -> CalcResult:
    extra = _stub_flags(p)
    ce = p.capital_employed
    formula = "ebit / capital_employed * 100"
    inputs: dict[str, float] = {}
    if ce is None and p.shareholders_equity is not None and p.total_debt is not None:
        ce = float(p.shareholders_equity) + float(p.total_debt)
        formula = "ebit / (shareholders_equity + total_debt) * 100"
        inputs["shareholders_equity"] = float(p.shareholders_equity)
        inputs["total_debt"] = float(p.total_debt)
    res = _safe_ratio(
        "roce", formula, p.ebit, ce, "ebit", "capital_employed", "pct", p.period, scale=100.0, extra_flags=extra,
    )
    if inputs:
        res.inputs.update(inputs)
    return res


def net_debt(p: PeriodFinancials) -> CalcResult:
    formula = "total_debt - cash_and_equivalents"
    inputs: dict[str, float] = {}
    flags: list[str] = []
    if p.total_debt is not None:
        inputs["total_debt"] = float(p.total_debt)
    if p.cash_and_equivalents is not None:
        inputs["cash_and_equivalents"] = float(p.cash_and_equivalents)
    if p.total_debt is None or p.cash_and_equivalents is None:
        flags.append(FLAG_MISSING_INPUT)
        return CalcResult(metric="net_debt", formula=formula, inputs=inputs, unit="INR_mn",
                          period=p.period, unrounded_value=None, flags=flags)
    val = float(p.total_debt) - float(p.cash_and_equivalents)
    if val < 0.0:
        flags.append(FLAG_NEGATIVE_NET_DEBT)
    return CalcResult(metric="net_debt", formula=formula, inputs=inputs, unit="INR_mn",
                      period=p.period, unrounded_value=val, flags=flags)


def debt_to_equity(p: PeriodFinancials) -> CalcResult:
    return _safe_ratio(
        "debt_to_equity", "total_debt / shareholders_equity",
        p.total_debt, p.shareholders_equity, "total_debt", "shareholders_equity", "ratio", p.period, scale=1.0,
    )


def net_debt_to_ebitda(p: PeriodFinancials) -> CalcResult:
    nd = net_debt(p)
    extra = _stub_flags(p)
    if FLAG_NEGATIVE_NET_DEBT in nd.flags:
        extra.append(FLAG_NEGATIVE_NET_DEBT)
    res = _safe_ratio(
        "net_debt_to_ebitda", "(total_debt - cash_and_equivalents) / ebitda",
        nd.unrounded_value, p.ebitda, "net_debt", "ebitda", "x", p.period, scale=1.0, extra_flags=extra,
    )
    res.inputs.update(nd.inputs)
    return res


def working_capital_days(p: PeriodFinancials, days_in_period: Optional[float] = None) -> dict[str, CalcResult]:
    if days_in_period is not None:
        days = float(days_in_period)
    elif p.days_in_period is not None:
        days = float(p.days_in_period)
    else:
        days = 365.0 * p.months / 12.0
    extra = _stub_flags(p)

    rec_days = _safe_ratio(
        "receivable_days", "(trade_receivables / revenue) * days_in_period",
        p.trade_receivables, p.revenue, "trade_receivables", "revenue", "days",
        p.period, scale=days, extra_flags=extra,
    )
    rec_days.inputs["days_in_period"] = days

    denom = p.cogs if p.cogs is not None else p.revenue
    denom_name = "cogs" if p.cogs is not None else "revenue"
    cogs_extra = list(extra) + ([FLAG_PROXY_REVENUE_FOR_COGS] if p.cogs is None and p.revenue is not None else [])

    inv_days = _safe_ratio(
        "inventory_days", f"(inventory / {denom_name}) * days_in_period",
        p.inventory, denom, "inventory", denom_name, "days",
        p.period, scale=days, extra_flags=cogs_extra,
    )
    inv_days.inputs["days_in_period"] = days

    pay_days = _safe_ratio(
        "payable_days", f"(trade_payables / {denom_name}) * days_in_period",
        p.trade_payables, denom, "trade_payables", denom_name, "days",
        p.period, scale=days, extra_flags=cogs_extra,
    )
    pay_days.inputs["days_in_period"] = days

    ccc_flags = sorted(set(rec_days.flags + inv_days.flags + pay_days.flags))
    ccc_inputs: dict[str, float] = {}
    if rec_days.unrounded_value is not None:
        ccc_inputs["receivable_days"] = rec_days.unrounded_value
    if inv_days.unrounded_value is not None:
        ccc_inputs["inventory_days"] = inv_days.unrounded_value
    if pay_days.unrounded_value is not None:
        ccc_inputs["payable_days"] = pay_days.unrounded_value

    if any(x.unrounded_value is None for x in (rec_days, inv_days, pay_days)):
        ccc_val = None
    else:
        ccc_val = rec_days.unrounded_value + inv_days.unrounded_value - pay_days.unrounded_value  # type: ignore[operator]

    ccc = CalcResult(
        metric="net_working_capital_days",
        formula="receivable_days + inventory_days - payable_days",
        inputs=ccc_inputs,
        unit="days",
        period=p.period,
        unrounded_value=ccc_val,
        flags=ccc_flags,
    )
    return {
        "receivable_days": rec_days,
        "inventory_days": inv_days,
        "payable_days": pay_days,
        "net_working_capital_days": ccc,
    }


def ocf_conversion(p: PeriodFinancials) -> dict[str, CalcResult]:
    extra_pat = _stub_flags(p)
    if p.pat is not None and p.pat < 0.0:
        extra_pat.append(FLAG_NEGATIVE_PAT)
    ocf_pat = _safe_ratio(
        "ocf_to_pat", "operating_cash_flow / pat * 100",
        p.operating_cash_flow, p.pat, "operating_cash_flow", "pat", "pct", p.period,
        scale=100.0, extra_flags=extra_pat,
    )
    if (
        p.pat is not None
        and p.pat > 0.0
        and p.operating_cash_flow is not None
        and (p.operating_cash_flow <= 0.0 or (p.operating_cash_flow / p.pat) < 0.5)
    ):
        if FLAG_PROFIT_CASH_DIVERGENCE not in ocf_pat.flags:
            ocf_pat.flags = sorted(set(ocf_pat.flags + [FLAG_PROFIT_CASH_DIVERGENCE]))

    extra_eb = _stub_flags(p)
    ocf_ebitda = _safe_ratio(
        "ocf_to_ebitda", "operating_cash_flow / ebitda * 100",
        p.operating_cash_flow, p.ebitda, "operating_cash_flow", "ebitda", "pct", p.period,
        scale=100.0, extra_flags=extra_eb,
    )
    return {"ocf_to_pat": ocf_pat, "ocf_to_ebitda": ocf_ebitda}


def _reconcile_period_discrepancies(
    p: PeriodFinancials,
    pm_rev: CalcResult,
    pm_tot: Optional[CalcResult],
    r_close: CalcResult,
    r_avg: Optional[CalcResult],
) -> list[dict[str, Any]]:
    """Preserve calculation basis discrepancies without silently overwriting either basis."""
    out: list[dict[str, Any]] = []
    if pm_rev.unrounded_value is not None and pm_tot is not None and pm_tot.unrounded_value is not None:
        if abs(pm_rev.unrounded_value - pm_tot.unrounded_value) > 1e-6:
            out.append({
                "kind": "PAT_MARGIN_BASIS",
                "period": p.period,
                "revenue_basis_pct": pm_rev.rounded(2),
                "revenue_basis_unrounded": pm_rev.unrounded_value,
                "total_income_basis_pct": pm_tot.rounded(2),
                "total_income_basis_unrounded": pm_tot.unrounded_value,
                "detail": (
                    f"{p.period} PAT margin is {pm_rev.rounded(2):.2f}% on Revenue from Operations "
                    f"vs {pm_tot.rounded(2):.2f}% on Total Income (RHP KPI basis)."
                ),
            })
    if r_close.unrounded_value is not None and r_avg is not None and r_avg.unrounded_value is not None:
        if abs(r_close.unrounded_value - r_avg.unrounded_value) > 1e-6:
            out.append({
                "kind": "NET_WORTH_BASIS",
                "period": p.period,
                "closing_nw_roe_pct": r_close.rounded(2),
                "closing_nw_roe_unrounded": r_close.unrounded_value,
                "average_nw_roe_pct": r_avg.rounded(2),
                "average_nw_roe_unrounded": r_avg.unrounded_value,
                "detail": (
                    f"{p.period} RoNW/ROE is {r_close.rounded(2):.2f}% on Closing Net Worth "
                    f"vs {r_avg.rounded(2):.2f}% on Average Net Worth (RHP RoNW basis)."
                ),
            })
    if p.months != 12 and p.pat is not None and p.pat < 0.0:
        pat_cr = p.pat / 10.0
        # Explicitly surface rounding sensitivity such as Rs (177.37)M -> Rs (17.74) Cr vs Rs (17.73) Cr
        if abs(abs(pat_cr) * 100.0 - round(abs(pat_cr) * 100.0)) > 1e-6:
            out.append({
                "kind": "STUB_LOSS_ROUNDING",
                "period": p.period,
                "pat_mn": p.pat,
                "pat_cr_unrounded": pat_cr,
                "pat_cr_rounded": round(pat_cr, 2),
                "detail": (
                    f"{p.period} stub PAT is INR {p.pat:.2f} Million = INR {pat_cr:.4f} Cr "
                    f"(rounds to INR {round(pat_cr, 2):.2f} Cr; preserve any reference truncation differences)."
                ),
            })
    return out


def analyze_financials(periods: list[PeriodFinancials]) -> FinancialAnalysisReport:
    """Analyze a chronological series of PeriodFinancials with full lineage and flags."""
    period_metrics: list[PeriodMetrics] = []
    transitions: list[PeriodTransition] = []
    lineage: list[CalcResult] = []
    flags: set[str] = set()
    discrepancies: list[dict[str, Any]] = []

    for p in periods:
        em = ebitda_margin(p)
        pm = pat_margin(p)
        pm_tot = pat_margin_total_income(p) if (p.total_income is not None or p.other_income is not None) else None
        r_roe = roe(p)
        r_roe_avg = roe_average_nw(p) if p.average_shareholders_equity is not None else None
        r_roce = roce(p)
        nd = net_debt(p)
        dte = debt_to_equity(p)
        nd_eb = net_debt_to_ebitda(p)
        ocf = ocf_conversion(p)
        wc = working_capital_days(p)

        pm_obj = PeriodMetrics(
            period=p.period,
            months=p.months,
            ebitda_margin=em,
            pat_margin=pm,
            pat_margin_total_income=pm_tot,
            roe=r_roe,
            roe_average_nw=r_roe_avg,
            roce=r_roce,
            net_debt=nd,
            debt_to_equity=dte,
            net_debt_to_ebitda=nd_eb,
            ocf_to_pat=ocf["ocf_to_pat"],
            ocf_to_ebitda=ocf["ocf_to_ebitda"],
            working_capital=wc,
        )
        period_metrics.append(pm_obj)
        items = [em, pm, r_roe, r_roce, nd, dte, nd_eb, ocf["ocf_to_pat"], ocf["ocf_to_ebitda"], *wc.values()]
        if pm_tot is not None:
            items.append(pm_tot)
        if r_roe_avg is not None:
            items.append(r_roe_avg)
        for item in items:
            lineage.append(item)
            flags.update(item.flags)
        discrepancies.extend(_reconcile_period_discrepancies(p, pm, pm_tot, r_roe, r_roe_avg))

    for prev_p, curr_p in zip(periods, periods[1:]):
        rg = revenue_growth(curr_p, prev_p)
        mb = margin_bridge(curr_p, prev_p)
        transitions.append(PeriodTransition(
            from_period=prev_p.period,
            to_period=curr_p.period,
            revenue_growth=rg,
            margin_bridge=mb,
        ))
        for item in [rg, *mb.values()]:
            lineage.append(item)
            flags.update(item.flags)

    full_years = [p for p in periods if p.months == 12]
    cagr_res: Optional[CalcResult] = None
    if len(full_years) >= 2:
        cagr_res = revenue_cagr(full_years[0], full_years[-1], float(len(full_years) - 1))
        lineage.append(cagr_res)
        flags.update(cagr_res.flags)
    if discrepancies:
        flags.add(FLAG_BASIS_DISCREPANCY)

    return FinancialAnalysisReport(
        periods=period_metrics,
        transitions=transitions,
        revenue_cagr=cagr_res,
        all_flags=sorted(flags),
        lineage=lineage,
        discrepancies=discrepancies,
    )
