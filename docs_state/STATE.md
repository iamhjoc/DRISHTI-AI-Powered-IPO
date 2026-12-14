# DRISHTI — LIVE STATE
_Last updated: Phase 0 complete._

## NEXT MICRO-TASK
**Phase 1 / 1.1** — create `backend/app/ingestion/registry.py` (sha256, tier assignment, staleness validator) and its tests.

## Phase 0 — Foundations & State Harness  ✅ GATE 0 PASSED (10/10 tests)
- [x] docs_state/ARCHITECTURE.md
- [x] docs_state/STATE.md, TRACE_LOG.jsonl
- [x] backend/app/core/{config,enums}.py
- [x] backend/app/db/{models,session}.py  (7 required tables + overrides + fact_records; audit_events append-only listeners)
- [x] backend/app/schemas/claims.py  (Citation / ClaimCreate / AuditVerdict, citation-enforcing)
- [x] backend/app/services/{audit_log,claim_service}.py  (state machine, max-2 retry → ESCALATED)
- [x] backend/app/api/routes.py, main.py
- [x] tests/test_gate0.py

## Phase 1 — Ingestion, OCR & Source Hierarchy
- [ ] 1.1 ingestion/registry.py (sha256, doc_id, tier, staleness)
- [ ] 1.2 ingestion/pdf_parser.py (PyMuPDF + pdfplumber)
- [ ] 1.3 ingestion/ocr.py (RapidOCR/pytesseract fallback)
- [ ] 1.4 ingestion/page_cropper.py (page → PNG)
- [ ] 1.5 ingestion/conflict_detector.py (6-tier, SourceConflictException)
- [ ] 1.6 sample_data/tonbo fixture generator + seeded RHP-vs-exchange conflict
- [ ] 1.7 API: /documents upload, tests/test_gate1.py

## Phase 2 — Deterministic engines   [ ]
## Phase 3 — LangGraph 10-agent pipeline + Auditor   [ ]
## Phase 4 — Excel / Word / PDF / Audit builders   [ ]
## Phase 5 — React workbench   [ ]

## Resume instructions
`cd drishti && pip install -r requirements.txt && python -m pytest -q` → must be green before continuing.
