"""AU Bank 7-Rule Investment Policy Compliance & Exposure Limits Engine.

Evaluates all 7 mandatory AU Bank DCM IPO rules + Issuer/Group/Annual CME exposure limits.
CRITICAL SAFETY INVARIANT: Any policy threshold sourced via OCR returns MANUAL_REVIEW
unless explicitly human-confirmed (human_confirmed=True with reviewer/override).
"""
from __future__ import annotations
import re
from typing import Optional
from pydantic import BaseModel, Field
from ..core.enums import PolicyResult
from .calc_financials import (
    CalcResult,
    FLAG_DIV_BY_ZERO,
    FLAG_MISSING_INPUT,
    FLAG_NEGATIVE_DENOMINATOR,
)

# Ordered long-term credit rating scale (highest -> lowest)
RATING_SCALE = [
    "AAA",
    "AA+", "AA", "AA-",
    "A+", "A", "A-",
    "BBB+", "BBB", "BBB-",
    "BB+", "BB", "BB-",
    "B+", "B", "B-",
    "C",
    "D",
]
RATING_RANK = {r: len(RATING_SCALE) - idx for idx, r in enumerate(RATING_SCALE)}
MIN_RATING = "BBB-"

RULE_IDS = (
    "RULE_1_CREDIT_RATING",
    "RULE_2_MARKET_CAP",
    "RULE_3_PROFITABILITY_3Y",
    "RULE_4_FREE_FLOAT",
    "RULE_5_BANK_HOLDING",
    "RULE_6_GROUP_ALLOTMENT",
    "RULE_7_STOP_LOSS",
)


class ThresholdSource(BaseModel):
    threshold_value: Optional[float | str] = None
    is_ocr_sourced: bool = False
    ocr_confidence: Optional[float] = None
    suspicious_tokens: list[str] = Field(default_factory=list)
    human_confirmed: bool = False
    confirmed_by: Optional[str] = None
    confirmation_rationale: Optional[str] = None
    source_file: Optional[str] = None
    page_number: Optional[int] = None
    raw_excerpt: Optional[str] = None


class ExposureLimitsInput(BaseModel):
    proposed_allotment_cr: float
    existing_issuer_exposure_cr: float = 0.0
    issuer_limit_cr: float = 50.0
    existing_group_exposure_cr: float = 0.0
    group_limit_cr: float = 50.0
    existing_annual_cme_cr: float = 0.0
    annual_cme_limit_cr: float = 500.0


class ExposureCheckResult(BaseModel):
    limit_name: str
    status: PolicyResult
    existing_cr: float
    proposed_cr: float
    post_deal_exposure_cr: CalcResult
    limit_cr: float
    utilization_pct: CalcResult
    headroom_cr: CalcResult
    reason: str


class PolicyRuleResult(BaseModel):
    rule_id: str
    rule_number: int
    title: str
    clause_citation: str
    status: PolicyResult
    threshold_display: str
    observed_display: str
    ocr_gated: bool = False
    human_confirmed: bool = False
    reason: str
    lineage: Optional[CalcResult] = None
    flags: list[str] = Field(default_factory=list)


class PolicyEvalRequest(BaseModel):
    credit_rating: Optional[str] = None
    rating_outlook: Optional[str] = None
    post_issue_market_cap_cr: Optional[float] = None
    pat_last_3_fys: Optional[list[float]] = None
    post_issue_free_float_pct: Optional[float] = None
    bank_post_issue_holding_pct: Optional[float] = None
    industry_group_allotment_cr: Optional[float] = None
    stop_loss_trigger_pct: Optional[float] = None
    stop_loss_armed: bool = True
    acquisition_price: Optional[float] = None
    exposure_limits: Optional[ExposureLimitsInput] = None
    threshold_sources: dict[str, ThresholdSource] = Field(default_factory=dict)
    unresolved_conflict_fields: list[str] = Field(default_factory=list)


class PolicyEvalReport(BaseModel):
    overall_status: PolicyResult
    rules: list[PolicyRuleResult]
    exposure_checks: list[ExposureCheckResult] = Field(default_factory=list)
    manual_review_rules: list[str] = Field(default_factory=list)
    failed_rules: list[str] = Field(default_factory=list)
    conditional_rules: list[str] = Field(default_factory=list)
    summary_counts: dict[str, int] = Field(default_factory=dict)


def _normalize_rating(raw: str) -> Optional[str]:
    # Strip agency prefix (CRISIL / ICRA / CARE / IND / ACUITE / BRICKWORK) and outlook parens
    cleaned = re.sub(r"\([^)]*\)", "", raw).strip().upper()
    for token in cleaned.replace("/", " ").split():
        if token in RATING_RANK:
            return token
    return None


def _get_source(req: PolicyEvalRequest, rule_id: str) -> ThresholdSource:
    if rule_id in req.threshold_sources:
        return req.threshold_sources[rule_id]
    if "ALL" in req.threshold_sources:
        return req.threshold_sources["ALL"]
    return ThresholdSource()


def _ocr_blocks(src: ThresholdSource) -> tuple[bool, list[str], str]:
    if src.is_ocr_sourced and not src.human_confirmed:
        flags = ["OCR_THRESHOLD_UNCONFIRMED"]
        msg = "Policy threshold was read via OCR and has not been explicitly human-confirmed."
        if src.suspicious_tokens:
            flags.append("SUSPICIOUS_OCR_TOKEN")
            msg += f" Suspicious OCR tokens detected: {src.suspicious_tokens}."
        return True, flags, msg
    return False, [], ""


def _num_threshold(src: ThresholdSource, default: float) -> float:
    if isinstance(src.threshold_value, (int, float)):
        return float(src.threshold_value)
    return default


def _check_rule_1(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_1_CREDIT_RATING"
    src = _get_source(req, rule_id)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = "AU Bank Investment Policy Clause 1 (Credit Rating >= BBB- Stable)"
    obs = f"{req.credit_rating or 'N/A'} ({req.rating_outlook or 'N/A'})"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=">= BBB- (Stable)", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if not req.credit_rating:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=">= BBB- (Stable)", observed_display="MISSING",
            human_confirmed=src.human_confirmed,
            reason="Credit rating is missing; manual verification required.", flags=[FLAG_MISSING_INPUT],
        )
    if "credit_rating" in req.unresolved_conflict_fields:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=">= BBB- (Stable)", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason="Unresolved source conflict on credit_rating.", flags=["UNRESOLVED_CONFLICT"],
        )

    norm = _normalize_rating(req.credit_rating)
    if norm is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=">= BBB- (Stable)", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason=f"Unrecognized credit rating '{req.credit_rating}'.", flags=["UNRECOGNIZED_RATING"],
        )

    rank = RATING_RANK[norm]
    min_rank = RATING_RANK[MIN_RATING]
    lineage = CalcResult(
        metric="credit_rating_rank_headroom",
        formula="rating_rank - min_required_rank",
        inputs={"rating_rank": float(rank), "min_required_rank": float(min_rank)},
        unit="notches",
        period="IPO",
        unrounded_value=float(rank - min_rank),
        flags=[],
    )
    if rank < min_rank:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
            clause_citation=clause, status=PolicyResult.FAIL,
            threshold_display=">= BBB- (Stable)", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason=f"Credit rating {norm} is below minimum BBB-.", lineage=lineage,
        )

    outlook = (req.rating_outlook or "").strip().lower()
    if outlook in ("stable", "positive"):
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
            clause_citation=clause, status=PolicyResult.PASS,
            threshold_display=">= BBB- (Stable)", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason=f"Credit rating {norm} ({req.rating_outlook}) satisfies >= BBB- (Stable).", lineage=lineage,
        )
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
        clause_citation=clause, status=PolicyResult.CONDITIONAL,
        threshold_display=">= BBB- (Stable)", observed_display=obs,
        human_confirmed=src.human_confirmed,
        reason=f"Rating {norm} meets grade floor but outlook '{req.rating_outlook or 'unspecified'}' is not Stable/Positive.",
        lineage=lineage, flags=["OUTLOOK_CONDITIONAL"],
    )


def _check_rule_2(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_2_MARKET_CAP"
    src = _get_source(req, rule_id)
    thresh = _num_threshold(src, 2000.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = "AU Bank Investment Policy Clause 2 (Post-issue Market Cap >= Rs 2,000 Cr)"
    obs = f"Rs {req.post_issue_market_cap_cr:,.2f} Cr" if req.post_issue_market_cap_cr is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=2, title="Post-Issue Market Cap >= Rs 2,000 Cr",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f">= Rs {thresh:,.0f} Cr", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.post_issue_market_cap_cr is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=2, title="Post-Issue Market Cap >= Rs 2,000 Cr",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f">= Rs {thresh:,.0f} Cr", observed_display="MISSING",
            human_confirmed=src.human_confirmed,
            reason="Post-issue market cap is missing.", flags=[FLAG_MISSING_INPUT],
        )
    mc = float(req.post_issue_market_cap_cr)
    lineage = CalcResult(
        metric="market_cap_policy_headroom_cr",
        formula="post_issue_market_cap_cr - threshold_cr",
        inputs={"post_issue_market_cap_cr": mc, "threshold_cr": thresh},
        unit="INR_cr", period="IPO", unrounded_value=mc - thresh, flags=[],
    )
    if "post_issue_market_cap_cr" in req.unresolved_conflict_fields or "price_band_cap" in req.unresolved_conflict_fields:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=2, title="Post-Issue Market Cap >= Rs 2,000 Cr",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f">= Rs {thresh:,.0f} Cr", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason="Unresolved price band / market cap source conflict requires human resolution.",
            lineage=lineage, flags=["UNRESOLVED_CONFLICT"],
        )
    passed = mc >= thresh
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=2, title="Post-Issue Market Cap >= Rs 2,000 Cr",
        clause_citation=clause, status=PolicyResult.PASS if passed else PolicyResult.FAIL,
        threshold_display=f">= Rs {thresh:,.0f} Cr", observed_display=obs,
        human_confirmed=src.human_confirmed,
        reason=(f"Post-issue market cap Rs {mc:,.2f} Cr >= Rs {thresh:,.0f} Cr."
                if passed else f"Post-issue market cap Rs {mc:,.2f} Cr < Rs {thresh:,.0f} Cr minimum."),
        lineage=lineage,
    )


def _check_rule_3(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_3_PROFITABILITY_3Y"
    src = _get_source(req, rule_id)
    req_years = int(_num_threshold(src, 3))
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = "AU Bank Investment Policy Clause 3 (Profitable in each of preceding 3 FYs)"
    pats = req.pat_last_3_fys
    obs = str(pats) if pats is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=3, title="Profitable in Preceding 3 Financial Years",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"PAT > 0 for all {req_years} preceding FYs", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if pats is None or len(pats) < req_years:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=3, title="Profitable in Preceding 3 Financial Years",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"PAT > 0 for all {req_years} preceding FYs", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason=f"Need {req_years} preceding financial years of PAT; received {0 if pats is None else len(pats)}.",
            flags=["INSUFFICIENT_3Y_HISTORY"],
        )
    window = [float(x) for x in pats[-req_years:]]
    min_pat = min(window)
    lineage = CalcResult(
        metric="min_3y_pat",
        formula="min(pat_fy_1, pat_fy_2, pat_fy_3)",
        inputs={f"pat_yr_{i + 1}": v for i, v in enumerate(window)},
        unit="INR_mn", period="3Y_PRECEDING", unrounded_value=min_pat, flags=[],
    )
    passed = all(v > 0.0 for v in window)
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=3, title="Profitable in Preceding 3 Financial Years",
        clause_citation=clause, status=PolicyResult.PASS if passed else PolicyResult.FAIL,
        threshold_display=f"PAT > 0 for all {req_years} preceding FYs", observed_display=str(window),
        human_confirmed=src.human_confirmed,
        reason=("Profitable across all 3 preceding FYs." if passed
                else f"Non-positive PAT detected in preceding 3 FYs (min={min_pat})."),
        lineage=lineage,
    )


def _check_rule_4(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_4_FREE_FLOAT"
    src = _get_source(req, rule_id)
    thresh = _num_threshold(src, 10.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = "AU Bank Investment Policy Clause 4 (Post-issue Free Float >= 10%)"
    obs = f"{req.post_issue_free_float_pct:.2f}%" if req.post_issue_free_float_pct is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=4, title="Post-Issue Free Float >= 10%",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f">= {thresh:.1f}%", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.post_issue_free_float_pct is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=4, title="Post-Issue Free Float >= 10%",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f">= {thresh:.1f}%", observed_display="MISSING",
            human_confirmed=src.human_confirmed,
            reason="Post-issue free float % is missing.", flags=[FLAG_MISSING_INPUT],
        )
    ff = float(req.post_issue_free_float_pct)
    lineage = CalcResult(
        metric="free_float_headroom_pct",
        formula="post_issue_free_float_pct - threshold_pct",
        inputs={"post_issue_free_float_pct": ff, "threshold_pct": thresh},
        unit="pct", period="IPO", unrounded_value=ff - thresh, flags=[],
    )
    passed = ff >= thresh
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=4, title="Post-Issue Free Float >= 10%",
        clause_citation=clause, status=PolicyResult.PASS if passed else PolicyResult.FAIL,
        threshold_display=f">= {thresh:.1f}%", observed_display=obs,
        human_confirmed=src.human_confirmed,
        reason=(f"Free float {ff:.2f}% >= {thresh:.1f}%." if passed
                else f"Free float {ff:.2f}% < {thresh:.1f}% minimum."),
        lineage=lineage,
    )


def _check_rule_5(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_5_BANK_HOLDING"
    src = _get_source(req, rule_id)
    thresh = _num_threshold(src, 1.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = "AU Bank Investment Policy Clause 5 (Bank Equity Holding Post-Issue < 1%)"
    obs = f"{req.bank_post_issue_holding_pct:.4f}%" if req.bank_post_issue_holding_pct is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=5, title="Bank Equity Holding Post-Issue < 1%",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"< {thresh:.1f}%", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.bank_post_issue_holding_pct is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=5, title="Bank Equity Holding Post-Issue < 1%",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"< {thresh:.1f}%", observed_display="MISSING",
            human_confirmed=src.human_confirmed,
            reason="Post-issue bank equity holding % is missing.", flags=[FLAG_MISSING_INPUT],
        )
    hold = float(req.bank_post_issue_holding_pct)
    lineage = CalcResult(
        metric="bank_holding_headroom_pct",
        formula="threshold_pct - bank_post_issue_holding_pct",
        inputs={"threshold_pct": thresh, "bank_post_issue_holding_pct": hold},
        unit="pct", period="IPO", unrounded_value=thresh - hold, flags=[],
    )
    passed = hold < thresh  # strict < 1%
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=5, title="Bank Equity Holding Post-Issue < 1%",
        clause_citation=clause, status=PolicyResult.PASS if passed else PolicyResult.FAIL,
        threshold_display=f"< {thresh:.1f}%", observed_display=obs,
        human_confirmed=src.human_confirmed,
        reason=(f"Bank post-issue holding {hold:.4f}% < {thresh:.1f}%." if passed
                else f"Bank post-issue holding {hold:.4f}% >= {thresh:.1f}% cap (strict < required)."),
        lineage=lineage,
    )


def _check_rule_6(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_6_GROUP_ALLOTMENT"
    src = _get_source(req, rule_id)
    thresh = _num_threshold(src, 50.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = "AU Bank Investment Policy Clause 6 (Industry / Group Allotment <= Rs 50 Cr)"
    obs = f"Rs {req.industry_group_allotment_cr:,.2f} Cr" if req.industry_group_allotment_cr is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=6, title="Industry / Group Allotment <= Rs 50 Cr",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"<= Rs {thresh:,.0f} Cr", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.industry_group_allotment_cr is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=6, title="Industry / Group Allotment <= Rs 50 Cr",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"<= Rs {thresh:,.0f} Cr", observed_display="MISSING",
            human_confirmed=src.human_confirmed,
            reason="Industry/group allotment concentration figure is missing.", flags=[FLAG_MISSING_INPUT],
        )
    amt = float(req.industry_group_allotment_cr)
    lineage = CalcResult(
        metric="group_allotment_headroom_cr",
        formula="threshold_cr - industry_group_allotment_cr",
        inputs={"threshold_cr": thresh, "industry_group_allotment_cr": amt},
        unit="INR_cr", period="IPO", unrounded_value=thresh - amt, flags=[],
    )
    passed = amt <= thresh
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=6, title="Industry / Group Allotment <= Rs 50 Cr",
        clause_citation=clause, status=PolicyResult.PASS if passed else PolicyResult.FAIL,
        threshold_display=f"<= Rs {thresh:,.0f} Cr", observed_display=obs,
        human_confirmed=src.human_confirmed,
        reason=(f"Industry/group allotment Rs {amt:,.2f} Cr <= Rs {thresh:,.0f} Cr." if passed
                else f"Industry/group allotment Rs {amt:,.2f} Cr exceeds Rs {thresh:,.0f} Cr cap."),
        lineage=lineage,
    )


def _check_rule_7(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_7_STOP_LOSS"
    src = _get_source(req, rule_id)
    thresh = _num_threshold(src, 5.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = "AU Bank Investment Policy Clause 7 (Stop-Loss Trigger at 5% Below Acquisition Price)"
    obs = f"{req.stop_loss_trigger_pct:.2f}% (armed={req.stop_loss_armed})" if req.stop_loss_trigger_pct is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=7, title="Stop-Loss Trigger at 5% Below Acquisition",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"<= {thresh:.1f}% below acquisition", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.stop_loss_trigger_pct is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=7, title="Stop-Loss Trigger at 5% Below Acquisition",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"<= {thresh:.1f}% below acquisition", observed_display="MISSING",
            human_confirmed=src.human_confirmed,
            reason="Stop-loss trigger percentage is missing.", flags=[FLAG_MISSING_INPUT],
        )
    sl = float(req.stop_loss_trigger_pct)
    inputs: dict[str, float] = {"stop_loss_trigger_pct": sl, "threshold_pct": thresh}
    if req.acquisition_price is not None:
        sl_price = float(req.acquisition_price) * (1.0 - sl / 100.0)
        inputs["acquisition_price"] = float(req.acquisition_price)
        inputs["stop_loss_price"] = sl_price
        lineage = CalcResult(
            metric="stop_loss_trigger_price",
            formula="acquisition_price * (1 - stop_loss_trigger_pct / 100)",
            inputs={"acquisition_price": float(req.acquisition_price), "stop_loss_trigger_pct": sl},
            unit="INR_per_share", period="POST_ALLOTMENT", unrounded_value=sl_price, flags=[],
        )
    else:
        lineage = CalcResult(
            metric="stop_loss_headroom_pct",
            formula="threshold_pct - stop_loss_trigger_pct",
            inputs={"threshold_pct": thresh, "stop_loss_trigger_pct": sl},
            unit="pct", period="POST_ALLOTMENT", unrounded_value=thresh - sl, flags=[],
        )

    if sl <= 0.0 or sl > thresh:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=7, title="Stop-Loss Trigger at 5% Below Acquisition",
            clause_citation=clause, status=PolicyResult.FAIL,
            threshold_display=f"<= {thresh:.1f}% below acquisition", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason=f"Stop-loss trigger {sl:.2f}% breaches mandatory <= {thresh:.1f}% discipline.",
            lineage=lineage,
        )
    if not req.stop_loss_armed:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=7, title="Stop-Loss Trigger at 5% Below Acquisition",
            clause_citation=clause, status=PolicyResult.CONDITIONAL,
            threshold_display=f"<= {thresh:.1f}% below acquisition", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason=f"Stop-loss {sl:.2f}% is compliant, conditional on arming trigger upon allotment.",
            lineage=lineage, flags=["STOP_LOSS_NOT_YET_ARMED"],
        )
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=7, title="Stop-Loss Trigger at 5% Below Acquisition",
        clause_citation=clause, status=PolicyResult.PASS,
        threshold_display=f"<= {thresh:.1f}% below acquisition", observed_display=obs,
        human_confirmed=src.human_confirmed,
        reason=f"Stop-loss armed at {sl:.2f}% below acquisition price (<= {thresh:.1f}%).",
        lineage=lineage,
    )


def evaluate_exposure_limits(limits: ExposureLimitsInput) -> list[ExposureCheckResult]:
    specs = [
        ("issuer_exposure", limits.existing_issuer_exposure_cr, limits.issuer_limit_cr),
        ("group_exposure", limits.existing_group_exposure_cr, limits.group_limit_cr),
        ("annual_cme_exposure", limits.existing_annual_cme_cr, limits.annual_cme_limit_cr),
    ]
    results: list[ExposureCheckResult] = []
    proposed = float(limits.proposed_allotment_cr)

    for name, existing, limit in specs:
        ex = float(existing)
        lim = float(limit)
        post = ex + proposed
        post_calc = CalcResult(
            metric=f"{name}_post_deal_cr",
            formula="existing_exposure_cr + proposed_allotment_cr",
            inputs={"existing_exposure_cr": ex, "proposed_allotment_cr": proposed},
            unit="INR_cr", period="POST_ALLOTMENT", unrounded_value=post, flags=[],
        )
        headroom_val = lim - post
        headroom_calc = CalcResult(
            metric=f"{name}_headroom_cr",
            formula="limit_cr - post_deal_exposure_cr",
            inputs={"limit_cr": lim, "post_deal_exposure_cr": post},
            unit="INR_cr", period="POST_ALLOTMENT", unrounded_value=headroom_val, flags=[],
        )
        if lim <= 0.0:
            flag = FLAG_DIV_BY_ZERO if lim == 0.0 else FLAG_NEGATIVE_DENOMINATOR
            util_calc = CalcResult(
                metric=f"{name}_utilization_pct",
                formula="post_deal_exposure_cr / limit_cr * 100",
                inputs={"post_deal_exposure_cr": post, "limit_cr": lim},
                unit="pct", period="POST_ALLOTMENT", unrounded_value=None, flags=[flag],
            )
            results.append(ExposureCheckResult(
                limit_name=name, status=PolicyResult.MANUAL_REVIEW, existing_cr=ex, proposed_cr=proposed,
                post_deal_exposure_cr=post_calc, limit_cr=lim, utilization_pct=util_calc,
                headroom_cr=headroom_calc, reason=f"Invalid non-positive limit ({lim}) for {name}.",
            ))
            continue

        util_val = (post / lim) * 100.0
        util_calc = CalcResult(
            metric=f"{name}_utilization_pct",
            formula="post_deal_exposure_cr / limit_cr * 100",
            inputs={"post_deal_exposure_cr": post, "limit_cr": lim},
            unit="pct", period="POST_ALLOTMENT", unrounded_value=util_val, flags=[],
        )
        passed = headroom_val >= 0.0
        results.append(ExposureCheckResult(
            limit_name=name,
            status=PolicyResult.PASS if passed else PolicyResult.FAIL,
            existing_cr=ex,
            proposed_cr=proposed,
            post_deal_exposure_cr=post_calc,
            limit_cr=lim,
            utilization_pct=util_calc,
            headroom_cr=headroom_calc,
            reason=(
                f"{name}: post-deal Rs {post:,.2f} Cr / Rs {lim:,.2f} Cr ({util_val:.2f}% utilized, headroom Rs {headroom_val:,.2f} Cr)."
                if passed
                else f"{name} BREACH: post-deal Rs {post:,.2f} Cr exceeds Rs {lim:,.2f} Cr limit by Rs {-headroom_val:,.2f} Cr."
            ),
        ))
    return results


def evaluate_policy(req: PolicyEvalRequest) -> PolicyEvalReport:
    rules = [
        _check_rule_1(req),
        _check_rule_2(req),
        _check_rule_3(req),
        _check_rule_4(req),
        _check_rule_5(req),
        _check_rule_6(req),
        _check_rule_7(req),
    ]
    exposure_checks = evaluate_exposure_limits(req.exposure_limits) if req.exposure_limits else []
    all_statuses = [r.status for r in rules] + [e.status for e in exposure_checks]

    if PolicyResult.FAIL in all_statuses:
        overall = PolicyResult.FAIL
    elif PolicyResult.MANUAL_REVIEW in all_statuses:
        overall = PolicyResult.MANUAL_REVIEW
    elif PolicyResult.CONDITIONAL in all_statuses:
        overall = PolicyResult.CONDITIONAL
    else:
        overall = PolicyResult.PASS

    counts = {s.value: sum(1 for st in all_statuses if st == s) for s in PolicyResult}
    return PolicyEvalReport(
        overall_status=overall,
        rules=rules,
        exposure_checks=exposure_checks,
        manual_review_rules=[r.rule_id for r in rules if r.status == PolicyResult.MANUAL_REVIEW],
        failed_rules=[r.rule_id for r in rules if r.status == PolicyResult.FAIL],
        conditional_rules=[r.rule_id for r in rules if r.status == PolicyResult.CONDITIONAL],
        summary_counts=counts,
    )
