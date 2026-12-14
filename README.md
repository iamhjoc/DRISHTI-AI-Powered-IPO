# DRISHTI-AI-Powered-IPO
# AI-Powered IPO Note, Investment Working & Policy Compliance Platform (AU Bank DCM)

An auditable, human-in-the-loop AI decision-support system built for **AU Bank's Debt Capital Markets (DCM)** team (modeled on the **Tonbo Imaging India Limited** reference case). 

Combining **Drishti's** 5-layer multi-agent pipeline with strict deterministic financial math, source-hierarchy conflict resolution, and an independent **Auditor Gate**, the platform transforms raw 500+ page Red Herring Prospectuses (RHPs), anchor intimations, market snapshots, and scanned Investment Policy extracts into cited **IPO Workings (Excel)**, **Draft IC Notes (Word/PDF)**, **Exception Reports**, and an **Immutable Audit Trail**.

> **Governance Invariant:** Every statement is a typed claim backed by a page-level citation (`no citation, no claim`). Arithmetic never touches an LLM, and humans review and approve every final output—the system informs investment decisions and never executes them.

---

## Key Capabilities

* **Multi-Format Ingestion & OCR:** Catalogs RHP PDFs, anchor intimation letters, timestamped NSE/BSE market snapshots, rating rationales, scanned price-band advertisements, and scanned Investment Policy extracts with SHA-256 checksums, metadata, and OCR table/excerpt cropping.
* **6-Tier Source Hierarchy & Conflict Detection:** Enforces strict precedence (`1. RHP` $\rightarrow$ `2. Official Exchange/Issuer/Lead-Manager Filings` $\rightarrow$ `3. Anchor Filing` $\rightarrow$ `4. Investment Policy` $\rightarrow$ `5. Approved Public Snapshots` $\rightarrow$ `6. Previous Notes`). Material discrepancies are never silently resolved—they are flagged as exceptions for reviewer resolution.
* **Deterministic Calculation & Policy Compliance Engine:** Computes financial ratios, valuation multiples ($P/E$, $P/B$, $EV/EBITDA$ at floor and cap), and anchor concentration on unrounded inputs in plain Python, while evaluating configurable Investment Policy rules—including AU Bank's **7 mandatory checks** and exposure headroom.
* **Detective Cross-Checking & Independent Auditor Gate:** Links entities (promoters, directors, related parties, lenders, litigants) to flag anomalies, and runs an isolated **Auditor Agent** that verifies source-page citations, recomputes math, and checks cross-claim consistency with a 2-retry repair loop before publication.
* **Reviewer Workbench & Versioned Audit Trail:** Lets DCM analysts inspect side-by-side source page crops, override values with mandatory rationale (without mutating raw extracted data), and regenerate versioned outputs.

---

## System Architecture

The platform separates the **Hackathon MVP** core workflow from **Full-Scale** multi-agent extensions:

1. **Inputs & Ingestion (`Parser & OCR` + `Source Hierarchy Resolver`):** Parses native tables/text (Docling / PyMuPDF) and scanned documents (Tesseract), stamping every extracted record with `doc_id`, `page/section`, `unit`, `period`, `confidence`, and `retrieval_timestamp`.
2. **Parallel Analysis & Detective Join:**
   * *Internal Chain:* **SEBI/RHP Research** $\rightarrow$ **Financial Analyst** (deterministic ratios) $\rightarrow$ **Valuation Analyst** & **Risk/Policy Engine**.
   * *External Signals (Full Scale):* **News Agent** (source-graded digest) & **Sentiment Agent** (market vs. retail split, bot filter, 90-day baseline).
   * *Join Point:* **Detective Agent** resolves entities across filings, registries, and exposure summaries to surface connection paths and clearly labeled hypotheses.
3. **Auditor Gate & Repair Loop:** **Auditor Agent** verifies citations, reruns formulas independently, and checks scope. Claims transition from `pending_audit` $\rightarrow$ `verified`, `failed` (up to 2 repair retries), or `escalated` to the Exception Register.
4. **Outputs & DCM Reviewer UI:** **Report & Working Builder** populates standardized templates exclusively from `verified` claims, clearly distinguishing extracted facts, calculated metrics, and AI narrative.

---

## AU Bank Investment Policy Checks (7 Mandatory Rules)

The compliance engine evaluates each rule deterministically with exact policy clause references and outputs `pass`, `fail`, `conditional`, or `manual_review`:

| # | Policy Check | Threshold / Requirement | Automated Action on Breach / Uncertainty |
| :--- | :--- | :--- | :--- |
| **1** | **Credit Rating** | Minimum `BBB-` (Stable) | Flag breach / route to manual review if unrated |
| **2** | **Post-Issue Market Cap** | $\ge ₹2,000\text{ Crore}$ (at floor/cap) | Flag size breach if below threshold |
| **3** | **Track Record of Profitability** | Profitable in each of the preceding 3 financial years | Flag earnings breach; verify restated financials |
| **4** | **Post-Issue Free Float** | $\ge 10\%$ of post-issue paid-up capital | Flag liquidity/float breach |
| **5** | **Bank Equity Holding Limit** | $< 1\%$ of investee company's post-issue capital | Block/cap bid size & flag statutory limit |
| **6** | **Industry / Group Concentration** | $\le ₹50\text{ Crore}$ allotment concentration | Check against 30-Sep-2026 exposure & flag headroom |
| **7** | **Stop-Loss Threshold** | $5\%$ stop-loss trigger from acquisition price | Embed trigger in IC Note & risk monitoring terms |

*(Additional issuer, instrument, and annual capital market exposure limits are evaluated alongside utilization and remaining headroom.)*

---

## Core Data Contracts

### Typed Claim Schema (`claims` table)
Every agent writes structured, cited claims—never free-text handoffs:

```json
{
  "claim_id": "fin-0042",
  "case_id": "ipo-tonbo-2026",
  "agent": "financial",
  "statement": "EBITDA margin moved from 18.2% (FY24) to 14.6% (FY25)",
  "type": "calculation",
  "inputs": [
    { "fact_id": "sebi-0311", "source_file": "Tonbo_RHP.pdf", "page": 187 },
    { "fact_id": "sebi-0312", "source_file": "Tonbo_RHP.pdf", "page": 187 }
  ],
  "formula": "ebitda / revenue_from_operations",
  "unit": "percentage",
  "period": "FY24-FY25",
  "confidence": 0.97,
  "status": "pending_audit"
}
```

---

## Tech Stack

* **Backend & Orchestration:** Python 3.12, FastAPI, LangGraph (state machine & schema validation)
* **Document Parsing & OCR:** Docling, PyMuPDF (`fitz`), Tesseract OCR
* **Data & Audit Spine:** PostgreSQL + `pgvector` (case file, typed claims, append-only audit log), Neo4j / Recursive SQL (entity & exposure graph), Redis Streams (task queue)
* **Output Generation:** `openpyxl` (IPO Working Excel), `python-docx` / WeasyPrint (Draft IC Note Word/PDF)
* **Frontend Workbench:** React + TypeScript (side-by-side PDF/OCR crop viewer, exception resolver, version diff, RBAC masking)
* **Observability:** OpenTelemetry / Langfuse (prompt, tool-call, and latency tracing)

---

## Repository Structure

```text
├── backend/
│   ├── app/
│   │   ├── agents/          # Discovery, SEBI Research, Financial, Valuation, Risk, Detective, Auditor, Report
│   │   ├── engines/         # Deterministic math engine, 7-rule policy engine, source hierarchy resolver
│   │   ├── ingestion/       # Checksum registry, PyMuPDF/Docling parser, Tesseract OCR & table cropper
│   │   ├── schemas/         # Pydantic contracts for Facts, Claims, Exceptions, Compliance & Audit Events
│   │   └── exporters/       # Excel IPO Working & Word/PDF IC Note template builders
│   └── tests/               # Golden-set accuracy tests & seeded Auditor error-catch tests
├── frontend/
│   └── src/                 # DCM Reviewer Workbench (Citation viewer, Exception queue, Audit log)
├── templates/               # Standardized Mainboard/SME IPO Working (.xlsx) & IC Note (.docx) templates
└── docker-compose.yml       # FastAPI, PostgreSQL, Redis, and Frontend services
```

---

## Quick Start

### 1. Prerequisites
* Python 3.12+, Node.js 20+, Docker & Docker Compose
* Tesseract OCR (`tesseract-ocr`) installed on host or via container
* API key for your configured LLM provider (used strictly for extraction, classification, and narrative—never for arithmetic)

### 2. Run with Docker Compose
```bash
git clone https://github.com/<your-org>/au-dcm-ipo-copilot.git
cd au-dcm-ipo-copilot
cp .env.example .env
docker-compose up --build
```

### 3. Run the Reference Pipeline (Tonbo Imaging India Limited)
1. Open the Reviewer Workbench at `http://localhost:3000`.
2. Upload the **RHP PDF**, **Anchor Intimation Letter**, **NSE Snapshots**, **Redacted Investment Policy Extract**, and **Capital Market Exposure Summary**.
3. Trigger the pipeline to inspect extracted citations, exception flags, and the 7 policy compliance checks.
4. Review/override any flagged items with a rationale, approve the case, and export the **IPO Working (`.xlsx`)**, **IC Note (`.docx`/`.pdf`)**, **Exception Report**, and **Audit Log**.

---

## Acceptance & Evaluation Targets

* **Extraction Accuracy:** $\ge 95\%$ accuracy across mandatory issuer, issue, financial, valuation, and anchor fields.
* **Numerical Accuracy:** $100\%$ formula-driven deterministic accuracy on unrounded inputs.
* **Source Traceability:** $100\%$ of material facts linked to source document and page/section.
* **Drafting Productivity:** $\ge 60\%$ reduction in first-draft IPO Working and IC Note preparation time.