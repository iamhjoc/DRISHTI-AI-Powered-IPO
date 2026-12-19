"""PHASE 1 GATE: Clean Tonbo Six-Tier ingestion, SHA-256 deduplication, multi-format support & zero synthetic bleed."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import docx
import openpyxl
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app.core import config
from backend.app.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return TestClient(create_app("sqlite://"))


def _make_sample_pdf(path: Path, text: str) -> Path:
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_text((50, 72), text)
    doc.save(path)
    doc.close()
    return path


def _make_sample_docx(path: Path, text: str) -> Path:
    d = docx.Document()
    d.add_paragraph(text)
    d.save(path)
    return path


def _make_sample_xlsx(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Metric", "Value"])
    ws.append(["Price Band", "Rs. 665 to Rs. 700 per Equity Share"])
    wb.save(path)
    return path


def _make_sample_pptx(path: Path, text: str) -> Path:
    slide_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r>"
        f"<a:t>{text}</a:t>"
        "</a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", slide_xml)
    return path


def test_phase1_sha256_dedup_and_zero_double_counting(client, tmp_path):
    cid = client.post("/api/cases", json={"name": "Dedup Case", "issuer": "Test Issuer Ltd"}).json()["id"]
    pdf = _make_sample_pdf(
        tmp_path / "offer_v1.pdf",
        "The Price Band is Rs. 665 to Rs. 700 per Equity Share. Fresh Issue of Rs. 4,500 million.",
    )
    raw = pdf.read_bytes()

    r1 = client.post(
        f"/api/cases/{cid}/documents",
        files={"file": ("offer_v1.pdf", raw, "application/pdf")},
        data={"source_tier": 1, "source_owner": "Issuer/BRLM", "version_date": "2026-10-10"},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["duplicate"] is False
    assert body1["facts"] == 3

    # Upload identical bytes under a different filename -> must warn/reject duplicate with zero double-counting
    r2 = client.post(
        f"/api/cases/{cid}/documents",
        files={"file": ("offer_v1_copy.pdf", raw, "application/pdf")},
        data={"source_tier": 1, "source_owner": "Issuer/BRLM"},
    )
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["duplicate"] is True
    assert "duplicate" in body2["warning"].lower()
    assert body2["facts"] == 0

    assert len(client.get(f"/api/cases/{cid}/documents").json()) == 1
    assert len(client.get(f"/api/cases/{cid}/facts").json()) == 3
    audit_types = {e["event_type"] for e in client.get(f"/api/cases/{cid}/audit").json()}
    assert "DOCUMENT_DUPLICATE_REJECTED" in audit_types


def test_phase1_multiformat_metadata_and_tier6_reference_only(client, tmp_path):
    cid = client.post("/api/cases", json={"name": "MultiFormat", "issuer": "Test Issuer Ltd"}).json()["id"]

    pdf = _make_sample_pdf(tmp_path / "rhp.pdf", "The Price Band is Rs. 665 to Rs. 700 per Equity Share.")
    docx_p = _make_sample_docx(tmp_path / "links.docx", "Chittorgarh snapshot retrieved at 2026-10-15T12:00:00Z")
    xlsx_p = _make_sample_xlsx(tmp_path / "ref_working.xlsx")
    pptx_p = _make_sample_pptx(tmp_path / "cme_sep_2026.pptx", "Capital Market Exposure Rs 902.71 Crore")
    json_p = tmp_path / "snap.json"
    json_p.write_text(json.dumps({"source": "InvestorGain", "gmp_inr": 0}), encoding="utf-8")
    html_p = tmp_path / "portal.html"
    html_p.write_text("<html><head><title>NSE</title></head><body><p>IPO Snapshot</p></body></html>", encoding="utf-8")

    uploads = [
        (pdf, "application/pdf", 1, "RHP", "Issuer/BRLM", "PUBLIC", "2026-10-10", None),
        (pptx_p, "application/vnd.openxmlformats-officedocument.presentationml.presentation", 4, "CME_EXPOSURE", "AU Bank Treasury", "RESTRICTED", "2026-09-30", None),
        (docx_p, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 5, "PUBLIC_SNAPSHOT", "Chittorgarh", "PUBLIC", "2026-10-15", "2026-10-15T12:00:00"),
        (json_p, "application/json", 5, "PUBLIC_SNAPSHOT", "InvestorGain", "PUBLIC", "2026-10-15", "2026-10-15T12:00:00"),
        (html_p, "text/html", 5, "PUBLIC_SNAPSHOT", "NSE", "PUBLIC", "2026-10-15", "2026-10-15T12:00:00"),
        (xlsx_p, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 6, "FORMAT_REFERENCE", "AU Bank DCM", "INTERNAL", None, None),
    ]
    for path, mime, tier, dtype, owner, conf, vdate, rts in uploads:
        data = {
            "source_tier": tier,
            "document_type": dtype,
            "source_owner": owner,
            "confidentiality_level": conf,
        }
        if vdate:
            data["version_date"] = vdate
        if rts:
            data["retrieval_ts"] = rts
        resp = client.post(
            f"/api/cases/{cid}/documents",
            files={"file": (path.name, path.read_bytes(), mime)},
            data=data,
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["duplicate"] is False

    # Unsupported extension rejected cleanly
    bad = client.post(
        f"/api/cases/{cid}/documents",
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
        data={"source_tier": 1},
    )
    assert bad.status_code == 415

    docs = client.get(f"/api/cases/{cid}/documents").json()
    assert len(docs) == 6
    required_meta_keys = {
        "doc_id", "filename", "document_type", "version_date", "source_owner",
        "confidentiality_level", "sha256", "ingestion_ts", "tier", "tier_label",
    }
    for d in docs:
        assert required_meta_keys <= set(d.keys())
        assert d["is_synthetic"] is False

    # Tier 6 must be reference-only and NEVER produce primary FactRecords (even though ref_working.xlsx contains Price Band text!)
    t6 = next(d for d in docs if d["tier"] == 6)
    assert t6["is_reference_only"] is True
    facts = client.get(f"/api/cases/{cid}/facts").json()
    assert all(f["source_file"] != "ref_working.xlsx" for f in facts)

    # Field-level provenance schema check
    assert len(facts) >= 2
    for f in facts:
        assert {
            "field_name", "value", "unit", "period", "source_file",
            "page_or_section", "confidence", "validation_status",
        } <= set(f.keys())


def test_phase1_clean_tonbo_case_zero_synthetic_bleed(client):
    c_res = client.post(
        "/api/cases",
        json={
            "name": "Tonbo Imaging India Limited — Mainboard IPO",
            "issuer": "Tonbo Imaging India Limited",
        },
    )
    assert c_res.status_code == 200
    cid = c_res.json()["id"]

    load_r = client.post(f"/api/cases/{cid}/load-tonbo-case")
    assert load_r.status_code == 200, load_r.text
    items = load_r.json()
    assert len(items) == 12
    assert not any(it["duplicate"] for it in items)

    # Re-loading clean Tonbo case must deduplicate every file via SHA-256 with zero double-counting
    reload_r = client.post(f"/api/cases/{cid}/load-tonbo-case")
    assert reload_r.status_code == 200
    assert all(it["duplicate"] is True for it in reload_r.json())

    docs = client.get(f"/api/cases/{cid}/documents").json()
    assert len(docs) == 12
    filenames = {d["filename"] for d in docs}
    expected_filenames = {
        "Tonbo imaging India limited RHP.pdf",
        "Issue Information - NSE India.pdf",
        "POSTANCHOR_PARAMETERS_TONBO.pdf",
        "TIIL_Price Band Ad_FE_12.10.2026.pdf",
        "TIIL_Price Band Ad_Jansatta_12.10.2026.pdf",
        "Anchor Intimation Letter.pdf",
        "Equity_Investments_IPO_Extract.pdf",
        "Rating Rationale.pdf",
        "Capital Market Exposure as on Sep 2026.pptx",
        "Chittorgarh, Investorg gain, NSE Link.docx",
        "Tonbo imaging India limited.xlsx",
        "Tonbo imaging India limited.docx",
    }
    assert filenames == expected_filenames

    # Confirm zero synthetic fixtures or stale compressed RHP bleed
    forbidden = {"Tonbo_RHP_fixture.pdf", "RHP tonbo imaging pvt ld_compressed.pdf"}
    assert filenames.isdisjoint(forbidden)
    assert all(d["is_synthetic"] is False for d in docs)
    assert all(d["version_date"] != "2026-09-25" for d in docs)

    # Tier 5 non-reliance caveat & Tier 6 reference-only tagging
    t5 = next(d for d in docs if d["tier"] == 5)
    assert t5["retrieval_ts"] is not None
    assert t5["non_reliance_caveat"]
    t6_docs = [d for d in docs if d["tier"] == 6]
    assert len(t6_docs) == 2 and all(d["is_reference_only"] is True for d in t6_docs)

    facts = client.get(f"/api/cases/{cid}/facts").json()
    assert all(f["source_file"] not in {d["filename"] for d in t6_docs} for f in facts)

    # Run pipeline on clean Tonbo case -> zero synthetic constants (CRISIL A+, 2850.0, DataPatterns, Arvind Lakshmikumar)
    run_r = client.post(f"/api/cases/{cid}/pipeline/run", json={"llm_provider": "deterministic"})
    assert run_r.status_code == 200, run_r.text

    wb = client.get(f"/api/cases/{cid}/workbench").json()
    assert wb["is_synthetic_fixture"] is False
    wb_str = json.dumps(wb)
    claims_str = json.dumps(client.get(f"/api/cases/{cid}/claims").json())
    graph_str = json.dumps(client.get(f"/api/cases/{cid}/graph").json())
    combined = wb_str + claims_str + graph_str
    for synthetic_marker in (
        "CRISIL A+",
        "2850.0",
        "DataPatterns",
        "Arvind Lakshmikumar",
        "Tonbo_RHP_fixture.pdf",
        "RHP tonbo imaging pvt ld_compressed.pdf",
    ):
        assert synthetic_marker not in combined, f"Synthetic bleed found: {synthetic_marker}"
