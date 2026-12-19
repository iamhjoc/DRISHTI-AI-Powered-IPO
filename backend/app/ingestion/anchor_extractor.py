"""Deterministic Anchor Intimation Letter parser and concentration/allotment analyzer."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

import pdfplumber
from pydantic import BaseModel, Field


class AnchorAllocationRow(BaseModel):
    s_no: int
    investor_name: str
    investor_category: str  # "MUTUAL_FUND" | "LIFE_INSURANCE" | "FPI_FOREIGN" | "AIF" | "OTHER"
    shares_allocated: int
    reported_pct_of_anchor: float
    allocation_price: float
    reported_amount_inr: float
    computed_allocation_value_inr: float
    computed_share_of_anchor_pct: float
    page_number: int


class AnchorBookSummary(BaseModel):
    source_file: str
    allocation_date: Optional[str] = None
    total_anchor_shares: int
    total_anchor_value_inr: float
    total_anchor_value_cr: float
    allocation_price_inr: float
    qib_anchor_share_pct: float = 60.0
    investor_count: int
    domestic_mf_shares: int
    domestic_mf_pct: float
    domestic_mf_houses: Optional[int] = None
    domestic_mf_schemes: int
    life_insurance_shares: int
    life_insurance_pct: float
    life_insurance_companies: Optional[int] = None
    life_insurance_schemes: int
    fpi_other_shares: int
    fpi_other_pct: float
    domestic_institutional_shares: int
    domestic_institutional_pct: float
    top5_concentration_pct: float
    top10_concentration_pct: float
    allocations: list[AnchorAllocationRow] = Field(default_factory=list)
    expected_25x_allotment: dict[str, Any] = Field(default_factory=dict)


def _clean_name(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _parse_int(s: str) -> int:
    return int((s or "0").replace(",", "").strip())


def _parse_float(s: str) -> float:
    return float((s or "0").replace(",", "").replace("%", "").strip())


def _is_main_anchor_header(table: list[list[str | None]]) -> bool:
    joined = " ".join(_clean_name(c or "") for row in table[:12] for c in row if c)
    return "Name of the Anchor Investor" in joined


def _is_mf_header(table: list[list[str | None]]) -> bool:
    joined = " ".join(_clean_name(c or "") for row in table[:10] for c in row if c)
    return "Name of the Mutual Fund scheme" in joined


def _is_life_ins_header(table: list[list[str | None]]) -> bool:
    joined = " ".join(_clean_name(c or "") for row in table[:10] for c in row if c)
    return "Life Insurance Company" in joined


def compute_expected_qib_allotment(
    *,
    proposed_bid_cr: float = 595.0,
    issue_price: float = 700.0,
    oversubscription_multiple: float = 25.0,
    post_issue_total_shares: int = 57_282_100,
    face_value: float = 2.0,
) -> dict[str, Any]:
    """Compute expected Bank allotment under assumed QIB oversubscription (explicitly labeled expected)."""
    expected_amt_cr = proposed_bid_cr / oversubscription_multiple
    expected_amt_inr = expected_amt_cr * 10_000_000.0
    expected_shares = expected_amt_inr / issue_price
    expected_holding_pct = (expected_shares / float(post_issue_total_shares)) * 100.0
    expected_fv_cr = (expected_shares * face_value) / 10_000_000.0
    return {
        "is_expected": True,
        "label": f"EXPECTED ({int(oversubscription_multiple)}x QIB Oversubscription Scenario)",
        "oversubscription_multiple": oversubscription_multiple,
        "proposed_bid_cr": proposed_bid_cr,
        "issue_price_inr": issue_price,
        "expected_allotment_cr": expected_amt_cr,
        "expected_shares": expected_shares,
        "expected_shares_lakhs": expected_shares / 100_000.0,
        "expected_face_value_cr": expected_fv_cr,
        "post_issue_total_shares": post_issue_total_shares,
        "expected_post_issue_bank_holding_pct": expected_holding_pct,
        "formula": "expected_allotment_cr = proposed_bid_cr / oversubscription_multiple; expected_shares = (expected_allotment_cr * 1e7) / issue_price",
    }


def parse_anchor_intimation_pdf(
    path: Path,
    *,
    post_issue_total_shares: int = 57_282_100,
    proposed_bid_cr: float = 595.0,
) -> AnchorBookSummary:
    """Extract all anchor investor rows and category/concentration metrics from Anchor Intimation Letter.pdf."""
    raw_main: list[tuple[int, str, int, float, float, float, int]] = []
    mf_names: set[str] = set()
    ins_names: set[str] = set()
    full_text_chunks: list[str] = []

    with pdfplumber.open(path) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            txt = page.extract_text() or ""
            full_text_chunks.append(txt)
            tables = page.extract_tables() or []
            for tbl in tables:
                if _is_main_anchor_header(tbl):
                    for r in tbl:
                        if not r or len(r) < 6:
                            continue
                        c0 = _clean_name(r[0] or "")
                        if re.match(r"^\d+\.$", c0):
                            raw_main.append((
                                int(c0[:-1]),
                                _clean_name(r[1] or ""),
                                _parse_int(r[2] or "0"),
                                _parse_float(r[3] or "0"),
                                _parse_float(r[4] or "0"),
                                _parse_float(r[5] or "0"),
                                page_idx,
                            ))
                elif _is_mf_header(tbl):
                    for r in tbl:
                        if not r or len(r) < 2:
                            continue
                        c0 = _clean_name(r[0] or "")
                        if re.match(r"^\d+\.$", c0):
                            mf_names.add(_norm_key(r[1] or ""))
                elif _is_life_ins_header(tbl):
                    for r in tbl:
                        if not r or len(r) < 2:
                            continue
                        c0 = _clean_name(r[0] or "")
                        if re.match(r"^\d+\.$", c0):
                            ins_names.add(_norm_key(r[1] or ""))

    full_text = "\n".join(full_text_chunks)
    m_date = re.search(r"Date:\s*([A-Za-z]+\s+\d{1,2},\s+\d{4})", full_text)
    alloc_date = m_date.group(1) if m_date else None

    m_mf_meta = re.search(r"allocated\s+to\s+(\d+)\s+domestic\s+Mutual\s+Funds.*?(\d+)\s+schemes", full_text, re.I | re.S)
    mf_houses = int(m_mf_meta.group(1)) if m_mf_meta else None

    m_ins_meta = re.search(r"allocated\s+to\s+(\d+)\s+Life\s+Insurance\s+Companies\s*\(through\s+(\d+)\s+schemes\)", full_text, re.I)
    ins_companies = int(m_ins_meta.group(1)) if m_ins_meta else None

    # Deduplicate by s_no in order
    by_sno: dict[int, tuple[int, str, int, float, float, float, int]] = {}
    for item in raw_main:
        by_sno.setdefault(item[0], item)
    ordered = [by_sno[k] for k in sorted(by_sno)]

    total_shares = sum(x[2] for x in ordered)
    total_val_inr = sum(float(x[2]) * float(x[4]) for x in ordered)
    alloc_price = ordered[0][4] if ordered else 700.0

    rows: list[AnchorAllocationRow] = []
    mf_shares = 0
    mf_count = 0
    ins_shares = 0
    ins_count = 0
    fpi_shares = 0

    for sno, name, sh, rep_pct, pr, rep_amt, pno in ordered:
        nk = _norm_key(name)
        if nk in mf_names or "MUTUAL FUND" in name.upper():
            cat = "MUTUAL_FUND"
            mf_shares += sh
            mf_count += 1
        elif nk in ins_names or "LIFE INSURANCE" in name.upper():
            cat = "LIFE_INSURANCE"
            ins_shares += sh
            ins_count += 1
        else:
            cat = "FPI_FOREIGN"
            fpi_shares += sh

        comp_val = float(sh) * float(pr)
        comp_pct = (float(sh) / float(total_shares) * 100.0) if total_shares > 0 else 0.0
        rows.append(
            AnchorAllocationRow(
                s_no=sno,
                investor_name=name,
                investor_category=cat,
                shares_allocated=sh,
                reported_pct_of_anchor=rep_pct,
                allocation_price=pr,
                reported_amount_inr=rep_amt,
                computed_allocation_value_inr=comp_val,
                computed_share_of_anchor_pct=comp_pct,
                page_number=pno,
            )
        )

    sorted_shares = sorted((r.shares_allocated for r in rows), reverse=True)
    top5_pct = (sum(sorted_shares[:5]) / float(total_shares) * 100.0) if total_shares > 0 else 0.0
    top10_pct = (sum(sorted_shares[:10]) / float(total_shares) * 100.0) if total_shares > 0 else 0.0
    dom_shares = mf_shares + ins_shares
    dom_pct = (dom_shares / float(total_shares) * 100.0) if total_shares > 0 else 0.0
    mf_pct = (mf_shares / float(total_shares) * 100.0) if total_shares > 0 else 0.0
    ins_pct = (ins_shares / float(total_shares) * 100.0) if total_shares > 0 else 0.0
    fpi_pct = (fpi_shares / float(total_shares) * 100.0) if total_shares > 0 else 0.0

    exp_25x = compute_expected_qib_allotment(
        proposed_bid_cr=proposed_bid_cr,
        issue_price=alloc_price,
        oversubscription_multiple=25.0,
        post_issue_total_shares=post_issue_total_shares,
        face_value=2.0,
    )

    return AnchorBookSummary(
        source_file=path.name,
        allocation_date=alloc_date,
        total_anchor_shares=total_shares,
        total_anchor_value_inr=total_val_inr,
        total_anchor_value_cr=total_val_inr / 10_000_000.0,
        allocation_price_inr=alloc_price,
        qib_anchor_share_pct=60.0,
        investor_count=len(rows),
        domestic_mf_shares=mf_shares,
        domestic_mf_pct=mf_pct,
        domestic_mf_houses=mf_houses,
        domestic_mf_schemes=mf_count,
        life_insurance_shares=ins_shares,
        life_insurance_pct=ins_pct,
        life_insurance_companies=ins_companies,
        life_insurance_schemes=ins_count,
        fpi_other_shares=fpi_shares,
        fpi_other_pct=fpi_pct,
        domestic_institutional_shares=dom_shares,
        domestic_institutional_pct=dom_pct,
        top5_concentration_pct=top5_pct,
        top10_concentration_pct=top10_pct,
        allocations=rows,
        expected_25x_allotment=exp_25x,
    )
