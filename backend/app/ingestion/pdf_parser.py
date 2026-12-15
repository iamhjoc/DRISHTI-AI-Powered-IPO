"""Layout-aware parsing: PyMuPDF text, OCR for scanned pages, lazy pdfplumber tables."""
from __future__ import annotations
import json
from dataclasses import asdict, dataclass
from pathlib import Path
import pymupdf
from .ocr import ocr_png

SCANNED_CHAR_THRESHOLD = 30
LOW_OCR_CONFIDENCE = 0.80


@dataclass
class PageText:
    page_number: int
    text: str
    char_count: int
    method: str            # "text" | "ocr" | "plain"
    ocr_confidence: float | None = None
    ocr_engine: str | None = None


def parse_pdf(path: Path, ocr_zoom: float = 3.0) -> list[PageText]:
    pages: list[PageText] = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, start=1):
            txt = page.get_text("text") or ""
            if len(txt.strip()) >= SCANNED_CHAR_THRESHOLD:
                pages.append(PageText(i, txt, len(txt), "text"))
                continue
            png = page.get_pixmap(matrix=pymupdf.Matrix(ocr_zoom, ocr_zoom)).tobytes("png")
            r = ocr_png(png)
            pages.append(PageText(i, r.text, len(r.text), "ocr", r.confidence, r.engine))
    return pages


def parse_plain(path: Path) -> list[PageText]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    return [PageText(1, raw, len(raw), "plain")]


def parse_document(path: Path) -> list[PageText]:
    return parse_pdf(path) if path.suffix.lower() == ".pdf" else parse_plain(path)


def extract_tables(path: Path, page_number: int) -> list[list[list[str | None]]]:
    """Lazy: pdfplumber on one page only (554-page RHP makes whole-doc extraction too slow)."""
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return pdf.pages[page_number - 1].extract_tables()


def save_pages(pages: list[PageText], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps([asdict(p) for p in pages]), encoding="utf-8")


def load_pages(path: Path) -> list[PageText]:
    return [PageText(**d) for d in json.loads(path.read_text(encoding="utf-8"))]
