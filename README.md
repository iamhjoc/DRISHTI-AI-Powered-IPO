# DRISHTI — AI-Powered IPO Note, Investment Working & Policy Compliance Platform (AU Bank DCM)

How to deploy :: https://share.gemini.google/mBQSsnD02Saf

An auditable, human-in-the-loop AI decision-support workbench built for **AU Bank's Debt Capital Markets (DCM)** team, calibrated on the **Tonbo Imaging India Limited — Mainboard IPO** clean reference case and reusable across **Mainboard** and **SME** IPOs.

Combining a **LangGraph 10-agent pipeline**, **deterministic Python financial/valuation/policy engines**, **6-tier source-hierarchy conflict detection**, and an isolated **4-check Blind Auditor**, DRISHTI transforms Red Herring Prospectuses (RHPs), anchor intimations, exchange filings, market snapshots, and scanned Investment Policy documents into versioned **IPO Workings (`Tonbo_IPO_Working.xlsx`)**, **Draft IC Notes (`Tonbo_IC_Note_Draft.docx` / `.pdf`)**, **Exception Reports (`Tonbo_Exception_Report.xlsx` / `.pdf` / `.json`)**, and an **Immutable Audit Trail (`Tonbo_Audit_Trail.json` / `.csv`)**.

> **Decision-Support Boundary:** DRISHTI provides decision support only and **never provides final investment approval or executes an investment**. Every claim requires grounded citation (`no citation, no claim`), all arithmetic runs deterministically in Python on unrounded inputs, original source records are never overwritten, and human reviewers approve every override and sign-off with mandatory rationale.

---

## Key Capabilities

* **Multi-Format Six-Tier Ingestion & SHA-256 Deduplication:** Parses native PDF, DOCX, XLSX, PPTX, JSON, and HTML artifacts (`PyMuPDF` + lazy per-page `pdfplumber`) with `rapidocr-onnxruntime` OCR fallback and suspicious numeric-token detection. Enforces per-case SHA-256 deduplication (`DOCUMENT_DUPLICATE_REJECTED`) with full file-level and field-level provenance metadata.
* **Strict 6-Tier Source Precedence & Conflict Preservation:** Enforces `1. RHP` > `2. Exchange / Issuer / BRLM` > `3. Anchor Filing` > `4. AU Bank Investment Policy` > `5. Approved Public Snapshots` > `6. Prior Notes (Layout Reference Only)`. Discrepancies across sources (including the four Tonbo conflict groups) stay visible and `OPEN` / `UNRESOLVED` unless a reviewer acts with recorded rationale.
* **Deterministic Calculation Engines (Zero LLM Arithmetic):**
  * **Financials (`calc_financials.py`):** Unrounded `CalcResult` lineage with explicit units (`INR Million`, `INR Cr`, `INR`) and period labels (`FY24`, `FY25`, `FY26`, `3M ended June 30, 2026 [Stub]`). Enforces 91-day non-annualised stub guards, dual PAT margin bases (`14.03%` Revenue from Operations vs `13.75%` Total Income), dual ROE/RoNW bases (`9.20%` closing vs `9.75%` average Net Worth), and preserved loss rounding (`Rs (17.73) Cr` vs `Rs (17.74) Cr` on `Rs (177.37)M`).
  * **Valuation & Peers (`calc_valuation.py`):** Implied Market Cap, EV, RHP Diluted EPS P/E (`78.83x` Cap / `74.89x` Floor on EPS `Rs 8.88`) vs Implied P/E (`78.81x` / `74.87x`), gross vs net-of-employee-discount OFS (`Rs 852.18 Cr` vs `Rs 852.09 Cr` Cap; `Rs 809.57 Cr` vs `Rs 809.48 Cr` Floor), Peer Average P/E (`81.62x`), corrected Peer RoNW (Data Patterns `17.00%`; Paras Defence, Astra Microwave, Zen Technologies & BEL `N/A`), and strict negative/stub P/E blocking (`N/A` on Q1 FY27 EPS `Rs (3.20)` / PAT `Rs (177.37)M`).
  * **Anchor Book (`anchor_extractor.py`):** Extracts all `43` anchor rows (`36,48,013` shares @ `Rs 700.00` = `Rs 255,36,09,100` / `Rs 255.36 Cr`, `60%` of QIB), category breakdown (Domestic MF `21,05,565` shares / `57.72%` across `12` MFs / `25` schemes; Life Insurance `2,85,810` shares / `7.83%` across `4` insurers / `9` schemes), Top 5 / Top 10 concentration %, and `25x` oversubscription allotment labeled **`EXPECTED`** (`Rs 23.80 Cr` / `~3.40 lakh` shares / `0.59%` post-issue Bank holding).
* **Mainboard & SME Policy Engine (`policy_engine.py`):** Evaluates Mainboard (`Section 8.6(vi)`) vs SME (`Section 8.6(vii)`), Regulatory limits (`30%` BR Act Sec 19(2), `40%` aggregate CME, `20%` direct equity/capital market CME on `Rs 19,973 Cr` Capital & Reserves; `10%` / `15%` single/group borrower on `Rs 21,708.57 Cr` Tier I+II capital funds), Internal limits (`15%` / `10%` Mainboard vs `1.5%` SME), qualitative/legal checks, stop-loss (`5%` = `Rs 35.00/share` on `Rs 700.00`) + `80%` MAT escalation, statuses (`Compliant`, `Breached`, `Conditional`, `Manual Review`), and `IPO Committee -> CFO` (or two IC members in CFO's absence) approval routing.
* **LangGraph 10-Agent Pipeline, Bear Challenger & Blind Auditor:** Executes Discovery, Extraction, Financial, Valuation, Policy, Contextual News/Sentiment, NetworkX Forensic Detective Graph, Bear Red-Team Challenger, Blind 4-Check Auditor (max-2 retries -> `ESCALATED`), Verbatim Committee Chair Dissent, and Agent 10 Readiness Manifest.
* **6-Tab Institutional DCM Workbench (`frontend/`):** Ingestion & 6-Tier Registry, Committee Debate & Entity Graph, Evidence & Formula/Anchor/Stub Inspector w/ side-by-side PDF/BBox crop viewer, Policy Matrix & What-If Evaluator, Exceptions & Non-Destructive Overrides Queue, and Deliverables & Immutable Audit Trail.

---

## Verified Tonbo Claim & Financial Lineage Example

All claims carry explicit provenance labels (`[Verified Fact]`, `[System Calculation]`, `[AI Narrative]`, `[Reviewer Judgement]`) and source citations. Verified Tonbo EBITDA margins on Revenue from Operations across the full-year and stub periods:

| Period | Duration / Basis | EBITDA Margin | Notes |
| :--- | :--- | :--- | :--- |
| **FY24** | 12M Audited | **26.23%** | Full-year restated consolidated basis |
| **FY25** | 12M Audited | **29.65%** | Full-year restated consolidated basis |
| **FY26** | 12M Audited | **28.85%** | Full-year restated consolidated basis |
| **3M ended June 30, 2026 [Stub]** | **91 days (Non-Annualised)** | **(36.21)%** | Negative PAT `Rs (177.37)M` / EPS `Rs (3.20)` — positive P/E forbidden; excluded from CAGR/YoY |

```json
{
  "owner_agent": "agent_03_financial",
  "provenance_label": "[System Calculation]",
  "claim_type": "CALCULATED",
  "statement": "EBITDA margin in FY24 was 26.23%, FY25 was 29.65%, FY26 was 28.85%, and 3M ended June 30, 2026 [Stub] (91 days, non-annualised) was (36.21)%.",
  "calc_lineage": {
    "formula": "ebitda / revenue * 100",
    "unit": "pct",
    "period": "FY24 -> FY26 / 3M ended June 30, 2026 [Stub]"
  },
  "status": "VERIFIED"
}
```

---

## Tech Stack & Dependencies (Verified Against Repo Files)

* **Backend (`requirements.txt`):** Python 3.11+, `fastapi>=0.110`, `uvicorn>=0.29`, `pydantic>=2.6`, `sqlalchemy>=2.0` (SQLite storage with PostgreSQL-compatible ORM schema & append-only `AuditEvent` listeners), `langgraph>=0.2`, `networkx>=3.2`, `httpx>=0.27` (deterministic mode by default; optional OpenAI / Gemini `gemini-3.1-flash-lite` / Groq / Anthropic adapters for qualitative narrative only)
* **Parsing & OCR (`requirements.txt`):** `pymupdf>=1.24`, `pdfplumber>=0.11`, `rapidocr-onnxruntime>=1.3`
* **Deliverable Builders (`backend/app/builders/`):** `openpyxl>=3.1`, `python-docx>=1.1`, `reportlab>=4.1`
* **Frontend Workbench (`frontend/package.json`):** React `^19.0.0`, TypeScript `^5.7.3`, Vite `^6.1.1`, Tailwind CSS `^4.0.9`, `lucide-react` `^0.475.0`
* **Test Suite (`requirements.txt`):** `pytest>=8`

---

## Actual Repository Structure

```text
├── README.md
├── requirements.txt
├── backend/app/
│   ├── main.py                      # FastAPI app factory & router registration
│   ├── core/                        # Config paths (DATA_DIR, staleness window) & enums
│   ├── db/                          # SQLAlchemy ORM models (8 tables) & session/append-only listeners
│   ├── schemas/                     # Citation-enforcing Pydantic v2 Claim/Case schemas
│   ├── services/                    # Ingestion service, audit log, claim state machine
│   ├── ingestion/                   # Registry (SHA-256), PyMuPDF/pdfplumber/RapidOCR, anchor & Tonbo extractors
│   ├── engines/                     # Deterministic calc_financials, calc_valuation & policy_engine
│   ├── agents/                      # LangGraph agents 01-10, Bear Challenger, Blind Auditor, LLMAdapter
│   ├── graph/                       # StateGraph parallel fan-out/join & bounded 2-retry loop
│   ├── builders/                    # bundle.py, excel_builder.py, ic_note_builder.py, audit_export.py
│   └── api/                         # routes, documents, engines, pipeline, deliverables
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts               # Dev server on 127.0.0.1:5173 proxying /api & /health -> 127.0.0.1:8000
│   └── src/
│       ├── App.tsx                  # 6-tab AU Bank DCM Reviewer Workbench
│       ├── api/client.ts            # Typed API client
│       ├── types/drishti.ts         # TypeScript domain contracts
│       └── components/tabs/         # CaseIngestionTab, CommitteeDebateTab, EvidenceInspectorTab,
│                                    # PolicyMatrixTab, ExceptionsOverrideTab, DeliverablesAuditTab
├── usecase 2_IPO Working Note/      # Read-only authorized Tonbo Six-Tier inputs & reference layouts
│   ├── 01_Governance/               # Problem Statement, Data Document, Read Me
│   ├── 02_Public_Input_Data/        # RHP, Anchor Intimation Letter, NSE, Rating Rationale, Price Band Ads, Links
│   ├── 03_Redacted_Internal_Data/   # AU Bank Equity Investments Policy Extract & Capital Market Exposure PPTX
│   └── 04 Expected Output/          # Tier 6 Reference IC Note (.docx) & Working (.xlsx) — layout reference only
├── sample_data/tonbo/               # Synthetic fixture generator assets (never used on clean Tonbo path)
├── docs/
│   ├── TECHNICAL_NOTE.md            # Architecture, OCR/math/RBAC controls & productionisation roadmap
│   └── EVALUATION_REPORT.md         # 7 weighted evaluation criteria, latency, failure cases & limitations
├── docs_state/                      # ARCHITECTURE.md, MASTER_PROMPT.md, STATE.md, TRACE_LOG.jsonl
└── tests/                           # Gate 0-5 & Phase 1-5 pytest suites
```

---

## Step-by-Step Local Execution Instructions

### 1. Prerequisites
* **Python 3.11+** (recommended 3.12) and `pip`
* **Node.js 20+** and `npm`

### 2. Backend Setup & Run
From the repository root:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```
*(Optional environment variables: `DRISHTI_LLM_MODE=deterministic` [default safe mode]; if calling Gemini for non-numeric narrative synthesis, set `GEMINI_API_KEY` and optionally `GEMINI_MODEL`, defaulting to `gemini-3.1-flash-lite`.)*

### 3. Frontend Setup & Run
In a second terminal from the repository root:
```bash
cd frontend
npm install
npm run dev
```
Open **`http://127.0.0.1:5173/`** in your browser. Vite automatically proxies `/api` and `/health` to `http://127.0.0.1:8000`.

### 4. Clean Tonbo Workflow in the Workbench
1. **Tab 1 (Ingestion & Registry):** Create case `Tonbo Imaging India Limited — Mainboard IPO` and click **Load Clean Tonbo Six-Tier Sources** (or upload Tier 1–6 documents from `usecase 2_IPO Working Note/`), then click **Scan 6-Tier Conflicts**.
2. **Tab 2 (Committee Debate & Entity Graph):** Choose Issue Mode (`MAINBOARD` or `SME`), run the 10-agent pipeline, and inspect claims, forensic entity links, Bear Challenger risks, and verbatim Committee Chair dissents.
3. **Tab 3 (Evidence Inspector):** Inspect cited claims, unrounded formulas, side-by-side PDF page/bbox crops, all **43 Anchor Rows** (`Anchor Book (43)`), and the **Q1 FY27 Non-Annualised Stub Guard** (`Financial Stub Guard`).
4. **Tab 4 (Policy Matrix):** Review the 7 rules, Regulatory limits (BR Act / CME / Borrower), Internal limits (`Mainboard` vs `SME`), Qualitative/Legal checks, Stop-Loss & `80%` MAT trigger, and `IPO Committee -> CFO` routing.
5. **Tab 5 (Exceptions & Overrides):** Review missing fields, stale snapshots, OCR excerpts, stub guards, policy deviations, and the **4 visible conflict groups**; commit resolutions/overrides with mandatory rationale (bumps `CaseFile.version` to `v(n+1)` without overwriting originals).
6. **Tab 6 (Deliverables & Audit Trail):** Generate and download `Tonbo_IPO_Working.xlsx`, `Tonbo_IC_Note_Draft.docx` / `.pdf`, `Tonbo_Exception_Report.xlsx` / `.pdf` / `.json`, and `Tonbo_Audit_Trail.json` / `.csv`, inspect the GMP timestamp + non-reliance caveat, and record human IC Sign-Off.

### 5. Verification & Quality Checks
```bash
pytest tests/test_phase5_*.py
pytest -q
cd frontend && npm run typecheck && npm run build
```

---

## Additional Documentation

* [Technical Note (Architecture, Controls & Productionisation Roadmap)](docs/TECHNICAL_NOTE.md)
* [Evaluation Report (Weighted Criteria, Latency, Failure Cases & Limitations)](docs/EVALUATION_REPORT.md)
* [Architecture Invariants](docs_state/ARCHITECTURE.md) · [Live State](docs_state/STATE.md)
