"""Draft IC Note (.docx & .pdf) Builder using python-docx and reportlab.

Enforces Invariants 1-4:
- Uses strictly VERIFIED claims + human Overrides as ground truth.
- Attaches inline citations and explicit provenance tags ([EXTRACTED], [CALCULATED], [AI-SYNTHESIS]).
- Preserves MANUAL_REVIEW, ESCALATED, and MISSING_FIELD notices explicitly without fabricating values.
- Includes verbatim Committee Dissent Log, Entity Graph anomalies (CITED_FACT vs LABELED_HYPOTHESIS),
  and Human Sign-Off Block with version stamp (v{version}).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..core.enums import ClaimTag, PolicyResult
from .bundle import CaseDeliverableBundle, ParsedClaim, format_citations_inline

NAVY_RGB = RGBColor(0x1E, 0x3A, 0x5F)
WARN_RGB = RGBColor(0x99, 0x1B, 0x1B)
MUTED_RGB = RGBColor(0x47, 0x55, 0x69)

TAG_LABEL = {
    ClaimTag.EXTRACTED.value: "[EXTRACTED]",
    ClaimTag.CALCULATED.value: "[CALCULATED]",
    ClaimTag.AI_SYNTHESIS.value: "[AI-SYNTHESIS]",
}


@dataclass
class MemoTable:
    headers: list[str]
    rows: list[list[str]]


@dataclass
class MemoSection:
    title: str
    paragraphs: list[str] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)
    tables: list[MemoTable] = field(default_factory=list)


def _fmt_num(val: Optional[float], digits: int = 2, suffix: str = "") -> str:
    if val is None:
        return "N/A"
    return f"{val:,.{digits}f}{suffix}"


def _claim_line(c: ParsedClaim) -> str:
    tag = TAG_LABEL.get(c.claim_type, f"[{c.claim_type}]")
    cits = format_citations_inline(c.citations)
    cit_str = f" [{cits}]" if cits else ""
    return f"{tag} {c.statement}{cit_str}"


def _claims_for(bundle: CaseDeliverableBundle, *agents: str) -> list[ParsedClaim]:
    return [c for c in bundle.verified_claims if c.owner_agent in agents]


def _compose_ic_note_sections(bundle: CaseDeliverableBundle) -> list[MemoSection]:
    """Assemble the 11 institutional IC Note sections from verified ground truth."""
    sections: list[MemoSection] = []

    pol_status = bundle.policy_report.overall_status.value if bundle.policy_report else PolicyResult.MANUAL_REVIEW.value
    open_excs = [e for e in bundle.exceptions if e["status"] == "OPEN"]

    # 1. Executive Summary
    sec1 = MemoSection(title="1. Executive Summary")
    sec1.paragraphs.append(
        f"Issuer: {bundle.issuer} | Case: {bundle.case_name} ({bundle.case_id}) | "
        f"Deliverable Version: v{bundle.version} | Policy Gate Status: {pol_status}."
    )
    sec1.paragraphs.append(
        "GOVERNANCE NOTICE: DRISHTI is strictly a decision-support platform and makes zero automated investment decisions. "
        "All assertions below are sourced strictly from Audit-Gate VERIFIED claims and recorded human Overrides."
    )
    if bundle.escalated_claims or open_excs or pol_status == PolicyResult.MANUAL_REVIEW.value:
        sec1.bullets.append(
            f"[GOVERNANCE GATE] Policy Overall Status={pol_status}; Open Exceptions={len(open_excs)}; "
            f"ESCALATED Claims Excluded={len(bundle.escalated_claims)}; Missing Mandatory Fields={len(bundle.missing_fields)}."
        )
    floor_v, floor_p = bundle.issue_params.get("price_band_floor", (None, "MISSING_FIELD"))
    cap_v, cap_p = bundle.issue_params.get("price_band_cap", (None, "MISSING_FIELD"))
    fresh_v, _ = bundle.issue_params.get("fresh_issue_size_mn", (None, "MISSING_FIELD"))
    ofs_v, _ = bundle.issue_params.get("ofs_size_mn", (None, "MISSING_FIELD"))
    tot_v = (fresh_v + ofs_v) if (fresh_v is not None and ofs_v is not None) else None
    sec1.bullets.append(
        f"[EXTRACTED] Price Band: Rs {_fmt_num(floor_v)} to Rs {_fmt_num(cap_v)}/share (provenance: {cap_p}); "
        f"Total Issue Size: Rs {_fmt_num(tot_v)} mn (Fresh Rs {_fmt_num(fresh_v)} mn / OFS Rs {_fmt_num(ofs_v)} mn)."
    )
    if bundle.valuation_report:
        vr = bundle.valuation_report
        sec1.bullets.append(
            f"[CALCULATED] At Cap Price (Rs {_fmt_num(vr.cap.price_per_share)}), Implied Market Cap is "
            f"Rs {_fmt_num(vr.cap.market_cap_cr.unrounded_value)} Cr, P/E is {_fmt_num(vr.cap.pe.unrounded_value)}x, "
            f"and EV/EBITDA is {_fmt_num(vr.cap.ev_ebitda.unrounded_value)}x."
        )
    sections.append(sec1)

    # 2. Company & Industry Profile
    sec2 = MemoSection(title="2. Company & Industry Profile")
    sec2.paragraphs.append(
        f"[EXTRACTED] {bundle.issuer} is evaluated from {len(bundle.documents)} ingested artifact(s) following "
        "strict 6-tier source precedence (RHP > Exchange/Issuer/LM > Anchor > Investment Policy > Public Snapshots > Prior Notes)."
    )
    ext_claims = _claims_for(bundle, "agent_06_news", "agent_08_sentiment")
    for c in ext_claims:
        sec2.bullets.append(_claim_line(c) + " (Contextual signal only; never valuation proof.)")
    if bundle.entity_graph:
        nodes = bundle.entity_graph.get("nodes", [])
        edges = bundle.entity_graph.get("links", bundle.entity_graph.get("edges", []))
        sec2.bullets.append(
            f"[EXTRACTED] Forensic Entity Graph comprises {len(nodes)} resolved entities (promoters, directors, auditors, "
            f"lenders, customers, suppliers, litigants) and {len(edges)} relationship edges."
        )
    sections.append(sec2)

    # 3. Offer Structure & Objects
    sec3 = MemoSection(title="3. Offer Structure & Objects")
    obj_v, obj_p = bundle.issue_params.get("objects_of_issue", (None, "MISSING_FIELD"))
    lot_v, _ = bundle.issue_params.get("lot_size", (None, "MISSING_FIELD"))
    fv_v, _ = bundle.issue_params.get("face_value", (None, "MISSING_FIELD"))
    sec3.tables.append(
        MemoTable(
            headers=["Offer Component", "Value", "Provenance / Notes"],
            rows=[
                ["Price Band (Floor - Cap)", f"Rs {_fmt_num(floor_v)} - Rs {_fmt_num(cap_v)}", cap_p],
                ["Face Value", f"Rs {_fmt_num(fv_v, 0)}", bundle.issue_params.get("face_value", (None, "MISSING_FIELD"))[1]],
                ["Minimum Lot Size", _fmt_num(lot_v, 0, " shares"), bundle.issue_params.get("lot_size", (None, "MISSING_FIELD"))[1]],
                ["Fresh Issue Size", f"Rs {_fmt_num(fresh_v)} mn", bundle.issue_params.get("fresh_issue_size_mn", (None, "MISSING_FIELD"))[1]],
                ["Offer for Sale (OFS)", f"Rs {_fmt_num(ofs_v)} mn", bundle.issue_params.get("ofs_size_mn", (None, "MISSING_FIELD"))[1]],
                ["Total Issue Size", f"Rs {_fmt_num(tot_v)} mn", "CALCULATED" if tot_v is not None else "MISSING_FIELD"],
                ["Objects of the Issue", str(obj_v) if obj_v else "N/A (MISSING_FIELD)", obj_p],
            ],
        )
    )
    for c in _claims_for(bundle, "agent_01_discovery", "agent_02_extractor"):
        sec3.bullets.append(_claim_line(c))
    sections.append(sec3)

    # 4. Restated Financial Analysis
    sec4 = MemoSection(title="4. Restated Financial Analysis")
    if bundle.financial_report and bundle.financial_periods:
        fin_rows: list[list[str]] = []
        pm_by_period = {pm.period: pm for pm in bundle.financial_report.periods}
        for p in bundle.financial_periods:
            pm = pm_by_period.get(p.period)
            fin_rows.append([
                p.period,
                _fmt_num(p.revenue),
                _fmt_num(p.ebitda),
                _fmt_num(pm.ebitda_margin.unrounded_value if pm else None, 2, "%"),
                _fmt_num(p.pat),
                _fmt_num(pm.pat_margin.unrounded_value if pm else None, 2, "%"),
                _fmt_num(pm.roe.unrounded_value if pm else None, 2, "%"),
                _fmt_num(pm.ocf_to_pat.unrounded_value if pm else None, 2, "%"),
            ])
        sec4.tables.append(
            MemoTable(
                headers=["Period", "Revenue (mn)", "EBITDA (mn)", "EBITDA %", "PAT (mn)", "PAT %", "ROE %", "OCF/PAT %"],
                rows=fin_rows,
            )
        )
        if bundle.financial_report.all_flags:
            sec4.paragraphs.append(
                f"[CALCULATED] Engine Edge-Case Flags: {', '.join(bundle.financial_report.all_flags)}."
            )
    else:
        sec4.paragraphs.append("[MISSING_FIELD] Restated financial periods unavailable (N/A).")
    for c in _claims_for(bundle, "agent_03_financial"):
        sec4.bullets.append(_claim_line(c))
    sections.append(sec4)

    # 5. Strengths
    sec5 = MemoSection(title="5. Key Credit & Equity Strengths")
    strengths_added = False
    if bundle.financial_report and bundle.financial_report.revenue_cagr and bundle.financial_report.revenue_cagr.unrounded_value is not None:
        cagr = bundle.financial_report.revenue_cagr
        sec5.bullets.append(f"[CALCULATED] Multi-year revenue CAGR ({cagr.period}) of {_fmt_num(cagr.unrounded_value, 2, '%')}.")
        strengths_added = True
    prof_3y, _ = (bundle.best_facts.get(("restated_profitability_3y", "FY2023-FY2025"), {}).get("value"), "")
    if prof_3y:
        sec5.bullets.append("[EXTRACTED] Positive restated Profit After Tax across all three preceding financial years.")
        strengths_added = True
    if not strengths_added:
        sec5.bullets.append("[MISSING_FIELD] Insufficient verified data to assert quantitative strengths (N/A).")
    sections.append(sec5)

    # 6. Cash-Ranked Risks
    sec6 = MemoSection(title="6. Cash-Ranked Risks & Governance Exceptions")
    for c in _claims_for(bundle, "bear_challenger"):
        if c.metric_key == "bear_cash_ranked_risks" and isinstance(c.value, dict):
            for r_txt in c.value.get("ranked_risks", []):
                sec6.bullets.append(f"[AI-SYNTHESIS] {r_txt} [{format_citations_inline(c.citations)}]")
        else:
            sec6.bullets.append(_claim_line(c))
    if bundle.missing_fields:
        sec6.bullets.append(
            f"[MISSING_FIELD] Mandatory RHP fields missing (not fabricated): {', '.join(bundle.missing_fields)}."
        )
    if open_excs:
        exc_rows = [[e["category"], e["severity"], e["status"], e["description"]] for e in open_excs]
        sec6.tables.append(MemoTable(headers=["Category", "Severity", "Status", "Description"], rows=exc_rows))
    if bundle.escalated_claims:
        esc_rows = [
            [ec.id[:10], ec.owner_agent, "ESCALATED", ec.failure_reason or "Audit check failed"]
            for ec in bundle.escalated_claims
        ]
        sec6.paragraphs.append(
            "ESCALATED CLAIMS NOTICE: The following claims failed the Independent Auditor gate after max retries "
            "and are strictly EXCLUDED from verified assertions:"
        )
        sec6.tables.append(MemoTable(headers=["Claim ID", "Owner", "Status", "Failure Reason"], rows=esc_rows))
    sections.append(sec6)

    # 7. Valuation & Peer Multiples
    sec7 = MemoSection(title="7. Valuation & Peer Multiples")
    if bundle.valuation_report:
        vr = bundle.valuation_report
        sec7.tables.append(
            MemoTable(
                headers=["Metric", "Floor Price", "Cap Price"],
                rows=[
                    ["Issue Price (INR)", _fmt_num(vr.floor.price_per_share), _fmt_num(vr.cap.price_per_share)],
                    ["Post-Issue Shares (mn)", _fmt_num(vr.floor.post_issue_shares_mn, 3), _fmt_num(vr.cap.post_issue_shares_mn, 3)],
                    ["Implied Market Cap (INR Cr)", _fmt_num(vr.floor.market_cap_cr.unrounded_value), _fmt_num(vr.cap.market_cap_cr.unrounded_value)],
                    ["Implied EV (INR mn)", _fmt_num(vr.floor.enterprise_value_mn.unrounded_value), _fmt_num(vr.cap.enterprise_value_mn.unrounded_value)],
                    ["Implied P/E (x)", _fmt_num(vr.floor.pe.unrounded_value, 2, "x"), _fmt_num(vr.cap.pe.unrounded_value, 2, "x")],
                    ["Implied P/B (x)", _fmt_num(vr.floor.pb.unrounded_value, 2, "x"), _fmt_num(vr.cap.pb.unrounded_value, 2, "x")],
                    ["Implied EV/EBITDA (x)", _fmt_num(vr.floor.ev_ebitda.unrounded_value, 2, "x"), _fmt_num(vr.cap.ev_ebitda.unrounded_value, 2, "x")],
                ],
            )
        )
        if vr.sensitivity:
            sens_rows = [
                [
                    s.scenario,
                    s.basis_multiple.upper(),
                    _fmt_num(s.applied_multiple.unrounded_value, 2, "x"),
                    f"Rs {_fmt_num(s.implied_price.unrounded_value)}",
                    _fmt_num(s.upside_vs_cap_pct.unrounded_value, 2, "%"),
                ]
                for s in vr.sensitivity
            ]
            sec7.tables.append(
                MemoTable(headers=["Scenario", "Basis", "Applied Mult.", "Implied Price", "vs Cap (%)"], rows=sens_rows)
            )
    else:
        sec7.paragraphs.append("[MISSING_FIELD] Valuation multiples unavailable due to missing verified inputs (N/A).")
    for c in _claims_for(bundle, "agent_04_valuation"):
        sec7.bullets.append(_claim_line(c))
    sections.append(sec7)

    # 8. Anchor Assessment
    sec8 = MemoSection(title="8. Anchor Investor Assessment")
    anc_timing, anc_prov = bundle.anchor_info.get("timing", (None, "MISSING_FIELD"))
    anc_docs = bundle.anchor_info.get("documents", [])
    sec8.bullets.append(
        f"[EXTRACTED] Anchor Allocation Timing: {anc_timing or 'N/A'} (Provenance: {anc_prov}; "
        f"Documents: {', '.join(d['filename'] for d in anc_docs) if anc_docs else 'None'})."
    )
    if not bundle.anchor_info.get("allocations"):
        sec8.bullets.append(
            "[MISSING_FIELD] Granular investor-wise anchor allotment table is N/A pending post-anchor investor list ingestion."
        )
    sections.append(sec8)

    # 9. Policy Compliance Status
    sec9 = MemoSection(title="9. AU Bank Policy Compliance & Exposure Limits")
    if bundle.policy_report:
        pr = bundle.policy_report
        sec9.paragraphs.append(
            f"[CALCULATED] Overall Policy Gate Status: {pr.overall_status.value} "
            f"(PASS={pr.summary_counts.get('PASS', 0)}, FAIL={pr.summary_counts.get('FAIL', 0)}, "
            f"CONDITIONAL={pr.summary_counts.get('CONDITIONAL', 0)}, "
            f"MANUAL_REVIEW={pr.summary_counts.get('MANUAL_REVIEW', 0)})."
        )
        if pr.overall_status == PolicyResult.MANUAL_REVIEW:
            sec9.paragraphs.append(
                "OCR SAFETY GATE ACTIVE: Scanned policy thresholds remain MANUAL_REVIEW until a human reviewer "
                "records an explicit confirmation Override."
            )
        sec9.tables.append(
            MemoTable(
                headers=["#", "Rule", "Threshold", "Observed", "Status", "OCR Gated"],
                rows=[
                    [
                        str(r.rule_number), r.title, r.threshold_display, r.observed_display,
                        r.status.value, "YES" if r.ocr_gated else "NO",
                    ]
                    for r in pr.rules
                ],
            )
        )
        if pr.exposure_checks:
            sec9.tables.append(
                MemoTable(
                    headers=["Limit", "Existing (Cr)", "Proposed (Cr)", "Post-Deal (Cr)", "Limit (Cr)", "Util %", "Headroom (Cr)", "Status"],
                    rows=[
                        [
                            e.limit_name,
                            _fmt_num(e.existing_cr),
                            _fmt_num(e.proposed_cr),
                            _fmt_num(e.post_deal_exposure_cr.unrounded_value),
                            _fmt_num(e.limit_cr),
                            _fmt_num(e.utilization_pct.unrounded_value, 2, "%"),
                            _fmt_num(e.headroom_cr.unrounded_value),
                            e.status.value,
                        ]
                        for e in pr.exposure_checks
                    ],
                )
            )
    else:
        sec9.paragraphs.append("[MANUAL_REVIEW] Policy compliance evaluation not yet executed.")
    sections.append(sec9)

    # 10. Bear Case & Dissent Log
    sec10 = MemoSection(title="10. Bear Case, Forensic Anomalies & Committee Dissent Log")
    if bundle.dissents:
        sec10.paragraphs.append(
            "Committee Chair Policy: Specialist disagreements are preserved verbatim below and NEVER averaged."
        )
        sec10.tables.append(
            MemoTable(
                headers=["Topic", "Agent A", "View A (Verbatim)", "Agent B", "View B (Verbatim)"],
                rows=[[d["topic"], d["agent_a"], d["view_a"], d["agent_b"], d["view_b"]] for d in bundle.dissents],
            )
        )
    else:
        sec10.paragraphs.append("No unresolved inter-agent dissent entries recorded.")

    if bundle.anomalies:
        sec10.tables.append(
            MemoTable(
                headers=["Forensic Rule", "Evidence Classification", "Severity", "Detail"],
                rows=[
                    [a.get("rule", ""), a.get("evidence_type", "LABELED_HYPOTHESIS"), a.get("severity", ""), a.get("detail", "")]
                    for a in bundle.anomalies
                ],
            )
        )
    for c in _claims_for(bundle, "agent_07_detective"):
        sec10.bullets.append(_claim_line(c))
    sections.append(sec10)

    # 11. Human Sign-Off Block
    sec11 = MemoSection(title="11. Human Governance & Sign-Off Block")
    if bundle.overrides:
        sec11.tables.append(
            MemoTable(
                headers=["Version", "Target", "Field", "New Value", "Reviewer", "Rationale"],
                rows=[
                    [f"v{o['version']}", o["target_type"], o["field"], str(o["new_value"]), o["reviewer"], o["rationale"]]
                    for o in bundle.overrides
                ],
            )
        )
    sec11.tables.append(
        MemoTable(
            headers=["Sign-Off Field", "Entry / Status"],
            rows=[
                ["Case Version", f"v{bundle.version} (Status: {bundle.case_status})"],
                ["Generated At (UTC)", bundle.generated_at],
                ["Verified Claims / Escalated Claims", f"{len(bundle.verified_claims)} VERIFIED / {len(bundle.escalated_claims)} ESCALATED"],
                ["Policy Gate Status", pol_status],
                ["DCM Analyst Reviewer", "______________________________ (Date: ______________)"],
                ["Credit / Risk Committee Approver", "______________________________ (Date: ______________)"],
                ["Decision Rationale / Conditions", "Human decision required; DRISHTI makes zero automated investment decisions."],
            ],
        )
    )
    sections.append(sec11)
    return sections


def build_ic_note_docx(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    """Build Draft IC Note .docx using python-docx and return raw bytes."""
    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.65)
        sec.bottom_margin = Inches(0.65)
        sec.left_margin = Inches(0.65)
        sec.right_margin = Inches(0.65)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r_title = title_p.add_run(f"AU BANK DCM — DRAFT INVESTMENT COMMITTEE NOTE (v{bundle.version})")
    r_title.bold = True
    r_title.font.size = Pt(15)
    r_title.font.color.rgb = NAVY_RGB

    sub_p = doc.add_paragraph()
    r_sub = sub_p.add_run(f"Issuer: {bundle.issuer} | Case: {bundle.case_name} | Generated: {bundle.generated_at}")
    r_sub.font.size = Pt(9.5)
    r_sub.font.color.rgb = MUTED_RGB

    if bundle.is_synthetic_fixture:
        warn_p = doc.add_paragraph()
        rw = warn_p.add_run("SYNTHETIC FIXTURE WARNING: Illustrative test figures only — not from actual Tonbo RHP.")
        rw.bold = True
        rw.font.size = Pt(9.5)
        rw.font.color.rgb = WARN_RGB

    for section in _compose_ic_note_sections(bundle):
        h = doc.add_heading(section.title, level=2)
        for run in h.runs:
            run.font.color.rgb = NAVY_RGB
        for para in section.paragraphs:
            p = doc.add_paragraph(para)
            for run in p.runs:
                run.font.size = Pt(9.5)
        for b in section.bullets:
            p = doc.add_paragraph(b, style="List Bullet")
            for run in p.runs:
                run.font.size = Pt(9.5)
        for tbl in section.tables:
            t = doc.add_table(rows=1 + len(tbl.rows), cols=len(tbl.headers))
            t.style = "Table Grid"
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            for ci, h_txt in enumerate(tbl.headers):
                cell = t.rows[0].cells[ci]
                cell.text = h_txt
                for p in cell.paragraphs:
                    for run in p.runs:
                        run.bold = True
                        run.font.size = Pt(8.5)
                        run.font.color.rgb = NAVY_RGB
            for ri, row_vals in enumerate(tbl.rows, start=1):
                for ci, val in enumerate(row_vals):
                    cell = t.rows[ri].cells[ci]
                    cell.text = str(val)
                    for p in cell.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(8.5)
            doc.add_paragraph()

    buf = BytesIO()
    doc.save(buf)
    data = buf.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data


def _esc_xml(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def build_ic_note_pdf(bundle: CaseDeliverableBundle, output_path: Path | None = None) -> bytes:
    """Build Draft IC Note .pdf using reportlab and return raw bytes."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"DRISHTI IC Note - {bundle.issuer} (v{bundle.version})",
    )
    styles = getSampleStyleSheet()
    st_title = ParagraphStyle(
        "DrishtiTitle", parent=styles["Heading1"], fontSize=14, leading=17, textColor=colors.HexColor("#1E3A5F"), spaceAfter=4
    )
    st_sub = ParagraphStyle(
        "DrishtiSub", parent=styles["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#475569"), spaceAfter=6
    )
    st_warn = ParagraphStyle(
        "DrishtiWarn", parent=styles["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#991B1B"), spaceAfter=6
    )
    st_h2 = ParagraphStyle(
        "DrishtiH2", parent=styles["Heading2"], fontSize=11, leading=14, textColor=colors.HexColor("#1E3A5F"), spaceBefore=8, spaceAfter=4
    )
    st_body = ParagraphStyle("DrishtiBody", parent=styles["Normal"], fontSize=8.5, leading=11, spaceAfter=3)
    st_cell = ParagraphStyle("DrishtiCell", parent=styles["Normal"], fontSize=7.5, leading=9.5)
    st_th = ParagraphStyle("DrishtiTh", parent=styles["Normal"], fontSize=7.5, leading=9.5, textColor=colors.white)

    story: list[Any] = [
        Paragraph(_esc_xml(f"AU BANK DCM — DRAFT INVESTMENT COMMITTEE NOTE (v{bundle.version})"), st_title),
        Paragraph(_esc_xml(f"Issuer: {bundle.issuer} | Case: {bundle.case_name} | Generated: {bundle.generated_at}"), st_sub),
    ]
    if bundle.is_synthetic_fixture:
        story.append(
            Paragraph("<b>SYNTHETIC FIXTURE WARNING:</b> Illustrative test figures only — not from actual Tonbo RHP.", st_warn)
        )

    avail_w = A4[0] - 28 * mm
    for section in _compose_ic_note_sections(bundle):
        story.append(Paragraph(_esc_xml(section.title), st_h2))
        for para in section.paragraphs:
            story.append(Paragraph(_esc_xml(para), st_body))
        for b in section.bullets:
            story.append(Paragraph(f"&bull; {_esc_xml(b)}", st_body))
        for tbl in section.tables:
            ncols = len(tbl.headers)
            col_w = [avail_w / ncols] * ncols
            tdata = [[Paragraph(f"<b>{_esc_xml(h)}</b>", st_th) for h in tbl.headers]]
            for r in tbl.rows:
                tdata.append([Paragraph(_esc_xml(str(c)), st_cell) for c in r])
            rl_tbl = Table(tdata, colWidths=col_w, repeatRows=1)
            rl_tbl.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ])
            )
            story.append(rl_tbl)
            story.append(Spacer(1, 5))

    doc.build(story)
    data = buf.getvalue()
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
    return data
