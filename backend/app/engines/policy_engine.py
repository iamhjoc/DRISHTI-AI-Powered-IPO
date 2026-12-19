"""AU Bank 7-Rule Investment Policy Compliance & Exposure Limits Engine.

Evaluates all 7 mandatory AU Bank DCM IPO rules + Issuer/Group/Annual CME exposure limits.
CRITICAL SAFETY INVARIANT: Any policy threshold sourced via OCR returns MANUAL_REVIEW
unless explicitly human-confirmed (human_confirmed=True with reviewer/override).
"""
from __future__ import annotations
import re
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field
from ..core.enums import PolicyResult
from .calc_financials import (
    CalcResult,
    FLAG_DIV_BY_ZERO,
    FLAG_MISSING_INPUT,
    FLAG_NEGATIVE_DENOMINATOR,
)

STATUS_LABELS: dict[PolicyResult, str] = {
    PolicyResult.PASS: "Compliant",
    PolicyResult.FAIL: "Breached",
    PolicyResult.CONDITIONAL: "Conditional",
    PolicyResult.MANUAL_REVIEW: "Manual Review",
}

def status_label_for(status: PolicyResult) -> str:
    return STATUS_LABELS.get(status, status.value)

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
    category: str = "EXPOSURE"  # "EXPOSURE" | "REGULATORY" | "INTERNAL"
    clause_citation: Optional[str] = None
    status: PolicyResult
    status_label: Optional[str] = None
    existing_cr: float
    proposed_cr: float
    post_deal_exposure_cr: CalcResult
    limit_cr: float
    utilization_pct: CalcResult
    headroom_cr: CalcResult
    reason: str

    def model_post_init(self, __context: Any) -> None:
        if self.status_label is None:
            self.status_label = status_label_for(self.status)


class PolicyRuleResult(BaseModel):
    rule_id: str
    rule_number: int
    title: str
    clause_citation: str
    status: PolicyResult
    status_label: Optional[str] = None
    threshold_display: str
    observed_display: str
    ocr_gated: bool = False
    human_confirmed: bool = False
    reason: str
    lineage: Optional[CalcResult] = None
    flags: list[str] = Field(default_factory=list)

    def model_post_init(self, __context: Any) -> None:
        if self.status_label is None:
            self.status_label = status_label_for(self.status)


class PolicyEvalRequest(BaseModel):
    issue_mode: Literal["MAINBOARD", "SME"] = "MAINBOARD"
    is_tech_led: bool = False
    evaluate_extended_policy: bool = False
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
    current_stop_loss_utilization_pct: Optional[float] = None
    exposure_limits: Optional[ExposureLimitsInput] = None
    threshold_sources: dict[str, ThresholdSource] = Field(default_factory=dict)
    unresolved_conflict_fields: list[str] = Field(default_factory=list)
    # Regulatory & Internal Capital / Net Worth parameters
    proposed_bid_cr: Optional[float] = None
    expected_allotment_cr: Optional[float] = None
    investee_paid_up_capital_cr: Optional[float] = None
    allotted_face_value_cr: Optional[float] = None
    bank_paid_up_capital_reserves_cr: Optional[float] = None
    bank_tier1_tier2_capital_cr: Optional[float] = None
    bank_net_worth_cr: Optional[float] = None
    existing_cme_total_cr: Optional[float] = None
    existing_mainboard_ipo_cr: Optional[float] = None
    existing_sme_ipo_cr: Optional[float] = None
    existing_single_scrip_cr: float = 0.0
    existing_borrower_credit_cr: float = 0.0
    existing_group_credit_cr: float = 0.0
    # Qualitative & Legal eligibility inputs
    track_record_years: Optional[float] = None
    has_material_legal_cases: Optional[bool] = None
    legal_cases_summary: Optional[str] = None
    has_default_last_5y: Optional[bool] = None
    has_conflict_of_interest: Optional[bool] = None
    is_rbi_defaulter: Optional[bool] = None
    listed_on_registered_exchange: Optional[bool] = None


class PolicyEvalReport(BaseModel):
    issue_mode: Literal["MAINBOARD", "SME"] = "MAINBOARD"
    overall_status: PolicyResult
    overall_status_label: Optional[str] = None
    rules: list[PolicyRuleResult]
    exposure_checks: list[ExposureCheckResult] = Field(default_factory=list)
    regulatory_checks: list[ExposureCheckResult] = Field(default_factory=list)
    internal_limit_checks: list[ExposureCheckResult] = Field(default_factory=list)
    qualitative_checks: list[PolicyRuleResult] = Field(default_factory=list)
    stop_loss_monitoring: Optional[dict[str, Any]] = None
    approval_routing: Optional[dict[str, Any]] = None
    manual_review_rules: list[str] = Field(default_factory=list)
    failed_rules: list[str] = Field(default_factory=list)
    conditional_rules: list[str] = Field(default_factory=list)
    summary_counts: dict[str, int] = Field(default_factory=dict)

    def model_post_init(self, __context: Any) -> None:
        if self.overall_status_label is None:
            self.overall_status_label = status_label_for(self.overall_status)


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
    is_sme = req.issue_mode == "SME"
    clause = (
        "AU Bank Investment Policy Section 8.6(vii) SME IPO (p. 41-42; rating optional under SME)"
        if is_sme
        else "AU Bank Investment Policy Section 8.6(vi), Clause 1 (p. 40: Issuer's long-term rating minimum 'BBB-' with stable outlook)"
    )
    obs = f"{req.credit_rating or 'N/A'} ({req.rating_outlook or 'N/A'})"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=1, title="Credit Rating >= BBB- (Stable)",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display="N/A (SME)" if is_sme else ">= BBB- (Stable)", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if not req.credit_rating:
        if is_sme:
            return PolicyRuleResult(
                rule_id=rule_id, rule_number=1, title="Credit Rating (Mainboard >= BBB- Stable / SME N/A)",
                clause_citation=clause, status=PolicyResult.PASS,
                threshold_display="Not mandated (SME)", observed_display="N/A",
                human_confirmed=src.human_confirmed,
                reason="Section 8.6(vii) SME IPO does not mandate a minimum external long-term rating.",
                flags=["SME_THRESHOLD_NA"],
            )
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
    is_sme = req.issue_mode == "SME"
    thresh = _num_threshold(src, 2000.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = (
        "AU Bank Investment Policy Section 8.6(vii) SME IPO (pp. 41-42; Rs 2,000 Cr Mainboard floor N/A)"
        if is_sme
        else "AU Bank Investment Policy Section 8.6(vi), Clause 2 (p. 40: Post-Issue Market Capitalization Minimum Rs 2,000 crores)"
    )
    obs = f"Rs {req.post_issue_market_cap_cr:,.2f} Cr" if req.post_issue_market_cap_cr is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=2, title="Post-Issue Market Cap >= Rs 2,000 Cr",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display="N/A (SME)" if is_sme else f">= Rs {thresh:,.0f} Cr", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if is_sme and isinstance(src.threshold_value, (int, float)) is False:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=2, title="Post-Issue Market Cap (Mainboard >= Rs 2,000 Cr / SME N/A)",
            clause_citation=clause, status=PolicyResult.PASS,
            threshold_display="Not mandated (SME)", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason="Section 8.6(vii) SME IPO does not impose the Mainboard Rs 2,000 Cr post-issue market cap floor.",
            flags=["SME_THRESHOLD_NA"],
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
    default_yrs = 2 if (req.issue_mode == "SME" or req.is_tech_led) else 3
    req_years = int(_num_threshold(src, default_yrs))
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    if req.issue_mode == "SME":
        clause = "AU Bank Investment Policy Section 8.6(vii) SME IPO (p. 42: Investee organization must be profitable from last 2 years)"
        title = "Profitable in Preceding 2 Financial Years (SME)"
    elif req.is_tech_led:
        clause = "AU Bank Investment Policy Section 8.6(vi), Clause 3 (p. 40: Tech-led companies profitable for at least 2 years)"
        title = "Profitable in Preceding 2 Financial Years (Tech-Led Mainboard)"
    else:
        clause = "AU Bank Investment Policy Section 8.6(vi), Clause 3 (p. 40: Investee organization must be profitable from last 3 years; 2 years if tech-led)"
        title = "Profitable in Preceding 3 Financial Years"
    pats = req.pat_last_3_fys
    obs = str(pats) if pats is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=3, title=title,
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"PAT > 0 for all {req_years} preceding FYs", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if pats is None or len(pats) < req_years:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=3, title=title,
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"PAT > 0 for all {req_years} preceding FYs", observed_display=obs,
            human_confirmed=src.human_confirmed,
            reason=f"Need {req_years} preceding financial years of PAT; received {0 if pats is None else len(pats)}.",
            flags=["INSUFFICIENT_3Y_HISTORY"],
        )
    window = [float(x) for x in pats[-req_years:]]
    min_pat = min(window)
    lineage = CalcResult(
        metric=f"min_{req_years}y_pat",
        formula=f"min(last_{req_years}_fy_pat)",
        inputs={f"pat_yr_{i + 1}": v for i, v in enumerate(window)},
        unit="INR_mn", period=f"{req_years}Y_PRECEDING", unrounded_value=min_pat, flags=[],
    )
    passed = all(v > 0.0 for v in window)
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=3, title=title,
        clause_citation=clause, status=PolicyResult.PASS if passed else PolicyResult.FAIL,
        threshold_display=f"PAT > 0 for all {req_years} preceding FYs", observed_display=str(window),
        human_confirmed=src.human_confirmed,
        reason=(f"Profitable across all {req_years} preceding FYs." if passed
                else f"Non-positive PAT detected in preceding {req_years} FYs (min={min_pat})."),
        lineage=lineage,
    )


def _check_rule_4(req: PolicyEvalRequest) -> PolicyRuleResult:
    rule_id = "RULE_4_FREE_FLOAT"
    src = _get_source(req, rule_id)
    is_sme = req.issue_mode == "SME"
    thresh = _num_threshold(src, 20.0 if is_sme else 10.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = (
        "AU Bank Investment Policy Section 8.6(vii) SME IPO (p. 42: The company should have at least 20% free float post IPO)"
        if is_sme
        else "AU Bank Investment Policy Section 8.6(vi), Clause 4 (p. 40: At least 10% free float post IPO excluding promoters holding and lock-in shares)"
    )
    title = f"Post-Issue Free Float >= {thresh:.0f}%"
    obs = f"{req.post_issue_free_float_pct:.2f}%" if req.post_issue_free_float_pct is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=4, title=title,
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f">= {thresh:.1f}%", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.post_issue_free_float_pct is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=4, title=title,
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
        rule_id=rule_id, rule_number=4, title=title,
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
    is_sme = req.issue_mode == "SME"
    thresh = _num_threshold(src, 5.0 if is_sme else 1.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = (
        "AU Bank Investment Policy Section 8.6(vii) SME IPO (p. 42: Post IPO the holding of the bank should be less than 5% in any company)"
        if is_sme
        else "AU Bank Investment Policy Section 8.6(vi), Clause 5 (p. 40: Post IPO the holding of the bank should be less than 1% in any company)"
    )
    title = f"Bank Equity Holding Post-Issue < {thresh:.0f}%"
    obs = f"{req.bank_post_issue_holding_pct:.4f}%" if req.bank_post_issue_holding_pct is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=5, title=title,
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display=f"< {thresh:.1f}%", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.bank_post_issue_holding_pct is None:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=5, title=title,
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
    passed = hold < thresh  # strict <
    return PolicyRuleResult(
        rule_id=rule_id, rule_number=5, title=title,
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
    is_sme = req.issue_mode == "SME"
    thresh = _num_threshold(src, 50.0)
    blocked, ocr_flags, ocr_msg = _ocr_blocks(src)
    clause = (
        "AU Bank Investment Policy Section 8.6(vii) SME IPO (pp. 41-42; Rs 50 Cr Mainboard allotment cap N/A unless applied)"
        if is_sme
        else "AU Bank Investment Policy Section 8.6(vi), Clause 6 (p. 40: Concentration to any industry or group should not be more than Rs 50 Crores in terms of allotment)"
    )
    obs = f"Rs {req.industry_group_allotment_cr:,.2f} Cr" if req.industry_group_allotment_cr is not None else "MISSING"

    if blocked:
        return PolicyRuleResult(
            rule_id=rule_id, rule_number=6, title="Industry / Group Allotment <= Rs 50 Cr",
            clause_citation=clause, status=PolicyResult.MANUAL_REVIEW,
            threshold_display="N/A (SME)" if is_sme else f"<= Rs {thresh:,.0f} Cr", observed_display=obs,
            ocr_gated=True, human_confirmed=False, reason=ocr_msg, flags=ocr_flags,
        )
    if req.industry_group_allotment_cr is None:
        if is_sme:
            return PolicyRuleResult(
                rule_id=rule_id, rule_number=6, title="Industry / Group Allotment (Mainboard <= Rs 50 Cr)",
                clause_citation=clause, status=PolicyResult.PASS,
                threshold_display="Not mandated (SME)", observed_display="N/A",
                human_confirmed=src.human_confirmed,
                reason="Section 8.6(vii) SME IPO governs exposure via the 1.5% Net Worth cap rather than the Rs 50 Cr Mainboard allotment clause.",
                flags=["SME_THRESHOLD_NA"],
            )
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


def _build_limit_check(
    *,
    limit_name: str,
    category: str,
    clause_citation: str,
    existing_cr: float,
    proposed_cr: float,
    limit_cr: float,
    force_manual_review: bool = False,
    manual_review_reason: Optional[str] = None,
) -> ExposureCheckResult:
    ex = float(existing_cr)
    prop = float(proposed_cr)
    lim = float(limit_cr)
    post = ex + prop
    post_calc = CalcResult(
        metric=f"{limit_name}_post_deal_cr",
        formula="existing_exposure_cr + proposed_cr",
        inputs={"existing_exposure_cr": ex, "proposed_cr": prop},
        unit="INR_cr", period="POST_ALLOTMENT", unrounded_value=post, flags=[],
    )
    headroom_val = lim - post
    headroom_calc = CalcResult(
        metric=f"{limit_name}_headroom_cr",
        formula="limit_cr - post_deal_exposure_cr",
        inputs={"limit_cr": lim, "post_deal_exposure_cr": post},
        unit="INR_cr", period="POST_ALLOTMENT", unrounded_value=headroom_val, flags=[],
    )
    if lim <= 0.0:
        flag = FLAG_DIV_BY_ZERO if lim == 0.0 else FLAG_NEGATIVE_DENOMINATOR
        util_calc = CalcResult(
            metric=f"{limit_name}_utilization_pct",
            formula="post_deal_exposure_cr / limit_cr * 100",
            inputs={"post_deal_exposure_cr": post, "limit_cr": lim},
            unit="pct", period="POST_ALLOTMENT", unrounded_value=None, flags=[flag],
        )
        return ExposureCheckResult(
            limit_name=limit_name, category=category, clause_citation=clause_citation,
            status=PolicyResult.MANUAL_REVIEW, existing_cr=ex, proposed_cr=prop,
            post_deal_exposure_cr=post_calc, limit_cr=lim, utilization_pct=util_calc,
            headroom_cr=headroom_calc, reason=f"Invalid non-positive limit ({lim}) for {limit_name}.",
        )
    util_val = (post / lim) * 100.0
    util_calc = CalcResult(
        metric=f"{limit_name}_utilization_pct",
        formula="post_deal_exposure_cr / limit_cr * 100",
        inputs={"post_deal_exposure_cr": post, "limit_cr": lim},
        unit="pct", period="POST_ALLOTMENT", unrounded_value=util_val, flags=[],
    )
    if force_manual_review:
        return ExposureCheckResult(
            limit_name=limit_name, category=category, clause_citation=clause_citation,
            status=PolicyResult.MANUAL_REVIEW, existing_cr=ex, proposed_cr=prop,
            post_deal_exposure_cr=post_calc, limit_cr=lim, utilization_pct=util_calc,
            headroom_cr=headroom_calc,
            reason=manual_review_reason or f"{limit_name}: Manual review required ({util_val:.2f}% utilized).",
        )
    passed = headroom_val >= 0.0
    return ExposureCheckResult(
        limit_name=limit_name, category=category, clause_citation=clause_citation,
        status=PolicyResult.PASS if passed else PolicyResult.FAIL,
        existing_cr=ex, proposed_cr=prop, post_deal_exposure_cr=post_calc,
        limit_cr=lim, utilization_pct=util_calc, headroom_cr=headroom_calc,
        reason=(
            f"{limit_name}: post-deal Rs {post:,.2f} Cr / Rs {lim:,.2f} Cr ({util_val:.2f}% utilized, headroom Rs {headroom_val:,.2f} Cr)."
            if passed
            else f"{limit_name} BREACH: post-deal Rs {post:,.2f} Cr exceeds Rs {lim:,.2f} Cr limit by Rs {-headroom_val:,.2f} Cr."
        ),
    )


def evaluate_regulatory_limits(req: PolicyEvalRequest) -> list[ExposureCheckResult]:
    """Evaluate statutory & RBI regulatory limits separately from internal Bank limits."""
    results: list[ExposureCheckResult] = []
    cap_res = req.bank_paid_up_capital_reserves_cr
    tier_cap = req.bank_tier1_tier2_capital_cr
    proposed_bid = req.proposed_bid_cr if req.proposed_bid_cr is not None else (
        req.exposure_limits.proposed_allotment_cr if req.exposure_limits else 0.0
    )
    cme_conflict = "cme_existing_exposure_cr" in req.unresolved_conflict_fields
    existing_cme = req.existing_cme_total_cr if req.existing_cme_total_cr is not None else 0.0

    # 1. BR Act Sec 19(2) 30% Statutory Limit
    if req.investee_paid_up_capital_cr is not None or cap_res is not None:
        inv_30 = (0.30 * req.investee_paid_up_capital_cr) if req.investee_paid_up_capital_cr is not None else float("inf")
        bank_30 = (0.30 * cap_res) if cap_res is not None else float("inf")
        stat_limit = min(inv_30, bank_30)
        fv_allot = req.allotted_face_value_cr if req.allotted_face_value_cr is not None else 0.0
        results.append(_build_limit_check(
            limit_name="statutory_br_act_sec_19_2_30pct",
            category="REGULATORY",
            clause_citation="Banking Regulation Act, 1949 Sec 19(2) & Policy Sec 8.6 (p. 25, 39): <= 30% of investee paid-up share capital or Bank's paid-up capital & reserves",
            existing_cr=0.0,
            proposed_cr=fv_allot,
            limit_cr=stat_limit,
        ))

    # 2. 40% Aggregate CME & 20% Direct Equity CME (Paid-up capital & reserves)
    if cap_res is not None:
        conflict_msg = (
            "Unresolved CME exposure conflict (PPTX Sep 2026 Rs 902.71 Cr vs Reference IC Note Rs 2,345.66 Cr) requires manual verification."
            if cme_conflict else None
        )
        results.append(_build_limit_check(
            limit_name="regulatory_aggregate_cme_40pct",
            category="REGULATORY",
            clause_citation="RBI Capital Market Exposure Limit (Policy Sec 8.6 / Slide 1): 40% of Bank Paid-up Capital & Reserves",
            existing_cr=existing_cme,
            proposed_cr=proposed_bid,
            limit_cr=0.40 * cap_res,
            force_manual_review=cme_conflict,
            manual_review_reason=conflict_msg,
        ))
        results.append(_build_limit_check(
            limit_name="regulatory_direct_equity_cme_20pct",
            category="REGULATORY",
            clause_citation="AU Bank Investment Policy Sec 8.6(vi) Regulatory Limit (p. 39): 20% of Bank Paid-up Share Capital & Reserves",
            existing_cr=existing_cme,
            proposed_cr=proposed_bid,
            limit_cr=0.20 * cap_res,
            force_manual_review=cme_conflict,
            manual_review_reason=conflict_msg,
        ))

    # 3. 10% Single Borrower & 15% Group Borrower of Tier I + Tier II Capital Funds
    if tier_cap is not None:
        results.append(_build_limit_check(
            limit_name="regulatory_single_borrower_10pct",
            category="REGULATORY",
            clause_citation="AU Bank Investment Policy Sec IV/VI (p. 38) / Large Exposure Framework: 10% of Capital Funds (Tier I + Tier II)",
            existing_cr=req.existing_borrower_credit_cr,
            proposed_cr=proposed_bid,
            limit_cr=0.10 * tier_cap,
        ))
        results.append(_build_limit_check(
            limit_name="regulatory_group_borrower_15pct",
            category="REGULATORY",
            clause_citation="AU Bank Investment Policy Sec IV/VI (p. 38) / Large Exposure Framework: 15% of Capital Funds (Tier I + Tier II)",
            existing_cr=req.existing_group_credit_cr,
            proposed_cr=proposed_bid,
            limit_cr=0.15 * tier_cap,
        ))
    return results


def evaluate_internal_limits(req: PolicyEvalRequest) -> list[ExposureCheckResult]:
    """Evaluate AU Bank internal Net Worth subscription limits for Mainboard vs SME mode."""
    results: list[ExposureCheckResult] = []
    nw = req.bank_net_worth_cr
    if nw is None:
        return results
    proposed_bid = req.proposed_bid_cr if req.proposed_bid_cr is not None else (
        req.exposure_limits.proposed_allotment_cr if req.exposure_limits else 0.0
    )
    if req.issue_mode == "SME":
        existing_sme = req.existing_sme_ipo_cr if req.existing_sme_ipo_cr is not None else 0.0
        results.append(_build_limit_check(
            limit_name="internal_sme_ipo_1_5pct_nw",
            category="INTERNAL",
            clause_citation="AU Bank Investment Policy Sec 8.6(vii) Internal Limit (p. 42): Maximum subscription limit of 1.5% of Bank's Net Worth",
            existing_cr=existing_sme,
            proposed_cr=proposed_bid,
            limit_cr=0.015 * nw,
        ))
    else:
        existing_mb = req.existing_mainboard_ipo_cr if req.existing_mainboard_ipo_cr is not None else 0.0
        cme_conflict = "cme_existing_exposure_cr" in req.unresolved_conflict_fields
        results.append(_build_limit_check(
            limit_name="internal_mainboard_single_scrip_10pct_nw",
            category="INTERNAL",
            clause_citation="AU Bank Investment Policy Sec 8.6(vi) Internal Limit (p. 40): Maximum 10% of Net Worth for any Single IPO/FPO/OFS/QIB",
            existing_cr=req.existing_single_scrip_cr,
            proposed_cr=proposed_bid,
            limit_cr=0.10 * nw,
        ))
        results.append(_build_limit_check(
            limit_name="internal_mainboard_aggregate_15pct_nw",
            category="INTERNAL",
            clause_citation="AU Bank Investment Policy Sec 8.6(vi) Internal Limit (p. 40): Maximum 15% of Bank's Net Worth for Equity IPO/FPO/OFS/QIB at any point",
            existing_cr=existing_mb,
            proposed_cr=proposed_bid,
            limit_cr=0.15 * nw,
            force_manual_review=cme_conflict,
            manual_review_reason=(
                "Unresolved CME / Mainboard IPO exposure conflict (PPTX Rs 902.71 Cr total CME vs Reference Note Rs 2,328.84 Cr existing Mainboard IPO) requires manual verification."
                if cme_conflict else None
            ),
        ))
    return results


def evaluate_qualitative_checks(req: PolicyEvalRequest) -> list[PolicyRuleResult]:
    """Evaluate qualitative & legal eligibility conditions (Section 8.6(vi)/(vii), pp. 40-42)."""
    is_sme = req.issue_mode == "SME"
    min_years = 2.0 if is_sme else 5.0
    sec_ref = "Section 8.6(vii) SME IPO (p. 42)" if is_sme else "Section 8.6(vi) Mainboard IPO (p. 40)"
    out: list[PolicyRuleResult] = []

    # Q1: Track record >= 5 years (2 years SME)
    if req.track_record_years is None:
        out.append(PolicyRuleResult(
            rule_id="QUAL_1_TRACK_RECORD", rule_number=8,
            title=f"Track Record >= {int(min_years)} Years",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.MANUAL_REVIEW, threshold_display=f">= {int(min_years)} years",
            observed_display="MISSING", reason="Operating track record years not provided.",
            flags=[FLAG_MISSING_INPUT],
        ))
    else:
        yrs = float(req.track_record_years)
        ok = yrs >= min_years
        out.append(PolicyRuleResult(
            rule_id="QUAL_1_TRACK_RECORD", rule_number=8,
            title=f"Track Record >= {int(min_years)} Years",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.PASS if ok else PolicyResult.FAIL,
            threshold_display=f">= {int(min_years)} years",
            observed_display=f"{yrs:.1f} years",
            reason=f"Track record of {yrs:.1f} years satisfies >= {int(min_years)} years." if ok else f"Track record {yrs:.1f} years < {int(min_years)} years.",
        ))

    # Q2: Material legal cases (economic offences or civil)
    legal_conflict = "legal_cases_materiality" in req.unresolved_conflict_fields
    if req.has_material_legal_cases is None:
        out.append(PolicyRuleResult(
            rule_id="QUAL_2_LEGAL_CASES", rule_number=9,
            title="No Material Legal Cases (Economic Offences / Civil)",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.MANUAL_REVIEW, threshold_display="No material legal cases",
            observed_display="UNVERIFIED",
            reason="Material legal litigation disclosure requires manual verification.",
            flags=[FLAG_MISSING_INPUT],
        ))
    elif req.has_material_legal_cases or legal_conflict:
        detail = req.legal_cases_summary or "Material civil/regulatory/tax proceedings disclosed in RHP."
        out.append(PolicyRuleResult(
            rule_id="QUAL_2_LEGAL_CASES", rule_number=9,
            title="No Material Legal Cases (Economic Offences / Civil)",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.MANUAL_REVIEW, threshold_display="No material legal cases",
            observed_display="DISCLOSED — DEVIATION / MANUAL REVIEW",
            reason=f"Legal disclosures require IPO Committee / CFO deviation review: {detail}",
            flags=["LEGAL_DISCLOSURE_DEVIATION_REVIEW"],
        ))
    else:
        out.append(PolicyRuleResult(
            rule_id="QUAL_2_LEGAL_CASES", rule_number=9,
            title="No Material Legal Cases (Economic Offences / Civil)",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.PASS, threshold_display="No material legal cases",
            observed_display="None",
            reason="No material economic-offence or civil proceedings identified.",
        ))

    # Q3: No default in last 5 years (2 years SME)
    if req.has_default_last_5y is None:
        out.append(PolicyRuleResult(
            rule_id="QUAL_3_NO_DEFAULT", rule_number=10,
            title=f"No Default in Last {int(min_years)} Years",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.MANUAL_REVIEW, threshold_display=f"Zero defaults ({int(min_years)}y)",
            observed_display="UNVERIFIED", reason="Default history check requires verification.",
            flags=[FLAG_MISSING_INPUT],
        ))
    else:
        ok = not req.has_default_last_5y
        out.append(PolicyRuleResult(
            rule_id="QUAL_3_NO_DEFAULT", rule_number=10,
            title=f"No Default in Last {int(min_years)} Years",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.PASS if ok else PolicyResult.FAIL,
            threshold_display=f"Zero defaults ({int(min_years)}y)",
            observed_display="No default" if ok else "Default reported",
            reason=f"No debt/statutory default in preceding {int(min_years)} years." if ok else "Default reported within lookback window.",
        ))

    # Q4: No conflict of interest with Bank
    if req.has_conflict_of_interest is None:
        out.append(PolicyRuleResult(
            rule_id="QUAL_4_CONFLICT_OF_INTEREST", rule_number=11,
            title="No Conflict of Interest with AU Bank",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.MANUAL_REVIEW, threshold_display="No conflict of interest",
            observed_display="UNVERIFIED", reason="Bank client/service-provider conflict of interest requires internal sign-off.",
            flags=[FLAG_MISSING_INPUT],
        ))
    else:
        ok = not req.has_conflict_of_interest
        out.append(PolicyRuleResult(
            rule_id="QUAL_4_CONFLICT_OF_INTEREST", rule_number=11,
            title="No Conflict of Interest with AU Bank",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.PASS if ok else PolicyResult.FAIL,
            threshold_display="No conflict of interest",
            observed_display="None" if ok else "Conflict identified",
            reason="No conflict of interest with AU Bank." if ok else "Conflict of interest identified.",
        ))

    # Q5: RBI Defaulter Check
    if req.is_rbi_defaulter is None:
        out.append(PolicyRuleResult(
            rule_id="QUAL_5_RBI_DEFAULTER", rule_number=12,
            title="RBI Defaulter List Check",
            clause_citation=f"AU Bank Investment Policy {sec_ref} / Credit Risk",
            status=PolicyResult.MANUAL_REVIEW, threshold_display="Not in RBI Defaulter List",
            observed_display="UNVERIFIED", reason="RBI defaulter list check requires confirmation.",
            flags=[FLAG_MISSING_INPUT],
        ))
    else:
        ok = not req.is_rbi_defaulter
        out.append(PolicyRuleResult(
            rule_id="QUAL_5_RBI_DEFAULTER", rule_number=12,
            title="RBI Defaulter List Check",
            clause_citation=f"AU Bank Investment Policy {sec_ref} / Credit Risk",
            status=PolicyResult.PASS if ok else PolicyResult.FAIL,
            threshold_display="Not in RBI Defaulter List",
            observed_display="Not in Defaulter's List" if ok else "Listed",
            reason="Not in RBI Defaulter's List." if ok else "Appears in RBI Defaulter's List.",
        ))

    # Q6: Listed on registered stock exchange
    if req.listed_on_registered_exchange is None:
        out.append(PolicyRuleResult(
            rule_id="QUAL_6_EXCHANGE_LISTING", rule_number=13,
            title="Registered Stock Exchange Listing in India",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.MANUAL_REVIEW, threshold_display="NSE/BSE or SME Exchange",
            observed_display="UNVERIFIED", reason="Proposed exchange listing not verified.",
            flags=[FLAG_MISSING_INPUT],
        ))
    else:
        ok = bool(req.listed_on_registered_exchange)
        out.append(PolicyRuleResult(
            rule_id="QUAL_6_EXCHANGE_LISTING", rule_number=13,
            title="Registered Stock Exchange Listing in India",
            clause_citation=f"AU Bank Investment Policy {sec_ref}",
            status=PolicyResult.PASS if ok else PolicyResult.FAIL,
            threshold_display="NSE/BSE or SME Exchange",
            observed_display="NSE / BSE" if ok else "Unlisted",
            reason="Proposed listing on NSE and BSE (registered Indian stock exchanges)." if ok else "Not listing on a registered Indian exchange.",
        ))
    return out


def build_stop_loss_monitoring(req: PolicyEvalRequest) -> dict[str, Any]:
    sl_pct = float(req.stop_loss_trigger_pct) if req.stop_loss_trigger_pct is not None else 5.0
    acq = float(req.acquisition_price) if req.acquisition_price is not None else None
    sl_buffer = (acq * (sl_pct / 100.0)) if acq is not None else None
    sl_price = (acq - sl_buffer) if (acq is not None and sl_buffer is not None) else None
    mat_util_thresh = 80.0
    mat_drawdown_pct = sl_pct * (mat_util_thresh / 100.0)
    mat_price = (acq * (1.0 - mat_drawdown_pct / 100.0)) if acq is not None else None
    cur_util = float(req.current_stop_loss_utilization_pct) if req.current_stop_loss_utilization_pct is not None else 0.0
    return {
        "clause_citation": "AU Bank Investment Policy Section VI Stop Loss Limits (p. 46)",
        "stop_loss_pct": sl_pct,
        "acquisition_price": acq,
        "stop_loss_buffer_per_share": sl_buffer,
        "stop_loss_trigger_price": sl_price,
        "mat_utilization_threshold_pct": mat_util_thresh,
        "mat_drawdown_pct": mat_drawdown_pct,
        "mat_trigger_price": mat_price,
        "current_utilization_pct": cur_util,
        "mat_triggered": cur_util >= mat_util_thresh,
        "escalate_to": "Investment Committee",
        "rule_text": "If portfolio breaches 80% of stop-loss limit, present to Investment Committee for Management Action Trigger (MAT).",
    }


def build_approval_routing(req: PolicyEvalRequest, deviation_required: bool) -> dict[str, Any]:
    is_sme = req.issue_mode == "SME"
    committee = "SME IPO Committee" if is_sme else "IPO Committee"
    clause = "AU Bank Investment Policy Section 8.6(vii) (p. 43)" if is_sme else "AU Bank Investment Policy Section 8.6(vi) (p. 41)"
    return {
        "issue_mode": req.issue_mode,
        "clause_citation": clause,
        "recommending_committee": committee,
        "committee_members": [
            "Head of Treasury & Financial Markets",
            "Head of DCM",
            "Chief Dealer Fixed Income",
            "National Credit Manager - Emerging Enterprises & Financial Institution",
        ],
        "final_approver": "CFO",
        "deviation_required": deviation_required,
        "deviation_power": f"CFO has full powers to approve {'SME ' if is_sme else ''}IPO with Deviations on Recommendations of {committee}.",
        "alternate_authority": "In the absence of CFO, any two Investment Committee (IC) members.",
        "routing_summary": (
            f"{committee} -> CFO (with Deviation Approval; or any two IC members in CFO's absence)"
            if deviation_required
            else f"{committee} -> CFO for final approval (or any two IC members in CFO's absence)"
        ),
    }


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

    extended = (
        req.evaluate_extended_policy
        or req.bank_paid_up_capital_reserves_cr is not None
        or req.bank_tier1_tier2_capital_cr is not None
        or req.bank_net_worth_cr is not None
        or req.track_record_years is not None
        or req.has_material_legal_cases is not None
        or req.has_default_last_5y is not None
        or req.has_conflict_of_interest is not None
        or req.is_rbi_defaulter is not None
        or req.listed_on_registered_exchange is not None
    )
    regulatory_checks = evaluate_regulatory_limits(req) if extended else []
    internal_limit_checks = evaluate_internal_limits(req) if extended else []
    qualitative_checks = evaluate_qualitative_checks(req) if extended else []

    all_statuses = (
        [r.status for r in rules]
        + [e.status for e in exposure_checks]
        + [r.status for r in regulatory_checks]
        + [i.status for i in internal_limit_checks]
        + [q.status for q in qualitative_checks]
    )

    if PolicyResult.FAIL in all_statuses:
        overall = PolicyResult.FAIL
    elif PolicyResult.MANUAL_REVIEW in all_statuses:
        overall = PolicyResult.MANUAL_REVIEW
    elif PolicyResult.CONDITIONAL in all_statuses:
        overall = PolicyResult.CONDITIONAL
    else:
        overall = PolicyResult.PASS

    deviation_req = overall != PolicyResult.PASS
    stop_loss_mon = build_stop_loss_monitoring(req)
    approval_route = build_approval_routing(req, deviation_required=deviation_req)

    counts = {s.value: sum(1 for st in all_statuses if st == s) for s in PolicyResult}
    manual_ids = [r.rule_id for r in rules if r.status == PolicyResult.MANUAL_REVIEW] + [
        q.rule_id for q in qualitative_checks if q.status == PolicyResult.MANUAL_REVIEW
    ]
    failed_ids = [r.rule_id for r in rules if r.status == PolicyResult.FAIL] + [
        q.rule_id for q in qualitative_checks if q.status == PolicyResult.FAIL
    ]
    cond_ids = [r.rule_id for r in rules if r.status == PolicyResult.CONDITIONAL] + [
        q.rule_id for q in qualitative_checks if q.status == PolicyResult.CONDITIONAL
    ]
    return PolicyEvalReport(
        issue_mode=req.issue_mode,
        overall_status=overall,
        rules=rules,
        exposure_checks=exposure_checks,
        regulatory_checks=regulatory_checks,
        internal_limit_checks=internal_limit_checks,
        qualitative_checks=qualitative_checks,
        stop_loss_monitoring=stop_loss_mon,
        approval_routing=approval_route,
        manual_review_rules=manual_ids,
        failed_rules=failed_ids,
        conditional_rules=cond_ids,
        summary_counts=counts,
    )
