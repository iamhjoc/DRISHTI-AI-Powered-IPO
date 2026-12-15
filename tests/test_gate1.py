"""GATE 1: ingest Tonbo fixtures + uploaded PDFs; seeded RHP-vs-exchange conflict flagged, nothing overwritten."""
import json
from datetime import timedelta
from pathlib import Path
import pymupdf
import pytest
from fastapi.testclient import TestClient
from backend.app.core.enums import SourceTier
from backend.app.ingestion import conflict_detector as cd
from backend.app.ingestion.field_extractors import extract_fields
from backend.app.ingestion.ocr import ocr_png, suspicious_numeric_tokens
from backend.app.ingestion.page_cropper import find_text_bbox, render_page_png
from backend.app.ingestion.pdf_parser import extract_tables, parse_pdf
from backend.app.ingestion.registry import is_stale, sha256_file, utcnow
from backend.app.main import create_app


@pytest.fixture()
def client():
    return TestClient(create_app("sqlite://"))


@pytest.fixture()
def loaded(client):
    cid = client.post("/api/cases", json={"name": "Tonbo", "issuer": "Tonbo Imaging India Limited"}).json()["id"]
    res = client.post(f"/api/cases/{cid}/load-tonbo-fixture").json()
    return cid, res


def obs(f, v, tier, doc, unit="INR_per_share", period="IPO"):
    return cd.Observation(f, period, v, unit, tier, doc, f"{doc}.pdf", 1, "x")


# ---------- conflict detector (pure) ----------
def test_detects_value_mismatch_and_suggests_but_never_picks():
    c = cd.detect_conflicts([obs("cap", 480.0, 1, "rhp"), obs("cap", 486.0, 2, "nse")])
    assert len(c) == 1 and c[0].kind == "VALUE_MISMATCH"
    assert [o.value for o in c[0].observations] == [480.0, 486.0]   # both retained
    assert "human resolution required" in c[0].precedence_suggestion


def test_agreement_no_conflict_and_same_doc_ignored():
    assert cd.detect_conflicts([obs("cap", 480.0, 1, "rhp"), obs("cap", 480.0, 2, "nse")]) == []
    assert cd.detect_conflicts([obs("cap", 480.0, 1, "rhp"), obs("cap", 481.0, 1, "rhp")]) == []


def test_unit_mismatch_flagged_not_compared():
    c = cd.detect_conflicts([obs("size", 4500, 1, "rhp", "INR_mn"), obs("size", 450, 2, "nse", "INR_cr")])
    assert c[0].kind == "UNIT_MISMATCH"


def test_period_separation():
    assert cd.detect_conflicts([obs("rev", 1.0, 1, "a", period="FY24"), obs("rev", 2.0, 2, "b", period="FY25")]) == []


# ---------- registry ----------
def test_staleness_rules():
    now = utcnow()
    assert is_stale(None, now)
    assert is_stale(now - timedelta(hours=25), now)
    assert not is_stale(now - timedelta(hours=23), now)


def test_sha256_deterministic(tmp_path):
    f = tmp_path / "a.txt"; f.write_text("abc")
    assert sha256_file(f) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


# ---------- extractors ----------
def test_extractors_capture_page_and_excerpt():
    e = extract_fields(7, "The Price Band is ₹ 455 to ₹ 480 per Equity Share.")
    by = {x.field: x for x in e}
    assert by["price_band_floor"].value == 455 and by["price_band_cap"].value == 480
    assert by["price_band_cap"].page_number == 7 and "Price Band" in by["price_band_cap"].raw_excerpt


# ---------- end-to-end gate ----------
def test_gate1_fixtures_ingest_and_seeded_conflict_flagged(client, loaded):
    cid, res = loaded
    assert len(res) == 6 and not any(r["duplicate"] for r in res)
    before = {f["id"]: f for f in client.get(f"/api/cases/{cid}/facts").json()}
    scan = client.post(f"/api/cases/{cid}/conflicts/scan").json()
    assert scan["keys"] == ["price_band_cap|IPO"] and scan["new_exceptions"] == 1
    exc = [e for e in client.get(f"/api/cases/{cid}/exceptions").json() if e["category"] == "SOURCE_CONFLICT"]
    assert len(exc) == 1 and exc[0]["severity"] == "CRITICAL"
    # neither source value overwritten
    after = {f["id"]: f for f in client.get(f"/api/cases/{cid}/facts").json()}
    assert after == before
    caps = sorted(f["value"] for f in after.values() if f["field"] == "price_band_cap")
    assert caps == [480.0, 486.0]
    # idempotent rescan
    assert client.post(f"/api/cases/{cid}/conflicts/scan").json()["new_exceptions"] == 0


def test_every_fact_is_cited(client, loaded):
    cid, _ = loaded
    facts = client.get(f"/api/cases/{cid}/facts").json()
    assert facts
    for f in facts:
        assert f["source_file"] and f["page_number"] and f["raw_excerpt"] and 0 < f["confidence"] <= 1


def test_only_stale_snapshot_flagged(client, loaded):
    cid, _ = loaded
    stale = [e for e in client.get(f"/api/cases/{cid}/exceptions").json() if e["category"] == "STALE_SNAPSHOT"]
    assert len(stale) == 1 and "stale_fixture" in stale[0]["description"]


def test_duplicate_upload_deduped(client, loaded):
    cid, _ = loaded
    p = Path("sample_data/tonbo/Tonbo_RHP_fixture.pdf")
    r = client.post(f"/api/cases/{cid}/documents", files={"file": (p.name, p.read_bytes(), "application/pdf")},
                    data={"source_tier": 1})
    assert r.status_code == 200 and r.json()["duplicate"] is True
    assert len(client.get(f"/api/cases/{cid}/documents").json()) == 6


def test_real_pdf_upload_path(client, tmp_path):
    cid = client.post("/api/cases", json={"name": "u", "issuer": "u"}).json()["id"]
    d = pymupdf.open(); pg = d.new_page()
    pg.insert_text((72, 100), "The Price Band is Rs. 100 to Rs. 105 per Equity Share and more filler text here.")
    f = tmp_path / "upload.pdf"; d.save(f)
    r = client.post(f"/api/cases/{cid}/documents", files={"file": ("upload.pdf", f.read_bytes(), "application/pdf")},
                    data={"source_tier": 1, "source_owner": "Issuer"})
    assert r.status_code == 200 and r.json()["facts"] == 2
    assert client.post(f"/api/cases/{cid}/documents", files={"file": ("x.pdf", b"%PDF", "application/pdf")},
                       data={"source_tier": 9}).status_code == 422


def test_scanned_policy_goes_through_ocr(client, loaded):
    cid, res = loaded
    pol = next(r for r in res if "Policy" in r["file"])
    assert pol["ocr_pages"] == [1]
    pages = parse_pdf(Path("sample_data/tonbo/AU_Investment_Policy_scanned_fixture.pdf"))
    t = pages[0].text
    if pages[0].ocr_engine == "none":
        pytest.skip("no OCR engine available")
    assert pages[0].method == "ocr" and "BBB" in t and "free float" in t.lower()
    # Safety net: a misread digit (OCR gave '2,0o0' at 0.98 mean confidence) must never pass silently.
    if "2,000" not in t:
        assert suspicious_numeric_tokens(t)
        exc = client.get(f"/api/cases/{cid}/exceptions").json()
        assert any(e["category"] == "LOW_CONFIDENCE_OCR" and e["severity"] == "CRITICAL" for e in exc)


def test_suspicious_token_detector_unit():
    assert suspicious_numeric_tokens("Rs 2,0o0 Cr") == ["2,0o0"]
    assert suspicious_numeric_tokens("FY2025 BBB- 10% Rs 2,000 Cr 3rd 1st 455 to 480") == []


def test_page_image_endpoint_and_crop(client, loaded):
    cid, res = loaded
    rhp = next(r for r in res if "RHP" in r["file"])
    r = client.get(f"/api/documents/{rhp['doc_id']}/pages/1/image")
    assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert client.get(f"/api/documents/{rhp['doc_id']}/pages/99/image").status_code == 404
    pdf = Path("sample_data/tonbo/Tonbo_RHP_fixture.pdf")
    bb = find_text_bbox(pdf, 1, "Price Band")
    assert bb and len(render_page_png(pdf, 1, bbox=bb)) < len(render_page_png(pdf, 1))


def test_pdfplumber_lazy_tables_callable():
    assert isinstance(extract_tables(Path("sample_data/tonbo/Tonbo_RHP_fixture.pdf"), 2), list)


def test_audit_trail_has_ingestion_events(client, loaded):
    cid, _ = loaded
    types = {e["event_type"] for e in client.get(f"/api/cases/{cid}/audit").json()}
    assert {"DOCUMENT_REGISTERED", "DOCUMENT_PARSED"} <= types
