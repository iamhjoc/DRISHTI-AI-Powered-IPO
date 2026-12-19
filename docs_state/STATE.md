# DRISHTI — LIVE STATE
_Last updated: Phase 5 Verified Locally (68/68 pytest + Frontend Typecheck/Build + Live Gemini Check) — Pending User Manual Server & Export Walkthrough._

## NEXT MICRO-TASK
**All Phases 0–5 Verified via Automated Suite & Build** — User may now run manual UI server startup (`uvicorn` + Vite), live clean Tonbo inspection, visual inspection of exported `.xlsx`/`.docx`/`.pdf`/`.json`/`.csv` files, and human sign-off walkthrough.

## Phase 5 — Final Workbench Polish, Docs & End-to-End Readiness ✅ VERIFIED LOCALLY
- **Local Verification Results**:
  - `pytest tests/test_phase5_*.py` (`tests/test_phase5_workbench_and_docs.py`): `4 passed in 10.65s` (5 pre-existing `SwigPy*` `DeprecationWarning`s).
  - Frontend (`npm run typecheck && npm run build`): `tsc --noEmit`, `tsc -b`, and Vite v6.4.6 production build succeeded (`1600 modules transformed`, `1.44s`; `dist/index.html`, `dist/assets/index-CN9j8Q4T.css` `30.76 kB`, `dist/assets/index-HXpq6JHI.js` `373.91 kB`).
  - Full test suite (`pytest -q`): `68 passed in 50.34s` (5 pre-existing `SwigPy*` `DeprecationWarning`s).
  - Live Gemini `LLMAdapter` verification (`llm_provider="gemini"`, default `gemini-3.1-flash-lite` with `GEMINI_MODEL` override support): HTTP `200`, `gemini_attempts: 2`, `gemini_ok: 2`, `fallbacks: 0`, `last_err: None`.
- **What was changed**:
  - `backend/app/api/deliverables.py` & `frontend/src/types/drishti.ts`: Added `exception_summary`, `market_snapshot`, and `financial_periods` to `GET /api/cases/{case_id}/workbench` and `WorkbenchSummary`.
  - `frontend/src/App.tsx`: Wired `selectedDocPage` (`initialPage`) and `onInspectDocPage` between Tab 5 (`ExceptionsOverrideTab`) and Tab 3 (`EvidenceInspectorTab`), and passed `workbench` into Tab 3.
  - `frontend/src/components/tabs/ExceptionsOverrideTab.tsx` (Tab 5): Surfaced all 4 Tonbo conflict groups (always visible, badged `UNRESOLVED` until resolved with rationale), Critical vs Non-Critical missing fields, stale snapshot retrieval-timestamp warnings, low-confidence/scanned OCR excerpts with one-click PDF page inspection links, stub/negative-denominator guards, and Policy Breached/Conditional/Manual Review items with mandatory rationale capture & non-destructive overrides.
  - `frontend/src/components/tabs/DeliverablesAuditTab.tsx` (Tab 6): Surfaced explicit `[Verified Fact]`, `[System Calculation]`, `[AI Narrative]`, and `[Reviewer Judgement]` provenance labels, all 4 named deliverable cards (`Tonbo_IPO_Working.xlsx`, `Tonbo_IC_Note_Draft.docx`/`.pdf`, `Tonbo_Exception_Report.xlsx`/`.pdf`, `Tonbo_Audit_Trail.json`/`.csv`), GMP retrieval timestamp + non-reliance caveat, `IPO Committee -> CFO` (with deviations / any two IC members in CFO's absence) routing, and zero-auto-approval boundary.
  - `frontend/src/components/tabs/PolicyMatrixTab.tsx` (Tab 4): Added Mainboard `Sec 8.6(vi)` vs SME `Sec 8.6(vii)` mode badge, Regulatory (BR Act Sec 19(2) / CME / Borrower) & Internal (`Mainboard 15%/10%` vs `SME 1.5%`) limit tables, Qualitative/Legal checks, Stop-Loss `5%` & `80%` MAT escalation, and Approval Routing panel.
  - `frontend/src/components/tabs/EvidenceInspectorTab.tsx` (Tab 3): Added `Anchor Book (43)` view (all 43 anchor rows, Domestic MF `57.72%` / `12 MFs` / `25 schemes`, Life Insurance `7.83%` / `4 insurers` / `9 schemes`, Top 5/10 concentration, and `EXPECTED` 25x allotment `23.80 Cr` / `0.59%`) and `Financial Stub Guard` view (`3M ended June 30, 2026 [Stub]`, `91 days`, `NON-ANNUALISED`, Revenue `360.08M`, PAT `(177.37)M`, EPS `(3.20)`, no positive P/E / no annualisation).
  - `README.md`: Replaced `templates/` / `exporters/` / guessed Docker paths with `usecase 2_IPO Working Note/` and `backend/app/builders/`, aligned dependencies & run commands (`uvicorn`, `vite`, `pytest`, `npm run typecheck`, `npm run build`) to `requirements.txt` & `frontend/package.json`, and updated Tonbo EBITDA margins to verified `26.23%` (FY24), `29.65%` (FY25), `28.85%` (FY26), and `(36.21)%` (3M ended June 30, 2026 [Stub]).
  - `docs/TECHNICAL_NOTE.md` & `docs/EVALUATION_REPORT.md`: Added architecture/RBAC/OCR/math/productionisation Technical Note and Evaluation Report using the exact 7 weighted criteria (`20% / 20% / 15% / 15% / 10% / 10% / 10%` = `100%`), latency table, failure cases, known limitations, and `"Not yet measured (to be filled after user's manual run)"` markers with zero claimed unmeasured pass rates.
  - `tests/test_phase5_workbench_and_docs.py`: Added targeted Phase 5 tests covering Tasks A–E (written, not executed).
- **Fixes applied after local Phase 5 verification**:
  - `frontend/src/components/tabs/EvidenceInspectorTab.tsx`: Closed the `<div className="grid gap-4 lg:grid-cols-12">` wrapper before `)}` to fix TS17008 / TS1381 / TS1005 errors.
  - `frontend/src/components/tabs/DeliverablesAuditTab.tsx`: Kept `"zero automated investment decisions"` contiguous in JSX source alongside the governance notice.
  - `README.md`: Explicitly included `backend/app/builders/` in the deliverable builders description.
- **Known limitations**:
  - Manual analyst productivity time-reduction benchmarking, isolated live UI workflow stage timings, and visual inspection of generated `.xlsx`/`.docx`/`.pdf`/`.json`/`.csv` outputs remain to be completed during the user's manual run.
  - Tier 5 link-only snapshot (`Chittorgarh, Investorg gain, NSE Link.docx`) retains `N/A` for numeric GMP unless numeric snapshot text or human override is provided; retrieval timestamp and non-reliance caveat remain enforced.
- **Exact commands for manual run (if starting servers)**:
  - `uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000`
  - `cd frontend && npm run dev`

## Phase 4 (Rebuilt / Clean Tonbo Alignment) — Deliverables & Audit Export Builders ✅ CODE FIXED (UNVERIFIED LOCALLY)
- **Fixes applied from Phase 4 test failure reports**:
  - `backend/app/builders/ic_note_builder.py`: Updated `PeriodMetrics` attribute lookup from `pm.ronw_avg_nw` to `pm.roe_average_nw` (`calc_financials.py`).
  - `backend/app/builders/audit_export.py`: Replaced non-existent `ExceptionCategory.LOW_CONFIDENCE` / `OCR_SCAN` with `ExceptionCategory.LOW_CONFIDENCE_OCR` (`enums.py`); widened the Conflict Group PDF table column to `0.32` with `6.8pt` monospace-safe cell styling so long group IDs like `GROUP_3_LEGAL_VS_NO_DEVIATION` render unbroken on one line.
  - `backend/app/builders/excel_builder.py`: Aligned `Executive_Dashboard` metadata row label to `"Layout & Formula Reference Template"` and stub annualised flag to `"NO (NON-ANNUALISED STUB)"`.
  - `backend/app/builders/bundle.py`: Added `_resolve_active_issue_mode(bundle)` to read the active `issue_mode` (`MAINBOARD` | `SME`) and `is_tech_led` from the latest `PIPELINE_STARTED` / `AGENT_05_COMPLETED` audit event (or `issue_mode` override) for both clean Tonbo and fallback paths.
  - `tests/test_phase4_deliverables_and_audit.py`: Used `s.get("period")` when scanning `stub_and_negative_calc_flags`, and strengthened SME mode assertions to check `Approval Routing (SME Mode)`, `Section 8.6(vii)`, and `SME IPO Committee`.
  - `backend/app/agents/llm_adapter.py`: Updated `_call_gemini` to default to `"gemini-3.1-flash-lite"` with optional `GEMINI_MODEL` env override when `self.model` is unset, preserving `DRISHTI_LLM_MODE` behavior.
- **What was built**:
  - `backend/app/ingestion/tonbo_extractors.py` & `backend/app/builders/bundle.py`: Added Tier 5 public snapshot extraction (`gmp_inr`, `subscription_snapshot`, `public_snapshot_urls`), `pre_issue_net_worth_mn` wiring, Tier 6 `REFERENCE_EXCEL_TEMPLATE` / `REFERENCE_DOCX_TEMPLATE` metadata under `usecase 2_IPO Working Note/04 Expected Output/` (strictly layout/formula reference only), stale/page-section/board/NAV/shareholding/legal/market snapshot fields on `CaseDeliverableBundle`, and non-destructive approved human Override reconstruction.
  - `backend/app/builders/excel_builder.py`: Updated all 8 sheets (`REQUIRED_SHEETS`) with complete 8-column file metadata & 11-column field extraction records; fixed `#REF!` and OFS-in-fresh-issue errors; enforced unrounded live Excel formulas for full-year CAGR, comparability-guarded YoY growth, dual PAT margins (`14.03%` vs `13.75%`), dual ROE/RoNW (`9.20%` vs `9.75%`), preserved `-17.74` vs `-17.73` & OFS (`852.09`/`809.48` vs `852.18`/`809.57`), RHP Diluted EPS P/E (`78.83x`/`74.89x`) vs Implied P/E (`78.81x`/`74.87x`), guarded negative/stub P/E formula, Peer RoNW (`17.00%` Data Patterns, `N/A` others) & live `AVERAGE`/`MEDIAN`, Tier 5 snapshot table + non-reliance caveat; all 43 anchor rows (`3,648,013` shares / `Rs 255.36 Cr`, `60%` QIB, `COUNTIF`/`SUMIF`/`LARGE` Top 5 & 10, `12 MFs / 25 schemes`, `4 insurers / 9 schemes`) + `25x` `EXPECTED` allotment (`Rs 23.80 Cr`, `340,000` shares, `0.59%`); Mainboard/SME Policy + Regulatory/Internal/Qualitative + Stop-Loss (`5%` = `Rs 35.00/share`) + `80%` MAT + `IPO Committee -> CFO` routing.
  - `backend/app/builders/ic_note_builder.py`: Updated all 11 sections with `[Verified Fact]`, `[System Calculation]`, `[AI Narrative]`, and `[Reviewer Judgement]` labels alongside Gate 4 tags; added corrected Board roles table (Sonal Shrivastava, Cecilia D'Souza, Nominee Directors), Tier 5 GMP/subscription caveat, OFS reconciliation, Peer RoNW table (`17.00%` / `N/A`), complete 43-row Anchor schedule + `25x` `EXPECTED` scenario, Policy Section 8.6(vi)/(vii) + Regulatory/Internal/Qualitative/Stop-Loss/MAT/Approval Routing, and full Human Sign-Off block (`Proposed By: Head of DCM`, `Checked By: TMO / Market Risk`, Committee Deliberation roles, `Final Approval: CFO or any two IC members`).
  - `backend/app/builders/audit_export.py` & `backend/app/builders/__init__.py`: Added `export_exception_report_pdf`, `Conflict_Groups_Policy` & `Missing_OCR_Stale_Stub` Excel tabs, structured Critical/Non-Critical missing fields, stale snapshots, OCR/low-confidence excerpts, stub/negative-denominator flags, Policy `Breached`/`Conditional`/`Manual Review` items, all 4 Tonbo conflict groups kept visible & `OPEN` unless resolved with rationale, and Audit Trail JSON/CSV with `document_id`, `sha256`, `source_file`, `page_or_section`, `original_extracted_value`, `reviewer_adjusted_value`, `rationale`, `user_role`, `timestamp`, `version`, `original_value_immutable`.
  - `backend/app/api/deliverables.py`, `frontend/src/types/drishti.ts`, `frontend/src/components/tabs/DeliverablesAuditTab.tsx`: Added `/deliverables/exceptions.pdf` & `?format=pdf` download/snapshot + minimal `.PDF` link in Exception Report card while preserving the 7-key `generated_files` manifest for Gate 4 compatibility.
  - `tests/test_phase4_deliverables_and_audit.py`: Comprehensive Phase 4 gate suite covering Tasks A–E.
- **Known limitations**:
  - Edit-only mode: `pytest`, `npm run typecheck`, `npm run build`, and live deliverable generation have NOT been executed yet in this session; user verification required.
  - Tier 5 `Chittorgarh, Investorg gain, NSE Link.docx` URL text only triggers numeric GMP display when GMP text/override is supplied; otherwise `N/A` is preserved with Tier 5 source, retrieval timestamp, and non-reliance caveat.
- **Exact commands for USER to run next**:
  - `pytest tests/test_phase4*.py`
  - `cd frontend && npm run typecheck && npm run build`

## Phase 3 (Rebuilt / Clean Tonbo Alignment) — LangGraph 10-Agent Pipeline, Forensic Graph & Blind Auditor ✅ CODE COMPLETE (UNVERIFIED LOCALLY)
- **What was built**:
  - `backend/app/agents/contracts.py`, `backend/app/schemas/claims.py`, `backend/app/api/routes.py`: Added `issue_mode` (`MAINBOARD` | `SME`) and `is_tech_led` routing to `PipelineRunConfig`; added explicit `provenance_label` (`[Verified Fact]`, `[System Calculation]`, `[AI Narrative]`) persistence and API exposure on `ClaimOut`.
  - `backend/app/ingestion/tonbo_extractors.py`, `backend/app/api/engines.py`, `backend/app/engines/policy_engine.py`: Preserved resolved exceptions across pipeline re-runs in `detect_tonbo_reference_anomalies_and_conflicts`, extracted Table 3D `31.44%` public shareholding alongside `21.25%` OFS free float and `Rating Rationale.pdf` bank lenders (`HDFC Bank Limited`, `Axis Bank Limited`, `Export Import Bank of India`), wired `GROUP_3_LEGAL_VS_NO_DEVIATION` conflict field enrichment, and gated `internal_mainboard_aggregate_15pct_nw` to `Manual Review` while Group 1 CME conflict is unresolved.
  - `backend/app/agents/discovery_agents.py`: Wired Agents 01 & 02 to real Tonbo facts (zero synthetic defaults on clean path), including all 43 anchor rows (`36,48,013` shares @ `Rs 700.00` = `Rs 255.36 Cr`, `60%` QIB; Domestic MF `21,05,565` / `57.72%` across `12` MFs / `25` schemes; Life Insurance `2,85,810` / `7.83%` across `4` insurers / `9` schemes; Top 5 & Top 10 concentration %; `25x` expected allotment `Rs 23.80 Cr` / `3.40 lakh` shares / `0.59%` labeled `EXPECTED`), gross vs net OFS, shareholding/free float, corrected Board roles (RHP pp. 300-302), Peer RoNW (RHP p. 141), rating, and legal disclosures.
  - `backend/app/agents/specialist_agents.py`: Wired Agent 03 (dual PAT margin `14.03%` vs `13.75%`, dual ROE/RoNW `9.20%` vs `9.75%`, Q1 FY27 91-day non-annualised stub loss `-17.74 Cr` vs `-17.73 Cr`), Agent 04 (full-year valuation selection, `78.83x`/`74.89x` vs `78.81x`/`74.87x`, `81.62x` peer average P/E with AST-evaluable lineage, and guarded negative/stub P/E claim), and Agent 05 (Mainboard/SME routing, regulatory limits, internal limits, qualitative/legal checks, stop-loss `5%` = `Rs 35.00/share` + `80%` MAT, and `IPO Committee -> CFO` / `two IC members` routing).
  - `backend/app/agents/detective_bear.py`, `backend/app/agents/auditor_chair.py`, `backend/app/graph/pipeline.py`: Wired Agent 07 entity graph to real Tonbo promoters, 9 directors, auditor (`Kalyanasundaram and Associates`), bank lenders, litigants, and selling shareholder/supplier (`CEAQ Singapore`) with grounded RHP citations; wired Bear Challenger to financial/valuation/policy/conflict outputs; strengthened Agent 09 4-check blind auditor (Tier 6 sole-citation block, P/E-scoped negative/stub guard so stub INR Cr PAT conversions like `stub_pat_cr_*` verify cleanly, provenance/scope/OCR/conflict/zero-auto-approval gates); expanded Committee Chair verbatim dissent and Agent 10 `decision_support_only` / `automated_investment_approval=False` manifest.
  - `frontend/src/types/drishti.ts`, `frontend/src/api/client.ts`, `frontend/src/App.tsx`, `frontend/src/components/tabs/CommitteeDebateTab.tsx`, `frontend/src/components/tabs/EvidenceInspectorTab.tsx`: Minimal Phase 3 wiring for Mainboard/SME pipeline mode selector, `provenance_label` badges, unresolved conflict count, and decision-support approval routing notice.
  - `tests/test_phase3_pipeline_agents.py`: Targeted Phase 3 tests covering Tasks A–C.
- **Known limitations**:
  - Edit-only mode: `pytest`, `npm run typecheck`, and `npm run build` have NOT been executed yet in this session; user verification required.
  - Phase 4 builders (`excel_builder.py`, `ic_note_builder.py`, `audit_export.py`) and `DeliverablesAuditTab.tsx` were intentionally left untouched for Phase 4/5.
- **Exact commands for USER to run next**:
  - `pytest tests/test_phase3*.py`
  - `cd frontend && npm run typecheck && npm run build`

## Phase 2 — Deterministic Engines, Expanded Policy & Real Tonbo Extraction ✅ VERIFIED
- [x] `backend/app/engines/calc_financials.py`: Unrounded `CalcResult` lineage with explicit currency/units (`INR Million`, `INR Cr`, `INR`), period labels (`FY24`, `FY25`, `FY26`, `3M ended June 30, 2026 [Stub]`), 91-day/non-annualised stub guards, dual PAT margin (`Revenue from Operations` vs `Total Income`) & ROE/RoNW (`Closing` vs `Average Net Worth`) bases, and preserved Q1 FY27 loss rounding discrepancy (`(17.74) Cr` vs `(17.73) Cr` on `(177.37)M`)
- [x] `backend/app/engines/calc_valuation.py`: Strict negative-EPS/PAT and non-annualised stub P/E guards, gross vs net-of-employee-discount OFS reconciliation (`Rs 852.18 Cr` / `809.57 Cr` vs `Rs 852.09 Cr` / `809.48 Cr`), RHP diluted EPS P/E (`78.83x` / `74.89x`) vs unrounded PAT-per-share (`78.81x` / `74.87x`), and 5-peer summary (`81.62x` average across Paras Defence, Data Patterns, Astra Microwave, Zen Technologies, BEL)
- [x] `backend/app/engines/policy_engine.py`: Mainboard vs SME mode switching (`15%`/`10%`, `>=10%`, `<1%`, `3y`/`2y` tech-led vs `1.5%`, `>=20%`, `<5%`, `2y`), separate Regulatory (`30%` BR Act Sec 19(2), `40%` aggregate CME, `20%` direct CME, `10%`/`15%` borrower on Tier I+II) and Internal limits, Stop-Loss (`5%` = `Rs 35.00/share` on `Rs 700.00`) + `80%` MAT escalation, qualitative/legal checks, `Compliant`/`Breached`/`Conditional`/`Manual Review` labels, and `IPO Committee -> CFO` / `two IC members` approval routing
- [x] `backend/app/ingestion/anchor_extractor.py` & `backend/app/ingestion/tonbo_extractors.py`: Real Tonbo extraction across all 5 Data Dictionary groups, all 43 anchor rows (`3,648,013` shares / `Rs 255.36 Cr`, `12` MFs / `25` schemes `57.72%`, `4` insurers / `9` schemes `7.83%`, Top 5/10 concentration, `25x` expected allotment `Rs 23.80 Cr` / `3.40 lakh` shares / `0.59%` labeled expected), corrected Board roles (RHP pp. 300-302), and all 4 Tonbo conflict groups & reference anomalies surfaced
- [x] `frontend/src/components/tabs/PolicyMatrixTab.tsx`: Scoped update syncing What-If evaluator defaults dynamically from `workbench` with Mainboard/SME mode selector
- [x] `tests/test_phase2_engines_and_tonbo.py`: Full Phase 2 test suite (`56/56` tests passed; `tsc --noEmit` passed)

## Clean Phase 1 — Repository Audit & Clean Ingestion / Deduplication  ✅ VERIFIED
- [x] Reconciled workspace paths (`usecase 2_IPO Working Note/{01_Governance,02_Public_Input_Data,03_Redacted_Internal_Data,04 Expected Output}`, `sample_data/tonbo/`, `backend/app/`, `frontend/src/components/tabs/`, `tests/`, `docs_state/`)
- [x] Added multi-format parsing (`.pdf`, `.docx`, `.xlsx`, `.pptx`, `.json`, `.html`) + garbled-font OCR detection in `backend/app/ingestion/pdf_parser.py`
- [x] Enforced SHA-256 deduplication per case with zero double-counting, audit logging (`DOCUMENT_DUPLICATE_REJECTED`), full file-level metadata (`document_type`, `tier_label`, `is_reference_only`, `non_reliance_caveat`), and field-level provenance (`field_name`, `page_or_section`)
- [x] Created clean Tonbo Six-Tier loader (`backend/app/ingestion/tonbo_sources.py` + `POST /api/cases/{case_id}/load-tonbo-case`) bound strictly to `usecase 2_IPO Working Note/` and decoupled synthetic fallback constants (`DEFAULT_COMPLEMENT`, `DEFAULT_TONBO_PEERS`, `CRISIL A+`, `2850.0`, `2026-09-25`) from clean cases
- [x] Added `tests/test_phase1_clean_ingestion.py` (3/3 passed; full suite 52/52 passed)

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
