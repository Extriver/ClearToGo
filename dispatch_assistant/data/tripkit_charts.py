"""Where each chart is in the local Jeppesen Trip Kit PDFs - to show the chart of an approach in the app.

The index (airport -> chart reference, title, file, page) is built from the page headers and cached next to the
PDFs (``chart-index.json``, per file size / time). The PDFs are licensed to the operator: only read here.
Pure module (no Qt / DB)."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from typing import Callable, Optional

INDEX_NAME = "chart-index.json"
INDEX_VERSION = "1"
_ANY_REF = re.compile(r"^(\d{2}-\d{1,2}[A-Z0-9]{0,4})$")
_IMPORTED = re.compile(r"Imported from Jeppesen Trip Kit \(([^,()]+\.pdf), page (\d+)\)", re.I)


@dataclass
class ChartPage:
    icao: str
    ref: str          # e.g. 11-1, 10-9, 21-2A
    title: str
    file: str         # file name inside the trip kit folder
    page: int         # 1-based

    @property
    def label(self) -> str:
        return f"{self.ref}  {self.title}".strip()


def _scan(path: str) -> list[ChartPage]:
    import pymupdf
    from .jeppesen_tripkit import _header
    out: list[ChartPage] = []
    name = os.path.basename(path)
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc):
            words = page.get_text("words", clip=pymupdf.Rect(0, 0, page.rect.width, 90))
            icao, ref, _date, title = _header(words, page.rect.width)
            if not icao:
                continue
            if not ref:
                ref = next((m.group(1) for w in words if 15 < w[1] < 85 for m in [_ANY_REF.match(w[4])] if m), "")
            out.append(ChartPage(icao, ref, title, name, i + 1))
    return out


def chart_index(folder: str, progress: Optional[Callable] = None) -> dict[str, list[ChartPage]]:
    """{icao: [ChartPage]} for every trip kit PDF in ``folder`` (cached)."""
    if not folder or not os.path.isdir(folder):
        return {}
    path = os.path.join(folder, INDEX_NAME)
    try:
        with open(path, encoding="utf-8") as fh:
            cache = json.load(fh)
        if cache.get("version") != INDEX_VERSION:
            cache = {}
    except (OSError, ValueError):
        cache = {}
    files = cache.get("files", {})
    pdfs = sorted(f for f in os.listdir(folder) if f.lower().endswith(".pdf"))
    changed = False
    out: dict[str, list[ChartPage]] = {}
    for n, f in enumerate(pdfs):
        full = os.path.join(folder, f)
        st = os.stat(full)
        key = f"{st.st_size}:{int(st.st_mtime)}"
        ent = files.get(f)
        if not ent or ent.get("key") != key:
            if progress:
                progress(f, n, len(pdfs))
            try:
                pages = [asdict(p) for p in _scan(full)]
            except Exception:  # damaged file: nothing indexed from it
                pages = []
            ent = files[f] = {"key": key, "pages": pages}
            changed = True
        for p in ent["pages"]:
            cp = ChartPage(**p)
            out.setdefault(cp.icao, []).append(cp)
    for gone in set(files) - set(pdfs):
        del files[gone]
        changed = True
    if changed:
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"version": INDEX_VERSION, "files": files}, fh)
        except OSError:
            pass
    return out


def index_ready(folder: str) -> bool:
    """True if the cached index covers every PDF in the folder (no scanning needed)."""
    try:
        with open(os.path.join(folder, INDEX_NAME), encoding="utf-8") as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        return False
    if cache.get("version") != INDEX_VERSION:
        return False
    files = cache.get("files", {})
    for f in os.listdir(folder):
        if f.lower().endswith(".pdf"):
            st = os.stat(os.path.join(folder, f))
            if files.get(f, {}).get("key") != f"{st.st_size}:{int(st.st_mtime)}":
                return False
    return True


def _norm_rwy(text: str) -> str:
    m = re.search(r"\bRwys?\s*(\d{1,2})([LRC]?)", text or "", re.I)
    return f"{int(m.group(1)):02d}{m.group(2).upper()}" if m else ""


def find_chart(pages: list[ChartPage], chart_ref: str = "", remarks: str = "", runway: str = "",
               approach_type: str = "") -> Optional[ChartPage]:
    """The trip kit page of a saved approach: the page recorded by the import, else its chart reference, else the
    first approach chart of the runway (and type). None if not found."""
    m = _IMPORTED.search(remarks or "")
    if m:
        hit = next((p for p in pages if p.file == m.group(1) and p.page == int(m.group(2))), None)
        if hit:
            return hit
    if chart_ref:
        hit = next((p for p in pages if p.ref == chart_ref.strip()), None)
        if hit:
            return hit
    rwy = (runway or "").upper().lstrip("0")
    if rwy:
        cands = [p for p in pages if re.match(r"^\d[1-8]-", p.ref) and _norm_rwy(p.title).lstrip("0") == rwy]
        typ = (approach_type or "").split()[0].upper() if approach_type else ""
        typed = [p for p in cands if typ and typ in p.title.upper()]
        if typed or cands:
            return (typed or cands)[0]
    return None


__all__ = ["ChartPage", "chart_index", "index_ready", "find_chart", "INDEX_NAME"]
