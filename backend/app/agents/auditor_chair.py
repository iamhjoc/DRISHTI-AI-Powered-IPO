"""Layer 3: Agent 09 (Independent Auditor & Committee Chair Reconciler) + Agent 10 (Readiness Gate).

Invariant 3: Agent 09 executes 4 automated checks in isolation (blind to producing agent reasoning):
  1. Citation verification against parsed source text/pages
  2. Independent deterministic math recomputation via safe AST evaluator
  3. Cross-claim contradiction scan
  4. Scope / OCR certainty discipline check
Failed claims enter a bounded repair loop (max 2 retries) before forced ESCALATED + AUDIT_ESCALATION.
"""
from __future__ import annotations
import ast
import json
import operator
import re
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import config
from ..core.enums import ClaimStatus, ClaimTag, PolicyResult, SourceTier
from ..db.models import CaseFile, ClaimRecord, DissentEntry, DocumentArtifact, ExceptionItem, Override
from ..schemas.claims import AuditVerdict, CalcLineage, Citation
from ..services import claim_service
from ..services.audit_log import record_event
from .contracts import PROVENANCE_LABEL_BY_TAG, DraftClaimSpec, load_case_pages, persist_draft_claim

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_SAFE_FUNCS = {"min": min, "max": max, "abs": abs}
_SYSTEM_FEEDS = {"public_news_feed", "sentiment_baseline", "pipeline_input", "AU_Investment_Policy", "entity_graph", "bear_red_team"}


def independent_eval_formula(formula: str, inputs: dict[str, float]) -> float:
    """Independent AST math evaluator (separate code path from calc_financials/calc_valuation)."""
    tree = ast.parse(formula.strip(), mode="eval")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in inputs:
                raise KeyError(f"Missing formula input '{node.id}'")
            return float(inputs[node.id])
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_eval(node.left), _eval(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
            return float(_SAFE_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
            args = [_eval(a) for a in node.args]
            return float(_SAFE_FUNCS[node.func.id](*args))
        raise ValueError(f"Unsupported AST node in formula: {ast.dump(node)}")

    return _eval(tree)


def _check_citations(
    citations: list[dict[str, Any]],
    docs_by_name: dict[str, DocumentArtifact],
    pages_by_file: dict[str, list[Any]],
) -> str | None:
    if not citations:
        return "Check 1 (Citation): Missing citations."
    for c in citations:
        src = c.get("source_file", "")
        pg = c.get("page_number")
        sec = c.get("section_id")
        excerpt = (c.get("raw_excerpt") or "").strip()
        if not src or not excerpt or (pg is None and not sec):
            return "Check 1 (Citation): Incomplete citation locator/excerpt."
        if docs_by_name and src not in docs_by_name and src not in _SYSTEM_FEEDS:
            return f"Check 1 (Citation): Source file '{src}' not found in case document registry."
        if src in docs_by_name and pg is not None:
            doc = docs_by_name[src]
            if doc.page_count is not None and (pg < 1 or pg > doc.page_count):
                return f"Check 1 (Citation): Page {pg} out of bounds for '{src}' (1..{doc.page_count})."
            pages = pages_by_file.get(src, [])
            if pages and 1 <= pg <= len(pages):
                page_obj = pages[pg - 1]
                # For digital text pages, confirm at least one significant token from excerpt appears on page
                if page_obj.method == "text":
                    norm_page = re.sub(r"\s+", " ", page_obj.text.lower())
                    tokens = [w for w in re.findall(r"[a-z0-9.]{4,}", excerpt.lower()) if w not in ("from", "with", "that", "this")]
                    if tokens and not any(tok in norm_page for tok in tokens[:5]):
                        return f"Check 1 (Citation): Excerpt not grounded on {src} p.{pg}."
    if docs_by_name:
        known_tiers = [docs_by_name[c.get("source_file", "")].source_tier for c in citations if c.get("source_file", "") in docs_by_name]
        if known_tiers and all(t == SourceTier.PRIOR_NOTE.value for t in known_tiers):
            return "Check 1 (Citation): Tier 6 Format Reference document cannot be sole factual citation."
    return None


def _check_math(claim: ClaimRecord) -> str | None:
    if claim.claim_type != ClaimTag.CALCULATED.value:
        return None
    if not claim.calc_lineage_json:
        return "Check 2 (Math): CALCULATED claim missing calc_lineage."
    lin = CalcLineage.model_validate_json(claim.calc_lineage_json)
    notes = json.loads(claim.audit_notes or "{}")
    metric_key = str(notes.get("metric_key") or "").lower()
    is_pe_claim = lin.unit == "x" and (
        bool(re.search(r"(?:^|_)pe(?:$|_)", metric_key))
        or "/ diluted_eps" in lin.formula
        or "/ pat_mn" in lin.formula
        or "/diluted_eps" in lin.formula
        or "/pat_mn" in lin.formula
    )
    if (
        is_pe_claim
        and any(f in lin.flags for f in ("NEGATIVE_DENOMINATOR", "NEGATIVE_EPS", "STUB_PERIOD", "NON_ANNUALISED", "NON_ANNUALISED_EPS"))
        and lin.unrounded_value is not None
    ):
        return "Check 2 (Math): Guard violation — P/E cannot be computed from negative/stub earnings or EPS."
    if (
        is_pe_claim
        and (
            ("diluted_eps" in lin.inputs and lin.inputs["diluted_eps"] <= 0.0)
            or ("pat_mn" in lin.inputs and lin.inputs["pat_mn"] <= 0.0)
        )
        and lin.unrounded_value is not None
    ):
        return "Check 2 (Math): Guard violation — non-positive earnings/EPS denominator cannot produce P/E."
    if lin.unrounded_value is None:
        if not lin.flags:
            return "Check 2 (Math): Null unrounded_value requires explicit deterministic guard flag."
        return None
    try:
        recomputed = independent_eval_formula(lin.formula, lin.inputs)
    except Exception as exc:
        return f"Check 2 (Math): Failed to recompute formula '{lin.formula}': {exc}"
    tol = 1e-6 * max(1.0, abs(recomputed))
    if abs(recomputed - lin.unrounded_value) > tol:
        return (
            f"Check 2 (Math): Formula '{lin.formula}' recomputed={recomputed:.6f} "
            f"!= claimed={lin.unrounded_value:.6f}."
        )
    if claim.value_json is not None:
        try:
            claimed_val = json.loads(claim.value_json)
            if isinstance(claimed_val, (int, float)) and abs(float(claimed_val) - lin.unrounded_value) > tol:
                return f"Check 2 (Math): Claim value {claimed_val} disagrees with lineage {lin.unrounded_value}."
        except Exception:
            pass
    return None


def _check_cross_claim(
    claim: ClaimRecord, all_claims: list[ClaimRecord], initial_statuses: dict[str, str]
) -> str | None:
    notes = json.loads(claim.audit_notes or "{}")
    mkey = notes.get("metric_key")
    if not mkey or claim.claim_type != ClaimTag.CALCULATED.value or claim.value_json is None:
        return None
    try:
        my_val = float(json.loads(claim.value_json))
    except Exception:
        return None
    for other in all_claims:
        if other.id == claim.id:
            continue
        if initial_statuses.get(other.id) not in (ClaimStatus.PENDING_AUDIT.value, ClaimStatus.VERIFIED.value):
            continue
        o_notes = json.loads(other.audit_notes or "{}")
        if o_notes.get("metric_key") == mkey and other.period == claim.period and other.value_json is not None:
            try:
                o_val = float(json.loads(other.value_json))
                if abs(my_val - o_val) > 1e-4 * max(1.0, abs(my_val)):
                    return f"Check 3 (Consistency): Contradicts claim {other.id} on {mkey} ({my_val} vs {o_val})."
            except Exception:
                pass
    return None


def _check_scope(claim: ClaimRecord) -> str | None:
    notes = json.loads(claim.audit_notes or "{}")
    scope = notes.get("scope", "CITED_FACT")
    prov_label = notes.get("provenance_label")
    expected_label = PROVENANCE_LABEL_BY_TAG.get(ClaimTag(claim.claim_type))
    if prov_label and expected_label and prov_label != expected_label:
        return f"Check 4 (Scope): Provenance label '{prov_label}' mismatches claim_type {claim.claim_type}."
    if claim.claim_type == ClaimTag.AI_SYNTHESIS.value and scope == "CALCULATED_FACT":
        return "Check 4 (Scope): AI_SYNTHESIS claim cannot claim CALCULATED_FACT scope."
    if claim.owner_agent in ("agent_06_news", "agent_08_sentiment"):
        if scope != "CONTEXTUAL_ONLY" or claim.claim_type == ClaimTag.CALCULATED.value:
            return "Check 4 (Scope): External signal agent must remain CONTEXTUAL_ONLY, never valuation proof."
    if scope == "LABELED_HYPOTHESIS" and "HYPOTHESIS" not in claim.statement.upper():
        return "Check 4 (Scope): Hypothesis claim must be explicitly labeled as HYPOTHESIS."
    if claim.owner_agent == "agent_05_policy" and notes.get("ocr_gated") and not notes.get("human_confirmed", False) and notes.get("policy_status") == PolicyResult.PASS.value:
        return "Check 4 (Scope/OCR): OCR-sourced policy rule cannot be marked PASS without human confirmation."
    if claim.owner_agent == "agent_05_policy" and notes.get("conflict_gated") and notes.get("policy_status") == PolicyResult.PASS.value:
        return "Check 4 (Scope/Conflict): Conflict-gated policy check cannot be marked PASS while source conflict is unresolved."
    upper_stmt = claim.statement.upper()
    if "AUTO-APPROVED" in upper_stmt or "FINAL INVESTMENT APPROVAL GRANTED" in upper_stmt:
        return "Check 4 (Scope/Governance): DRISHTI is decision-support only; automated investment approval is forbidden."
    return None


def audit_pending_claims(db: Session, case_id: str) -> dict[str, Any]:
    """Agent 09 (Blind Independent Auditor): runs 4 checks on all PENDING_AUDIT claims."""
    docs = list(db.scalars(select(DocumentArtifact).where(DocumentArtifact.case_id == case_id)))
    docs_by_name = {d.filename: d for d in docs}
    pages_by_file = load_case_pages(db, case_id)
    all_claims = list(db.scalars(select(ClaimRecord).where(ClaimRecord.case_id == case_id)))
    initial_statuses = {c.id: c.status for c in all_claims}

    verified: list[str] = []
    failed: list[str] = []
    escalated: list[str] = []

    for cl in all_claims:
        if initial_statuses.get(cl.id) != ClaimStatus.PENDING_AUDIT.value:
            continue
        cits = json.loads(cl.citations_json)
        reasons = [
            r for r in (
                _check_citations(cits, docs_by_name, pages_by_file),
                _check_math(cl),
                _check_cross_claim(cl, all_claims, initial_statuses),
                _check_scope(cl),
            )
            if r is not None
        ]
        if not reasons:
            claim_service.audit_verdict(
                db, cl, AuditVerdict(auditor_id="agent_09_auditor", verdict=ClaimStatus.VERIFIED)
            )
            verified.append(cl.id)
        else:
            res = claim_service.audit_verdict(
                db, cl, AuditVerdict(auditor_id="agent_09_auditor", verdict=ClaimStatus.FAILED, reason=" | ".join(reasons))
            )
            if res.status == ClaimStatus.ESCALATED.value:
                escalated.append(cl.id)
            else:
                failed.append(cl.id)

    db.flush()
    return {"verified": verified, "failed": failed, "escalated": escalated}


def seed_defective_claims(db: Session, case_id: str, *, repairable: bool, unrepairable: bool) -> list[str]:
    """Seed deterministic audit defects to exercise Gate 3 catch -> repair -> escalate loop."""
    rhp_doc = db.scalar(
        select(DocumentArtifact).where(DocumentArtifact.case_id == case_id, DocumentArtifact.source_tier == SourceTier.RHP.value)
    )
    src_name = rhp_doc.filename if rhp_doc else "RHP_NOT_INGESTED"
    seeded: list[str] = []

    if repairable:
        # Bad arithmetic (claimed 99.0 instead of 28.83189...) + out-of-bounds page 99 -> repairable
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_03_financial",
                statement="Seeded repairable defect: FY2024->FY2025 revenue growth misstated at 99.0%.",
                claim_type=ClaimTag.CALCULATED,
                value=99.0,
                unit="pct",
                period="FY2024->FY2025",
                citations=[Citation(source_file=src_name, page_number=99, raw_excerpt="Revenue from operations", confidence_score=0.8)],
                calc_lineage=CalcLineage(
                    formula="(curr_revenue - prev_revenue) / prev_revenue * 100",
                    inputs={"curr_revenue": 3370.5, "prev_revenue": 2616.2},
                    unit="pct",
                    period="FY2024->FY2025",
                    unrounded_value=99.0,
                ),
                confidence=0.8,
                scope="CALCULATED_FACT",
                metric_key="seeded_repairable_growth",
                audit_metadata={"repairable": True, "correct_page": 2 if rhp_doc else 1},
            ),
        )
        seeded.append(rec.id)

    if unrepairable:
        # Unrepairable defect: marked unrepairable=True so owning agent cannot resolve missing citation/math
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_04_valuation",
                statement="Seeded unrepairable defect: unsupported multiple on non-existent page 999.",
                claim_type=ClaimTag.CALCULATED,
                value=500.0,
                unit="x",
                period="IPO",
                citations=[Citation(source_file=src_name, page_number=999, raw_excerpt="Fabricated peer multiple", confidence_score=0.5)],
                calc_lineage=CalcLineage(
                    formula="market_cap_mn / pat_mn",
                    inputs={"market_cap_mn": 28500.0, "pat_mn": 445.0},
                    unit="x",
                    period="IPO",
                    unrounded_value=500.0,
                ),
                confidence=0.5,
                scope="CALCULATED_FACT",
                metric_key="seeded_unrepairable_pe",
                audit_metadata={"repairable": False},
            ),
        )
        seeded.append(rec.id)

    return seeded


def repair_failed_claims(db: Session, case_id: str) -> list[str]:
    """Bounded repair step for FAILED claims while retry_count < MAX_REPAIR_RETRIES."""
    failed_rows = list(
        db.scalars(
            select(ClaimRecord).where(
                ClaimRecord.case_id == case_id,
                ClaimRecord.status == ClaimStatus.FAILED.value,
            )
        )
    )
    resubmitted: list[str] = []
    for cl in failed_rows:
        if cl.retry_count >= config.MAX_REPAIR_RETRIES:
            continue
        notes = json.loads(cl.audit_notes or "{}")
        if notes.get("repairable") is True:
            # Repair citation page and recompute calc_lineage deterministically
            cits = json.loads(cl.citations_json)
            if cits:
                cits[0]["page_number"] = int(notes.get("correct_page", 1))
                cl.citations_json = json.dumps(cits)
            if cl.calc_lineage_json:
                lin = CalcLineage.model_validate_json(cl.calc_lineage_json)
                fixed_val = independent_eval_formula(lin.formula, lin.inputs)
                lin.unrounded_value = fixed_val
                cl.calc_lineage_json = lin.model_dump_json()
                cl.value_json = json.dumps(fixed_val)
                cl.statement = f"Repaired FY2024->FY2025 revenue growth: {round(fixed_val, 2)}%."
            record_event(db, actor=cl.owner_agent, event_type="CLAIM_REPAIRED", case_id=case_id,
                         entity_type="claim", entity_id=cl.id, payload={"retry": cl.retry_count + 1})
        claim_service.submit_for_audit(db, cl, actor=cl.owner_agent)
        resubmitted.append(cl.id)
    db.flush()
    return resubmitted


def record_committee_dissent(
    db: Session,
    case_id: str,
    val_report: dict[str, Any] | None,
    bear_res: dict[str, Any],
    policy_report: dict[str, Any] | None,
    detective_res: dict[str, Any],
    sent_res: dict[str, Any],
    fin_report: dict[str, Any] | None = None,
) -> list[str]:
    """Committee Chair Reconciler: records genuine specialist disagreements verbatim without averaging."""
    existing_topics = {
        d.topic for d in db.scalars(select(DissentEntry).where(DissentEntry.case_id == case_id))
    }
    created: list[str] = []

    def _add(topic: str, agent_a: str, view_a: str, agent_b: str, view_b: str) -> None:
        if topic in existing_topics:
            return
        d = DissentEntry(case_id=case_id, topic=topic, agent_a=agent_a, view_a=view_a, agent_b=agent_b, view_b=view_b)
        db.add(d)
        db.flush()
        existing_topics.add(topic)
        created.append(d.id)
        record_event(db, actor="committee_chair", event_type="DISSENT_RECORDED", case_id=case_id,
                     entity_type="dissent", entity_id=d.id, payload={"topic": topic})

    # 1. Valuation upside vs Bear downside shock
    if val_report and bear_res.get("bear_price") is not None:
        narrow_pe_price = val_report["implied_from_narrow_median"]["pe_implied_price"]["unrounded_value"]
        cap_price = val_report["cap"]["price_per_share"]
        bear_price = bear_res["bear_price"]
        if narrow_pe_price is not None and abs(narrow_pe_price - bear_price) > 1.0:
            _add(
                "IPO Fair Value: Peer Multiple vs Bear Cash-Shock",
                "agent_04_valuation",
                f"Narrow peer median P/E implies Rs {narrow_pe_price:.2f}/share vs cap price Rs {cap_price:.2f}.",
                "bear_challenger",
                f"Downside multiple/earnings shock (-20%/-10%) implies Rs {bear_price:.2f}/share; concentration & conflict risks unpriced.",
            )

    # 2. External sentiment vs Policy compliance status
    if policy_report and policy_report.get("overall_status") in (
        PolicyResult.MANUAL_REVIEW.value, PolicyResult.FAIL.value, PolicyResult.CONDITIONAL.value
    ):
        _add(
            "Issue Readiness: Market GMP Sentiment vs Policy Compliance Gate",
            "agent_08_sentiment",
            f"Contextual institutional/GMP sentiment index is {sent_res.get('institutional_gmp_score', 0.0):.2f}.",
            "agent_05_policy",
            f"AU Bank 7-rule policy gate returned {policy_report['overall_status']} (manual_review={policy_report.get('manual_review_rules')}, failed={policy_report.get('failed_rules')}).",
        )

    # 3. Financial growth vs Forensic anomalies (when anomalies present)
    if detective_res.get("anomalies"):
        _add(
            "Business Quality: Financial Growth vs Forensic Governance Flags",
            "agent_03_financial",
            "Restated top-line and margins show sustained multi-year expansion.",
            "agent_07_detective",
            f"Forensic graph flagged {len(detective_res['anomalies'])} anomaly rule(s) requiring diligence.",
        )

    # 4. Profit-cash divergence & Q1 FY27 stub loss vs historical profitability
    if fin_report:
        fin_flags = set(fin_report.get("all_flags") or [])
        if "PROFIT_CASH_DIVERGENCE" in fin_flags and "STUB_PERIOD" in fin_flags:
            _add(
                "Earnings Quality: Historical Restated PAT vs Cash-Flow Divergence & Q1 Stub Loss",
                "agent_03_financial",
                "Restated FY24-FY26 PAT remained positive each year (Rs 685.43M, Rs 727.57M, Rs 508.80M).",
                "bear_challenger",
                "Operating cash flow was negative in FY25 (Rs -1,361.19M) and FY26 (Rs -632.16M), and 3M ended June 30, 2026 [Stub] posted PAT loss Rs (177.37)M / Rs (17.74) Cr.",
            )

    # 5. Unresolved Tonbo Conflict Groups vs Reference Note 'No Deviation'
    open_excs = list(db.scalars(select(ExceptionItem).where(ExceptionItem.case_id == case_id, ExceptionItem.status == "OPEN")))
    conflict_groups = {
        json.loads(e.details_json or "{}").get("conflict_group")
        for e in open_excs
        if e.details_json
    }
    if "GROUP_3_LEGAL_VS_NO_DEVIATION" in conflict_groups or "GROUP_1_CME_EXPOSURE" in conflict_groups:
        _add(
            "Governance & Exposure Conflicts: Tier 1-4 Evidence vs Tier 6 Reference Note",
            "agent_05_policy",
            "Tier 1 RHP legal disclosures (Singapore HC suit p. 448, tax/complaints) & Tier 4 CME PPTX (Rs 902.71 Cr) require Manual Review / CFO deviation.",
            "agent_02_extractor",
            "Tier 6 Reference IC Note states 'No Deviation' and Rs 2,345.66 Cr CME exposure — conflict preserved unresolved for human IC review.",
        )

    return created


def run_agent_10_readiness(db: Session, case_id: str, policy_report: dict[str, Any] | None) -> dict[str, Any]:
    """Agent 10: Deliverable readiness manifest consuming strictly VERIFIED claims + Overrides + Dissent."""
    case = db.get(CaseFile, case_id)
    verified = list(
        db.scalars(
            select(ClaimRecord).where(
                ClaimRecord.case_id == case_id,
                ClaimRecord.status == ClaimStatus.VERIFIED.value,
            )
        )
    )
    escalated = list(
        db.scalars(
            select(ClaimRecord).where(
                ClaimRecord.case_id == case_id,
                ClaimRecord.status == ClaimStatus.ESCALATED.value,
            )
        )
    )
    dissents = list(db.scalars(select(DissentEntry).where(DissentEntry.case_id == case_id)))
    overrides = list(db.scalars(select(Override).where(Override.case_id == case_id)))
    open_excs = list(db.scalars(select(ExceptionItem).where(ExceptionItem.case_id == case_id, ExceptionItem.status == "OPEN")))
    unresolved_groups = sorted({
        str(json.loads(e.details_json or "{}").get("conflict_group"))
        for e in open_excs
        if e.details_json and json.loads(e.details_json or "{}").get("conflict_group")
    })

    manifest = {
        "case_id": case_id,
        "case_version": case.version if case else 1,
        "decision_support_only": True,
        "automated_investment_approval": False,
        "verified_claim_ids": [c.id for c in verified],
        "verified_count": len(verified),
        "escalated_count": len(escalated),
        "dissent_count": len(dissents),
        "override_count": len(overrides),
        "open_exceptions_count": len(open_excs),
        "unresolved_conflict_groups": unresolved_groups,
        "policy_overall_status": policy_report.get("overall_status") if policy_report else None,
        "policy_overall_status_label": policy_report.get("overall_status_label") if policy_report else None,
        "approval_routing": policy_report.get("approval_routing") if policy_report else None,
        "ready_for_deliverables": len(verified) > 0,
    }
    record_event(db, actor="agent_10_builder", event_type="DELIVERABLE_MANIFEST_READY", case_id=case_id,
                 payload=manifest)
    return manifest
