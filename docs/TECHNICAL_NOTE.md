# DRISHTI — Technical Note: Architecture, Controls & Productionisation Roadmap

## 1. Architecture & Integration Overview

DRISHTI (`backend/app/` + `frontend/src/`) implements an auditable 4-layer architecture designed strictly as a **decision-support workbench** for AU Bank Debt Capital Markets (DCM). It combines deterministic financial/policy engines with bounded LangGraph multi-agent orchestration and human-in-the-loop governance.

### Layer 1 — Six-Tier Ingestion, SHA-256 Deduplication & Validation (`backend/app/ingestion/`, `services/ingest_service.py`)
* **Six-Tier Precedence Registry (`registry.py`, `core/enums.py`):** Assigns every uploaded artifact to an authoritative source tier (`1. RHP` > `2. Exchange/Issuer/BRLM` > `3. Anchor Intimation` > `4. AU Bank Investment Policy` > `5. Public Market Snapshots` > `6. Prior Notes [Layout Reference Only]`) alongside file-level metadata (`doc_id`, `filename`, `document_type`, `version_date`, `source_owner`, `confidentiality_level`, `sha256`, `ingestion_ts`, `retrieval_ts`, `page_count`).
* **Idempotent SHA-256 Deduplication:** Duplicate bytes within the same case are detected via SHA-256 hash comparison, logged to `audit_events` (`DOCUMENT_DUPLICATE_REJECTED`), and rejected from double-counting facts.
* **Multi-Format Parsing, Table Extraction & OCR Safety Gate (`pdf_parser.py`, `ocr.py`, `page_cropper.py`, `anchor_extractor.py`, `tonbo_extractors.py`):**
  * Native PDF text is parsed with `pymupdf`; dense structured tables (e.g., all 43 anchor allocation rows and MF/Life Insurance breakdowns in `Anchor Intimation Letter.pdf`) are extracted lazily per page via `pdfplumber`. Multi-format files (`.docx`, `.xlsx`, `.pptx`, `.json`, `.html`) are normalized into `PageText` records.
  * Garbled-font or image-only PDF pages trigger `rapidocr-onnxruntime` fallback and suspicious numeric-token detection (e.g., catching `2,0o0` OCR misreads). Every extracted `FactRecord` stores field-level provenance (`field`, `value_json`, `unit`, `period`, `source_file`, `page_number`, `section_id`, `raw_excerpt`, `bbox_json`, `confidence`, `validation_status`, `criticality`).
  * Any Tier 4 policy threshold extracted from scanned/OCR pages is marked `ocr_gated=True` and strictly forced to `MANUAL_REVIEW` unless a human reviewer records an explicit confirmation `Override` with rationale.
* **6-Tier Conflict Detection (`conflict_detector.py`, `tonbo_extractors.py`):** Higher-tier values never silently overwrite conflicting lower-tier values; discrepancies (including all four Tonbo conflict groups) are persisted as `ExceptionItem` records (`OPEN` / `UNRESOLVED`) until resolved by a human reviewer with rationale.

### Layer 2 — Deterministic Math & Policy Engines (`backend/app/engines/`)
LLM components are barred from arithmetic (**Zero LLM Arithmetic**). Every ratio, growth rate, multiple, and policy limit is evaluated in pure Python returning unrounded `CalcResult` objects (`metric`, `formula`, `inputs`, `unit`, `currency`, `period`, `unrounded_value`, `flags`):
* **`calc_financials.py`:** Enforces full-year CAGR/YoY exclusion for stub periods (`3M ended June 30, 2026 [Stub]`, `91` days, `is_annualised=False`), dual PAT margin bases (`14.03%` on Revenue from Operations vs `13.75%` on Total Income), dual ROE/RoNW bases (`9.20%` Closing vs `9.75%` Average Net Worth), and preserved Q1 FY27 loss rounding differences (`Rs (17.73) Cr` vs `Rs (17.74) Cr` on `Rs (177.37)M`).
* **`calc_valuation.py`:** Evaluates Floor/Cap Market Cap (`Rs 3,809.26 Cr` / `Rs 4,009.75 Cr` on `5,72,82,100` shares), EV, RHP Diluted EPS P/E (`74.89x` / `78.83x` on `Rs 8.88`) alongside Implied Market Cap/PAT P/E (`74.87x` / `78.81x`), Gross vs Net OFS (`Rs 852.18 Cr` vs `Rs 852.09 Cr` Cap; never adding OFS proceeds to Issuer Cash or Net Worth), Peer statistics (`81.62x` average across the 5 listed peers; Data Patterns `17.00%` RoNW and `N/A` for the remaining 4 peers), and strict `NEGATIVE_EPS` / `STUB_PERIOD` blocking against computing a positive P/E on Q1 FY27 losses.
* **`policy_engine.py`:** Routes checks by `issue_mode` (`MAINBOARD` Section 8.6(vi) vs `SME` Section 8.6(vii)), separates Regulatory (`30%` BR Act Sec 19(2), `40%` aggregate CME, `20%` direct equity CME on `Rs 19,973 Cr`; `10%`/`15%` borrower on `Rs 21,708.57 Cr` Tier I+II), Internal (`15%`/`10%` Mainboard vs `1.5%` SME), and Qualitative/Legal eligibility checks (`QUAL_2_LEGAL_CASES` -> `Manual Review`), computes Stop-Loss (`5%` = `Rs 35.00/share` on `Rs 700.00`) & `80%` MAT escalation to Investment Committee, maps statuses (`Compliant`, `Breached`, `Conditional`, `Manual Review`), and emits governance routing (`IPO Committee -> CFO`, including CFO approval with deviations or any two IC members in the CFO's absence).

### Layer 3 — LangGraph 10-Agent Pipeline, Forensic Graph & Blind Auditor (`backend/app/agents/`, `backend/app/graph/`)
* **Parallel StateGraph:** Discovery (`agent_01`) and Typed Extractor (`agent_02`) fan out across Financial (`agent_03`), Valuation (`agent_04`), Policy (`agent_05`), Contextual News (`agent_06`), and Sentiment (`agent_08`), joining at NetworkX Forensic Detective (`agent_07`) and Bear Red-Team Challenger (`bear_challenger`).
* **Blind 4-Check Auditor (`auditor_chair.py`):** Verifies every claim independently across (1) primary Tier 1–4 citation & excerpt presence (blocking sole Tier 6 reliance), (2) Python AST math recomputation & stub/negative P/E guard, (3) cross-claim consistency & conflict-gate checks, and (4) provenance label / scope / zero-auto-approval checks. Failed claims enter a bounded 2-retry repair loop before transitioning permanently to `ESCALATED` (excluded from deliverable ground truth).
* **Committee Chair & Readiness Manifest:** Preserves specialist disagreements verbatim (`DissentEntry`) without averaging and enforces `decision_support_only=True`, `automated_investment_approval=False`.

### Layer 4 — Deliverable Builders & 6-Tab Reviewer Workbench (`backend/app/builders/`, `frontend/src/`)
* **`bundle.py`, `excel_builder.py`, `ic_note_builder.py`, `audit_export.py`:** Consume strictly `VERIFIED` claims plus approved `Override` records, keep `MANUAL_REVIEW`/`ESCALATED`/`MISSING_FIELD` markers explicit (never turning missing inputs into `0`), embed live Excel formulas, render provenance labels (`[Verified Fact]`, `[System Calculation]`, `[AI Narrative]`, `[Reviewer Judgement]`), and export `.xlsx`, `.docx`, `.pdf`, `.json`, and `.csv` deliverables.

---

## 2. Security, RBAC & Auditability Controls

1. **RBAC Confidentiality Masking (`TopBar.tsx`, `CaseIngestionTab.tsx`, `EvidenceInspectorTab.tsx`):** Documents classified `RESTRICTED` (such as Tier 4 `Equity_Investments_IPO_Extract.pdf` and `Capital Market Exposure as on Sep 2026.pptx`) have their source owners, excerpts, and PDF page previews masked (`[MASKED BY RBAC]`) when RBAC Masked mode is active, requiring explicit switch to `Unmasked (IC)` view.
2. **Append-Only Audit Spine (`db/models.py`, `services/audit_log.py`):** SQLAlchemy ORM event listeners raise `ValueError` on any attempted `UPDATE` or `DELETE` against `AuditEvent` (`audit_events` table).
3. **Non-Destructive Human Overrides (`Override` & `ExceptionItem`):** Resolving conflicts or overriding values captures mandatory reviewer ID and rationale, records a new versioned `Override` row (`CaseFile.version` increments to `v(n+1)`), preserves original `FactRecord` / `DocumentArtifact` rows unmodified, and logs immutable provenance (`document_id`, `sha256`, `source_file`, `page_or_section`, `original_extracted_value`, `reviewer_adjusted_value`, `rationale`, `user_role`, `timestamp`, `version`) into `Tonbo_Audit_Trail.json` / `.csv`.
4. **No Automated Investment Execution:** No endpoint or UI control triggers order placement, bid submission, or final investment approval without human sign-off (`POST /api/cases/{case_id}/deliverables/sign-off`).

---

## 3. Verified Dependencies & Local Execution

See `requirements.txt` (Python backend: FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0, NetworkX, LangGraph, httpx, PyMuPDF, pdfplumber, RapidOCR, openpyxl, python-docx, ReportLab, pytest) and `frontend/package.json` (React 19, TypeScript 5.7, Vite 6, Tailwind CSS v4, Lucide Icons). Full setup commands are documented in [README.md](../README.md).

---

## 4. Source-Grounded Productionisation Roadmap

1. **Database & Concurrency Migration:** Migrate `make_engine` from local SQLite (`drishti.db`) to PostgreSQL (preserving existing SQLAlchemy 2.0 column types and append-only `AuditEvent` triggers/permissions enforced at the DB role level) + Alembic schema migrations.
2. **Enterprise Identity & True Server-Side RBAC:** Replace the client-side RBAC preview toggle with AU Bank SSO / OAuth2 / OIDC JWT authentication, enforcing `RESTRICTED` tier redaction and sign-off role authorization (`Head of DCM`, `TMO / Market Risk`, `CFO`, `IC Member`) server-side on API routes.
3. **Live Tier 5 Snapshot Feed & Staleness Automation:** Connect Tier 5 ingestion (`Chittorgarh / InvestorGain / NSE`) to scheduled exchange/market connectors so numeric GMP and category-wise subscription multiples carry verified retrieval timestamps and automatic 24-hour staleness alerts.
4. **Treasury CME & Core Banking Integration:** Replace manual Tier 4 `Capital Market Exposure as on Sep 2026.pptx` uploads with authenticated Treasury / Market Risk feed ingestion for live Capital & Reserves (`Rs 19,973 Cr`), Tier I+II Capital Funds (`Rs 21,708.57 Cr`), and stop-loss MAT monitoring.
5. **Observability, CI/CD & Asynchronous Queueing:** Containerize FastAPI + Vite static bundle behind an internal reverse proxy, move multi-hundred-page RHP OCR/parsing jobs to background task workers, and add structured tracing around pipeline runtime and Agent 09 audit rejection rates.
