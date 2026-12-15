"""IPO Working (.xlsx) Builder using openpyxl with live Excel formulas and provenance color-coding.

Exact 8 required sheets:
1. Executive_Dashboard
2. Extracted_Data
3. Financial_Analysis
4. Valuation_Peers
5. Anchor_Allocation
6. Policy_Compliance_Limits
7. Sources_Lineage
8. Exceptions_Audit
"""
from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..core.enums import ClaimStatus, PolicyResult
from .bundle import CaseDeliverableBundle, format_citations_inline

# Institutional AU Bank DCM styling palette
NAVY_HEADER_FILL = PatternFill("solid", fgColor="1E3A5F")
SUBHEADER_FILL = PatternFill("solid", fgColor="334E68")
SECTION_FILL = PatternFill("solid", fgColor="E2E8F0")
WARNING_FILL = PatternFill("solid", fgColor="FEF2F2")

PROVENANCE_FILLS = {
    "EXTRACTED": PatternFill("solid", fgColor="DBEAFE"),       # Soft Blue
    "CALCULATED": PatternFill("solid", fgColor="DCFCE7"),      # Soft Green
    "OVERRIDE": PatternFill("solid", fgColor="FEF3C7"),        # Soft Amber
    "MANUAL_REVIEW": PatternFill("solid", fgColor="FEE2E2"),   # Soft Rose/Red
    "ESCALATED": PatternFill("solid", fgColor="FEE2E2"),
    "MISSING_FIELD": PatternFill("solid", fgColor="FEE2E2"),
    "FAIL": PatternFill("solid", fgColor="FEE2E2"),
    "PASS": PatternFill("solid", fgColor="DCFCE7"),
    "CONDITIONAL": PatternFill("solid", fgColor="FEF3C7"),
}

FONT_TITLE = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
FONT_SUBTITLE = Font(name="Calibri", size=11, bold=True, color="1E3A5F")
FONT_TH = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
FONT_BODY = Font(name="Calibri", size=10, color="1E293B")
FONT_BOLD = Font(name="Calibri", size=10, bold=True, color="0F172A")
FONT_FORMULA = Font(name="Calibri", size=10, bold=True, color="166534")
FONT_WARN = Font(name="Calibri", size=10, bold=True, color="991B1B")

THIN_SIDE = Side(style="thin", color="CBD5E1")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)

REQUIRED_SHEETS = (
    "Executive_Dashboard",
    "Extracted_Data",
    "Financial_Analysis",
    "Valuation_Peers",
    "Anchor_Allocation",
    "Policy_Compliance_Limits",
    "Sources_Lineage",
    "Exceptions_Audit",
)


def _style_cell(cell, *, font=FONT_BODY, fill=None, num_format=None, align="left", wrap=True):
    cell.font = font
    if fill is not None:
        cell.fill = fill
    if num_format is not None:
        cell.number_format = num_format
    cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap)
    cell.border = CELL_BORDER


def _banner(ws, title: str, bundle: CaseDeliverableBundle, max_col: int = 8) -> int:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    c1 = ws.cell(1, 1, f"DRISHTI — {title} | {bundle.issuer} (v{bundle.version})")
    _style_cell(c1, font=FONT_TITLE, fill=NAVY_HEADER_FILL, align="left")
    ws.row_dimensions[1].height = 28

    row = 2
    if bundle.is_synthetic_fixture:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
        cw = ws.cell(2, 1, "SYNTHETIC FIXTURE WARNING: Illustrative test figures only — not from actual RHP.")
        _style_cell(cw, font=FONT_WARN, fill=WARNING_FILL, align="left")
        ws.row_dimensions[2].height = 20
        row = 3
    return row


def _write_table_header(ws, row: int, headers: list[str]) -> int:
    for idx, h in enumerate(headers, start=1):
        c = ws.cell(row, idx, h)
        _style_cell(c, font=FONT_TH, fill=SUBHEADER_FILL, align="center")
    ws.row_dimensions[row].height = 22
    return row + 1


def _num_or_na(val: Optional[float]) -> Any:
    return float(val) if val is not None else "N/A"


def _autofit(ws, min_w: int = 12, max_w: int = 46) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        longest = min_w
        for cell in col:
            if cell.row == 1:
                continue
            v = str(cell.value or "")
            if v.startswith("="):
                longest = max(longest, 14)
            else:
                for line in v.splitlines() or [""]:
                    longest = max(longest, min(max_w, len(line) + 3))
        ws.column_dimensions[col_letter].width = min(max_w, max(min_w, longest))


def _build_extracted_sheet(ws, bundle: CaseDeliverableBundle) -> dict[str, str]:
    """Populate Extracted_Data and return key cell coordinates for cross-sheet links."""
    row = _banner(ws, "Extracted Data & Issue Parameters (Tier-Resolved)", bundle, max_col=11)
    refs: dict[str, str] = {}

    # Issue Parameters summary block with live Offer Total formula
    ws.cell(row, 1, "Key Issue Parameters (Verified / Overridden)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Parameter", "Value", "Unit", "Provenance", "Notes"])

    param_specs = [
        ("price_band_floor", "Price Band Floor", "INR/share", "#,##0.00"),
        ("price_band_cap", "Price Band Cap", "INR/share", "#,##0.00"),
        ("fresh_issue_size_mn", "Fresh Issue Size", "INR mn", "#,##0.00"),
        ("ofs_size_mn", "Offer for Sale (OFS)", "INR mn", "#,##0.00"),
        ("lot_size", "Minimum Bid Lot Size", "Shares", "#,##0"),
        ("face_value", "Face Value", "INR/share", "#,##0.00"),
    ]
    for key, label, unit, fmt in param_specs:
        val, prov = bundle.issue_params.get(key, (None, "MISSING_FIELD"))
        ws.cell(row, 1, label)
        _style_cell(ws.cell(row, 1), font=FONT_BOLD)
        vc = ws.cell(row, 2, _num_or_na(val))
        _style_cell(vc, font=FONT_BOLD, fill=PROVENANCE_FILLS.get(prov), num_format=fmt if val is not None else None, align="right")
        refs[key] = f"'Extracted_Data'!B{row}"
        _style_cell(ws.cell(row, 3, unit))
        _style_cell(ws.cell(row, 4, prov), font=FONT_BOLD, fill=PROVENANCE_FILLS.get(prov), align="center")
        _style_cell(ws.cell(row, 5, "Human Override applied" if prov == "OVERRIDE" else ("Mandatory field missing" if val is None else "Tier-resolved verified fact")))
        row += 1

    # Total Issue Size (live Excel SUM formula)
    fresh_ref = refs["fresh_issue_size_mn"].split("!")[1]
    ofs_ref = refs["ofs_size_mn"].split("!")[1]
    ws.cell(row, 1, "Total Offer Size (Fresh + OFS)")
    _style_cell(ws.cell(row, 1), font=FONT_BOLD)
    tot_cell = ws.cell(row, 2, f'=IF(OR({fresh_ref}="N/A",{ofs_ref}="N/A"),"N/A",SUM({fresh_ref},{ofs_ref}))')
    _style_cell(tot_cell, font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right")
    refs["total_issue_size_mn"] = f"'Extracted_Data'!B{row}"
    _style_cell(ws.cell(row, 3, "INR mn"))
    _style_cell(ws.cell(row, 4, "CALCULATED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="center")
    _style_cell(ws.cell(row, 5, "Live Excel SUM formula"))
    row += 1

    # Minimum Retail Bid at Cap (live multiplication formula)
    lot_ref = refs["lot_size"].split("!")[1]
    cap_ref = refs["price_band_cap"].split("!")[1]
    ws.cell(row, 1, "Minimum Retail Bid (1 Lot @ Cap)")
    _style_cell(ws.cell(row, 1), font=FONT_BOLD)
    bid_cell = ws.cell(row, 2, f'=IF(OR({lot_ref}="N/A",{cap_ref}="N/A"),"N/A",{lot_ref}*{cap_ref})')
    _style_cell(bid_cell, font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right")
    refs["min_bid_cap"] = f"'Extracted_Data'!B{row}"
    _style_cell(ws.cell(row, 3, "INR"))
    _style_cell(ws.cell(row, 4, "CALCULATED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="center")
    _style_cell(ws.cell(row, 5, "Live Excel formula: lot_size * price_band_cap"))
    row += 2

    # Full Extracted Fact Registry + Missing Fields
    ws.cell(row, 1, "All Extracted Facts & Missing Mandatory Fields").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Field", "Period", "Value", "Unit", "Provenance", "Source Tier", "Source File", "Page", "Section", "Confidence", "Raw Excerpt"],
    )
    fact_start = row
    for f in bundle.facts:
        prov = "OVERRIDE" if f["field"] in bundle.override_by_field else f.get("provenance", "EXTRACTED")
        val = bundle.override_by_field[f["field"]]["new_value"] if f["field"] in bundle.override_by_field else f["value"]
        if isinstance(val, (dict, list)):
            val = json.dumps(val)
        vals = [
            f["field"], f["period"] or "N/A", val, f["unit"] or "N/A", prov,
            f["source_tier"], f["source_file"], f["page_number"] or "N/A",
            f["section_id"] or "N/A", round(f["confidence"], 3), f["raw_excerpt"],
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row, ci, v)
            fill = PROVENANCE_FILLS.get(prov) if ci in (3, 5) else None
            _style_cell(c, fill=fill, align="right" if isinstance(v, (int, float)) and not isinstance(v, bool) else "left")
        row += 1

    for mf in bundle.missing_fields:
        vals = [mf, "N/A", "N/A", "N/A", "MISSING_FIELD", "N/A", "Not in ingested docs", "N/A", "N/A", 0.0, "Flagged in Exception Register — not fabricated"]
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row, ci, v)
            _style_cell(c, font=FONT_WARN if ci in (1, 3, 5) else FONT_BODY, fill=PROVENANCE_FILLS["MISSING_FIELD"] if ci in (3, 5) else None)
        row += 1

    fact_end = max(fact_start, row - 1)
    row += 1
    ws.cell(row, 1, "Total Rows Tracked (Formula)")
    _style_cell(ws.cell(row, 1), font=FONT_BOLD)
    cnt_cell = ws.cell(row, 2, f"=COUNTA(A{fact_start}:A{fact_end})" if bundle.facts or bundle.missing_fields else 0)
    _style_cell(cnt_cell, font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], align="right")

    _autofit(ws)
    return refs


def _build_financial_sheet(ws, bundle: CaseDeliverableBundle) -> dict[str, str]:
    """Populate Financial_Analysis with live Excel growth, margin, leverage & OCF formulas."""
    row = _banner(ws, "Restated Financial Analysis (Live Excel Formulas)", bundle, max_col=8)
    refs: dict[str, str] = {}
    periods = bundle.financial_periods

    if not periods:
        ws.cell(row, 1, "No verified restated financial periods available (N/A — MISSING_FIELD).").font = FONT_WARN
        _style_cell(ws.cell(row, 1), font=FONT_WARN, fill=PROVENANCE_FILLS["MISSING_FIELD"])
        _autofit(ws)
        return refs

    ws.cell(row, 1, "Restated P&L, Balance Sheet & Cash Flow Summary (INR mn)").font = FONT_SUBTITLE
    row += 1
    headers = ["Line Item", "Unit", "Provenance"] + [p.period for p in periods]
    row = _write_table_header(ws, row, headers)

    input_rows_spec = [
        ("months", "Period Duration", "Months", "0", lambda p: p.months),
        ("revenue", "Revenue from Operations", "INR mn", "#,##0.00", lambda p: p.revenue),
        ("ebitda", "EBITDA", "INR mn", "#,##0.00", lambda p: p.ebitda),
        ("ebit", "EBIT", "INR mn", "#,##0.00", lambda p: p.ebit),
        ("pat", "Profit After Tax (PAT)", "INR mn", "#,##0.00", lambda p: p.pat),
        ("ocf", "Operating Cash Flow (OCF)", "INR mn", "#,##0.00", lambda p: p.operating_cash_flow),
        ("debt", "Total Debt", "INR mn", "#,##0.00", lambda p: p.total_debt),
        ("cash", "Cash & Equivalents", "INR mn", "#,##0.00", lambda p: p.cash_and_equivalents),
        ("equity", "Shareholders Equity", "INR mn", "#,##0.00", lambda p: p.shareholders_equity),
    ]

    row_map: dict[str, int] = {}
    for key, label, unit, fmt, getter in input_rows_spec:
        row_map[key] = row
        _style_cell(ws.cell(row, 1, label), font=FONT_BOLD)
        _style_cell(ws.cell(row, 2, unit), align="center")
        has_ovr = key in bundle.override_by_field or (key == "revenue" and "revenue_from_operations" in bundle.override_by_field)
        prov = "OVERRIDE" if has_ovr else "EXTRACTED"
        _style_cell(ws.cell(row, 3, prov), font=FONT_BOLD, fill=PROVENANCE_FILLS[prov], align="center")
        for idx, p in enumerate(periods):
            col = 4 + idx
            val = getter(p)
            cell = ws.cell(row, col, _num_or_na(val))
            c_prov = prov if val is not None else "MISSING_FIELD"
            _style_cell(cell, fill=PROVENANCE_FILLS[c_prov], num_format=fmt if val is not None else None, align="right")
        row += 1

    last_col_letter = get_column_letter(3 + len(periods))
    first_col_letter = get_column_letter(4)
    refs["latest_period"] = periods[-1].period
    refs["latest_revenue"] = f"'Financial_Analysis'!{last_col_letter}{row_map['revenue']}"
    refs["latest_pat"] = f"'Financial_Analysis'!{last_col_letter}{row_map['pat']}"
    refs["latest_ebitda"] = f"'Financial_Analysis'!{last_col_letter}{row_map['ebitda']}"

    # Derived rows with live Excel formulas
    ws.cell(row, 1, "Calculated Financial Ratios & Margins (Live Formulas)").font = FONT_SUBTITLE
    ws.cell(row, 1).fill = SECTION_FILL
    row += 1

    rev_r = row_map["revenue"]
    ebitda_r = row_map["ebitda"]
    pat_r = row_map["pat"]
    ocf_r = row_map["ocf"]
    debt_r = row_map["debt"]
    cash_r = row_map["cash"]
    eq_r = row_map["equity"]

    def _add_formula_row(label: str, unit: str, fmt: str, formula_fn, ref_key: str | None = None):
        nonlocal row
        _style_cell(ws.cell(row, 1, label), font=FONT_BOLD)
        _style_cell(ws.cell(row, 2, unit), align="center")
        _style_cell(ws.cell(row, 3, "CALCULATED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="center")
        for idx in range(len(periods)):
            col = 4 + idx
            col_l = get_column_letter(col)
            prev_l = get_column_letter(col - 1) if idx > 0 else None
            expr = formula_fn(idx, col_l, prev_l)
            c = ws.cell(row, col, expr)
            _style_cell(c, font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format=fmt, align="right")
        if ref_key:
            refs[ref_key] = f"'Financial_Analysis'!{last_col_letter}{row}"
        row += 1

    _add_formula_row(
        "Revenue YoY Growth (%)", "%", "0.00",
        lambda idx, cl, pl: "N/A" if idx == 0 else f'=IF(OR({pl}{rev_r}="N/A",{cl}{rev_r}="N/A",{pl}{rev_r}=0),"N/A",({cl}{rev_r}-{pl}{rev_r})/{pl}{rev_r}*100)',
        ref_key="latest_rev_growth",
    )
    _add_formula_row(
        "EBITDA Margin (%)", "%", "0.00",
        lambda idx, cl, pl: f'=IF(OR({cl}{rev_r}="N/A",{cl}{ebitda_r}="N/A",{cl}{rev_r}=0),"N/A",{cl}{ebitda_r}/{cl}{rev_r}*100)',
        ref_key="latest_ebitda_margin",
    )
    _add_formula_row(
        "PAT Margin (%)", "%", "0.00",
        lambda idx, cl, pl: f'=IF(OR({cl}{rev_r}="N/A",{cl}{pat_r}="N/A",{cl}{rev_r}=0),"N/A",{cl}{pat_r}/{cl}{rev_r}*100)',
        ref_key="latest_pat_margin",
    )
    _add_formula_row(
        "Return on Equity — ROE (%)", "%", "0.00",
        lambda idx, cl, pl: f'=IF(OR({cl}{pat_r}="N/A",{cl}{eq_r}="N/A",{cl}{eq_r}<=0),"N/A",{cl}{pat_r}/{cl}{eq_r}*100)',
    )
    _add_formula_row(
        "Net Debt", "INR mn", "#,##0.00",
        lambda idx, cl, pl: f'=IF(OR({cl}{debt_r}="N/A",{cl}{cash_r}="N/A"),"N/A",{cl}{debt_r}-{cl}{cash_r})',
    )
    _add_formula_row(
        "Total Debt / Equity (x)", "x", "0.00",
        lambda idx, cl, pl: f'=IF(OR({cl}{debt_r}="N/A",{cl}{eq_r}="N/A",{cl}{eq_r}<=0),"N/A",{cl}{debt_r}/{cl}{eq_r})',
    )
    _add_formula_row(
        "OCF / PAT Conversion (%)", "%", "0.00",
        lambda idx, cl, pl: f'=IF(OR({cl}{ocf_r}="N/A",{cl}{pat_r}="N/A",{cl}{pat_r}<=0),"N/A",{cl}{ocf_r}/{cl}{pat_r}*100)',
    )

    if len(periods) >= 2:
        _style_cell(ws.cell(row, 1, f"Revenue CAGR ({periods[0].period} -> {periods[-1].period})"), font=FONT_BOLD)
        _style_cell(ws.cell(row, 2, "%"), align="center")
        _style_cell(ws.cell(row, 3, "CALCULATED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="center")
        n_years = len(periods) - 1
        cagr_formula = (
            f'=IF(OR({first_col_letter}{rev_r}="N/A",{last_col_letter}{rev_r}="N/A",'
            f'{first_col_letter}{rev_r}<=0),"N/A",(({last_col_letter}{rev_r}/{first_col_letter}{rev_r})^(1/{n_years})-1)*100)'
        )
        _style_cell(ws.cell(row, 4, cagr_formula), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
        refs["revenue_cagr"] = f"'Financial_Analysis'!D{row}"
        row += 2

    # Engine Flags & Verified Financial Claims
    if bundle.financial_report:
        ws.cell(row, 1, "Deterministic Engine Flags & Verified Financial Claims").font = FONT_SUBTITLE
        row += 1
        _style_cell(ws.cell(row, 1, "Engine Edge-Case Flags"), font=FONT_BOLD)
        flags_txt = ", ".join(bundle.financial_report.all_flags) if bundle.financial_report.all_flags else "None"
        _style_cell(ws.cell(row, 2, flags_txt))
        row += 2

    _autofit(ws)
    return refs


def _build_valuation_sheet(ws, bundle: CaseDeliverableBundle) -> dict[str, str]:
    """Populate Valuation_Peers with live IPO multiple, peer stats, and sensitivity formulas."""
    row = _banner(ws, "Valuation & Peer Multiples (Live Excel Formulas)", bundle, max_col=7)
    refs: dict[str, str] = {}
    vi = bundle.valuation_inputs

    if vi is None:
        ws.cell(row, 1, "Verified valuation inputs unavailable (N/A — MISSING_FIELD).").font = FONT_WARN
        _style_cell(ws.cell(row, 1), font=FONT_WARN, fill=PROVENANCE_FILLS["MISSING_FIELD"])
        _autofit(ws)
        return refs

    ws.cell(row, 1, "IPO Valuation Summary: Floor vs Cap Price").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Metric", "Unit", "Provenance", "Floor Price", "Cap Price", "Formula / Notes"])

    # Input rows
    val_inputs_rows = [
        ("price", "Issue Price per Share", "INR", "#,##0.00", vi.price_floor, vi.price_cap),
        ("pre_shares", "Pre-Issue Equity Shares", "mn", "#,##0.00", vi.pre_issue_shares_mn, vi.pre_issue_shares_mn),
        ("fresh", "Fresh Issue Size", "INR mn", "#,##0.00", vi.fresh_issue_size_mn, vi.fresh_issue_size_mn),
        ("debt", "Total Debt", "INR mn", "#,##0.00", vi.total_debt_mn, vi.total_debt_mn),
        ("cash", "Cash & Equivalents", "INR mn", "#,##0.00", vi.cash_mn, vi.cash_mn),
        ("pat", f"PAT ({vi.financial_period})", "INR mn", "#,##0.00", vi.pat_mn, vi.pat_mn),
        ("ebitda", f"EBITDA ({vi.financial_period})", "INR mn", "#,##0.00", vi.ebitda_mn, vi.ebitda_mn),
        ("pre_nw", "Pre-Issue Net Worth", "INR mn", "#,##0.00", vi.pre_issue_net_worth_mn, vi.pre_issue_net_worth_mn),
    ]
    rmap: dict[str, int] = {}
    for key, label, unit, fmt, fv, cv in val_inputs_rows:
        rmap[key] = row
        _style_cell(ws.cell(row, 1, label), font=FONT_BOLD)
        _style_cell(ws.cell(row, 2, unit), align="center")
        prov = "OVERRIDE" if key in bundle.override_by_field else "EXTRACTED"
        _style_cell(ws.cell(row, 3, prov), font=FONT_BOLD, fill=PROVENANCE_FILLS[prov], align="center")
        for col, v in ((4, fv), (5, cv)):
            c = ws.cell(row, col, _num_or_na(v))
            _style_cell(c, fill=PROVENANCE_FILLS[prov if v is not None else "MISSING_FIELD"], num_format=fmt if v is not None else None, align="right")
        _style_cell(ws.cell(row, 6, "Verified engine input"))
        row += 1

    def _calc_val_row(key: str, label: str, unit: str, fmt: str, f_fn, note: str):
        nonlocal row
        rmap[key] = row
        _style_cell(ws.cell(row, 1, label), font=FONT_BOLD)
        _style_cell(ws.cell(row, 2, unit), align="center")
        _style_cell(ws.cell(row, 3, "CALCULATED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="center")
        for col, col_l in ((4, "D"), (5, "E")):
            c = ws.cell(row, col, f_fn(col_l))
            _style_cell(c, font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format=fmt, align="right")
        _style_cell(ws.cell(row, 6, note))
        row += 1

    pr, ps, fr = rmap["price"], rmap["pre_shares"], rmap["fresh"]
    dr, cr, pat_r, eb_r, nw_r = rmap["debt"], rmap["cash"], rmap["pat"], rmap["ebitda"], rmap["pre_nw"]

    _calc_val_row(
        "fresh_shares", "Fresh Issue Shares", "mn", "#,##0.000",
        lambda c: f'=IF(OR({c}{fr}="N/A",{c}{pr}="N/A",{c}{pr}<=0),"N/A",{c}{fr}/{c}{pr})',
        "Fresh Issue Size / Price",
    )
    fs_r = rmap["fresh_shares"]
    _calc_val_row(
        "post_shares", "Post-Issue Total Shares", "mn", "#,##0.000",
        lambda c: f'=IF(OR({c}{ps}="N/A",{c}{fs_r}="N/A"),"N/A",{c}{ps}+{c}{fs_r})',
        "Pre-Issue Shares + Fresh Shares",
    )
    sh_r = rmap["post_shares"]
    _calc_val_row(
        "mc_mn", "Implied Post-Issue Market Cap", "INR mn", "#,##0.00",
        lambda c: f'=IF(OR({c}{pr}="N/A",{c}{sh_r}="N/A"),"N/A",{c}{pr}*{c}{sh_r})',
        "Price * Post-Issue Shares",
    )
    mc_mn_r = rmap["mc_mn"]
    _calc_val_row(
        "mc_cr", "Implied Post-Issue Market Cap", "INR Cr", "#,##0.00",
        lambda c: f'=IF({c}{mc_mn_r}="N/A","N/A",{c}{mc_mn_r}/10)',
        "Market Cap (INR mn) / 10",
    )
    _calc_val_row(
        "ev_mn", "Implied Enterprise Value (EV)", "INR mn", "#,##0.00",
        lambda c: f'=IF(OR({c}{mc_mn_r}="N/A",{c}{dr}="N/A",{c}{cr}="N/A"),"N/A",{c}{mc_mn_r}+{c}{dr}-{c}{cr})',
        "Market Cap + Debt - Cash",
    )
    ev_r = rmap["ev_mn"]
    _calc_val_row(
        "post_nw", "Post-Issue Net Worth", "INR mn", "#,##0.00",
        lambda c: f'=IF(OR({c}{nw_r}="N/A",{c}{fr}="N/A"),"N/A",{c}{nw_r}+{c}{fr})',
        "Pre-Issue Net Worth + Fresh Issue",
    )
    pnw_r = rmap["post_nw"]
    _calc_val_row(
        "pe", "Implied P/E Multiple", "x", "0.00",
        lambda c: f'=IF(OR({c}{mc_mn_r}="N/A",{c}{pat_r}="N/A",{c}{pat_r}<=0),"N/A",{c}{mc_mn_r}/{c}{pat_r})',
        "Market Cap / PAT",
    )
    _calc_val_row(
        "pb", "Implied P/B Multiple", "x", "0.00",
        lambda c: f'=IF(OR({c}{mc_mn_r}="N/A",{c}{pnw_r}="N/A",{c}{pnw_r}<=0),"N/A",{c}{mc_mn_r}/{c}{pnw_r})',
        "Market Cap / Post-Issue Net Worth",
    )
    _calc_val_row(
        "ev_ebitda", "Implied EV/EBITDA Multiple", "x", "0.00",
        lambda c: f'=IF(OR({c}{ev_r}="N/A",{c}{eb_r}="N/A",{c}{eb_r}<=0),"N/A",{c}{ev_r}/{c}{eb_r})',
        "EV / EBITDA",
    )

    refs["cap_mc_cr"] = f"'Valuation_Peers'!E{rmap['mc_cr']}"
    refs["cap_pe"] = f"'Valuation_Peers'!E{rmap['pe']}"
    refs["cap_ev_ebitda"] = f"'Valuation_Peers'!E{rmap['ev_ebitda']}"

    row += 1

    # Peer Comparison Table with live AVERAGE / MEDIAN formulas
    ws.cell(row, 1, "Peer Comparison Multiples (Live AVERAGE & MEDIAN Formulas)").font = FONT_SUBTITLE
    row += 1
    if vi.peers:
        row = _write_table_header(ws, row, ["Peer Company", "Peer Group", "Provenance", "P/E (x)", "P/B (x)", "EV/EBITDA (x)"])
        narrow_rows: list[int] = []
        broad_rows: list[int] = []
        for peer in sorted(vi.peers, key=lambda x: (x.peer_group != "narrow", x.name)):
            _style_cell(ws.cell(row, 1, peer.name), font=FONT_BOLD)
            _style_cell(ws.cell(row, 2, peer.peer_group), align="center")
            _style_cell(ws.cell(row, 3, "EXTRACTED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["EXTRACTED"], align="center")
            for ci, v in ((4, peer.pe), (5, peer.pb), (6, peer.ev_ebitda)):
                _style_cell(ws.cell(row, ci, _num_or_na(v)), fill=PROVENANCE_FILLS["EXTRACTED"], num_format="0.00", align="right")
            if peer.peer_group == "narrow":
                narrow_rows.append(row)
            else:
                broad_rows.append(row)
            row += 1

        narrow_med_pe_cell = None
        if narrow_rows:
            r1, r2 = min(narrow_rows), max(narrow_rows)
            for stat_name, fn in (("Narrow Peer Mean", "AVERAGE"), ("Narrow Peer Median", "MEDIAN")):
                _style_cell(ws.cell(row, 1, stat_name), font=FONT_BOLD)
                _style_cell(ws.cell(row, 2, "narrow"), align="center")
                _style_cell(ws.cell(row, 3, "CALCULATED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="center")
                for ci in (4, 5, 6):
                    cl = get_column_letter(ci)
                    _style_cell(ws.cell(row, ci, f"={fn}({cl}{r1}:{cl}{r2})"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
                if fn == "MEDIAN":
                    narrow_med_pe_cell = f"D{row}"
                    narrow_med_ev_cell = f"F{row}"
                row += 1

        if broad_rows:
            r1, r2 = min(broad_rows), max(broad_rows)
            for stat_name, fn in (("Broad Peer Mean", "AVERAGE"), ("Broad Peer Median", "MEDIAN")):
                _style_cell(ws.cell(row, 1, stat_name), font=FONT_BOLD)
                _style_cell(ws.cell(row, 2, "broad"), align="center")
                _style_cell(ws.cell(row, 3, "CALCULATED"), font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="center")
                for ci in (4, 5, 6):
                    cl = get_column_letter(ci)
                    _style_cell(ws.cell(row, ci, f"={fn}({cl}{r1}:{cl}{r2})"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
                row += 1

        # Implied Fair Value & Bull/Base/Bear Sensitivity (live formulas)
        if narrow_med_pe_cell is not None:
            row += 1
            ws.cell(row, 1, "Peer-Implied Fair Value & Bull/Base/Bear Sensitivity (Live Formulas)").font = FONT_SUBTITLE
            row += 1
            row = _write_table_header(
                ws, row,
                ["Scenario", "Multiple Factor", "Earnings Factor", "Applied P/E (x)", "Implied Share Price (INR)", "Upside / (Downside) vs Cap (%)"],
            )
            scenarios = [("Bear", 0.80, 0.90), ("Base", 1.00, 1.00), ("Bull", 1.15, 1.10)]
            for s_name, m_mult, e_mult in scenarios:
                _style_cell(ws.cell(row, 1, f"{s_name} (Narrow P/E)"), font=FONT_BOLD)
                _style_cell(ws.cell(row, 2, m_mult), num_format="0.00", align="right")
                _style_cell(ws.cell(row, 3, e_mult), num_format="0.00", align="right")
                _style_cell(ws.cell(row, 4, f"={narrow_med_pe_cell}*B{row}"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
                _style_cell(
                    ws.cell(row, 5, f'=IF(OR(E{pat_r}="N/A",E{sh_r}="N/A",E{sh_r}<=0),"N/A",(D{row}*(E{pat_r}*C{row}))/E{sh_r})'),
                    font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right",
                )
                _style_cell(
                    ws.cell(row, 6, f'=IF(OR(E{row}="N/A",E{pr}="N/A",E{pr}<=0),"N/A",(E{row}-E{pr})/E{pr}*100)'),
                    font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right",
                )
                if s_name == "Base":
                    refs["narrow_pe_implied_price"] = f"'Valuation_Peers'!E{row}"
                row += 1

            # EV/EBITDA Implied Fair Value (Base)
            _style_cell(ws.cell(row, 1, "Base (Narrow EV/EBITDA)"), font=FONT_BOLD)
            _style_cell(ws.cell(row, 2, 1.0), num_format="0.00", align="right")
            _style_cell(ws.cell(row, 3, 1.0), num_format="0.00", align="right")
            _style_cell(ws.cell(row, 4, f"={narrow_med_ev_cell}"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
            _style_cell(
                ws.cell(row, 5, f'=IF(OR(E{eb_r}="N/A",E{sh_r}="N/A",E{sh_r}<=0),"N/A",((D{row}*E{eb_r})-E{dr}+E{cr})/E{sh_r})'),
                font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right",
            )
            _style_cell(
                ws.cell(row, 6, f'=IF(OR(E{row}="N/A",E{pr}="N/A",E{pr}<=0),"N/A",(E{row}-E{pr})/E{pr}*100)'),
                font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right",
            )
    else:
        _style_cell(ws.cell(row, 1, "No peer multiples ingested (N/A — MISSING_FIELD)."), font=FONT_WARN, fill=PROVENANCE_FILLS["MISSING_FIELD"])

    _autofit(ws)
    return refs


def _build_anchor_sheet(ws, bundle: CaseDeliverableBundle) -> None:
    """Populate Anchor_Allocation with verified anchor facts/docs and missing-table notice."""
    row = _banner(ws, "Anchor Investor Allocation Assessment", bundle, max_col=6)
    timing, prov = bundle.anchor_info.get("timing", (None, "MISSING_FIELD"))

    ws.cell(row, 1, "Anchor Filing Metadata").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Attribute", "Value", "Provenance", "Source Document"])
    _style_cell(ws.cell(row, 1, "Anchor Allocation Timing"), font=FONT_BOLD)
    _style_cell(ws.cell(row, 2, timing or "N/A"), fill=PROVENANCE_FILLS.get(prov))
    _style_cell(ws.cell(row, 3, prov), font=FONT_BOLD, fill=PROVENANCE_FILLS.get(prov), align="center")
    anc_docs = bundle.anchor_info.get("documents", [])
    _style_cell(ws.cell(row, 4, ", ".join(d["filename"] for d in anc_docs) if anc_docs else "N/A"))
    row += 2

    ws.cell(row, 1, "Investor-Wise Anchor Allocation Table").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Investor Name", "Category", "Shares Allotted", "Amount (INR mn)", "% of Anchor Book", "Provenance"])
    allocs = bundle.anchor_info.get("allocations", [])
    if allocs:
        start_r = row
        for a in allocs:
            _style_cell(ws.cell(row, 1, a["investor"]), font=FONT_BOLD)
            _style_cell(ws.cell(row, 2, a.get("category", "QIB")))
            _style_cell(ws.cell(row, 3, a.get("shares", "N/A")), num_format="#,##0", align="right")
            _style_cell(ws.cell(row, 4, a.get("amount_mn", "N/A")), num_format="#,##0.00", align="right")
            _style_cell(ws.cell(row, 5, f"=IF(SUM($D${start_r}:$D${start_r + len(allocs) - 1})=0,0,D{row}/SUM($D${start_r}:$D${start_r + len(allocs) - 1})*100)"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
            _style_cell(ws.cell(row, 6, "EXTRACTED"), fill=PROVENANCE_FILLS["EXTRACTED"], align="center")
            row += 1
        end_r = row - 1
        _style_cell(ws.cell(row, 1, "Total Anchor Book"), font=FONT_BOLD)
        _style_cell(ws.cell(row, 3, f"=SUM(C{start_r}:C{end_r})"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0", align="right")
        _style_cell(ws.cell(row, 4, f"=SUM(D{start_r}:D{end_r})"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right")
        _style_cell(ws.cell(row, 5, f"=SUM(E{start_r}:E{end_r})"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
    else:
        _style_cell(ws.cell(row, 1, "N/A (Granular investor allocation schedule not yet published in fixture)"), font=FONT_WARN, fill=PROVENANCE_FILLS["MISSING_FIELD"])
        _style_cell(ws.cell(row, 4, "N/A"), fill=PROVENANCE_FILLS["MISSING_FIELD"], align="right")
        _style_cell(ws.cell(row, 5, "N/A"), fill=PROVENANCE_FILLS["MISSING_FIELD"], align="right")
        _style_cell(ws.cell(row, 6, "MISSING_FIELD"), font=FONT_WARN, fill=PROVENANCE_FILLS["MISSING_FIELD"], align="center")

    _autofit(ws)


def _build_policy_sheet(ws, bundle: CaseDeliverableBundle) -> dict[str, str]:
    """Populate Policy_Compliance_Limits with 7 rules, OCR MANUAL_REVIEW gate, and live exposure formulas."""
    row = _banner(ws, "AU Bank Policy Compliance & Exposure Limits", bundle, max_col=11)
    refs: dict[str, str] = {}
    pr = bundle.policy_report

    if pr is None:
        ws.cell(row, 1, "No policy evaluation or Investment Policy artifact present (MANUAL_REVIEW).").font = FONT_WARN
        _style_cell(ws.cell(row, 1), font=FONT_WARN, fill=PROVENANCE_FILLS["MANUAL_REVIEW"])
        _autofit(ws)
        return refs

    ws.cell(row, 1, "7 Mandatory AU Bank DCM Policy Checks").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Rule #", "Rule ID", "Rule Title", "Clause Citation", "Threshold", "Observed", "OCR Gated", "Human Confirmed", "Status", "Provenance", "Rationale / Details"],
    )
    rule_start = row
    for r in pr.rules:
        st_val = r.status.value
        prov = "OVERRIDE" if r.human_confirmed else ("MANUAL_REVIEW" if st_val == PolicyResult.MANUAL_REVIEW.value else "EXTRACTED")
        vals = [
            r.rule_number, r.rule_id, r.title, r.clause_citation, r.threshold_display,
            r.observed_display, "YES" if r.ocr_gated else "NO",
            "YES" if r.human_confirmed else "NO", st_val, prov, r.reason,
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row, ci, v)
            fill = PROVENANCE_FILLS.get(st_val) if ci == 9 else (PROVENANCE_FILLS.get(prov) if ci == 10 else None)
            font = FONT_WARN if (ci == 9 and st_val in ("FAIL", "MANUAL_REVIEW")) else (FONT_BOLD if ci in (2, 9, 10) else FONT_BODY)
            _style_cell(c, font=font, fill=fill, align="center" if ci in (1, 7, 8, 9, 10) else "left")
        row += 1
    rule_end = row - 1
    row += 1

    # Policy Gate Rollup using live COUNTIF + IF formulas
    ws.cell(row, 1, "Policy Gate Rollup (Live Excel COUNTIF Formulas)").font = FONT_SUBTITLE
    row += 1
    status_range = f"I{rule_start}:I{rule_end}"
    count_rows = {}
    for label, target in (("PASS Count", "PASS"), ("FAIL Count", "FAIL"), ("CONDITIONAL Count", "CONDITIONAL"), ("MANUAL_REVIEW Count", "MANUAL_REVIEW")):
        _style_cell(ws.cell(row, 1, label), font=FONT_BOLD)
        _style_cell(ws.cell(row, 2, f'=COUNTIF({status_range},"{target}")'), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], align="right")
        count_rows[target] = f"B{row}"
        row += 1

    _style_cell(ws.cell(row, 1, "Overall Policy Gate Status"), font=FONT_BOLD)
    overall_formula = (
        f'=IF({count_rows["FAIL"]}>0,"FAIL",'
        f'IF({count_rows["MANUAL_REVIEW"]}>0,"MANUAL_REVIEW",'
        f'IF({count_rows["CONDITIONAL"]}>0,"CONDITIONAL","PASS")))'
    )
    overall_fill = PROVENANCE_FILLS.get(pr.overall_status.value, PROVENANCE_FILLS["MANUAL_REVIEW"])
    _style_cell(ws.cell(row, 2, overall_formula), font=FONT_BOLD, fill=overall_fill, align="center")
    refs["policy_overall_status"] = f"'Policy_Compliance_Limits'!B{row}"
    row += 2

    # Exposure Limits & Headroom Matrix (live formulas)
    ws.cell(row, 1, "Exposure Limits, Utilization & Headroom (Live Formulas)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Limit Category", "Existing (INR Cr)", "Proposed (INR Cr)", "Post-Deal Exposure (INR Cr)", "Policy Limit (INR Cr)", "Utilization (%)", "Headroom (INR Cr)", "Limit Status", "Notes"],
    )
    if pr.exposure_checks:
        exp_start = row
        for exp in pr.exposure_checks:
            _style_cell(ws.cell(row, 1, exp.limit_name), font=FONT_BOLD)
            _style_cell(ws.cell(row, 2, exp.existing_cr), fill=PROVENANCE_FILLS["EXTRACTED"], num_format="#,##0.00", align="right")
            _style_cell(ws.cell(row, 3, exp.proposed_cr), fill=PROVENANCE_FILLS["EXTRACTED"], num_format="#,##0.00", align="right")
            _style_cell(ws.cell(row, 4, f"=B{row}+C{row}"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right")
            _style_cell(ws.cell(row, 5, exp.limit_cr), fill=PROVENANCE_FILLS["EXTRACTED"], num_format="#,##0.00", align="right")
            _style_cell(ws.cell(row, 6, f'=IF(E{row}<=0,"N/A",D{row}/E{row}*100)'), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="0.00", align="right")
            _style_cell(ws.cell(row, 7, f"=E{row}-D{row}"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right")
            _style_cell(ws.cell(row, 8, f'=IF(D{row}>E{row},"FAIL","PASS")'), font=FONT_BOLD, fill=PROVENANCE_FILLS.get(exp.status.value), align="center")
            _style_cell(ws.cell(row, 9, exp.reason))
            row += 1
        exp_end = row - 1
        _style_cell(ws.cell(row, 1, "Aggregate Proposed / Existing Check"), font=FONT_BOLD)
        _style_cell(ws.cell(row, 2, f"=SUM(B{exp_start}:B{exp_end})"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right")
        _style_cell(ws.cell(row, 3, f"=AVERAGE(C{exp_start}:C{exp_end})"), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format="#,##0.00", align="right")
    else:
        _style_cell(ws.cell(row, 1, "No exposure limits supplied (N/A — MISSING_FIELD)"), font=FONT_WARN, fill=PROVENANCE_FILLS["MISSING_FIELD"])

    _autofit(ws)
    return refs


def _build_sources_sheet(ws, bundle: CaseDeliverableBundle) -> None:
    """Populate Sources_Lineage with document registry, verified claims & formula lineage, and overrides."""
    row = _banner(ws, "Sources, Verified Claims & Formula Lineage", bundle, max_col=12)

    # Part A: Document Registry
    ws.cell(row, 1, "Part A — Document Ingestion Registry").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Doc ID", "Filename", "Tier", "Tier Label", "Owner", "Confidentiality", "Version Date", "Retrieval TS", "Pages", "OCR Pages", "SHA-256"],
    )
    for d in bundle.documents:
        vals = [
            d["doc_id"], d["filename"], d["source_tier"], d["tier_label"],
            d["source_owner"] or "N/A", d["confidentiality_level"], d["version_date"] or "N/A",
            d["retrieval_ts"] or "N/A", d["page_count"] or "N/A",
            ",".join(str(p) for p in d["ocr_pages"]) if d["ocr_pages"] else "None",
            d["sha256"],
        ]
        for ci, v in enumerate(vals, start=1):
            _style_cell(ws.cell(row, ci, v))
        row += 1
    row += 1

    # Part B: Strictly VERIFIED Claims
    ws.cell(row, 1, "Part B — Strictly VERIFIED Claims & Formula Lineage (Audit Gate Passed)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Claim ID", "Owner Agent", "Tag", "Scope", "Statement", "Value", "Unit", "Period", "Formula", "Inputs", "Citations", "Confidence"],
    )
    for vc in bundle.verified_claims:
        lin = vc.calc_lineage or {}
        val_disp = json.dumps(vc.value) if isinstance(vc.value, (dict, list)) else (vc.value if vc.value is not None else "N/A")
        vals = [
            vc.id, vc.owner_agent, vc.claim_type, vc.scope, vc.statement,
            val_disp, vc.unit or "N/A", vc.period or "N/A",
            lin.get("formula", "N/A"),
            json.dumps(lin.get("inputs")) if lin.get("inputs") else "N/A",
            format_citations_inline(vc.citations),
            round(vc.confidence, 3),
        ]
        prov = "CALCULATED" if vc.claim_type == "CALCULATED" else "EXTRACTED"
        for ci, v in enumerate(vals, start=1):
            _style_cell(ws.cell(row, ci, v), fill=PROVENANCE_FILLS[prov] if ci == 3 else None)
        row += 1
    row += 1

    # Part C: Human Overrides
    ws.cell(row, 1, "Part C — Human Overrides Log (Non-Destructive Versioning)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Override ID", "Version", "Target Type", "Target ID", "Field", "Old Value", "New Value", "Reviewer", "Rationale", "Timestamp"],
    )
    for o in bundle.overrides:
        vals = [
            o["id"], f"v{o['version']}", o["target_type"], o["target_id"], o["field"],
            o["old_value"] or "N/A", o["new_value"] or "N/A", o["reviewer"], o["rationale"], o["timestamp"],
        ]
        for ci, v in enumerate(vals, start=1):
            _style_cell(ws.cell(row, ci, v), fill=PROVENANCE_FILLS["OVERRIDE"] if ci in (2, 7) else None)
        row += 1

    _autofit(ws)


def _build_exceptions_audit_sheet(ws, bundle: CaseDeliverableBundle) -> dict[str, str]:
    """Populate Exceptions_Audit with Exception Register, Escalated Claims, Dissent, Anomalies & Audit Trail."""
    row = _banner(ws, "Exceptions, Escalations, Dissent & Audit Trail", bundle, max_col=9)
    refs: dict[str, str] = {}

    # Part A: Exception Register + COUNTIF
    ws.cell(row, 1, "Part A — Exception Register").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Exception ID", "Category", "Severity", "Status", "Description", "Details", "Resolution", "Resolved By", "Created At"],
    )
    exc_start = row
    for e in bundle.exceptions:
        vals = [
            e["id"], e["category"], e["severity"], e["status"], e["description"],
            json.dumps(e["details"]) if e["details"] else "{}",
            e["resolution"] or "N/A", e["resolved_by"] or "N/A", e["created_at"],
        ]
        for ci, v in enumerate(vals, start=1):
            fill = PROVENANCE_FILLS["FAIL"] if (ci == 4 and e["status"] == "OPEN") else (PROVENANCE_FILLS["PASS"] if ci == 4 else None)
            _style_cell(ws.cell(row, ci, v), fill=fill)
        row += 1
    exc_end = max(exc_start, row - 1)

    _style_cell(ws.cell(row, 1, "Open Exceptions Count (Formula)"), font=FONT_BOLD)
    open_cnt_formula = f'=COUNTIF(D{exc_start}:D{exc_end},"OPEN")' if bundle.exceptions else 0
    _style_cell(ws.cell(row, 2, open_cnt_formula), font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], align="right")
    refs["open_exceptions_count"] = f"'Exceptions_Audit'!B{row}"
    row += 2

    # Part B: Escalated Claims (explicitly excluded from verified deliverables)
    ws.cell(row, 1, "Part B — ESCALATED Claims (Excluded from Verified Deliverables)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(
        ws, row,
        ["Claim ID", "Owner Agent", "Status", "Retry Count", "Statement", "Failure Reason"],
    )
    if bundle.escalated_claims:
        for ec in bundle.escalated_claims:
            vals = [ec.id, ec.owner_agent, ec.status, ec.retry_count, ec.statement, ec.failure_reason or "Audit check failed"]
            for ci, v in enumerate(vals, start=1):
                _style_cell(ws.cell(row, ci, v), font=FONT_WARN if ci == 3 else FONT_BODY, fill=PROVENANCE_FILLS["ESCALATED"] if ci == 3 else None)
            row += 1
    else:
        _style_cell(ws.cell(row, 1, "None"), fill=PROVENANCE_FILLS["PASS"])
        row += 1
    row += 1

    # Part C: Committee Dissent Log (Verbatim)
    ws.cell(row, 1, "Part C — Committee Dissent Log (Verbatim, Unaveraged)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Dissent ID", "Topic", "Agent A", "View A (Verbatim)", "Agent B", "View B (Verbatim)", "Recorded At"])
    for d in bundle.dissents:
        vals = [d["id"], d["topic"], d["agent_a"], d["view_a"], d["agent_b"], d["view_b"], d["recorded_at"]]
        for ci, v in enumerate(vals, start=1):
            _style_cell(ws.cell(row, ci, v))
        row += 1
    row += 1

    # Part D: Entity Graph Forensic Anomalies
    ws.cell(row, 1, "Part D — Forensic Entity Graph Anomalies (CITED_FACT vs LABELED_HYPOTHESIS)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Rule", "Evidence Type", "Severity", "Detail"])
    for anom in bundle.anomalies:
        vals = [anom.get("rule", ""), anom.get("evidence_type", ""), anom.get("severity", ""), anom.get("detail", "")]
        for ci, v in enumerate(vals, start=1):
            _style_cell(ws.cell(row, ci, v))
        row += 1
    row += 1

    # Part E: Chronological Audit Events
    ws.cell(row, 1, "Part E — Append-Only Audit Trail").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Event ID", "Timestamp", "Actor", "Event Type", "Entity Type", "Entity ID", "Version", "Payload"])
    for ev in bundle.audit_events:
        vals = [
            ev["id"], ev["ts"], ev["actor"], ev["event_type"],
            ev["entity_type"] or "N/A", ev["entity_id"] or "N/A", f"v{ev['version']}",
            json.dumps(ev["payload"]),
        ]
        for ci, v in enumerate(vals, start=1):
            _style_cell(ws.cell(row, ci, v))
        row += 1

    _autofit(ws)
    return refs


def _build_dashboard_sheet(
    ws,
    bundle: CaseDeliverableBundle,
    ext_refs: dict[str, str],
    fin_refs: dict[str, str],
    val_refs: dict[str, str],
    pol_refs: dict[str, str],
    exc_refs: dict[str, str],
) -> None:
    """Populate Executive_Dashboard with provenance legend and live cross-sheet summary links."""
    row = _banner(ws, "Executive Dashboard — AU Bank DCM IPO Working", bundle, max_col=6)

    # Case & Governance Metadata
    ws.cell(row, 1, "Case & Governance Summary").font = FONT_SUBTITLE
    row += 1
    meta_rows = [
        ("Case ID", bundle.case_id),
        ("Case Name", bundle.case_name),
        ("Issuer", bundle.issuer),
        ("Deliverable Version", f"v{bundle.version}"),
        ("Case Status", bundle.case_status),
        ("Generated At (UTC)", bundle.generated_at),
        ("Verified Claims Count", len(bundle.verified_claims)),
        ("Escalated Claims Count (Excluded)", len(bundle.escalated_claims)),
        ("Dissent Entries Count", len(bundle.dissents)),
        ("Human Overrides Count", len(bundle.overrides)),
    ]
    for k, v in meta_rows:
        _style_cell(ws.cell(row, 1, k), font=FONT_BOLD)
        fill = PROVENANCE_FILLS["ESCALATED"] if (k.startswith("Escalated") and int(v) > 0) else None
        _style_cell(ws.cell(row, 2, v), fill=fill)
        row += 1
    row += 1

    # Provenance Color Legend
    ws.cell(row, 1, "Provenance Color Legend").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Tag", "Color Swatch", "Meaning"])
    legend = [
        ("EXTRACTED", "Soft Blue", "Directly extracted from Tier-1..5 source with page/section citation"),
        ("CALCULATED", "Soft Green", "Live Excel formula / deterministic Python engine with lineage"),
        ("OVERRIDE", "Soft Amber", "Human reviewer override with mandatory rationale (versioned)"),
        ("MANUAL_REVIEW / ESCALATED / MISSING_FIELD", "Soft Rose", "Requires human confirmation, audit escalation, or missing input (never fabricated)"),
    ]
    for tag, swatch, desc in legend:
        fill_key = tag.split(" / ")[0]
        _style_cell(ws.cell(row, 1, tag), font=FONT_BOLD, fill=PROVENANCE_FILLS[fill_key])
        _style_cell(ws.cell(row, 2, swatch), fill=PROVENANCE_FILLS[fill_key], align="center")
        _style_cell(ws.cell(row, 3, desc))
        row += 1
    row += 1

    # Executive KPIs (linked via live cross-sheet Excel formulas)
    ws.cell(row, 1, "Key Issue, Financial, Valuation & Policy KPIs (Live Cross-Sheet Formulas)").font = FONT_SUBTITLE
    row += 1
    row = _write_table_header(ws, row, ["Metric", "Value (Live Link)", "Unit", "Provenance"])

    kpi_links = [
        ("Price Band Floor", ext_refs.get("price_band_floor"), "INR/share", "EXTRACTED", "#,##0.00"),
        ("Price Band Cap", ext_refs.get("price_band_cap"), "INR/share", "EXTRACTED", "#,##0.00"),
        ("Total Issue Size", ext_refs.get("total_issue_size_mn"), "INR mn", "CALCULATED", "#,##0.00"),
        ("Minimum Retail Bid @ Cap", ext_refs.get("min_bid_cap"), "INR", "CALCULATED", "#,##0.00"),
        (f"Latest Revenue ({fin_refs.get('latest_period', 'Latest')})", fin_refs.get("latest_revenue"), "INR mn", "EXTRACTED", "#,##0.00"),
        ("Latest Revenue YoY Growth", fin_refs.get("latest_rev_growth"), "%", "CALCULATED", "0.00"),
        ("Multi-Year Revenue CAGR", fin_refs.get("revenue_cagr"), "%", "CALCULATED", "0.00"),
        ("Latest EBITDA Margin", fin_refs.get("latest_ebitda_margin"), "%", "CALCULATED", "0.00"),
        ("Latest PAT Margin", fin_refs.get("latest_pat_margin"), "%", "CALCULATED", "0.00"),
        ("Implied Post-Issue Market Cap @ Cap", val_refs.get("cap_mc_cr"), "INR Cr", "CALCULATED", "#,##0.00"),
        ("Implied P/E @ Cap", val_refs.get("cap_pe"), "x", "CALCULATED", "0.00"),
        ("Implied EV/EBITDA @ Cap", val_refs.get("cap_ev_ebitda"), "x", "CALCULATED", "0.00"),
        ("Narrow Peer Median P/E Fair Value", val_refs.get("narrow_pe_implied_price"), "INR/share", "CALCULATED", "#,##0.00"),
        ("Policy Gate Overall Status", pol_refs.get("policy_overall_status"), "Status", "CALCULATED", None),
        ("Open Exceptions Count", exc_refs.get("open_exceptions_count"), "Count", "CALCULATED", "0"),
    ]
    for label, ref, unit, prov, fmt in kpi_links:
        _style_cell(ws.cell(row, 1, label), font=FONT_BOLD)
        if ref:
            c = ws.cell(row, 2, f"={ref}")
            _style_cell(c, font=FONT_FORMULA, fill=PROVENANCE_FILLS["CALCULATED"], num_format=fmt, align="right" if fmt else "center")
        else:
            c = ws.cell(row, 2, "N/A")
            _style_cell(c, font=FONT_WARN, fill=PROVENANCE_FILLS["MISSING_FIELD"], align="right")
        _style_cell(ws.cell(row, 3, unit), align="center")
        _style_cell(ws.cell(row, 4, prov if ref else "MISSING_FIELD"), font=FONT_BOLD, fill=PROVENANCE_FILLS[prov if ref else "MISSING_FIELD"], align="center")
        row += 1

    _autofit(ws)


def build_excel_workbook(bundle: CaseDeliverableBundle) -> openpyxl.Workbook:
    """Create the 8-tab openpyxl Workbook with live formulas and provenance styling."""
    wb = openpyxl.Workbook()
    # Remove default sheet and create the exact 8 ordered tabs
    default_ws = wb.active
    sheets = {name: wb.create_sheet(title=name) for name in REQUIRED_SHEETS}
    wb.remove(default_ws)

    ext_refs = _build_extracted_sheet(sheets["Extracted_Data"], bundle)
    fin_refs = _build_financial_sheet(sheets["Financial_Analysis"], bundle)
    val_refs = _build_valuation_sheet(sheets["Valuation_Peers"], bundle)
    _build_anchor_sheet(sheets["Anchor_Allocation"], bundle)
    pol_refs = _build_policy_sheet(sheets["Policy_Compliance_Limits"], bundle)
    _build_sources_sheet(sheets["Sources_Lineage"], bundle)
    exc_refs = _build_exceptions_audit_sheet(sheets["Exceptions_Audit"], bundle)
    _build_dashboard_sheet(
        sheets["Executive_Dashboard"],
        bundle,
        ext_refs,
        fin_refs,
        val_refs,
        pol_refs,
        exc_refs,
    )
    return wb


def export_excel_bytes(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    """Build workbook, optionally persist to disk, and return raw .xlsx bytes."""
    wb = build_excel_workbook(bundle)
    buf = BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data
