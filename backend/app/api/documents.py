from __future__ import annotations
import json
import shutil
from pathlib import Path
from datetime import datetime
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core import config
from ..core.enums import SourceTier
from ..db.models import CaseFile, DocumentArtifact, FactRecord
from ..ingestion import conflict_detector as cd
from ..ingestion import fixtures_tonbo
from ..ingestion.page_cropper import render_page_png
from ..ingestion.registry import is_stale as check_stale
from ..services.ingest_service import ingest
from .routes import get_db

router = APIRouter()


def _case(db: Session, case_id: str) -> CaseFile:
    c = db.get(CaseFile, case_id)
    if not c:
        raise HTTPException(404, "case not found")
    return c


@router.post("/api/cases/{case_id}/documents")
def upload(case_id: str, file: UploadFile = File(...), source_tier: int = Form(...), source_owner: str | None = Form(None),
           confidentiality_level: str = Form("INTERNAL"), version_date: str | None = Form(None),
           retrieval_ts: datetime | None = Form(None), db: Session = Depends(get_db)):
    _case(db, case_id)
    try:
        tier = SourceTier(source_tier)
    except ValueError:
        raise HTTPException(422, "source_tier must be 1..6")
    dest_dir = config.DATA_DIR / "uploads" / case_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / file.filename.replace("/", "_")
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return ingest(db, case_id=case_id, path=dest, tier=tier, source_owner=source_owner,
                  confidentiality_level=confidentiality_level, version_date=version_date, retrieval_ts=retrieval_ts)


@router.get("/api/cases/{case_id}/documents")
def list_docs(case_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(DocumentArtifact).where(DocumentArtifact.case_id == case_id).order_by(DocumentArtifact.source_tier))
    out = []
    for d in rows:
        meta = json.loads(d.meta_json or "{}")
        stale = (
            check_stale(d.retrieval_ts, now=d.ingestion_ts)
            if d.source_tier == SourceTier.PUBLIC_SNAPSHOT.value
            else False
        )
        out.append({
            "doc_id": d.id,
            "filename": d.filename,
            "sha256": d.sha256,
            "tier": d.source_tier,
            "source_owner": d.source_owner,
            "confidentiality_level": d.confidentiality_level,
            "version_date": d.version_date,
            "ingestion_ts": d.ingestion_ts.isoformat() if d.ingestion_ts else None,
            "pages": d.page_count,
            "retrieval_ts": d.retrieval_ts.isoformat() if d.retrieval_ts else None,
            "ocr_pages": meta.get("ocr_pages", []),
            "is_stale": stale,
            "is_synthetic": "fixture" in d.filename.lower(),
        })
    return out


@router.get("/api/cases/{case_id}/facts")
def list_facts(case_id: str, db: Session = Depends(get_db)):
    return [
        {
            "id": f.id,
            "doc_id": f.doc_id,
            "field": f.field,
            "value": json.loads(f.value_json),
            "unit": f.unit,
            "period": f.period,
            "source_file": f.source_file,
            "page_number": f.page_number,
            "section_id": f.section_id,
            "raw_excerpt": f.raw_excerpt,
            "bbox": json.loads(f.bbox_json) if f.bbox_json else None,
            "confidence": f.confidence,
            "validation_status": f.validation_status,
            "criticality": f.criticality,
        }
        for f in db.scalars(select(FactRecord).where(FactRecord.case_id == case_id))
    ]


@router.post("/api/cases/{case_id}/conflicts/scan")
def scan(case_id: str, db: Session = Depends(get_db)):
    _case(db, case_id)
    conflicts = cd.detect_conflicts(cd.observations_from_db(db, case_id))
    created = cd.persist_conflicts(db, case_id, conflicts)
    return {"detected": len(conflicts), "new_exceptions": len(created), "keys": [c.key for c in conflicts]}


@router.get("/api/documents/{doc_id}/pages/{page}/image")
def page_image(doc_id: str, page: int, bbox: str | None = Query(default=None), db: Session = Depends(get_db)):
    d = db.get(DocumentArtifact, doc_id)
    if not d:
        raise HTTPException(404, "document not found")
    path = json.loads(d.meta_json or "{}").get("stored_path")
    if not path or not str(path).lower().endswith(".pdf"):
        raise HTTPException(415, "page image available for PDFs only")
    parsed_bbox: tuple[float, float, float, float] | None = None
    if bbox:
        try:
            parts = [float(x.strip()) for x in bbox.split(",")]
            if len(parts) != 4:
                raise ValueError("expected 4 coordinates")
            # Pad slightly for readable UI crop
            x0, y0, x1, y1 = parts
            parsed_bbox = (max(0.0, x0 - 18.0), max(0.0, y0 - 14.0), x1 + 18.0, y1 + 14.0)
        except Exception:
            raise HTTPException(422, "bbox must be 'x0,y0,x1,y1'")
    try:
        return Response(render_page_png(Path(path), page, bbox=parsed_bbox), media_type="image/png")
    except IndexError as e:
        raise HTTPException(404, str(e))


@router.post("/api/cases/{case_id}/load-tonbo-fixture")
def load_fixture(case_id: str, db: Session = Depends(get_db)):
    _case(db, case_id)
    specs = fixtures_tonbo.generate(config.ROOT / "sample_data" / "tonbo")
    return [ingest(db, case_id=case_id, **s) | {"file": s["path"].name} for s in specs]
