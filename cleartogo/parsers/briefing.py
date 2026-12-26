"""Split a pasted briefing (METARs, TAFs and NOTAMs in any order) into per-airport texts.

Operator decision 2026-11-16: no live data feeds - the dispatcher pastes the weather and NOTAMs and the app
extracts what is relevant. This module only sorts the text; nothing is changed or invented:
* METAR / SPECI and TAF are assigned by their station identifier;
* NOTAMs are assigned by their A) location(s) (FAA domestic: by location);
* if several METARs / TAFs exist for one airport, the latest (observation / issue time) is used and the others
  are reported as not used;
* every report that cannot be assigned to a flight airport is listed - never silently dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .metar import parse_metar
from .notam import parse_notam
from .taf import parse_taf

_NOTAM_START = re.compile(r"^\(?[A-Z]\d{4}/\d{2}\s+NOTAM[NRC]\b|^!")
_TAF_START = re.compile(r"^TAF\b")
_METAR_KEYWORD = re.compile(r"^(METAR|SPECI)\b")
_METAR_BARE = re.compile(r"^(COR\s+)?[A-Z][A-Z0-9]{3}\s+\d{6}Z\b")
# bare TAF without the 'TAF' keyword: station, issue time, validity period ('KJFK 162030Z 1620/1724 ...')
_TAF_BARE = re.compile(r"^(AMD\s+|COR\s+)?[A-Z][A-Z0-9]{3}\s+\d{6}Z\s+\d{4}/\d{4}\b")


@dataclass
class BriefingResult:
    per_airport: dict[str, dict[str, str]] = field(default_factory=dict)  # icao -> {"metar","taf","notam"}
    notes: list[str] = field(default_factory=list)
    unassigned: list[str] = field(default_factory=list)


_HEADER = re.compile(r"^([A-Z]{4})\s*-\s*[A-Z0-9]{0,4}\s*-\s*\S")  # "CYYR -YYR - GOOSE BAY"
_RWY_LINE = re.compile(r"^\d{2}[LCR]?/\d{2}[LCR]?\s+\d{3,5}(\s+\d{2}[LCR]?/\d{2}[LCR]?\s+\d{3,5})*\s*$")
_SA_FT = re.compile(r"^(SA|SP|FT|FC)\s+(\d{6}Z\b.*)$")  # SA/SP = METAR/SPECI, FT/FC = TAF (long/short)


def normalize_briefing(text: str, default_station: Optional[str] = None) -> str:
    """Convert the company briefing layout into standard reports.

        CYYR -YYR - GOOSE BAY          header: sets the station for the following SA / FT reports
        08/26  11052 15/33  9584       runway / length (ft) line -> 'RUNWAYS CYYR 08/26 11052 15/33 9584'
        SA 161800Z 30010KT ...=        METAR  -> 'METAR CYYR 161800Z ...'
        FT 161740Z 1618/1724 ...=      TAF    -> 'TAF CYYR 161740Z 1618/1724 ...'

    Without a header, ``default_station`` (e.g. the airport whose box the text was pasted into) is used.
    """
    out: list[str] = []
    station = default_station.upper() if default_station else None
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        s = line.strip()
        h = _HEADER.match(s)
        if h:
            station = h.group(1)
            out.append("")  # a header always starts a new report group
            continue
        if _RWY_LINE.match(s):
            if station:
                out.append(f"RUNWAYS {station} {' '.join(s.split())}")
            continue
        m = _SA_FT.match(s)
        if m and station:
            kind = {"SA": "METAR", "SP": "SPECI", "FT": "TAF", "FC": "TAF"}[m.group(1)]
            out.append(f"{kind} {station} {m.group(2)}")
            continue
        out.append(line)
    return "\n".join(out)


_TAF_CHANGE = re.compile(r"^(FM\d{6}|BECMG\b|TEMPO\b|PROB\d{2}\b)")
_REPORT_HEAD = re.compile(r"\b(TAF|METAR|SPECI)\s+(?:(?:AMD|COR|RTD)\s+)*[A-Z][A-Z0-9]{3}\s+\d{6}Z")


def _blocks(text: str) -> list[tuple[str, str]]:
    """Split into (kind, raw) blocks: METAR, TAF, NOTAM or TEXT."""
    lines = normalize_briefing(text).replace("\r\n", "\n").split("\n")
    out: list[list] = []
    for line in lines:
        s = line.strip()
        if not s:
            if out and out[-1][0] in ("METAR", "TAF") and out[-1][2] is not True:  # blank line ends a report
                out[-1][2] = "blank"  # ... unless a TAF change group follows (FM / BECMG / TEMPO / PROB)
            continue
        kind = None
        if s.startswith("RUNWAYS "):
            out.append(["RUNWAYS", [s[8:]], True])
            continue
        if _NOTAM_START.match(s):
            kind = "NOTAM"
        elif s.startswith("SPECI "):
            kind = "METAR"
        elif _TAF_START.match(s):
            kind = "TAF"
        elif _METAR_KEYWORD.match(s):
            kind = "METAR"
        elif _TAF_BARE.match(s) and not (out and out[-1][0] == "NOTAM"):
            kind = "TAF"
            s = "TAF " + s  # keyword added so the TAF parser reads it; the report text is otherwise unchanged
        elif _METAR_BARE.match(s) and not (out and out[-1][0] == "NOTAM"):
            kind = "METAR"  # bare 'XXXX DDHHMMZ' inside a NOTAM text is treated as NOTAM text
        if kind:
            out.append([kind, [s], s.endswith("=")])
        elif out and out[-1][0] == "TAF" and out[-1][2] == "blank" and _TAF_CHANGE.match(s):
            # a TAF change group after a blank line still belongs to the TAF (audit 2026-11-20: was dropped)
            out[-1][1].append(s)
            out[-1][2] = s.endswith("=")
        elif out and not out[-1][2]:
            out[-1][1].append(s)
            if s.endswith("=") and out[-1][0] != "NOTAM":
                out[-1][2] = True
        else:
            out.append(["TEXT", [s], True])
    blocks: list[tuple[str, str]] = []
    for k, ls, _ in out:
        if k == "NOTAM":
            blocks.append((k, "\n".join(ls)))
            continue
        raw = " ".join(ls)
        # two reports run together ('TAF XAAA ... TAF XAAA ...'): split them, never merge (audit 2026-11-20)
        cuts = [m.start() for m in _REPORT_HEAD.finditer(raw) if m.start() > 0] if k in ("TAF", "METAR") else []
        for a, b in zip([0] + cuts, cuts + [len(raw)]):
            blocks.append((k, raw[a:b].strip()))
    return blocks


def _station(raw: str) -> str:
    toks = [t for t in raw.replace("=", " ").split() if t not in ("METAR", "SPECI", "TAF", "AMD", "COR", "RTD")]
    return toks[0].upper() if toks and re.match(r"^[A-Z][A-Z0-9]{3}$", toks[0].upper()) else ""


def split_briefing(text: str, airports: list[str], reference: Optional[datetime] = None,
                   windows: Optional[dict[str, tuple[datetime, datetime]]] = None) -> BriefingResult:
    """Per-airport METAR / TAF / NOTAM / runway text. Several TAFs of one airport: the newest is used - with
    ``windows`` (ICAO -> period the airport is assessed) the newest TAF that COVERS that period, so a newer TAF that
    starts after the period (e.g. downloaded after the departure time) never replaces the one valid for it
    (operator 2026-12-26). No TAF covers it -> the newest, as before (the checks then say it does not cover)."""
    reference = reference or datetime.now(timezone.utc)
    pb_notes = []
    blocks = None
    if is_pilot_briefing(text):  # company pilot briefing: aerodrome NOTAMs -> ICAO-style, assigned by section
        conv, n = convert_pilot_briefing(text)
        pb_notes.append(f"Pilot briefing: {n} aerodrome NOTAM(s) read (company / FIR / en-route items not used).")
        # a full briefing package also holds the weather pages (METAR / TAF / runway lines) before the pilot
        # briefing: they are kept. The rest of the package (flight plan, charts, FIR items) is not report text.
        start = _PB_START.search(text).start()
        blocks = ([b for b in _blocks(text[:start]) if b[0] in ("METAR", "TAF", "RUNWAYS")]
                  + [b for b in _blocks(conv) if b[0] == "NOTAM"])
    codes = [a.upper() for a in airports if a]
    res = BriefingResult(per_airport={c: {"metar": "", "taf": "", "notam": "", "runways": ""} for c in codes})
    metars: dict[str, list[tuple[Optional[datetime], str]]] = {}
    tafs: dict[str, list[tuple[Optional[datetime], str]]] = {}
    taf_cover: dict[str, bool] = {}  # raw TAF -> covers its airport's period (only with ``windows``)
    notams: dict[str, list[str]] = {}
    for kind, raw in (blocks if blocks is not None else _blocks(text)):
        if kind == "RUNWAYS":
            st, _, rwys = raw.partition(" ")
            if st in codes:
                res.per_airport[st]["runways"] = rwys
            continue
        if kind in ("METAR", "TAF"):
            st = _station(raw)
            if st not in codes:
                res.unassigned.append(f"{kind} {st or '(station not recognised)'}: {raw[:80]}")
                continue
            if kind == "METAR":
                metars.setdefault(st, []).append((parse_metar(raw, reference).observed_at, raw))
            else:
                t_ = parse_taf(raw, reference)
                tafs.setdefault(st, []).append((t_.issued_at, raw))
                if windows and st in windows:
                    taf_cover[raw] = t_.covers(*windows[st])
        elif kind == "NOTAM":
            n = parse_notam(raw)
            hits = [c for c in codes if n.applies_to(c)]
            if not hits:
                res.unassigned.append(f"NOTAM {n.notam_id or '(no id)'} {' '.join(n.locations) or '(no location)'}")
                continue
            for c in hits:
                notams.setdefault(c, []).append(raw)
        else:
            res.unassigned.append(f"Text not recognised: {raw[:80]}")

    def latest(items: list[tuple[Optional[datetime], str]], label: str, icao: str) -> str:
        if len(items) == 1:
            return items[0][1]
        known = [x for x in items if x[0] is not None]
        if not known:
            res.notes.append(f"{icao}: {len(items)} {label}s without readable time - the last one pasted is used.")
            return items[-1][1]
        # same time: a correction / amendment wins over the original (audit 2026-11-20)
        best = max(known, key=lambda x: (x[0], bool(re.search(r"\b(COR|AMD)\b", x[1]))))
        res.notes.append(f"{icao}: {len(items)} {label}s pasted - latest ({best[0]:%d %H:%MZ}) used, "
                         f"{len(items) - 1} older not used.")
        return best[1]

    res.notes[:0] = pb_notes
    for c in codes:
        if c in metars:
            res.per_airport[c]["metar"] = latest(metars[c], "METAR", c)
        if c in tafs:
            items = tafs[c]
            covering = [x for x in items if taf_cover.get(x[1])]
            if covering and len(covering) < len(items):
                # only some TAFs cover the airport's period: the newest of those (operator 2026-12-26)
                known = [x for x in covering if x[0] is not None] or covering
                best = max(known, key=lambda x: (x[0] or reference, bool(re.search(r"\b(COR|AMD)\b", x[1]))))
                res.notes.append(f"{c}: {len(items)} TAFs pasted - the newest one valid for the assessed period "
                                 f"is used ({len(items) - len(covering)} not covering the period not used).")
                res.per_airport[c]["taf"] = best[1]
            else:
                res.per_airport[c]["taf"] = latest(items, "TAF", c)
        if c in notams:
            res.per_airport[c]["notam"] = "\n\n".join(notams[c])
    return res


_RWY_PAIR = re.compile(r"(\d{2}[LCR]?)/(\d{2}[LCR]?)\s+(\d{3,5})")


def parse_runway_line(text: str) -> list[tuple[str, str, int]]:
    """'08/26 11052 15/33 9584' -> [('08', '26', 11052), ('15', '33', 9584)] (length in feet, as briefed)."""
    return [(a, b, int(n)) for a, b, n in _RWY_PAIR.findall(text or "")]


def extract_runways(text: str, default_station: Optional[str] = None) -> tuple[str, dict[str, str]]:
    """Normalise a pasted box and take the runway lines out of it: (report text, {icao: runway line})."""
    keep, rwys = [], {}
    for line in normalize_briefing(text, default_station).split("\n"):
        if line.startswith("RUNWAYS "):
            st, _, r = line[8:].partition(" ")
            rwys[st] = r
        else:
            keep.append(line)
    return "\n".join(keep).strip(), rwys


# --------------------------------------------------------------------------- company "Official Pilot Briefing"
# NOTAMs listed per aerodrome section:
#     AERODROME INFORMATION
#     LLBG / TLV                                  <- aerodrome section (the NOTAMs below belong to LLBG)
#          *LLADA0904/26 (16 NOV 26)              <- issuing office / FIR + NOTAM number + issue date
#     *16 NOV 2026 20:00-18 NOV 2026 09:00*        <- validity
#     D)16 2000-2359, 17 0001-0300 ...            <- schedule (optional)
#     E)RWY 12 CLSD FOR TKOF ONLY ...             <- text ('E)' optional)
#     ENROUTE INFORMATION                          <- end of the aerodrome part
# Company information, FIR and en-route items are not aerodrome NOTAMs and are not converted.

# [ \t\r\f\v]: blanks on the SAME line only. '\s*' also ran over line breaks, so a file with many empty lines took
# minutes to search (security test 2026-11-23).
_PB_START = re.compile(r"^[ \t\r\f\v]*AERODROME INFORMATION[ \t\r\f\v]*$", re.M)
_PB_END = re.compile(r"^\s*(ENROUTE INFORMATION|EN-ROUTE INFORMATION|FIR INFORMATION)\s*$")
_PB_AD = re.compile(r"^\s*([A-Z]{4}) / [A-Z0-9]{3,4}\s*$")
_PB_HDR = re.compile(r"^\s*\*?([A-Z]{4})([A-Z]\d{4}/\d{2})\s*\((\d{2} [A-Z]{3} \d{2})\)\s*$")
# the same header with a label in front (operator package 2026-12-24): 'A/D XXXX   XXXXA0720/26 (09 DEC 26)' is a
# NOTAM; 'SNOWTAM   XXXX 1286/26 (23 DEC 26)' a SNOWTAM; any other labelled item ('HANDLING AGENT  ABC 00079/08
# (16 JUL 24)') is company information - it ends the item before it and is not converted.
_PB_LABELLED = re.compile(r"^\s*(?P<label>\S.*?)\s{2,}\*?(?P<id>[A-Z0-9]{2,5}\s?[A-Z]?\d{4,5}/\d{2})\s*"
                          r"\((?P<date>\d{2} [A-Z]{3} \d{2})\)\s*$")
_PB_NOTAM_ID = re.compile(r"^([A-Z]{4})([A-Z]\d{4}/\d{2})$")
_PB_SNOWTAM_ID = re.compile(r"^([A-Z]{4})\s(\d{1,4})/\d{2}$")
_PB_VAL = re.compile(r"^\s*\*(\d{2} [A-Z]{3} \d{4} \d{2}:\d{2})\s*-\s*(\d{2} [A-Z]{3} \d{4} \d{2}:\d{2}|PERM)"
                     r"\s*(EST)?\s*\*\s*$")
# page header repeated on every page of the briefing - it is not NOTAM text and is removed:
#                                                              Page 15
#     Official Pilot Briefing                                Page 7/27
#                                                     Trans ID: 163436
#     ISR563 17JUN26 4XABY 32023N LLBG 0700 LGAV 0915   Creation Time: 17.06.2026 04:01UTC
_PB_PAGE = re.compile(r"^\s*Page \d+\s*$|^\s*Official Pilot Briefing\b.*$|^\s*Trans ID:\s*\d+\s*$|"
                      r"^\s*[A-Z0-9]{2,3}\d{1,4}[A-Z]?\s+\d{2}[A-Z]{3}\d{2}\s+[A-Z0-9]{4,7}\s+\S+\s+[A-Z]{4}\s+\d{4}\s+"
                      r"[A-Z]{4}\s+\d{4}(\s+Creation Time:.*)?\s*$", re.I)


def is_pilot_briefing(text: str) -> bool:
    return bool(_PB_START.search(text or "")) and any(_PB_HDR.match(l) for l in (text or "").splitlines())


def _pb_time(s: str) -> str:
    if s == "PERM":
        return "PERM"
    return datetime.strptime(s.title(), "%d %b %Y %H:%M").strftime("%y%m%d%H%M")


def convert_pilot_briefing(text: str) -> tuple[str, int]:
    """Aerodrome NOTAMs of a company pilot briefing -> ICAO-style NOTAM text (A) = the aerodrome section).
    Returns (converted text, number of NOTAMs). Text that is not in that layout is returned unchanged."""
    if not is_pilot_briefing(text):
        return text, 0
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = next(n for n, l in enumerate(lines) if _PB_START.match(l))
    out, ad, cur = [], None, None

    def flush():
        if cur and cur["ad"] and cur.get("snowtam"):
            # GRF lines + remarks as a SNOWTAM block: read by parsers.snowtam, never as a NOTAM
            body = [b.strip() for b in cur["body"] if b.strip()]
            out.append(f"(SNOWTAM {cur['snowtam']}\n{cur['ad']}\n" + "\n".join(body) + ")")
            return
        if cur and cur["ad"]:
            body = [b.rstrip() for b in cur["body"]]
            while body and not body[-1].strip():
                body.pop()
            while body and not body[0].strip():
                body.pop(0)
            e_at = next((k for k, b in enumerate(body) if b.lstrip().startswith("E)")), None)
            d_txt = ""
            if e_at is not None:
                d_txt = " ".join(b.strip() for b in body[:e_at]).strip()
                d_txt = d_txt[2:].strip() if d_txt.startswith("D)") else d_txt
                body = [body[e_at].lstrip()[2:]] + body[e_at + 1:]
            txt = "\n".join(b for b in body).strip()
            head = f"{cur['id']} NOTAMN\nA) {cur['ad']}"
            if cur.get("b"):
                head += f" B) {cur['b']} C) {cur['c']}{' EST' if cur.get('est') else ''}"
            out.append(head + (f"\nD) {d_txt}" if d_txt else "") + f"\nE) {txt or '(no text)'}")

    for line in lines[i + 1:]:
        if _PB_END.match(line):
            break
        if _PB_PAGE.match(line):
            continue
        m = _PB_AD.match(line)
        if m:
            flush()
            ad, cur = m.group(1), None
            continue
        h = _PB_HDR.match(line)
        if h:
            flush()
            cur = {"ad": ad, "id": h.group(2), "body": []}
            continue
        lab = _PB_LABELLED.match(line)
        if lab:
            flush()
            nid, sid = _PB_NOTAM_ID.match(lab["id"]), _PB_SNOWTAM_ID.match(lab["id"])
            if lab["label"].strip().upper() == "SNOWTAM" and sid:
                cur = {"ad": ad or sid.group(1), "snowtam": sid.group(2), "id": "", "body": []}
            elif nid:
                cur = {"ad": ad, "id": nid.group(2), "body": []}
            else:
                cur = None  # company information item: not a NOTAM
            continue
        if cur is None:
            continue
        v = _PB_VAL.match(line)
        if v and "b" not in cur:
            cur["b"], cur["c"], cur["est"] = _pb_time(v.group(1)), _pb_time(v.group(2)), bool(v.group(3))
            continue
        cur["body"].append(line)
    flush()
    return "\n\n".join(out), len(out)
