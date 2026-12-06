"""Import of ISRAIR 'Authorized Airports' lists per aircraft type (OM-A 2.3.7.2).

The source PDFs are two-column tables (ICAO, IATA). Some rows are printed in
red text and some have grey shading; the documents do not define these markings,
so they are recorded verbatim and flagged for the operator - never interpreted.

Entries are validated structurally. Nothing is silently corrected:
* an entry whose codes are evidently in the wrong columns is imported under the
  4-letter code, with the issue recorded;
* an entry without a valid 4-letter ICAO code is kept for review but cannot be
  matched to an airport;
* duplicates and IATA codes listed under different ICAO codes are flagged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

ICAO_RE = re.compile(r"^[A-Z]{4}$")
IATA_RE = re.compile(r"^[A-Z]{3}$")
GREY_MIN, GREY_MAX, LIGHT_MAX = 140, 200, 240


@dataclass
class ApprovalEntry:
    row: int
    raw_icao: str
    raw_iata: str
    icao: str = ""  # matched ICAO ('' if none could be determined)
    iata: str = ""
    red: bool = False
    shading: str = ""  # "", "GREY", "LIGHT GREY"
    issues: list[str] = field(default_factory=list)
    source_ref: str = ""  # e.g. file name for multi-file lists
    note: str = ""  # informational (e.g. pairing in a 4-column table) - not an issue

    @property
    def marking(self) -> str:
        parts = (["RED TEXT"] if self.red else []) + ([self.shading + " SHADING"] if self.shading else [])
        return " + ".join(parts)

    @property
    def needs_review(self) -> bool:
        return bool(self.issues) or not self.icao


def validate(entries: list[ApprovalEntry], flag_duplicates: bool = True) -> list[ApprovalEntry]:
    """Structural validation of raw (ICAO, IATA) pairs. Mutates and returns the entries.

    ``flag_duplicates=False`` for tables where repetition is expected (e.g. destination/alternate pair tables).
    """
    for e in entries:
        a, b = e.raw_icao.strip().upper(), e.raw_iata.strip().upper()
        if ICAO_RE.match(a):
            e.icao = a
            if IATA_RE.match(b):
                e.iata = b
            elif not b:
                e.issues.append("IATA code missing")
            elif ICAO_RE.match(b):
                e.issues.append(f"second column '{b}' looks like an ICAO code")
            else:
                e.issues.append(f"IATA code '{b}' incomplete or invalid")
        elif ICAO_RE.match(b) and IATA_RE.match(a):
            e.icao, e.iata = b, a
            e.issues.append(f"codes appear in swapped columns (ICAO column '{a}', IATA column '{b}')")
        elif not a:
            e.icao, e.iata = "", b if IATA_RE.match(b) else ""
            e.issues.append(f"ICAO code missing (IATA '{b}') - cannot be matched to an airport")
        else:
            e.issues.append(f"no valid 4-letter ICAO code ('{a}' / '{b}') - cannot be matched; possibly swapped "
                            "and truncated")
    by_icao: dict[str, list[ApprovalEntry]] = {}
    by_iata: dict[str, set[str]] = {}
    for e in entries:
        if e.icao:
            by_icao.setdefault(e.icao, []).append(e)
        code = e.iata or (e.raw_iata.strip().upper() if IATA_RE.match(e.raw_iata.strip().upper()) else "")
        if code:
            by_iata.setdefault(code, set()).add(e.icao or e.raw_icao.strip().upper())
    for icao, dup in by_icao.items():
        if len(dup) > 1 and flag_duplicates:
            rows = ", ".join(str(x.row) for x in dup)
            for x in dup:
                x.issues.append(f"duplicate entry (rows {rows})")
    for e in entries:
        code = e.iata or e.raw_iata.strip().upper()
        others = by_iata.get(code, set()) - {e.icao or e.raw_icao.strip().upper()}
        if others:
            e.issues.append(f"IATA {code} also listed under {', '.join(sorted(others))}")
    return entries


def parse_pdf(path: Path, family: Optional[str] = None) -> list[ApprovalEntry]:
    """Extract rows (with red text and shading) from an ICAO/IATA table PDF.

    Operator corrections for the family (e.g. A320_CORRECTIONS) are applied before validation."""
    import pymupdf

    doc = pymupdf.open(str(path))
    if not doc.is_pdf:  # PyMuPDF opens HTML / XML / images by their content, whatever the file name
        doc.close()
        raise ValueError("The file is not a PDF document.")
    entries: list[ApprovalEntry] = []
    for page in doc:
        spans = []
        for b in page.get_text("dict")["blocks"]:
            for line in b.get("lines", []):
                for s in line["spans"]:
                    t = s["text"].strip()
                    if t:
                        spans.append((s["bbox"], t, s["color"]))
        header = [sp for sp in spans if sp[1].upper() in ("ICAO", "IATA")]
        if len(header) < 2:
            continue
        icao_x = next(sp[0][0] for sp in header if sp[1].upper() == "ICAO")
        iata_x = next(sp[0][0] for sp in header if sp[1].upper() == "IATA")
        split_x = (icao_x + iata_x) / 2 + 1.5
        header_y = max(sp[0][3] for sp in header)
        body = sorted((sp for sp in spans if sp[0][1] > header_y - 0.1 and sp[1].upper() not in ("ICAO", "IATA")),
                      key=lambda sp: (sp[0][1] + sp[0][3]) / 2)
        rows: list[list] = []
        for sp in body:
            yc = (sp[0][1] + sp[0][3]) / 2
            if rows and abs(rows[-1][0] - yc) < 1.0:
                rows[-1][1].append(sp)
            else:
                rows.append([yc, [sp]])
        zoom = 12
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        x0 = min(sp[0][0] for sp in body) - 0.4
        x1 = max(sp[0][2] for sp in body) + 0.2
        for yc, cells in rows:
            col0 = " ".join(t for bb, t, _ in cells if (bb[0] + bb[2]) / 2 < split_x)
            col1 = " ".join(t for bb, t, _ in cells if (bb[0] + bb[2]) / 2 >= split_x)
            e = ApprovalEntry(row=len(entries) + 1, raw_icao=col0, raw_iata=col1,
                              red=any(c == 0xFF0000 for _, _, c in cells))
            e.shading = _shading(pix, zoom, x0, x1, yc)
            entries.append(e)
    if family == "A320":
        apply_corrections(entries, A320_CORRECTIONS, lambda e: (e.raw_icao.strip().upper(), e.raw_iata.strip().upper()))
    return validate(entries)


def _shading(pix, zoom: int, x0: float, x1: float, yc: float) -> str:
    import statistics
    vals = []
    steps = max(10, int((x1 - x0) / 0.1))
    for dy in (-0.35, -0.15, 0.0, 0.15, 0.35):
        for i in range(steps):
            x = x0 + i * (x1 - x0) / steps
            px, py = int(x * zoom), int((yc + dy) * zoom)
            if 0 <= px < pix.width and 0 <= py < pix.height:
                lum = sum(pix.pixel(px, py)) / 3
                if lum > 120:  # ignore text and grid lines
                    vals.append(lum)
    if not vals:
        return ""
    med = statistics.median(vals)
    if GREY_MIN <= med <= GREY_MAX:
        return "GREY"
    if GREY_MAX < med < LIGHT_MAX:
        return "LIGHT GREY"
    return ""


def cross_check(entries: list[ApprovalEntry], other: dict[str, set[str]], other_name: str) -> list[ApprovalEntry]:
    """Flag ICAO codes whose IATA differs from another list (``other``: ICAO -> set of IATA)."""
    for e in entries:
        if e.icao and e.iata and e.icao in other and other[e.icao] and e.iata not in other[e.icao]:
            e.issues.append(f"IATA {e.iata} differs from the {other_name} list ({'/'.join(sorted(other[e.icao]))})")
    return entries


# --------------------------------------------------------------------------- A330 lists (scanned images)
# The five A330 PDFs are scanned images without a text layer. They were transcribed by reading the
# rendered page images at high resolution (2026-11-16); every row was checked against the image.
# Format: (file, raw ICAO, raw IATA, note)
A330_TRANSCRIPTION: list[tuple[str, str, str, str]] = []
_A330_PAIRS = [  # A330 1.pdf - four columns: ICAO IATA | ICAO IATA (meaning of the pairing not stated)
    ("LKPR", "PRG", "EDDB", "BER"), ("LLER", "ETM", "LLBG", "TLV"), ("LGRP", "RHO", "LGAV", "ATH"),
    ("LGAV", "ATH", "LBWN", "VAR"), ("LIRF", "FCO", "LIPX", "VRN"), ("EYVI", "VNO", "EYKA", "KUN"),
    ("LIPX", "VRN", "LIRF", "FCO"), ("LBWN", "VAR", "LGAV", "ATH"), ("LLBG", "TLV", "LCLK", "LCA"),
    ("LCLK", "LCA", "LLBG", "TLV"), ("LHBP", "BUD", "LKPR", "PRG"), ("EINN", "SNN", "EIDW", "DUB"),
    ("ENBR", "BGO", "ENGM", "OSL"), ("EGLL", "LHR", "EHAM", "AMS"), ("LFPG", "CGD", "EGLL", "LHR"),
    ("EHAM", "AMS", "EGLL", "LHR"), ("LEMD", "MAD", "LEBL", "BCN"), ("EDDF", "FRA", "EDDM", "MUC"),
    ("LEBL", "BCN", "LEMD", "MAD"), ("EDDM", "MUC", "EDDF", "FRA"), ("EIDW", "DUB", "EINN", "SNN"),
    ("LPPT", "LIS", "LPPR", "OPO"), ("LPPR", "OPO", "LPPT", "LIS"), ("EDDB", "BER", "LHBP", "BUD"),
    ("LKPR", "PRG", "LHBP", "BUD"), ("EYKA", "KUN", "EYVI", "VNO"), ("ENGM", "OSL", "ENBR", "BGO"),
    ("UGTB", "TBS", "UBBB", "GYD"), ("EPKK", "KRK", "EPKT", "KTW"), ("EPWA", "WAW", "EPKK", "KRK"),
    ("EPKT", "KTW", "EPKK", "KRK"), ("EPRZ", "RZE", "EPKK", "KRK"), ("LROP", "OTP", "LBWN", "VAR"),
    ("LIMC", "MXP", "LIRF", "FCO"),
]
for a, b, c, d in _A330_PAIRS:
    # operator 2026-11-16: the pairing has no meaning - both airports authorised as destination and alternate
    A330_TRANSCRIPTION.append(("A330 1.pdf", a, b, f"4-column table, left (same row as {c})"))
    A330_TRANSCRIPTION.append(("A330 1.pdf", c, d, f"4-column table, right (same row as {a})"))
A330_TRANSCRIPTION += [("A330 2.pdf", a, b, "") for a, b in [
    ("OMDW", "DWC"), ("UAAA", "ALA"), ("OJAI", "AMM"), ("OBBI", "BAH"), ("UBBB", "GYD"), ("VOBL", "BLR"),
    ("", "BKK"), ("ZBAA", "PEK"), ("ZUUU", "CTU"), ("OMDB", "DXB"), ("ZGGG", "CAN"), ("HYD", "VOHS"),
    ("VABB", "BOM"), ("VIDP", "DEL"), ("PVG", "ZSPD"), ("SZX", "ZGSZ"), ("UTTT", "TAS"), ("ZHCC", "CGO"),
    ("UCFM", "BSZ"), ("UTAT", "TAZ"), ("UATT", "AKX"), ("UAII", "CIT")]]
A330_TRANSCRIPTION += [("a330 3.pdf", a, b, "") for a, b in [
    ("HAAB", "ADD"), ("GMAD", "AGA"), ("GMMN", "CMN"), ("HTDA", "DAR"), ("HDAM", "JIB"), ("FLKK", "LUN"),
    ("HTKJ", "JRO"), ("GMMX", "RAK"), ("HKMO", "MBA"), ("HKJK", "NBO"), ("HTZA", "ZNZ")]]
A330_TRANSCRIPTION += [("a330 4.pdf", a, b, "") for a, b in [("BIKF", "KEF"), ("BGSF", "SFJ"), ("LPLA", "TER")]]
A330_TRANSCRIPTION += [("a330 5.pdf", a, b, "") for a, b in [
    ("KJFK", "JFK"), ("KMIA", "MIA"), ("KEWR", "EWR"), ("KBDL", "BDL"), ("KBWI", "BWI"), ("KFLL", "FLL"),
    ("KBOS", "BOS"), ("KTUS", "TUS"), ("KPHL", "PHL"), ("KMZJ", "MZJ"), ("KIAD", "IAD"), ("CYQX", "YQX"),
    ("CYYR", "YYR"), ("CYHZ", "YHZ"), ("CYYT", "YYT"), ("CYUL", "YUL"), ("CYYZ", "YYZ"), ("KORD", "ORD")]]


# Operator corrections (confirmed by the operator, 2026-11-16).
# key: (file, source ICAO, source IATA) -> (ICAO, IATA, reason). The source values are kept in the entry note.
A330_CORRECTIONS: dict[tuple[str, str, str], tuple[str, str, str]] = {
    ("A330 2.pdf", "", "BKK"): ("VTBS", "BKK", "ICAO added - BKK is Bangkok (Suvarnabhumi) International"),
    ("A330 1.pdf", "LFPG", "CGD"): ("LFPG", "CDG", "IATA corrected - Paris Charles de Gaulle is CDG"),
    ("A330 2.pdf", "HYD", "VOHS"): ("VOHS", "HYD", "columns swapped in source - Hyderabad"),
    ("A330 2.pdf", "PVG", "ZSPD"): ("ZSPD", "PVG", "columns swapped in source - Shanghai Pudong"),
    ("A330 2.pdf", "SZX", "ZGSZ"): ("ZGSZ", "SZX", "columns swapped in source - Shenzhen"),
}

# A320 list (text PDF) - operator corrections 2026-11-16, keyed by (source ICAO, source IATA)
A320_CORRECTIONS: dict[tuple[str, str], tuple[str, str, str]] = {
    ("PEK", "ZBA"): ("ZBAA", "PEK", "columns swapped and ICAO truncated in source - Beijing Capital"),
    ("PVG", "ZSP"): ("ZSPD", "PVG", "columns swapped and ICAO truncated in source - Shanghai Pudong"),
    ("SZX", "ZGS"): ("ZGSZ", "SZX", "columns swapped and ICAO truncated in source - Shenzhen"),
    ("UCFM", "FRU"): ("UCFM", "BSZ", "IATA for UCFM is BSZ (operator)"),
}


def apply_corrections(entries: list[ApprovalEntry], table: dict, key_fn) -> list[ApprovalEntry]:
    """Apply operator corrections before validation; source values are kept in the entry note."""
    for e in entries:
        corr = table.get(key_fn(e))
        if corr:
            note = f"OPERATOR CORRECTION 2026-11-16: {corr[2]} (source document: '{e.raw_icao}' / '{e.raw_iata}')"
            e.note = f"{e.note}; {note}" if e.note else note
            e.raw_icao, e.raw_iata = corr[0], corr[1]
    return entries


def a330_entries() -> list[ApprovalEntry]:
    es = [ApprovalEntry(row=i + 1, raw_icao=a, raw_iata=b, source_ref=f, note=n)
          for i, (f, a, b, n) in enumerate(A330_TRANSCRIPTION)]
    apply_corrections(es, A330_CORRECTIONS, lambda e: (e.source_ref, e.raw_icao, e.raw_iata))
    return validate(es, flag_duplicates=False)


def summary(entries: list[ApprovalEntry]) -> dict:
    return {
        "rows": len(entries),
        "matched": len({e.icao for e in entries if e.icao}),
        "unmatched": [e for e in entries if not e.icao],
        "review": [e for e in entries if e.needs_review],
        "red": [e for e in entries if e.red],
        "grey": [e for e in entries if e.shading],
    }


def family_from_name(name: str) -> Optional[str]:
    n = name.upper().replace("-", "").replace(" ", "")
    for fam in ("A320", "A330"):
        if fam in n:
            return fam
    return None
