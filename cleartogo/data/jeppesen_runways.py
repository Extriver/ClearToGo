"""Read runway data from the Jeppesen Trip Kit airport charts (10-9 pages, operator 2026-12-08).

The bundled OurAirports runway list is volunteer data and can be out of date (EINN renumbered 06/24 -> 05/23 and still
06/24 there). The trip kit airport chart is current every AIRAC. This module only READS the PDF (licensed to the
operator, local only, never copied or sent anywhere) and returns proposals; the dispatcher reviews them and the ticked
ones are saved as entered runways marked NOT VERIFIED (``runway_import``).

What is read, per runway direction:
* the 'ADDITIONAL RUNWAY INFORMATION' table: designator, lighting text, LDA ('Landing beyond Threshold'), take-off
  ('NA', a length, or a footnote with the take-off run from the runway head = TORA), width;
* the airport diagram: magnetic bearing next to each runway number, the magnetic variation of the chart, and the runway
  length printed along the runway.

Safety (SYS-001): nothing is guessed. True heading = magnetic bearing + variation (E +, W -) and is given only when the
bearing matches the runway number and the two ends of the runway are 180 deg apart. An empty table cell stays empty
(never filled from the runway length). Anything that does not fit is reported as an issue for manual entry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .jeppesen_tripkit import _DATE, _ICAO_HDR, _chars, _segments


def _is_marker(ch) -> bool:
    """Footnote markers (white digit in a black circle / square) and other symbols: Jeppesen symbol fonts FT-82 ..
    FT-86 (never part of the runway text)."""
    return any(f"FT-8{i}" in ch.font for i in range(2, 7))

AIRPORT_REF = re.compile(r"^10-9[A-Z]?\d?$")  # airport chart numbers: 10-9, 10-9A, 10-9A1
DESIGNATOR = re.compile(r"^(0?[1-9]|[12]\d|3[0-6])([LRC]?)$")
BEARING = re.compile(r"^(\d{3}(?:\.\d)?)[\^°]$")
MAG_VAR = re.compile(r"^(\d{1,2}(?:\.\d)?)[\^°]([EW])$")
METRES = re.compile(r"^\(?(\d{1,2},\d{3}|\d{2,5})m\)?[.,;]?$")
LENGTH_LABEL = re.compile(r"^(\d{1,2},\d{3}|\d{3,4})'\s*(\d{3,4})m$")
FEET_LABEL = re.compile(r"^(\d{1,2},\d{3}|\d{4})'$")
METRE_LABEL = re.compile(r"^(\d{3,4})m$")
# lighting / runway equipment terms of the table (whole words: 'CL' is not 'clearing')
LIGHT_WORD = re.compile(r"^\(?(HIRL|MIRL|LIRL|RL|CL|RCLL|RCLM|TDZ|ALSF|ALS|MALSR?|HIALS|SALS|PALS|REIL|PAPI|APAPI|VASIS?"
                        r"|HAPI|RVR|REDL|RENL|ODALS|SFL|LIH|CALVERT)(?![A-Za-z])")


@dataclass
class RunwayProposal:
    designator: str
    mag_bearing: Optional[float] = None
    true_heading: Optional[float] = None
    length_m: Optional[int] = None
    width_m: Optional[int] = None
    lda_m: Optional[int] = None
    tora_m: Optional[int] = None
    lighting: str = ""
    notes: list[str] = field(default_factory=list)  # information (e.g. 'take-off: NA on the chart')
    issues: list[str] = field(default_factory=list)  # something not read - enter manually

    @property
    def number(self) -> int:
        m = DESIGNATOR.match(self.designator)
        return int(m.group(1)) if m else 0


@dataclass
class AirportRunways:
    icao: str
    chart_ref: str = ""
    chart_date: str = ""
    pages: list[int] = field(default_factory=list)
    source_file: str = ""
    mag_var: Optional[float] = None  # E positive, W negative
    mag_var_text: str = ""
    runways: list[RunwayProposal] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


@dataclass
class _W:
    x0: float
    y0: float
    x1: float
    y1: float
    t: str
    marker: bool = False

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


def norm_designator(d: str) -> str:
    m = DESIGNATOR.match(d.strip().upper())
    return f"{int(m.group(1)):02d}{m.group(2)}" if m else d.strip().upper()


def _angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def _metres(text: str) -> Optional[int]:
    m = METRES.match(text.strip())
    return int(m.group(1).replace(",", "")) if m else None


def _in_brackets(text: str) -> Optional[int]:
    """Metres of a footnote value: '(3200m)' or "10,499'(3200m)"."""
    m = re.search(r"\((\d{1,2},\d{3}|\d{3,5})m\)", text)
    return int(m.group(1).replace(",", "")) if m else _metres(text)


def _words(page) -> list[_W]:
    """Words of the page from its characters, Jeppesen footnote markers kept apart (horizontal text only)."""
    lines: dict[float, list] = {}
    for c in _chars(page):
        if not c.c.strip():
            lines.setdefault(round(c.lbase, 1), []).append(None)
            continue
        lines.setdefault(round(c.lbase, 1), []).append(c)
    out: list[_W] = []
    for _, cs in sorted(lines.items()):
        cs = sorted((c for c in cs if c is not None), key=lambda c: c.x0)
        cur: list = []
        for c in cs:
            if cur and (c.x0 - cur[-1].x1 > 0.25 * c.size or _is_marker(c) != _is_marker(cur[-1])
                        or (_is_marker(c) and cur)):
                out.append(_mk(cur))
                cur = []
            cur.append(c)
        if cur:
            out.append(_mk(cur))
    return out


def _mk(cs) -> _W:
    return _W(min(c.x0 for c in cs), min(c.vy0 for c in cs), max(c.x1 for c in cs), max(c.base for c in cs),
              "".join(c.c for c in cs), _is_marker(cs[0]))


def _header(page) -> tuple[str, str, str]:
    words = page.get_text("words")
    top = [w for w in words if w[1] < 95]
    icao = next((m.group(1) for w in top for m in [_ICAO_HDR.match(w[4])] if m), "")
    ref = next((w[4] for w in top if AIRPORT_REF.match(w[4])), "")  # not '52-43' etc. (map grid labels)
    line = " ".join(w[4] for w in sorted(top, key=lambda w: (round(w[1]), w[0])))
    d = _DATE.search(line)
    return icao, ref, (f"{int(d.group(1)):02d}{d.group(2)}{d.group(3)}" if d else "")


# --------------------------------------------------------------------------------------------- runway table


def _find(words: list[_W], text: str, below: float = -1) -> Optional[_W]:
    return next((w for w in sorted(words, key=lambda w: (w.y0, w.x0)) if w.t == text and w.y0 > below), None)


def read_table(page) -> tuple[list[RunwayProposal], list[str], float]:
    """Rows of the 'ADDITIONAL RUNWAY INFORMATION' table of a page: (runways, issues, top of the table or -1).
    A wide page can carry the table in two blocks side by side (each with its own RWY ... WIDTH heading): every block
    is read on its own, so rows at the same height never mix."""
    words = _words(page)
    head = next((w for w in words if w.t == "ADDITIONAL" and any(
        v.t == "RUNWAY" and abs(v.y0 - w.y0) < 2 and 0 < v.x0 - w.x1 < 12 for v in words)), None)
    if head is None:
        return [], [], -1
    blocks = []
    for r in sorted((w for w in words if w.t == "RWY" and w.y0 > head.y0 - 2), key=lambda w: (w.y0, w.x0)):
        wid = [v for v in words if v.t == "WIDTH" and abs(v.cy - r.cy) < 3 and v.x0 > r.x1]
        if wid:
            blocks.append((r, min(wid, key=lambda v: v.x0)))
    if not blocks:
        return [], ["runway table heading not recognised - enter the runways manually"], head.y0
    grid = _segments(page, (0, head.y0, page.rect.width, page.rect.height))
    out: list[RunwayProposal] = []
    issues: list[str] = []
    for rwy_h, width_h in blocks:
        # the block reaches from the end of any block to its left to its own WIDTH column
        x0 = max([wd.x1 + 1 for r, wd in blocks if wd.x1 < rwy_h.x0] + [0])
        x1 = width_h.x1 + 6
        bw = [w for w in words if x0 <= w.cx <= x1]
        rows, bi = _read_block(bw, grid, rwy_h, width_h)
        issues += bi
        seen = {r.designator for r in out}
        out += [r for r in rows if r.designator not in seen]
    if not out and not issues:
        issues.append("no runway rows read from the runway table - enter the runways manually")
    return out, issues, head.y0


def _read_block(words: list[_W], grid, rwy_h: _W, width_h: _W) -> tuple[list[RunwayProposal], list[str]]:
    zone = [w for w in words if abs(w.cy - rwy_h.cy) < 25 and w.y0 < rwy_h.y1 + 2]
    thr_h = _find(zone, "Threshold")
    slope_h = _find(zone, "Slope")
    to_h = _find(zone, "TAKE-OFF")
    if thr_h is None:
        return [], ["runway table heading not recognised - enter the runways manually"]
    top = max(w.y1 for w in (rwy_h, thr_h, width_h)) + 1
    v_lines = sorted(s.pos for s in grid.vs if s.b > top)
    rwy_right = next((x for x in v_lines if x > rwy_h.x1 + 2), rwy_h.x1 + 25)

    def col_bounds(h: _W, y: float) -> tuple[float, float]:
        left = grid.left(h.cx, y) or h.x0 - 10
        right = grid.right(h.cx, y) or h.x1 + 10
        return left, right

    # runway designators: in the RWY column, on a line that carries table text (lighting / RVR / values)
    cands = [w for w in words if not w.marker and w.y0 > top and rwy_h.x0 - 15 <= w.x0 and w.x1 <= rwy_right + 1
             and DESIGNATOR.match(w.t)]
    rows: list[tuple[_W, float, float]] = []
    for d in sorted(cands, key=lambda w: w.y0):
        same = [w for w in words if abs(w.cy - d.cy) < 2.5 and w.x0 > rwy_right and not w.marker]
        if not any(LIGHT_WORD.match(w.t) or _metres(w.t) or w.t == "NA" for w in same):
            continue
        x_in = rwy_right + 4
        y0 = grid.above(x_in, d.cy) or d.y0 - 2
        y1 = grid.below(x_in, d.cy) or d.y1 + 2
        rows.append((d, y0, y1))
    if not rows:
        return [], []
    out: list[RunwayProposal] = []
    takeoff_refs: dict[str, str] = {}
    thr_left = min(col_bounds(thr_h, rows[0][0].cy)[0], thr_h.x0)
    for d, y0, y1 in rows:
        rp = RunwayProposal(norm_designator(d.t))
        inside = [w for w in words if y0 < w.cy < y1]
        light = [w for w in inside if rwy_right < w.x0 and w.x1 < thr_left + 1 and not w.marker]
        rp.lighting = " ".join(w.t for w in sorted(light, key=lambda w: (round(w.cy), w.x0))).replace("^", "°")[:200]
        a, b = col_bounds(thr_h, d.cy)
        vals = [w for w in inside if a < w.cx < b and not w.marker]
        lda = [m for m in (_metres(w.t) for w in vals) if m]
        if len(lda) == 1:
            rp.lda_m = lda[0]
        elif lda:
            rp.issues.append("LDA: more than one value in the cell - enter manually")
        if to_h is not None:
            a, b = col_bounds(to_h, d.cy)
            cell = [w for w in words if a < w.cx < b and grid.above(w.cx, w.cy) == grid.above(to_h.cx, d.cy)
                    and grid.below(w.cx, w.cy) == grid.below(to_h.cx, d.cy)]
            if any(w.t == "NA" for w in cell):
                rp.notes.append("take-off: NA on the chart (take-off not available)")
            elif [m for m in (_metres(w.t) for w in cell) if m]:
                tv = [m for m in (_metres(w.t) for w in cell) if m]
                rp.tora_m = tv[0] if len(tv) == 1 else None
                if len(tv) > 1:
                    rp.issues.append("take-off: more than one value - enter TORA manually")
            elif any(w.marker for w in cell):
                takeoff_refs[rp.designator] = "footnote"
        a, b = col_bounds(width_h, d.cy)
        wy0, wy1 = grid.above(width_h.cx, d.cy) or y0, grid.below(width_h.cx, d.cy) or y1
        wv = [m for m in (_metres(w.t) for w in words if a < w.cx < b and wy0 < w.cy < wy1) if m]
        if len(wv) == 1 and 10 <= wv[0] <= 120:
            rp.width_m = wv[0]
        else:
            rp.issues.append("width not read - enter manually")
        out.append(rp)
    _take_off_runs(words, top, out, takeoff_refs)
    return out, []


def _take_off_runs(words: list[_W], top: float, runways: list[RunwayProposal], refs: dict[str, str]) -> None:
    """'TAKE-OFF RUN AVAILABLE / RWY 05: From rwy head 10,499' (3200m)' footnotes -> TORA of the runway."""
    by_des = {r.designator: r for r in runways}
    labels = []
    for i, w in enumerate(words):
        if w.t.upper() == "RWY" and w.y0 > top:
            nxt = next((v for v in words if abs(v.cy - w.cy) < 2 and 0 < v.x0 - w.x1 < 8), None)
            if nxt and nxt.t.endswith(":") and DESIGNATOR.match(nxt.t[:-1]):
                labels.append((norm_designator(nxt.t[:-1]), w))
    for des, lab in labels:
        r = by_des.get(des)
        if r is None:
            continue
        heads = [w for w in words if w.t == "head" and -2 < w.cy - lab.cy < 30 and -5 < w.x0 - lab.x0 < 90]
        if not heads:
            continue
        h = min(heads, key=lambda w: w.cy)
        right_limit = min([x.x0 for _, x in labels if x.x0 > lab.x0 + 20] + [10_000])
        vals = [w for w in words if abs(w.cy - h.cy) < 2 and h.x1 < w.x0 < right_limit and _in_brackets(w.t)]
        if vals:
            v = _in_brackets(min(vals, key=lambda w: w.x0).t)
            if r.tora_m is None and refs.get(des) == "footnote":
                r.tora_m = v
                r.notes.append("TORA = take-off run available from the runway head (chart footnote)")
    for des, kind in refs.items():
        r = by_des.get(des)
        if r is not None and r.tora_m is None:
            r.issues.append("take-off run not read from the footnote - enter TORA manually")


# ------------------------------------------------------------------------------------------------ diagram


def read_diagram(page, bottom: float = -1) -> tuple[Optional[float], str, dict[str, tuple[float, float, float]],
                                                    list[tuple[float, float, int]]]:
    """(magnetic variation, its text, {designator: (bearing, x, y)}, [(x, y, length m)]) from the airport diagram
    (above ``bottom`` when the runway table is on the same page)."""
    words = page.get_text("words")
    H = page.rect.height
    lim = bottom if bottom > 0 else H
    area = [w for w in words if 60 < w[1] < lim]
    var, var_text = None, ""
    for w in words:
        m = MAG_VAR.match(w[4])
        if m and w[1] < lim:
            var = float(m.group(1)) * (1 if m.group(2) == "E" else -1)
            var_text = w[4].replace("^", "°")
            break
    centre = lambda w: ((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)  # noqa: E731
    desigs = [(norm_designator(w[4]), *centre(w)) for w in area if DESIGNATOR.match(w[4])]
    labels: dict[str, tuple[float, float, float]] = {}
    for w in area:
        m = BEARING.match(w[4])
        if not m:
            continue
        b = float(m.group(1))
        bx, by = centre(w)
        near = [(abs(bx - x) + abs(by - y), d, x, y) for d, x, y in desigs
                if _angle_diff(b, int(re.match(r"\d+", d).group()) * 10) <= 15 and abs(bx - x) + abs(by - y) < 45]
        if near:
            _, d, x, y = min(near)
            if d not in labels:
                labels[d] = (b, x, y)
            elif labels[d][0] != b:
                labels[d] = (float("nan"), x, y)  # two different bearings for one runway: not used
    # runway length labels: read per text line with the line's direction (a label runs along its runway)
    import math
    lines = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            txt = " ".join("".join(s["text"] for s in ln["spans"]).split())
            x0, y0, x1, y1 = ln["bbox"]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if 60 < cy < lim and txt:
                lines.append((cx, cy, math.degrees(math.atan2(ln["dir"][1], ln["dir"][0])) % 180, txt))
    lengths = []
    used = set()
    for i, (cx, cy, ang, txt) in enumerate(lines):
        for m in re.finditer(r"(?<![\d,])(\d{1,2},\d{3}|\d{3,4})'\s*(\d{3,4})m\b", txt):
            lengths.append((cx, cy, int(m.group(2)), ang))
        if FEET_LABEL.match(txt):  # feet and metres as two lines, or feet only (USA)
            near = sorted((abs(cx - x) + abs(cy - y), j) for j, (x, y, a, tx) in enumerate(lines)
                          if j not in used and METRE_LABEL.match(tx) and abs((a - ang + 90) % 180 - 90) < 5)
            if near and near[0][0] < 14:
                used.add(near[0][1])
                lengths.append((cx, cy, int(lines[near[0][1]][3][:-1]), ang))
            else:
                ft = int(txt[:-1].replace(",", ""))
                if ft >= 3000:
                    lengths.append((cx, cy, round(ft * 0.3048), ang))
    return var, var_text, labels, lengths


def _seg_dist(px, py, ax, ay, bx, by) -> tuple[float, float]:
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy or 1e-9
    t = ((px - ax) * dx + (py - ay) * dy) / L2
    cx, cy = ax + t * dx, ay + t * dy
    return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5, t


# --------------------------------------------------------------------------------------------------- airport


def reciprocal(d: str) -> str:
    m = DESIGNATOR.match(d)
    if not m:
        return ""
    n = (int(m.group(1)) + 18 - 1) % 36 + 1
    side = {"L": "R", "R": "L", "C": "C", "": ""}[m.group(2)]
    return f"{n:02d}{side}"


def combine(icao: str, table: list[RunwayProposal], var: Optional[float], var_text: str,
            labels: dict[str, tuple[float, float, float]], lengths: list[tuple]) -> list[str]:
    """Fill headings and lengths of the table runways from the diagram, with every cross-check. Returns issues."""
    issues: list[str] = []
    by = {r.designator: r for r in table}
    if var is None:
        issues.append("magnetic variation not found on the airport chart - true headings not given")
    for r in table:
        lab = labels.get(r.designator)
        if lab is None or lab[0] != lab[0]:
            r.issues.append("magnetic bearing not read from the diagram - enter the true heading manually")
            continue
        b = lab[0]
        if _angle_diff(b, r.number * 10) > 10:
            r.issues.append(f"bearing {b:g}° does not match runway {r.designator} - heading not given")
            continue
        r.mag_bearing = b
    for r in table:
        other = by.get(reciprocal(r.designator))
        if r.mag_bearing is not None and other is not None and other.mag_bearing is not None \
                and abs(_angle_diff(r.mag_bearing, other.mag_bearing) - 180) > 3:
            r.issues.append(f"bearings {r.mag_bearing:g}° / {other.mag_bearing:g}° are not opposite - heading not given")
            r.mag_bearing = None
    for r in table:
        if r.mag_bearing is not None and var is not None:
            r.true_heading = round((r.mag_bearing + var) % 360, 1)
            r.notes.append(f"true heading = magnetic {r.mag_bearing:g}° {var_text} variation")
    # length: the label along the runway between its two numbers, if no other runway is about as close
    done = set()
    for r in table:
        o = reciprocal(r.designator)
        if r.designator in done or r.designator not in labels or o not in labels:
            continue
        done |= {r.designator, o}
        (_, ax, ay), (_, bx, by_) = labels[r.designator], labels[o]
        import math
        seg_ang = math.degrees(math.atan2(by_ - ay, bx - ax)) % 180
        found = set()
        for lx, ly, m, ang in lengths:
            dist, tt = _seg_dist(lx, ly, ax, ay, bx, by_)
            if not 0.05 < tt < 0.95 or dist > 25 or abs((ang - seg_ang + 90) % 180 - 90) > 12:
                continue  # not alongside this runway, or not written along it
            others = [_seg_dist(lx, ly, *labels[d][1:], *labels[reciprocal(d)][1:])[0]
                      for d in labels if d not in (r.designator, o) and reciprocal(d) in labels]
            if any(od < dist * 1.6 for od in others):
                continue  # another runway is about as close: ambiguous
            found.add(m)
        pair = [by[d] for d in (r.designator, o) if d in by]
        least = max([x for p in pair for x in (p.tora_m, p.lda_m) if x] + [0])
        value = next(iter(found)) if len(found) == 1 and next(iter(found)) >= least else None
        for p in pair:
            if value:
                p.length_m = value
            elif len(found) > 1:
                p.issues.append("several length labels along the runway - enter the length manually")
            else:
                p.issues.append("runway length not read from the diagram - enter manually")
    for r in table:
        if r.length_m and r.lda_m and r.lda_m > r.length_m:
            r.issues.append(f"LDA {r.lda_m} m is longer than the runway ({r.length_m} m) - LDA not given")
            r.lda_m = None
        if r.length_m and r.tora_m and r.tora_m > r.length_m:
            r.issues.append(f"TORA {r.tora_m} m is longer than the runway ({r.length_m} m) - TORA not given")
            r.tora_m = None
    return issues


def candidate_pages(doc) -> dict[str, list[tuple[int, str]]]:
    """Airport chart pages of each airport from the trip kit's table of contents: {icao: [(page 0-based, title)]}.
    Empty when the PDF has no table of contents."""
    out: dict[str, list[tuple[int, str]]] = {}
    ap = ""
    for lvl, title, pg in doc.get_toc():
        if lvl == 1:
            ap = title.strip().upper() if re.match(r"^[A-Z]{4}$", title.strip().upper()) else ""
            continue
        t = title.upper()
        if not ap or "BRIEFING" in t or "WORKS" in t or "CONSTRUCTION" in t:
            continue
        if "AIRPORT" in t or "APT INFO" in t or "RUNWAY INFO" in t:
            out.setdefault(ap, []).append((pg - 1, title))
    return out


def read_airport(doc, icao: str, pages: list[tuple[int, str]], source: str = "") -> AirportRunways:
    res = AirportRunways(icao, source_file=source)
    table: list[RunwayProposal] = []
    diagram = None
    for pno, title in pages:
        page = doc[pno]
        hicao, ref, date = _header(page)
        if hicao and hicao != icao:
            continue
        rows, issues, ttop = read_table(page)
        if rows or issues:
            res.issues += issues
            seen = {r.designator for r in table}
            table += [r for r in rows if r.designator not in seen]
            res.pages.append(pno + 1)
            res.chart_ref = res.chart_ref or ref
            res.chart_date = res.chart_date or date
        t = title.upper()
        if diagram is None and t.startswith("AIRPORT") and "RESTRICTION" not in t and "INFO (" not in t \
                and "INFO CONTD" not in t:
            diagram = (page, ttop, ref, date, pno)
    if diagram is None and res.pages:
        p = doc[res.pages[0] - 1]
        diagram = (p, read_table(p)[2], res.chart_ref, res.chart_date, res.pages[0] - 1)
    if not table:
        res.issues.append("no runway table found on the airport charts - enter the runways manually")
        return res
    if diagram is not None:
        page, ttop, ref, date, pno = diagram
        var, var_text, labels, lengths = read_diagram(page, ttop)
        res.mag_var, res.mag_var_text = var, var_text
        res.issues += combine(icao, table, var, var_text, labels, lengths)
        if pno + 1 not in res.pages:
            res.pages.insert(0, pno + 1)
        res.chart_ref = ref or res.chart_ref
        res.chart_date = date or res.chart_date
    else:
        res.issues.append("airport diagram not found - headings and lengths not given")
    res.runways = table
    return res


def read_pdf(path: str, airports: Optional[Iterable[str]] = None, progress=None) -> list[AirportRunways]:
    """Runway data of every airport (or only ``airports``) in a trip kit PDF."""
    import os

    import pymupdf
    wanted = {a.upper() for a in airports} if airports else None
    out = []
    with pymupdf.open(path) as doc:
        cand = candidate_pages(doc)
        if not cand:  # no table of contents: look at every page header (slow)
            for i in range(doc.page_count):
                icao, ref, _ = _header(doc[i])
                if icao and ref.startswith("10-9"):
                    cand.setdefault(icao, []).append((i, "AIRPORT" if ref == "10-9" else "AIRPORT INFO"))
        items = sorted(cand.items())
        for n, (icao, pages) in enumerate(items):
            if progress:
                progress(n, len(items))
            if wanted and icao not in wanted:
                continue
            try:
                out.append(read_airport(doc, icao, pages, os.path.basename(path)))
            except Exception as e:  # a page that breaks the reader is reported, never guessed
                out.append(AirportRunways(icao, source_file=os.path.basename(path),
                                          issues=[f"airport chart not readable ({e}) - enter the runways manually"]))
    return out


__all__ = ["RunwayProposal", "AirportRunways", "read_pdf", "read_airport", "read_table", "read_diagram", "combine",
           "candidate_pages", "norm_designator", "reciprocal"]
