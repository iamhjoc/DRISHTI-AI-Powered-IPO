"""Pure deterministic valuation engine (Invariant 2: Zero LLM arithmetic).

Computes implied market cap, EV, P/E, P/B, EV/EBITDA at floor and cap prices,
narrow & broad peer multiple summaries, implied peer-based share prices, and
Bull/Base/Bear sensitivity ranges with full CalcResult lineage.
"""
from __future__ import annotations
import statistics
from typing import Any, Optional
from pydantic import BaseModel, Field
from .calc_financials import (
    CalcResult,
    FLAG_BASIS_DISCREPANCY,
    FLAG_DIV_BY_ZERO,
    FLAG_MISSING_INPUT,
    FLAG_NEGATIVE_DENOMINATOR,
    FLAG_NON_ANNUALISED,
    FLAG_NON_COMPARABLE_PERIOD,
    FLAG_STUB_PERIOD,
)

FLAG_EXCLUDED_NON_POSITIVE_PEER = "EXCLUDED_NON_POSITIVE_PEER"
FLAG_NO_VALID_PEERS = "NO_VALID_PEERS"
FLAG_INVALID_PRICE_BAND = "INVALID_PRICE_BAND"
FLAG_NEGATIVE_EPS = "NEGATIVE_EPS"
FLAG_NON_ANNUALISED_EPS = "NON_ANNUALISED_EPS"


class PeerMultiple(BaseModel):
    name: str = Field(min_length=1)
    peer_group: str = Field(default="narrow")  # "narrow" or "broad"
    pe: Optional[float] = None
    pb: Optional[float] = None
    ev_ebitda: Optional[float] = None
    ronw_pct: Optional[float] = None
    eps_basic: Optional[float] = None
    eps_diluted: Optional[float] = None
    nav_per_share: Optional[float] = None
    revenue_mn: Optional[float] = None
    closing_price: Optional[float] = None


class ScenarioSpec(BaseModel):
    name: str  # "Bear", "Base", "Bull"
    multiple_multiplier: float = 1.0
    earnings_multiplier: float = 1.0


DEFAULT_SCENARIOS = [
    ScenarioSpec(name="Bear", multiple_multiplier=0.80, earnings_multiplier=0.90),
    ScenarioSpec(name="Base", multiple_multiplier=1.00, earnings_multiplier=1.00),
    ScenarioSpec(name="Bull", multiple_multiplier=1.15, earnings_multiplier=1.10),
]


class ValuationInputs(BaseModel):
    price_floor: float
    price_cap: float
    post_issue_shares_mn: Optional[float] = None
    pre_issue_shares_mn: Optional[float] = None
    fresh_issue_size_mn: Optional[float] = None
    ofs_shares: Optional[float] = None
    employee_discount_per_share: float = 0.0
    employee_reserved_shares: float = 0.0
    advertised_ofs_cr_floor: Optional[float] = None
    advertised_ofs_cr_cap: Optional[float] = None
    pat_mn: Optional[float] = None
    ebitda_mn: Optional[float] = None
    net_worth_mn: Optional[float] = None
    pre_issue_net_worth_mn: Optional[float] = None
    total_debt_mn: float = 0.0
    cash_mn: float = 0.0
    financial_period: str = "FY2025"
    period_months: int = 12
    is_stub_period: bool = False
    basic_eps: Optional[float] = None
    diluted_eps: Optional[float] = None
    reference_pe_floor: Optional[float] = None
    reference_pe_cap: Optional[float] = None
    peers: list[PeerMultiple] = Field(default_factory=list)
    scenarios: Optional[list[ScenarioSpec]] = None


class PricePointValuation(BaseModel):
    label: str  # "IPO_FLOOR" or "IPO_CAP"
    price_per_share: float
    post_issue_shares_mn: Optional[float] = None
    market_cap_mn: CalcResult
    market_cap_cr: CalcResult
    enterprise_value_mn: CalcResult
    pe: CalcResult
    pe_diluted_eps: Optional[CalcResult] = None
    ofs_gross_cr: Optional[CalcResult] = None
    ofs_net_cr: Optional[CalcResult] = None
    pb: CalcResult
    ev_ebitda: CalcResult


class PeerGroupStats(BaseModel):
    group: str
    pe: dict[str, CalcResult]
    pb: dict[str, CalcResult]
    ev_ebitda: dict[str, CalcResult]


class SensitivityPoint(BaseModel):
    scenario: str
    basis_multiple: str
    applied_multiple: CalcResult
    implied_equity_mn: CalcResult
    implied_price: CalcResult
    upside_vs_cap_pct: CalcResult


class ValuationReport(BaseModel):
    floor: PricePointValuation
    cap: PricePointValuation
    narrow_peers: PeerGroupStats
    broad_peers: PeerGroupStats
    implied_from_narrow_median: dict[str, CalcResult]
    implied_from_broad_median: dict[str, CalcResult]
    sensitivity: list[SensitivityPoint]
    all_flags: list[str] = Field(default_factory=list)
    lineage: list[CalcResult] = Field(default_factory=list)
    discrepancies: list[dict[str, Any]] = Field(default_factory=list)


def _ratio(
    metric: str,
    formula: str,
    num: Optional[float],
    den: Optional[float],
    num_key: str,
    den_key: str,
    unit: str,
    period: str,
    scale: float = 1.0,
) -> CalcResult:
    flags: list[str] = []
    inputs: dict[str, float] = {}
    if num is not None:
        inputs[num_key] = float(num)
    if den is not None:
        inputs[den_key] = float(den)
    if num is None or den is None:
        flags.append(FLAG_MISSING_INPUT)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit=unit, period=period,
                          unrounded_value=None, flags=flags)
    d = float(den)
    n = float(num)
    if d == 0.0:
        flags.append(FLAG_DIV_BY_ZERO)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit=unit, period=period,
                          unrounded_value=None, flags=flags)
    if d < 0.0:
        flags.append(FLAG_NEGATIVE_DENOMINATOR)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit=unit, period=period,
                          unrounded_value=None, flags=flags)
    return CalcResult(metric=metric, formula=formula, inputs=inputs, unit=unit, period=period,
                      unrounded_value=(n / d) * scale, flags=flags)


def implied_market_cap(price: float, post_issue_shares_mn: Optional[float], label: str = "IPO") -> CalcResult:
    formula = "price_per_share * post_issue_shares_mn"
    inputs: dict[str, float] = {"price_per_share": float(price)}
    if post_issue_shares_mn is not None:
        inputs["post_issue_shares_mn"] = float(post_issue_shares_mn)
    if post_issue_shares_mn is None:
        return CalcResult(metric="implied_market_cap_mn", formula=formula, inputs=inputs, unit="INR_mn",
                          period=label, unrounded_value=None, flags=[FLAG_MISSING_INPUT])
    if price <= 0.0 or post_issue_shares_mn <= 0.0:
        flag = FLAG_DIV_BY_ZERO if (price == 0.0 or post_issue_shares_mn == 0.0) else FLAG_NEGATIVE_DENOMINATOR
        return CalcResult(metric="implied_market_cap_mn", formula=formula, inputs=inputs, unit="INR_mn",
                          period=label, unrounded_value=None, flags=[flag])
    val = float(price) * float(post_issue_shares_mn)
    return CalcResult(metric="implied_market_cap_mn", formula=formula, inputs=inputs, unit="INR_mn",
                      period=label, unrounded_value=val, flags=[])


def implied_market_cap_cr(market_cap_mn: CalcResult, label: str = "IPO") -> CalcResult:
    formula = "implied_market_cap_mn / 10"
    if market_cap_mn.unrounded_value is None:
        return CalcResult(metric="implied_market_cap_cr", formula=formula, inputs=dict(market_cap_mn.inputs),
                          unit="INR_cr", period=label, unrounded_value=None, flags=list(market_cap_mn.flags))
    return CalcResult(
        metric="implied_market_cap_cr",
        formula=formula,
        inputs={"implied_market_cap_mn": market_cap_mn.unrounded_value},
        unit="INR_cr",
        period=label,
        unrounded_value=market_cap_mn.unrounded_value / 10.0,
        flags=[],
    )


def implied_enterprise_value(
    market_cap_mn: Optional[float], total_debt_mn: float, cash_mn: float, label: str = "IPO"
) -> CalcResult:
    formula = "market_cap_mn + total_debt_mn - cash_mn"
    inputs: dict[str, float] = {"total_debt_mn": float(total_debt_mn), "cash_mn": float(cash_mn)}
    if market_cap_mn is None:
        return CalcResult(metric="implied_ev_mn", formula=formula, inputs=inputs, unit="INR_mn",
                          period=label, unrounded_value=None, flags=[FLAG_MISSING_INPUT])
    inputs["market_cap_mn"] = float(market_cap_mn)
    val = float(market_cap_mn) + float(total_debt_mn) - float(cash_mn)
    return CalcResult(metric="implied_ev_mn", formula=formula, inputs=inputs, unit="INR_mn",
                      period=label, unrounded_value=val, flags=[])


def implied_pe(
    market_cap_mn: Optional[float],
    pat_mn: Optional[float],
    label: str = "IPO",
    *,
    is_stub: bool = False,
) -> CalcResult:
    if is_stub:
        inputs: dict[str, float] = {}
        if market_cap_mn is not None:
            inputs["market_cap_mn"] = float(market_cap_mn)
        if pat_mn is not None:
            inputs["pat_mn"] = float(pat_mn)
        flags = [FLAG_STUB_PERIOD, FLAG_NON_COMPARABLE_PERIOD, FLAG_NON_ANNUALISED]
        if pat_mn is not None and pat_mn < 0.0:
            flags.append(FLAG_NEGATIVE_DENOMINATOR)
        return CalcResult(
            metric="implied_pe",
            formula="market_cap_mn / pat_mn",
            inputs=inputs,
            unit="x",
            period=label,
            unrounded_value=None,
            flags=sorted(set(flags)),
        )
    return _ratio("implied_pe", "market_cap_mn / pat_mn", market_cap_mn, pat_mn,
                  "market_cap_mn", "pat_mn", "x", label)


def implied_pe_from_eps(
    price: float,
    diluted_eps: Optional[float],
    label: str = "IPO",
    *,
    is_stub: bool = False,
) -> CalcResult:
    """Compute P/E = price / diluted_eps with strict negative-EPS and non-annualised stub guards."""
    formula = "price_per_share / diluted_eps"
    inputs: dict[str, float] = {"price_per_share": float(price)}
    if diluted_eps is not None:
        inputs["diluted_eps"] = float(diluted_eps)
    flags: list[str] = []
    if is_stub:
        flags.extend([FLAG_STUB_PERIOD, FLAG_NON_COMPARABLE_PERIOD, FLAG_NON_ANNUALISED_EPS])
        if diluted_eps is not None and diluted_eps < 0.0:
            flags.extend([FLAG_NEGATIVE_DENOMINATOR, FLAG_NEGATIVE_EPS])
        return CalcResult(
            metric="implied_pe_diluted_eps",
            formula=formula,
            inputs=inputs,
            unit="x",
            basis="RHP Diluted EPS (Guarded Stub)",
            period=label,
            unrounded_value=None,
            flags=sorted(set(flags)),
        )
    if diluted_eps is None:
        return CalcResult(
            metric="implied_pe_diluted_eps",
            formula=formula,
            inputs=inputs,
            unit="x",
            basis="RHP Diluted EPS",
            period=label,
            unrounded_value=None,
            flags=[FLAG_MISSING_INPUT],
        )
    eps = float(diluted_eps)
    if eps == 0.0:
        return CalcResult(
            metric="implied_pe_diluted_eps",
            formula=formula,
            inputs=inputs,
            unit="x",
            basis="RHP Diluted EPS",
            period=label,
            unrounded_value=None,
            flags=[FLAG_DIV_BY_ZERO],
        )
    if eps < 0.0 or price <= 0.0:
        return CalcResult(
            metric="implied_pe_diluted_eps",
            formula=formula,
            inputs=inputs,
            unit="x",
            basis="RHP Diluted EPS",
            period=label,
            unrounded_value=None,
            flags=sorted(set([FLAG_NEGATIVE_DENOMINATOR] + ([FLAG_NEGATIVE_EPS] if eps < 0.0 else []))),
        )
    return CalcResult(
        metric="implied_pe_diluted_eps",
        formula=formula,
        inputs=inputs,
        unit="x",
        basis="RHP Diluted EPS",
        period=label,
        unrounded_value=float(price) / eps,
        flags=[],
    )


def implied_ofs_gross_cr(ofs_shares: Optional[float], price: float, label: str = "IPO") -> CalcResult:
    formula = "(ofs_shares * price_per_share) / 10000000"
    inputs: dict[str, float] = {"price_per_share": float(price)}
    if ofs_shares is not None:
        inputs["ofs_shares"] = float(ofs_shares)
    if ofs_shares is None:
        return CalcResult(metric="ofs_gross_cr", formula=formula, inputs=inputs, unit="INR_cr",
                          basis="Gross Multiplication", period=label, unrounded_value=None, flags=[FLAG_MISSING_INPUT])
    val = (float(ofs_shares) * float(price)) / 10_000_000.0
    return CalcResult(metric="ofs_gross_cr", formula=formula, inputs=inputs, unit="INR_cr",
                      basis="Gross Multiplication", period=label, unrounded_value=val, flags=[])


def implied_ofs_net_cr(
    ofs_shares: Optional[float],
    price: float,
    discount_per_share: float = 0.0,
    discounted_shares: float = 0.0,
    label: str = "IPO",
) -> CalcResult:
    formula = "((ofs_shares * price_per_share) - (employee_reserved_shares * employee_discount_per_share)) / 10000000"
    inputs: dict[str, float] = {
        "price_per_share": float(price),
        "employee_discount_per_share": float(discount_per_share),
        "employee_reserved_shares": float(discounted_shares),
    }
    if ofs_shares is not None:
        inputs["ofs_shares"] = float(ofs_shares)
    if ofs_shares is None:
        return CalcResult(metric="ofs_net_cr", formula=formula, inputs=inputs, unit="INR_cr",
                          basis="Net of Employee Discount", period=label, unrounded_value=None, flags=[FLAG_MISSING_INPUT])
    gross_inr = float(ofs_shares) * float(price)
    disc_inr = float(discounted_shares) * float(discount_per_share)
    return CalcResult(
        metric="ofs_net_cr",
        formula=formula,
        inputs=inputs,
        unit="INR_cr",
        basis="Net of Employee Discount",
        period=label,
        unrounded_value=(gross_inr - disc_inr) / 10_000_000.0,
        flags=[],
    )


def implied_pb(market_cap_mn: Optional[float], net_worth_mn: Optional[float], label: str = "IPO") -> CalcResult:
    return _ratio("implied_pb", "market_cap_mn / net_worth_mn", market_cap_mn, net_worth_mn,
                  "market_cap_mn", "net_worth_mn", "x", label)


def implied_ev_ebitda(ev_mn: Optional[float], ebitda_mn: Optional[float], label: str = "IPO") -> CalcResult:
    return _ratio("implied_ev_ebitda", "ev_mn / ebitda_mn", ev_mn, ebitda_mn,
                  "ev_mn", "ebitda_mn", "x", label)


def peer_summary(peers: list[PeerMultiple], group: Optional[str] = None) -> dict[str, dict[str, CalcResult]]:
    filtered = [p for p in peers if group is None or p.peer_group == group]
    group_label = group or "all"
    out: dict[str, dict[str, CalcResult]] = {}

    for field in ("pe", "pb", "ev_ebitda"):
        raw_vals = [(p.name, getattr(p, field)) for p in filtered if getattr(p, field) is not None]
        flags: list[str] = []
        valid: dict[str, float] = {}
        for name, v in raw_vals:
            if v <= 0.0:
                flags.append(FLAG_EXCLUDED_NON_POSITIVE_PEER)
            else:
                valid[f"peer_{name}_{field}"] = float(v)
        vals = list(valid.values())
        if not vals:
            flags.append(FLAG_NO_VALID_PEERS)
            out[field] = {
                stat: CalcResult(
                    metric=f"peer_{group_label}_{field}_{stat}",
                    formula=f"{stat}(valid_peer_{field})",
                    inputs=valid,
                    unit="x",
                    period=group_label,
                    unrounded_value=None,
                    flags=sorted(set(flags)),
                )
                for stat in ("mean", "median", "min", "max")
            }
            continue
        stats_map = {
            "mean": statistics.fmean(vals),
            "median": statistics.median(vals),
            "min": min(vals),
            "max": max(vals),
        }
        out[field] = {
            stat: CalcResult(
                metric=f"peer_{group_label}_{field}_{stat}",
                formula=f"{stat}(valid_peer_{field})",
                inputs=valid,
                unit="x",
                period=group_label,
                unrounded_value=val,
                flags=sorted(set(flags)),
            )
            for stat, val in stats_map.items()
        }
    return out


def _resolve_shares(inputs: ValuationInputs, price: float) -> Optional[float]:
    if inputs.post_issue_shares_mn is not None:
        return float(inputs.post_issue_shares_mn)
    if inputs.pre_issue_shares_mn is not None and inputs.fresh_issue_size_mn is not None and price > 0.0:
        return float(inputs.pre_issue_shares_mn) + (float(inputs.fresh_issue_size_mn) / float(price))
    return None


def _resolve_net_worth(inputs: ValuationInputs) -> Optional[float]:
    if inputs.net_worth_mn is not None:
        return float(inputs.net_worth_mn)
    if inputs.pre_issue_net_worth_mn is not None and inputs.fresh_issue_size_mn is not None:
        return float(inputs.pre_issue_net_worth_mn) + float(inputs.fresh_issue_size_mn)
    return inputs.pre_issue_net_worth_mn


def _evaluate_price_point(inputs: ValuationInputs, price: float, label: str) -> PricePointValuation:
    shares = _resolve_shares(inputs, price)
    nw = _resolve_net_worth(inputs)
    is_stub = inputs.is_stub_period or inputs.period_months != 12
    mc_mn = implied_market_cap(price, shares, label=label)
    mc_cr = implied_market_cap_cr(mc_mn, label=label)
    ev_mn = implied_enterprise_value(mc_mn.unrounded_value, inputs.total_debt_mn, inputs.cash_mn, label=label)
    pe = implied_pe(mc_mn.unrounded_value, inputs.pat_mn, label=label, is_stub=is_stub)
    pe_eps = (
        implied_pe_from_eps(price, inputs.diluted_eps, label=label, is_stub=is_stub)
        if inputs.diluted_eps is not None or is_stub
        else None
    )
    ofs_gross = (
        implied_ofs_gross_cr(inputs.ofs_shares, price, label=label)
        if inputs.ofs_shares is not None
        else None
    )
    ofs_net = (
        implied_ofs_net_cr(
            inputs.ofs_shares, price, inputs.employee_discount_per_share, inputs.employee_reserved_shares, label=label
        )
        if inputs.ofs_shares is not None and inputs.employee_discount_per_share > 0
        else None
    )
    pb = implied_pb(mc_mn.unrounded_value, nw, label=label)
    ev_eb = implied_ev_ebitda(ev_mn.unrounded_value, inputs.ebitda_mn, label=label)
    return PricePointValuation(
        label=label,
        price_per_share=float(price),
        post_issue_shares_mn=shares,
        market_cap_mn=mc_mn,
        market_cap_cr=mc_cr,
        enterprise_value_mn=ev_mn,
        pe=pe,
        pe_diluted_eps=pe_eps,
        ofs_gross_cr=ofs_gross,
        ofs_net_cr=ofs_net,
        pb=pb,
        ev_ebitda=ev_eb,
    )


def _implied_price_from_peer(
    metric: str,
    peer_multiple: CalcResult,
    driver_mn: Optional[float],
    driver_name: str,
    shares_mn: Optional[float],
    net_debt_mn: float = 0.0,
    is_ev_based: bool = False,
    group_label: str = "narrow",
) -> CalcResult:
    period = f"PEER_{group_label.upper()}"
    if is_ev_based:
        formula = f"(peer_multiple * {driver_name} - net_debt_mn) / post_issue_shares_mn"
    else:
        formula = f"(peer_multiple * {driver_name}) / post_issue_shares_mn"
    inputs: dict[str, float] = {}
    flags = list(peer_multiple.flags)
    if peer_multiple.unrounded_value is not None:
        inputs["peer_multiple"] = peer_multiple.unrounded_value
    if driver_mn is not None:
        inputs[driver_name] = float(driver_mn)
    if shares_mn is not None:
        inputs["post_issue_shares_mn"] = float(shares_mn)
    if is_ev_based:
        inputs["net_debt_mn"] = float(net_debt_mn)

    if peer_multiple.unrounded_value is None or driver_mn is None or shares_mn is None:
        flags.append(FLAG_MISSING_INPUT)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit="INR_per_share",
                          period=period, unrounded_value=None, flags=sorted(set(flags)))
    if shares_mn == 0.0:
        flags.append(FLAG_DIV_BY_ZERO)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit="INR_per_share",
                          period=period, unrounded_value=None, flags=sorted(set(flags)))
    if shares_mn < 0.0 or driver_mn <= 0.0:
        flags.append(FLAG_NEGATIVE_DENOMINATOR if driver_mn < 0.0 or shares_mn < 0.0 else FLAG_DIV_BY_ZERO)
        return CalcResult(metric=metric, formula=formula, inputs=inputs, unit="INR_per_share",
                          period=period, unrounded_value=None, flags=sorted(set(flags)))
    eq_val = peer_multiple.unrounded_value * float(driver_mn) - (float(net_debt_mn) if is_ev_based else 0.0)
    return CalcResult(
        metric=metric,
        formula=formula,
        inputs=inputs,
        unit="INR_per_share",
        period=period,
        unrounded_value=eq_val / float(shares_mn),
        flags=sorted(set(flags)),
    )


def sensitivity_scenarios(
    inputs: ValuationInputs,
    base_multiples: dict[str, CalcResult],
    shares_mn: Optional[float],
    scenarios: Optional[list[ScenarioSpec]] = None,
) -> list[SensitivityPoint]:
    specs = scenarios or DEFAULT_SCENARIOS
    net_debt_mn = float(inputs.total_debt_mn) - float(inputs.cash_mn)
    nw = _resolve_net_worth(inputs)
    drivers = {
        "pe": ("pat_mn", inputs.pat_mn, False),
        "ev_ebitda": ("ebitda_mn", inputs.ebitda_mn, True),
        "pb": ("net_worth_mn", nw, False),
    }
    points: list[SensitivityPoint] = []
    for sc in specs:
        for m_name, (d_key, d_val, is_ev) in drivers.items():
            base_m = base_multiples.get(m_name)
            if base_m is None or base_m.unrounded_value is None:
                continue
            app_mult_val = base_m.unrounded_value * float(sc.multiple_multiplier)
            app_mult = CalcResult(
                metric=f"{sc.name.lower()}_{m_name}_multiple",
                formula="base_multiple * multiple_multiplier",
                inputs={"base_multiple": base_m.unrounded_value, "multiple_multiplier": float(sc.multiple_multiplier)},
                unit="x",
                period=sc.name.upper(),
                unrounded_value=app_mult_val,
                flags=[],
            )
            e_mult = 1.0 if m_name == "pb" else float(sc.earnings_multiplier)
            eq_inputs: dict[str, float] = {
                "applied_multiple": app_mult_val,
                "earnings_multiplier": e_mult,
            }
            if d_val is not None:
                eq_inputs[d_key] = float(d_val)
            if is_ev:
                eq_inputs["net_debt_mn"] = net_debt_mn

            eq_flags: list[str] = []
            if d_val is None:
                eq_flags.append(FLAG_MISSING_INPUT)
                eq_val = None
            elif d_val <= 0.0:
                eq_flags.append(FLAG_NEGATIVE_DENOMINATOR if d_val < 0.0 else FLAG_DIV_BY_ZERO)
                eq_val = None
            else:
                eq_val = app_mult_val * (float(d_val) * e_mult) - (net_debt_mn if is_ev else 0.0)

            imp_eq = CalcResult(
                metric=f"{sc.name.lower()}_{m_name}_implied_equity_mn",
                formula=f"applied_multiple * ({d_key} * earnings_multiplier)" + (" - net_debt_mn" if is_ev else ""),
                inputs=eq_inputs,
                unit="INR_mn",
                period=sc.name.upper(),
                unrounded_value=eq_val,
                flags=eq_flags,
            )
            imp_price = _ratio(
                f"{sc.name.lower()}_{m_name}_implied_price",
                "implied_equity_mn / post_issue_shares_mn",
                eq_val, shares_mn, "implied_equity_mn", "post_issue_shares_mn",
                "INR_per_share", sc.name.upper(),
            )
            upside_inputs: dict[str, float] = {"price_cap": float(inputs.price_cap)}
            upside_flags = list(imp_price.flags)
            if imp_price.unrounded_value is not None:
                upside_inputs["implied_price"] = imp_price.unrounded_value
            if imp_price.unrounded_value is None:
                upside_val = None
            elif inputs.price_cap <= 0.0:
                upside_flags.append(FLAG_DIV_BY_ZERO if inputs.price_cap == 0.0 else FLAG_NEGATIVE_DENOMINATOR)
                upside_val = None
            else:
                upside_val = ((imp_price.unrounded_value - float(inputs.price_cap)) / float(inputs.price_cap)) * 100.0
            upside = CalcResult(
                metric=f"{sc.name.lower()}_{m_name}_upside_vs_cap_pct",
                formula="(implied_price - price_cap) / price_cap * 100",
                inputs=upside_inputs,
                unit="pct",
                period=sc.name.upper(),
                unrounded_value=upside_val,
                flags=sorted(set(upside_flags)),
            )
            points.append(SensitivityPoint(
                scenario=sc.name,
                basis_multiple=m_name,
                applied_multiple=app_mult,
                implied_equity_mn=imp_eq,
                implied_price=imp_price,
                upside_vs_cap_pct=upside,
            ))
    return points


def analyze_valuation(inputs: ValuationInputs) -> ValuationReport:
    floor_val = _evaluate_price_point(inputs, inputs.price_floor, "IPO_FLOOR")
    cap_val = _evaluate_price_point(inputs, inputs.price_cap, "IPO_CAP")

    narrow_raw = peer_summary(inputs.peers, group="narrow")
    broad_raw = peer_summary(inputs.peers, group="broad")
    narrow_stats = PeerGroupStats(group="narrow", **narrow_raw)
    broad_stats = PeerGroupStats(group="broad", **broad_raw)

    net_debt_mn = float(inputs.total_debt_mn) - float(inputs.cash_mn)
    nw = _resolve_net_worth(inputs)
    cap_shares = cap_val.post_issue_shares_mn

    def _implied_map(stats: PeerGroupStats, grp: str) -> dict[str, CalcResult]:
        return {
            "pe_implied_price": _implied_price_from_peer(
                f"implied_price_from_{grp}_pe", stats.pe["median"], inputs.pat_mn, "pat_mn",
                cap_shares, is_ev_based=False, group_label=grp,
            ),
            "pb_implied_price": _implied_price_from_peer(
                f"implied_price_from_{grp}_pb", stats.pb["median"], nw, "net_worth_mn",
                cap_shares, is_ev_based=False, group_label=grp,
            ),
            "ev_ebitda_implied_price": _implied_price_from_peer(
                f"implied_price_from_{grp}_ev_ebitda", stats.ev_ebitda["median"], inputs.ebitda_mn, "ebitda_mn",
                cap_shares, net_debt_mn=net_debt_mn, is_ev_based=True, group_label=grp,
            ),
        }

    imp_narrow = _implied_map(narrow_stats, "narrow")
    imp_broad = _implied_map(broad_stats, "broad")

    # Use narrow median multiples as primary sensitivity base, falling back to broad if narrow unavailable
    base_multiples = {
        k: (getattr(narrow_stats, k)["median"]
            if getattr(narrow_stats, k)["median"].unrounded_value is not None
            else getattr(broad_stats, k)["median"])
        for k in ("pe", "pb", "ev_ebitda")
    }
    sens = sensitivity_scenarios(inputs, base_multiples, cap_shares, scenarios=inputs.scenarios)

    discrepancies: list[dict[str, Any]] = []
    # 1. OFS advertised net-of-discount vs gross multiplication
    for tag, pp, adv in (("FLOOR", floor_val, inputs.advertised_ofs_cr_floor), ("CAP", cap_val, inputs.advertised_ofs_cr_cap)):
        if pp.ofs_gross_cr and pp.ofs_gross_cr.unrounded_value is not None:
            gross_r = pp.ofs_gross_cr.rounded(2)
            net_r = pp.ofs_net_cr.rounded(2) if pp.ofs_net_cr else None
            ref_val = adv if adv is not None else net_r
            if ref_val is not None and gross_r is not None and abs(gross_r - ref_val) > 1e-4:
                discrepancies.append({
                    "kind": "OFS_SIZE_BASIS",
                    "price_point": tag,
                    "advertised_ofs_cr": ref_val,
                    "gross_multiplication_cr": gross_r,
                    "gross_unrounded_cr": pp.ofs_gross_cr.unrounded_value,
                    "employee_discount_cr": (inputs.employee_reserved_shares * inputs.employee_discount_per_share) / 10_000_000.0,
                    "detail": (
                        f"At {tag} (INR {pp.price_per_share:.2f}): Advertised OFS is INR {ref_val:.2f} Cr "
                        f"(net of employee discount) vs gross {int(inputs.ofs_shares or 0):,} x INR {pp.price_per_share:.0f} "
                        f"= INR {gross_r:.2f} Cr."
                    ),
                })

    # 2. P/E on RHP Diluted EPS vs Market Cap / PAT (or Reference IC Note P/E)
    for tag, pp, ref_pe in (("FLOOR", floor_val, inputs.reference_pe_floor), ("CAP", cap_val, inputs.reference_pe_cap)):
        if pp.pe_diluted_eps and pp.pe_diluted_eps.unrounded_value is not None:
            rhp_pe_r = pp.pe_diluted_eps.rounded(2)
            pat_pe_r = pp.pe.rounded(2)
            cmp_val = ref_pe if ref_pe is not None else pat_pe_r
            if cmp_val is not None and rhp_pe_r is not None and abs(rhp_pe_r - cmp_val) > 1e-4:
                discrepancies.append({
                    "kind": "PE_EPS_BASIS",
                    "price_point": tag,
                    "rhp_diluted_eps_pe": rhp_pe_r,
                    "rhp_diluted_eps_pe_unrounded": pp.pe_diluted_eps.unrounded_value,
                    "unrounded_pat_share_pe": cmp_val,
                    "detail": (
                        f"At {tag} (INR {pp.price_per_share:.2f}): RHP/Price Band Ad P/E on Diluted EPS "
                        f"is {rhp_pe_r:.2f}x vs Reference/Unrounded PAT-per-share basis {cmp_val:.2f}x."
                    ),
                })

    # 3. Peer Mean vs Median summary
    all_peers = peer_summary(inputs.peers, group=None)
    if all_peers["pe"]["mean"].unrounded_value is not None and all_peers["pe"]["median"].unrounded_value is not None:
        mean_pe = all_peers["pe"]["mean"].rounded(2)
        med_pe = all_peers["pe"]["median"].rounded(2)
        if mean_pe != med_pe:
            discrepancies.append({
                "kind": "PEER_MEAN_VS_MEDIAN",
                "peer_mean_pe": mean_pe,
                "peer_mean_pe_unrounded": all_peers["pe"]["mean"].unrounded_value,
                "peer_median_pe": med_pe,
                "detail": f"Industry Peer Average P/E is {mean_pe:.2f}x vs Peer Median P/E {med_pe:.2f}x.",
            })

    lineage: list[CalcResult] = []
    flags: set[str] = set()
    if inputs.price_floor > inputs.price_cap:
        flags.add(FLAG_INVALID_PRICE_BAND)
    if discrepancies:
        flags.add(FLAG_BASIS_DISCREPANCY)

    for pp in (floor_val, cap_val):
        pp_items = [pp.market_cap_mn, pp.market_cap_cr, pp.enterprise_value_mn, pp.pe, pp.pb, pp.ev_ebitda]
        for opt in (pp.pe_diluted_eps, pp.ofs_gross_cr, pp.ofs_net_cr):
            if opt is not None:
                pp_items.append(opt)
        for c in pp_items:
            lineage.append(c)
            flags.update(c.flags)
    for grp_stats in (narrow_stats, broad_stats):
        for m in (grp_stats.pe, grp_stats.pb, grp_stats.ev_ebitda):
            for c in m.values():
                lineage.append(c)
                flags.update(c.flags)
    for c in (*imp_narrow.values(), *imp_broad.values()):
        lineage.append(c)
        flags.update(c.flags)
    for sp in sens:
        for c in (sp.applied_multiple, sp.implied_equity_mn, sp.implied_price, sp.upside_vs_cap_pct):
            lineage.append(c)
            flags.update(c.flags)

    return ValuationReport(
        floor=floor_val,
        cap=cap_val,
        narrow_peers=narrow_stats,
        broad_peers=broad_stats,
        implied_from_narrow_median=imp_narrow,
        implied_from_broad_median=imp_broad,
        sensitivity=sens,
        all_flags=sorted(flags),
        lineage=lineage,
        discrepancies=discrepancies,
    )
