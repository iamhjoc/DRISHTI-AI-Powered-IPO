from __future__ import annotations
import json
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.contracts import PipelineRunConfig
from ..core.enums import ClaimStatus
from ..db.models import CaseFile, ClaimRecord, DissentEntry, EntityGraphRecord
from ..graph.pipeline import run_pipeline
from .routes import get_db

router = APIRouter()


def _case_or_404(db: Session, case_id: str) -> CaseFile:
    c = db.get(CaseFile, case_id)
    if not c:
        raise HTTPException(404, "case not found")
    return c


@router.post("/api/cases/{case_id}/pipeline/run")
def run_case_pipeline(
    case_id: str,
    body: PipelineRunConfig | None = Body(default=None),
    db: Session = Depends(get_db),
):
    _case_or_404(db, case_id)
    return run_pipeline(db, case_id, body or PipelineRunConfig())


@router.get("/api/cases/{case_id}/pipeline/status")
def get_pipeline_status(case_id: str, db: Session = Depends(get_db)):
    _case_or_404(db, case_id)
    claims = list(db.scalars(select(ClaimRecord).where(ClaimRecord.case_id == case_id)))
    counts = {s.value: sum(1 for c in claims if c.status == s.value) for s in ClaimStatus}
    dissents = list(db.scalars(select(DissentEntry).where(DissentEntry.case_id == case_id)))
    graphs = list(db.scalars(select(EntityGraphRecord).where(EntityGraphRecord.case_id == case_id)))
    return {
        "case_id": case_id,
        "claims_summary": counts,
        "dissent_count": len(dissents),
        "has_entity_graph": len(graphs) > 0,
    }


@router.get("/api/cases/{case_id}/dissent")
def list_dissent(case_id: str, db: Session = Depends(get_db)):
    _case_or_404(db, case_id)
    rows = db.scalars(select(DissentEntry).where(DissentEntry.case_id == case_id).order_by(DissentEntry.recorded_at))
    return [
        {
            "id": d.id,
            "topic": d.topic,
            "agent_a": d.agent_a,
            "view_a": d.view_a,
            "agent_b": d.agent_b,
            "view_b": d.view_b,
            "recorded_at": d.recorded_at.isoformat(),
        }
        for d in rows
    ]


@router.get("/api/cases/{case_id}/graph")
def get_entity_graph(case_id: str, db: Session = Depends(get_db)):
    _case_or_404(db, case_id)
    rec = db.scalar(
        select(EntityGraphRecord)
        .where(EntityGraphRecord.case_id == case_id)
        .order_by(EntityGraphRecord.created_at.desc())
    )
    if not rec:
        raise HTTPException(404, "entity graph not yet built")
    return {
        "id": rec.id,
        "case_id": case_id,
        "graph": json.loads(rec.graph_json),
        "anomalies": json.loads(rec.anomalies_json),
        "created_at": rec.created_at.isoformat(),
    }
