"""PHASE 4 GATE: Deliverables (Excel Working, Draft IC Note DOCX/PDF, Exception Report JSON/XLSX/PDF, Immutable Audit Trail)."""
from __future__ import annotations

import csv
import json
from io import BytesIO, StringIO
from pathlib import Path

import openpyxl
import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient

from backend.app.builders import REQUIRED_SHEETS
from backend.app.core import config
from backend.app.core.enums import ClaimTag, PolicyResult
from backend.app.agents.contracts import DraftClaimSpec, persist_draft_claim
from backend.app.main import create_app
from backend.app.schemas.claims import CalcLineage, Citation


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return create_app("sqlite://")


@pytest.fixture()
def client(app):
    return TestClient(app)


def _docx_all_text(docx_bytes: bytes) -> str:
    doc = Document(BytesIO(docx_bytes))
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for row in t.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def _pdf_all_text(pdf_bytes: bytes) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    txt = "\n".join(page.get_text("text") for page in doc)
    doc.close()
    return txt


def _sheet_formulas(ws) -> list[str]:
    return [
        val
        for row in ws.iter_rows(values_only=True)
        for val in row
        if isinstance(val, str) and val.startswith("=")
    ]


def _sheet_text(ws) -> str:
    return "\n".join(
        str(val)
        for row in ws.iter_rows(values_only=True)
        for val in row
        if val is not None
    )


def _setup_clean_tonbo_pipeline(client: TestClient, *, issue_mode: str = "MAINBOARD") -> str:
    cid = client.post(
        "/api/cases",
        json={
            "name": "Tonbo Imaging India Limited — Mainboard IPO",
            "issuer": "Tonbo Imaging India Limited",
        },
    ).json()["id"]
    load_r = client.post(f"/api/cases/{cid}/load-tonbo-case")
    assert load_r.status_code == 200, load_r.text
    assert len(load_r.json()) == 12
    scan_r = client.post(f"/api/cases/{cid}/conflicts/scan")
    assert scan_r.status_code == 200
    run_r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": issue_mode},
    )
    assert run_r.status_code == 200, run_r.text
    return cid


def test_phase4_clean_tonbo_bundle_template_alignment_and_zero_synthetic_fallback(client):
    cid = _setup_clean_tonbo_pipeline(client, issue_mode="MAINBOARD")

    manifest_r = client.get(f"/api/cases/{cid}/deliverables")
    assert manifest_r.status_code == 200
    manifest = manifest_r.json()
    assert manifest["version_label"] == "v1"
    assert manifest["policy_overall_status"] == PolicyResult.MANUAL_REVIEW.value
    assert manifest["deliverables"]["exceptions_pdf"] == f"/api/cases/{cid}/deliverables/exceptions.pdf"
    ref = manifest["reference_templates"]
    assert "usecase 2_IPO Working Note" in ref["excel_template"]
    assert ref["excel_template"].endswith("Tonbo imaging India limited.xlsx")
    assert ref["docx_template"].endswith("Tonbo imaging India limited.docx")
    assert "never primary factual evidence" in ref["usage_rule"]

    gen_r = client.post(f"/api/cases/{cid}/deliverables/generate")
    assert gen_r.status_code == 200, gen_r.text
    gen_body = gen_r.json()
    assert len(gen_body["generated_files"]) == 7
    for p_str in gen_body["generated_files"].values():
        p = Path(p_str)
        assert p.exists() and p.stat().st_size > 0
    exc_pdf_p = Path(gen_body["exceptions_pdf_path"])
    assert exc_pdf_p.exists() and exc_pdf_p.stat().st_size > 0

    wb = openpyxl.load_workbook(BytesIO(client.get(f"/api/cases/{cid}/deliverables/excel").content), data_only=False)
    docx_txt = _docx_all_text(client.get(f"/api/cases/{cid}/deliverables/ic-note.docx").content)
    pdf_txt = _pdf_all_text(client.get(f"/api/cases/{cid}/deliverables/ic-note.pdf").content)
    exc_json_txt = json.dumps(client.get(f"/api/cases/{cid}/deliverables/exceptions?format=json").json())
    exc_pdf_txt = _pdf_all_text(client.get(f"/api/cases/{cid}/deliverables/exceptions.pdf").content)
    aud_csv_txt = client.get(f"/api/cases/{cid}/deliverables/audit?format=csv").text

    all_excel_txt = "\n".join(_sheet_text(wb[name]) for name in wb.sheetnames)
    combined = "\n".join([all_excel_txt, docx_txt, pdf_txt, exc_json_txt, exc_pdf_txt, aud_csv_txt])
    for forbidden_synthetic in (
        "CRISIL A+",
        "2850.0",
        "DataPatterns",
        "Arvind Lakshmikumar",
        "Tonbo_RHP_fixture.pdf",
        "RHP tonbo imaging pvt ld_compressed.pdf",
    ):
        assert forbidden_synthetic not in combined


def test_phase4_excel_working_metadata_formulas_guards_valuation_and_43_anchor_rows(client):
    cid = _setup_clean_tonbo_pipeline(client, issue_mode="MAINBOARD")
    rx = client.get(f"/api/cases/{cid}/deliverables/excel")
    assert rx.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(rx.content), data_only=False)
    assert tuple(wb.sheetnames) == REQUIRED_SHEETS

    # Zero broken #REF! references across all sheets
    for name in wb.sheetnames:
        txt = _sheet_text(wb[name])
        assert "#REF!" not in txt, f"Broken #REF! found on sheet {name}"

    # 1. File-level and field-level metadata
    src_txt = _sheet_text(wb["Sources_Lineage"])
    for col in ("Document ID", "File Name", "Document Type", "Version / Date", "Source Owner", "Confidentiality", "SHA-256 Checksum", "Ingestion Timestamp"):
        assert col in src_txt
    assert "Layout & Formula Reference Template" in _sheet_text(wb["Executive_Dashboard"])

    ext_txt = _sheet_text(wb["Extracted_Data"])
    for col in ("Field Name", "Period", "Value", "Unit", "Provenance", "Validation Status", "Source Tier", "Source File", "Page / Section", "Confidence", "Raw Excerpt"):
        assert col in ext_txt

    # 2. Financial Analysis: stub period guard, non-annualised, dual PAT margin & ROE/RoNW, preserved -17.74 vs -17.73
    fin_ws = wb["Financial_Analysis"]
    fin_txt = _sheet_text(fin_ws)
    fin_formulas = _sheet_formulas(fin_ws)
    assert "3M ended June 30, 2026 [Stub]" in fin_txt
    assert "91" in fin_txt
    assert "NON-ANNUALISED" in fin_txt
    assert "PAT Margin — Revenue from Operations Basis (%)" in fin_txt
    assert "PAT Margin — Total Income Basis (%)" in fin_txt
    assert "ROE — Closing Net Worth Basis (%)" in fin_txt
    assert "RoNW — Average Net Worth Basis (%)" in fin_txt
    assert "-17.74" in fin_txt and "-17.73" in fin_txt
    assert any("^(1/" in f for f in fin_formulas)
    # CAGR formula excludes stub column G (full years D->F only)
    cagr_formulas = [f for f in fin_formulas if "^(1/" in f]
    assert cagr_formulas and all("G" not in f for f in cagr_formulas)

    # 3. Valuation & Peers: OFS non-addition, RHP P/E vs Implied P/E, Stub Guard, NAV, Peer Avg 81.62x & RoNW, Tier 5 Caveat
    val_ws = wb["Valuation_Peers"]
    val_txt = _sheet_text(val_ws)
    val_formulas = _sheet_formulas(val_ws)
    assert "5,72,82,100" in val_txt or "57.2821" in val_txt
    assert "OFS Gross Size" in val_txt
    assert "OFS Net of Employee Discount" in val_txt
    assert "RHP Diluted EPS P/E Multiple (FY26)" in val_txt
    assert "Guarded Stub P/E" in val_txt
    assert any("Never Positive P/E" in f for f in val_formulas)
    assert "96.57" in val_txt
    assert "81.62" in val_txt or "Peer Average" in val_txt or any("AVERAGE(" in f for f in val_formulas)
    assert "Data Patterns (India) Limited" in val_txt
    assert "Non-Reliance Caveat" in val_txt
    assert "OFS NEVER added" in val_txt

    # 4. Anchor Allocation: all 43 rows, SUM, COUNTIF, SUMIF, LARGE Top 5/10, 25x expected allotment
    anc_ws = wb["Anchor_Allocation"]
    anc_txt = _sheet_text(anc_ws)
    anc_formulas = _sheet_formulas(anc_ws)
    row_snos = [
        anc_ws.cell(r, 1).value
        for r in range(1, anc_ws.max_row + 1)
        if anc_ws.cell(r, 10).value == "EXTRACTED" and isinstance(anc_ws.cell(r, 1).value, int)
    ]
    assert len(row_snos) == 43
    assert "12 MFs / 25 schemes" in anc_txt
    assert "4 insurers / 9 schemes" in anc_txt
    assert any("SUM(" in f for f in anc_formulas)
    assert any("COUNTIF(" in f for f in anc_formulas)
    assert any("SUMIF(" in f for f in anc_formulas)
    assert any("LARGE(" in f for f in anc_formulas)
    assert "EXPECTED" in anc_txt
    assert "595" in anc_txt

    # 5. Policy Compliance & Limits: Mainboard mode, regulatory/internal/qualitative, stop-loss 5%=35.00, 80% MAT, routing
    pol_ws = wb["Policy_Compliance_Limits"]
    pol_txt = _sheet_text(pol_ws)
    assert "MAINBOARD" in pol_txt
    assert "statutory_br_act_sec_19_2_30pct" in pol_txt
    assert "regulatory_aggregate_cme_40pct" in pol_txt
    assert "regulatory_direct_equity_cme_20pct" in pol_txt
    assert "regulatory_single_borrower_10pct" in pol_txt
    assert "regulatory_group_borrower_15pct" in pol_txt
    assert "internal_mainboard_single_scrip_10pct_nw" in pol_txt
    assert "QUAL_2_LEGAL_CASES" in pol_txt
    assert "Manual Review" in pol_txt
    assert "5% = Rs 35.00/share on Rs 700.00" in pol_txt
    assert "Investment Committee" in pol_txt
    assert "IPO Committee -> CFO" in pol_txt


def test_phase4_ic_note_docx_and_pdf_labels_board_ronw_anchor_and_signoff(client):
    cid = _setup_clean_tonbo_pipeline(client, issue_mode="MAINBOARD")

    docx_txt = _docx_all_text(client.get(f"/api/cases/{cid}/deliverables/ic-note.docx").content)
    pdf_txt = _pdf_all_text(client.get(f"/api/cases/{cid}/deliverables/ic-note.pdf").content)

    for txt in (docx_txt, pdf_txt):
        # Labels (Phase 4 & Gate 4 preserved together)
        assert "[Verified Fact]" in txt
        assert "[System Calculation]" in txt
        assert "[AI Narrative]" in txt
        assert "[EXTRACTED]" in txt
        assert "[CALCULATED]" in txt
        assert "[AI-SYNTHESIS]" in txt

        # Corrected Board roles & legal disclosures
        assert "Sonal Shrivastava" in txt and "Chairperson and Independent Director" in txt
        assert "Cecilia D'Souza" in txt and "Chief Commercial Officer" in txt
        assert "Amit Dilip Shah" in txt and "Sai Ram Edara" in txt and "Mathew Cyriac" in txt
        assert "Nominee Director" in txt

        # Financial discrepancies & Guarded Stub P/E & NAV & Peer RoNW (Data Patterns 17.00%, others N/A)
        assert "14.03%" in txt and "13.75%" in txt
        assert "78.83x" in txt and "74.89x" in txt
        assert "96.57" in txt
        assert "Data Patterns (India) Limited" in txt and "17.00%" in txt
        assert "negative/stub earnings cannot yield a positive P/E" in txt

        # Anchor 43 investors + 25x expected allotment
        assert "43 investors" in txt
        assert "12 MFs / 25 schemes" in txt
        assert "4 insurers / 9 schemes" in txt
        assert "23.80 Cr" in txt and "0.59%" in txt and "EXPECTED" in txt

        # Policy Section 8.6(vi), Stop-Loss, MAT & Full Human Sign-Off Block
        assert "Section 8.6(vi)" in txt
        assert "35.00/share" in txt
        assert "80%" in txt
        assert "Proposed By" in txt and "Head of DCM" in txt
        assert "Checked By" in txt and "TMO / Market Risk" in txt
        assert "Head of Treasury & Financial Markets" in txt
        assert "Chief Dealer Fixed Income" in txt
        assert "National Credit Manager" in txt
        assert "IPO Committee -> CFO" in txt
        assert "any two IC members in the CFO's absence" in txt
        assert "DRISHTI makes zero automated investment decisions" in txt

    # Switch to SME mode & confirm Section 8.6(vii) & 1.5% SME limit surface in IC Note
    sme_run = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={"llm_provider": "deterministic", "issue_mode": "SME"},
    )
    assert sme_run.status_code == 200
    docx_sme = _docx_all_text(client.get(f"/api/cases/{cid}/deliverables/ic-note.docx").content)
    assert "Approval Routing (SME Mode)" in docx_sme
    assert "Section 8.6(vii)" in docx_sme
    assert "SME IPO Committee" in docx_sme


def test_phase4_exception_report_conflict_visibility_audit_trail_non_overwrite_and_signoff(client):
    cid = _setup_clean_tonbo_pipeline(client, issue_mode="MAINBOARD")

    ex_json = client.get(f"/api/cases/{cid}/deliverables/exceptions?format=json").json()
    groups = {g["conflict_group"]: g for g in ex_json["conflict_groups"]}
    for gkey in (
        "GROUP_1_CME_EXPOSURE",
        "GROUP_2_PE_PAT_MARGIN_OFS_STUB",
        "GROUP_3_LEGAL_VS_NO_DEVIATION",
        "GROUP_4_PEER_RONW_BOARD_ROLES",
    ):
        assert gkey in groups
        assert groups[gkey]["status"] == "OPEN"
        assert groups[gkey]["unresolved"] is True

    assert any(p["status_label"] == "Manual Review" for p in ex_json["policy_non_pass_items"])
    assert any(s.get("period") == "3M ended June 30, 2026 [Stub]" for s in ex_json["stub_and_negative_calc_flags"])

    # Exception XLSX & PDF both surface the 4 conflict groups & policy Manual Review items
    ex_wb = openpyxl.load_workbook(
        BytesIO(client.get(f"/api/cases/{cid}/deliverables/exceptions?format=xlsx").content),
        data_only=False,
    )
    assert "Conflict_Groups_Policy" in ex_wb.sheetnames
    assert "Missing_OCR_Stale_Stub" in ex_wb.sheetnames
    cg_txt = _sheet_text(ex_wb["Conflict_Groups_Policy"])
    assert "GROUP_1_CME_EXPOSURE" in cg_txt and "UNRESOLVED (OPEN)" in cg_txt

    ex_pdf_txt = _pdf_all_text(client.get(f"/api/cases/{cid}/deliverables/exceptions.pdf").content)
    assert "GROUP_1_CME_EXPOSURE" in ex_pdf_txt
    assert "GROUP_3_LEGAL_VS_NO_DEVIATION" in ex_pdf_txt
    assert "DRISHTI makes zero automated investment decisions" in ex_pdf_txt

    # Original CME FactRecord before human resolution + override
    facts_before = client.get(f"/api/cases/{cid}/facts").json()
    cme_fact_before = next(f for f in facts_before if f["field"] == "cme_existing_exposure_cr")

    grp1_id = groups["GROUP_1_CME_EXPOSURE"]["exception_id"]
    res = client.post(
        f"/api/cases/{cid}/exceptions/{grp1_id}/resolve",
        json={
            "reviewer": "cfo_treasury",
            "rationale": "Confirmed Sep 30, 2026 Treasury PPTX Rs 902.71 Cr over Tier 6 Rs 2,345.66 Cr.",
            "chosen_value": "902.71",
            "old_value": "2345.66",
            "create_override": True,
        },
    )
    assert res.status_code == 200 and res.json()["version"] == 2

    # Original source FactRecord is NEVER overwritten; other 3 conflict groups stay UNRESOLVED (OPEN)
    facts_after = client.get(f"/api/cases/{cid}/facts").json()
    cme_fact_after = next(f for f in facts_after if f["field"] == "cme_existing_exposure_cr")
    assert cme_fact_after == cme_fact_before

    ex_after = client.get(f"/api/cases/{cid}/deliverables/exceptions?format=json").json()
    groups_after = {g["conflict_group"]: g for g in ex_after["conflict_groups"]}
    assert groups_after["GROUP_1_CME_EXPOSURE"]["status"] == "RESOLVED"
    assert groups_after["GROUP_1_CME_EXPOSURE"]["resolution_rationale"] is not None
    for open_k in ("GROUP_2_PE_PAT_MARGIN_OFS_STUB", "GROUP_3_LEGAL_VS_NO_DEVIATION", "GROUP_4_PEER_RONW_BOARD_ROLES"):
        assert groups_after[open_k]["status"] == "OPEN"

    # Regenerated IC Note carries [Reviewer Judgement] & v2 stamp, never auto-approves case
    docx_v2 = _docx_all_text(client.get(f"/api/cases/{cid}/deliverables/ic-note.docx").content)
    assert "[Reviewer Judgement]" in docx_v2
    assert "(v2)" in docx_v2
    case_before_signoff = client.get(f"/api/cases/{cid}").json()
    assert case_before_signoff["status"] != "APPROVED_FOR_COMMITTEE"

    # Audit trail JSON & CSV expose every required provenance field without mutating old values
    aud_json = client.get(f"/api/cases/{cid}/deliverables/audit?format=json").json()
    assert aud_json["original_values_preserved"] is True
    ovr_ev = next(ev for ev in aud_json["events"] if ev["event_type"] == "HUMAN_OVERRIDE_RECORDED")
    for req_key in (
        "document_id", "sha256", "source_file", "page_or_section",
        "original_extracted_value", "reviewer_adjusted_value",
        "rationale", "user_role", "timestamp", "version",
    ):
        assert req_key in ovr_ev
    assert ovr_ev["original_extracted_value"] == "2345.66"
    assert ovr_ev["reviewer_adjusted_value"] == "902.71"
    assert "cfo_treasury" in ovr_ev["user_role"]
    assert ovr_ev["version"] == 2

    aud_csv = client.get(f"/api/cases/{cid}/deliverables/audit?format=csv").text
    csv_rows = list(csv.DictReader(StringIO(aud_csv)))
    assert len(csv_rows) == aud_json["event_count"]
    csv_ovr = next(r for r in csv_rows if r["event_type"] == "HUMAN_OVERRIDE_RECORDED")
    assert csv_ovr["original_extracted_value"] == "2345.66"
    assert csv_ovr["reviewer_adjusted_value"] == "902.71"
    assert csv_ovr["original_value_immutable"] == "True"


def test_phase4_missing_never_zero_and_marker_preservation(app, client):
    cid = client.post("/api/cases", json={"name": "Sparse Missing Case", "issuer": "Sparse Issuer Ltd"}).json()["id"]

    # Persist an ESCALATED claim directly via app DB so we verify ESCALATED marker isolation on blank cases
    with app.state.session_factory() as db:
        ec = persist_draft_claim(
            db,
            cid,
            DraftClaimSpec(
                owner_agent="agent_04_valuation",
                statement="Blocked positive P/E attempt on stub negative EPS",
                claim_type=ClaimTag.CALCULATED,
                value=None,
                citations=[Citation(source_file="Sparse_RHP.pdf", page_number=1, raw_excerpt="EPS (3.20)", confidence_score=0.7)],
                calc_lineage=CalcLineage(
                    formula="price / diluted_eps",
                    inputs={"price": 100.0, "diluted_eps": -3.20},
                    unit="x",
                    period="Q1_FY27",
                    flags=["NEGATIVE_EPS", "STUB_PERIOD"],
                ),
                metric_key="guarded_stub_pe",
            ),
        )
        ec.retry_count = 2
        ec.status = "ESCALATED"
        ec.failure_reason = "Check 2: Positive P/E forbidden on negative/stub earnings"
        db.commit()

    wb = openpyxl.load_workbook(BytesIO(client.get(f"/api/cases/{cid}/deliverables/excel").content), data_only=False)
    for sheet in ("Financial_Analysis", "Valuation_Peers", "Anchor_Allocation", "Policy_Compliance_Limits"):
        txt = _sheet_text(wb[sheet])
        assert "N/A" in txt or "MANUAL_REVIEW" in txt

    # Missing financial metrics never silently turned into numeric 0.0
    fin_txt = _sheet_text(wb["Financial_Analysis"])
    assert "MISSING_FIELD" in fin_txt
    val_txt = _sheet_text(wb["Valuation_Peers"])
    assert "MISSING_FIELD" in val_txt
    exc_txt = _sheet_text(wb["Exceptions_Audit"])
    assert "ESCALATED" in exc_txt

    docx_txt = _docx_all_text(client.get(f"/api/cases/{cid}/deliverables/ic-note.docx").content)
    assert "MISSING_FIELD" in docx_txt
    assert "MANUAL_REVIEW" in docx_txt
    assert "ESCALATED CLAIMS NOTICE" in docx_txt

    ex_pdf_txt = _pdf_all_text(client.get(f"/api/cases/{cid}/deliverables/exceptions.pdf").content)
    assert "ESCALATED_CLAIM" in ex_pdf_txt
