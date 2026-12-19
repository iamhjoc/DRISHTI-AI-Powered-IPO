"""Baseline regex extractors for conflict-sensitive fields. Rich RHP extraction is Agent 02 (Phase 3).
Every observation carries page + excerpt so it can become a cited FactRecord."""
from __future__ import annotations
import re
from dataclasses import dataclass

CUR = r"(?:₹|Rs\.?|INR)"
NUM = r"([\d,]+(?:\.\d+)?)"


@dataclass
class Extracted:
    field: str
    value: float
    unit: str
    period: str | None
    page_number: int
    raw_excerpt: str
    confidence: float


def _n(s: str) -> float:
    return float(s.replace(",", ""))


def _excerpt(text: str, m: re.Match, pad: int = 50) -> str:
    return re.sub(r"\s+", " ", text[max(0, m.start() - pad): m.end() + pad]).strip()


def extract_fields(page_number: int, text: str, confidence: float = 0.95) -> list[Extracted]:
    out: list[Extracted] = []
    t = text
    for m in re.finditer(rf"Price\s+(?:Band|Range)[^.\n]*?{CUR}\s*{NUM}\s*(?:to|-|–)\s*(?:{CUR}\s*)?{NUM}", t, re.I):
        ex = _excerpt(t, m)
        out.append(Extracted("price_band_floor", _n(m.group(1)), "INR_per_share", "IPO", page_number, ex, confidence))
        out.append(Extracted("price_band_cap", _n(m.group(2)), "INR_per_share", "IPO", page_number, ex, confidence))
    for fld, label in (("fresh_issue_size", r"Fresh\s+Issue"), ("ofs_size", r"Offer\s+for\s+Sale")):
        for m in re.finditer(rf"{label}\s+of\s+{CUR}\s*{NUM}\s*million", t, re.I):
            out.append(Extracted(fld, _n(m.group(1)), "INR_mn", "IPO", page_number, _excerpt(t, m), confidence))
    for m in re.finditer(rf"Revenue\s+from\s+operations\s+for\s+(FY\s?\d{{4}})\s+was\s+{CUR}\s*{NUM}\s*million", t, re.I):
        out.append(Extracted("revenue_from_operations", _n(m.group(2)), "INR_mn", m.group(1).replace(" ", "").upper(),
                             page_number, _excerpt(t, m), confidence))
    return out
