"""Stage C: Parallel External Signal Agents (06 News & Regulatory Digest, 08 Market & Sentiment).

STRICT SCOPE RULE: External signals are CONTEXTUAL ONLY and NEVER constitute valuation proof.
"""
from __future__ import annotations
import json
import re
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.enums import ClaimTag, SourceTier
from ..db.models import DocumentArtifact, ExceptionItem
from ..ingestion.registry import is_synthetic_case
from ..schemas.claims import Citation
from ..services.audit_log import record_event
from .contracts import (
    DraftClaimSpec,
    NewsItemInput,
    PipelineRunConfig,
    SentimentSignalInput,
    load_case_pages,
    persist_draft_claim,
)
from .llm_adapter import LLMAdapter

CREDIBILITY_RANK = {
    "REGULATOR_EXCHANGE": 1,
    "FINANCIAL_PRESS": 2,
    "AGGREGATOR": 3,
    "UNNAMED": 4,
}

DEFAULT_NEWS = [
    NewsItemInput(headline="SEBI / NSE RHP filing live for Tonbo Imaging IPO",
                  source="NSE", source_tier="REGULATOR_EXCHANGE",
                  summary="Exchange filing confirms issue timeline."),
    NewsItemInput(headline="Defence optics IPO draws institutional attention",
                  source="Financial Express", source_tier="FINANCIAL_PRESS",
                  summary="Press commentary on defence electronics demand."),
    NewsItemInput(headline="Defence optics IPO draws institutional attention",
                  source="Aggregator Wire", source_tier="AGGREGATOR",
                  summary="Duplicate syndicated summary."),
]


def _norm_headline(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", h.lower()).strip()


def run_agent_06_news(db: Session, case_id: str, cfg: PipelineRunConfig, llm: LLMAdapter) -> dict[str, Any]:
    """Agent 06: Deduplicates news/notices, grades credibility, flags unnamed/paid items (contextual only)."""
    if cfg.news_items is not None:
        items = cfg.news_items
    elif is_synthetic_case(db, case_id):
        items = DEFAULT_NEWS
    else:
        items = []
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    flagged: list[str] = []

    for it in sorted(items, key=lambda x: CREDIBILITY_RANK[x.source_tier]):
        key = _norm_headline(it.headline)
        if key in seen:
            continue
        seen.add(key)
        warn = []
        if it.source_tier == "UNNAMED":
            warn.append("UNNAMED_SOURCE")
        if it.is_paid_placement:
            warn.append("PAID_PLACEMENT")
        if warn:
            flagged.append(it.headline)
        deduped.append({
            "headline": it.headline,
            "source": it.source,
            "source_tier": it.source_tier,
            "credibility_rank": CREDIBILITY_RANK[it.source_tier],
            "warnings": warn,
        })

    cit = Citation(
        source_file="public_news_feed",
        page_number=None,
        section_id="NEWS_DIGEST",
        raw_excerpt=f"{len(deduped)} unique items; top source={deduped[0]['source'] if deduped else 'none'}",
        confidence_score=0.75,
    )
    fallback_txt = (
        f"Contextual news digest ({len(deduped)} deduplicated items; {len(flagged)} flagged). "
        f"Top credibility source: {deduped[0]['source']} ({deduped[0]['source_tier']})."
        if deduped else "No external news items available."
    )
    syn = llm.synthesize(
        "Summarize regulatory/news digest strictly as contextual background without valuation assertions.",
        json.dumps(deduped),
        fallback_txt,
    )
    rec = persist_draft_claim(
        db, case_id,
        DraftClaimSpec(
            owner_agent="agent_06_news",
            statement=f"[CONTEXTUAL ONLY] {syn.text}",
            claim_type=ClaimTag.AI_SYNTHESIS,
            value={"deduped_count": len(deduped), "flagged": flagged},
            unit="contextual_digest",
            period="IPO",
            citations=[cit],
            confidence=0.75,
            scope="CONTEXTUAL_ONLY",
            metric_key="news_digest",
        ),
    )
    record_event(db, actor="agent_06_news", event_type="AGENT_06_COMPLETED", case_id=case_id,
                 payload={"deduped": len(deduped), "flagged": len(flagged)})
    return {"claim_ids": [rec.id], "items": deduped}


def run_agent_08_sentiment(db: Session, case_id: str, cfg: PipelineRunConfig) -> dict[str, Any]:
    """Agent 08: Separates GMP/institutional chatter from consumer sentiment, checks staleness (contextual only)."""
    pages_by_file = load_case_pages(db, case_id)
    snap_docs = list(
        db.scalars(
            select(DocumentArtifact).where(
                DocumentArtifact.case_id == case_id,
                DocumentArtifact.source_tier == SourceTier.PUBLIC_SNAPSHOT.value,
            )
        )
    )
    stale_count = db.query(ExceptionItem).filter(
        ExceptionItem.case_id == case_id,
        ExceptionItem.category == "STALE_SNAPSHOT",
    ).count() if hasattr(db, "query") else len(list(
        db.scalars(select(ExceptionItem).where(
            ExceptionItem.case_id == case_id,
            ExceptionItem.category == "STALE_SNAPSHOT",
        ))
    ))

    signals = list(cfg.sentiment_signals or [])
    if not signals:
        # Derive from ingested public snapshots + consumer baseline
        for d in snap_docs:
            pgs = pages_by_file.get(d.filename, [])
            if pgs:
                try:
                    data = json.loads(pgs[0].text)
                    gmp = data.get("gmp_inr")
                    if gmp is not None:
                        signals.append(SentimentSignalInput(
                            channel="INSTITUTIONAL_GMP",
                            text=f"GMP snapshot Rs {gmp} from {data.get('source', d.filename)}",
                            score=min(1.0, max(-1.0, float(gmp) / 100.0)),
                            volume=10,
                            retrieved_hours_ago=1.0,
                        ))
                except Exception:
                    pass
        if is_synthetic_case(db, case_id):
            signals.append(SentimentSignalInput(
                channel="CONSUMER_PRODUCT",
                text="Defence electro-optics product reliability sentiment vs 90-day baseline",
                score=0.35,
                volume=18,
                retrieved_hours_ago=6.0,
            ))

    # Deduplicate burst identical texts
    seen_texts: set[str] = set()
    inst_scores: list[float] = []
    cons_scores: list[float] = []
    for s in signals:
        k = _norm_headline(s.text)
        if k in seen_texts:
            continue
        seen_texts.add(k)
        if s.channel == "INSTITUTIONAL_GMP":
            inst_scores.append(s.score)
        else:
            cons_scores.append(s.score)

    inst_avg = sum(inst_scores) / len(inst_scores) if inst_scores else 0.0
    cons_avg = sum(cons_scores) / len(cons_scores) if cons_scores else 0.0

    cit_doc = snap_docs[0] if snap_docs else None
    cit = Citation(
        source_file=cit_doc.filename if cit_doc else "sentiment_baseline",
        page_number=None,
        section_id="SENTIMENT_90D_BASELINE",
        raw_excerpt=f"Institutional/GMP signals={len(inst_scores)}, Consumer signals={len(cons_scores)}, Stale snapshots={stale_count}",
        confidence_score=0.70,
    )
    rec = persist_draft_claim(
        db, case_id,
        DraftClaimSpec(
            owner_agent="agent_08_sentiment",
            statement=(
                f"[CONTEXTUAL ONLY — NOT VALUATION PROOF] Institutional/GMP sentiment score={inst_avg:.2f} "
                f"(n={len(inst_scores)}); Consumer/product sentiment={cons_avg:.2f} (n={len(cons_scores)}); "
                f"stale snapshots flagged={stale_count}."
            ),
            claim_type=ClaimTag.AI_SYNTHESIS,
            value={"institutional_gmp_score": inst_avg, "consumer_score": cons_avg, "stale_snapshots": stale_count},
            unit="sentiment_index",
            period="90D_BASELINE",
            citations=[cit],
            confidence=0.70,
            scope="CONTEXTUAL_ONLY",
            metric_key="market_sentiment",
        ),
    )
    record_event(db, actor="agent_08_sentiment", event_type="AGENT_08_COMPLETED", case_id=case_id,
                 payload={"inst_score": inst_avg, "cons_score": cons_avg, "stale_snapshots": stale_count})
    return {"claim_ids": [rec.id], "institutional_gmp_score": inst_avg, "consumer_score": cons_avg}
