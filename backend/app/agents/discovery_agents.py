"""Stage A: Agent 01 (IPO Discovery & Watchlist) and Agent 02 (SEBI / RHP Research Extractor)."""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.enums import ClaimTag, ExceptionCategory, Severity, SourceTier
from ..db.models import DocumentArtifact, ExceptionItem, FactRecord
from ..ingestion.page_cropper import find_text_bbox
from ..ingestion.pdf_parser import PageText
from ..schemas.claims import CalcLineage, Citation
from ..services.audit_log import record_event
from .contracts import DraftClaimSpec, add_exception_once, load_case_pages, persist_draft_claim

CUR = r"(?:₹|Rs\.?|INR)"
NUM = r"([\d,]+(?:\.\d+)?)"


def _best_fact(facts: list[tuple[FactRecord, int]], field: str, period: str | None = None) -> tuple[FactRecord, int] | None:
    matches = [(f, tier) for f, tier in facts if f.field == field and (period is None or f.period == period)]
    if not matches:
        return None
    matches.sort(key=lambda x: (x[1], -x[0].confidence))
    return matches[0]


def _citation_from_fact(fr: FactRecord) -> Citation:
    return Citation(
        source_file=fr.source_file,
        page_number=fr.page_number or 1,
        section_id=fr.section_id,
        raw_excerpt=fr.raw_excerpt,
        unit=fr.unit,
        period=fr.period,
        confidence_score=fr.confidence,
        validation_status="VALIDATED",
    )


def run_agent_01_discovery(db: Session, case_id: str) -> dict[str, Any]:
    """Agent 01: Issue metadata, lot size, fresh vs OFS split, watchlist priority."""
    rows = list(
        db.execute(
            select(FactRecord, DocumentArtifact.source_tier)
            .join(DocumentArtifact, FactRecord.doc_id == DocumentArtifact.id)
            .where(FactRecord.case_id == case_id)
        ).all()
    )
    pages_by_file = load_case_pages(db, case_id)
    docs = list(db.scalars(select(DocumentArtifact).where(DocumentArtifact.case_id == case_id).order_by(DocumentArtifact.source_tier)))

    # Extract lot_size & face_value if not yet in FactRecords
    rhp_doc = next((d for d in docs if d.source_tier == SourceTier.RHP.value), docs[0] if docs else None)
    lot_size: float | None = None
    lot_cit: Citation | None = None
    if rhp_doc and rhp_doc.filename in pages_by_file:
        for pg in pages_by_file[rhp_doc.filename]:
            m = re.search(r"minimum\s+of\s+(\d+)\s+Equity\s+Shares", pg.text, re.I)
            if m:
                lot_size = float(m.group(1))
                ex = re.sub(r"\s+", " ", pg.text[max(0, m.start() - 30): m.end() + 40]).strip()
                lot_cit = Citation(source_file=rhp_doc.filename, page_number=pg.page_number,
                                   section_id="THE OFFER", raw_excerpt=ex, unit="shares", period="IPO",
                                   confidence_score=0.95)
                break

    floor_row = _best_fact(rows, "price_band_floor", "IPO")
    cap_row = _best_fact(rows, "price_band_cap", "IPO")
    fresh_row = _best_fact(rows, "fresh_issue_size", "IPO")
    ofs_row = _best_fact(rows, "ofs_size", "IPO")

    claims_created: list[str] = []
    meta: dict[str, Any] = {"lot_size": lot_size}

    if floor_row and cap_row:
        f_fr, _ = floor_row
        c_fr, _ = cap_row
        floor_v = float(json.loads(f_fr.value_json))
        cap_v = float(json.loads(c_fr.value_json))
        meta["price_band_floor"] = floor_v
        meta["price_band_cap"] = cap_v
        meta["cap_citation"] = _citation_from_fact(c_fr).model_dump()
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_01_discovery",
                statement=f"IPO price band is Rs {floor_v:.2f} to Rs {cap_v:.2f} per equity share (Tier {c_fr.source_file}).",
                claim_type=ClaimTag.EXTRACTED,
                value={"floor": floor_v, "cap": cap_v},
                unit="INR_per_share",
                period="IPO",
                citations=[_citation_from_fact(f_fr), _citation_from_fact(c_fr)],
                confidence=min(f_fr.confidence, c_fr.confidence),
                scope="CITED_FACT",
                metric_key="price_band",
            ),
        )
        claims_created.append(rec.id)

    if fresh_row and ofs_row:
        fr_rec, _ = fresh_row
        ofs_rec, _ = ofs_row
        fresh_v = float(json.loads(fr_rec.value_json))
        ofs_v = float(json.loads(ofs_rec.value_json))
        total_v = fresh_v + ofs_v
        fresh_pct = (fresh_v / total_v) * 100.0 if total_v > 0 else 0.0
        meta["fresh_issue_size_mn"] = fresh_v
        meta["ofs_size_mn"] = ofs_v
        meta["total_issue_size_mn"] = total_v

        rec_tot = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_01_discovery",
                statement=f"Total IPO issue size is Rs {total_v:.2f} mn (Fresh Issue Rs {fresh_v:.2f} mn / {fresh_pct:.2f}%, OFS Rs {ofs_v:.2f} mn).",
                claim_type=ClaimTag.CALCULATED,
                value=total_v,
                unit="INR_mn",
                period="IPO",
                citations=[_citation_from_fact(fr_rec), _citation_from_fact(ofs_rec)],
                calc_lineage=CalcLineage(
                    formula="fresh_issue_size + ofs_size",
                    inputs={"fresh_issue_size": fresh_v, "ofs_size": ofs_v},
                    unit="INR_mn",
                    period="IPO",
                    unrounded_value=total_v,
                ),
                confidence=min(fr_rec.confidence, ofs_rec.confidence),
                scope="CALCULATED_FACT",
                metric_key="total_issue_size_mn",
            ),
        )
        claims_created.append(rec_tot.id)

        rec_pct = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_01_discovery",
                statement=f"Fresh issue share of total offer is {fresh_pct:.2f}%.",
                claim_type=ClaimTag.CALCULATED,
                value=fresh_pct,
                unit="pct",
                period="IPO",
                citations=[_citation_from_fact(fr_rec), _citation_from_fact(ofs_rec)],
                calc_lineage=CalcLineage(
                    formula="fresh_issue_size / (fresh_issue_size + ofs_size) * 100",
                    inputs={"fresh_issue_size": fresh_v, "ofs_size": ofs_v},
                    unit="pct",
                    period="IPO",
                    unrounded_value=fresh_pct,
                ),
                confidence=0.95,
                scope="CALCULATED_FACT",
                metric_key="fresh_issue_share_pct",
            ),
        )
        claims_created.append(rec_pct.id)

    if lot_size is not None and cap_row and lot_cit is not None:
        cap_v = float(json.loads(cap_row[0].value_json))
        min_bid = lot_size * cap_v
        meta["min_bid_amount_cap"] = min_bid
        rec_lot = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_01_discovery",
                statement=f"Minimum retail bid at cap price is Rs {min_bid:.2f} for 1 lot ({int(lot_size)} shares).",
                claim_type=ClaimTag.CALCULATED,
                value=min_bid,
                unit="INR",
                period="IPO",
                citations=[lot_cit, _citation_from_fact(cap_row[0])],
                calc_lineage=CalcLineage(
                    formula="lot_size * price_band_cap",
                    inputs={"lot_size": lot_size, "price_band_cap": cap_v},
                    unit="INR",
                    period="IPO",
                    unrounded_value=min_bid,
                ),
                confidence=0.95,
                scope="CALCULATED_FACT",
                metric_key="min_bid_amount_cap",
            ),
        )
        claims_created.append(rec_lot.id)

    record_event(db, actor="agent_01_discovery", event_type="AGENT_01_COMPLETED", case_id=case_id,
                 payload={"claims": len(claims_created), "meta_keys": sorted(meta.keys())})
    return {"claim_ids": claims_created, "issue_meta": meta}


def run_agent_02_extractor(db: Session, case_id: str) -> dict[str, Any]:
    """Agent 02: Typed RHP/Anchor extraction with bbox crops & missing mandatory field checks."""
    docs = list(db.scalars(select(DocumentArtifact).where(DocumentArtifact.case_id == case_id).order_by(DocumentArtifact.source_tier)))
    pages_by_file = load_case_pages(db, case_id)
    existing_facts = list(db.scalars(select(FactRecord).where(FactRecord.case_id == case_id)))
    existing_keys = {(f.doc_id, f.field, f.period) for f in existing_facts}

    extracted_fields: set[str] = {f.field for f in existing_facts}
    claims_created: list[str] = []

    def _add_fact_and_claim(
        doc: DocumentArtifact,
        page: PageText,
        field: str,
        val: Any,
        unit: str | None,
        period: str | None,
        section_id: str,
        excerpt: str,
        search_phrase: str,
        statement: str,
    ) -> None:
        extracted_fields.add(field)
        stored_path = json.loads(doc.meta_json or "{}").get("stored_path")
        bbox = None
        if stored_path and str(stored_path).lower().endswith(".pdf") and Path(stored_path).exists():
            bbox = find_text_bbox(Path(stored_path), page.page_number, search_phrase)
        if (doc.id, field, period) not in existing_keys:
            fr = FactRecord(
                case_id=case_id, doc_id=doc.id, field=field, value_json=json.dumps(val),
                unit=unit, period=period, source_file=doc.filename, page_number=page.page_number,
                section_id=section_id, raw_excerpt=excerpt, bbox_json=json.dumps(bbox) if bbox else None,
                confidence=0.94, validation_status="VALIDATED", criticality="CRITICAL",
            )
            db.add(fr)
            db.flush()
            existing_keys.add((doc.id, field, period))
        cit = Citation(
            source_file=doc.filename, page_number=page.page_number, section_id=section_id,
            raw_excerpt=excerpt, unit=unit, period=period, confidence_score=0.94, validation_status="VALIDATED",
        )
        rec = persist_draft_claim(
            db, case_id,
            DraftClaimSpec(
                owner_agent="agent_02_extractor",
                statement=statement,
                claim_type=ClaimTag.EXTRACTED,
                value=val,
                unit=unit,
                period=period,
                citations=[cit],
                confidence=0.94,
                scope="CITED_FACT",
                metric_key=field,
            ),
        )
        claims_created.append(rec.id)

    for doc in docs:
        pages = pages_by_file.get(doc.filename, [])
        for pg in pages:
            t = pg.text
            if doc.source_tier == SourceTier.RHP.value:
                m_fv = re.search(rf"face\s+value\s+{CUR}\s*{NUM}\s*each", t, re.I)
                if m_fv:
                    fv = float(m_fv.group(1).replace(",", ""))
                    ex = re.sub(r"\s+", " ", t[max(0, m_fv.start() - 35): m_fv.end() + 25]).strip()
                    _add_fact_and_claim(doc, pg, "face_value", fv, "INR", "IPO", "THE OFFER",
                                        ex, "face value", f"Equity share face value is Rs {fv:.0f}.")

                m_prof = re.search(r"Restated\s+profit\s+after\s+tax\s+was\s+positive\s+in\s+each\s+of\s+the\s+last\s+three\s+financial\s+years", t, re.I)
                if m_prof:
                    ex = m_prof.group(0)
                    _add_fact_and_claim(doc, pg, "restated_profitability_3y", True, "boolean", "FY2023-FY2025",
                                        "SUMMARY OF RESTATED FINANCIAL INFORMATION", ex,
                                        "Restated profit after tax",
                                        "Restated PAT was positive in each of the last three financial years.")

                m_obj = re.search(r"OBJECTS\s+OF\s+THE\s+ISSUE\s+([^\n]+)", t, re.I)
                if m_obj:
                    ex = m_obj.group(0).strip()
                    _add_fact_and_claim(doc, pg, "objects_of_issue", m_obj.group(1).strip(), "text", "IPO",
                                        "OBJECTS OF THE ISSUE", ex, "OBJECTS OF THE ISSUE",
                                        f"Objects of the issue: {m_obj.group(1).strip()}")

            if doc.source_tier == SourceTier.ANCHOR.value:
                m_anc = re.search(r"Anchor\s+allocation\s+date:\s*([^\n.]+)", t, re.I)
                if m_anc:
                    ex = m_anc.group(0).strip()
                    _add_fact_and_claim(doc, pg, "anchor_allocation_timing", m_anc.group(1).strip(), "text", "IPO",
                                        "ANCHOR_INTIMATION", ex, "Anchor allocation date",
                                        f"Anchor allocation timing: {m_anc.group(1).strip()}.")

    # Check mandatory fields and log missing-field exceptions without fabricating data
    mandatory = [
        ("price_band_cap", Severity.CRITICAL.value),
        ("revenue_from_operations", Severity.CRITICAL.value),
        ("objects_of_issue", Severity.NON_CRITICAL.value),
        ("credit_rating_rationale", Severity.CRITICAL.value),
        ("promoter_shareholding_post_issue", Severity.NON_CRITICAL.value),
        ("order_book", Severity.NON_CRITICAL.value),
    ]
    missing_flagged: list[str] = []
    for fld, sev in mandatory:
        if fld not in extracted_fields:
            missing_flagged.append(fld)
            add_exception_once(
                db, case_id=case_id, category=ExceptionCategory.MISSING_FIELD.value, severity=sev,
                description=f"Mandatory RHP field '{fld}' missing from ingested documents.",
                dedupe_key=f"missing_{fld}", details={"field": fld, "criticality": sev},
            )

    record_event(db, actor="agent_02_extractor", event_type="AGENT_02_COMPLETED", case_id=case_id,
                 payload={"claims": len(claims_created), "missing_fields": missing_flagged})
    return {"claim_ids": claims_created, "missing_fields": missing_flagged}
