"""Exception Report (.json / .xlsx / .pdf) & Immutable Audit Trail (.csv / .json) Builders."""
from __future__ import annotations

import csv
import json
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

import openpyxl
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..core.enums import ExceptionCategory, PolicyResult
from .bundle import CaseDeliverableBundle
from .excel_builder import FONT_BOLD, FONT_TITLE, NAVY_HEADER_FILL, PROVENANCE_FILLS, _autofit, _style_cell, _write_table_header

_CONFLICT_GROUP_LABELS = {
    "GROUP_1_CME_EXPOSURE": "1. CME Exposure (Rs 902.71 Cr / 4.41% Sep-2026 PPTX vs Rs 2,345.66 Cr / 19,626.95 Cr NW in Reference Note)",
    "GROUP_2_PE_PAT_MARGIN_OFS_STUB": "2. FY26 P/E (78.83x/74.89x vs 78.81x/74.87x), PAT Margin (14.03% vs 13.75%), OFS & Stub Loss",
    "GROUP_3_LEGAL_VS_NO_DEVIATION": "3. Legal/Governance Disclosures (Singapore HC p.448, FIR, Tax, SEBI/MoD pp.38-42) vs 'No Deviation'",
    "GROUP_4_PEER_RONW_BOARD_ROLES": "4. Peer RoNW (Data Patterns 17.00%, others N/A vs EPS copy) & Corrected Board Roles",
}


def _esc_xml(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _policy_non_pass_items(bundle: CaseDeliverableBundle) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    pr = bundle.policy_report
    if not pr:
        return items
    non_pass = {PolicyResult.FAIL, PolicyResult.CONDITIONAL, PolicyResult.MANUAL_REVIEW}
    for r in list(pr.rules) + list(pr.qualitative_checks):
        if r.status in non_pass:
            items.append({
                "kind": "RULE" if r.rule_number > 0 else "QUALITATIVE",
                "id": r.rule_id,
                "title": r.title,
                "status": r.status.value,
                "status_label": r.status_label or r.status.value,
                "threshold": r.threshold_display,
                "observed": r.observed_display,
                "clause_citation": r.clause_citation,
                "reason": r.reason,
            })
    for ch in list(pr.regulatory_checks) + list(pr.internal_limit_checks) + list(pr.exposure_checks):
        if ch.status in non_pass:
            items.append({
                "kind": ch.category,
                "id": ch.limit_name,
                "title": ch.limit_name,
                "status": ch.status.value,
                "status_label": ch.status_label or ch.status.value,
                "threshold": f"Rs {ch.limit_cr:.2f} Cr",
                "observed": (
                    f"Rs {ch.post_deal_exposure_cr.unrounded_value:.2f} Cr"
                    if ch.post_deal_exposure_cr.unrounded_value is not None
                    else "N/A"
                ),
                "clause_citation": ch.clause_citation or "",
                "reason": ch.reason,
            })
    return items


def _conflict_group_rows(bundle: CaseDeliverableBundle) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for exc in bundle.exceptions:
        det = exc.get("details") if isinstance(exc.get("details"), dict) else {}
        cg = det.get("conflict_group")
        if cg or exc["category"] == ExceptionCategory.SOURCE_CONFLICT.value:
            rationale = exc.get("resolution") or ""
            status = "RESOLVED" if (exc["status"] == "RESOLVED" and rationale.strip()) else "OPEN"
            groups.append({
                "exception_id": exc["id"],
                "conflict_group": cg or det.get("kind") or "SOURCE_CONFLICT",
                "label": _CONFLICT_GROUP_LABELS.get(cg or "", exc["description"][:140]),
                "severity": exc["severity"],
                "status": status,
                "unresolved": status == "OPEN",
                "description": exc["description"],
                "details": det,
                "resolution_rationale": rationale or None,
                "resolved_by": exc.get("resolved_by"),
            })
    return groups


def build_exception_report_dict(bundle: CaseDeliverableBundle) -> dict[str, Any]:
    """Structured Exception Report categorized across all 6 ExceptionCategory values & governance views."""
    by_category: dict[str, list[dict[str, Any]]] = {cat.value: [] for cat in ExceptionCategory}
    for exc in bundle.exceptions:
        cat = exc["category"]
        by_category.setdefault(cat, []).append(exc)

    open_count = sum(1 for e in bundle.exceptions if e["status"] == "OPEN")
    resolved_count = sum(1 for e in bundle.exceptions if e["status"] == "RESOLVED")
    manual_review_rules = (
        list(bundle.policy_report.manual_review_rules) if bundle.policy_report else []
    )

    # 1. Missing fields partitioned by critical vs non-critical
    missing_critical: list[dict[str, Any]] = []
    missing_non_critical: list[dict[str, Any]] = []
    seen_missing: set[str] = set()
    for exc in by_category.get(ExceptionCategory.MISSING_FIELD.value, []):
        det = exc.get("details") if isinstance(exc.get("details"), dict) else {}
        fld = det.get("field") or exc["id"]
        seen_missing.add(str(fld))
        rec = {
            "exception_id": exc["id"],
            "field": fld,
            "severity": exc["severity"],
            "status": exc["status"],
            "description": exc["description"],
        }
        if exc["severity"] == "CRITICAL":
            missing_critical.append(rec)
        else:
            missing_non_critical.append(rec)
    for mf in bundle.missing_fields:
        if mf not in seen_missing:
            missing_critical.append({
                "exception_id": None,
                "field": mf,
                "severity": "CRITICAL",
                "status": "OPEN",
                "description": f"Mandatory field '{mf}' missing from verified sources (never fabricated as zero).",
            })

    # 2. Stale snapshots
    stale_snapshots: list[dict[str, Any]] = []
    for d in bundle.documents:
        if d.get("is_stale"):
            stale_snapshots.append({
                "doc_id": d["doc_id"],
                "filename": d["filename"],
                "source_tier": d["source_tier"],
                "retrieval_ts": d.get("retrieval_ts"),
                "ingestion_ts": d.get("ingestion_ts"),
                "non_reliance_caveat": d.get("non_reliance_caveat"),
            })
    for exc in by_category.get(ExceptionCategory.STALE_SNAPSHOT.value, []):
        det = exc.get("details") if isinstance(exc.get("details"), dict) else {}
        stale_snapshots.append({
            "exception_id": exc["id"],
            "filename": det.get("source_file") or exc["description"],
            "status": exc["status"],
            "description": exc["description"],
        })

    # 3. Low-confidence / Scanned OCR extractions (with page & raw excerpt)
    low_conf_ocr: list[dict[str, Any]] = []
    for f in bundle.facts:
        if f.get("confidence", 1.0) < 0.85 or f.get("validation_status") in ("OCR_UNCONFIRMED", "LOW_CONFIDENCE"):
            low_conf_ocr.append({
                "kind": "FACT_EXTRACTION",
                "field_name": f.get("field_name") or f.get("field"),
                "source_file": f.get("source_file"),
                "page_or_section": f.get("page_or_section"),
                "confidence": f.get("confidence"),
                "validation_status": f.get("validation_status"),
                "raw_excerpt": f.get("raw_excerpt"),
            })
    for d in bundle.documents:
        if d.get("ocr_pages"):
            low_conf_ocr.append({
                "kind": "SCANNED_OCR_DOCUMENT",
                "doc_id": d["doc_id"],
                "source_file": d["filename"],
                "ocr_pages": d["ocr_pages"],
                "page_or_section": f"OCR pages {d['ocr_pages']}",
                "raw_excerpt": f"Scanned pages requiring human confirmation: {d['ocr_pages']}",
            })
    for exc in by_category.get(ExceptionCategory.LOW_CONFIDENCE_OCR.value, []):
        det = exc.get("details") if isinstance(exc.get("details"), dict) else {}
        low_conf_ocr.append({
            "kind": exc["category"],
            "exception_id": exc["id"],
            "source_file": det.get("source_file") or "Document",
            "page_or_section": det.get("page_number") or det.get("section_id") or "N/A",
            "raw_excerpt": det.get("raw_excerpt") or exc["description"],
            "status": exc["status"],
        })

    # 4. Unsupported stub / negative-denominator calculations
    stub_neg_calcs: list[dict[str, Any]] = []
    for p in bundle.financial_periods:
        if p.months != 12 or p.is_annualised is False:
            stub_neg_calcs.append({
                "kind": "STUB_PERIOD_NON_ANNUALISED",
                "period": p.period,
                "days": p.days_in_period,
                "pat_mn": p.pat,
                "diluted_eps": p.diluted_eps,
                "guard": "Stub period excluded from CAGR/YoY; positive P/E strictly forbidden on negative/stub earnings.",
            })
    if bundle.financial_report:
        for disc in bundle.financial_report.discrepancies:
            stub_neg_calcs.append({"kind": "FINANCIAL_DISCREPANCY", **disc})
    if bundle.valuation_report:
        for flag in bundle.valuation_report.all_flags:
            if "NEGATIVE" in flag or "DIV_BY_ZERO" in flag or "NON_ANNUALISED" in flag or "STUB" in flag:
                stub_neg_calcs.append({"kind": "VALUATION_GUARD_FLAG", "flag": flag})
        for disc in bundle.valuation_report.discrepancies:
            stub_neg_calcs.append({"kind": "VALUATION_DISCREPANCY", **disc})

    policy_non_pass = _policy_non_pass_items(bundle)
    conflict_groups = _conflict_group_rows(bundle)

    return {
        "case_id": bundle.case_id,
        "case_name": bundle.case_name,
        "issuer": bundle.issuer,
        "version": bundle.version,
        "generated_at": bundle.generated_at,
        "governance_note": (
            "All detected conflicts, missing fields, low-confidence OCR extractions, and policy deviations remain "
            "visible and UNRESOLVED unless a human reviewer records an explicit action with rationale. "
            "DRISHTI makes zero automated investment decisions."
        ),
        "summary": {
            "total_exceptions": len(bundle.exceptions),
            "open_count": open_count,
            "resolved_count": resolved_count,
            "escalated_claims_count": len(bundle.escalated_claims),
            "manual_review_policy_rules": manual_review_rules,
            "counts_by_category": {k: len(v) for k, v in by_category.items()},
            "missing_critical_count": len(missing_critical),
            "missing_non_critical_count": len(missing_non_critical),
            "stale_snapshots_count": len(stale_snapshots),
            "low_confidence_ocr_count": len(low_conf_ocr),
            "policy_non_pass_count": len(policy_non_pass),
            "conflict_groups_count": len(conflict_groups),
        },
        "categories": by_category,
        "missing_fields_breakdown": {
            "critical": missing_critical,
            "non_critical": missing_non_critical,
        },
        "stale_snapshots": stale_snapshots,
        "low_confidence_ocr": low_conf_ocr,
        "stub_and_negative_calc_flags": stub_neg_calcs,
        "policy_non_pass_items": policy_non_pass,
        "conflict_groups": conflict_groups,
        "escalated_claims": [
            {
                "claim_id": c.id,
                "owner_agent": c.owner_agent,
                "statement": c.statement,
                "status": c.status,
                "retry_count": c.retry_count,
                "failure_reason": c.failure_reason,
                "citations": c.citations,
            }
            for c in bundle.escalated_claims
        ],
    }


def export_exception_report_json(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    payload = json.dumps(build_exception_report_dict(bundle), indent=2, default=str).encode("utf-8")
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(payload)
    return payload


def export_exception_report_xlsx(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    """Build categorized Exception Report workbook (.xlsx) with live COUNTIF summary."""
    report = build_exception_report_dict(bundle)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Exception_Report"

    ws.merge_cells("A1:I1")
    c1 = ws.cell(1, 1, f"DRISHTI — Exception Report | {bundle.issuer} (v{bundle.version})")
    _style_cell(c1, font=FONT_TITLE, fill=NAVY_HEADER_FILL)
    ws.row_dimensions[1].height = 26

    row = 3
    row = _write_table_header(
        ws, row,
        ["Exception ID", "Category", "Severity", "Status", "Description", "Details", "Resolution", "Resolved By", "Created At"],
    )
    start_r = row
    for exc in bundle.exceptions:
        vals = [
            exc["id"], exc["category"], exc["severity"], exc["status"], exc["description"],
            json.dumps(exc["details"]), exc["resolution"] or "N/A", exc["resolved_by"] or "N/A", exc["created_at"],
        ]
        for ci, v in enumerate(vals, start=1):
            fill = PROVENANCE_FILLS["FAIL"] if (ci == 4 and exc["status"] == "OPEN") else (PROVENANCE_FILLS["PASS"] if ci == 4 else None)
            _style_cell(ws.cell(row, ci, v), fill=fill)
        row += 1
    end_r = max(start_r, row - 1)

    row += 1
    _style_cell(ws.cell(row, 1, "Open Exceptions (Formula)"), font=FONT_BOLD)
    _style_cell(
        ws.cell(row, 2, f'=COUNTIF(D{start_r}:D{end_r},"OPEN")' if bundle.exceptions else 0),
        font=FONT_BOLD, fill=PROVENANCE_FILLS["CALCULATED"], align="right",
    )
    row += 1
    _style_cell(ws.cell(row, 1, "Escalated Claims (Excluded)"), font=FONT_BOLD)
    _style_cell(ws.cell(row, 2, len(bundle.escalated_claims)), font=FONT_BOLD, fill=PROVENANCE_FILLS["ESCALATED"], align="right")

    # Second tab for Escalated Claims & Policy Manual Review gates
    ws2 = wb.create_sheet("Escalations_ManualReview")
    ws2.merge_cells("A1:F1")
    _style_cell(ws2.cell(1, 1, f"Escalated Claims & Policy MANUAL_REVIEW Gates (v{bundle.version})"), font=FONT_TITLE, fill=NAVY_HEADER_FILL)
    r2 = _write_table_header(ws2, 3, ["Item Type", "ID / Rule", "Owner / Gate", "Status", "Retry / OCR", "Reason / Failure"])
    for ec in bundle.escalated_claims:
        for ci, v in enumerate([
            "ESCALATED_CLAIM", ec.id, ec.owner_agent, ec.status, ec.retry_count, ec.failure_reason or "Audit check failed",
        ], start=1):
            _style_cell(ws2.cell(r2, ci, v), fill=PROVENANCE_FILLS["ESCALATED"] if ci == 4 else None)
        r2 += 1
    for rule_id in report["summary"]["manual_review_policy_rules"]:
        for ci, v in enumerate([
            "POLICY_GATE", rule_id, "agent_05_policy", "MANUAL_REVIEW", "OCR_UNCONFIRMED", "Human confirmation Override required",
        ], start=1):
            _style_cell(ws2.cell(r2, ci, v), fill=PROVENANCE_FILLS["MANUAL_REVIEW"] if ci == 4 else None)
        r2 += 1

    # Third tab for Conflict Groups & Policy Non-Pass (Breached / Conditional / Manual Review)
    ws3 = wb.create_sheet("Conflict_Groups_Policy")
    ws3.merge_cells("A1:G1")
    _style_cell(ws3.cell(1, 1, f"Conflict Groups & Policy Breached/Conditional/Manual Review (v{bundle.version})"), font=FONT_TITLE, fill=NAVY_HEADER_FILL)
    r3 = _write_table_header(
        ws3, 3,
        ["Type", "Group / Rule ID", "Title / Conflict Summary", "Status", "Clause / Severity", "Rationale / Reason", "Details"],
    )
    for cg in report["conflict_groups"]:
        st_lbl = "UNRESOLVED (OPEN)" if cg["unresolved"] else f"RESOLVED ({cg.get('resolved_by') or 'reviewer'})"
        for ci, v in enumerate([
            "CONFLICT_GROUP",
            cg["conflict_group"],
            cg["label"],
            st_lbl,
            cg["severity"],
            cg["resolution_rationale"] or "UNRESOLVED — requires human review with rationale",
            cg["description"],
        ], start=1):
            fill = PROVENANCE_FILLS["FAIL"] if (ci == 4 and cg["unresolved"]) else (PROVENANCE_FILLS["PASS"] if ci == 4 else None)
            _style_cell(ws3.cell(r3, ci, v), fill=fill)
        r3 += 1
    for pitem in report["policy_non_pass_items"]:
        for ci, v in enumerate([
            f"POLICY_{pitem['kind']}",
            pitem["id"],
            pitem["title"],
            pitem["status_label"],
            pitem["clause_citation"],
            pitem["reason"],
            f"Threshold: {pitem['threshold']} | Observed: {pitem['observed']}",
        ], start=1):
            fill_k = "FAIL" if pitem["status"] == "FAIL" else "MANUAL_REVIEW"
            _style_cell(ws3.cell(r3, ci, v), fill=PROVENANCE_FILLS[fill_k] if ci == 4 else None)
        r3 += 1

    # Fourth tab for Missing (Critical vs Non-Critical), Stale Snapshots, OCR / Low Confidence, & Stub Guards
    ws4 = wb.create_sheet("Missing_OCR_Stale_Stub")
    ws4.merge_cells("A1:F1")
    _style_cell(ws4.cell(1, 1, f"Missing Fields, Stale Snapshots, OCR Excerpts & Stub Guards (v{bundle.version})"), font=FONT_TITLE, fill=NAVY_HEADER_FILL)
    r4 = _write_table_header(ws4, 3, ["Check Type", "Field / File / Period", "Severity / Status", "Page / Section", "Confidence / Metric", "Excerpt / Guard Detail"])
    for mf in report["missing_fields_breakdown"]["critical"] + report["missing_fields_breakdown"]["non_critical"]:
        for ci, v in enumerate([
            f"MISSING_{mf['severity']}", mf["field"], mf["status"], "N/A", mf["severity"], mf["description"],
        ], start=1):
            _style_cell(ws4.cell(r4, ci, v), fill=PROVENANCE_FILLS["MISSING_FIELD"] if ci == 3 else None)
        r4 += 1
    for st in report["stale_snapshots"]:
        for ci, v in enumerate([
            "STALE_SNAPSHOT", st.get("filename", "N/A"), st.get("status", "OPEN"),
            f"Tier {st.get('source_tier', 5)}", str(st.get("retrieval_ts") or "N/A"),
            st.get("non_reliance_caveat") or st.get("description") or "Stale snapshot",
        ], start=1):
            _style_cell(ws4.cell(r4, ci, v), fill=PROVENANCE_FILLS["MANUAL_REVIEW"] if ci == 3 else None)
        r4 += 1
    for oc in report["low_confidence_ocr"]:
        for ci, v in enumerate([
            oc.get("kind", "OCR"), oc.get("field_name") or oc.get("source_file", "N/A"),
            oc.get("validation_status") or oc.get("status") or "LOW_CONFIDENCE",
            str(oc.get("page_or_section") or "N/A"),
            str(oc.get("confidence") or oc.get("ocr_pages") or "N/A"),
            str(oc.get("raw_excerpt") or "Scanned/OCR extraction"),
        ], start=1):
            _style_cell(ws4.cell(r4, ci, v), fill=PROVENANCE_FILLS["MANUAL_REVIEW"] if ci == 3 else None)
        r4 += 1
    for sg in report["stub_and_negative_calc_flags"]:
        for ci, v in enumerate([
            sg.get("kind", "GUARD"), sg.get("period") or sg.get("metric") or sg.get("flag") or "Stub/Neg",
            "GUARDED", "Financial / Valuation", str(sg.get("pat_mn") or sg.get("flag") or "N/A"),
            sg.get("guard") or sg.get("detail") or "Stub / negative denominator guard active",
        ], start=1):
            _style_cell(ws4.cell(r4, ci, v), fill=PROVENANCE_FILLS["MANUAL_REVIEW"] if ci == 3 else None)
        r4 += 1

    _autofit(ws)
    _autofit(ws2)
    _autofit(ws3)
    _autofit(ws4)

    buf = BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data


def export_exception_report_pdf(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    """Build categorized Exception & Conflict Governance Report (.pdf) using reportlab."""
    report = build_exception_report_dict(bundle)
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"DRISHTI Exception Report - {bundle.issuer} (v{bundle.version})",
    )
    styles = getSampleStyleSheet()
    st_title = ParagraphStyle("ExcTitle", parent=styles["Heading1"], fontSize=13, leading=16, textColor=colors.HexColor("#1E3A5F"), spaceAfter=4)
    st_sub = ParagraphStyle("ExcSub", parent=styles["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#475569"), spaceAfter=6)
    st_h2 = ParagraphStyle("ExcH2", parent=styles["Heading2"], fontSize=10.5, leading=13, textColor=colors.HexColor("#1E3A5F"), spaceBefore=8, spaceAfter=4)
    st_body = ParagraphStyle("ExcBody", parent=styles["Normal"], fontSize=8.5, leading=11, spaceAfter=3)
    st_cell = ParagraphStyle("ExcCell", parent=styles["Normal"], fontSize=7.5, leading=9.5)
    st_cell_code = ParagraphStyle("ExcCodeCell", parent=styles["Normal"], fontSize=6.8, leading=8.8)
    st_th = ParagraphStyle("ExcTh", parent=styles["Normal"], fontSize=7.5, leading=9.5, textColor=colors.white)

    avail_w = A4[0] - 28 * mm

    def _mk_table(headers: list[str], rows: list[list[str]], fracs: list[float]) -> Table:
        col_w = [avail_w * f for f in fracs]
        tdata = [[Paragraph(f"<b>{_esc_xml(h)}</b>", st_th) for h in headers]]
        for r in rows:
            tdata.append([
                Paragraph(
                    _esc_xml(str(c)),
                    st_cell_code if (isinstance(c, str) and c.startswith("GROUP_")) else st_cell,
                )
                for c in r
            ])
        t = Table(tdata, colWidths=col_w, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        return t

    s = report["summary"]
    story: list[Any] = [
        Paragraph(_esc_xml(f"AU BANK DCM — EXCEPTION & CONFLICT GOVERNANCE REPORT (v{bundle.version})"), st_title),
        Paragraph(_esc_xml(f"Issuer: {bundle.issuer} | Case: {bundle.case_name} ({bundle.case_id}) | Generated: {bundle.generated_at}"), st_sub),
        Paragraph(_esc_xml(report["governance_note"]), st_body),
        Paragraph(_esc_xml("1. Exception & Governance Summary"), st_h2),
        _mk_table(
            ["Metric", "Count", "Metric", "Count"],
            [
                ["Total Exceptions", str(s["total_exceptions"]), "Open (UNRESOLVED)", str(s["open_count"])],
                ["Resolved (With Rationale)", str(s["resolved_count"]), "Escalated Claims", str(s["escalated_claims_count"])],
                ["Missing Fields (Critical)", str(s["missing_critical_count"]), "Missing Fields (Non-Critical)", str(s["missing_non_critical_count"])],
                ["Conflict Groups Detected", str(s["conflict_groups_count"]), "Policy Non-Pass Items", str(s["policy_non_pass_count"])],
                ["Stale Snapshots", str(s["stale_snapshots_count"]), "Low-Confidence / OCR Items", str(s["low_confidence_ocr_count"])],
            ],
            [0.34, 0.16, 0.34, 0.16],
        ),
        Spacer(1, 5),
        Paragraph(_esc_xml("2. Source Conflict Groups & Reference Anomalies (Kept Visible & UNRESOLVED Unless Reviewer Acts)"), st_h2),
    ]
    if report["conflict_groups"]:
        story.append(_mk_table(
            ["Group", "Severity", "Status", "Conflict Description & Reviewer Rationale"],
            [
                [
                    cg["conflict_group"],
                    cg["severity"],
                    "UNRESOLVED (OPEN)" if cg["unresolved"] else f"RESOLVED ({cg.get('resolved_by') or 'reviewer'})",
                    f"{cg['description']} | Rationale: {cg['resolution_rationale'] or 'UNRESOLVED — pending reviewer action'}",
                ]
                for cg in report["conflict_groups"]
            ],
            [0.32, 0.10, 0.14, 0.44],
        ))
    else:
        story.append(Paragraph("No source conflict groups recorded.", st_body))

    story.append(Paragraph(_esc_xml("3. Policy Checks: Breached / Conditional / Manual Review"), st_h2))
    if report["policy_non_pass_items"]:
        story.append(_mk_table(
            ["Rule / Limit", "Status Label", "Threshold vs Observed", "Clause & Reason"],
            [
                [
                    f"{p['id']}: {p['title']}",
                    p["status_label"],
                    f"Limit: {p['threshold']} | Obs: {p['observed']}",
                    f"{p['clause_citation']} — {p['reason']}",
                ]
                for p in report["policy_non_pass_items"]
            ],
            [0.24, 0.14, 0.22, 0.40],
        ))
    else:
        story.append(Paragraph("All evaluated policy checks passed.", st_body))

    story.append(Paragraph(_esc_xml("4. Missing Fields, Stale Snapshots, OCR Excerpts, Stub Guards & Escalated Claims"), st_h2))
    other_rows: list[list[str]] = []
    for mf in report["missing_fields_breakdown"]["critical"] + report["missing_fields_breakdown"]["non_critical"]:
        other_rows.append([f"MISSING ({mf['severity']})", mf["field"], mf["status"], mf["description"]])
    for st in report["stale_snapshots"]:
        other_rows.append(["STALE_SNAPSHOT", st.get("filename", "N/A"), st.get("status", "OPEN"), str(st.get("non_reliance_caveat") or st.get("description") or "Stale")])
    for oc in report["low_confidence_ocr"]:
        other_rows.append(["LOW_CONF / OCR", f"{oc.get('source_file', '')} ({oc.get('page_or_section', 'N/A')})", str(oc.get("confidence") or "OCR"), str(oc.get("raw_excerpt") or "Scanned page")])
    for sg in report["stub_and_negative_calc_flags"]:
        other_rows.append([sg.get("kind", "GUARD"), str(sg.get("period") or sg.get("metric") or sg.get("flag") or "Stub"), "GUARDED", str(sg.get("guard") or sg.get("detail") or "")])
    for ec in report["escalated_claims"]:
        other_rows.append(["ESCALATED_CLAIM", f"{ec['claim_id'][:10]} ({ec['owner_agent']})", ec["status"], ec.get("failure_reason") or "Audit gate failed"])
    if other_rows:
        story.append(_mk_table(["Category", "Target / Source", "Status", "Detail / Excerpt"], other_rows, [0.18, 0.24, 0.12, 0.46]))
    else:
        story.append(Paragraph("None.", st_body))

    doc.build(story)
    data = buf.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data


def _audit_trail_rows(bundle: CaseDeliverableBundle) -> list[dict[str, Any]]:
    """Build normalized chronological audit trail records with immutable source & override provenance."""
    ovr_by_id = {o["id"]: o for o in bundle.overrides}
    docs_by_id = {d["doc_id"]: d for d in bundle.documents}
    docs_by_name = {d["filename"]: d for d in bundle.documents}
    facts_by_id = {f["id"]: f for f in bundle.facts}
    facts_by_field = {}
    for f in bundle.facts:
        facts_by_field.setdefault(f["field"], f)

    rows: list[dict[str, Any]] = []
    for ev in bundle.audit_events:
        payload = ev.get("payload") or {}
        ovr = ovr_by_id.get(ev.get("entity_id") or "") if ev.get("event_type") == "HUMAN_OVERRIDE_RECORDED" else None
        field_name = (ovr["field"] if ovr else payload.get("field")) or ""

        # Resolve linked Fact and Document metadata (SHA-256, Source File, Page/Section) non-destructively
        linked_fact = facts_by_id.get(ovr["target_id"]) if (ovr and ovr.get("target_type") == "fact") else None
        if linked_fact is None and ev.get("entity_type") in ("fact", "FactRecord"):
            linked_fact = facts_by_id.get(ev.get("entity_id") or "")
        if linked_fact is None and field_name:
            linked_fact = facts_by_field.get(field_name)

        doc_id = (
            payload.get("doc_id")
            or (ev.get("entity_id") if ev.get("entity_type") in ("document", "DocumentArtifact") else None)
            or (ovr["target_id"] if (ovr and ovr.get("target_type") in ("document", "policy_threshold") and ovr["target_id"] in docs_by_id) else None)
            or (linked_fact["doc_id"] if linked_fact else None)
            or ""
        )
        src_file = (
            payload.get("source_file")
            or payload.get("source")
            or payload.get("filename")
            or (docs_by_id[doc_id]["filename"] if doc_id in docs_by_id else None)
            or (linked_fact["source_file"] if linked_fact else None)
            or ""
        )
        if not doc_id and src_file in docs_by_name:
            doc_id = docs_by_name[src_file]["doc_id"]
        sha256 = (
            payload.get("sha256")
            or (docs_by_id[doc_id]["sha256"] if doc_id in docs_by_id else None)
            or ""
        )
        page_or_sec = (
            payload.get("page_or_section")
            or payload.get("section_id")
            or payload.get("page")
            or payload.get("page_number")
            or (linked_fact.get("page_or_section") if linked_fact else None)
            or ""
        )
        orig_val = ""
        for cand in (
            ovr["old_value"] if ovr else None,
            payload.get("original_extracted_value"),
            payload.get("old_value"),
            payload.get("value"),
            linked_fact["value"] if linked_fact else None,
        ):
            if cand is not None and cand != "":
                orig_val = cand
                break
        adj_val = ""
        for cand in (
            ovr["new_value"] if ovr else None,
            payload.get("reviewer_adjusted_value"),
            payload.get("new_value"),
        ):
            if cand is not None and cand != "":
                adj_val = cand
                break
        reviewer = (ovr["reviewer"] if ovr else payload.get("reviewer")) or ""
        rationale = (ovr["rationale"] if ovr else payload.get("rationale") or payload.get("reason")) or ""
        actor = ev["actor"]
        user_role = (
            payload.get("user_role")
            or payload.get("role")
            or (f"Reviewer: {reviewer}" if reviewer else ("Automated Agent / System" if actor.startswith("agent_") or actor in ("system", "auditor", "committee_chair") else f"User: {actor}"))
        )

        rows.append({
            "id": ev["id"],
            "case_id": ev["case_id"],
            "timestamp": ev["ts"],
            "actor": actor,
            "user_role": user_role,
            "event_type": ev["event_type"],
            "entity_type": ev.get("entity_type") or "",
            "entity_id": ev.get("entity_id") or "",
            "document_id": doc_id,
            "sha256": sha256,
            "source_file": src_file,
            "source": src_file,
            "page_or_section": page_or_sec,
            "page": payload.get("page") or payload.get("page_number") or (linked_fact.get("page_number") if linked_fact else "") or "",
            "field": field_name,
            "original_extracted_value": orig_val,
            "reviewer_adjusted_value": adj_val,
            "old_value": (ovr["old_value"] if ovr else payload.get("old_value")) or "",
            "new_value": (ovr["new_value"] if ovr else payload.get("new_value")) or "",
            "reviewer": reviewer,
            "rationale": rationale,
            "version": ev["version"],
            "original_value_immutable": True,
            "payload": payload,
        })
    return rows


def export_audit_trail_json(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    """Export immutable chronological audit trail as UTF-8 JSON bytes."""
    rows = _audit_trail_rows(bundle)
    doc = {
        "case_id": bundle.case_id,
        "case_name": bundle.case_name,
        "issuer": bundle.issuer,
        "version": bundle.version,
        "generated_at": bundle.generated_at,
        "original_values_preserved": True,
        "event_count": len(rows),
        "events": rows,
    }
    data = json.dumps(doc, indent=2, default=str).encode("utf-8")
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data


def export_audit_trail_csv(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    """Export immutable chronological audit trail as UTF-8 CSV bytes."""
    rows = _audit_trail_rows(bundle)
    fieldnames = [
        "id", "case_id", "timestamp", "actor", "user_role", "event_type", "entity_type", "entity_id",
        "document_id", "sha256", "source_file", "page_or_section", "field",
        "original_extracted_value", "reviewer_adjusted_value",
        "source", "page", "old_value", "new_value", "reviewer", "rationale",
        "version", "original_value_immutable", "payload_json",
    ]
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for r in rows:
        out_row = {k: r[k] for k in fieldnames if k != "payload_json"}
        out_row["payload_json"] = json.dumps(r["payload"], default=str)
        writer.writerow(out_row)
    data = buf.getvalue().encode("utf-8")
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data
