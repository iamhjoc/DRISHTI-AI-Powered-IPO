"""Tonbo Imaging fixture generator.

!! SYNTHETIC DATA !!  Figures below are ILLUSTRATIVE test values, NOT taken from the actual Tonbo RHP.
Real RHP uploads are supported through the same ingestion path and take precedence in any real run.
A seeded conflict is planted: RHP price-band cap (480) vs exchange snapshot (486).
"""
from __future__ import annotations
import json
from datetime import timedelta
from pathlib import Path
import pymupdf
from ..core.enums import SourceTier
from .registry import utcnow

FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
BANNER = "SYNTHETIC FIXTURE - illustrative values only, not from the actual RHP."

RHP_PAGES = [
    f"{BANNER}\n\nTONBO IMAGING INDIA LIMITED - RED HERRING PROSPECTUS (fixture)\n\n"
    "THE OFFER\nThe Offer comprises a Fresh Issue of ₹ 4,500.0 million and an Offer for Sale of ₹ 2,500.0 million.\n"
    "The Price Band is ₹ 455 to ₹ 480 per Equity Share of face value ₹ 10 each.\n"
    "Bids may be made for a minimum of 31 Equity Shares (one lot) and in multiples thereof.",
    f"{BANNER}\n\nSUMMARY OF RESTATED FINANCIAL INFORMATION\n"
    "Revenue from operations for FY2025 was ₹ 3,370.5 million.\n"
    "Revenue from operations for FY2024 was ₹ 2,616.2 million.\n"
    "Revenue from operations for FY2023 was ₹ 2,140.8 million.\n"
    "Restated profit after tax was positive in each of the last three financial years.",
    f"{BANNER}\n\nOBJECTS OF THE ISSUE\nRepayment and prepayment of borrowings; capital expenditure; general corporate purposes.",
]
EXCHANGE_PAGES = [
    f"{BANNER}\n\nNSE ISSUE INFORMATION - TONBO IMAGING INDIA LIMITED (fixture)\n"
    "Offer structure: Fresh Issue of ₹ 4,500.0 million and an Offer for Sale of ₹ 2,500.0 million.\n"
    "The Price Band is ₹ 455 to ₹ 486 per Equity Share.\n"
]
ANCHOR_PAGES = [
    f"{BANNER}\n\nANCHOR INVESTOR INTIMATION LETTER (fixture)\nAnchor allocation date: one working day before issue opening.\n"
    "Allocation of Equity Shares to Anchor Investors at the Anchor Investor Issue Price."
]
POLICY_TEXT = (
    "SYNTHETIC FIXTURE - AU BANK INVESTMENT POLICY EXTRACT (scanned)\n\n"
    "Mandatory checks for IPO investments:\n"
    "1. Credit rating of BBB- or above (Stable outlook)\n"
    "2. Post-issue market capitalisation of at least Rs 2,000 Cr\n"
    "3. Profitable in each of the preceding 3 financial years\n"
    "4. Post-issue free float of at least 10%\n"
    "5. Bank equity holding post-issue below 1%\n"
    "6. Industry / group allotment not above Rs 50 Cr\n"
    "7. Stop-loss trigger at 5% below acquisition price\n"
)


def _text_pdf(pages: list[str], out: Path) -> None:
    doc = pymupdf.open()
    for body in pages:
        p = doc.new_page()
        if FONT.exists():
            p.insert_font(fontname="dj", fontfile=str(FONT))
            fn = "dj"
        else:
            fn, body = "helv", body.replace("₹", "Rs.")
        p.insert_textbox(pymupdf.Rect(50, 60, 545, 780), body, fontsize=11, fontname=fn)
    doc.save(out); doc.close()


def _scanned_pdf(text: str, out: Path) -> None:
    tmp = pymupdf.open()
    p = tmp.new_page()
    p.insert_textbox(pymupdf.Rect(50, 60, 545, 780), text, fontsize=13, fontname="helv")
    png = p.get_pixmap(dpi=170).tobytes("png")
    tmp.close()
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_image(pg.rect, stream=png)          # image-only page => no text layer
    doc.save(out); doc.close()


def generate(out_dir: Path) -> list[dict]:
    """Writes fixture files and returns ingestion specs (path + metadata)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    now = utcnow()
    _text_pdf(RHP_PAGES, out_dir / "Tonbo_RHP_fixture.pdf")
    _text_pdf(EXCHANGE_PAGES, out_dir / "NSE_Issue_Info_fixture.pdf")
    _text_pdf(ANCHOR_PAGES, out_dir / "Anchor_Intimation_fixture.pdf")
    _scanned_pdf(POLICY_TEXT, out_dir / "AU_Investment_Policy_scanned_fixture.pdf")
    fresh = out_dir / "Public_Snapshot_fresh_fixture.json"
    stale = out_dir / "Public_Snapshot_stale_fixture.json"
    fresh.write_text(json.dumps({"source": "NSE", "note": BANNER, "gmp_inr": 42, "retrieved_at": now.isoformat()}))
    stale.write_text(json.dumps({"source": "Chittorgarh", "note": BANNER, "gmp_inr": 55,
                                 "retrieved_at": (now - timedelta(hours=72)).isoformat()}))
    return [
        dict(path=out_dir / "Tonbo_RHP_fixture.pdf", tier=SourceTier.RHP, source_owner="Issuer/BRLM", version_date="2026-09-20"),
        dict(path=out_dir / "NSE_Issue_Info_fixture.pdf", tier=SourceTier.EXCHANGE_ISSUER_LM, source_owner="NSE", version_date="2026-09-22"),
        dict(path=out_dir / "Anchor_Intimation_fixture.pdf", tier=SourceTier.ANCHOR, source_owner="BRLM", version_date="2026-09-23"),
        dict(path=out_dir / "AU_Investment_Policy_scanned_fixture.pdf", tier=SourceTier.INVESTMENT_POLICY, source_owner="AU Bank Risk", confidentiality_level="RESTRICTED"),
        dict(path=fresh, tier=SourceTier.PUBLIC_SNAPSHOT, source_owner="NSE", retrieval_ts=now),
        dict(path=stale, tier=SourceTier.PUBLIC_SNAPSHOT, source_owner="Chittorgarh", retrieval_ts=now - timedelta(hours=72)),
    ]
