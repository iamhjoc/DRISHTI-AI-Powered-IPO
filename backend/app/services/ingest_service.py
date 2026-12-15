"""Register -> parse -> persist pages -> extract cited FactRecords -> flag low-confidence OCR."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from sqlalchemy.orm import Session
from ..core import config
from ..core.enums import ExceptionCategory, Severity, SourceTier
from ..db.models import DocumentArtifact, ExceptionItem, FactRecord
from ..ingestion.field_extractors import extract_fields
from ..ingestion.ocr import suspicious_numeric_tokens
from ..ingestion.pdf_parser import LOW_OCR_CONFIDENCE, parse_document, save_pages
from ..ingestion.registry import register_document
from .audit_log import record_event

PARSED_DIR = config.DATA_DIR / "parsed"


def ingest(db: Session, *, case_id: str, path: Path, tier: SourceTier, source_owner: str | None = None,
           confidentiality_level: str = "INTERNAL", version_date: str | None = None,
           retrieval_ts: datetime | None = None, now: datetime | None = None) -> dict:
    doc, dup = register_document(db, case_id=case_id, path=path, tier=tier, source_owner=source_owner,
                                 confidentiality_level=confidentiality_level, version_date=version_date,
                                 retrieval_ts=retrieval_ts, now=now)
    if dup:
        return {"doc_id": doc.id, "duplicate": True, "facts": 0, "pages": doc.page_count}
    pages = parse_document(path)
    save_pages(pages, (config.DATA_DIR / "parsed") / f"{doc.id}.json")
    ocr_pages = [p.page_number for p in pages if p.method == "ocr"]
    doc.page_count = len(pages)
    doc.meta_json = json.dumps({"stored_path": str(path), "parsed": f"{doc.id}.json", "ocr_pages": ocr_pages})
    n = 0
    for p in pages:
        conf = p.ocr_confidence if p.method == "ocr" and p.ocr_confidence is not None else 0.95
        if p.method == "ocr" and conf < LOW_OCR_CONFIDENCE:
            db.add(ExceptionItem(case_id=case_id, category=ExceptionCategory.LOW_CONFIDENCE_OCR.value,
                                 severity=Severity.NON_CRITICAL.value,
                                 description=f"{path.name} p.{p.page_number}: OCR confidence {conf:.2f} < {LOW_OCR_CONFIDENCE}",
                                 details_json=json.dumps({"doc_id": doc.id, "page": p.page_number})))
        if p.method == "ocr":
            bad = suspicious_numeric_tokens(p.text)
            if bad:
                db.add(ExceptionItem(case_id=case_id, category=ExceptionCategory.LOW_CONFIDENCE_OCR.value,
                                     severity=Severity.CRITICAL.value,
                                     description=f"{path.name} p.{p.page_number}: OCR numeric tokens need human check: {bad}",
                                     details_json=json.dumps({"doc_id": doc.id, "page": p.page_number, "tokens": bad})))
        for e in extract_fields(p.page_number, p.text, conf):
            db.add(FactRecord(case_id=case_id, doc_id=doc.id, field=e.field, value_json=json.dumps(e.value),
                              unit=e.unit, period=e.period, source_file=path.name, page_number=e.page_number,
                              raw_excerpt=e.raw_excerpt, confidence=e.confidence,
                              validation_status="UNVALIDATED"))
            n += 1
    record_event(db, actor="ingestion", event_type="DOCUMENT_PARSED", case_id=case_id, entity_type="document",
                 entity_id=doc.id, payload={"pages": len(pages), "ocr_pages": ocr_pages, "facts": n})
    db.flush()
    return {"doc_id": doc.id, "duplicate": False, "facts": n, "pages": len(pages), "ocr_pages": ocr_pages}
