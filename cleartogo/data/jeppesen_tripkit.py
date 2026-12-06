"""Read published approach minima from Jeppesen Trip Kit PDFs (operator 2026-12-03).

The trip kit is downloaded by the dispatcher (Jeppesen Trip Kit, company subscription) and kept locally - it is
licensed data, like the OM-A: never committed or sent anywhere. This module only READS the PDF: it finds the
approach charts (11- to 18- pages), reads the minima box using the chart's own grid lines (merged cells across
aircraft categories are resolved by the lines, not guessed) and returns proposals. Nothing is saved here; the
Approach Minima Database import shows the proposals and saves the ticked ones as NOT VERIFIED.

Safety: a value that cannot be read with certainty is not invented - the chart gets an issue and the dispatcher
enters it manually. RVR and VIS are kept separate, with the unit as printed (m / ft / SM).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

# --------------------------------------------------------------------------------------------------------- results


@dataclass
class CatMinima:
    """Published minima of one approach variant for one aircraft category."""

    cat: str
    da_ft: Optional[int] = None
    dh_ft: Optional[int] = None
    mda_ft: Optional[int] = None
    mdh_ft: Optional[int] = None
    rvr_value: str = ""
    rvr_unit: str = ""
    vis_value: str = ""
    vis_unit: str = ""
    remarks: list[str] = field(default_factory=list)
    na: bool = False  # chart: 'NOT APPLICABLE' / 'NA' for this category

    @property
    def has_height(self) -> bool:
        return any(v is not None for v in (self.da_ft, self.dh_ft, self.mda_ft, self.mdh_ft))

    @property
    def has_vis(self) -> bool:
        return bool(self.rvr_value or self.vis_value)


@dataclass
class ApproachProposal:
    """One approach variant read from a chart (e.g. 'ILS' or 'LOC (GS out)' of an 'ILS or LOC Rwy 01' chart)."""

    icao: str
    runway: str
    approach_type: str  # ILS / LOC / LPV / LNAV/VNAV / LNAV / RNP / VOR / NDB / GLS / CIRCLING ...
    variant: str  # as printed in the minima box, e.g. 'LOC (GS out)'
    chart_ref: str
    chart_date: str
    title: str
    basis: str  # minima basis printed on the box: 'Std/State', 'State', 'Standard', 'TERPS', 'PANS OPS' ...
    page: int  # 1-based page in the PDF
    source_file: str
    minima: list[CatMinima] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues

    @property
    def name(self) -> str:
        if self.approach_type == "CIRCLING":
            return f"CIRCLING ({self.title})" if self.title else "CIRCLING"
        return f"{self.variant} RWY {self.runway}" if self.runway else self.variant


@dataclass
class ChartRead:
    """Everything read from one approach chart page."""

    icao: str
    chart_ref: str
    chart_date: str
    title: str
    page: int
    source_file: str
    approaches: list[ApproachProposal] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------------------------------- geometry

CATS = ("A", "B", "C", "D")
# approach charts 11- to 18-; the 2nd, 3rd... airport of a city index uses 21-, 31-... (e.g. KJFK 21-1)
_CHART_REF = re.compile(r"^([1-9][1-8]-\d{1,2}[A-Z0-9]{0,3})$")
_ICAO_HDR = re.compile(r"^([A-Z]{4})/[A-Z0-9]{3}$")
_DATE = re.compile(r"\b(\d{1,2}) (JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC) (\d{2})\b")
_EFF = re.compile(r"\.?Eff\.?\s*(\d{1,2})\.?\s*([A-Z][a-z]{2})\.?")
_RWY = re.compile(r"\bRwys?\s*(\d{1,2}[LRC]?(?:\s*(?:/|,|&|and)\s*\d{1,2}[LRC]?)*)\b", re.I)


@dataclass
class _Ch:
    c: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    font: str
    base: float = 0.0  # baseline (y of the glyph origin)
    lbase: float = 0.0  # baseline of the text line the character belongs to (PyMuPDF line, largest span)

    @property
    def vy0(self) -> float:  # visual top of the glyph (cap height), not the font box
        return self.base - 0.72 * self.size

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:  # visual centre of the glyph
        return (self.vy0 + self.base) / 2 if self.base else (self.y0 + self.y1) / 2


@dataclass
class _Seg:
    pos: float  # y of a horizontal line / x of a vertical line
    a: float  # start of the covered range
    b: float  # end of the covered range


class _Grid:
    def __init__(self, hs: list[_Seg], vs: list[_Seg]):
        self.hs, self.vs = hs, vs

    def above(self, x: float, y: float, tol: float = 0.6) -> Optional[float]:
        c = [s.pos for s in self.hs if s.pos < y and s.a - tol <= x <= s.b + tol]
        return max(c) if c else None

    def below(self, x: float, y: float, tol: float = 0.6) -> Optional[float]:
        c = [s.pos for s in self.hs if s.pos > y and s.a - tol <= x <= s.b + tol]
        return min(c) if c else None

    def left(self, x: float, y: float, tol: float = 0.6) -> Optional[float]:
        c = [s.pos for s in self.vs if s.pos < x and s.a - tol <= y <= s.b + tol]
        return max(c) if c else None

    def right(self, x: float, y: float, tol: float = 0.6) -> Optional[float]:
        c = [s.pos for s in self.vs if s.pos > x and s.a - tol <= y <= s.b + tol]
        return min(c) if c else None

    def cell(self, x: float, y: float):
        return self.left(x, y), self.above(x, y), self.right(x, y), self.below(x, y)


def _segments(page, clip) -> _Grid:
    hs, vs = [], []
    for dr in page.get_drawings():
        for it in dr["items"]:
            if it[0] == "l":
                p, q = it[1], it[2]
                if abs(p.y - q.y) < 0.6 and abs(p.x - q.x) > 1.5:
                    hs.append(_Seg((p.y + q.y) / 2, min(p.x, q.x), max(p.x, q.x)))
                elif abs(p.x - q.x) < 0.6 and abs(p.y - q.y) > 1.5:
                    vs.append(_Seg((p.x + q.x) / 2, min(p.y, q.y), max(p.y, q.y)))
            elif it[0] == "re":
                r = it[1]
                if r.height < 1.6 and r.width > 1.5:
                    hs.append(_Seg((r.y0 + r.y1) / 2, r.x0, r.x1))
                elif r.width < 1.6 and r.height > 1.5:
                    vs.append(_Seg((r.x0 + r.x1) / 2, r.y0, r.y1))
                elif r.width > 3 and r.height > 3 and not dr.get("fill"):  # outlined box: its four sides
                    hs += [_Seg(r.y0, r.x0, r.x1), _Seg(r.y1, r.x0, r.x1)]
                    vs += [_Seg(r.x0, r.y0, r.y1), _Seg(r.x1, r.y0, r.y1)]
    x0, y0, x1, y1 = clip
    hs = [s for s in hs if y0 - 1 <= s.pos <= y1 + 1 and s.b >= x0 and s.a <= x1]
    vs = [s for s in vs if x0 - 1 <= s.pos <= x1 + 1 and s.b >= y0 and s.a <= y1]
    if hs:
        # a cell border ends on a vertical line (or the box edge); a short line ending in the open is a text
        # decoration (e.g. '___MDA(H)___') and must not split cells
        left, right = min(s.a for s in hs), max(s.b for s in hs)

        def anchored(x: float, y: float) -> bool:
            return (abs(x - left) < 2.5 or abs(x - right) < 2.5
                    or any(abs(v.pos - x) < 2.5 and v.a - 2.5 <= y <= v.b + 2.5 for v in vs))

        hs = [s for s in hs if s.b - s.a > (right - left) * 0.5 or (anchored(s.a, s.pos) and anchored(s.b, s.pos))]
    return _Grid(hs, vs)


def _chars(page) -> list[_Ch]:
    out = []
    for b in page.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", []):
            spans = [sp for sp in ln["spans"] if sp["chars"]]
            if not spans:
                continue
            main = max(spans, key=lambda sp: (sp["size"], len(sp["chars"])))
            lbase = main["chars"][0]["origin"][1]
            for sp in spans:
                for c in sp["chars"]:
                    x0, y0, x1, y1 = c["bbox"]
                    base = c["origin"][1]
                    # PyMuPDF sometimes puts a character of the next text line into this one: a character far off
                    # the line's baseline (more than a raised fraction numerator) belongs to its own line
                    lb = lbase if abs(base - lbase) <= 0.9 * sp["size"] else base
                    out.append(_Ch(c["c"], x0, y0, x1, y1, sp["size"], sp["font"], base, lb))
    # text drawn twice (fake bold) gives every character twice at the same place
    seen, uniq = set(), []
    for c in out:
        k = (c.c, round(c.x0 * 2), round(c.base * 2))
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq


def _is_marker(ch: _Ch) -> bool:
    """Footnote markers (white digit in a black circle / square) use Jeppesen's symbol fonts."""
    return ch.c.isdigit() and ("FT-84" in ch.font or "FT-85" in ch.font or "FT-86" in ch.font)


def _text(chars: list[_Ch]) -> tuple[str, list[str]]:
    """Text of the characters of one cell, in reading order, with stacked fractions written as 'n/d'.
    Returns (text, footnote markers)."""
    markers = sorted({c.c for c in chars if _is_marker(c)})
    cs = [c for c in chars if not _is_marker(c) and c.c.strip()]
    if not cs:
        return "", markers
    # lines: PyMuPDF's text lines, merged when they share a baseline (a stacked fraction stays in its line)
    bases = sorted({round(c.lbase, 1) for c in cs})
    groups: list[list[float]] = []
    for v in bases:
        if groups and v - groups[-1][-1] <= 1.2:
            groups[-1].append(v)
        else:
            groups.append([v])
    key = {v: i for i, g in enumerate(groups) for v in g}
    lines: list[list[_Ch]] = [[] for _ in groups]
    for c in cs:
        lines[key[round(c.lbase, 1)]].append(c)
    # a stacked fraction PyMuPDF puts on a line of its own (US charts: 'RVR 24' / 'or 1/2', the 1/2 printed in
    # the small text size) belongs to the line its denominator sits on
    def _lb(ln):
        return max(ln, key=lambda k: k.size).lbase
    for i, ln in enumerate(lines):
        if len(lines) > 1 and len(ln) >= 2 and all(c.c.isdigit() for c in ln) and max(c.base for c in ln) - \
                min(c.base for c in ln) > min(c.size for c in ln) * 0.35:
            low = max(c.base for c in ln)
            js = [j for j, o in enumerate(lines) if j != i and o and abs(_lb(o) - low) <= 1.5]
            if js:
                lines[js[0]] += ln
                lines[i] = []
    lines = [ln for ln in lines if ln]
    lines.sort(key=_lb)
    out = []
    for ln in lines:
        ln.sort(key=lambda c: c.x0)
        big = max(c.size for c in ln)
        lb = max(ln, key=lambda k: k.size).lbase
        s, prev, i = "", None, 0
        while i < len(ln):
            c = ln[i]
            nxt = ln[i + 1] if i + 1 < len(ln) else None
            # stacked fraction: small digit raised above the line, followed by a small lowered digit
            small = (c.size < big * 0.8 and nxt is not None and nxt.size < big * 0.8) or (
                nxt is not None and c.base < lb - c.size * 0.5 and nxt.base >= lb - 0.6)  # same size, stacked
            if (c.c.isdigit() and nxt and nxt.c.isdigit() and small
                    and c.base < lb - c.size * 0.3 and nxt.base - c.base > c.size * 0.35
                    and nxt.x0 - c.x1 < c.size * 1.2):
                frac = f"{c.c}/{nxt.c}"
                if prev is not None and prev.c.isdigit():
                    s += " "
                elif s and not s.endswith(" "):
                    s += " "
                s += frac
                prev, i = nxt, i + 2
                continue
            if prev is not None and c.x0 - prev.x1 > max(1.0, min(c.size, prev.size) * 0.25) and not s.endswith(" "):
                s += " "
            s += c.c
            prev, i = c, i + 1
        out.append(" ".join(s.split()))
    return " ".join(out).replace("’", "'").replace("´", "'"), markers


# ---------------------------------------------------------------------------------------------- value parsing

_HT = r"(\d{2,5})\s*'\s*\(\s*(\d{2,5})\s*'\s*\)"  # 335'(200')
_FRAC = r"\d{1,2}(?:\s+\d/\d{1,2})?|\d/\d{1,2}"


_NA = re.compile(r"^(?:NOT\s+(?:APPLICABLE|AUTHORI[SZ]ED|AUTH|APPLICABLE)|N/?A)$", re.I)


def parse_vis_cell(text: str, kind_hint: str = "", sm_region: bool = False) -> tuple[dict, list[str]]:
    """One RVR / visibility cell. Returns ({rvr_value, rvr_unit, vis_value, vis_unit} or {'na': True}, problems).

    'R550m' / 'RVR 550m' (RVR, m) - 'V1500m' / 'VIS 1500m' / 'V5km' (VIS) - 'R/V1500m' (RVR or VIS, both kept) -
    'RVR 24 or 1/2' / 'R50 or V1' (USA / Canada: RVR in hundreds of feet, or VIS in SM) - 'V1 1/4' / '2 1/2'
    (VIS, SM; a plain number only where SM is the national unit, ``sm_region``) - 'NOT APPLICABLE' / 'NA'."""
    t = " ".join(text.replace("RVR", " RVR ").replace("–", "-").split())
    if not t:
        return {}, ["empty"]
    if _NA.match(t):
        return {"na": True}, []
    frac = r"(" + _FRAC + r")"
    # RVR with a unit, or the US / Canadian hundreds-of-feet form, optionally 'or' a visibility in SM
    m = re.fullmatch(r"(?:RVR|R)\s*(\d{1,4})\s*(m|ft)?(?:\s*or\s*(?:V|VIS)?\s*" + frac + r")?", t, re.I)
    if m:
        v, u, alt = m.groups()
        out = {}
        if u:
            out.update(rvr_value=v, rvr_unit=u.upper())
        elif len(v) == 2 and sm_region:  # 'RVR 24' / 'R50' = 2400 / 5000 ft
            out.update(rvr_value=str(int(v) * 100), rvr_unit="FT")
        else:
            return {}, [f"'{t}': RVR without a unit"]
        if alt:
            if not sm_region:
                return {}, [f"'{t}': visibility without a unit"]
            out.update(vis_value=alt, vis_unit="SM")
        return out, []
    m = re.fullmatch(r"R\s*(\d{2,4})\s*m\s*(?:/|or)?\s*V\s*(\d{3,5})\s*m", t)
    if m:
        return {"rvr_value": m.group(1), "rvr_unit": "M", "vis_value": m.group(2), "vis_unit": "M"}, []
    m = re.fullmatch(r"R\s*/\s*V\s*(\d{3,5})\s*m", t)
    if m:  # RVR or VIS, same value
        return {"rvr_value": m.group(1), "rvr_unit": "M", "vis_value": m.group(1), "vis_unit": "M"}, []
    m = re.fullmatch(r"(?:V|VIS)\s*(\d{3,5})\s*m", t)
    if m:
        return {"vis_value": m.group(1), "vis_unit": "M"}, []
    m = re.fullmatch(r"(?:V|VIS)?\s*(\d{1,2}(?:\.\d)?)\s*km", t, re.I)
    if m:
        return {"vis_value": m.group(1), "vis_unit": "KM"}, []
    m = re.fullmatch(r"(?:V|VIS)\s*" + frac, t)
    if m:
        if not sm_region:
            return {}, [f"'{t}': visibility without a unit"]
        return {"vis_value": m.group(1), "vis_unit": "SM"}, []
    m = re.fullmatch(r"(\d{3,4})\s*m", t)
    if m:
        k = kind_hint.upper()
        if k in ("RVR", "VIS"):
            return ({"rvr_value": m.group(1), "rvr_unit": "M"} if k == "RVR"
                    else {"vis_value": m.group(1), "vis_unit": "M"}), []
        return {}, [f"'{t}': RVR or visibility not printed"]
    if re.fullmatch(_FRAC, t) and sm_region:
        return {"vis_value": t, "vis_unit": "SM"}, []
    return {}, [f"'{t}' not understood"]


def _norm_labels(text: str) -> str:
    """'DA/' printed over 'MDA(H)' (stacked, beside a large figure) reads as an interleaved token such as
    'DMAD/A(H)': a token made of exactly those characters is the DA/MDA(H) label."""
    out = []
    for tok in text.split():
        if len(tok) >= 8 and sorted(tok) == sorted("DA/MDA(H)"):
            tok = "DA/MDA(H)"
        elif len(tok) >= 6 and sorted(tok) == sorted("DA/MDA"):
            tok = "DA/MDA"
        out.append(tok)
    return " ".join(out)


def parse_heights(text: str) -> tuple[dict[str, dict], str, list[str]]:
    """DA(H)/MDA(H) of a header cell. Returns ({cat or '*': {kind, alt, height}}, kind, problems).
    'DA(H) 335'(200')' / 'MDA(H) 760'(297')' / 'DA/MDA(H) AB: 390'(255') C: 410'(275') D: 420'(285')' /
    'DA(H) A: 956'(202') C: 976'(222') B: 966'(212') D: 985'(231')'."""
    t = text.replace("’", "'")
    probs: list[str] = []
    kind = ""
    if re.search(r"\bDA/\s*MDA\s*\(H\)|\bDA ?\(H\)\s*/\s*MDA", t):
        kind = "DA/MDA"
    elif re.search(r"\bMDA\s*\(H\)", t):
        kind = "MDA"
    elif re.search(r"\bDA\s*\(H\)", t):
        kind = "DA"
    if re.search(r"\bRA\s*\d", t):
        probs.append("radio altimeter minimum (CAT II/III) - enter manually")
    # climb gradients ('MIN 2.5% (152'/NM)') are not heights
    t = re.sub(r"\(?\s*\d{2,4}\s*'\s*/\s*NM\s*\)?", " ", t)
    t = re.sub(r"(?:Missed\s+apch\s+climb\s+gradient|MACG)\s*(?:MIN|mim|min)?\s*[\d.]+\s*%", " ", t, flags=re.I)
    out: dict[str, dict] = {}
    pairs = []
    for m in re.finditer(r"(?:\b([ABCD]{1,4})\s*:\s*)?" + _HT, t):
        pairs.append((m.group(1), int(m.group(2)), int(m.group(3))))
    # a height whose '(height)' wrapped onto the next line: paired only when exactly one of each is left over
    rest = re.sub(r"(?:\b[ABCD]{1,4}\s*:\s*)?" + _HT, " ", t)
    alts = list(re.finditer(r"(?:\b([ABCD]{1,4})\s*:\s*)?(\d{2,5})\s*'", rest))
    hts = list(re.finditer(r"\(\s*(\d{2,5})\s*'\s*\)", rest))
    alts = [a for a in alts if not any(h.start() <= a.start() < h.end() for h in hts)]
    if len(alts) == 1 and len(hts) == 1:
        pairs.append((alts[0].group(1), int(alts[0].group(2)), int(hts[0].group(1))))
    elif alts or hts:
        probs.append("height printed without its height above threshold (or the reverse)")
    for cats, alt, h in pairs:
        for c in (cats or "*"):
            if c in out:
                probs.append(f"two heights for CAT {c}")
            out[c] = {"alt": alt, "height": h}
    return out, kind, probs


_TYPES = [("LNAV/VNAV", "LNAV/VNAV"), ("LPV", "LPV"), ("LP", "LP"), ("LNAV", "LNAV"), ("GLS", "GLS"),
          ("LOC", "LOC"), ("LDA", "LDA"), ("ILS", "ILS"), ("RNP", "RNP"), ("RNAV", "RNAV"), ("VOR", "VOR"),
          ("NDB", "NDB"), ("TACAN", "TACAN"), ("SRA", "SRA"), ("PAR", "PAR"), ("GNSS", "RNAV")]


def approach_type_of(label: str, title: str) -> str:
    """Approach type of a minima column ('LOC (GS out)' -> LOC, 'RNP (LNAV)' -> LNAV), from the column label
    first, then the chart title."""
    up = label.upper()
    if "GS OUT" in up or "GP OUT" in up:
        return "LOC" if ("ILS" in up or "LOC" in up or "ILS" in title.upper()) else "LNAV"
    for src in (up, title.upper()):
        for key, typ in _TYPES:
            if re.search(r"(?<![A-Z/])" + re.escape(key) + r"(?![A-Z])", src):
                return typ
    return ""


def oma_category_of(approach_type: str, title: str) -> str:
    t = title.upper()
    if approach_type == "ILS":
        if re.search(r"CAT\s*III|CAT\s*3", t):
            return "CAT III"
        if re.search(r"CAT\s*II\b|CAT\s*2\b", t):
            return "CAT II"
    if approach_type in ("ILS", "GLS", "PAR"):
        return "CAT I"  # LPV and LNAV/VNAV are NPA in ISRAIR (operator 2026-12-04, Q20)
    if approach_type == "CIRCLING":
        return "CIRCLING"
    return "NPA"


_LIGHT = r"(?:HI|MI)?ALS|MALSR?|SSALR|SALS|ODALS|RAIL|TDZ|CL|HIRL|MIRL|REIL|RCLM|RL|RCLL"
_LIGHT_OUT = re.compile(r"\b((?:" + _LIGHT + r")(?:\s*(?:/|or|and|&|,)\s*(?:" + _LIGHT + r"))*)\s+out\b", re.I)


# ----------------------------------------------------------------------------------------------- page reading


def sm_units(icao: str) -> bool:
    """Visibility printed in statute miles and RVR in hundreds of feet (USA, Canada)."""
    return (icao or "")[:1] in ("K", "C", "P")



def _header(words, width) -> tuple[str, str, str, str]:
    """(icao, chart_ref, chart_date, title) from the page header."""
    top = [w for w in words if 15 < w[1] < 85]
    icao = next((m.group(1) for w in top if w[1] < 60 for m in [_ICAO_HDR.match(w[4])] if m), "")
    ref = next((m.group(1) for w in top for m in [_CHART_REF.match(w[4])] if m), "")
    line = " ".join(w[4] for w in sorted(top, key=lambda w: (round(w[1]), w[0])))
    d = _DATE.search(line)
    date = f"{int(d.group(1)):02d}{d.group(2)}{d.group(3)}" if d else ""
    e = _EFF.search(line)
    if e:
        date += f" (eff {e.group(1)} {e.group(2)})"
    # title: the header line(s) mentioning the runway, right half
    rows: dict[int, list] = {}
    for w in top:
        rows.setdefault(round(w[3]), []).append(w)
    title = ""
    for k in sorted(rows):
        ws = [w for w in sorted(rows[k], key=lambda w: w[0]) if w[0] > width * 0.3]
        txt = " ".join(w[4] for w in ws)
        if re.search(r"\bRwys?\b", txt, re.I) or re.search(r"\b(ILS|RNAV|RNP|VOR|NDB|LOC|GLS|LPV)\b", txt):
            txt = _strip_header_noise(txt)
            if re.search(r"\bRwys?\b", txt, re.I):
                title = txt
                break
            title = title or txt
    return icao, ref, date, title


def _strip_header_noise(txt: str) -> str:
    txt = _EFF.sub("", txt)
    txt = _DATE.sub("", txt)
    txt = re.sub(r"\b1[0-8]-\d{1,2}[A-Z0-9]{0,3}\b|JEPPESEN|\.EASA\.AIR\.OPS\.", "", txt)
    return " ".join(txt.split())


def read_page(page, page_no: int = 0, source: str = "") -> Optional[ChartRead]:
    """Minima of one approach chart page, or None if the page is not an approach chart with a minima box."""
    W, H = page.rect.width, page.rect.height
    words = page.get_text("words")
    icao, ref, date, title = _header(words, W)
    if not ref or not icao:
        return None
    # box titles are upper case ('STRAIGHT-IN LANDING'); notes say 'straight-in approach'
    heads = [w for w in words if w[4].startswith(("STRAIGHT-IN", "CIRCLE-TO-LAND")) and w[1] > H * 0.4]
    if not heads:
        return None
    read = ChartRead(icao, ref, date, title, page_no, source)
    # one minima box per header line ('STRAIGHT-IN LANDING' and 'CIRCLE-TO-LAND' side by side = one box); boxes
    # may be stacked (ILS box, LOC box, circling box)
    lines: list[list] = []
    for w in sorted(heads, key=lambda w: w[1]):
        if lines and abs(w[1] - lines[-1][0][1]) < 4:
            lines[-1].append(w)
        else:
            lines.append([w])
    top = min(w[1] for w in heads) - 14
    grid = _segments(page, (0, top, W, H))
    all_chars = [c for c in _chars(page) if c.y0 > top]
    for i, hl in enumerate(lines):
        bottom = lines[i + 1][0][1] - 2 if i + 1 < len(lines) else H
        _read_box(read, page, words, grid, all_chars, hl, bottom, W, H)
    if not read.approaches and not read.issues:
        read.issues.append("no minima read from the minima box - enter manually")
    _check_elevations(read)
    return read


def _check_elevations(read: ChartRead) -> None:
    """Cross-check of every straight-in height on the chart: DA - DH (and MDA - MDH) is the threshold / touchdown
    elevation, the same for all variants and categories. A value that disagrees is a misread - flagged, never
    used silently."""
    diffs = []
    for ap in read.approaches:
        if ap.approach_type == "CIRCLING":
            continue
        for cm in ap.minima:
            for alt, h in ((cm.da_ft, cm.dh_ft), (cm.mda_ft, cm.mdh_ft)):
                if alt is not None and h is not None:
                    diffs.append(alt - h)
    if not diffs:
        return
    # the elevation most values agree on; without a clear majority every height of the chart is in doubt
    support = {d: sum(1 for x in diffs if abs(x - d) <= 60) for d in set(diffs)}
    ref = max(support, key=lambda d: (support[d], -abs(d)))
    clear = support[ref] * 2 > len(diffs)
    for ap in read.approaches:
        if ap.approach_type == "CIRCLING":
            continue
        for cm in ap.minima:
            for alt, h in ((cm.da_ft, cm.dh_ft), (cm.mda_ft, cm.mdh_ft)):
                if alt is None or h is None:
                    continue
                if not clear and len(support) > 1:
                    ap.issues.append(f"CAT {cm.cat}: heights on this chart give different threshold elevations "
                                     f"({', '.join(str(d) for d in sorted(support))} ft) - check")
                elif abs(alt - h - ref) > 60 or h <= 0:
                    ap.issues.append(f"CAT {cm.cat}: {alt}'({h}') does not match the threshold elevation of the "
                                     f"other minima on this chart ({ref} ft) - check")


def _cat_rows(words, head_y, bottom, x_max):
    """Category rows of a box: the letters A-D in one column below the header (left of ``x_max``)."""
    cand = [w for w in words if w[4] in CATS and head_y < w[1] < bottom and w[2] <= x_max + 2]
    best = None
    for a in (w for w in cand if w[4] == "A"):
        col = {"A": a}
        for k in ("B", "C", "D"):
            nxt = [w for w in cand if w[4] == k and abs(w[0] - a[0]) < 3 and w[1] > col[CATS[CATS.index(k) - 1]][1]]
            if not nxt:
                break
            col[k] = min(nxt, key=lambda w: w[1])
        if len(col) == 4 and col["D"][1] - col["A"][1] < 120 and (best is None or a[1] < best["A"][1]):
            best = col
    return best


def _speed_rows(words, head_y, bottom, x_max):
    """Circling box without A-D letters: the four 'Max Kts' rows, top to bottom = categories A-D."""
    sp = sorted((w for w in words if re.fullmatch(r"\d{2,3}", w[4]) and 60 <= int(w[4]) <= 260
                 and head_y < w[1] < bottom and w[2] <= x_max + 2), key=lambda w: w[1])
    if not sp:
        return None
    x0 = min(w[0] for w in sp)
    col = [w for w in sp if abs(w[0] - x0) < 6]
    if len(col) != 4 or [int(w[4]) for w in col] != sorted(int(w[4]) for w in col):
        return None
    return dict(zip(CATS, col))


def _read_box(read, page, words, grid, all_chars, hl, bottom, W, H) -> None:
    si = [w for w in hl if w[4].upper().startswith("STRAIGHT-IN")]
    ctl = [w for w in hl if w[4].upper().startswith("CIRCLE-TO-LAND")]
    head_y = min(w[1] for w in hl)
    x_head = min(w[0] for w in hl)
    letters = _cat_rows(words, head_y, bottom, x_head)
    by_speed = False
    if letters is None and ctl and not si:
        letters, by_speed = _speed_rows(words, head_y, bottom, x_head), True
    what = "straight-in" if si else "circling"
    if letters is None:
        box_text = "".join(w[4] for w in words if head_y - 14 < w[1] < bottom and w[0] >= x_head - 60)
        if "COPTER" in box_text.upper() or re.search(r"C\s*O\s*P\s*T\s*E\s*R", " ".join(
                w[4] for w in sorted((w for w in words if head_y < w[1] < bottom and len(w[4]) == 1),
                                     key=lambda w: (round(w[0]), w[1])))):
            return  # helicopter minima - not for aeroplanes
        if re.search(r"\bCAT\s*(II|III|2|3)\b|\bII\s+ILS|\bSA\s+CAT", read.title):
            read.issues.append(f"{read.title}: CAT II/III / SA CAT I minima (RA/DH, no A-D table) - enter "
                               "manually if the operator is approved")
            return
        read.issues.append(f"{what} minima: aircraft category rows A-D not found - enter manually")
        return
    cat_mid = {k: (w[1] + w[3]) / 2 for k, w in letters.items()}
    cat_x1 = max(w[2] for w in letters.values())
    box_x0 = min(w[0] for w in letters.values()) - 4
    col0 = grid.right(cat_x1, cat_mid["A"])  # right edge of the category column
    a_top = grid.above(cat_x1 + 3, cat_mid["A"])
    d_bot = grid.below(cat_x1 + 3, cat_mid["D"])
    if col0 is None or a_top is None or d_bot is None:
        read.issues.append(f"{what} minima: box grid not readable - enter manually")
        return
    chars = [c for c in all_chars if head_y - 14 < c.cy < bottom and c.cx > box_x0 - 2]
    # the inverse 'Std/State' / 'TERPS' label is not part of any column header
    labels = [w for w in words if head_y - 14 <= w[1] <= a_top
              and re.search(r"Std/State|^\.?State\.?$|^\.?Std\.?$|Standard|TERPS|EASA|AIR\.?OPS", w[4])]
    chars = [c for c in chars if not any(w[0] - 0.5 <= c.cx <= w[2] + 0.5 and w[1] - 0.5 <= c.cy <= w[3] + 0.5
                                         and c.c in w[4] for w in labels)]
    x_circ = W
    if ctl and si:
        c0 = ctl[0]
        xs = [s.pos for s in grid.vs if s.pos < c0[0] and s.a <= c0[3] + 2 and s.b >= d_bot - 2]
        if xs:
            x_circ = max(xs)
    elif ctl:
        x_circ = box_x0 if by_speed else col0
    basis = _basis(words, head_y, a_top, box_x0, W, H)
    notes = _footnotes(words, d_bot, bottom, box_x0)
    if si:
        read.approaches += _straight_in(read, grid, chars, cat_mid, col0, a_top, d_bot, head_y, x_circ, basis,
                                        notes, box_x0)
    if ctl:
        ap = _circling(read, grid, chars, cat_mid, a_top, d_bot, x_circ, W, basis, notes)
        if ap:
            read.approaches.append(ap)


def _basis(words, head_y, a_top, box_x0, W, H) -> str:
    near = " ".join(w[4] for w in words if head_y - 12 <= w[1] <= a_top and box_x0 - 4 <= w[0] < box_x0 + W * 0.2)
    for key in ("Std/State", "State", "Standard", "TERPS", "EASA", "Std"):
        if key.upper() in near.upper():
            return key
    side = " ".join(w[4] for w in words if w[0] < 12 and w[1] > H * 0.6)
    return "PANS OPS" if "PANS" in side else ("TERPS" if "TERPS" in side else "")


def _footnotes(words, d_bot, bottom, box_x0) -> dict[str, str]:
    """Footnotes under the minima box: {'1': 'R750m when a Flight Director ...'}."""
    rows: list[list] = []
    for w in sorted((w for w in words if d_bot - 1 < w[1] < bottom - 2 and w[0] >= box_x0 - 6),
                    key=lambda w: (w[1] + w[3]) / 2):
        cy = (w[1] + w[3]) / 2
        if rows and abs(cy - sum((r[1] + r[3]) / 2 for r in rows[-1]) / len(rows[-1])) < 3.5:
            rows[-1].append(w)
        else:
            rows.append([w])
    out: dict[str, str] = {}
    cur = None  # a note wrapped onto the next line continues it
    for row in rows:
        ws = sorted(row, key=lambda w: w[0])
        if ws and ws[0][4].startswith("CHANGES"):
            cur = None
            continue
        for w in ws:
            if re.fullmatch(r"\d", w[4]):
                cur = w[4]
                out.setdefault(cur, "")
                continue
            if w[4] in ("CHANGES:", "|") or "JEPPESEN" in w[4]:
                cur = None
            if cur:
                out[cur] = (out[cur] + " " + w[4]).strip()
    return out


def _cells(grid, chars, x0, x1, y0, y1):
    """Characters inside [x0,x1]x[y0,y1] grouped by grid cell: {(l,t,r,b): [chars]}."""
    cells: dict[tuple, list] = {}
    for c in chars:
        if x0 < c.cx < x1 and y0 < c.cy < y1:
            l, t, r, b = grid.cell(c.cx, c.cy)
            key = (round(l if l is not None else x0, 1), round(t if t is not None else y0, 1),
                   round(r if r is not None else x1, 1), round(b if b is not None else y1, 1))
            cells.setdefault(key, []).append(c)
    return cells


def _cats_in(cat_mid, top, bot) -> list[str]:
    return [k for k in CATS if top - 0.5 < cat_mid[k] < bot + 0.5]


def _straight_in(read, grid, chars, cat_mid, col0, a_top, d_bot, head_y, x_circ, basis, notes, box_x0=None):
    sm_region = sm_units(read.icao)
    box_x0 = col0 - 30 if box_x0 is None else box_x0
    # data cells
    data = _cells(grid, chars, col0, x_circ, a_top, d_bot)
    # leaf columns = every vertical line of the box, in the header or the data rows (a 'TDZ or CL out' sub-column
    # may be separated in the header only: a value cell spanning both columns is valid for both)
    xs = sorted({round(s.pos, 1) for s in grid.vs if col0 + 0.5 < s.pos < x_circ - 0.5 and s.a < d_bot - 1
                 and s.b > head_y + 2} | {round(col0, 1), round(x_circ, 1)})
    leaves = [(a, b) for a, b in zip(xs, xs[1:]) if b - a > 4]
    # header cells (from the box edge: per-category heights 'A:' may be printed over the category column)
    box_top = grid.above(col0 + 2, head_y + 2)
    hdr = _cells(grid, chars, box_x0, x_circ, (box_top if box_top is not None else head_y - 3), a_top)
    hcells = [{"l": l, "t": t, "r": r, "b": b, "chars": cs} for (l, t, r, b), cs in hdr.items()]
    out: dict[tuple, ApproachProposal] = {}
    issues_page = []
    leaf_info = []
    for (a, b) in leaves:
        mid = (a + b) / 2
        # all header characters above this column, read together (a heading or a value may cross a cell border)
        cs = [c for h in hcells if h["l"] - 0.5 <= mid <= h["r"] + 0.5 for c in h["chars"]]
        htxt, hmarks = _text(cs)
        leaf_info.append((a, b, htxt, hmarks))
    parsed = [(a, b, htxt, hmarks, *_leaf_header(htxt, read.title)) for (a, b, htxt, hmarks) in leaf_info]
    # a 'HIALS out' header over a column with no 'lights on' sibling: the merged cell is valid with and without
    # the lights (Canadian layout) - the value is the main minimum
    plain = {(p[4], p[6]) for p in parsed if not p[5]}
    same_out = {}
    for i, p in enumerate(parsed):
        if p[5] and (p[4], p[6]) not in plain:
            same_out[(p[4], p[6])] = p[5]
            parsed[i] = (*p[:5], "", *p[6:])
    for (a, b, htxt, hmarks, label, light, cond, heights, hkind, hprobs) in parsed:
        typ = approach_type_of(label, read.title)
        key = (label, cond)
        ap = out.get(key)
        if ap is None:
            ap = ApproachProposal(read.icao, _runway(read.title, htxt), typ,
                                  (label or typ) + (f" [{cond}]" if cond else ""), read.chart_ref,
                                  read.chart_date, read.title, basis, read.page, read.source_file)
            ap.minima = [CatMinima(k) for k in CATS]
            if cond:
                ap.remarks.append(f"Column: {cond}")
            if key in same_out:
                ap.remarks.append(f"Same minima published with {same_out[key]}")
            for m in hmarks:
                if m in notes:
                    ap.remarks.append(f"Note {m}: {notes[m]}")
            ap.issues += hprobs
            out[key] = ap
        if heights:
            for cm in ap.minima:
                h = heights.get(cm.cat) or heights.get("*")
                if h and not light:
                    _set_height(cm, hkind, h, ap)
        # values of this leaf
        for (l, t, r, bt), cs in data.items():
            if not (l - 0.5 <= (a + b) / 2 <= r + 0.5):
                continue
            txt, mk = _text(cs)
            if not txt:
                continue
            cats = _cats_in(cat_mid, t, bt)
            if not cats:
                continue
            cell_light, cell_h, vis_txt = split_cell(txt)
            vals, probs = parse_vis_cell(vis_txt, _kind_hint(htxt), sm_region) if vis_txt else ({}, [])
            use_light = cell_light or light
            for cm in ap.minima:
                if cm.cat not in cats:
                    continue
                notes_txt = [f"note {m}: {notes[m]}" for m in mk if m in notes]
                if use_light:
                    shown = _vis_text(vals) or txt
                    cm.remarks.append(f"{use_light}: {shown}" + (f" ({'; '.join(notes_txt)})" if notes_txt else ""))
                    continue
                if vals.get("na"):
                    cm.remarks.append("not applicable / not authorised for this category")
                    cm.na = True
                    continue
                if cell_h:
                    if cell_h.get("height") is None:
                        ap.issues.append(f"CAT {cm.cat}: '{txt}' - height above threshold not printed")
                    else:
                        _set_height(cm, hkind or ("DA" if ap.approach_type in PRECISION_TYPES else "MDA"), cell_h,
                                    ap)
                if not vis_txt:
                    if not cell_h:
                        ap.issues.append(f"CAT {cm.cat}: '{txt}' not understood")
                    continue
                if probs:
                    ap.issues.append(f"CAT {cm.cat}: {'; '.join(probs)}")
                    continue
                if cm.has_vis:
                    ap.issues.append(f"CAT {cm.cat}: two values in the same column")
                    continue
                for f, v in vals.items():
                    setattr(cm, f, v)
                cm.remarks += notes_txt
    # a column with nothing in it (e.g. a blank spacer under the 'STRAIGHT-IN LANDING' title) is not an approach
    aps = [ap for ap in out.values() if ap.remarks or any(cm.has_height or cm.has_vis or cm.remarks or cm.na
                                                          for cm in ap.minima)]
    for ap in aps:
        _finish(ap)
    if not aps:
        issues_page.append("no straight-in minima read")
    read.issues += issues_page
    return aps


# LPV and LNAV/VNAV are NPA in ISRAIR (operator 2026-12-04, Q20): their DA(H) is kept as MDA(H) with a remark
PRECISION_TYPES = ("ILS", "GLS", "PAR")


def split_cell(txt: str) -> tuple[str, Optional[dict], str]:
    """A data cell -> (lighting-out label, height {alt, height} or None, visibility text).
    'ALS out R1200m' -> ('ALS out', None, 'R1200m'); "560'(527')-1" -> ('', {560, 527}, '1');
    "600'- V1900m" -> ('', {600, None}, 'V1900m')."""
    t = txt.strip()
    light = ""
    lm = _LIGHT_OUT.match(t)
    if lm:
        light, t = f"{lm.group(1)} out", t[lm.end():].strip()
    m = re.match(r"^(\d{2,5})\s*'\s*(?:\(\s*(\d{2,5})\s*'\s*\))?\s*-?\s*", t)
    if m and "'" in t[:m.end()]:
        h = {"alt": int(m.group(1)), "height": int(m.group(2)) if m.group(2) else None}
        return light, h, t[m.end():].strip()
    return light, None, t


def _kind_hint(htxt: str) -> str:
    u = htxt.upper()
    if "RVR" in u and "VIS" not in u:
        return "RVR"
    if "VIS" in u and "RVR" not in u:
        return "VIS"
    return ""


def _vis_text(vals: dict) -> str:
    parts = []
    if vals.get("rvr_value"):
        parts.append(f"RVR {vals['rvr_value']} {vals['rvr_unit']}")
    if vals.get("vis_value"):
        parts.append(f"VIS {vals['vis_value']} {vals['vis_unit']}")
    return " or ".join(parts)


def _runway(title: str, htxt: str) -> str:
    m = _RWY.search(title) or _RWY.search(htxt)
    if not m:
        return ""
    rw = m.group(1).upper().replace(" ", "")
    if re.fullmatch(r"\d{1,2}[LRC]?", rw):
        return rw.zfill(3) if rw[-1] in "LRC" else rw.zfill(2)
    return rw  # several runways - flagged by _finish


_STRIP_HDR = re.compile(r"STRAIGHT-IN\s+LANDING(\s+RWYS?\s*\d{1,2}[LRC]?)?|\bStd/State\b|\bStandard\b|\bState\b|"
                        r"\bTERPS\b|\bFULL\b|\bCDFA\b|\bRVR\b|\bVIS\b", re.I)


def _leaf_header(htxt: str, title: str):
    """(label, lighting-out tag, condition, heights, height kind, problems) of one minima column."""
    htxt = _norm_labels(htxt)
    heights, kind, probs = parse_heights(htxt)
    t = re.sub(r"(?:\b[ABCD]{1,4}\s*:\s*)?" + _HT, " ", htxt.replace("’", "'"))
    t = re.sub(r"\bDA/\s*MDA\s*\(H\)|\bMDA\s*\(H\)|\bDA\s*\(H\)|\bRA\s*\d+'?|\b[ABCD]{1,4}\s*:|(?<!\S)DA/(?!\S)",
               " ", t)
    light = ""
    lm = _LIGHT_OUT.search(t)
    if lm:
        light = f"{lm.group(1)} out"
        t = t[:lm.start()] + " " + t[lm.end():]
    t = _STRIP_HDR.sub(" ", t)
    cond = ""
    conds = []
    gm = re.search(r"(?:Missed\s+apch\s+climb\s+gradient|MACG)\s*(?:MIN|mim|min)?\s*([\d.]+\s*%)(?:\s*\(\s*\d+\s*'?\s*/\s*NM\s*\))?",
                   t, re.I)
    if gm:
        conds.append(f"missed approach climb gradient {gm.group(1).replace(' ', '')}")
        t = t[:gm.start()] + " " + t[gm.end():]
    cm = re.search(r"\b(With(?:out)?\s+\S+)", t, re.I)
    if cm:
        conds.append(" ".join(cm.group(1).split()))
        t = t[:cm.start()] + " " + t[cm.end():]
    cond = ", ".join(conds)
    label = " ".join(t.split()).strip(" -")
    if not label:
        typ = approach_type_of("", title)
        label = typ
    return label, light, cond, heights, kind, probs


def _set_height(cm: CatMinima, kind: str, h: dict, ap: ApproachProposal) -> None:
    precision = ap.approach_type in PRECISION_TYPES
    if kind in ("DA", "DA/MDA") and precision:
        cm.da_ft, cm.dh_ft = h["alt"], h["height"]
    elif kind in ("MDA", "DA/MDA", "DA"):
        # non-precision: the planning engine uses MDA/MDH; a DA(H) printed for a CDFA NPA is kept as MDA(H)
        cm.mda_ft, cm.mdh_ft = h["alt"], h["height"]
        if kind != "MDA":
            cm.remarks.append(f"published as {kind}(H) (CDFA)")
    else:
        ap.issues.append(f"CAT {cm.cat}: height printed without DA(H)/MDA(H) label")


def _finish(ap: ApproachProposal) -> None:
    if not ap.approach_type:
        ap.issues.append(f"approach type not recognised from '{ap.variant}'")
    if ap.approach_type != "CIRCLING":
        if not ap.runway:
            ap.issues.append("runway not found in the chart title")
        elif not re.fullmatch(r"\d{2}[LRC]?", ap.runway):
            ap.issues.append(f"several runways on one chart ({ap.runway}) - enter per runway")
    for cm in ap.minima:
        if cm.na:
            continue
        if not cm.has_height:
            ap.issues.append(f"CAT {cm.cat}: DA(H)/MDA(H) not read")
        if not cm.has_vis:
            ap.issues.append(f"CAT {cm.cat}: RVR/VIS not read")
    if ap.approach_type == "LNAV/VNAV":
        ap.remarks.append("LNAV/VNAV: OM-A category set to NPA by default - check (OM-A)")
    # issues per category -> collapse duplicates
    seen, uniq = set(), []
    for i in ap.issues:
        if i not in seen:
            seen.add(i)
            uniq.append(i)
    ap.issues = uniq


def _circling(read, grid, chars, cat_mid, a_top, d_bot, x_circ, W, basis, notes) -> Optional[ApproachProposal]:
    x_end = max((s.b for s in grid.hs if abs(s.pos - d_bot) < 1.5), default=W)
    region = [c for c in chars if x_circ < c.cx < x_end and a_top - 25 < c.cy < d_bot]
    if not region:
        return None
    # the 'Max Kts' column: speeds left of the first vertical line inside the circling area
    inner = sorted(s.pos for s in grid.vs if x_circ + 1 < s.pos < x_end - 1 and s.a < d_bot - 1 and s.b > a_top + 1)
    x_data = inner[0] if inner else x_circ
    data = _cells(grid, chars, x_data, x_end, a_top - 0.5, d_bot)
    ap = ApproachProposal(read.icao, "", "CIRCLING", "CIRCLING", read.chart_ref, read.chart_date, read.title,
                          basis, read.page, read.source_file)
    ap.minima = [CatMinima(k) for k in CATS]
    per_cat: dict[str, list[tuple[float, str, list]]] = {k: [] for k in CATS}
    for (l, t, r, b), cs in data.items():
        # cells may be split in sub-rows by lines that do not reach the left: use the cell's vertical extent
        txt, mk = _text(cs)
        if not txt:
            continue
        for k in _cats_in(cat_mid, t, b):
            per_cat[k].append((l, txt, mk))
    hdr_txt = " ".join(_text([c for c in chars if x_circ < c.cx < x_end and c.cy < a_top])[0].split())
    for cm in ap.minima:
        parts = sorted(per_cat[cm.cat])
        txt = " ".join(p[1] for p in parts)
        mks = sorted({m for p in parts for m in p[2]})
        # header words in the first row (no line under the 'MDA(H)' title): the value starts at the first height
        hm = re.search(r"\d{2,5}\s*'", txt)
        if hm and hm.start() > 0 and re.search(r"[A-Za-z]{2,}", txt[:hm.start()]):
            txt = txt[hm.start():]
        txt = re.sub(r"^(?:\d{2,3}\s+)(?=\d{3,5}\s*')", "", txt)  # a 'Max Kts' speed that leaked in
        if _NA.match(txt.strip()):
            cm.na = True
            cm.remarks.append("not applicable / not authorised for this category")
            continue
        _light, h, rest = split_cell(txt)
        if not h:
            ap.issues.append(f"CAT {cm.cat}: circling MDA(H) not read ('{txt}')")
            continue
        if h["height"] is None:
            ap.issues.append(f"CAT {cm.cat}: circling '{txt}' - height above aerodrome not printed")
            continue
        cm.mda_ft, cm.mdh_ft = h["alt"], h["height"]
        if not rest:
            ap.issues.append(f"CAT {cm.cat}: circling visibility not read")
            continue
        vals, probs = parse_vis_cell(rest, "VIS" if "VIS" in hdr_txt.upper() else "", sm_units(read.icao))
        if probs:
            ap.issues.append(f"CAT {cm.cat}: {'; '.join(probs)}")
            continue
        if vals.get("rvr_value") and not vals.get("vis_value"):
            ap.issues.append(f"CAT {cm.cat}: circling minimum printed as RVR - check")
        for f, v in vals.items():
            setattr(cm, f, v)
        cm.remarks += [f"note {k}: {notes[k]}" for k in mks if k in notes]
    if not any(cm.has_height for cm in ap.minima):
        return None
    _finish(ap)
    return ap


# --------------------------------------------------------------------------------------------------- documents


def read_pdf(path: str, airports: Optional[Iterable[str]] = None, progress=None) -> list[ChartRead]:
    """Read every approach chart of a trip kit PDF. ``airports``: only these ICAO codes (None = all)."""
    import pymupdf

    wanted = {a.upper() for a in airports} if airports else None
    out = []
    with pymupdf.open(path) as doc:
        n = doc.page_count
        for i in range(n):
            if progress and i % 25 == 0:
                progress(i, n)
            page = doc[i]
            try:
                r = read_page(page, i + 1, path)
            except Exception as e:  # a page that breaks the reader is reported, never guessed
                hdr = _header(page.get_text("words"), page.rect.width)
                r = ChartRead(hdr[0], hdr[1], hdr[2], hdr[3], i + 1, path, issues=[f"page not readable ({e})"])
                if not hdr[0] or not hdr[1]:
                    continue
            if r is None or (wanted and r.icao not in wanted):
                continue
            out.append(r)
    return out


__all__ = ["CatMinima", "ApproachProposal", "ChartRead", "read_page", "read_pdf", "parse_vis_cell",
           "parse_heights", "approach_type_of", "oma_category_of"]
