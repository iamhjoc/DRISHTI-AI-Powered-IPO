# MASTER SYSTEM & BUILD PROMPT: PROJECT DRISHTI
**Role:** Principal Full-Stack AI Engineer & Financial Systems Architect  
**Project:** DRISHTI — AI-Powered IPO Note, Investment Working & Policy Compliance Platform (AU Bank Debt Capital Markets)  
**Reference Case:** Tonbo Imaging India Limited (554-page RHP + Anchor, Market & Redacted Policy Artifacts)  
**Mode:** High-Craft Hackathon MVP (Lightweight local execution, zero mock/fake logic, 100% deterministic math, full auditability)

---

## 0. CRITICAL MULTI-LLM CONTINUITY & TOKEN-LIMIT HANDOFF PROTOCOL
Because this system will be built across multiple LLM sessions that may hit token or context limits, **you MUST adhere to this state-tracking protocol before, during, and after every step**:

1. **Mandatory State Files in Project Root (`/docs_state/`):**
   - `docs_state/ARCHITECTURE.md`: Immutable blueprint of directory layout, database schemas, API contracts, and agent interfaces. **Never redesign this once Phase 0 is complete.**
   - `docs_state/STATE.md`: Live checklist of Phases `0` through `6`, listing every file created, its completion status (`[ ]`, `[~]`, `[x]`), current test status, and the **exact next micro-task** to execute.
   - `docs_state/TRACE_LOG.jsonl`: Append-only execution log recording every architectural decision, schema definition, bug fix, and verification result (`{"timestamp", "phase", "action", "files_touched", "verification_status", "next_step"}`).
2. **Session Boot Rule (If Resuming):** If `docs_state/STATE.md` already exists in the workspace, **DO NOT** regenerate or redesign completed files. Read `ARCHITECTURE.md`, `STATE.md`, and the tail of `TRACE_LOG.jsonl`, verify existing tests pass, and resume strictly from the first `[ ]` or `[~]` item.
3. **Chunked Execution Rule:** Complete one atomic phase or sub-module per turn, update `STATE.md` and `TRACE_LOG.jsonl` immediately after writing code, and stop cleanly at a phase boundary if approaching output limits.

---

## 1. CORE SYSTEM INVARIANTS (NON-NEGOTIABLE)
Every line of code and agent prompt must enforce these four invariants:
1. **Evidence Before Assertion ("No Citation, No Claim"):** Every extracted fact or claim must store `source_file`, `page_number` (or section/table ID), `raw_excerpt`, `unit`, `period`, `confidence_score`, and `validation_status`. Uncited claims are rejected at the database schema/validator level.
2. **Zero LLM Arithmetic:** LLMs **never** perform math. Financial ratios, valuation multiples, growth rates, working-capital days, and policy thresholds must be computed exclusively by pure, unit-tested Python functions operating on **unrounded** values (rounding only at display/export time), explicitly flagging division by zero, negative denominators, and non-comparable periods.
3. **Independent Auditor Release Gate:** No claim reaches the final report or Excel working without passing the **Independent Auditor Agent**, which runs in isolation (blind to the producing agent's reasoning), verifies page citations, recomputes formulas via an independent code path, checks cross-claim consistency, and enforces scope discipline (separating verified facts from hypotheses). Failed claims return to their owning agent for **at most 2 repair retries** before routing to the Human Exception Register.
4. **Human-in-the-Loop Governance:** The system is strictly decision-support and makes **zero** investment decisions. Reviewers can inspect side-by-side source excerpts, override values with a mandatory rationale, log dissent, and regenerate `v(n+1)` deliverables without ever mutating original ingested source records.

---

## 2. TARGET TECH STACK (LIGHTWEIGHT, HIGH-RELIABILITY MVP)
Optimize for clean local execution without heavy cluster dependencies:
- **Backend & Orchestration:** Python 3.12, FastAPI, Pydantic v2, LangGraph (state-machine DAG with parallel fan-out, join, and bounded retry edges).
- **Database & Graph:** SQLite (via SQLAlchemy 2.0 + Alembic-style schema init; written with clean PostgreSQL-compatible SQL types) for the Case File, Typed Claim Store, Exception Register, and Append-Only Audit Log; `networkx` (persisted as JSON in SQLite) for the Entity & Related-Party Knowledge Graph.
- **Document Parsing & OCR:** `PyMuPDF` (`fitz`) + `pdfplumber` for layout-aware text/table extraction and page-image rendering (PNG crops for UI verification); `pytesseract` / ` RapidOCR` (with graceful fallback) for scanned PDFs (13-page Investment Policy extract and Financial Express / Jansatta price-band ads).
- **Deliverable Generation:** `openpyxl` (live Excel formulas + formatting for IPO Working) and `python-docx` + WeasyPrint/ReportLab (for Draft IC Note `.docx` and `.pdf`).
- **Frontend Workbench:** React (Vite + TypeScript + Tailwind CSS + Lucide icons) with a clean institutional banking aesthetic (AU Bank DCM Workbench).

---

## 3. END-TO-END 5-LAYER ARCHITECTURE & AGENT TOPOLOGY

### Layer 1: Inputs, Ingestion & Source Hierarchy Resolver
- **Supported Inputs:**
  1. Red Herring Prospectus (RHP PDF, e.g., Tonbo Imaging 554p)
  2. Exchange / Issuer / Lead-Manager filings (NSE Issue Info, Post-Anchor Parameters, Rating Rationale)
  3. Anchor Intimation Letter
  4. Internal Investment Policy Extract (13p scanned PDF) & Capital Market Exposure Snapshot (as on 30-Sep-2026)
  5. Approved Public Data Snapshots (timestamped JSON/HTML/PDF from NSE, Chittorgarh, InvestorGain, scanned price-band ads)
  6. Reusable Excel/Word output templates & prior notes (format reference only)
- **Ingestion Registry:** Computes SHA-256 checksum, assigns `doc_id`, records `version_date`, `source_owner`, `confidentiality_level` (with RBAC masking toggle), `ingestion_timestamp`, and `retrieval_timestamp` (enforcing staleness window checks on market data).
- **Strict 6-Tier Source Precedence:**
  `1. RHP` > `2. Exchange / Issuer / LM Filings` > `3. Anchor Filing` > `4. Investment Policy` > `5. Approved Public Snapshots` > `6. Prior Notes (format only)`
  - *Conflict Rule:* When two sources report conflicting figures for the same field/period, **never silently pick one**. Log a `SourceConflictException` in the Exception Register with both values and citations for human resolution.

### Layer 2: Multi-Agent Analysis Pipeline (LangGraph DAG)
Implement all **10 specialized pipeline agents** unified with the **7 IC Committee Analyst Lenses**:
- **Stage A — Discovery & Fact Extraction:**
  - `Agent 01 (IPO Discovery & Issue Watchlist)`: Parses issue metadata, lot sizes, price band (floor/cap), fresh issue vs. OFS split, and ranks watchlist priority.
  - `Agent 02 (SEBI / RHP Research Extractor)`: Extracts typed `FactRecords` (issuer profile, restated financials across FY22–FY25/stub periods, business/customer concentration, order book, objects of issue, promoters, litigation, related-party transactions, anchor allocations) with exact `page`, `section`, `unit`, `period`, `confidence`, and page-crop bounding boxes. Flags missing mandatory fields as `CRITICAL` or `NON_CRITICAL`.
- **Stage B — Parallel Internal Analysis (Deterministic Engine + Specialist Lenses):**
  - `Agent 03 (Financial Analyst)`: Calls deterministic engine for revenue growth, EBITDA/PAT margins, margin bridges, ROE/ROCE, working-capital days, net debt/leverage, and operating cash-flow conversion; flags non-comparable periods or profit-vs-cash divergence.
  - `Agent 04 (Valuation Analyst)`: Computes implied market cap, P/E, P/B, and EV/EBITDA at floor and cap prices across narrow and broad peer sets, plus Bull/Base/Bear sensitivity ranges.
  - `Agent 05 (Risk & Governance Policy Engine)`: Evaluates all **7 Mandatory AU Bank Policy Checks** with exact clause citations, plus issuer/annual/group exposure limits (calculating utilization and headroom):
    1. Credit Rating $\ge$ `BBB-` (Stable)
    2. Post-issue Market Cap $\ge$ `₹2,000 Cr`
    3. Profitability in each of the preceding `3 financial years`
    4. Post-issue Free Float $\ge$ `10%`
    5. Bank equity holding post-issue `< 1%`
    6. Industry / group allotment concentration $\le$ `₹50 Cr`
    7. Stop-loss trigger at `5%` below acquisition price
    - Returns `PASS`, `FAIL`, `CONDITIONAL`, or `MANUAL_REVIEW` (blocking automated pass if policy text/inputs are uncertain).
- **Stage C — Parallel External Signals (Contextual Only, Never Valuation Proof):**
  - `Agent 06 (News & Regulatory Digest Agent)`: Deduplicates news/exchange notices, grades source credibility (Regulator/Exchange > Financial Press > Aggregators), flags unnamed sources/paid placements.
  - `Agent 08 (Market & Consumer Sentiment Agent)`: Separates institutional/GMP market chatter from consumer/product sentiment, filters burst/duplicate noise, scores against a 90-day baseline with volume & confidence.
- **Stage D — Join, Cross-Examination & Red-Team Challenge:**
  - `Agent 07 (Detective & Forensic Relationship Agent)`: Builds an entity-resolution graph (companies, promoters, directors/DINs, auditors, lenders, top customers/suppliers, litigants) and runs deterministic anomaly rules (shared directors/addresses with suppliers/customers, RPT growth > revenue growth, IPO proceeds flowing to promoter-linked lenders, pre-IPO auditor/KMP exits, pre-IPO shareholder clusters). Distinguishes `CITED_FACT` paths from `LABELED_HYPOTHESIS`.
  - `Bear Agent (Red-Team Challenger)`: Reviews all upstream claims, re-ranks RHP risk factors by direct cash-flow impact, challenges bullish assumptions lacking page citations, and models downside cash/multiple shocks.

### Layer 3: Independent Audit Gate & Bounded Repair Loop
- `Agent 09 (Independent Auditor & Committee Chair Reconciler)`:
  - Executes 4 automated checks on every `pending_audit` claim: (1) Citation verification against parsed source text/page, (2) Independent deterministic math recomputation, (3) Cross-claim contradiction scan, (4) Scope/certainty check.
  - Transitions claims to `VERIFIED`, `FAILED` (returns to owner with failure reason; **max 2 retries**), or `ESCALATED` (routes to Human Exception Register).
  - Never averages conflicting specialist views—records genuine analytical disagreements verbatim in the **Committee Dissent Log**.

### Layer 4: Deliverable Generation & DCM Reviewer Workbench
- `Agent 10 (Report & Working Builder)`: Consumes **strictly `VERIFIED` claims** (plus human-approved overrides) to generate 4 downloadable, version-stamped deliverables:
  1. **IPO Working (`.xlsx`):** Multi-tab workbook (`Executive_Dashboard`, `Extracted_Data`, `Financial_Analysis`, `Valuation_Peers`, `Anchor_Allocation`, `Policy_Compliance_Limits`, `Sources_Lineage`, `Exceptions_Audit`) with **live Excel formulas**, color-coded provenance (Extracted vs. Calculated vs. Override), and `N/A` handling.
  2. **Draft IC Note (`.docx` & `.pdf`):** Institutional memo covering Executive Summary, Company & Industry Profile, Offer Structure & Objects, Restated Financial Analysis, Strengths, Cash-Ranked Risks, Valuation & Peer Multiples, Anchor Assessment, Policy Compliance Status, Bear Case & Dissent Log, and Human Sign-Off Block—with inline `` citations and explicit tags (`[EXTRACTED]`, `[CALCULATED]`, `[AI-SYNTHESIS]`).
  3. **Exception Report (`.json` / `.xlsx` / UI):** Categorized list of missing fields, source conflicts, stale market snapshots, low-confidence OCR cells, and policy breaches.
  4. **Immutable Audit Trail (`.csv` / `.json`):** Complete chronological log of prompts, tool calls, schema validations, agent verdicts, and human edits (`field`, `source`, `page`, `old_value`, `new_value`, `reviewer`, `rationale`, `timestamp`, `version`).

---

## 4. GATED IMPLEMENTATION PLAN (BUILD IN THIS EXACT ORDER)

- **Phase 0: Foundations & State Harness**
  - Create `/docs_state/ARCHITECTURE.md`, `/docs_state/STATE.md`, `/docs_state/TRACE_LOG.jsonl`.
  - Set up FastAPI app, SQLite models (`CaseFile`, `DocumentArtifact`, `FactRecord`, `ClaimRecord`, `ExceptionItem`, `DissentEntry`, `AuditEvent`), Pydantic schemas, and append-only logger.
  - *Gate 0:* Unit test passes where an uncited claim is rejected by schema validation and a cited dummy claim traverses `pending_audit` -> `verified`.
- **Phase 1: Ingestion, OCR & Source Hierarchy Engine**
  - Build PDF parser (`PyMuPDF` + `pdfplumber`), scanned-page OCR pipeline, page-to-PNG cropper (for side-by-side UI evidence inspection), checksum registry, staleness validator, and 6-tier conflict detector.
  - Include a realistic, rich **Tonbo Imaging India Limited sample dataset & fixture generator** (so the full pipeline runs end-to-end immediately even before uploading the 554-page PDF, while also supporting real PDF uploads).
  - *Gate 1:* Ingests Tonbo fixtures + uploaded PDFs, flags a seeded source conflict between RHP and exchange snapshot without overwriting either.
- **Phase 2: Deterministic Financial, Valuation & 7-Rule Policy Engine**
  - Build pure Python calculation modules (`calc_financials.py`, `calc_valuation.py`, `policy_engine.py`) with lineage metadata (`formula`, `inputs`, `unit`, `period`, `unrounded_value`).
  - *Gate 2:* 100% pass rate on pytest suite covering edge cases (zero denominator, negative PAT, non-comparable stub periods, and all 7 AU Bank policy checks + exposure headroom).
- **Phase 3: LangGraph 10-Agent Pipeline, Detective Graph & Independent Auditor Gate**
  - Implement all 10 agents + Bear Red-Team challenge + Committee Chair dissent recorder + Independent Auditor 4-check gate with max-2-retry loop. Support OpenAI / Gemini / Groq / Anthropic via unified adapter + deterministic local fallback mode for zero-API-key demo reliability.
  - *Gate 3:* End-to-end pipeline run on Tonbo Imaging produces verified claims, catches a seeded arithmetic/citation error in the Auditor gate, repairs/escalates it, and logs dissent.
- **Phase 4: Excel Working, Word/PDF IC Note & Audit Export Builders**
  - Build `excel_builder.py` (`openpyxl` with real Excel formulas) and `ic_note_builder.py` (`python-docx` + PDF conversion) with provenance badges and version stamping (`v1`, `v2`, ...).
  - *Gate 4:* Generated `.xlsx` and `.docx`/`.pdf` open cleanly with intact formulas, citations, and dissent tables.
- **Phase 5: React DCM Reviewer Workbench UI**
  - Build 6-tab institutional UI:
    1. *Case & Ingestion Hub* (upload RHP/Policy/Snapshots, view source hierarchy & staleness badges)
    2. *Agent Committee & Debate View* (live pipeline progress, 7 specialist lenses, Bear challenges, Chair Dissent Log)
    3. *Evidence & Citation Inspector* (click any number/claim to view formula lineage + side-by-side source PDF page/crop)
    4. *Policy Compliance & Limits Matrix* (7 mandatory rules + exposure utilization bars)
    5. *Exceptions & Human Override Queue* (resolve conflicts, edit values with mandatory rationale, trigger `v(n+1)` regeneration)
    6. *Deliverables & Audit Trail* (one-click download of Excel Working, IC Note DOCX/PDF, Exception Report, and Immutable Audit CSV/JSON + Final Human Sign-Off).
  - *Gate 5:* Full 5-minute demo flow works seamlessly from upload -> extraction -> conflict resolution -> audit trace -> sign-off -> export.

---

## 5. IMMEDIATE EXECUTION INSTRUCTION
Begin now with **Phase 0**:
1. Initialize the project directory structure (`backend/`, `frontend/`, `docs_state/`, `sample_data/`, `tests/`).
2. Write `docs_state/ARCHITECTURE.md` with complete database schemas, Pydantic contracts, API routes, and module responsibilities.
3. Write `docs_state/STATE.md` with the granular task checklist across Phases 0–5.
4. Implement Phase 0 backend foundations and run Gate 0 tests.
5. Update `docs_state/STATE.md` and `docs_state/TRACE_LOG.jsonl` before proceeding to Phase 1.