"""SNOWTAM (ICAO Global Reporting Format, Annex 15 / PANS-AIM Appendix 4, from 4 Nov 2021) - operator 2026-12-14.

Only the aeroplane performance calculation section is read: per runway the date/time of the assessment, the
runway condition code (RWYCC) of each third, the coverage, the depth and the condition description. Anything
else (situational awareness section) is kept as written. The words given for the codes are the ICAO runway
condition assessment matrix braking-action terms - not operator values. A line that cannot be read is reported,
never guessed. Pure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

RWYCC_TERM = {6: "dry", 5: "good", 4: "good to medium", 3: "medium", 2: "medium to poor", 1: "poor",
              0: "less than poor"}

_BLOCK = re.compile(r"(?:^[ \t]*SW[A-Z]{2}\d{4}[^\n]*\n)?[ \t]*\(?[ \t]*SNOWTAM\b.*?(?:\)[ \t]*(?=\n|$)|(?=\n[ \t]*\n)|\Z)",
                    re.S | re.M)
_TRIPLE = r"(?:\d{1,3}|NR)/(?:\d{1,3}|NR)/(?:\d{1,3}|NR)"
_LINE = re.compile(rf"^\s*(?P<dt>\d{{8}})\s+(?P<rwy>\d{{2}}[LCR]?)\s+(?P<cc>[0-6]/[0-6]/[0-6])"
                   rf"(?:\s+(?P<cov>{_TRIPLE}))?(?:\s+(?P<dep>{_TRIPLE}))?(?P<rest>.*)$")
_LETTERED = re.compile(r"\bB\)\s*(?P<dt>\d{8})\s+C\)\s*(?P<rwy>\d{2}[LCR]?)\s+D\)\s*(?P<cc>[0-6]/[0-6]/[0-6])"
                       r"(?:\s+E\)\s*(?P<cov>\S+))?(?:\s+F\)\s*(?P<dep>\S+))?(?:\s+G\)\s*(?P<cond>.*?))?"
                       r"(?:\s+H\)\s*(?P<wid>\d{2,3}))?(?=\s+B\)|\s*\)|\s*\n\s*\n|\s*$)", re.S)
_ICAO = re.compile(r"\b([A-Z]{4})\b")


@dataclass
class RunwayReport:
    runway: str                       # designator as reported (the lower one)
    assessed_at: Optional[datetime]
    codes: tuple[int, int, int]
    coverage: list[str] = field(default_factory=list)   # % per third or NR
    depth: list[str] = field(default_factory=list)      # mm per third or NR
    condition: list[str] = field(default_factory=list)  # description per third
    width_m: Optional[int] = None

    @property
    def lowest(self) -> int:
        return min(self.codes)

    @property
    def codes_text(self) -> str:
        return "/".join(str(c) for c in self.codes)


@dataclass
class Snowtam:
    raw: str
    location: str = ""
    number: str = ""
    runways: list[RunwayReport] = field(default_factory=list)
    remarks: str = ""                 # situational awareness section, as written
    problems: list[str] = field(default_factory=list)

    @property
    def assessed_at(self) -> Optional[datetime]:
        times = [r.assessed_at for r in self.runways if r.assessed_at]
        return max(times) if times else None


def _time(s: str, ref: Optional[datetime]) -> Optional[datetime]:
    """MMDDhhmm (UTC); the year is the one that puts the time nearest to the reference."""
    try:
        mo, d, h, mi = int(s[:2]), int(s[2:4]), int(s[4:6]), int(s[6:8])
        ref = ref or datetime.now(timezone.utc)
        cands = []
        for y in (ref.year - 1, ref.year, ref.year + 1):
            try:
                cands.append(datetime(y, mo, d, h, mi, tzinfo=timezone.utc))
            except ValueError:
                pass
        return min(cands, key=lambda t: abs((t - ref).total_seconds())) if cands else None
    except ValueError:
        return None


def find_snowtams(text: str) -> list[str]:
    return [m.group(0).strip() for m in _BLOCK.finditer(text or "")]


def strip_snowtams(text: str) -> tuple[str, list[str]]:
    """(text without the SNOWTAMs, the SNOWTAM blocks) - so a SNOWTAM is never read as a NOTAM."""
    blocks = find_snowtams(text)
    rest = _BLOCK.sub("", text or "") if blocks else (text or "")
    return rest, blocks


def _split3(s: Optional[str]) -> list[str]:
    return [x.strip() for x in s.split("/")] if s else []


def parse_snowtam(raw: str, reference: Optional[datetime] = None) -> Snowtam:
    t = Snowtam(raw=raw.strip())
    body = raw.upper()
    m = re.search(r"SNOWTAM\s+(\d{1,4})", body)
    if m:
        t.number = m.group(1)
    head = re.match(r"\s*SW[A-Z]{2}\d{4}\s+([A-Z]{4})", body)
    a_item = re.search(r"\bA\)\s*([A-Z]{4})", body)
    after = re.search(r"SNOWTAM\s+\d{1,4}\s+([A-Z]{4})\b", body)
    t.location = (a_item or after or head).group(1) if (a_item or after or head) else ""
    for g in _LETTERED.finditer(body):
        t.runways.append(RunwayReport(g["rwy"], _time(g["dt"], reference), tuple(int(x) for x in g["cc"].split("/")),
                                      _split3(g["cov"]), _split3(g["dep"]),
                                      _split3(" ".join((g["cond"] or "").split())),
                                      int(g["wid"]) if g["wid"] else None))
    if not t.runways:
        sa = []
        for line in body.splitlines():
            lm = _LINE.match(line)
            if not lm:
                if re.match(r"^\s*\d{8}\s+\d{2}", line):
                    t.problems.append(f"line not read: {line.strip()}")
                elif t.runways and line.strip() and not line.strip().startswith(("SNOWTAM", "(")):
                    sa.append(line.strip())
                continue
            rest = lm["rest"].strip().rstrip(")").strip()
            width = None
            wm = re.search(r"\s(\d{2,3})$", " " + rest)
            if wm and rest.count("/") >= 2:
                width, rest = int(wm.group(1)), rest[: -len(wm.group(1))].strip()
            cond = _split3(rest) if rest.count("/") == 2 else ([rest] if rest else [])
            t.runways.append(RunwayReport(lm["rwy"], _time(lm["dt"], reference),
                                          tuple(int(x) for x in lm["cc"].split("/")), _split3(lm["cov"]),
                                          _split3(lm["dep"]), cond, width))
        t.remarks = " ".join(sa).rstrip(")").strip()
    if not t.runways:
        t.problems.append("no runway condition line (date-time, runway, RWYCC x/x/x) recognised")
    return t


def parse_snowtams(text: str, reference: Optional[datetime] = None) -> list[Snowtam]:
    return [parse_snowtam(b, reference) for b in find_snowtams(text)]


def reciprocal(rwy: str) -> str:
    n = int(rwy[:2])
    m = n + 18 if n <= 18 else n - 18
    return f"{m:02d}" + {"L": "R", "R": "L", "C": "C"}.get(rwy[2:], "")


def parse_codes(text: str) -> Optional[tuple[int, int, int]]:
    """'5/5/4' or '4' (all thirds) -> (5, 5, 4); None when not valid."""
    t = (text or "").strip()
    if re.fullmatch(r"[0-6]", t):
        return (int(t),) * 3
    if re.fullmatch(r"[0-6]/[0-6]/[0-6]", t):
        return tuple(int(x) for x in t.split("/"))  # type: ignore[return-value]
    return None


def decode_lines(r: RunwayReport) -> list[tuple[str, str]]:
    """Plain-language rows for one runway (label, value)."""
    thirds = ("touchdown", "midpoint", "stop-end")
    rows = [("RWYCC", " · ".join(f"{p} {c} ({RWYCC_TERM[c]})" for p, c in zip(thirds, r.codes))),
            ("Lowest", f"RWYCC {r.lowest} - {RWYCC_TERM[r.lowest]}")]
    if r.coverage:
        rows.append(("Coverage", " / ".join("not reported" if x == "NR" else f"{int(x)} %" for x in r.coverage)))
    if r.depth:
        rows.append(("Depth", " / ".join("not reported" if x == "NR" else f"{int(x)} mm" for x in r.depth)))
    if r.condition:
        rows.append(("Condition", " / ".join(c.lower() for c in r.condition)))
    if r.width_m:
        rows.append(("Width", f"{r.width_m} m (width to which the RWYCC applies)"))
    if r.assessed_at:
        rows.append(("Assessed", f"{r.assessed_at:%d %b %H:%M} UTC"))
    return rows
