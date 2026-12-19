"""LangGraph 10-Agent Analysis & Independent Audit Pipeline (Layer 2 & Layer 3)."""
from __future__ import annotations
import operator
import threading
from typing import Annotated, Any, TypedDict
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import config
from ..core.enums import ClaimStatus
from ..db.models import ClaimRecord
from ..services import claim_service
from ..services.audit_log import record_event
from ..agents.auditor_chair import (
    audit_pending_claims,
    record_committee_dissent,
    repair_failed_claims,
    run_agent_10_readiness,
    seed_defective_claims,
)
from ..agents.contracts import PipelineRunConfig
from ..agents.detective_bear import run_agent_07_detective, run_bear_challenger
from ..agents.discovery_agents import run_agent_01_discovery, run_agent_02_extractor
from ..agents.external_agents import run_agent_06_news, run_agent_08_sentiment
from ..agents.llm_adapter import LLMAdapter
from ..agents.specialist_agents import run_agent_03_financial, run_agent_04_valuation, run_agent_05_policy


class PipelineState(TypedDict, total=False):
    case_id: str
    trace: Annotated[list[str], operator.add]
    claim_ids: Annotated[list[str], operator.add]
    issue_meta: dict[str, Any]
    missing_fields: list[str]
    fin_report: dict[str, Any] | None
    val_report: dict[str, Any] | None
    policy_report: dict[str, Any] | None
    news_res: dict[str, Any]
    sent_res: dict[str, Any]
    detective_res: dict[str, Any]
    bear_res: dict[str, Any]
    audit_rounds: int
    last_audit: dict[str, Any]
    has_repairable_failures: bool
    dissent_ids: list[str]
    deliverable_manifest: dict[str, Any]


def build_pipeline_graph(db: Session, cfg: PipelineRunConfig, llm: LLMAdapter):
    db_lock = threading.Lock()

    def node_01_discovery(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_agent_01_discovery(db, state["case_id"], cfg)
        return {"trace": ["agent_01_discovery"], "claim_ids": res["claim_ids"], "issue_meta": res["issue_meta"]}

    def node_02_extractor(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_agent_02_extractor(db, state["case_id"], cfg)
        return {"trace": ["agent_02_extractor"], "claim_ids": res["claim_ids"], "missing_fields": res["missing_fields"]}

    def node_03_financial(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_agent_03_financial(db, state["case_id"], cfg)
        return {"trace": ["agent_03_financial"], "claim_ids": res["claim_ids"], "fin_report": res["report"]}

    def node_04_valuation(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_agent_04_valuation(db, state["case_id"], cfg, state.get("fin_report"))
        return {"trace": ["agent_04_valuation"], "claim_ids": res["claim_ids"], "val_report": res["report"]}

    def node_05_policy(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            # Compute cap market cap from issue_meta if valuation ran concurrently and pre_issue_shares is known
            val_rep = state.get("val_report")
            if val_rep is None and state.get("issue_meta", {}).get("price_band_cap"):
                from ..ingestion.registry import is_synthetic_case
                pre_shares = cfg.pre_issue_shares_mn if cfg.pre_issue_shares_mn is not None else (50.0 if is_synthetic_case(db, state["case_id"]) else None)
                if pre_shares is not None:
                    cap = float(state["issue_meta"]["price_band_cap"])
                    fresh = float(state["issue_meta"].get("fresh_issue_size_mn") or 0.0)
                    shares = pre_shares + (fresh / cap if cap > 0 else 0.0)
                    val_rep = {"cap": {"market_cap_cr": {"unrounded_value": (cap * shares) / 10.0}, "price_per_share": cap}}
            res = run_agent_05_policy(db, state["case_id"], cfg, val_rep)
        return {"trace": ["agent_05_policy"], "claim_ids": res["claim_ids"], "policy_report": res["report"]}

    def node_06_news(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_agent_06_news(db, state["case_id"], cfg, llm)
        return {"trace": ["agent_06_news"], "claim_ids": res["claim_ids"], "news_res": res}

    def node_08_sentiment(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_agent_08_sentiment(db, state["case_id"], cfg)
        return {"trace": ["agent_08_sentiment"], "claim_ids": res["claim_ids"], "sent_res": res}

    def node_bc_join(state: PipelineState) -> dict[str, Any]:
        return {"trace": ["stage_bc_join"]}

    def node_07_detective(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_agent_07_detective(db, state["case_id"], cfg)
        return {"trace": ["agent_07_detective"], "claim_ids": res["claim_ids"], "detective_res": res}

    def node_bear_challenger(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = run_bear_challenger(
                db, state["case_id"], state.get("val_report"), state.get("policy_report"),
                state.get("detective_res", {}), llm, fin_report=state.get("fin_report"),
            )
        return {"trace": ["bear_challenger"], "claim_ids": res["claim_ids"], "bear_res": res}

    def node_submit_claims(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            seeded: list[str] = []
            if cfg.seed_repairable_error or cfg.seed_unrepairable_error:
                seeded = seed_defective_claims(
                    db, state["case_id"],
                    repairable=cfg.seed_repairable_error,
                    unrepairable=cfg.seed_unrepairable_error,
                )
            drafts = list(
                db.scalars(
                    select(ClaimRecord).where(
                        ClaimRecord.case_id == state["case_id"],
                        ClaimRecord.status == ClaimStatus.DRAFT.value,
                    )
                )
            )
            for cl in drafts:
                claim_service.submit_for_audit(db, cl, actor=cl.owner_agent)
            db.flush()
        return {"trace": ["submit_claims"], "claim_ids": seeded, "audit_rounds": 0}

    def node_09_auditor(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            res = audit_pending_claims(db, state["case_id"])
            failed_rows = list(
                db.scalars(
                    select(ClaimRecord).where(
                        ClaimRecord.case_id == state["case_id"],
                        ClaimRecord.status == ClaimStatus.FAILED.value,
                    )
                )
            )
            has_repairable = any(cl.retry_count < config.MAX_REPAIR_RETRIES for cl in failed_rows)
        rounds = int(state.get("audit_rounds", 0)) + 1
        return {
            "trace": [f"agent_09_auditor_round_{rounds}"],
            "audit_rounds": rounds,
            "last_audit": res,
            "has_repairable_failures": has_repairable and rounds <= (config.MAX_REPAIR_RETRIES + 1),
        }

    def node_repair_claims(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            repaired = repair_failed_claims(db, state["case_id"])
        return {"trace": [f"repair_claims_{len(repaired)}"]}

    def route_after_audit(state: PipelineState) -> str:
        if state.get("has_repairable_failures"):
            return "repair_claims"
        return "chair_reconciler"

    def node_chair_reconciler(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            dissents = record_committee_dissent(
                db, state["case_id"],
                state.get("val_report"),
                state.get("bear_res", {}),
                state.get("policy_report"),
                state.get("detective_res", {}),
                state.get("sent_res", {}),
                fin_report=state.get("fin_report"),
            )
        return {"trace": ["chair_reconciler"], "dissent_ids": dissents}

    def node_10_readiness(state: PipelineState) -> dict[str, Any]:
        with db_lock:
            manifest = run_agent_10_readiness(db, state["case_id"], state.get("policy_report"))
        return {"trace": ["agent_10_readiness"], "deliverable_manifest": manifest}

    g = StateGraph(PipelineState)
    g.add_node("agent_01_discovery", node_01_discovery)
    g.add_node("agent_02_extractor", node_02_extractor)
    g.add_node("agent_03_financial", node_03_financial)
    g.add_node("agent_04_valuation", node_04_valuation)
    g.add_node("agent_05_policy", node_05_policy)
    g.add_node("agent_06_news", node_06_news)
    g.add_node("agent_08_sentiment", node_08_sentiment)
    g.add_node("stage_bc_join", node_bc_join)
    g.add_node("agent_07_detective", node_07_detective)
    g.add_node("bear_challenger", node_bear_challenger)
    g.add_node("submit_claims", node_submit_claims)
    g.add_node("agent_09_auditor", node_09_auditor)
    g.add_node("repair_claims", node_repair_claims)
    g.add_node("chair_reconciler", node_chair_reconciler)
    g.add_node("agent_10_readiness", node_10_readiness)

    g.add_edge(START, "agent_01_discovery")
    g.add_edge("agent_01_discovery", "agent_02_extractor")

    # Parallel fan-out across Stage B (03, 04, 05) and Stage C (06, 08)
    for node_name in ("agent_03_financial", "agent_04_valuation", "agent_05_policy", "agent_06_news", "agent_08_sentiment"):
        g.add_edge("agent_02_extractor", node_name)
        g.add_edge(node_name, "stage_bc_join")

    # Stage D join -> Forensic Detective -> Bear Red-Team -> Audit & Bounded Repair Loop
    g.add_edge("stage_bc_join", "agent_07_detective")
    g.add_edge("agent_07_detective", "bear_challenger")
    g.add_edge("bear_challenger", "submit_claims")
    g.add_edge("submit_claims", "agent_09_auditor")
    g.add_conditional_edges(
        "agent_09_auditor",
        route_after_audit,
        {"repair_claims": "repair_claims", "chair_reconciler": "chair_reconciler"},
    )
    g.add_edge("repair_claims", "agent_09_auditor")
    g.add_edge("chair_reconciler", "agent_10_readiness")
    g.add_edge("agent_10_readiness", END)

    return g.compile()


def run_pipeline(db: Session, case_id: str, cfg: PipelineRunConfig | None = None) -> dict[str, Any]:
    cfg = cfg or PipelineRunConfig()
    llm = LLMAdapter(provider=cfg.llm_provider)
    record_event(db, actor="pipeline_orchestrator", event_type="PIPELINE_STARTED", case_id=case_id,
                 payload={"llm_provider": cfg.llm_provider,
                          "issue_mode": cfg.issue_mode,
                          "is_tech_led": cfg.is_tech_led,
                          "seed_repairable_error": cfg.seed_repairable_error,
                          "seed_unrepairable_error": cfg.seed_unrepairable_error})

    app = build_pipeline_graph(db, cfg, llm)
    final_state = app.invoke({"case_id": case_id, "trace": [], "claim_ids": []})

    all_claims = list(db.scalars(select(ClaimRecord).where(ClaimRecord.case_id == case_id)))
    status_counts = {s.value: sum(1 for c in all_claims if c.status == s.value) for s in ClaimStatus}

    record_event(db, actor="pipeline_orchestrator", event_type="PIPELINE_COMPLETED", case_id=case_id,
                 payload={"status_counts": status_counts, "audit_rounds": final_state.get("audit_rounds", 0),
                          "dissent_count": len(final_state.get("dissent_ids", []))})

    return {
        "case_id": case_id,
        "trace": final_state.get("trace", []),
        "audit_rounds": final_state.get("audit_rounds", 0),
        "claims_summary": status_counts,
        "policy_overall_status": (final_state.get("policy_report") or {}).get("overall_status"),
        "policy_report": final_state.get("policy_report"),
        "financial_report": final_state.get("fin_report"),
        "valuation_report": final_state.get("val_report"),
        "detective_summary": {
            "nodes": (final_state.get("detective_res") or {}).get("nodes", 0),
            "edges": (final_state.get("detective_res") or {}).get("edges", 0),
            "anomalies": (final_state.get("detective_res") or {}).get("anomalies", []),
        },
        "bear_summary": final_state.get("bear_res"),
        "dissent_ids": final_state.get("dissent_ids", []),
        "deliverable_manifest": final_state.get("deliverable_manifest"),
    }
