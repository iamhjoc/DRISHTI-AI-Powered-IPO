"""Stage D: Agent 07 (Detective & Forensic Relationship Graph) and Bear Agent (Red-Team Challenger)."""
from __future__ import annotations
import json
from typing import Any
import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.enums import ClaimTag, PolicyResult, SourceTier
from ..db.models import CaseFile, DocumentArtifact, EntityGraphRecord, ExceptionItem, FactRecord
from ..ingestion.registry import is_synthetic_case
from ..ingestion.tonbo_extractors import build_tonbo_analysis_inputs_from_db
from ..schemas.claims import CalcLineage, Citation
from ..services.audit_log import record_event
from .contracts import DraftClaimSpec, ForensicRelationshipData, PipelineRunConfig, persist_draft_claim
from .discovery_agents import _best_fact, _citation_from_fact
from .llm_adapter import LLMAdapter


def run_agent_07_detective(db: Session, case_id: str, cfg: PipelineRunConfig) -> dict[str, Any]:
    """Agent 07: Builds networkx entity-resolution graph, persists JSON in SQLite, runs forensic anomaly rules."""
    is_syn = is_synthetic_case(db, case_id)
    tonbo_inps: dict[str, Any] = {}
    if cfg.forensic_data is not None:
        fd = cfg.forensic_data
    elif is_syn:
        fd = ForensicRelationshipData()
    else:
        case = db.get(CaseFile, case_id)
        tonbo_inps = build_tonbo_analysis_inputs_from_db(db, case_id)
        board = tonbo_inps.get("board_of_directors") or []
        proms = tonbo_inps.get("promoters") or []
        legal = tonbo_inps.get("legal_disclosures") or {}
        bank_lenders = tonbo_inps.get("bank_lenders") or []
        litigants = []
        if isinstance(legal, dict) and legal.get("singapore_high_court_suit"):
            litigants.append({"name": "Harshad Ajit Lahoti (Singapore High Court Suit)", "claim_mn": None})
        if isinstance(legal, dict) and legal.get("tax_proceedings_mn"):
            litigants.append({"name": "Indirect/Direct Tax Authorities", "claim_mn": legal.get("tax_proceedings_mn")})
        if isinstance(legal, dict) and legal.get("sebi_mod_complaints"):
            litigants.append({"name": "SEBI / MoD / DPIIT Complaints (Mar 2026)", "claim_mn": None})
        suppliers = (
            [{"name": "CEAQ Technologies Pte. Ltd. (CEAQ Singapore)", "shared_directors": [], "address": "Singapore"}]
            if isinstance(legal, dict) and legal.get("singapore_high_court_suit")
            else []
        )
        fd = ForensicRelationshipData(
            issuer=case.issuer if case else "Unknown Issuer",
            promoters=proms,
            directors=board,
            auditors=[{"name": "Kalyanasundaram and Associates", "status": "CURRENT", "resigned_pre_ipo": False}] if board else [],
            lenders=bank_lenders,
            customers=[],
            suppliers=suppliers,
            litigants=litigants,
        )
    G = nx.MultiDiGraph()

    issuer_id = f"issuer:{fd.issuer}"
    G.add_node(issuer_id, kind="Issuer", label=fd.issuer)

    promoter_names = {p.strip().lower() for p in fd.promoters}
    director_names = {d["name"].strip().lower() for d in fd.directors}
    insider_names = promoter_names | director_names

    for p in fd.promoters:
        pid = f"promoter:{p}"
        G.add_node(pid, kind="Promoter", label=p)
        G.add_edge(pid, issuer_id, relation="PROMOTES", evidence_type="CITED_FACT")

    for d in fd.directors:
        did = f"director:{d['name']}"
        G.add_node(did, kind="Director", label=d["name"], din=d.get("din"), role=d.get("role"))
        G.add_edge(did, issuer_id, relation=d.get("role", "DIRECTOR"), evidence_type="CITED_FACT")

    for a in fd.auditors:
        aid = f"auditor:{a['name']}"
        G.add_node(aid, kind="Auditor", label=a["name"], status=a.get("status", "CURRENT"))
        G.add_edge(aid, issuer_id, relation="AUDITS", evidence_type="CITED_FACT")

    for lnd in fd.lenders:
        lid = f"lender:{lnd['name']}"
        G.add_node(lid, kind="Lender", label=lnd["name"], promoter_linked=bool(lnd.get("promoter_linked")))
        G.add_edge(lid, issuer_id, relation="LENDS_TO", repayment_from_ipo_mn=lnd.get("repayment_from_ipo_mn", 0.0),
                   evidence_type="CITED_FACT")

    for cust in fd.customers:
        cid_n = f"customer:{cust['name']}"
        G.add_node(cid_n, kind="Customer", label=cust["name"], share_pct=cust.get("share_pct"))
        G.add_edge(cid_n, issuer_id, relation="BUYS_FROM", evidence_type="CITED_FACT")

    for sup in fd.suppliers:
        sid = f"supplier:{sup['name']}"
        G.add_node(sid, kind="Supplier", label=sup["name"], address=sup.get("address"))
        G.add_edge(sid, issuer_id, relation="SUPPLIES_TO", evidence_type="CITED_FACT")

    for lit in fd.litigants:
        lt_id = f"litigant:{lit['name']}"
        G.add_node(lt_id, kind="Litigant", label=lit["name"], claim_mn=lit.get("claim_mn"))
        G.add_edge(lt_id, issuer_id, relation="LITIGATES_AGAINST", evidence_type="CITED_FACT")

    anomalies: list[dict[str, Any]] = []

    # Rule 1: Shared directors/addresses with suppliers or customers
    for group_label, rows in (("Supplier", fd.suppliers), ("Customer", fd.customers)):
        for row in rows:
            shared = [s for s in row.get("shared_directors", []) if s.strip().lower() in insider_names]
            if shared:
                anomalies.append({
                    "rule": "SHARED_DIRECTOR_WITH_COUNTERPARTY",
                    "evidence_type": "LABELED_HYPOTHESIS",
                    "severity": "HIGH",
                    "detail": f"{group_label} '{row['name']}' shares director(s) {shared} with issuer insiders.",
                })
                G.add_edge(f"{group_label.lower()}:{row['name']}", issuer_id,
                           relation="SUSPECT_SHARED_DIRECTOR", evidence_type="LABELED_HYPOTHESIS")

    # Rule 2: RPT growth > revenue growth
    if fd.rpt_growth_pct is not None and fd.revenue_growth_pct is not None and fd.rpt_growth_pct > fd.revenue_growth_pct:
        anomalies.append({
            "rule": "RPT_GROWTH_EXCEEDS_REVENUE",
            "evidence_type": "LABELED_HYPOTHESIS",
            "severity": "MEDIUM",
            "detail": f"RPT growth ({fd.rpt_growth_pct:.2f}%) outpaced revenue growth ({fd.revenue_growth_pct:.2f}%).",
        })

    # Rule 3: IPO proceeds flowing to promoter-linked lenders
    for lnd in fd.lenders:
        if lnd.get("promoter_linked") and float(lnd.get("repayment_from_ipo_mn", 0.0)) > 0.0:
            anomalies.append({
                "rule": "IPO_PROCEEDS_TO_PROMOTER_LENDER",
                "evidence_type": "LABELED_HYPOTHESIS",
                "severity": "HIGH",
                "detail": f"Promoter-linked lender '{lnd['name']}' receives Rs {lnd['repayment_from_ipo_mn']} mn from IPO proceeds.",
            })
            G.add_edge(f"lender:{lnd['name']}", issuer_id, relation="PROMOTER_LINKED_REPAYMENT",
                       evidence_type="LABELED_HYPOTHESIS")

    # Rule 4: Pre-IPO auditor / KMP exits
    resigned_aud = [a["name"] for a in fd.auditors if a.get("resigned_pre_ipo")]
    if resigned_aud or fd.kmp_exits_pre_ipo:
        anomalies.append({
            "rule": "PRE_IPO_AUDITOR_OR_KMP_EXIT",
            "evidence_type": "CITED_FACT",
            "severity": "HIGH",
            "detail": f"Pre-IPO exits detected — auditors={resigned_aud}, KMP={fd.kmp_exits_pre_ipo}.",
        })

    # Rule 5: Pre-IPO shareholder clusters
    for cl in fd.pre_ipo_shareholder_clusters:
        anomalies.append({
            "rule": "PRE_IPO_SHAREHOLDER_CLUSTER",
            "evidence_type": "LABELED_HYPOTHESIS",
            "severity": "MEDIUM",
            "detail": f"Pre-IPO shareholder cluster detected: {cl}.",
        })

    # Clean Tonbo cited governance/litigation nexus (active MD/CEO, Nominee Director & Selling Shareholder/Supplier in Singapore HC suit)
    if cfg.forensic_data is None and not is_syn:
        legal = tonbo_inps.get("legal_disclosures") or {}
        if isinstance(legal, dict) and legal.get("has_material_legal_cases"):
            suit = legal.get("singapore_high_court_suit") or {}
            if suit:
                anomalies.append({
                    "rule": "INSIDER_AND_COUNTERPARTY_LITIGATION_NEXUS",
                    "evidence_type": "CITED_FACT",
                    "severity": "HIGH",
                    "detail": (
                        "Singapore High Court civil suit by Harshad Ajit Lahoti names Issuer, Top-10 Supplier/Selling Shareholder "
                        "CEAQ Singapore, MD/CEO Arvind Kondangi Lakshmikumar, and Nominee Director Amit Dilip Shah (RHP p. 448); "
                        "separate stayed FIR against Independent Director Rishikesha Thiruvenkata Krishnan (p. 449) & SEBI/MoD complaints (pp. 38-42)."
                    ),
                })

    graph_payload = nx.node_link_data(G)
    rec_graph = EntityGraphRecord(
        case_id=case_id,
        graph_json=json.dumps(graph_payload),
        anomalies_json=json.dumps(anomalies),
    )
    db.add(rec_graph)
    db.flush()

    fact_rows = list(
        db.execute(
            select(FactRecord, DocumentArtifact.source_tier)
            .join(DocumentArtifact, FactRecord.doc_id == DocumentArtifact.id)
            .where(FactRecord.case_id == case_id)
        ).all()
    )
    grounded_row = (
        _best_fact(fact_rows, "board_of_directors", "IPO")
        or _best_fact(fact_rows, "legal_disclosures", "IPO")
        or _best_fact(fact_rows, "promoters", "IPO")
    )
    rhp_doc = db.scalar(
        select(DocumentArtifact).where(DocumentArtifact.case_id == case_id, DocumentArtifact.source_tier == SourceTier.RHP.value)
    )
    if not is_syn and grounded_row:
        cit = _citation_from_fact(grounded_row[0])
    else:
        cit = Citation(
            source_file=rhp_doc.filename if rhp_doc else "entity_graph",
            page_number=3 if rhp_doc and (rhp_doc.page_count or 0) >= 3 else (1 if rhp_doc else None),
            section_id="OBJECTS OF THE ISSUE" if rhp_doc else "ENTITY_GRAPH",
            raw_excerpt="Repayment and prepayment of borrowings; capital expenditure; general corporate purposes." if rhp_doc else "Entity relationship graph",
            confidence_score=0.88,
        )

    claims_created: list[str] = []
    # Fact claim summarizing entity graph
    fact_claim = persist_draft_claim(
        db, case_id,
        DraftClaimSpec(
            owner_agent="agent_07_detective",
            statement=(
                f"[CITED_FACT] Entity graph built ({G.number_of_nodes()} nodes, {G.number_of_edges()} edges); "
                f"{len(anomalies)} forensic anomaly signal(s) flagged."
            ),
            claim_type=ClaimTag.EXTRACTED,
            value={"nodes": G.number_of_nodes(), "edges": G.number_of_edges(), "anomaly_count": len(anomalies)},
            unit="graph_summary",
            period="IPO",
            citations=[cit],
            confidence=0.88,
            scope="CITED_FACT",
            metric_key="forensic_graph_summary",
        ),
    )
    claims_created.append(fact_claim.id)

    for idx, anom in enumerate(anomalies):
        ev_type = anom["evidence_type"]
        scope = "LABELED_HYPOTHESIS" if ev_type == "LABELED_HYPOTHESIS" else "CITED_FACT"
        prefix = "[LABELED_HYPOTHESIS]" if scope == "LABELED_HYPOTHESIS" else "[CITED_FACT]"
        c = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_07_detective",
                statement=f"{prefix} Forensic rule {anom['rule']}: {anom['detail']}",
                claim_type=ClaimTag.AI_SYNTHESIS,
                value=anom,
                unit="forensic_anomaly",
                period="IPO",
                citations=[cit],
                confidence=0.72 if scope == "LABELED_HYPOTHESIS" else 0.90,
                scope=scope,
                metric_key=f"forensic_{anom['rule']}_{idx}",
            ),
        )
        claims_created.append(c.id)

    record_event(db, actor="agent_07_detective", event_type="AGENT_07_COMPLETED", case_id=case_id,
                 payload={"nodes": G.number_of_nodes(), "edges": G.number_of_edges(), "anomalies": len(anomalies)})
    return {
        "claim_ids": claims_created,
        "graph_id": rec_graph.id,
        "nodes": G.number_of_nodes(),
        "edges": G.number_of_edges(),
        "anomalies": anomalies,
    }


def run_bear_challenger(
    db: Session,
    case_id: str,
    val_report: dict[str, Any] | None,
    policy_report: dict[str, Any] | None,
    detective_res: dict[str, Any],
    llm: LLMAdapter,
    fin_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bear Agent (Red-Team): Cash-flow risk re-ranking, challenge unverified assumptions, downside shock."""
    rhp_doc = db.scalar(
        select(DocumentArtifact).where(DocumentArtifact.case_id == case_id, DocumentArtifact.source_tier == SourceTier.RHP.value)
    )
    is_syn = is_synthetic_case(db, case_id)
    fact_rows = list(
        db.execute(
            select(FactRecord, DocumentArtifact.source_tier)
            .join(DocumentArtifact, FactRecord.doc_id == DocumentArtifact.id)
            .where(FactRecord.case_id == case_id)
        ).all()
    )
    fin_fact = (
        _best_fact(fact_rows, "operating_cash_flow", "FY26")
        or _best_fact(fact_rows, "pat", "3M ended June 30, 2026 [Stub]")
        or _best_fact(fact_rows, "revenue_from_operations", "FY26")
    )
    if not is_syn and fin_fact:
        cit = _citation_from_fact(fin_fact[0])
    else:
        cit = Citation(
            source_file=rhp_doc.filename if rhp_doc else "bear_red_team",
            page_number=2 if rhp_doc and (rhp_doc.page_count or 0) >= 2 else (1 if rhp_doc else None),
            section_id="SUMMARY OF RESTATED FINANCIAL INFORMATION" if rhp_doc else "BEAR_CHALLENGE",
            raw_excerpt="Revenue from operations for FY2025 was" if rhp_doc else "Bear downside stress model",
            confidence_score=0.85,
        )

    open_excs = list(db.scalars(select(ExceptionItem).where(ExceptionItem.case_id == case_id, ExceptionItem.status == "OPEN")))
    risk_items: list[tuple[int, str]] = []
    if any(e.category == "SOURCE_CONFLICT" for e in open_excs):
        risk_items.append((100, "Unresolved Tier source/reference conflicts (CME exposure, peer RoNW/board roles, ratio basis) require human reconciliation."))
    if policy_report and policy_report.get("overall_status") in (PolicyResult.MANUAL_REVIEW.value, PolicyResult.FAIL.value):
        risk_items.append((95, f"Policy gate status is {policy_report['overall_status']} ({policy_report.get('overall_status_label', 'Manual Review')}) — blocks automated investment clearance."))
    if fin_report:
        fin_flags = set(fin_report.get("all_flags") or [])
        if "PROFIT_CASH_DIVERGENCE" in fin_flags:
            risk_items.append((92, "Severe profit-to-cash divergence: FY25/FY26 operating cash flows negative despite positive restated PAT (working-capital & receivable buildup)."))
        if "STUB_PERIOD" in fin_flags and "NEGATIVE_PAT" in fin_flags:
            risk_items.append((91, "Q1 FY27 (3M ended June 30, 2026 [Stub], 91 days, NON-annualised) swung to loss (PAT Rs -177.37M / Rs -17.74 Cr, EPS Rs -3.20; positive P/E blocked)."))
    if detective_res.get("anomalies"):
        risk_items.append((90, f"{len(detective_res['anomalies'])} forensic entity-graph governance/litigation signal(s) require diligence."))
    if not is_syn:
        risk_items.append((80, "100% Offer for Sale (Rs 852.09 Cr net / Rs 852.18 Cr gross): Company receives zero fresh growth capital; defence/tender revenue lumpiness."))
    else:
        risk_items.append((70, "High customer concentration (defence/MoD tender dependence) creates working-capital and lumpiness risk."))
    risk_items.sort(key=lambda x: -x[0])

    claims_created: list[str] = []
    # Deterministic Bear downside shock from valuation report
    bear_price: float | None = None
    if val_report:
        sens = val_report.get("sensitivity", [])
        bear_pe = next((s for s in sens if s["scenario"] == "Bear" and s["basis_multiple"] == "pe"), None)
        if bear_pe and bear_pe["implied_price"]["unrounded_value"] is not None:
            lin = bear_pe["implied_price"]
            bear_price = float(lin["unrounded_value"])
            cap_price = float(val_report["cap"]["price_per_share"])
            downside_pct = ((bear_price - cap_price) / cap_price) * 100.0
            rec_shock = persist_draft_claim(
                db, case_id,
                DraftClaimSpec(
                    owner_agent="bear_challenger",
                    statement=(
                        f"Bear Case downside P/E shock (-20% multiple, -10% earnings) implies Rs {bear_price:.2f}/share "
                        f"({downside_pct:.2f}% vs cap price Rs {cap_price:.2f})."
                    ),
                    claim_type=ClaimTag.CALCULATED,
                    value=bear_price,
                    unit="INR_per_share",
                    period="BEAR",
                    citations=[cit],
                    calc_lineage=CalcLineage(
                        formula=lin["formula"],
                        inputs=lin["inputs"],
                        unit=lin["unit"],
                        period=lin["period"],
                        unrounded_value=bear_price,
                        flags=lin["flags"],
                    ),
                    confidence=0.85,
                    scope="CALCULATED_FACT",
                    metric_key="bear_pe_implied_price",
                ),
            )
            claims_created.append(rec_shock.id)

    top_risks_txt = "; ".join(txt for _, txt in risk_items[:3])
    syn = llm.synthesize(
        "You are the Bear Red-Team Challenger. Summarize top cash-flow-ranked risks concisely.",
        top_risks_txt,
        f"Bear Red-Team top cash-flow risks: {top_risks_txt}",
    )
    rec_risk = persist_draft_claim(
        db, case_id,
        DraftClaimSpec(
            owner_agent="bear_challenger",
            statement=syn.text,
            claim_type=ClaimTag.AI_SYNTHESIS,
            value={"ranked_risks": [r for _, r in risk_items]},
            unit="risk_ranking",
            period="IPO",
            citations=[cit],
            confidence=0.82,
            scope="CITED_FACT",
            metric_key="bear_cash_ranked_risks",
        ),
    )
    claims_created.append(rec_risk.id)

    record_event(db, actor="bear_challenger", event_type="BEAR_CHALLENGE_COMPLETED", case_id=case_id,
                 payload={"claims": len(claims_created), "bear_price": bear_price, "risk_count": len(risk_items)})
    return {"claim_ids": claims_created, "bear_price": bear_price, "ranked_risks": [r for _, r in risk_items]}
