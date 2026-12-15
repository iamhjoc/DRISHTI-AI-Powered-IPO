"""Ingestion registry: SHA-256, doc_id, tier, staleness (Layer 1)."""
from __future__ import annotations
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core import config
from ..core.enums import ExceptionCategory, Severity, SourceTier
from ..db.models import DocumentArtifact, ExceptionItem
from ..services.audit_log import record_event


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC, matches DB columns


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_stale(retrieval_ts: datetime | None, now: datetime | None = None,
             window_hours: float = config.MARKET_DATA_STALENESS_HOURS) -> bool:
    """Missing retrieval timestamp counts as stale (cannot prove freshness)."""
    if retrieval_ts is None:
        return True
    now = now or utcnow()
    return (now - retrieval_ts) > timedelta(hours=window_hours)


def register_document(db: Session, *, case_id: str, path: Path, tier: SourceTier, source_owner: str | None = None,
                      confidentiality_level: str = "INTERNAL", version_date: str | None = None,
                      retrieval_ts: datetime | None = None, page_count: int | None = None,
                      meta: dict | None = None, now: datetime | None = None) -> tuple[DocumentArtifact, bool]:
    """Returns (artifact, is_duplicate). Duplicate = same sha256 already in this case (returned as-is)."""
    digest = sha256_file(path)
    existing = db.scalars(select(DocumentArtifact).where(
        DocumentArtifact.case_id == case_id, DocumentArtifact.sha256 == digest)).first()
    if existing:
        return existing, True
    doc = DocumentArtifact(case_id=case_id, filename=path.name, sha256=digest, source_tier=int(tier),
                           source_owner=source_owner, confidentiality_level=confidentiality_level,
                           version_date=version_date, ingestion_ts=now or utcnow(), retrieval_ts=retrieval_ts,
                           page_count=page_count, meta_json=json.dumps(meta or {}))
    db.add(doc)
    db.flush()
    record_event(db, actor="ingestion", event_type="DOCUMENT_REGISTERED", case_id=case_id,
                 entity_type="document", entity_id=doc.id,
                 payload={"filename": path.name, "sha256": digest, "tier": int(tier)})
    if tier == SourceTier.PUBLIC_SNAPSHOT and is_stale(retrieval_ts, now):
        db.add(ExceptionItem(
            case_id=case_id, category=ExceptionCategory.STALE_SNAPSHOT.value, severity=Severity.NON_CRITICAL.value,
            description=f"Market snapshot '{path.name}' is stale or has no retrieval timestamp "
                        f"(window {config.MARKET_DATA_STALENESS_HOURS}h).",
            details_json=json.dumps({"doc_id": doc.id, "retrieval_ts": retrieval_ts.isoformat() if retrieval_ts else None})))
    return doc, False
