"""Multi-format layout-aware parsing: PDF (PyMuPDF + OCR), DOCX, XLSX, PPTX, JSON, HTML, and lazy pdfplumber."""
from __future__ import annotations
from html.parser import HTMLParser
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
import pymupdf
from .ocr import ocr_png

SCANNED_CHAR_THRESHOLD = 30
LOW_OCR_CONFIDENCE = 0.80
MAX_OCR_EDGE_PX = 2600.0
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx", ".json", ".html", ".htm", ".txt"}


class UnsupportedDocumentError(ValueError):
    """Raised when an uploaded file extension is not supported."""


@dataclass
class PageText:
    page_number: int
    text: str
    char_count: int
    method: str            # "text" | "ocr" | "docx" | "xlsx" | "pptx" | "json" | "html" | "plain"
    ocr_confidence: float | None = None
    ocr_engine: str | None = None
    section_id: str | None = None


def _is_readable_text(txt: str) -> bool:
    """Detect scanned pages and garbled custom-font PDFs (e.g. control-character glyph streams)."""
    stripped = txt.strip()
    if len(stripped) < SCANNED_CHAR_THRESHOLD:
        return False
    alnum = sum(ch.isalnum() for ch in stripped)
    non_ws = sum(not ch.isspace() for ch in stripped)
    return alnum >= 15 and (alnum / max(1, non_ws)) >= 0.25


def parse_pdf(path: Path, ocr_zoom: float = 3.0) -> list[PageText]:
    pages: list[PageText] = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, start=1):
            txt = page.get_text("text") or ""
            if _is_readable_text(txt):
                pages.append(PageText(i, txt, len(txt), "text"))
                continue
            max_dim = max(float(page.rect.width), float(page.rect.height), 1.0)
            scale = min(ocr_zoom, MAX_OCR_EDGE_PX / max_dim)
            png = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")
            r = ocr_png(png)
            pages.append(PageText(i, r.text, len(r.text), "ocr", r.confidence, r.engine))
    return pages


def parse_docx(path: Path) -> list[PageText]:
    import docx

    doc = docx.Document(path)
    lines: list[str] = []
    for p in doc.paragraphs:
        txt = p.text.strip()
        if txt:
            lines.append(txt)
    for tbl in doc.tables:
        for row in tbl.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                lines.append(" | ".join(cells))
    body = "\n".join(lines)
    return [PageText(1, body, len(body), "docx", section_id="DOCX_DOCUMENT")]


def parse_xlsx(path: Path) -> list[PageText]:
    import openpyxl

    wb_val = openpyxl.load_workbook(path, data_only=True, read_only=True)
    wb_frm = openpyxl.load_workbook(path, data_only=False, read_only=True)
    pages: list[PageText] = []
    try:
        for idx, sheet_name in enumerate(wb_val.sheetnames, start=1):
            ws_v = wb_val[sheet_name]
            ws_f = wb_frm[sheet_name] if sheet_name in wb_frm.sheetnames else None
            rows_txt: list[str] = [f"[Sheet: {sheet_name}]"]
            if ws_f is not None:
                row_pairs = zip(ws_v.iter_rows(values_only=True), ws_f.iter_rows(values_only=True))
            else:
                row_pairs = ((r, ()) for r in ws_v.iter_rows(values_only=True))
            for row_v, row_f in row_pairs:
                rendered: list[str] = []
                for c_idx, val in enumerate(row_v):
                    if val is None and c_idx < len(row_f):
                        f_val = row_f[c_idx]
                        rendered.append("" if f_val is None else str(f_val))
                    else:
                        rendered.append("" if val is None else str(val))
                if any(x.strip() for x in rendered):
                    rows_txt.append(" | ".join(rendered).rstrip(" |"))
            body = "\n".join(rows_txt)
            pages.append(PageText(idx, body, len(body), "xlsx", section_id=sheet_name))
    finally:
        wb_val.close()
        wb_frm.close()
    return pages or [PageText(1, "", 0, "xlsx", section_id="Sheet1")]


def _slide_num(name: str) -> int:
    m = re.search(r"slide(\d+)\.xml$", name)
    return int(m.group(1)) if m else 0


def parse_pptx(path: Path) -> list[PageText]:
    pages: list[PageText] = []
    with zipfile.ZipFile(path) as zf:
        slides = sorted(
            (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=_slide_num,
        )
        for idx, slide_name in enumerate(slides, start=1):
            root = ET.fromstring(zf.read(slide_name))
            paragraphs: list[str] = []
            for p_el in root.iter():
                if p_el.tag.endswith("}p"):
                    runs = [t_el.text for t_el in p_el.iter() if t_el.tag.endswith("}t") and t_el.text]
                    joined = "".join(runs).strip()
                    if joined:
                        paragraphs.append(joined)
            body = "\n".join(paragraphs)
            pages.append(PageText(idx, body, len(body), "pptx", section_id=f"Slide {idx}"))
    return pages or [PageText(1, "", 0, "pptx", section_id="Slide 1")]


class _VisibleHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self.title: str = ""
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False
        elif t in ("p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        txt = data.strip()
        if not txt:
            return
        if self._in_title and not self.title:
            self.title = txt
        self.chunks.append(txt)


def parse_html(path: Path) -> list[PageText]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    parser = _VisibleHtmlParser()
    parser.feed(raw)
    parser.close()
    text = re.sub(r"\n{3,}", "\n\n", " ".join(parser.chunks).replace(" \n ", "\n")).strip()
    return [PageText(1, text, len(text), "html", section_id=parser.title or "HTML_DOCUMENT")]


def parse_json(path: Path) -> list[PageText]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        parsed = json.loads(raw)
        formatted = json.dumps(parsed, indent=2, ensure_ascii=False)
    except Exception:
        formatted = raw
    return [PageText(1, formatted, len(formatted), "json", section_id="JSON_PAYLOAD")]


def parse_plain(path: Path) -> list[PageText]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    return [PageText(1, raw, len(raw), "plain")]


def parse_document(path: Path) -> list[PageText]:
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedDocumentError(
            f"Unsupported document format '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    if ext == ".pdf":
        return parse_pdf(path)
    if ext == ".docx":
        return parse_docx(path)
    if ext == ".xlsx":
        return parse_xlsx(path)
    if ext == ".pptx":
        return parse_pptx(path)
    if ext == ".json":
        return parse_json(path)
    if ext in (".html", ".htm"):
        return parse_html(path)
    return parse_plain(path)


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
