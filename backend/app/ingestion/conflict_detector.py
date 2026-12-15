"""6-tier source conflict detection. NEVER silently picks a winner (Layer 1 conflict rule)."""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..core.enums import ExceptionCategory, Severity, SourceTier
from ..db.models import DocumentArtifact, ExceptionItem, FactRecord
from ..services.audit_log import record_event

REL_TOL = 1e-9


@dataclass(frozen=True)
class Observation:
    field: str
    period: str | None
    value: float | str
    unit: str | None
    tier: int
    doc_id: str
    source_file: str
    page_number: int | None
    raw_excerpt: str


@dataclass
class SourceConflict:
    field: str
    period: str | None
    kind: str                      # VALUE_MISMATCH | UNIT_MISMATCH
    observations: list[Observation]
    precedence_suggestion: str     # advisory only; human must resolve

    @property
    def key(self) -> str:
        return f"{self.field}|{self.period}"


def _equal(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= REL_TOL * max(1.0, abs(a), abs(b))
    return str(a).strip().lower() == str(b).strip().lower()


def detect_conflicts(observations: list[Observation]) -> list[SourceConflict]:
    groups: dict[tuple, list[Observation]] = {}
    for o in observations:
        groups.setdefault((o.field, o.period), []).append(o)
    out: list[SourceConflict] = []
    for (f, p), obs in groups.items():
        by_doc = {o.doc_id: o for o in obs}          # one voice per document
        if len(by_doc) < 2:
            continue
        obs = sorted(by_doc.values(), key=lambda o: (o.tier, o.doc_id))
        kind = None
        if len({o.unit for o in obs}) > 1:
            kind = "UNIT_MISMATCH"
        elif any(not _equal(obs[0].value, o.value) for o in obs[1:]):
            kind = "VALUE_MISMATCH"
        if kind:
            best = obs[0]
            out.append(SourceConflict(f, p, kind, obs,
                       f"Tier {best.tier} ({SourceTier(best.tier).name}) outranks others; "
                       f"advisory only — human resolution required."))
    return out


def observations_from_db(db: Session, case_id: str) -> list[Observation]:
    rows = db.execute(select(FactRecord, DocumentArtifact).join(
        DocumentArtifact, FactRecord.doc_id == DocumentArtifact.id).where(FactRecord.case_id == case_id)).all()
    obs = []
    for fr, doc in rows:
        v = json.loads(fr.value_json)
        if isinstance(v, (int, float, str)):
            obs.append(Observation(fr.field, fr.period, v, fr.unit, doc.source_tier, doc.id,
                                   fr.source_file, fr.page_number, fr.raw_excerpt))
    return obs


def persist_conflicts(db: Session, case_id: str, conflicts: list[SourceConflict]) -> list[ExceptionItem]:
    """Idempotent: one OPEN exception per (field, period). Source FactRecords are never modified."""
    existing = {json.loads(e.details_json or "{}").get("conflict_key")
                for e in db.scalars(select(ExceptionItem).where(
                    ExceptionItem.case_id == case_id,
                    ExceptionItem.category == ExceptionCategory.SOURCE_CONFLICT.value,
                    ExceptionItem.status == "OPEN"))}
    created = []
    for c in conflicts:
        if c.key in existing:
            continue
        details = {"conflict_key": c.key, "kind": c.kind, "precedence_suggestion": c.precedence_suggestion,
                   "values": [{"value": o.value, "unit": o.unit, "tier": o.tier, "source_file": o.source_file,
                               "page_number": o.page_number, "raw_excerpt": o.raw_excerpt} for o in c.observations]}
        vals = " vs ".join(f"{o.value} ({o.source_file} p.{o.page_number})" for o in c.observations)
        e = ExceptionItem(case_id=case_id, category=ExceptionCategory.SOURCE_CONFLICT.value,
                          severity=Severity.CRITICAL.value,
                          description=f"SourceConflictException [{c.kind}] {c.field} / {c.period}: {vals}",
                          details_json=json.dumps(details))
        db.add(e); db.flush()
        record_event(db, actor="conflict_detector", event_type="SOURCE_CONFLICT_LOGGED", case_id=case_id,
                     entity_type="exception", entity_id=e.id, payload={"key": c.key})
        created.append(e)
    return created
