"""Extract and index the text of an OM-A PDF.

Each page is stored with:
* the deepest table-of-contents section it belongs to,
* the chapter revision and date printed in the page header (OM-A revisions are per chapter),
* a flag when the page contains images, because tables embedded as images are not captured by text
  extraction and must be read visually (e.g. OM-A 10.1.7.4, 10.3.18.3.4.4).

Extraction is deterministic (PyMuPDF). No AI interpretation happens here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# header layout varies: "REVISION:41" or "REVISION:\n <chapter title words> 40"
REV_RE = re.compile(r"REVISION:\s*(?:[A-Za-z][A-Za-z /&-]*?\s+)?(\d{1,3})\b", re.I)
DATE_RE = re.compile(r"\b(\d{2}-[A-Z]{3}-\d{4})\b")


@dataclass
class ExtractedSection:
    level: int
    number: str
    title: str
    start_page: int
    end_page: int


@dataclass
class ExtractedPage:
    page_no: int
    section: str
    chapter_revision: str
    chapter_date: str
    text: str
    has_images: bool


def available() -> bool:
    try:
        import pymupdf  # noqa: F401
        return True
    except ImportError:
        return False


def _section_number(title: str) -> str:
    m = re.match(r"^\s*(\d+(?:\.\d+)*)\.?\s", title + " ")
    return m.group(1) if m else ""


def extract(pdf_path: Path) -> tuple[list[ExtractedSection], list[ExtractedPage]]:
    import pymupdf

    doc = pymupdf.open(str(pdf_path))
    if not doc.is_pdf:  # PyMuPDF opens HTML / XML / images by their content, whatever the file name
        doc.close()
        raise ValueError("The file is not a PDF document.")
    n = doc.page_count
    toc = [(lvl, " ".join(t.split()), p) for lvl, t, p in doc.get_toc() if 1 <= p <= n]
    sections: list[ExtractedSection] = []
    for i, (lvl, title, start) in enumerate(toc):
        end = n
        for lvl2, _, p2 in toc[i + 1:]:
            if lvl2 <= lvl:
                end = max(start, p2 - 1) if p2 > start else start
                break
        sections.append(ExtractedSection(lvl, _section_number(title), title, start, end))

    pages: list[ExtractedPage] = []
    for i in range(n):
        page = doc[i]
        text = page.get_text("text", sort=True)
        header = text[:400]
        rev = REV_RE.search(header.replace("\n", " "))
        date = DATE_RE.search(header)
        covering = [s for s in sections if s.start_page <= i + 1 <= s.end_page]
        deepest = max(covering, key=lambda s: (s.level, s.start_page)) if covering else None
        pages.append(ExtractedPage(
            page_no=i + 1,
            section=deepest.title if deepest else "",
            chapter_revision=rev.group(1) if rev else "",
            chapter_date=date.group(1) if date else "",
            text=text,
            has_images=bool(page.get_images(full=False)),
        ))
    return sections, pages


def snippet(text: str, query: str, width: int = 160) -> str:
    flat = " ".join(text.split())
    idx = flat.lower().find(query.lower())
    if idx < 0:
        return flat[:width]
    a = max(0, idx - width // 2)
    return ("…" if a else "") + flat[a:a + width] + ("…" if a + width < len(flat) else "")


def find_pdf_page_for_section(sections: list[ExtractedSection], number: str) -> Optional[int]:
    for s in sections:
        if s.number == number:
            return s.start_page
    return None
