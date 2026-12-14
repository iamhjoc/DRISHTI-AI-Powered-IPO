"""Append-only audit writer (DB) + TRACE_LOG.jsonl helper (build-state log)."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy.orm import Session
from ..db.models import AuditEvent
from ..core import config


def record_event(db: Session, *, actor: str, event_type: str, case_id: str | None = None,
                 entity_type: str | None = None, entity_id: str | None = None,
                 payload: dict | None = None, version: int = 1) -> AuditEvent:
    ev = AuditEvent(case_id=case_id, actor=actor, event_type=event_type, entity_type=entity_type,
                    entity_id=entity_id, payload_json=json.dumps(payload or {}, default=str), version=version)
    db.add(ev)
    db.flush()
    return ev


def append_trace(phase: int, action: str, files_touched: list[str], verification_status: str,
                 next_step: str, path: Path | None = None) -> None:
    path = path or config.TRACE_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"timestamp": datetime.now(timezone.utc).isoformat(), "phase": phase, "action": action,
           "files_touched": files_touched, "verification_status": verification_status, "next_step": next_step}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
