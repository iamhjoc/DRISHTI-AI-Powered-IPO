# DRISHTI — LIVE STATE
_Last updated: Phase 5 complete (Gate 5 passed, 49/49 tests; frontend tsc + Vite build passed)._

## NEXT MICRO-TASK
**All Phases 0–5 Complete** — Ready for live demo (`uvicorn backend.app.main:app --port 8000` + `cd frontend && npm run dev`) or post-MVP enhancements.

## Phase 0 — Foundations & State Harness  ✅ GATE 0 PASSED (10/10 tests)
- [x] docs_state/ARCHITECTURE.md
- [x] docs_state/STATE.md, TRACE_LOG.jsonl
- [x] backend/app/core/{config,enums}.py
- [x] backend/app/db/{models,session}.py  (7 required tables + overrides + fact_records; audit_events append-only listeners)
- [x] backend/app/schemas/claims.py  (Citation / ClaimCreate / AuditVerdict, citation-enforcing)
- [x] backend/app/services/{audit_log,claim_service}.py  (state machine, max-2 retry → ESCALATED)
- [x] backend/app/api/routes.py, main.py
- [x] tests/test_gate0.py

## Phase 1 — Ingestion, OCR & Source Hierarchy  ✅ GATE 1 PASSED
- [x] 1.1 ingestion/registry.py (sha256, doc_id, tier, staleness)
- [x] 1.2 ingestion/pdf_parser.py (PyMuPDF + pdfplumber)
- [x] 1.3 ingestion/ocr.py (RapidOCR/pytesseract fallback)
- [x] 1.4 ingestion/page_cropper.py (page → PNG)
- [x] 1.5 ingestion/conflict_detector.py (6-tier, SourceConflictException)
- [x] 1.6 sample_data/tonbo fixture generator + seeded RHP-vs-exchange conflict
- [x] 1.7 API: /documents upload, tests/test_gate1.py

## Phase 2 — Deterministic engines  ✅ GATE 2 PASSED (38/38 tests)
- [x] 2.1 engines/calc_financials.py (growth, CAGR, margins, margin bridge, ROE/ROCE, net debt/leverage, working-capital days, OCF conversion; unrounded `CalcResult` + lineage + edge-case flags)
- [x] 2.2 engines/calc_valuation.py (floor/cap market cap, EV, P/E, P/B, EV/EBITDA, narrow & broad peer stats, implied prices, Bull/Base/Bear sensitivity)
- [x] 2.3 engines/policy_engine.py (7 AU Bank mandatory rules + issuer/group/annual CME exposure limits; OCR-sourced thresholds strictly return `MANUAL_REVIEW` unless human-confirmed)
- [x] 2.4 api/engines.py (`/financials/analyze`, `/valuation/analyze`, `/policy`, `/overrides`) + `tests/test_gate2.py`

## Phase 3 — LangGraph 10-agent pipeline + Auditor  ✅ GATE 3 PASSED (43/43 tests)
- [x] 3.1 `db/models.py` (`EntityGraphRecord`) + `agents/llm_adapter.py` (OpenAI/Gemini/Groq/Anthropic + deterministic fallback) + `agents/contracts.py`
- [x] 3.2 `agents/discovery_agents.py` (Agent 01 Discovery & Watchlist, Agent 02 RHP Extractor w/ bbox & missing-field flags)
- [x] 3.3 `agents/specialist_agents.py` (Agent 03 Financial, Agent 04 Valuation, Agent 05 7-Rule Policy w/ OCR `MANUAL_REVIEW` gate) + `agents/external_agents.py` (Agent 06 News, Agent 08 Sentiment, contextual-only)
- [x] 3.4 `agents/detective_bear.py` (Agent 07 `networkx` graph + 5 anomaly rules + Bear Red-Team Challenger)
- [x] 3.5 `agents/auditor_chair.py` (Agent 09 4-check blind auditor + max-2 retry repair/escalation + Committee Chair verbatim dissent + Agent 10 readiness manifest)
- [x] 3.6 `graph/pipeline.py` (LangGraph `StateGraph` w/ Stage B/C parallel fan-out/join & bounded retry edge) + `api/pipeline.py` + `tests/test_gate3.py`

## Phase 4 — Excel / Word / PDF / Audit builders  ✅ GATE 4 PASSED (47/47 tests)
- [x] 4.1 `builders/bundle.py` (verified-only claim & override aggregator preserving `MANUAL_REVIEW`, `ESCALATED`, `MISSING_FIELD`)
- [x] 4.2 `builders/excel_builder.py` (8-tab `openpyxl` IPO Working w/ live Excel formulas, provenance color-coding, and `N/A` handling)
- [x] 4.3 `builders/ic_note_builder.py` (11-section institutional Draft IC Note in `.docx` via `python-docx` + `.pdf` via `reportlab` w/ inline citations, provenance tags, verbatim dissent, and human sign-off block)
- [x] 4.4 `builders/audit_export.py` (categorized Exception Report `.json`/`.xlsx` + Immutable Audit Trail `.csv`/`.json`)
- [x] 4.5 `api/deliverables.py` (`/api/cases/{case_id}/deliverables/*` + `/sign-off` wired into `main.py` w/ `404` handling) + `tests/test_gate4.py`

## Phase 5 — React workbench  ✅ GATE 5 PASSED (49/49 tests)
- [x] 5.1 Additive Phase 5 backend API parity (`GET /api/cases`, enriched `ClaimOut` w/ `calc_lineage`/`scope`/`value`, `GET /api/cases/{id}/workbench`, `POST /api/cases/{id}/exceptions/{exc_id}/resolve`, enriched `/documents` staleness/OCR/synthetic flags, `/facts` bbox, `?bbox=` page crop; fixed dynamic `PARSED_DIR` in `ingest_service.py`)
- [x] 5.2 Lightweight React + Vite + TypeScript + Tailwind v4 + Lucide scaffold (`frontend/package.json`, `vite.config.ts` `/api` proxy, `src/types/drishti.ts`, `src/api/client.ts`)
- [x] 5.3 Institutional 6-tab DCM Workbench UI (`TopBar` w/ RBAC masking toggle & synthetic fixture banner, accessible `TabNav`, `CaseIngestionTab`, `CommitteeDebateTab` w/ 4-stage DAG, verbatim `DissentEntry` log & SVG entity graph, `EvidenceInspectorTab` w/ formula lineage & side-by-side PDF/bbox viewer, `PolicyMatrixTab` w/ 7 rules, OCR `MANUAL_REVIEW` gate & exposure bars, `ExceptionsOverrideTab`, `DeliverablesAuditTab` w/ 4 export families & Final Human Sign-Off)
- [x] 5.4 `tests/test_gate5.py` + `npm run typecheck` + `npm run build` (`49 passed`)

## Phase 1 notes (carry forward)
- Fixture data is **SYNTHETIC** (banner on every page); values are NOT from the real Tonbo RHP. Seeded conflict: price_band_cap RHP 480 vs NSE 486.
- OCR finding: RapidOCR read `2,000` as `2,0o0` at 0.98 mean confidence. `ocr.suspicious_numeric_tokens` + CRITICAL LOW_CONFIDENCE_OCR exception is the safety net. **Phase 2 policy engine MUST return MANUAL_REVIEW for any threshold sourced from OCR text unless human-confirmed/override exists.**
- Field extraction in Phase 1 is a regex baseline (price band, fresh/OFS size, revenue per FY) only; full typed extraction is Agent 02 (Phase 3).
- pdfplumber tables are lazy per page (`extract_tables`), not whole-document, due to 554-page RHP.
- Verified: sha256 registry + dedupe, 6-tier conflict detector (idempotent, never overwrites), staleness (missing ts = stale), page→PNG + bbox crop, upload API, page-image API.

## Resume instructions
`cd drishti && pip install -r requirements.txt && python -m pytest -q` → must be green before continuing.
