"""SQLAlchemy 2.0 models. PostgreSQL-compatible types only (String/Text/Integer/Float/DateTime)."""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class CaseFile(Base):
    __tablename__ = "case_files"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(200))
    issuer: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(40), default="OPEN")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class DocumentArtifact(Base):
    __tablename__ = "document_artifacts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_files.id"))
    filename: Mapped[str] = mapped_column(String(300))
    document_type: Mapped[Optional[str]] = mapped_column(String(60))
    sha256: Mapped[str] = mapped_column(String(64))
    source_tier: Mapped[int] = mapped_column(Integer)
    source_owner: Mapped[Optional[str]] = mapped_column(String(200))
    confidentiality_level: Mapped[str] = mapped_column(String(40), default="INTERNAL")
    version_date: Mapped[Optional[str]] = mapped_column(String(20))
    ingestion_ts: Mapped[datetime] = mapped_column(DateTime, default=_now)
    retrieval_ts: Mapped[Optional[datetime]] = mapped_column(DateTime)
    page_count: Mapped[Optional[int]] = mapped_column(Integer)
    meta_json: Mapped[Optional[str]] = mapped_column(Text)


class FactRecord(Base):
    __tablename__ = "fact_records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_files.id"))
    doc_id: Mapped[Optional[str]] = mapped_column(ForeignKey("document_artifacts.id"))
    field: Mapped[str] = mapped_column(String(200))
    value_json: Mapped[str] = mapped_column(Text)
    unit: Mapped[Optional[str]] = mapped_column(String(40))
    period: Mapped[Optional[str]] = mapped_column(String(40))
    source_file: Mapped[str] = mapped_column(String(300))
    page_number: Mapped[Optional[int]] = mapped_column(Integer)
    section_id: Mapped[Optional[str]] = mapped_column(String(100))
    raw_excerpt: Mapped[str] = mapped_column(Text)
    bbox_json: Mapped[Optional[str]] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    validation_status: Mapped[str] = mapped_column(String(30), default="UNVALIDATED")
    criticality: Mapped[str] = mapped_column(String(20), default="NON_CRITICAL")


class ClaimRecord(Base):
    __tablename__ = "claim_records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_files.id"))
    owner_agent: Mapped[str] = mapped_column(String(80))
    statement: Mapped[str] = mapped_column(Text)
    claim_type: Mapped[str] = mapped_column(String(20))
    value_json: Mapped[Optional[str]] = mapped_column(Text)
    unit: Mapped[Optional[str]] = mapped_column(String(40))
    period: Mapped[Optional[str]] = mapped_column(String(40))
    citations_json: Mapped[str] = mapped_column(Text, nullable=False)
    calc_lineage_json: Mapped[Optional[str]] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text)
    audit_notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class ExceptionItem(Base):
    __tablename__ = "exception_items"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_files.id"))
    category: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(20), default="NON_CRITICAL")
    description: Mapped[str] = mapped_column(Text)
    details_json: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    resolution: Mapped[Optional[str]] = mapped_column(Text)
    resolved_by: Mapped[Optional[str]] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class DissentEntry(Base):
    __tablename__ = "dissent_entries"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_files.id"))
    topic: Mapped[str] = mapped_column(String(300))
    agent_a: Mapped[str] = mapped_column(String(80))
    view_a: Mapped[str] = mapped_column(Text)
    agent_b: Mapped[str] = mapped_column(String(80))
    view_b: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Override(Base):
    __tablename__ = "overrides"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_files.id"))
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(32))
    field: Mapped[str] = mapped_column(String(200))
    old_value: Mapped[Optional[str]] = mapped_column(Text)
    new_value: Mapped[Optional[str]] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(100))
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[Optional[str]] = mapped_column(String(32))
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)
    actor: Mapped[str] = mapped_column(String(100))
    event_type: Mapped[str] = mapped_column(String(60))
    entity_type: Mapped[Optional[str]] = mapped_column(String(40))
    entity_id: Mapped[Optional[str]] = mapped_column(String(32))
    payload_json: Mapped[Optional[str]] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)


class EntityGraphRecord(Base):
    __tablename__ = "entity_graphs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_files.id"))
    graph_json: Mapped[str] = mapped_column(Text)
    anomalies_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# Invariant 5: audit_events is append-only at ORM level.
@event.listens_for(AuditEvent, "before_update")
def _no_update(mapper, connection, target):  # pragma: no cover - exercised in tests
    raise RuntimeError("audit_events is append-only: UPDATE forbidden")


@event.listens_for(AuditEvent, "before_delete")
def _no_delete(mapper, connection, target):  # pragma: no cover
    raise RuntimeError("audit_events is append-only: DELETE forbidden")
