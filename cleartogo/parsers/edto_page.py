"""EDTO page of the flight package: 'CRITICAL FUEL SCENARIO' block (operator 2026-12-24). Pure.

Read: the applicable rule ('APPL RULE ETOPS 60/180' -> threshold 60 min, maximum diversion time 180 min), the
critical point line ('XXXXXX 60MIN N62 35.4/W037 31.5'), and one line per EDTO airport:

    ALTN  GCD   FL   WIND    TMP   RF/SRP    MINF    TME     WX WNDW
    XDMB  412   100  116/011 M14    32920    9449   1.12   0622-0847
    XDMB   412    100   099/013  -14      34410     9353    1:11            0620-0844   (same table in the OFP)

The airport and its weather window go to the flight; the other columns are shown as information only (nothing is
calculated from them). The block is found anywhere in the text, so a whole flight package can be given. A line that
looks like an airport line but cannot be read is reported - never guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

_START = re.compile(r"CRITICAL\s+FUEL\s+SCENARIO", re.I)
_RULE = re.compile(r"APPL\s+RULE\s+(?:ETOPS|EDTO)\s+(\d{2,3})\s*/\s*(\d{2,3})(?:\s+TAS\s+(\d{3})\s*/\s*(\d{3}))?",
                   re.I)
_POINT = re.compile(r"^\s*(?P<name>[A-Z0-9]{2,12})\s+(?P<min>\d{2,3})\s*MIN\s+"
                    r"(?P<lat>[NS]\s?\d{1,2}\s+\d{1,2}(?:\.\d+)?)\s*/\s*(?P<lon>[EW]\s?\d{1,3}\s+\d{1,2}(?:\.\d+)?)",
                    re.I)
_HEADER = re.compile(r"^\s*ALTN\s+GCD\b", re.I)
_ROW = re.compile(r"^\s*(?P<icao>[A-Z]{4})\s+(?P<gcd>\d{1,4})\s+(?P<fl>\d{2,3})\s+(?P<wind>\d{3}/\d{3})\s+"
                  r"(?P<tmp>[MP+-]?\d{1,2})\s+(?P<rf>\d{1,6})\s+(?P<minf>\d{1,6})\s+(?P<tme>\d{1,2}[.:]\d{2})\s+"
                  r"(?P<frm>\d{4})\s*-\s*(?P<to>\d{4})\s*$")
_RMK = re.compile(r"^\s*RMK\b\s*(.*)$", re.I)


@dataclass
class PageAirport:
    icao: str
    window_from: str            # HHMM UTC
    window_to: str
    gcd_nm: int
    fl: int
    wind: str
    temp: str
    rf_srp: int
    minf: int
    time: str                   # h.mm

    def info(self) -> str:
        return (f"{self.icao}: {self.gcd_nm} NM, FL{self.fl:03d}, wind {self.wind}, temp {self.temp}, RF/SRP "
                f"{self.rf_srp}, MINF {self.minf}, time {self.time}, WX window {self.window_from}-{self.window_to}")


@dataclass
class EdtoPage:
    threshold_min: Optional[int] = None
    max_diversion_min: Optional[int] = None
    tas: str = ""
    points: list[str] = field(default_factory=list)       # 'XXXXXX 60MIN N62 35.4/W037 31.5', as written
    airports: list[PageAirport] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return bool(self.airports) or self.max_diversion_min is not None


def _hhmm(s: str) -> bool:
    return int(s[:2]) <= 23 and int(s[2:]) <= 59


def parse_edto_page(text: str) -> EdtoPage:
    page = EdtoPage()
    lines = (text or "").replace("\r", "\n").split("\n")
    starts = [i for i, ln in enumerate(lines) if _START.search(ln)]
    if not starts:
        page.problems.append("no 'CRITICAL FUEL SCENARIO' block found")
        return page
    seen: dict[str, PageAirport] = {}
    for n, s in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        in_table = False
        for ln in lines[s:end]:
            if (m := _RULE.search(ln)):
                thr, mx = int(m.group(1)), int(m.group(2))
                if page.max_diversion_min is not None and (thr, mx) != (page.threshold_min, page.max_diversion_min):
                    page.problems.append(f"two different rules on the page: {page.threshold_min}/"
                                         f"{page.max_diversion_min} and {thr}/{mx} - the larger is shown; check")
                    mx = max(mx, page.max_diversion_min)
                page.threshold_min, page.max_diversion_min = thr, mx
                if m.group(3):
                    page.tas = f"{m.group(3)}/{m.group(4)}"
                continue
            if (m := _POINT.match(ln)) and not _HEADER.match(ln):
                pt = " ".join(ln.split())
                if pt not in page.points:
                    page.points.append(pt)
                continue
            if _HEADER.match(ln):
                in_table = True
                continue
            if (m := _RMK.match(ln)):
                if m.group(1).strip() and m.group(1).strip() not in page.remarks:
                    page.remarks.append(m.group(1).strip())
                in_table = False
                continue
            if not in_table or not ln.strip():
                continue
            m = _ROW.match(ln)
            if not m:
                if re.match(r"^\s*[A-Z]{4}\s+\d", ln):
                    page.problems.append(f"airport line not read: {ln.strip()}")
                continue
            if not (_hhmm(m["frm"]) and _hhmm(m["to"])):
                page.problems.append(f"weather window not a valid time: {ln.strip()}")
                continue
            a = PageAirport(m["icao"], m["frm"], m["to"], int(m["gcd"]), int(m["fl"]), m["wind"], m["tmp"],
                            int(m["rf"]), int(m["minf"]), m["tme"])
            prev = seen.get(a.icao)
            if prev is None:
                seen[a.icao] = a
                page.airports.append(a)
            elif (prev.window_from, prev.window_to) != (a.window_from, a.window_to):
                # the same airport in two scenarios with different windows: shown, never merged silently
                page.problems.append(f"{a.icao} appears twice with different windows ({prev.window_from}-"
                                     f"{prev.window_to} and {a.window_from}-{a.window_to}) - the first is used; "
                                     "check")
    if not page.airports:
        page.problems.append("no EDTO airport line read in the 'CRITICAL FUEL SCENARIO' block")
    return page
