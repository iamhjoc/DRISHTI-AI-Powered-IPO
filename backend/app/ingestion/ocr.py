"""OCR with graceful fallback: RapidOCR -> pytesseract -> none."""
from __future__ import annotations
import re
from dataclasses import dataclass
from functools import lru_cache


@dataclass
class OcrResult:
    text: str
    confidence: float  # mean 0..1, 0.0 when unavailable
    engine: str


@lru_cache(maxsize=1)
def _engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def _rapid(png: bytes) -> OcrResult | None:
    try:
        res, _ = _engine()(png)
        if not res:
            return OcrResult("", 0.0, "rapidocr")
        # sort into reading order: group by rounded y, then x
        items = sorted(res, key=lambda r: (round(r[0][0][1] / 12), r[0][0][0]))
        lines, cur_y, cur = [], None, []
        for box, txt, conf in items:
            y = round(box[0][1] / 12)
            if cur_y is not None and y != cur_y:
                lines.append(" ".join(cur)); cur = []
            cur_y = y; cur.append(txt)
        if cur:
            lines.append(" ".join(cur))
        confs = [float(r[2]) for r in res]
        return OcrResult("\n".join(lines), sum(confs) / len(confs), "rapidocr")
    except Exception:
        return None


def _tess(png: bytes) -> OcrResult | None:
    try:
        import io
        import pytesseract
        from PIL import Image
        img = Image.open(io.BytesIO(png))
        d = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        confs = [float(c) / 100 for c in d["conf"] if str(c) not in ("-1", "")]
        text = pytesseract.image_to_string(img)
        return OcrResult(text, sum(confs) / len(confs) if confs else 0.0, "tesseract")
    except Exception:
        return None


def ocr_png(png: bytes) -> OcrResult:
    return _rapid(png) or _tess(png) or OcrResult("", 0.0, "none")


_SUSPECT = re.compile(r"\b\d[\d,.]*[oOlIiSB][\d,.oOlIiSB]*\b|\b[oOlI][\d,.]*\d[\d,.]*\b")


def suspicious_numeric_tokens(text: str) -> list[str]:
    """Numeric-looking tokens with letter/digit confusion (e.g. '2,0o0'). Mean OCR confidence can be high
    while a single digit is wrong, so thresholds read via OCR must be flagged by this independent check."""
    return sorted(set(_SUSPECT.findall(text)))
