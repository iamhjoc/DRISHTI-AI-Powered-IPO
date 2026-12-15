"""GATE 4: Deliverable Builders (Excel Working w/ live formulas, IC Note DOCX/PDF, Exception & Audit Exports)."""
from __future__ import annotations

import csv
from io import BytesIO, StringIO
import json

import openpyxl
import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient

from backend.app.agents.contracts import ForensicRelationshipData
from backend.app.builders.excel_builder import REQUIRED_SHEETS
from backend.app.core import config
from backend.app.main import create_app


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return create_app("sqlite://")


@pytest.fixture()
def client(app):
    return TestClient(app)


@pytest.fixture()
def tonbo_pipeline_case(client):
    cid = client.post("/api/cases", json={"name": "Tonbo Gate 4", "issuer": "Tonbo Imaging India Limited"}).json()["id"]
    assert client.post(f"/api/cases/{cid}/load-tonbo-fixture").status_code == 200
    assert client.post(f"/api/cases/{cid}/conflicts/scan").status_code == 200
    forensic = ForensicRelationshipData(
        suppliers=[{"name": "Suspect Optics", "shared_directors": ["Ankit Kumar"], "address": "BLR"}],
        lenders=[{"name": "Promoter Finvest", "promoter_linked": True, "repayment_from_ipo_mn": 300.0}],
        auditors=[{"name": "Old Auditor LLP", "status": "RESIGNED", "resigned_pre_ipo": True}],
        rpt_growth_pct=65.0,
        revenue_growth_pct=28.8,
    )
    r = client.post(
        f"/api/cases/{cid}/pipeline/run",
        json={
            "llm_provider": "deterministic",
            "forensic_data": forensic.model_dump(),
            "seed_unrepairable_error": True,
        },
    )
    assert r.status_code == 200
    return cid


def _docx_all_text(docx_bytes: bytes) -> str:
    doc = Document(BytesIO(docx_bytes))
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for row in t.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def _sheet_formulas(ws) -> list[str]:
    out = []
    for row in ws.iter_rows(values_only=True):
        for val in row:
            if isinstance(val, str) and val.startswith("="):
                out.append(val)
    return out


def test_gate4_excel_working_live_formulas_provenance_and_gating(client, tonbo_pipeline_case):
    cid = tonbo_pipeline_case

    # Manifest check
    m = client.get(f"/api/cases/{cid}/deliverables")
    assert m.status_code == 200
    manifest = m.json()
    assert manifest["version_label"] == "v1"
    assert manifest["policy_overall_status"] == "MANUAL_REVIEW"
    assert manifest["verified_claims_count"] >= 10
    assert manifest["escalated_claims_count"] == 1

    # Download Excel Working
    rx = client.get(f"/api/cases/{cid}/deliverables/excel")
    assert rx.status_code == 200
    assert "spreadsheetml.sheet" in rx.headers["content-type"]

    wb = openpyxl.load_workbook(BytesIO(rx.content), data_only=False)
    assert tuple(wb.sheetnames) == REQUIRED_SHEETS

    # 1. Executive_Dashboard cross-sheet live formulas
    dash_formulas = _sheet_formulas(wb["Executive_Dashboard"])
    assert any("'Extracted_Data'!" in f for f in dash_formulas)
    assert any("'Financial_Analysis'!" in f for f in dash_formulas)
    assert any("'Valuation_Peers'!" in f for f in dash_formulas)
    assert any("'Policy_Compliance_Limits'!" in f for f in dash_formulas)
    assert any("'Exceptions_Audit'!" in f for f in dash_formulas)

    # 2. Extracted_Data live SUM & product formulas + MISSING_FIELD markers
    ext_formulas = _sheet_formulas(wb["Extracted_Data"])
    assert any("SUM(" in f for f in ext_formulas)
    assert any("*" in f for f in ext_formulas)
    ext_text = "\n".join(str(c) for r in wb["Extracted_Data"].iter_rows(values_only=True) for c in r if c is not None)
    assert "MISSING_FIELD" in ext_text

    # 3. Financial_Analysis live growth, margin, ROE, OCF & CAGR formulas
    fin_formulas = _sheet_formulas(wb["Financial_Analysis"])
    assert len(fin_formulas) >= 15
    assert any("^" in f for f in fin_formulas)  # CAGR formula

    # 4. Valuation_Peers live AVERAGE / MEDIAN & multiple formulas
    val_formulas = _sheet_formulas(wb["Valuation_Peers"])
    assert any("AVERAGE(" in f for f in val_formulas)
    assert any("MEDIAN(" in f for f in val_formulas)
    assert any("/" in f for f in val_formulas)

    # 5. Policy_Compliance_Limits preserves MANUAL_REVIEW & live COUNTIF + exposure formulas
    pol_ws = wb["Policy_Compliance_Limits"]
    pol_formulas = _sheet_formulas(pol_ws)
    assert any("COUNTIF(" in f for f in pol_formulas)
    assert any("SUM(" in f for f in pol_formulas)
    pol_text = "\n".join(str(c) for r in pol_ws.iter_rows(values_only=True) for c in r if c is not None)
    assert "MANUAL_REVIEW" in pol_text

    # 6. Sources_Lineage contains strictly VERIFIED claims (ESCALATED claim excluded!)
    src_text = "\n".join(str(c) for r in wb["Sources_Lineage"].iter_rows(values_only=True) for c in r if c is not None)
    assert "Fabricated peer multiple" not in src_text
    assert "non-existent page 999" not in src_text

    # 7. Exceptions_Audit explicitly surfaces ESCALATED claim, verbatim dissent, and forensic anomalies
    exc_ws = wb["Exceptions_Audit"]
    assert any("COUNTIF(" in f for f in _sheet_formulas(exc_ws))
    exc_text = "\n".join(str(c) for r in exc_ws.iter_rows(values_only=True) for c in r if c is not None)
    assert "ESCALATED" in exc_text
    assert "non-existent page 999" in exc_text
    assert "Bear" in exc_text
    assert "LABELED_HYPOTHESIS" in exc_text
    assert "CITED_FACT" in exc_text


def test_gate4_ic_note_docx_and_pdf_structure_citations_and_dissent(client, tonbo_pipeline_case):
    cid = tonbo_pipeline_case

    rd = client.get(f"/api/cases/{cid}/deliverables/ic-note.docx")
    assert rd.status_code == 200
    assert "wordprocessingml.document" in rd.headers["content-type"]
    docx_txt = _docx_all_text(rd.content)

    # All required sections present
    for heading in (
        "1. Executive Summary",
        "2. Company & Industry Profile",
        "3. Offer Structure & Objects",
        "4. Restated Financial Analysis",
        "5. Key Credit & Equity Strengths",
        "6. Cash-Ranked Risks & Governance Exceptions",
        "7. Valuation & Peer Multiples",
        "8. Anchor Investor Assessment",
        "9. AU Bank Policy Compliance & Exposure Limits",
        "10. Bear Case, Forensic Anomalies & Committee Dissent Log",
        "11. Human Governance & Sign-Off Block",
    ):
        assert heading in docx_txt

    # Provenance tags, inline citations, MANUAL_REVIEW, ESCALATED isolation, Dissent, Sign-Off
    assert "[EXTRACTED]" in docx_txt
    assert "[CALCULATED]" in docx_txt
    assert "[AI-SYNTHESIS]" in docx_txt
    assert "Tonbo_RHP_fixture.pdf" in docx_txt
    assert "MANUAL_REVIEW" in docx_txt
    assert "ESCALATED CLAIMS NOTICE" in docx_txt
    assert "LABELED_HYPOTHESIS" in docx_txt
    assert "CITED_FACT" in docx_txt
    assert "Bear" in docx_txt
    assert "v1" in docx_txt
    assert "DRISHTI makes zero automated investment decisions" in docx_txt

    # PDF generation check via PyMuPDF
    rp = client.get(f"/api/cases/{cid}/deliverables/ic-note.pdf")
    assert rp.status_code == 200
    assert rp.headers["content-type"] == "application/pdf"
    pdf_doc = pymupdf.open(stream=rp.content, filetype="pdf")
    assert len(pdf_doc) >= 2
    pdf_txt = "\n".join(page.get_text("text") for page in pdf_doc)
    pdf_doc.close()
    assert "DRAFT INVESTMENT COMMITTEE NOTE (v1)" in pdf_txt
    assert "MANUAL_REVIEW" in pdf_txt
    assert "Committee Dissent Log" in pdf_txt


def test_gate4_exceptions_audit_export_override_v2_and_sign_off(client, tonbo_pipeline_case, tmp_path):
    cid = tonbo_pipeline_case

    # Generate & persist all deliverables on disk
    gen = client.post(f"/api/cases/{cid}/deliverables/generate")
    assert gen.status_code == 200
    gen_body = gen.json()
    assert len(gen_body["generated_files"]) == 7
    for path_str in gen_body["generated_files"].values():
        assert (tmp_path / "data").exists()
        assert json.dumps(path_str)  # exists & non-empty
        from pathlib import Path
        assert Path(path_str).exists() and Path(path_str).stat().st_size > 0

    # Exception Report JSON & XLSX
    ex_json = client.get(f"/api/cases/{cid}/deliverables/exceptions?format=json").json()
    assert ex_json["summary"]["escalated_claims_count"] == 1
    assert len(ex_json["summary"]["manual_review_policy_rules"]) == 7
    assert ex_json["summary"]["counts_by_category"]["SOURCE_CONFLICT"] >= 1
    assert ex_json["summary"]["counts_by_category"]["MISSING_FIELD"] >= 1
    assert ex_json["summary"]["counts_by_category"]["AUDIT_ESCALATION"] == 1

    ex_xlsx = client.get(f"/api/cases/{cid}/deliverables/exceptions?format=xlsx")
    assert ex_xlsx.status_code == 200
    ex_wb = openpyxl.load_workbook(BytesIO(ex_xlsx.content), data_only=False)
    assert "Exception_Report" in ex_wb.sheetnames
    assert "Escalations_ManualReview" in ex_wb.sheetnames
    assert any("COUNTIF(" in f for f in _sheet_formulas(ex_wb["Exception_Report"]))

    # Record human Override confirming OCR policy rules -> bumps version to v2
    docs = client.get(f"/api/cases/{cid}/documents").json()
    pol_doc_id = next(d["doc_id"] for d in docs if "Policy" in d["filename"])
    ov = client.post(
        f"/api/cases/{cid}/overrides",
        json={
            "target_type": "policy_threshold",
            "target_id": pol_doc_id,
            "field": "ALL",
            "old_value": "OCR_UNCONFIRMED",
            "new_value": "CONFIRMED",
            "reviewer": "dcm_head_anjali",
            "rationale": "Verified all 7 AU Bank policy thresholds against signed policy PDF.",
        },
    )
    assert ov.status_code == 200
    assert ov.json()["version"] == 2

    # Regenerated v2 Excel & IC Note reflect OVERRIDE + PASS + v2 stamp
    rx2 = client.get(f"/api/cases/{cid}/deliverables/excel")
    assert "v2.xlsx" in rx2.headers["content-disposition"]
    wb2 = openpyxl.load_workbook(BytesIO(rx2.content), data_only=False)
    pol_txt2 = "\n".join(str(c) for r in wb2["Policy_Compliance_Limits"].iter_rows(values_only=True) for c in r if c is not None)
    assert "OVERRIDE" in pol_txt2
    assert "PASS" in pol_txt2
    src_txt2 = "\n".join(str(c) for r in wb2["Sources_Lineage"].iter_rows(values_only=True) for c in r if c is not None)
    assert "dcm_head_anjali" in src_txt2

    rd2 = client.get(f"/api/cases/{cid}/deliverables/ic-note.docx")
    docx_txt2 = _docx_all_text(rd2.content)
    assert "(v2)" in docx_txt2
    assert "dcm_head_anjali" in docx_txt2

    # Immutable Audit Trail CSV & JSON include override provenance fields
    aud_csv = client.get(f"/api/cases/{cid}/deliverables/audit?format=csv")
    assert aud_csv.status_code == 200
    rows = list(csv.DictReader(StringIO(aud_csv.text)))
    assert len(rows) >= 5
    ovr_rows = [r for r in rows if r["event_type"] == "HUMAN_OVERRIDE_RECORDED"]
    assert len(ovr_rows) == 1
    assert ovr_rows[0]["reviewer"] == "dcm_head_anjali"
    assert ovr_rows[0]["old_value"] == "OCR_UNCONFIRMED"
    assert ovr_rows[0]["new_value"] == "CONFIRMED"
    assert ovr_rows[0]["version"] == "2"

    aud_json = client.get(f"/api/cases/{cid}/deliverables/audit?format=json").json()
    assert aud_json["version"] == 2
    assert aud_json["event_count"] == len(rows)

    # Human Sign-Off
    so = client.post(
        f"/api/cases/{cid}/deliverables/sign-off",
        json={
            "reviewer": "ic_chair_vikram",
            "decision": "APPROVED_FOR_COMMITTEE",
            "rationale": "Policy overrides confirmed; ready for IC review.",
        },
    )
    assert so.status_code == 200
    assert so.json()["status"] == "APPROVED_FOR_COMMITTEE"


def test_gate4_404_and_incomplete_case_preserves_na(client):
    # Nonexistent case_id returns 404 across all deliverable endpoints
    for method, url, kwargs in (
        ("get", "/api/cases/does-not-exist/deliverables", {}),
        ("post", "/api/cases/does-not-exist/deliverables/generate", {}),
        ("get", "/api/cases/does-not-exist/deliverables/excel", {}),
        ("get", "/api/cases/does-not-exist/deliverables/ic-note.docx", {}),
        ("get", "/api/cases/does-not-exist/deliverables/ic-note.pdf", {}),
        ("get", "/api/cases/does-not-exist/deliverables/exceptions", {}),
        ("get", "/api/cases/does-not-exist/deliverables/audit", {}),
        ("post", "/api/cases/does-not-exist/deliverables/sign-off", {"json": {"reviewer": "a", "rationale": "b"}}),
    ):
        res = getattr(client, method)(url, **kwargs)
        assert res.status_code == 404

    # Incomplete case with zero documents/claims preserves N/A & MISSING_FIELD without fabricating numbers
    cid = client.post("/api/cases", json={"name": "Empty Case", "issuer": "Blank Issuer Ltd"}).json()["id"]
    rx = client.get(f"/api/cases/{cid}/deliverables/excel")
    assert rx.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(rx.content), data_only=False)
    assert tuple(wb.sheetnames) == REQUIRED_SHEETS
    fin_txt = "\n".join(str(c) for r in wb["Financial_Analysis"].iter_rows(values_only=True) for c in r if c is not None)
    assert "N/A" in fin_txt and "MISSING_FIELD" in fin_txt

    rd = client.get(f"/api/cases/{cid}/deliverables/ic-note.docx")
    assert rd.status_code == 200
    assert "N/A" in _docx_all_text(rd.content)
