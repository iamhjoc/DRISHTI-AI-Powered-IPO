# DRISHTI — ARCHITECTURE (IMMUTABLE after Phase 0)

> Do not redesign. Extend only by adding files/columns that do not break contracts below.

## 1. Directory Layout
```
drishti/
  backend/app/
    main.py                 FastAPI app factory + router wiring
    core/config.py          Settings (paths, staleness window, retry cap)
    core/enums.py           All enums (ClaimStatus, SourceTier, Severity, ...)
    db/models.py            SQLAlchemy 2.0 ORM models (PostgreSQL-compatible types)
    db/session.py           Engine/session factory, init_db()
    schemas/claims.py       Pydantic v2 contracts (citation-enforcing)
    services/audit_log.py   Append-only AuditEvent writer + TRACE_LOG helper
    services/claim_service.py  Claim lifecycle state machine
    api/routes.py           REST routes
    (Phase 1+) ingestion/, engines/, agents/, graph/, builders/
  frontend/                 React + Vite + TS + Tailwind (Phase 5)
  docs_state/               ARCHITECTURE.md, STATE.md, TRACE_LOG.jsonl
  sample_data/              Tonbo fixtures (Phase 1)
  tests/                    pytest gates
  data/uploads, data/exports
```

## 2. Invariants enforced at code level
1. **No Citation, No Claim**: `Citation` pydantic model requires non-empty `source_file`, a `page_number` OR `section_id`, non-empty `raw_excerpt`; `ClaimCreate` requires >=1 citation; DB `claims.citations_json` is NOT NULL and service layer rejects empty.
2. **Zero LLM arithmetic**: numeric claims carry `calc_lineage` (formula, inputs, unrounded_value) produced by Python engines only.
3. **Audit gate**: legal transitions only
   `DRAFT -> PENDING_AUDIT -> VERIFIED | FAILED | ESCALATED`;
   `FAILED -> PENDING_AUDIT` (repair) allowed while `retry_count < 2`, else forced `ESCALATED`.
   `VERIFIED` may only be set via `claim_service.audit_verdict(...)` carrying an `auditor_id`.
4. **Human-in-loop**: source records are never mutated. Overrides create new `Override` rows; regenerated deliverables bump `CaseFile.version`.
5. **Append-only audit log**: `audit_events` has no update/delete API; ORM event listeners raise on UPDATE/DELETE.

## 3. Database Schema (SQLite now, PG-compatible types)
| Table | Columns |
|---|---|
| case_files | id PK str, name, issuer, status, version int default 1, created_at |
| document_artifacts | id PK (doc_id), case_id FK, filename, sha256, source_tier int(1-6), source_owner, confidentiality_level, version_date, ingestion_ts, retrieval_ts, page_count, meta_json |
| fact_records | id PK, case_id FK, doc_id FK, field, value_json, unit, period, source_file, page_number, section_id, raw_excerpt, bbox_json, confidence float, validation_status, criticality |
| claim_records | id PK, case_id FK, owner_agent, statement, claim_type, value_json, unit, period, citations_json NOT NULL, calc_lineage_json, confidence, status, retry_count int, failure_reason, audit_notes, created_at, updated_at |
| exception_items | id PK, case_id FK, category, severity, description, details_json, status (OPEN/RESOLVED), resolution, resolved_by, created_at |
| dissent_entries | id PK, case_id FK, topic, agent_a, view_a, agent_b, view_b, recorded_at |
| overrides | id PK, case_id FK, target_type, target_id, field, old_value, new_value, reviewer, rationale NOT NULL, version, timestamp |
| audit_events | id PK autoinc, case_id, ts, actor, event_type, entity_type, entity_id, payload_json, version |

## 4. Enums
- ClaimStatus: DRAFT, PENDING_AUDIT, VERIFIED, FAILED, ESCALATED
- SourceTier: RHP=1, EXCHANGE_ISSUER_LM=2, ANCHOR=3, INVESTMENT_POLICY=4, PUBLIC_SNAPSHOT=5, PRIOR_NOTE=6
- Severity: CRITICAL, NON_CRITICAL
- ExceptionCategory: MISSING_FIELD, SOURCE_CONFLICT, STALE_SNAPSHOT, LOW_CONFIDENCE_OCR, POLICY_BREACH, AUDIT_ESCALATION
- PolicyResult: PASS, FAIL, CONDITIONAL, MANUAL_REVIEW
- ClaimTag: EXTRACTED, CALCULATED, AI_SYNTHESIS

## 5. API Routes (v1)
- `GET  /health`
- `POST /api/cases` · `GET /api/cases/{id}`
- `POST /api/cases/{id}/claims` (rejects uncited → 422)
- `GET  /api/cases/{id}/claims?status=`
- `POST /api/claims/{id}/submit` (DRAFT→PENDING_AUDIT)
- `POST /api/claims/{id}/verdict` (auditor only)
- `GET  /api/cases/{id}/exceptions` · `GET /api/cases/{id}/audit`
- Phase 1+: `/api/cases/{id}/documents`, `/pipeline/run`, `/policy`, `/overrides`, `/deliverables/*`

## 6. Module Responsibilities (later phases)
- Phase 1 `ingestion/`: pdf_parser, ocr, page_cropper, registry (sha256, staleness), conflict_detector (6-tier), tonbo fixtures
- Phase 2 `engines/`: calc_financials, calc_valuation, policy_engine (pure, lineage-returning)
- Phase 3 `agents/` + `graph/`: 10 agents, Bear, Chair, Auditor, LLM adapter w/ deterministic fallback
- Phase 4 `builders/`: excel_builder, ic_note_builder, audit_export
- Phase 5 `frontend/`: 6-tab workbench
