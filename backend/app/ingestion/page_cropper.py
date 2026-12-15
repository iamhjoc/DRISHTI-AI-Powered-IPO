"""Render PDF pages / bbox crops to PNG for side-by-side evidence inspection."""
from __future__ import annotations
from pathlib import Path
import pymupdf


def render_page_png(pdf_path: Path, page_number: int, zoom: float = 2.0,
                    bbox: tuple[float, float, float, float] | None = None) -> bytes:
    """page_number is 1-based. bbox in PDF points (x0,y0,x1,y1); None = full page."""
    with pymupdf.open(pdf_path) as doc:
        if not 1 <= page_number <= doc.page_count:
            raise IndexError(f"page {page_number} out of range 1..{doc.page_count}")
        page = doc[page_number - 1]
        clip = pymupdf.Rect(*bbox) if bbox else None
        return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip).tobytes("png")


def find_text_bbox(pdf_path: Path, page_number: int, needle: str) -> tuple[float, float, float, float] | None:
    with pymupdf.open(pdf_path) as doc:
        hits = doc[page_number - 1].search_for(needle)
        if not hits:
            return None
        r = hits[0]
        return (r.x0, r.y0, r.x1, r.y1)
