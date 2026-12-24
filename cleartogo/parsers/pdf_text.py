"""Text of a PDF briefing (TAFs / NOTAMs) for the Dispatch Flow import - operator 2026-11-20.

Only the PDF's text layer is read (PyMuPDF). A scanned PDF (images only) has no text: it is refused, never read by
OCR, so no weather or NOTAM character is guessed (SYS-001). The text then goes through the same parsers as pasted
text; the dispatcher sees it in the box and can correct it.
"""

from __future__ import annotations

import re
from pathlib import Path


class PdfTextError(ValueError):
    """The PDF cannot give usable text."""


def render_page_png(path: str | Path, page: int = 0, dpi: int = 110) -> bytes:
    """A PDF page as a PNG picture (charts of the flight package: SIGWX, route / wind charts). The picture is shown
    as it is - nothing is read from it."""
    import pymupdf
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:  # noqa: BLE001
        raise PdfTextError(f"Could not open the PDF: {exc}") from exc
    try:
        if not doc.is_pdf or page >= len(doc):
            raise PdfTextError("The file is not a PDF document with that page.")
        return doc[page].get_pixmap(dpi=dpi).tobytes("png")
    finally:
        doc.close()


def pdf_text(path: str | Path, sort: bool = True) -> str:
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover - PyMuPDF is a dependency
        raise PdfTextError("PDF support is not installed (PyMuPDF).") from exc
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:  # noqa: BLE001 - any open failure is reported to the dispatcher
        raise PdfTextError(f"Could not open the PDF: {exc}") from exc
    try:
        if not doc.is_pdf:  # PyMuPDF opens HTML / XML / e-books / images by their content, whatever the file name
            raise PdfTextError("The file is not a PDF document.")
        if doc.needs_pass:
            raise PdfTextError("The PDF is password protected.")
        pages = [page.get_text("text", sort=sort) for page in doc]  # sort: reading order top-left -> bottom-right
    finally:
        doc.close()
    text = "\n".join(p.rstrip() for p in pages)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").replace("­", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    if not text.strip():
        raise PdfTextError("The PDF has no text (scanned image) - it cannot be read safely. Use the text version "
                           "of the briefing or paste the text.")
    return text.strip()
