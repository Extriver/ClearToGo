"""Import of the operator's 'Authorized Airports' lists per aircraft type (OM-A 2.3.7.2).

The source is a PDF two-column table (ICAO, IATA), or an Excel (.xlsx) / CSV file (2026-12-11). In PDFs some rows are
printed in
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
    no_iata: bool = False  # the operator confirmed the airport has no IATA code (OPR-APL-001 'no_iata')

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
                if not e.no_iata:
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


def parse_pdf(path: Path, family: Optional[str] = None, corrections: Optional[list] = None,
              remove_duplicates: Optional[list] = None, notes: Optional[dict] = None,
              no_iata: Optional[list] = None, remove: Optional[list] = None) -> list[ApprovalEntry]:
    """Extract rows (with red text and shading) from an ICAO/IATA table PDF.

    ``corrections``: the operator's corrections for this list - rows [source ICAO, source IATA, ICAO, IATA, reason]
    from rule OPR-APL-001 (OM-A pack, never in the installer). Applied before validation."""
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
    operator_fixes(entries, corrections, remove_duplicates, notes, no_iata, remove)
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


def corrections_table(rows: list) -> dict[tuple[str, str], tuple[str, str, str]]:
    """Rule rows [source ICAO, source IATA, ICAO, IATA, reason] -> {(source ICAO, source IATA): (ICAO, IATA, reason)}.
    Malformed rows are ignored."""
    out = {}
    for r in rows or []:
        if isinstance(r, (list, tuple)) and len(r) == 5 and all(isinstance(x, str) for x in r):
            out[(r[0].strip().upper(), r[1].strip().upper())] = (r[2].strip().upper(), r[3].strip().upper(), r[4])
    return out


def apply_corrections(entries: list[ApprovalEntry], table: dict, key_fn) -> list[ApprovalEntry]:
    """Apply operator corrections before validation; source values are kept in the entry note."""
    for e in entries:
        corr = table.get(key_fn(e))
        if corr:
            note = f"OPERATOR CORRECTION: {corr[2]} (source document: '{e.raw_icao}' / '{e.raw_iata}')"
            e.note = f"{e.note}; {note}" if e.note else note
            e.raw_icao, e.raw_iata = corr[0], corr[1]
    return entries


def operator_fixes(entries: list[ApprovalEntry], corrections: Optional[list] = None,
                   remove_duplicates: Optional[list] = None, notes=None,
                   no_iata: Optional[list] = None, remove: Optional[list] = None) -> list[ApprovalEntry]:
    """The operator's fixes of its own list (rule OPR-APL-001, OM-A pack), before validation. Mutates and returns.

    ``corrections``: rows [source ICAO, source IATA, ICAO, IATA, reason]; ``remove_duplicates``: ICAO codes listed twice
    by mistake - the first row is kept, the later copies dropped (operator 2026-12-25); ``notes``: rows [ICAO, text]
    (or {ICAO: text}) added to
    the entry note (information only, e.g. an airport that has closed); ``no_iata``: ICAO codes of airports that have no
    IATA code (operator-confirmed - a missing IATA is then not an issue); ``remove``: ICAO codes of rows the operator
    took off the list (every row of that code dropped, operator 2026-12-25)."""
    if corrections:
        apply_corrections(entries, corrections_table(corrections),
                          lambda e: (e.raw_icao.strip().upper(), e.raw_iata.strip().upper()))
    gone = {str(x).strip().upper() for x in (remove or []) if isinstance(x, str)}
    if gone:
        entries[:] = [e for e in entries if e.raw_icao.strip().upper() not in gone]
    dup = {str(x).strip().upper() for x in (remove_duplicates or []) if isinstance(x, str)}
    if dup:
        seen: set[str] = set()
        kept = []
        for e in entries:
            k = e.raw_icao.strip().upper()
            if k in dup and k in seen:
                continue
            seen.add(k)
            kept.append(e)
        entries[:] = kept
    none = {str(x).strip().upper() for x in (no_iata or []) if isinstance(x, str)}
    if isinstance(notes, list):
        notes = {str(r[0]).strip().upper(): str(r[1]) for r in notes
                 if isinstance(r, (list, tuple)) and len(r) >= 2 and r[0]}
    for e in entries:
        if e.raw_icao.strip().upper() in none and not e.raw_iata.strip():
            e.no_iata = True
            if "no IATA code" not in e.note:
                e.note = f"{e.note}; OPERATOR: no IATA code" if e.note else "OPERATOR: no IATA code"
        n = (notes or {}).get(e.raw_icao.strip().upper()) if isinstance(notes, dict) else None
        if isinstance(n, str) and n.strip():
            text = f"OPERATOR NOTE: {n.strip()}"
            if text not in e.note:
                e.note = f"{e.note}; {text}" if e.note else text
    return entries


def summary(entries: list[ApprovalEntry]) -> dict:
    return {
        "rows": len(entries),
        "matched": len({e.icao for e in entries if e.icao}),
        "unmatched": [e for e in entries if not e.icao],
        "review": [e for e in entries if e.needs_review],
        "red": [e for e in entries if e.red],
        "grey": [e for e in entries if e.shading],
    }


# --------------------------------------------------------------------------- Excel / CSV lists (2026-12-11)
# Airlines keep their lists in different layouts: the ICAO / IATA columns are found by their headings, else by their
# content (the column of 4-letter codes, the column of 3-letter codes). Several ICAO / IATA pairs side by side are
# read as one list. Every row is validated like a PDF row; nothing is guessed.

TABLE_SUFFIXES = (".xlsx", ".csv", ".txt")
_MAX_XML = 30 * 1024 * 1024  # bytes of one worksheet / string table - an authorised airports list is far smaller
_MAX_COLS = 256  # columns read per row: a cell reference like 'ZZZZZZZZZ1' must not build a huge row (security test)


def read_table_rows(path: Path) -> list[tuple[str, list[list[str]]]]:
    """(sheet name, rows of cell text) of an .xlsx workbook or a CSV file."""
    suffix = Path(path).suffix.lower()
    if suffix == ".xls":
        raise ValueError("Old Excel files (.xls) cannot be read: save the list as .xlsx or .csv and import that.")
    if suffix == ".xlsx":
        return _read_xlsx(Path(path))
    if suffix in (".csv", ".txt"):
        return [(Path(path).stem, _read_csv(Path(path)))]
    raise ValueError("The list must be a PDF, an Excel file (.xlsx) or a CSV file.")


def _read_csv(path: Path) -> list[list[str]]:
    import csv
    if path.stat().st_size > _MAX_XML:
        raise ValueError("The file is too large for an authorised airports list.")
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        delim = dialect.delimiter
    except csv.Error:
        delim = ","
    return [[c.strip() for c in row] for row in csv.reader(text.splitlines(), delimiter=delim)]


def _read_xlsx(path: Path) -> list[tuple[str, list[list[str]]]]:
    import zipfile
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    rel_ns = "{http://schemas.openxmlformats.org/package/2006/relationships}"
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ValueError("The file is not a readable Excel (.xlsx) workbook.") from None
    with z:
        def xml(name: str):
            info = z.getinfo(name)
            if info.file_size > _MAX_XML:
                raise ValueError("The workbook is too large for an authorised airports list.")
            try:
                return ET.fromstring(z.read(name))
            except ET.ParseError as exc:  # also an 'entity expansion' (billion laughs) file
                raise ValueError(f"The workbook cannot be read ({exc}).") from None

        names = set(z.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for si in xml("xl/sharedStrings.xml").findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t")))
        targets = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for rel in xml("xl/_rels/workbook.xml.rels").iter(f"{rel_ns}Relationship"):
                t = rel.get("Target", "").lstrip("/")
                targets[rel.get("Id")] = t if t.startswith("xl/") else "xl/" + t
        sheets = []
        for sh in xml("xl/workbook.xml").iter(f"{{{ns['m']}}}sheet"):
            target = targets.get(sh.get(f"{{{ns['r']}}}id"), "")
            if target in names:
                sheets.append((sh.get("name") or target, target))
        out = []
        for name, target in sheets:
            rows: list[list[str]] = []
            for row in xml(target).iter(f"{{{ns['m']}}}row"):
                cells: dict[int, str] = {}
                for c in row.findall("m:c", ns):
                    ref, typ = c.get("r", ""), c.get("t", "")
                    col = 0
                    for ch in re.match(r"[A-Z]*", ref).group(0):
                        col = col * 26 + ord(ch) - 64
                    col = col - 1 if col else len(cells)
                    if col >= _MAX_COLS:
                        continue
                    if typ == "inlineStr":
                        val = "".join(t.text or "" for t in c.iter(f"{{{ns['m']}}}t"))
                    else:
                        v = c.find("m:v", ns)
                        val = v.text if v is not None and v.text else ""
                        if typ == "s" and val.isdigit() and int(val) < len(shared):
                            val = shared[int(val)]
                    cells[col] = val.strip()
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
            out.append((name, rows))
        return out


def _code_columns(rows: list[list[str]]) -> tuple[int, list[tuple[int, int]]]:
    """(index of the header row or -1, [(ICAO column, IATA column or -1)])."""
    for i, row in enumerate(rows[:15]):
        heads = [c.strip().upper() for c in row]
        icao_cols = [j for j, h in enumerate(heads) if "ICAO" in h]
        iata_cols = [j for j, h in enumerate(heads) if "IATA" in h]
        if icao_cols:
            pairs, used = [], set()
            for j in icao_cols:
                right = [k for k in iata_cols if k > j and k not in used]
                near = min(right, default=-1) if right else min((k for k in iata_cols if k not in used),
                                                                  key=lambda k: abs(k - j), default=-1)
                if near >= 0:
                    used.add(near)
                pairs.append((j, near))
            return i, pairs
    width = max((len(r) for r in rows), default=0)

    def share(j: int, rx) -> float:  # the first row is left out: it may be a title or a heading
        vals = [r[j].strip().upper() for r in rows[1:] if j < len(r) and r[j].strip()]
        return sum(1 for v in vals if rx.match(v)) / len(vals) if vals else 0.0

    icao = max(range(width), key=lambda j: share(j, ICAO_RE), default=-1)
    if icao < 0 or share(icao, ICAO_RE) < 0.6:
        return -1, []
    iata = max((j for j in range(width) if j != icao), key=lambda j: share(j, IATA_RE), default=-1)
    return -1, [(icao, iata if iata >= 0 and share(iata, IATA_RE) >= 0.6 else -1)]


def parse_table(path: Path, corrections: Optional[list] = None, remove_duplicates: Optional[list] = None,
                notes: Optional[dict] = None, no_iata: Optional[list] = None,
                remove: Optional[list] = None) -> list[ApprovalEntry]:
    """Entries of an Excel / CSV authorised airports list (validated, corrections applied like a PDF list)."""
    entries: list[ApprovalEntry] = []
    multi_pair = False
    found_any = False
    for sheet, rows in read_table_rows(path):
        head, pairs = _code_columns(rows)
        if not pairs:
            continue
        found_any = True
        multi_pair = multi_pair or len(pairs) > 1
        for r, row in enumerate(rows[head + 1:], start=head + 2):
            for n, (ci, cj) in enumerate(pairs):
                a = row[ci].strip() if ci < len(row) else ""
                b = row[cj].strip() if 0 <= cj < len(row) else ""
                if not a and not b:
                    continue
                note = f"{len(pairs)} ICAO/IATA column pairs, pair {n + 1}" if len(pairs) > 1 else ""
                entries.append(ApprovalEntry(row=len(entries) + 1, raw_icao=a, raw_iata=b,
                                             source_ref=f"{Path(path).name} / {sheet} row {r}", note=note))
    if not found_any:
        raise ValueError("No ICAO column was found. The list needs a column headed 'ICAO' (and 'IATA'), or a column "
                         "of 4-letter ICAO codes.")
    operator_fixes(entries, corrections, remove_duplicates, notes, no_iata, remove)
    return validate(entries, flag_duplicates=not multi_pair)
