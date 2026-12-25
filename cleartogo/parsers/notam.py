"""NOTAM parser and deterministic classifier.

Supports:
* ICAO format (Q/A/B/C/D/E/F/G items), NOTAMN / NOTAMR / NOTAMC.
* Basic FAA domestic format ("!LOC NN/NNN LOC TEXT YYMMDDHHMM-YYMMDDHHMM").

Interpretation is rule-based (Q-code first, keyword fallback). Anything that
cannot be interpreted reliably is flagged ``requires_manual_review`` - it is
never silently ignored. The original text and identifier are always retained.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

from .common import ParseMessage


class NotamCategory(str, Enum):
    AERODROME_CLOSURE = "Aerodrome closure"
    AERODROME_HOURS = "Aerodrome operating hours"
    RUNWAY_CLOSURE = "Runway closure"
    RUNWAY_OTHER = "Runway restriction"
    TAXIWAY = "Taxiway / movement area"
    DECLARED_DISTANCES = "Declared distances"
    ILS_OUTAGE = "ILS / LOC / GP outage"
    NAVAID_OUTAGE = "Navaid outage (VOR/DME/NDB)"
    GNSS = "GNSS / RNP"
    LIGHTING = "Lighting / PAPI / VASI"
    APPROACH_AID = "Approach aid (marker beacon / RVR)"
    APPROACH_PROCEDURE = "Instrument approach procedure"
    MINIMA_CHANGE = "Operating minima change"
    OBSTACLE = "Obstacle / crane"
    AIRSPACE = "Airspace restriction"
    RFF = "Rescue & firefighting"
    FUEL = "Fuel availability"
    DEICING = "De-icing / anti-icing"
    COMMUNICATION = "Communication / ATS facility"
    OTHER = "Other (interpreted, no specific rule)"
    UNKNOWN = "Not interpreted"


class Activity(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "NOT ACTIVE"
    POSSIBLE = "POSSIBLY ACTIVE"  # cannot be excluded (EST end, unparsed schedule, missing times)


# Q-code subject (2nd+3rd letters) -> category. Only well-established codes are mapped.
Q_SUBJECT = {
    "MR": NotamCategory.RUNWAY_OTHER,
    "MX": NotamCategory.TAXIWAY,
    "MA": NotamCategory.TAXIWAY,
    "MN": NotamCategory.TAXIWAY,
    "MK": NotamCategory.TAXIWAY,
    "MD": NotamCategory.DECLARED_DISTANCES,
    "MT": NotamCategory.RUNWAY_OTHER,
    "FA": NotamCategory.OTHER,  # aerodrome - refined by condition
    "FF": NotamCategory.RFF,
    "FU": NotamCategory.FUEL,
    "IC": NotamCategory.ILS_OUTAGE,
    "IG": NotamCategory.ILS_OUTAGE,
    "IL": NotamCategory.ILS_OUTAGE,
    "ID": NotamCategory.ILS_OUTAGE,
    "NV": NotamCategory.NAVAID_OUTAGE,
    "ND": NotamCategory.NAVAID_OUTAGE,
    "NB": NotamCategory.NAVAID_OUTAGE,
    "NM": NotamCategory.NAVAID_OUTAGE,
    "NT": NotamCategory.NAVAID_OUTAGE,
    "NN": NotamCategory.NAVAID_OUTAGE,
    "LP": NotamCategory.LIGHTING,
    "LV": NotamCategory.LIGHTING,
    "LA": NotamCategory.LIGHTING,
    "LR": NotamCategory.LIGHTING,
    "LC": NotamCategory.LIGHTING,
    "LH": NotamCategory.LIGHTING,
    "LE": NotamCategory.LIGHTING,
    "LI": NotamCategory.LIGHTING,
    "LZ": NotamCategory.LIGHTING,
    "LT": NotamCategory.LIGHTING,
    "IO": NotamCategory.APPROACH_AID,
    "IM": NotamCategory.APPROACH_AID,
    "II": NotamCategory.APPROACH_AID,
    "PI": NotamCategory.APPROACH_PROCEDURE,
    "PM": NotamCategory.MINIMA_CHANGE,
    "OB": NotamCategory.OBSTACLE,
    "OL": NotamCategory.OBSTACLE,
    "RA": NotamCategory.AIRSPACE,
    "RD": NotamCategory.AIRSPACE,
    "RR": NotamCategory.AIRSPACE,
    "RP": NotamCategory.AIRSPACE,
    "RT": NotamCategory.AIRSPACE,
    "CA": NotamCategory.COMMUNICATION,
    "GA": NotamCategory.GNSS,
    "GW": NotamCategory.GNSS,
}

Q_CONDITION = {
    "LC": "closed", "AS": "unserviceable", "AU": "not available", "AH": "hours of service changed",
    "AW": "completely withdrawn", "CA": "activated", "CH": "changed", "LT": "limited",
    "XX": "see plain language", "HW": "work in progress", "CS": "installed",
    "AK": "resumed normal operation", "AO": "operational",
}
_OUTAGE_CONDITIONS = {"AS", "AU", "AW", "LC"}

# words that report an outage (shared with engine/notam_analysis.py)
OUT_WORDS = (r"(U/S|UNSERVICEABLE|OUT OF SERVICE|OTS|NOT AVBL|NOT AVAILABLE|UNAVBL|UNAVAILABLE|INOP|INOPERATIVE|"
             r"WITHDRAWN|NOT OPERATIONAL|NOT OPR|UNUSABLE|NOT USABLE|NOT IN SERVICE)")
# facility outages: without INOP / INOPERATIVE, which FAA chart notes use ('FOR INOPERATIVE MALSR, INCREASE ...')
FACILITY_OUT = r"(U/S|UNSERVICEABLE|OUT OF SERVICE|OTS|NOT AVBL|NOT AVAILABLE|UNAVBL|UNAVAILABLE|WITHDRAWN)"
# lights that the OM-A landing minima depend on (10.1.5.2.3 / 10.1.5.2.4): a NOTAM naming one is a lighting NOTAM
MINIMA_LIGHTS = (r"(ALS|ALSF\d?|SSALSR|SSALR|MALSR|MALSF|MALS|SALS|SALSF|ODALS|HIALS|CALVERT|APCH\s+LGT\w*|"
                 r"APPROACH\s+LIGHT\w*|HIRL|MIRL|REIL|RCLL?|TDZL|TDZ\s+LGT\w*|TOUCHDOWN\s+ZONE\s+LI?G\w*|"
                 r"CENTRE\s?LINE\s+LI?G\w*|CENTER\s?LINE\s+LI?G\w*|RUNWAY\s+EDGE\s+LIGHT\w*|"
                 r"RWY\s+END\s+ID\w*|RUNWAY\s+END\s+IDENTIFIER\w*)")

# keyword fallback (ordered - first match wins)
KEYWORD_RULES: list[tuple[re.Pattern, NotamCategory]] = [
    (re.compile(r"\b(AD|AERODROME|AIRPORT)\s+(IS\s+)?CLSD\b"), NotamCategory.AERODROME_CLOSURE),
    (re.compile(r"\b(DE-?ICING|ANTI-?ICING)\b"), NotamCategory.DEICING),
    (re.compile(r"\b(RWY|RUNWAY)\s*\d{2}[LCR]?(/\d{2}[LCR]?)?\s+(IS\s+)?(CLSD|CLOSED)\b"),
     NotamCategory.RUNWAY_CLOSURE),
    (re.compile(r"\b(TORA|TODA|ASDA|LDA|DECLARED\s+DIST)"), NotamCategory.DECLARED_DISTANCES),
    # marker beacons / RVR equipment before the ILS rule: 'ILS RWY 26 OM U/S' is not an ILS outage
    # markers before the ILS line: FAA "NAV ILS RWY 22L IM U/S" is the INNER MARKER, not the ILS (2026-12-25)
    (re.compile(r"\b(OM|MM|IM|OUTER\s+MARKER|MIDDLE\s+MARKER|INNER\s+MARKER|RVR)\b.*\b" + OUT_WORDS + r"\b"),
     NotamCategory.APPROACH_AID),
    (re.compile(r"\b(ILS|LOC|LLZ|LOCALI[SZ]ER|GP|GS|GLIDE\s?PATH|GLIDE\s?SLOPE)\b.*\b" + FACILITY_OUT + r"\b"),
     NotamCategory.ILS_OUTAGE),
    (re.compile(r"\b(VOR|DME|NDB|TACAN|VORTAC)\b.*\b" + FACILITY_OUT + r"\b"), NotamCategory.NAVAID_OUTAGE),
    (re.compile(r"\b(PAPI|VASI|VASIS|RWY\s+LGT|EDGE\s+LGT|CL\s+LGT|LIGHTING|LGT)\b|\b" + MINIMA_LIGHTS + r"\b"),
     NotamCategory.LIGHTING),
    (re.compile(r"\b(RFF|RESCUE|FIRE\s?FIGHTING)\b"), NotamCategory.RFF),
    (re.compile(r"\b(FUEL|JET\s?A-?1?|AVTUR)\b"), NotamCategory.FUEL),
    (re.compile(r"\b(CRANE|CRANES|OBST|OBSTACLE|OBSTRUCTION|DRILLING\s+TOWER|MAST|ANTENNA|WIND\s+TURBINES?|"
                r"CHIMNEY|TOWER\s+ERECTED)\b"), NotamCategory.OBSTACLE),
    (re.compile(r"\b(MNM|MINIMA|OCA|OCH|MDA|DA/H)\b"), NotamCategory.MINIMA_CHANGE),
    (re.compile(r"\b(IAP|INSTRUMENT\s+APCH|APCH\s+PROC|RNP|RNAV)\b"), NotamCategory.APPROACH_PROCEDURE),
    (re.compile(r"\b(GNSS|GPS|RAIM)\b"), NotamCategory.GNSS),
    (re.compile(r"\b(OPR\s?HR|HR\s+OF\s+SER|OPERATING\s+HOURS|AD\s+HR)\b"), NotamCategory.AERODROME_HOURS),
    (re.compile(r"\b(RESTRICTED|DANGER|PROHIBITED)\s+AREA\b|\b(TRA|TSA)\b"), NotamCategory.AIRSPACE),
    (re.compile(r"\b(FREQ|ATIS|TWR|CTAM|UNICOM)\b"), NotamCategory.COMMUNICATION),
    (re.compile(r"\bTWY\b.*\bCLSD\b"), NotamCategory.TAXIWAY),
    (re.compile(r"\bRWY\b"), NotamCategory.RUNWAY_OTHER),
]

RWY_RE = re.compile(r"\b(?:RWY|RUNWAY)\s*(\d{2}[LCR]?(?:/\d{2}[LCR]?)?)")
# runway named after the equipment without 'RWY' (operator 2026-12-13: 'LGAV RVR 21L (UNSERVICEABLE)' was taken as
# no runway -> penalty on every runway): 'RVR 21L', 'TDZ RVR 03R', 'ILS 21L', 'PAPI 03L/21R'. Only 01-36.
EQUIP_RWY_RE = re.compile(r"\b(?:RVR|TDZ|MID|ILS|LOC|LLZ|GP|GS|PAPI|APAPI|VASIS?|ALS|HIALS|SALS|REIL|RCLL?|TDZL|HIRL|"
                          r"MIRL|THR|DTHR)\s+(?:(?:TDZ|MID|END)\s+)?(?:RVR\s+)?(\d{2}[LCR]?(?:/\d{2}[LCR]?)?)\b(?!/\d{2}\b)")


def runways_in(text: str) -> list[str]:
    """Runway designators a NOTAM names: after RWY / RUNWAY, or directly after the equipment (RVR 21L)."""
    found = {r for grp in RWY_RE.findall(text) for r in grp.split("/")}
    for grp in EQUIP_RWY_RE.findall(text):
        parts = grp.split("/")
        nums = [int(p[:2]) for p in parts]
        if not all(1 <= x <= 36 for x in nums):
            continue
        if len(nums) == 2 and abs(nums[0] - nums[1]) != 18:  # '12/26' is a date, not runway ends (12/30)
            continue
        found.update(parts)
    return sorted(found)
NAVAID_IDENT_RE = re.compile(r"\b(?:VOR/DME|VORTAC|VOR|DME|NDB|TACAN)\s+(?:'|\")?([A-Z]{2,3})(?:'|\")?\b")
RFF_CAT_RE = re.compile(r"\bCAT(?:EGORY)?\s*(\d{1,2})\b")
NOTAM_ID_RE = re.compile(r"^(?P<id>[A-Z]\d{4}/\d{2})\s+NOTAM(?P<type>[NRC])(?:\s+(?P<ref>[A-Z]\d{4}/\d{2}))?")
FAA_RE = re.compile(
    r"^!(?P<loc>[A-Z0-9]{3,4})\s+(?P<num>\d{1,2}/\d{1,4})\s+(?P<aff>[A-Z0-9]{3,4})\s+(?P<text>.*?)\s+"
    r"(?P<start>\d{10})-(?P<end>\d{10}(?:EST)?|PERM)\s*$",
    re.S,
)
ITEM_RE = re.compile(r"(?:(?<=\s)|^)([QABCDEFG])\)\s*")
DT_RE = re.compile(r"^(\d{10})")
SCHEDULE_RE = re.compile(r"^(?:DAILY\s+)?(\d{4}-\d{4})((?:\s+\d{4}-\d{4})*)$")


def parse_notam_datetime(s: str) -> datetime:
    """YYMMDDHHMM -> aware UTC datetime. Raises ValueError."""
    yy, mm, dd, hh, mi = int(s[0:2]), int(s[2:4]), int(s[4:6]), int(s[6:8]), int(s[8:10])
    if hh == 24 and mi == 0:
        return datetime(2000 + yy, mm, dd, tzinfo=timezone.utc) + timedelta(days=1)
    return datetime(2000 + yy, mm, dd, hh, mi, tzinfo=timezone.utc)


@dataclass
class Notam:
    raw: str
    notam_id: str = ""
    notam_type: str = "N"  # N new, R replace, C cancel
    referenced_id: str = ""
    fir: str = ""
    q_code: str = ""
    traffic: str = ""
    purpose: str = ""
    scope: str = ""
    lower_fl: Optional[int] = None
    upper_fl: Optional[int] = None
    coordinates: str = ""
    locations: list[str] = field(default_factory=list)
    start: Optional[datetime] = None
    end: Optional[datetime] = None
    end_estimated: bool = False
    permanent: bool = False
    schedule: str = ""
    schedule_windows: list[tuple[int, int]] = field(default_factory=list)  # minutes from 00:00 UTC
    schedule_parsed: bool = True
    text: str = ""
    lower_limit: str = ""
    upper_limit: str = ""
    format: str = "ICAO"
    # interpretation
    category: NotamCategory = NotamCategory.UNKNOWN
    condition: str = ""
    confidence: str = "LOW"  # HIGH (Q-code) / MEDIUM (keyword) / LOW (not interpreted)
    runways: list[str] = field(default_factory=list)
    navaids: list[str] = field(default_factory=list)
    rff_category: Optional[int] = None
    interpretation: str = ""
    requires_manual_review: bool = False
    review_reasons: list[str] = field(default_factory=list)
    messages: list[ParseMessage] = field(default_factory=list)

    @property
    def is_cancellation(self) -> bool:
        return self.notam_type == "C"

    @property
    def is_replacement(self) -> bool:
        return self.notam_type == "R"

    def applies_to(self, icao: str) -> bool:
        icao = icao.upper()
        for loc in self.locations:
            if loc == icao or (len(loc) == 3 and len(icao) == 4 and icao[0] in "KPC" and icao[1:] == loc):
                return True
        return False

    def validity_text(self) -> str:
        s = f"{self.start:%d %b %Y %H:%MZ}" if self.start else "start unknown"
        if self.permanent:
            e = "PERM"
        elif self.end:
            e = f"{self.end:%d %b %Y %H:%MZ}" + (" EST" if self.end_estimated else "")
        else:
            e = "end unknown"
        out = f"{s} -> {e}"
        if self.schedule:
            out += f" | schedule: {self.schedule}"
        return out

    # ---------------------------------------------------------------- applicability in time

    def activity(self, start: datetime, end: datetime) -> tuple[Activity, str]:
        """Is this NOTAM in force at any time during [start, end]?"""
        if self.start is None:
            return Activity.POSSIBLE, "NOTAM start time unknown"
        if self.start >= end:
            return Activity.INACTIVE, "becomes effective after the assessed period"
        if not self.permanent and self.end is None:
            return Activity.POSSIBLE, "NOTAM end time unknown"
        if self.end is not None and self.end <= start:
            if self.end_estimated:
                return Activity.POSSIBLE, "estimated end (EST) before the period - may be extended"
            return Activity.INACTIVE, "expires before the assessed period"
        # validity overlaps window; now check daily schedule
        if self.schedule:
            if not self.schedule_parsed:
                return Activity.POSSIBLE, f"schedule '{self.schedule}' not machine-interpretable"
            lo = max(start, self.start)
            hi = min(end, self.end) if self.end else end
            if self._schedule_overlaps(lo, hi):
                return Activity.ACTIVE, "scheduled active period overlaps the assessed period"
            return Activity.INACTIVE, "outside the scheduled daily active hours"
        return Activity.ACTIVE, "in force during the assessed period"

    def _schedule_overlaps(self, lo: datetime, hi: datetime) -> bool:
        day = lo.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
        while day <= hi:
            for a, b in self.schedule_windows:
                ws = day + timedelta(minutes=a)
                we = day + timedelta(minutes=b if b > a else b + 1440)
                if ws < hi and we > lo:
                    return True
            day += timedelta(days=1)
        return False


# --------------------------------------------------------------------------- splitting


def split_notams(text: str) -> list[str]:
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    starts = [m.start() for m in re.finditer(r"(?m)^\s*(?:\(?[A-Z]\d{4}/\d{2}\s+NOTAM[NRC]|!)", text)]
    if starts:
        chunks = []
        for idx, s in enumerate(starts):
            e = starts[idx + 1] if idx + 1 < len(starts) else len(text)
            chunks.append(text[s:e].strip())
        prefix = text[: starts[0]].strip()
        if prefix:
            chunks.insert(0, prefix)
        return [c for c in chunks if c]
    return [c.strip() for c in re.split(r"\n\s*\n", text) if c.strip()]


def parse_notams(text: str) -> list[Notam]:
    return [parse_notam(chunk) for chunk in split_notams(text)]


# --------------------------------------------------------------------------- single NOTAM


def parse_notam(raw: str) -> Notam:
    n = Notam(raw=raw.strip())
    body = " ".join(raw.upper().split()).strip("() ")
    if body.startswith("!"):
        _parse_faa(n, body)
    else:
        _parse_icao(n, body)
    _classify(n)
    return n


def _parse_faa(n: Notam, body: str) -> None:
    n.format = "FAA domestic"
    m = FAA_RE.match(body)
    if not m:
        n.messages.append(ParseMessage("ERROR", "FAA domestic NOTAM format not recognised"))
        n.text = body
        n.requires_manual_review = True
        n.review_reasons.append("NOTAM structure not recognised")
        return
    n.notam_id = f"{m['loc']} {m['num']}"
    n.locations = [m["aff"]] if m["aff"] == m["loc"] else [m["loc"], m["aff"]]
    n.text = m["text"]
    try:
        n.start = parse_notam_datetime(m["start"])
    except ValueError:
        n.messages.append(ParseMessage("ERROR", "Invalid start time", m["start"]))
    end = m["end"]
    if end == "PERM":
        n.permanent = True
    else:
        n.end_estimated = end.endswith("EST")
        try:
            n.end = parse_notam_datetime(end[:10])
        except ValueError:
            n.messages.append(ParseMessage("ERROR", "Invalid end time", end))


def _parse_icao(n: Notam, body: str) -> None:
    hm = NOTAM_ID_RE.match(body)
    if hm:
        n.notam_id = hm["id"]
        n.notam_type = hm["type"]
        n.referenced_id = hm["ref"] or ""
    else:
        n.messages.append(ParseMessage("WARNING", "NOTAM identifier/type header not found"))

    items: dict[str, str] = {}
    matches = list(ITEM_RE.finditer(body))
    for idx, m in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        key = m.group(1)
        if key in items:  # e.g. "A)" inside E text - keep first, treat rest as text
            continue
        items[key] = body[m.end():end].strip()
    if not items:
        n.text = body
        n.messages.append(ParseMessage("ERROR", "No ICAO NOTAM items (A/B/C/E) found"))
        n.requires_manual_review = True
        n.review_reasons.append("NOTAM structure not recognised")
        return

    if "Q" in items:
        parts = [p.strip() for p in items["Q"].split("/")]
        if len(parts) >= 2:
            n.fir = parts[0]
            n.q_code = parts[1] if re.match(r"^Q[A-Z]{4}$", parts[1]) else ""
            if not n.q_code:
                n.messages.append(ParseMessage("WARNING", "Q-code not recognised", parts[1]))
            n.traffic = parts[2] if len(parts) > 2 else ""
            n.purpose = parts[3] if len(parts) > 3 else ""
            n.scope = parts[4] if len(parts) > 4 else ""
            try:
                n.lower_fl = int(parts[5]) if len(parts) > 5 and parts[5].isdigit() else None
                n.upper_fl = int(parts[6]) if len(parts) > 6 and parts[6].isdigit() else None
            except ValueError:
                pass
            n.coordinates = parts[7] if len(parts) > 7 else ""
    else:
        n.messages.append(ParseMessage("WARNING", "Q) line missing - classification by text only"))

    n.locations = items.get("A", "").split()
    if not n.locations:
        n.messages.append(ParseMessage("ERROR", "A) location missing"))

    b = items.get("B", "")
    if (bm := DT_RE.match(b)):
        try:
            n.start = parse_notam_datetime(bm.group(1))
        except ValueError:
            n.messages.append(ParseMessage("ERROR", "Invalid B) start time", b))
    elif not n.is_cancellation:
        n.messages.append(ParseMessage("ERROR", "B) start time missing"))

    c = items.get("C", "").replace(" ", "")
    if c.startswith("PERM"):
        n.permanent = True
    elif (cm := DT_RE.match(c)):
        try:
            n.end = parse_notam_datetime(cm.group(1))
        except ValueError:
            n.messages.append(ParseMessage("ERROR", "Invalid C) end time", c))
        n.end_estimated = "EST" in c
    elif not n.is_cancellation:
        n.messages.append(ParseMessage("ERROR", "C) end time missing"))

    if "D" in items:
        n.schedule = items["D"]
        sm = SCHEDULE_RE.match(n.schedule)
        if sm:
            ranges = [sm.group(1)] + sm.group(2).split()
            for r in ranges:
                a, b2 = r.split("-")
                n.schedule_windows.append((int(a[:2]) * 60 + int(a[2:]), int(b2[:2]) * 60 + int(b2[2:])))
        else:
            n.schedule_parsed = False
    n.text = items.get("E", "")
    if not n.text and not n.is_cancellation:
        n.messages.append(ParseMessage("ERROR", "E) text missing"))
    n.lower_limit = items.get("F", "")
    n.upper_limit = items.get("G", "")


# --------------------------------------------------------------------------- classification


def _classify(n: Notam) -> None:
    text = n.text.upper()
    n.runways = runways_in(text)
    if n.is_cancellation:
        n.category = NotamCategory.OTHER
        n.confidence = "HIGH"
        n.interpretation = f"Cancels NOTAM {n.referenced_id or '(reference missing)'}"
        if not n.referenced_id:
            n.requires_manual_review = True
            n.review_reasons.append("Cancellation without referenced NOTAM id")
        return

    q_cat: Optional[NotamCategory] = None
    if n.q_code:
        subj, cond = n.q_code[1:3], n.q_code[3:5]
        n.condition = Q_CONDITION.get(cond, "")
        q_cat = Q_SUBJECT.get(subj)
        if subj == "FA":
            q_cat = {"LC": NotamCategory.AERODROME_CLOSURE, "AH": NotamCategory.AERODROME_HOURS}.get(
                cond, NotamCategory.OTHER)
        elif subj == "MR" and cond == "LC":
            q_cat = NotamCategory.RUNWAY_CLOSURE
        elif q_cat in (NotamCategory.ILS_OUTAGE, NotamCategory.NAVAID_OUTAGE) and cond not in _OUTAGE_CONDITIONS:
            # e.g. ILS "changed" / "resumed" - not an outage; needs review
            q_cat = NotamCategory.OTHER if cond in ("AK", "AO") else q_cat
            if cond not in ("AK", "AO"):
                n.review_reasons.append(f"Facility condition '{cond}' is not a plain outage")
                n.requires_manual_review = True

    kw_cat: Optional[NotamCategory] = None
    for pattern, cat in KEYWORD_RULES:
        if pattern.search(text):
            kw_cat = cat
            break

    if q_cat is not None:
        n.category, n.confidence = q_cat, "HIGH"
        # refine generic runway / aerodrome codes with text
        if q_cat in (NotamCategory.RUNWAY_OTHER, NotamCategory.OTHER) and kw_cat is not None:
            n.category = kw_cat
        if kw_cat and kw_cat != n.category and kw_cat not in (NotamCategory.RUNWAY_OTHER, NotamCategory.LIGHTING):
            n.review_reasons.append(f"Q-code suggests '{q_cat.value}' but text suggests '{kw_cat.value}'")
            n.requires_manual_review = True
    elif kw_cat is not None:
        n.category, n.confidence = kw_cat, "MEDIUM"
    else:
        n.category, n.confidence = NotamCategory.UNKNOWN, "LOW"
        n.requires_manual_review = True
        n.review_reasons.append("Operational significance could not be determined automatically")

    # 'TWY E BTN APCH END RWY 22R AND APCH END RWY 22L CLSD' closes the TAXIWAY: the subject is the first word,
    # a runway named only as a boundary is not closed (2026-12-25: KJFK runways were taken as closed)
    if n.category == NotamCategory.RUNWAY_CLOSURE and re.match(
            r"^\s*(?:[A-Z]{3,4}\s+)?(TWY|TWYS|TAXIWAYS?|TAXILANES?|TL|APRONS?|APN|RAMPS?|STANDS?)\b", text):
        n.category, n.runways = NotamCategory.TAXIWAY, []
    # 'RWY 12 CLSD FOR TKOF ONLY' does not close the runway for landing -> restriction for review
    if n.category == NotamCategory.RUNWAY_CLOSURE and re.search(
            r"\bCLSD\s+(FOR\s+)?(TKOF|TAKE-?OFF|DEP|DEPARTURES?)\b", text):
        n.category = NotamCategory.RUNWAY_OTHER
        n.requires_manual_review = True
        n.review_reasons.append("Runway closed for take-off / departures only - landing not affected; review")
    if n.category in (NotamCategory.NAVAID_OUTAGE,):
        n.navaids = sorted(set(NAVAID_IDENT_RE.findall(text)))
        if not n.navaids:
            n.review_reasons.append("Navaid identifier could not be extracted")
            n.requires_manual_review = True
    if n.category in (NotamCategory.ILS_OUTAGE, NotamCategory.RUNWAY_CLOSURE) and not n.runways:
        n.review_reasons.append("Affected runway could not be extracted")
        n.requires_manual_review = True
    if n.category == NotamCategory.RFF:
        m = RFF_CAT_RE.search(text)
        if m:
            n.rff_category = int(m.group(1))
        else:
            n.review_reasons.append("RFF category value could not be extracted")
            n.requires_manual_review = True
    if n.schedule and not n.schedule_parsed:
        n.review_reasons.append(f"Schedule '{n.schedule}' not machine-interpretable")
        n.requires_manual_review = True
    if any(m.level == "ERROR" for m in n.messages):
        n.review_reasons.append("NOTAM contains structural parse errors")
        n.requires_manual_review = True

    n.interpretation = _interpretation(n)


def _interpretation(n: Notam) -> str:
    c = n.category
    rw = ", ".join(n.runways)
    if c == NotamCategory.AERODROME_CLOSURE:
        return "Aerodrome closed."
    if c == NotamCategory.RUNWAY_CLOSURE:
        return f"Runway {rw} closed." if rw else "Runway closure (runway not identified)."
    if c == NotamCategory.ILS_OUTAGE:
        comp = "glide path" if re.search(r"\b(GP|GLIDE\s?PATH)\b", n.text) or n.q_code[1:3] == "IG" else "ILS"
        return f"{comp.upper()} {('RWY ' + rw) if rw else ''} unserviceable / not available.".replace("  ", " ")
    if c == NotamCategory.NAVAID_OUTAGE:
        return f"Navaid {', '.join(n.navaids) or '(unidentified)'} unserviceable / not available."
    if c == NotamCategory.RFF:
        return (f"Rescue & firefighting category {n.rff_category}." if n.rff_category is not None
                else "RFF change (category not identified).")
    base = c.value
    if n.condition:
        base += f" - {n.condition}"
    if rw:
        base += f" (RWY {rw})"
    return base + "."
