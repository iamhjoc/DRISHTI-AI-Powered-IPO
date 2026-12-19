"""Phase 4.1 Deliverables API: Excel Working, Draft IC Note (DOCX/PDF), Exception Report, Audit Trail & Sign-Off."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ..builders import (
    CaseNotFoundError,
    build_exception_report_dict,
    export_audit_trail_csv,
    export_audit_trail_json,
    export_excel_bytes,
    export_exception_report_json,
    export_exception_report_pdf,
    export_exception_report_xlsx,
    build_ic_note_docx,
    build_ic_note_pdf,
    load_deliverable_bundle,
)
from ..core import config
from ..db.models import CaseFile
from ..services.audit_log import record_event
from .routes import get_db

router = APIRouter()

MEDIA_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MEDIA_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MEDIA_PDF = "application/pdf"
MEDIA_CSV = "text/csv; charset=utf-8"
MEDIA_JSON = "application/json"


class SignOffRequest(BaseModel):
    reviewer: str = Field(min_length=1)
    decision: Literal["APPROVED_FOR_COMMITTEE", "CONDITIONAL_HOLD", "DECLINED"] = "APPROVED_FOR_COMMITTEE"
    rationale: str = Field(min_length=1)

    @field_validator("reviewer", "rationale")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v


def _safe_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")
    return slug or "IPO_Case"


def _export_dir(case_id: str, version: int) -> Path:
    return config.DATA_DIR / "exports" / case_id / f"v{version}"


def _bundle_or_404(db: Session, case_id: str):
    try:
        return load_deliverable_bundle(db, case_id)
    except CaseNotFoundError:
        raise HTTPException(404, "case not found")


def _manifest(bundle) -> dict:
    pol_status = bundle.policy_report.overall_status.value if bundle.policy_report else None
    open_exc = sum(1 for e in bundle.exceptions if e["status"] == "OPEN")
    return {
        "case_id": bundle.case_id,
        "case_name": bundle.case_name,
        "issuer": bundle.issuer,
        "case_status": bundle.case_status,
        "version": bundle.version,
        "version_label": f"v{bundle.version}",
        "verified_claims_count": len(bundle.verified_claims),
        "escalated_claims_count": len(bundle.escalated_claims),
        "open_exceptions_count": open_exc,
        "dissent_count": len(bundle.dissents),
        "override_count": len(bundle.overrides),
        "policy_overall_status": pol_status,
        "deliverables": {
            "excel": f"/api/cases/{bundle.case_id}/deliverables/excel",
            "ic_note_docx": f"/api/cases/{bundle.case_id}/deliverables/ic-note.docx",
            "ic_note_pdf": f"/api/cases/{bundle.case_id}/deliverables/ic-note.pdf",
            "exceptions_json": f"/api/cases/{bundle.case_id}/deliverables/exceptions?format=json",
            "exceptions_xlsx": f"/api/cases/{bundle.case_id}/deliverables/exceptions?format=xlsx",
            "exceptions_pdf": f"/api/cases/{bundle.case_id}/deliverables/exceptions.pdf",
            "audit_json": f"/api/cases/{bundle.case_id}/deliverables/audit?format=json",
            "audit_csv": f"/api/cases/{bundle.case_id}/deliverables/audit?format=csv",
        },
        "reference_templates": bundle.reference_templates,
    }


@router.get("/api/cases/{case_id}/deliverables")
def get_deliverables_manifest(case_id: str, db: Session = Depends(get_db)):
    bundle = _bundle_or_404(db, case_id)
    return _manifest(bundle)


@router.get("/api/cases/{case_id}/workbench")
def get_workbench_summary(case_id: str, db: Session = Depends(get_db)):
    """Verified-only + Override-aware workbench snapshot for the 6-tab React UI."""
    bundle = _bundle_or_404(db, case_id)
    res = _manifest(bundle)
    res["generated_at"] = bundle.generated_at
    res["is_synthetic_fixture"] = bundle.is_synthetic_fixture
    res["unverified_claim_counts"] = bundle.unverified_claim_counts
    res["missing_fields"] = bundle.missing_fields
    res["issue_params"] = {
        k: {"value": v[0], "provenance": v[1]} for k, v in bundle.issue_params.items()
    }
    res["anchor_info"] = {
        "timing": {"value": bundle.anchor_info["timing"][0], "provenance": bundle.anchor_info["timing"][1]}
        if bundle.anchor_info.get("timing")
        else None,
        "documents": bundle.anchor_info.get("documents", []),
        "allocations": bundle.anchor_info.get("allocations", []),
        "summary": bundle.anchor_info.get("summary"),
    }
    res["financial_report"] = bundle.financial_report.model_dump() if bundle.financial_report else None
    res["financial_periods"] = [p.model_dump() for p in bundle.financial_periods]
    res["valuation_report"] = bundle.valuation_report.model_dump() if bundle.valuation_report else None
    res["policy_report"] = bundle.policy_report.model_dump() if bundle.policy_report else None
    res["market_snapshot"] = bundle.market_snapshot
    res["exception_summary"] = build_exception_report_dict(bundle)
    res["escalated_claims"] = [
        {
            "id": c.id,
            "owner_agent": c.owner_agent,
            "statement": c.statement,
            "status": c.status,
            "retry_count": c.retry_count,
            "failure_reason": c.failure_reason,
            "citations": c.citations,
        }
        for c in bundle.escalated_claims
    ]
    return res


@router.post("/api/cases/{case_id}/deliverables/generate")
def generate_all_deliverables(case_id: str, db: Session = Depends(get_db)):
    bundle = _bundle_or_404(db, case_id)
    slug = _safe_slug(bundle.issuer)
    out_dir = _export_dir(case_id, bundle.version)
    v = bundle.version

    files = {
        "excel": out_dir / f"{slug}_IPO_Working_v{v}.xlsx",
        "ic_note_docx": out_dir / f"{slug}_IC_Note_v{v}.docx",
        "ic_note_pdf": out_dir / f"{slug}_IC_Note_v{v}.pdf",
        "exceptions_json": out_dir / f"{slug}_Exceptions_v{v}.json",
        "exceptions_xlsx": out_dir / f"{slug}_Exceptions_v{v}.xlsx",
        "audit_json": out_dir / f"{slug}_Audit_Trail_v{v}.json",
        "audit_csv": out_dir / f"{slug}_Audit_Trail_v{v}.csv",
    }

    export_excel_bytes(bundle, files["excel"])
    build_ic_note_docx(bundle, files["ic_note_docx"])
    build_ic_note_pdf(bundle, files["ic_note_pdf"])
    export_exception_report_json(bundle, files["exceptions_json"])
    export_exception_report_xlsx(bundle, files["exceptions_xlsx"])
    exceptions_pdf_path = out_dir / f"{slug}_Exceptions_v{v}.pdf"
    export_exception_report_pdf(bundle, exceptions_pdf_path)
    export_audit_trail_json(bundle, files["audit_json"])
    export_audit_trail_csv(bundle, files["audit_csv"])

    record_event(
        db,
        actor="agent_10_builder",
        event_type="DELIVERABLES_GENERATED",
        case_id=case_id,
        entity_type="case",
        entity_id=case_id,
        payload={
            "version": v,
            "files": {k: str(p.name) for k, p in files.items()},
            "exceptions_pdf": exceptions_pdf_path.name,
        },
        version=v,
    )
    res = _manifest(bundle)
    res["generated_files"] = {k: str(p) for k, p in files.items()}
    res["exceptions_pdf_path"] = str(exceptions_pdf_path)
    return res


@router.get("/api/cases/{case_id}/deliverables/excel")
def download_excel(case_id: str, db: Session = Depends(get_db)):
    bundle = _bundle_or_404(db, case_id)
    fname = f"{_safe_slug(bundle.issuer)}_IPO_Working_v{bundle.version}.xlsx"
    data = export_excel_bytes(bundle)
    return Response(
        content=data,
        media_type=MEDIA_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/cases/{case_id}/deliverables/ic-note.docx")
def download_ic_note_docx(case_id: str, db: Session = Depends(get_db)):
    bundle = _bundle_or_404(db, case_id)
    fname = f"{_safe_slug(bundle.issuer)}_IC_Note_v{bundle.version}.docx"
    data = build_ic_note_docx(bundle)
    return Response(
        content=data,
        media_type=MEDIA_DOCX,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/cases/{case_id}/deliverables/ic-note.pdf")
def download_ic_note_pdf(case_id: str, db: Session = Depends(get_db)):
    bundle = _bundle_or_404(db, case_id)
    fname = f"{_safe_slug(bundle.issuer)}_IC_Note_v{bundle.version}.pdf"
    data = build_ic_note_pdf(bundle)
    return Response(
        content=data,
        media_type=MEDIA_PDF,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/cases/{case_id}/deliverables/ic-note")
def download_ic_note(
    case_id: str,
    format: Literal["docx", "pdf"] = Query(default="docx"),
    db: Session = Depends(get_db),
):
    if format == "pdf":
        return download_ic_note_pdf(case_id, db)
    return download_ic_note_docx(case_id, db)


@router.get("/api/cases/{case_id}/deliverables/exceptions")
def download_exceptions(
    case_id: str,
    format: Literal["json", "xlsx", "pdf"] = Query(default="json"),
    db: Session = Depends(get_db),
):
    bundle = _bundle_or_404(db, case_id)
    if format == "xlsx":
        fname = f"{_safe_slug(bundle.issuer)}_Exceptions_v{bundle.version}.xlsx"
        return Response(
            content=export_exception_report_xlsx(bundle),
            media_type=MEDIA_XLSX,
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    if format == "pdf":
        fname = f"{_safe_slug(bundle.issuer)}_Exceptions_v{bundle.version}.pdf"
        return Response(
            content=export_exception_report_pdf(bundle),
            media_type=MEDIA_PDF,
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    return build_exception_report_dict(bundle)


@router.get("/api/cases/{case_id}/deliverables/exceptions.xlsx")
def download_exceptions_xlsx(case_id: str, db: Session = Depends(get_db)):
    return download_exceptions(case_id, format="xlsx", db=db)


@router.get("/api/cases/{case_id}/deliverables/exceptions.pdf")
def download_exceptions_pdf(case_id: str, db: Session = Depends(get_db)):
    return download_exceptions(case_id, format="pdf", db=db)


@router.get("/api/cases/{case_id}/deliverables/exceptions.json")
def download_exceptions_json(case_id: str, db: Session = Depends(get_db)):
    bundle = _bundle_or_404(db, case_id)
    fname = f"{_safe_slug(bundle.issuer)}_Exceptions_v{bundle.version}.json"
    return Response(
        content=export_exception_report_json(bundle),
        media_type=MEDIA_JSON,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/cases/{case_id}/deliverables/audit")
def download_audit(
    case_id: str,
    format: Literal["json", "csv"] = Query(default="json"),
    db: Session = Depends(get_db),
):
    bundle = _bundle_or_404(db, case_id)
    if format == "csv":
        fname = f"{_safe_slug(bundle.issuer)}_Audit_Trail_v{bundle.version}.csv"
        return Response(
            content=export_audit_trail_csv(bundle),
            media_type=MEDIA_CSV,
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    fname = f"{_safe_slug(bundle.issuer)}_Audit_Trail_v{bundle.version}.json"
    return Response(
        content=export_audit_trail_json(bundle),
        media_type=MEDIA_JSON,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/cases/{case_id}/deliverables/audit.csv")
def download_audit_csv(case_id: str, db: Session = Depends(get_db)):
    return download_audit(case_id, format="csv", db=db)


@router.get("/api/cases/{case_id}/deliverables/audit.json")
def download_audit_json(case_id: str, db: Session = Depends(get_db)):
    return download_audit(case_id, format="json", db=db)


@router.post("/api/cases/{case_id}/deliverables/sign-off")
def record_human_sign_off(case_id: str, body: SignOffRequest, db: Session = Depends(get_db)):
    case = db.get(CaseFile, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    case.status = body.decision
    db.flush()
    ev = record_event(
        db,
        actor=body.reviewer,
        event_type="HUMAN_SIGN_OFF_RECORDED",
        case_id=case_id,
        entity_type="case",
        entity_id=case_id,
        payload={"decision": body.decision, "rationale": body.rationale},
        version=case.version,
    )
    return {
        "case_id": case.id,
        "status": case.status,
        "version": case.version,
        "reviewer": body.reviewer,
        "decision": body.decision,
        "audit_event_id": ev.id,
    }
