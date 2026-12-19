"""Authorized Six-Tier sources for the clean Tonbo Imaging India Limited — Mainboard IPO case.

Reads strictly from `usecase 2_IPO Working Note/` without ever mutating or overwriting original source files.
Zero synthetic fixtures or hardcoded illustrative numbers are allowed in this workflow.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..core import config
from ..core.enums import SourceTier
from ..services.ingest_service import ingest
from .registry import DEFAULT_NON_RELIANCE_CAVEAT

DEFAULT_SNAPSHOT_RETRIEVAL_TS = datetime(2026, 10, 15, 12, 0, 0)


@dataclass(frozen=True)
class AuthorizedSourceSpec:
    rel_path: str
    tier: SourceTier
    document_type: str
    source_owner: str
    confidentiality_level: str
    version_date: str | None = None
    retrieval_ts: datetime | None = None
    meta: dict[str, Any] | None = None


CLEAN_TONBO_SOURCES: tuple[AuthorizedSourceSpec, ...] = (
    # Tier 1: Red Herring Prospectus (Primary legal authority)
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/Tonbo imaging India limited RHP.pdf",
        tier=SourceTier.RHP,
        document_type="RHP",
        source_owner="Issuer/BRLM",
        confidentiality_level="PUBLIC",
        version_date="2026-10-10",
        meta={"is_synthetic": False, "issue_type": "Mainboard IPO"},
    ),
    # Tier 2: Official Exchange / Issuer / Lead-Manager filings
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/Issue Information - NSE India.pdf",
        tier=SourceTier.EXCHANGE_ISSUER_LM,
        document_type="EXCHANGE_FILING",
        source_owner="NSE",
        confidentiality_level="PUBLIC",
        version_date="2026-10-15",
        meta={"is_synthetic": False},
    ),
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/POSTANCHOR_PARAMETERS_TONBO.pdf",
        tier=SourceTier.EXCHANGE_ISSUER_LM,
        document_type="EXCHANGE_FILING",
        source_owner="NSE",
        confidentiality_level="PUBLIC",
        version_date="2026-10-15",
        meta={"is_synthetic": False},
    ),
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/TIIL_Price Band Ad_FE_12.10.2026.pdf",
        tier=SourceTier.EXCHANGE_ISSUER_LM,
        document_type="PRICE_BAND_AD",
        source_owner="Issuer/BRLM",
        confidentiality_level="PUBLIC",
        version_date="2026-10-12",
        meta={"is_synthetic": False, "publication": "Financial Express"},
    ),
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/TIIL_Price Band Ad_Jansatta_12.10.2026.pdf",
        tier=SourceTier.EXCHANGE_ISSUER_LM,
        document_type="PRICE_BAND_AD",
        source_owner="Issuer/BRLM",
        confidentiality_level="PUBLIC",
        version_date="2026-10-12",
        meta={"is_synthetic": False, "publication": "Jansatta"},
    ),
    # Tier 3: Anchor Filing
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/Anchor Intimation Letter.pdf",
        tier=SourceTier.ANCHOR,
        document_type="ANCHOR_FILING",
        source_owner="Issuer/BRLM",
        confidentiality_level="PUBLIC",
        version_date="2026-10-14",
        meta={"is_synthetic": False},
    ),
    # Tier 4: Policy & Internal Data
    AuthorizedSourceSpec(
        rel_path="03_Redacted_Internal_Data/Equity_Investments_IPO_Extract.pdf",
        tier=SourceTier.INVESTMENT_POLICY,
        document_type="INVESTMENT_POLICY",
        source_owner="AU Bank Policy",
        confidentiality_level="RESTRICTED",
        version_date=None,
        meta={"is_synthetic": False},
    ),
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/Rating Rationale.pdf",
        tier=SourceTier.INVESTMENT_POLICY,
        document_type="RATING_RATIONALE",
        source_owner="Crisil Ratings",
        confidentiality_level="PUBLIC",
        version_date="2026-08-14",
        meta={"is_synthetic": False},
    ),
    AuthorizedSourceSpec(
        rel_path="03_Redacted_Internal_Data/Capital Market Exposure as on Sep 2026.pptx",
        tier=SourceTier.INVESTMENT_POLICY,
        document_type="CME_EXPOSURE",
        source_owner="AU Bank Treasury",
        confidentiality_level="RESTRICTED",
        version_date="2026-09-30",
        meta={"is_synthetic": False},
    ),
    # Tier 5: Approved Public Snapshots (date/time stamped + non-reliance caveat)
    AuthorizedSourceSpec(
        rel_path="02_Public_Input_Data/Chittorgarh, Investorg gain, NSE Link.docx",
        tier=SourceTier.PUBLIC_SNAPSHOT,
        document_type="PUBLIC_SNAPSHOT",
        source_owner="Chittorgarh / InvestorGain",
        confidentiality_level="PUBLIC",
        version_date="2026-10-15",
        retrieval_ts=DEFAULT_SNAPSHOT_RETRIEVAL_TS,
        meta={
            "is_synthetic": False,
            "sources": ["Chittorgarh", "InvestorGain", "NSE"],
            "non_reliance_caveat": DEFAULT_NON_RELIANCE_CAVEAT,
        },
    ),
    # Tier 6: Format Reference Only (layout/formula reference only, never primary factual evidence)
    AuthorizedSourceSpec(
        rel_path="04 Expected Output/Tonbo imaging India limited.xlsx",
        tier=SourceTier.PRIOR_NOTE,
        document_type="FORMAT_REFERENCE",
        source_owner="AU Bank DCM",
        confidentiality_level="INTERNAL",
        version_date=None,
        meta={
            "is_synthetic": False,
            "reference_only": True,
            "factual_evidence_allowed": False,
            "usage_note": "Layout and formula reference only — never primary factual evidence.",
        },
    ),
    AuthorizedSourceSpec(
        rel_path="04 Expected Output/Tonbo imaging India limited.docx",
        tier=SourceTier.PRIOR_NOTE,
        document_type="FORMAT_REFERENCE",
        source_owner="AU Bank DCM",
        confidentiality_level="INTERNAL",
        version_date=None,
        meta={
            "is_synthetic": False,
            "reference_only": True,
            "factual_evidence_allowed": False,
            "usage_note": "Layout and structure reference only — never primary factual evidence.",
        },
    ),
)


def usecase_root() -> Path:
    return config.ROOT / "usecase 2_IPO Working Note"


def load_clean_tonbo_case(
    db: Session,
    case_id: str,
    *,
    tiers: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Ingest authorized Six-Tier Tonbo Mainboard sources read-only into the given case."""
    base = usecase_root()
    if not base.exists():
        raise FileNotFoundError(f"Authorized Tonbo source directory not found: {base}")

    results: list[dict[str, Any]] = []
    for spec in CLEAN_TONBO_SOURCES:
        if tiers is not None and int(spec.tier) not in tiers:
            continue
        src_path = base / spec.rel_path
        if not src_path.is_file():
            raise FileNotFoundError(f"Authorized Tonbo source missing: {src_path}")
        res = ingest(
            db,
            case_id=case_id,
            path=src_path,
            tier=spec.tier,
            source_owner=spec.source_owner,
            confidentiality_level=spec.confidentiality_level,
            version_date=spec.version_date,
            retrieval_ts=spec.retrieval_ts,
            document_type=spec.document_type,
            meta=spec.meta,
        )
        results.append(res | {"file": src_path.name, "tier": int(spec.tier)})
    return results
