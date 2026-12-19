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


TIER_LABELS = {
    SourceTier.RHP.value: "Tier 1: RHP",
    SourceTier.EXCHANGE_ISSUER_LM.value: "Tier 2: Exchange / Issuer / LM",
    SourceTier.ANCHOR.value: "Tier 3: Anchor Filing",
    SourceTier.INVESTMENT_POLICY.value: "Tier 4: Policy & Internal Data",
    SourceTier.PUBLIC_SNAPSHOT.value: "Tier 5: Approved Public Snapshot",
    SourceTier.PRIOR_NOTE.value: "Tier 6: Format Reference Only",
}

DEFAULT_NON_RELIANCE_CAVEAT = (
    "Unofficial/volatile public-market indicator; supplementary context only — never primary valuation or policy evidence."
)


def infer_document_type(filename: str, tier: SourceTier) -> str:
    low = filename.lower()
    if tier == SourceTier.RHP:
        return "RHP"
    if tier == SourceTier.EXCHANGE_ISSUER_LM:
        return "PRICE_BAND_AD" if ("price band" in low or "price_band" in low) else "EXCHANGE_FILING"
    if tier == SourceTier.ANCHOR:
        return "ANCHOR_FILING"
    if tier == SourceTier.INVESTMENT_POLICY:
        if "rating" in low:
            return "RATING_RATIONALE"
        if "exposure" in low or low.endswith(".pptx"):
            return "CME_EXPOSURE"
        return "INVESTMENT_POLICY"
    if tier == SourceTier.PUBLIC_SNAPSHOT:
        return "PUBLIC_SNAPSHOT"
    return "FORMAT_REFERENCE"


def is_synthetic_case(db: Session, case_id: str) -> bool:
    """True only when the case contains explicitly flagged synthetic fixture artifacts."""
    docs = list(db.scalars(select(DocumentArtifact).where(DocumentArtifact.case_id == case_id)))
    for d in docs:
        if "fixture" in d.filename.lower():
            return True
        try:
            meta = json.loads(d.meta_json or "{}")
            if meta.get("is_synthetic") is True:
                return True
        except Exception:
            pass
    return False


def register_document(db: Session, *, case_id: str, path: Path, tier: SourceTier, source_owner: str | None = None,
                      confidentiality_level: str = "INTERNAL", version_date: str | None = None,
                      retrieval_ts: datetime | None = None, page_count: int | None = None,
                      document_type: str | None = None,
                      meta: dict | None = None, now: datetime | None = None) -> tuple[DocumentArtifact, bool]:
    """Returns (artifact, is_duplicate). Duplicate = same sha256 already in this case (returned as-is)."""
    digest = sha256_file(path)
    existing = db.scalars(select(DocumentArtifact).where(
        DocumentArtifact.case_id == case_id, DocumentArtifact.sha256 == digest)).first()
    if existing:
        record_event(db, actor="ingestion", event_type="DOCUMENT_DUPLICATE_REJECTED", case_id=case_id,
                     entity_type="document", entity_id=existing.id,
                     payload={"attempted_filename": path.name, "existing_filename": existing.filename,
                              "sha256": digest})
        return existing, True
    doc_type = document_type or infer_document_type(path.name, tier)
    meta_dict = dict(meta or {})
    meta_dict.setdefault("document_type", doc_type)
    if tier == SourceTier.PUBLIC_SNAPSHOT:
        meta_dict.setdefault("non_reliance_caveat", DEFAULT_NON_RELIANCE_CAVEAT)
    if tier == SourceTier.PRIOR_NOTE:
        meta_dict["reference_only"] = True
        meta_dict["factual_evidence_allowed"] = False
        meta_dict.setdefault("usage_note", "Layout and formula reference only — never primary factual evidence.")
    doc = DocumentArtifact(case_id=case_id, filename=path.name, document_type=doc_type, sha256=digest,
                           source_tier=int(tier), source_owner=source_owner,
                           confidentiality_level=confidentiality_level, version_date=version_date,
                           ingestion_ts=now or utcnow(), retrieval_ts=retrieval_ts,
                           page_count=page_count, meta_json=json.dumps(meta_dict))
    db.add(doc)
    db.flush()
    record_event(db, actor="ingestion", event_type="DOCUMENT_REGISTERED", case_id=case_id,
                 entity_type="document", entity_id=doc.id,
                 payload={"filename": path.name, "document_type": doc_type, "sha256": digest, "tier": int(tier)})
    if tier == SourceTier.PUBLIC_SNAPSHOT and is_stale(retrieval_ts, now):
        db.add(ExceptionItem(
            case_id=case_id, category=ExceptionCategory.STALE_SNAPSHOT.value, severity=Severity.NON_CRITICAL.value,
            description=f"Market snapshot '{path.name}' is stale or has no retrieval timestamp "
                        f"(window {config.MARKET_DATA_STALENESS_HOURS}h).",
            details_json=json.dumps({"doc_id": doc.id, "retrieval_ts": retrieval_ts.isoformat() if retrieval_ts else None})))
    return doc, False
