"""Exception Report (.json / .xlsx) & Immutable Audit Trail (.csv / .json) Builders."""
from __future__ import annotations

import csv
import json
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

import openpyxl

from ..core.enums import ExceptionCategory
from .bundle import CaseDeliverableBundle
from .excel_builder import FONT_BOLD, FONT_TITLE, NAVY_HEADER_FILL, PROVENANCE_FILLS, _autofit, _style_cell, _write_table_header


def build_exception_report_dict(bundle: CaseDeliverableBundle) -> dict[str, Any]:
    """Structured Exception Report categorized across all 6 ExceptionCategory values."""
    by_category: dict[str, list[dict[str, Any]]] = {cat.value: [] for cat in ExceptionCategory}
    for exc in bundle.exceptions:
        cat = exc["category"]
        by_category.setdefault(cat, []).append(exc)

    open_count = sum(1 for e in bundle.exceptions if e["status"] == "OPEN")
    resolved_count = sum(1 for e in bundle.exceptions if e["status"] == "RESOLVED")
    manual_review_rules = (
        list(bundle.policy_report.manual_review_rules) if bundle.policy_report else []
    )

    return {
        "case_id": bundle.case_id,
        "case_name": bundle.case_name,
        "issuer": bundle.issuer,
        "version": bundle.version,
        "generated_at": bundle.generated_at,
        "summary": {
            "total_exceptions": len(bundle.exceptions),
            "open_count": open_count,
            "resolved_count": resolved_count,
            "escalated_claims_count": len(bundle.escalated_claims),
            "manual_review_policy_rules": manual_review_rules,
            "counts_by_category": {k: len(v) for k, v in by_category.items()},
        },
        "categories": by_category,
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

    _autofit(ws)
    _autofit(ws2)

    buf = BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data


def _audit_trail_rows(bundle: CaseDeliverableBundle) -> list[dict[str, Any]]:
    """Build normalized chronological audit trail records including human edit provenance fields."""
    ovr_by_id = {o["id"]: o for o in bundle.overrides}
    rows: list[dict[str, Any]] = []
    for ev in bundle.audit_events:
        payload = ev.get("payload") or {}
        ovr = ovr_by_id.get(ev.get("entity_id") or "") if ev.get("event_type") == "HUMAN_OVERRIDE_RECORDED" else None
        rows.append({
            "id": ev["id"],
            "case_id": ev["case_id"],
            "timestamp": ev["ts"],
            "actor": ev["actor"],
            "event_type": ev["event_type"],
            "entity_type": ev.get("entity_type") or "",
            "entity_id": ev.get("entity_id") or "",
            "field": (ovr["field"] if ovr else payload.get("field")) or "",
            "source": payload.get("source") or payload.get("source_file") or "",
            "page": payload.get("page") or payload.get("page_number") or "",
            "old_value": (ovr["old_value"] if ovr else payload.get("old_value")) or "",
            "new_value": (ovr["new_value"] if ovr else payload.get("new_value")) or "",
            "reviewer": (ovr["reviewer"] if ovr else payload.get("reviewer")) or "",
            "rationale": (ovr["rationale"] if ovr else payload.get("rationale") or payload.get("reason")) or "",
            "version": ev["version"],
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
        "id", "case_id", "timestamp", "actor", "event_type", "entity_type", "entity_id",
        "field", "source", "page", "old_value", "new_value", "reviewer", "rationale",
        "version", "payload_json",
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
