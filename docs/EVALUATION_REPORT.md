# DRISHTI — Evaluation Report (AU Bank DCM Reference Case: Tonbo Imaging India Limited)

> **Reporting & Evidence Honesty Rule:** Automated test suites, TypeScript compilation, Vite production build, and live Gemini `LLMAdapter` smoke verification reported below reflect completed local verification runs supplied by the user. Quantitative manual-baseline benchmarks (e.g., manual analyst time-reduction percentages and isolated per-stage wall-clock latency breakdowns) that have not yet been benchmarked manually remain marked **"Not yet measured (to be filled after user's manual run)"**.

---

## 1. Local Verification Run Summary (Completed)

| Check | Command / Scope | Observed Local Result |
| :--- | :--- | :--- |
| **Phase 5 Gate** | `pytest tests/test_phase5_*.py` (`tests/test_phase5_workbench_and_docs.py`) | **4 passed** in `10.65s` (`5` pre-existing `SwigPy*` `DeprecationWarning`s) |
| **Full Automated Suite** | `pytest -q` (Gates 0–5 + Clean Phases 1–5) | **68 passed** in `50.34s` (`5` pre-existing `SwigPy*` `DeprecationWarning`s) |
| **Frontend Typecheck & Build** | `cd frontend && npm run typecheck && npm run build` | `tsc --noEmit`, `tsc -b`, and Vite v6.4.6 production build succeeded (`1600 modules transformed`, `1.44s`; `dist/index.html`, `dist/assets/index-CN9j8Q4T.css` `30.76 kB`, `dist/assets/index-HXpq6JHI.js` `373.91 kB`) |
| **Live Gemini `LLMAdapter` Check** | `llm_provider="gemini"`, default `gemini-3.1-flash-lite` (`GEMINI_MODEL` override supported) | HTTP `200`, `gemini_attempts: 2`, `gemini_ok: 2`, `fallbacks: 0`, `last_err: None` |

---

## 2. Weighted Evaluation Framework (7 Criteria — Total Weight = 100%)

| # | Criterion | Weight | Target | Verification Mechanism in Repo | Measured Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Extraction Accuracy** | **20%** | **>= 95%** | Six-Tier extraction (`tonbo_extractors.py`, `anchor_extractor.py`) across all 12 Tonbo sources: P&L/BS/CF/KPIs, 43 anchor rows (`36,48,013` shares @ `Rs 700.00`), 9 directors & roles, 5 listed peers, legal disclosures, rating | Automated Tonbo extraction assertions passed in `pytest -q` (`68 passed` in `50.34s`); full manual audit score: Not yet measured (to be filled after user's manual run) |
| **2** | **Numerical Accuracy** | **20%** | **100%** | Deterministic unrounded Python engines (`calc_financials.py`, `calc_valuation.py`) + live Excel formulas (`excel_builder.py`) + Agent 09 AST math recomputation (`auditor_chair.py`) with zero LLM arithmetic | Automated unrounded formula & AST math assertions passed in `pytest -q` (`68 passed` in `50.34s`); manual spreadsheet sign-off score: Not yet measured (to be filled after user's manual run) |
| **3** | **Source Traceability** | **15%** | **100%** | Mandatory `Citation` schema (`source_file`, `page_number` or `section_id`, `raw_excerpt`), Agent 09 Check 1 citation gate, and BBox PDF page cropping (`EvidenceInspectorTab.tsx`) | Automated citation-gate & PDF crop assertions passed in `pytest -q` (`68 passed`); manual UI inspection score: Not yet measured (to be filled after user's manual run) |
| **4** | **Policy Compliance** | **15%** | Deterministic Gate + Zero Unreviewed Breaches | `policy_engine.py` evaluating Mainboard (`Sec 8.6(vi)`) vs SME (`Sec 8.6(vii)`), Regulatory (`30%` BR Act, `40%`/`20%` CME, `10%`/`15%` borrower), Internal (`15%`/`10%` vs `1.5%`), Qualitative/Legal, Stop-Loss (`5%` = `Rs 35.00`), `80%` MAT, `IPO Committee -> CFO` routing | Automated Mainboard/SME rule & exposure checks passed in `pytest -q` (`68 passed`); IC sign-off compliance review: Not yet measured (to be filled after user's manual run) |
| **5** | **Output Completeness** | **10%** | **>= 90%** | All 4 deliverable families (`Tonbo_IPO_Working.xlsx` 8 sheets, `Tonbo_IC_Note_Draft.docx`/`.pdf` 11 sections, `Tonbo_Exception_Report.xlsx`/`.pdf`/`.json`, `Tonbo_Audit_Trail.json`/`.csv`) populated strictly from `VERIFIED` claims + `Override`s | Automated 4-family deliverable export & zero-`#REF!` assertions passed in `pytest -q` (`68 passed`); manual visual layout score: Not yet measured (to be filled after user's manual run) |
| **6** | **Productivity** | **10%** | **>= 60% time reduction** | End-to-end automated ingestion -> 10-agent analysis -> 8-sheet Excel & 11-section IC Note drafting compared against manual DCM analyst baseline | Not yet measured (to be filled after user's manual run) |
| **7** | **Usability & Auditability** | **10%** | Human-in-the-Loop Governance & Non-Overwrite | 6-tab React workbench (`ExceptionsOverrideTab.tsx`, `DeliverablesAuditTab.tsx`), explicit `[Verified Fact]` / `[System Calculation]` / `[AI Narrative]` / `[Reviewer Judgement]` labels, RBAC masking, immutable `AuditEvent` trail, zero auto-approval | `tsc --noEmit`, `tsc -b`, Vite v6.4.6 build (`1.44s`), and UI/audit pytest assertions passed; analyst usability trial: Not yet measured (to be filled after user's manual run) |

**Overall Weighted Human/Baseline Score:** Not yet measured (to be filled after user's manual run).

---

## 3. Latency Profile

| Workflow Stage | Scope / Driver | Measured Latency |
| :--- | :--- | :--- |
| Full End-to-End Automated Test Suite (`pytest -q`) | 68 automated unit, API, pipeline & deliverable tests (including full 12-file Tonbo flows) | `50.34s` total (`tests/test_phase5_workbench_and_docs.py`: `10.65s` for 4 tests) |
| Frontend TypeScript + Vite Production Bundle | `npm run typecheck && npm run build` (`1600 modules transformed`) | `1.44s` (Vite build) |
| Isolated Six-Tier Ingestion (Live UI) | 554-page Tonbo RHP (`PyMuPDF` + lazy `pdfplumber`), 43-row Anchor Intimation PDF, Tier 4 OCR scan | Not yet measured (to be filled after user's manual run) |
| Isolated 10-Agent LangGraph Pipeline (Live UI) | Parallel Stage B/C fan-out, NetworkX graph, Bear Challenger, Blind Auditor repair loop | Not yet measured (to be filled after user's manual run) |
| Isolated Deliverable Bundle Export (`POST /deliverables/generate`) | `.xlsx` (8 tabs + live formulas), `.docx` + `.pdf` IC Note, `.xlsx`/`.pdf`/`.json` Exceptions, `.csv`/`.json` Audit Trail | Not yet measured (to be filled after user's manual run) |

---

## 4. Identified Failure Cases & Safeguards Implemented

1. **Scanned OCR Misreads (`2,000` -> `2,0o0` in Tier 4 Policy PDF):** Caught by `ocr.suspicious_numeric_tokens` (`LOW_CONFIDENCE_OCR`), surfaced with excerpt & page reference in Tab 5 / Exception Report, and gated to `MANUAL_REVIEW` until human confirmation override.
2. **Negative-Denominator & Non-Annualised Stub P/E Trap (Q1 FY27):** Dividing Offer Price (`Rs 700.00`) by Q1 FY27 diluted EPS (`Rs (3.20)`) or PAT (`Rs (177.37)M`) produces an invalid negative P/E or misleading annualised multiple. Guarded in `calc_financials.py`, `calc_valuation.py`, `auditor_chair.py` (Check 2 P/E guard), and live `IF(...)` Excel formulas so positive P/E is strictly blocked (`N/A`) and `3M ended June 30, 2026 [Stub]` (`91` days) is excluded from CAGR/YoY.
3. **Tier 6 Reference Output Errors (Never Used as Primary Authority):** Reference workbook/note contained broken `#REF!` cells, erroneously added OFS proceeds to Fresh Issue/Cash, copied peer EPS into RoNW (`RHP p. 141` gives `17.00%` for Data Patterns and `N/A` for the other 4 peers), misstated Board roles (corrected for Sonal Shrivastava, Cecilia D'Souza, and Nominee Directors Amit Dilip Shah / Sai Ram Edara / Mathew Cyriac), understated Q1 loss (`Rs (17.73) Cr` vs exact `Rs (17.74) Cr`), and stated `"No Deviation"` despite material litigation disclosures. Guardrails block sole Tier 6 citations and surface all 4 conflict groups cleanly as `OPEN` / `UNRESOLVED`.
4. **Tier 5 Market Snapshot Staleness & Unverified Rumour Leakage:** Public GMP / subscription indicators older than 24 hours trigger `STALE_SNAPSHOT` with explicit retrieval-timestamp warnings and non-reliance caveats; contextual news/sentiment agents (`agent_06`, `agent_08`) are barred from modifying financial valuation proof.
5. **Unrepairable Claim Failure in Audit Loop:** Claims lacking primary Tier 1–4 citations, failing AST math recomputation, violating provenance tags, or attempting automated investment approval fail Agent 09 Check 1–4 and escalate (`ESCALATED` after 2 retries), remaining excluded from all verified deliverables.

---

## 5. Known Limitations

* **Tier 5 Link-Only Source (`Chittorgarh, Investorg gain, NSE Link.docx`):** When the ingested Tier 5 document contains external portal URLs without embedded numeric GMP/subscription text, DRISHTI preserves `N/A` (with source, retrieval timestamp, and non-reliance caveat) rather than scraping live websites or fabricating `Rs 495`; reviewers can record an audited value or upload a numeric snapshot file.
* **Pending Manual Baseline & UI Walkthrough:** While automated pytest suites (`68 passed`), TypeScript/Vite build, and live Gemini `LLMAdapter` verification passed locally, manual analyst baseline time-reduction measurements and visual inspection of exported `.xlsx`/`.docx`/`.pdf`/`.json`/`.csv` files remain pending manual execution.
* **Single-Node SQLite Prototype Storage & Client-Side RBAC Preview:** SQLite concurrency suits single-analyst demo/evaluation runs; multi-user bank deployment requires migrating `make_engine` to PostgreSQL and enforcing RBAC masking via server-side SSO/JWT roles (see [Technical Note](TECHNICAL_NOTE.md)).
* **No Automated Decisioning or Trade Execution:** By design (`DRISHTI` governance boundary), final investment judgment, deviation waivers, and execution always remain manual human actions.
