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
from ..ingestion.pdf_parser import LOW_OCR_CONFIDENCE, load_pages, parse_document, save_pages
from ..ingestion.registry import register_document
from ..ingestion.tonbo_extractors import extract_rich_document_facts
from .audit_log import record_event

PARSED_DIR = config.DATA_DIR / "parsed"


def ingest(db: Session, *, case_id: str, path: Path, tier: SourceTier, source_owner: str | None = None,
           confidentiality_level: str = "INTERNAL", version_date: str | None = None,
           retrieval_ts: datetime | None = None, document_type: str | None = None,
           meta: dict | None = None, skip_fact_extraction: bool = False,
           now: datetime | None = None) -> dict:
    doc, dup = register_document(db, case_id=case_id, path=path, tier=tier, source_owner=source_owner,
                                 confidentiality_level=confidentiality_level, version_date=version_date,
                                 retrieval_ts=retrieval_ts, document_type=document_type, meta=meta, now=now)
    if dup:
        return {
            "doc_id": doc.id,
            "filename": doc.filename,
            "sha256": doc.sha256,
            "duplicate": True,
            "warning": (
                f"Duplicate upload detected: '{path.name}' matches existing '{doc.filename}' "
                f"(SHA-256 {doc.sha256[:12]}...). Ignored with zero double-counting."
            ),
            "facts": 0,
            "pages": doc.page_count,
        }

    cache_path = (config.DATA_DIR / "parsed_cache") / f"{doc.sha256}.json"
    shared_cache = (config.ROOT / "data" / "parsed_cache") / f"{doc.sha256}.json"
    if cache_path.exists():
        pages = load_pages(cache_path)
    elif shared_cache.exists():
        pages = load_pages(shared_cache)
    else:
        pages = parse_document(path)
        save_pages(pages, cache_path)
    save_pages(pages, (config.DATA_DIR / "parsed") / f"{doc.id}.json")

    ocr_pages = [p.page_number for p in pages if p.method == "ocr"]
    doc.page_count = len(pages)
    existing_meta = json.loads(doc.meta_json or "{}")
    existing_meta.update({"stored_path": str(path), "parsed": f"{doc.id}.json", "ocr_pages": ocr_pages})
    doc.meta_json = json.dumps(existing_meta)

    # Tier 6 (PRIOR_NOTE) is strictly layout/formula reference only — never primary factual evidence.
    extract_facts_enabled = not skip_fact_extraction and tier != SourceTier.PRIOR_NOTE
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
        if extract_facts_enabled:
            for e in extract_fields(p.page_number, p.text, conf):
                db.add(FactRecord(case_id=case_id, doc_id=doc.id, field=e.field, value_json=json.dumps(e.value),
                                  unit=e.unit, period=e.period, source_file=path.name, page_number=e.page_number,
                                  section_id=p.section_id, raw_excerpt=e.raw_excerpt, confidence=e.confidence,
                                  validation_status="UNVALIDATED"))
                n += 1
    if extract_facts_enabled and not (meta or {}).get("is_synthetic") and "fixture" not in path.name.lower():
        n += extract_rich_document_facts(db, case_id=case_id, doc=doc, path=path, pages=pages)
    record_event(db, actor="ingestion", event_type="DOCUMENT_PARSED", case_id=case_id, entity_type="document",
                 entity_id=doc.id, payload={"pages": len(pages), "ocr_pages": ocr_pages, "facts": n,
                                            "reference_only": tier == SourceTier.PRIOR_NOTE})
    db.flush()
    return {
        "doc_id": doc.id,
        "filename": doc.filename,
        "document_type": doc.document_type,
        "sha256": doc.sha256,
        "duplicate": False,
        "facts": n,
        "pages": len(pages),
        "ocr_pages": ocr_pages,
        "reference_only": tier == SourceTier.PRIOR_NOTE,
    }
