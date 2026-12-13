"""NOTAM decoder (operator 2026-12-13): the NOTAM in plain language, for READING ONLY.

The original NOTAM text stays as received and is the authority; the decoded text is never used by the assessment
(the engine reads the original through parsers/notam.py). Only standard ICAO codes are translated: the Q-code
(ICAO Doc 8126 / PANS-AIM, subject = 2nd-3rd letters, condition = 4th-5th letters) and the abbreviations of
ICAO Doc 8400. A word or code the decoder does not know is shown unchanged and marked - it is never guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from .notam import Notam, parse_notam

# --------------------------------------------------------------------------- Q-code subject (2nd + 3rd letter)
Q_SUBJECT = {
    # A - airspace organisation
    "AA": "minimum altitude", "AC": "control zone", "AD": "air defence identification zone (ADIZ)",
    "AE": "control area", "AF": "flight information region (FIR)", "AH": "upper control area",
    "AL": "minimum usable flight level", "AN": "area navigation route", "AO": "oceanic control area",
    "AP": "reporting point", "AR": "ATS route", "AT": "terminal control area (TMA)",
    "AU": "upper flight information region", "AV": "upper advisory area", "AX": "significant point",
    "AZ": "aerodrome traffic zone (ATZ)",
    # C - communications and surveillance
    "CA": "air/ground radio facility", "CB": "ADS-B", "CC": "ADS-C", "CD": "CPDLC",
    "CE": "en-route surveillance radar", "CG": "ground controlled approach system (GCA)", "CL": "SELCAL",
    "CM": "surface movement radar", "CP": "precision approach radar (PAR)",
    "CR": "surveillance radar element of PAR", "CS": "secondary surveillance radar (SSR)",
    "CT": "terminal area surveillance radar",
    # F - facilities and services
    "FA": "aerodrome", "FB": "friction measuring device", "FC": "ceiling measurement equipment",
    "FD": "docking system", "FE": "oxygen", "FF": "rescue and fire fighting (RFF)", "FG": "ground movement control",
    "FH": "helicopter alighting area / platform", "FI": "aircraft de-icing", "FJ": "oils", "FL": "landing direction indicator",
    "FM": "meteorological service", "FO": "fog dispersal system", "FP": "heliport", "FS": "snow removal equipment",
    "FT": "transmissometer (RVR)", "FU": "fuel availability", "FW": "wind direction indicator",
    "FZ": "customs / immigration",
    # G - GNSS
    "GA": "GNSS aerodrome-specific operations", "GW": "GNSS area-wide operations",
    # I - ILS / MLS
    "IC": "instrument landing system (ILS)", "ID": "DME associated with ILS", "IG": "glide path (ILS)",
    "II": "inner marker (ILS)", "IL": "localizer (ILS)", "IM": "middle marker (ILS)",
    "IN": "localizer (not associated with ILS)", "IO": "outer marker (ILS)", "IS": "ILS category I",
    "IT": "ILS category II", "IU": "ILS category III", "IW": "microwave landing system (MLS)",
    "IX": "locator, outer (ILS)", "IY": "locator, middle (ILS)",
    # L - lighting
    "LA": "approach lighting system", "LB": "aerodrome beacon", "LC": "runway centre line lights",
    "LD": "landing direction indicator lights", "LE": "runway edge lights", "LF": "sequenced flashing lights",
    "LG": "pilot-controlled lighting", "LH": "high intensity runway lights", "LI": "runway end identifier lights",
    "LJ": "runway alignment indicator lights", "LK": "category II components of approach lighting system",
    "LL": "low intensity runway lights", "LM": "medium intensity runway lights",
    "LP": "precision approach path indicator (PAPI)", "LR": "all landing area lighting facilities",
    "LS": "stopway lights", "LT": "threshold lights", "LU": "helicopter approach path indicator",
    "LV": "visual approach slope indicator system (VASIS)", "LW": "heliport lighting",
    "LX": "taxiway centre line lights", "LY": "taxiway edge lights", "LZ": "runway touchdown zone lights",
    # M - movement and landing area
    "MA": "movement area", "MB": "bearing strength", "MC": "clearway", "MD": "declared distances",
    "MG": "taxiing guidance system", "MH": "runway arresting gear", "MK": "parking area", "MM": "daylight markings",
    "MN": "apron", "MO": "stop bar", "MP": "aircraft stands", "MR": "runway", "MS": "stopway", "MT": "threshold",
    "MU": "runway turning bay", "MW": "strip / shoulder", "MX": "taxiway(s)", "MY": "rapid exit taxiway",
    # N - navigation aids
    "NA": "all radio navigation facilities", "NB": "non-directional radio beacon (NDB)", "NC": "DECCA",
    "ND": "distance measuring equipment (DME)", "NF": "fan marker", "NL": "locator", "NM": "VOR/DME",
    "NN": "TACAN", "NO": "OMEGA", "NT": "VORTAC", "NV": "VOR", "NX": "direction finding station",
    # O - other information
    "OA": "aeronautical information service", "OB": "obstacle", "OE": "aircraft entry requirements",
    "OL": "obstacle lights", "OR": "rescue coordination centre",
    # P - procedures
    "PA": "standard instrument arrival (STAR)", "PB": "standard VFR arrival", "PC": "contingency procedures",
    "PD": "standard instrument departure (SID)", "PE": "standard VFR departure", "PF": "flow control procedure",
    "PH": "holding procedure", "PI": "instrument approach procedure", "PK": "VFR approach procedure",
    "PL": "flight plan processing", "PM": "aerodrome operating minima", "PN": "noise operating restriction",
    "PO": "obstacle clearance altitude / height", "PR": "radio failure procedures",
    "PT": "transition altitude / transition level", "PU": "missed approach procedure",
    "PX": "minimum holding altitude", "PZ": "ADIZ procedure",
    # R - airspace restrictions
    "RA": "airspace reservation", "RD": "danger area", "RM": "military operating area", "RO": "overflying of",
    "RP": "prohibited area", "RR": "restricted area", "RT": "temporary restricted area",
    # S - air traffic and VOLMET services
    "SA": "automatic terminal information service (ATIS)", "SB": "ATS reporting office",
    "SC": "area control centre (ACC)", "SE": "flight information service", "SF": "aerodrome flight information service",
    "SL": "flow control centre", "SO": "oceanic area control centre", "SP": "approach control service",
    "SS": "flight service station", "ST": "aerodrome control tower", "SU": "upper area control centre",
    "SV": "VOLMET broadcast", "SY": "upper advisory service",
    # W - navigation warnings
    "WA": "air display", "WB": "aerobatics", "WC": "captive balloon or kite", "WD": "demolition of explosives",
    "WE": "exercises", "WF": "air refuelling", "WG": "glider flying", "WH": "blasting",
    "WJ": "banner / target towing", "WL": "ascent of free balloon", "WM": "missile, gun or rocket firing",
    "WP": "parachute jumping exercise", "WR": "radioactive materials or toxic chemicals",
    "WS": "burning or blowing gas", "WT": "mass movement of aircraft", "WU": "unmanned aircraft",
    "WV": "formation flight", "WW": "significant volcanic activity", "WY": "aerial survey", "WZ": "model flying",
}

# --------------------------------------------------------------------------- Q-code condition (4th + 5th letter)
Q_CONDITION = {
    # A - availability
    "AC": "withdrawn for maintenance", "AD": "available for daylight operation",
    "AF": "flight checked and found reliable", "AG": "operating but ground checked only, awaiting flight check",
    "AH": "hours of service are now", "AK": "resumed normal operation",
    "AL": "operative subject to previously published limitations / conditions", "AM": "military operations only",
    "AN": "available for night operation", "AO": "operational", "AP": "available, prior permission required",
    "AR": "available on request", "AS": "unserviceable", "AU": "not available", "AW": "completely withdrawn",
    "AX": "previously promulgated shutdown has been cancelled",
    # C - changes
    "CA": "activated", "CC": "completed", "CD": "deactivated", "CE": "erected", "CF": "operating frequency changed to",
    "CG": "downgraded to", "CH": "changed", "CI": "identification or radio call sign changed to", "CL": "realigned",
    "CM": "displaced", "CN": "cancelled", "CO": "operating", "CP": "operating on reduced power",
    "CR": "temporarily replaced by", "CS": "installed", "CT": "on test, do not use",
    # H - hazard conditions
    "HA": "braking action is", "HB": "friction coefficient is", "HC": "covered by compacted snow to a depth of",
    "HD": "covered by dry snow to a depth of", "HE": "covered by water to a depth of",
    "HF": "totally free of snow and ice", "HG": "grass cutting in progress", "HH": "hazard due to",
    "HI": "covered by ice", "HJ": "launch planned", "HK": "bird migration in progress",
    "HL": "snow clearance completed", "HM": "marked by", "HN": "covered by wet snow or slush to a depth of",
    "HO": "obscured by snow", "HQ": "operation cancelled", "HR": "standing water", "HS": "sanding in progress",
    "HT": "approach according to signal area only", "HU": "launch in progress", "HV": "work completed",
    "HW": "work in progress", "HX": "concentration of birds", "HY": "snow banks exist",
    "HZ": "covered by frozen ruts and ridges",
    # L - limitations
    "LA": "operating on auxiliary power supply", "LB": "reserved for aircraft based therein", "LC": "closed",
    "LD": "unsafe", "LE": "operating without auxiliary power supply", "LF": "interference from",
    "LG": "operating without identification", "LH": "unserviceable for aircraft heavier than",
    "LI": "closed to IFR operations", "LK": "operating as a fixed light", "LL": "usable for length of ... and width of",
    "LN": "closed to all night operations", "LP": "prohibited to",
    "LR": "aircraft restricted to runways and taxiways", "LS": "subject to interruption", "LT": "limited to",
    "LV": "closed to VFR operations", "LW": "will take place", "LX": "operating but caution advised due to",
}

TRAFFIC = {"I": "IFR", "V": "VFR", "IV": "IFR and VFR", "K": "checklist"}
PURPOSE = {"N": "for the immediate attention of aircraft operators", "B": "for the pre-flight information bulletin",
           "O": "operationally significant for IFR flights", "M": "miscellaneous", "K": "checklist"}
PURPOSE_SHORT = {"N": "immediate attention", "B": "PIB", "O": "operationally significant", "M": "miscellaneous",
                 "K": "checklist"}
SCOPE = {"A": "aerodrome", "E": "en-route", "W": "navigation warning", "K": "checklist"}
NOTAM_TYPE = {"N": "New NOTAM", "R": "Replaces NOTAM", "C": "Cancels NOTAM"}

# --------------------------------------------------------------------------- ICAO Doc 8400 abbreviations (E-line)
ABBREV = {
    "ABV": "above", "ACFT": "aircraft", "ACT": "active", "AD": "aerodrome", "ADJ": "adjacent", "AFT": "after",
    "AGL": "above ground level", "ALS": "approach lighting system", "ALT": "altitude", "ALTN": "alternate",
    "AMSL": "above mean sea level", "APCH": "approach", "APN": "apron", "APP": "approach control", "APRX": "approximately",
    "ARP": "aerodrome reference point", "ARR": "arrival", "ASPH": "asphalt", "ATC": "air traffic control",
    "ATIS": "ATIS", "AUTH": "authorised", "AVBL": "available", "AWY": "airway", "AZM": "azimuth", "BA": "braking action",
    "BCN": "beacon", "BCST": "broadcast", "BDRY": "boundary", "BFR": "before", "BLW": "below", "BTN": "between",
    "CAT": "category", "CL": "centre line", "CLBR": "calibration", "CLR": "clear", "CLSD": "closed",
    "CNL": "cancel", "CNS": "continuous", "COM": "communication", "CONC": "concrete", "COND": "condition",
    "CONST": "construction", "CONT": "continue", "COORD": "coordinates", "COT": "at the coast", "CRS": "course",
    "CTN": "caution", "CTR": "control zone", "DCKG": "docking", "DCMSD": "decommissioned", "DEG": "degrees",
    "DEP": "departure", "DER": "departure end of runway", "DIST": "distance", "DLA": "delay", "DLY": "daily",
    "DTHR": "displaced threshold", "DUE": "due", "E": "east", "EB": "eastbound", "EFF": "effective", "ELEV": "elevation",
    "EMERG": "emergency", "END": "end", "ENR": "en route", "EQPT": "equipment", "EST": "estimated", "EXC": "except",
    "EXER": "exercise", "EXP": "expect", "EXTD": "extended", "FAC": "facility", "FAF": "final approach fix",
    "FLD": "field", "FLG": "flashing", "FLT": "flight", "FM": "from", "FREQ": "frequency", "FRI": "Friday",
    "FT": "feet", "GA": "general aviation", "GEN": "general", "GND": "ground", "GP": "glide path", "GRASS": "grass",
    "GS": "ground speed", "H24": "24 hours", "HEL": "helicopter", "HGT": "height", "HJ": "sunrise to sunset",
    "HN": "sunset to sunrise", "HOL": "holiday", "HR": "hours", "HURCN": "hurricane", "IAP": "instrument approach procedure",
    "IBN": "identification beacon", "ID": "identifier", "IDENT": "identification", "IFR": "IFR", "IMC": "IMC",
    "INFO": "information", "INOP": "inoperative", "INSTL": "installed", "INSTR": "instrument", "INT": "intersection",
    "INTL": "international", "KM": "kilometres", "KT": "knots", "LDA": "landing distance available", "LDG": "landing",
    "LEN": "length", "LGT": "light", "LGTD": "lighted", "LIH": "light intensity high", "LIL": "light intensity low",
    "LIM": "light intensity medium", "LLZ": "localizer", "LOC": "localizer", "LTD": "limited", "M": "metres",
    "MAINT": "maintenance", "MAPT": "missed approach point", "MAX": "maximum", "MET": "meteorological",
    "MIL": "military", "MIN": "minutes", "MNM": "minimum", "MON": "Monday", "MOV": "move", "MRG": "medium range",
    "MSA": "minimum sector altitude", "MSL": "mean sea level", "N": "north", "NAV": "navigation", "NB": "northbound",
    "NE": "north-east", "NGT": "night", "NIL": "none", "NM": "nautical miles", "NML": "normal", "NR": "number",
    "NW": "north-west", "OBST": "obstacle", "OBSTR": "obstruction", "OCA": "obstacle clearance altitude",
    "OCH": "obstacle clearance height", "OPN": "open", "OPR": "operator", "OPS": "operations", "OTS": "out of service",
    "PAPI": "PAPI", "PARL": "parallel", "PAX": "passengers", "PCN": "pavement classification number", "PERM": "permanent",
    "PJE": "parachute jumping exercise", "PLN": "flight plan", "PPR": "prior permission required", "PRKG": "parking",
    "PROC": "procedure", "PROV": "provisional", "PSN": "position", "RAI": "runway alignment indicator", "RCL": "runway centre line",
    "RCLL": "runway centre line lights", "REDL": "runway edge lights", "REF": "reference", "REQ": "requested",
    "RNAV": "area navigation", "RTE": "route", "RVR": "runway visual range", "RWY": "runway", "S": "south",
    "SAT": "Saturday", "SB": "southbound", "SE": "south-east", "SER": "service", "SFC": "surface", "SKED": "schedule",
    "SPD": "speed", "SR": "sunrise", "SS": "sunset", "STAR": "standard arrival", "SID": "standard departure",
    "STD": "standard", "SUN": "Sunday", "SUP": "supplement", "SVC": "service", "SW": "south-west", "TA": "transition altitude",
    "TAX": "taxiing", "TDZ": "touchdown zone", "TEMPO": "temporarily", "TEMPLY": "temporarily", "TFC": "traffic",
    "THR": "threshold", "THU": "Thursday", "TKOF": "take-off", "TODA": "take-off distance available",
    "TORA": "take-off run available", "ASDA": "accelerate-stop distance available", "TUE": "Tuesday",
    "TWR": "aerodrome control tower", "TWY": "taxiway", "TXL": "taxilane", "U/S": "unserviceable", "UFN": "until further notice",
    "UNL": "unlimited", "UNREL": "unreliable", "VASIS": "VASIS", "VFR": "VFR", "VIS": "visibility", "VMC": "VMC",
    "W": "west", "WB": "westbound", "WED": "Wednesday", "WEF": "with effect from", "WI": "within", "WID": "width",
    "WIE": "with immediate effect", "WIP": "work in progress", "WKN": "weaken", "WRNG": "warning", "WX": "weather",
    "AND": "and", "OF": "of", "TO": "to", "FOR": "for", "IN": "in", "AT": "at", "ON": "on", "BY": "by", "WITH": "with",
    "THE": "the", "OR": "or", "NOT": "not", "ALL": "all", "ONLY": "only", "SEE": "see", "AIP": "AIP", "IS": "is",
    "ARE": "are", "BE": "be", "WILL": "will", "REDUCED": "reduced", "ERECTED": "erected", "REMOVED": "removed",
    "CRANE": "crane", "DURING": "during", "PHASE": "phase", "PROCEDURES": "procedures", "RFF": "rescue and fire fighting",
    "ILS": "ILS", "VOR": "VOR", "DME": "DME", "NDB": "NDB", "GNSS": "GNSS", "RNP": "RNP", "TACAN": "TACAN",
    "UNSERVICEABLE": "unserviceable", "CLOSED": "closed", "AVAILABLE": "available",
    "UNAVBL": "unavailable", "CHK": "check", "FOD": "foreign object debris", "OPMET": "operational meteorological information",
    "RDO": "radio", "RTS": "returned to service", "RMK": "remark", "RQMNTS": "requirements", "SKC": "sky clear",
}
# Standard abbreviations every dispatcher reads (operator 2026-12-13: "more professional"): kept as written in the
# plain-language text, their meaning given in the abbreviations footnote. Only the cryptic ones (CLSD, U/S, BTN, WIP...)
# are written out.
KEEP = {
    "RWY": "runway", "TWY": "taxiway", "TWR": "aerodrome control tower", "THR": "threshold",
    "DTHR": "displaced threshold", "TDZ": "touchdown zone", "ARP": "aerodrome reference point",
    "DER": "departure end of runway", "ILS": "instrument landing system", "LOC": "localizer", "LLZ": "localizer",
    "GP": "glide path", "DME": "distance measuring equipment", "VOR": "VHF omnidirectional radio range",
    "NDB": "non-directional radio beacon", "TACAN": "UHF tactical air navigation aid",
    "PAPI": "precision approach path indicator", "VASIS": "visual approach slope indicator system",
    "ALS": "approach lighting system", "RCLL": "runway centre line lights", "REDL": "runway edge lights",
    "RVR": "runway visual range", "TORA": "take-off run available", "TODA": "take-off distance available",
    "ASDA": "accelerate-stop distance available", "LDA": "landing distance available",
    "AMSL": "above mean sea level", "AGL": "above ground level", "RFF": "rescue and fire fighting",
    "ATC": "air traffic control", "ATIS": "automatic terminal information service", "IFR": "instrument flight rules",
    "VFR": "visual flight rules", "IMC": "instrument meteorological conditions",
    "VMC": "visual meteorological conditions", "SID": "standard instrument departure",
    "STAR": "standard instrument arrival", "IAP": "instrument approach procedure", "RNAV": "area navigation",
    "RNP": "required navigation performance", "GNSS": "global navigation satellite system",
    "MSA": "minimum sector altitude", "OCA": "obstacle clearance altitude", "OCH": "obstacle clearance height",
    "FAF": "final approach fix", "MAPT": "missed approach point", "PCN": "pavement classification number",
    "AIP": "aeronautical information publication", "CAT": "category", "PPR": "prior permission required",
    "NOTAM": "notice to airmen", "UTC": "coordinated universal time",
}
# words kept as written: identifiers, numbers, designators (09/27, B2, 180FT handled below)
_NUM_UNIT = re.compile(r"^(\d+(?:\.\d+)?)(FT|M|NM|KM|KT|DEG|MIN|HR)$")
_TOKEN = re.compile(r"[A-Z0-9/.\-']+|[^A-Z0-9/.\-'\s]+|\s+")
# 7+ letters with vowels spread through it: written-out English, not an ICAO abbreviation (those are short and
# mostly vowel-less). Such a word is shown in lower case; a short unknown code is marked instead.
_PLAIN_WORD = re.compile(r"(?=[A-Z]{7,}$)(?:[^AEIOU]{0,4}[AEIOU]+){3,}[^AEIOU]{0,4}")
_COORD = re.compile(r"^(\d{2})(\d{2})([NS])(\d{3})(\d{2})([EW])(\d{3})?$")
_DAYS = {"MON": "Monday", "TUE": "Tuesday", "WED": "Wednesday", "THU": "Thursday", "FRI": "Friday", "SAT": "Saturday",
         "SUN": "Sunday"}


@dataclass
class Word:
    """One piece of the decoded E) text. ``known`` False = shown as written, marked (never guessed)."""
    text: str
    original: str = ""
    known: bool = True
    meaning: str = ""            # a standard abbreviation kept as written (RWY): its meaning, for the footnote


@dataclass
class Decoded:
    notam: Notam
    title: str = ""              # one line: what happened, where
    kind: str = ""               # New / Replaces / Cancels
    location: str = ""
    subject: str = ""
    condition: str = ""
    q_known: bool = True
    when: str = ""
    when_status: str = ""        # in force now / starts in ... / ended ...
    schedule: str = ""
    traffic: str = ""
    purpose: str = ""
    scope: str = ""
    levels: str = ""
    area: str = ""
    text: list[Word] = field(default_factory=list)
    unknown_words: list[str] = field(default_factory=list)
    lines: list[tuple[str, str]] = field(default_factory=list)  # (label, value) for the details table
    valid_from: str = ""
    valid_to: str = ""
    chip: str = ""               # short status: IN FORCE / NOT ACTIVE NOW / STARTS IN 2 h / ENDED / CANCELLATION
    tone: str = ""               # active / inactive / future / ended / review
    q_summary: str = ""          # the Q) line in one row: FIR - traffic - scope - purpose

    @property
    def glossary(self) -> list[tuple[str, str]]:
        """Standard abbreviations kept as written in this NOTAM, with their meaning (footnote)."""
        seen: dict[str, str] = {}
        for w in self.text:
            if w.meaning and w.original not in seen:
                seen[w.original] = w.meaning
        return list(seen.items())

    @property
    def plain_text(self) -> str:
        return "".join(w.text for w in self.text).strip()


def _fmt(dt: Optional[datetime]) -> str:
    return f"{dt:%a %d %b %Y, %H:%M} UTC" if dt else ""


def _span(delta_min: float) -> str:
    m = int(abs(delta_min))
    d, rem = divmod(m, 1440)
    h, mi = divmod(rem, 60)
    if d:
        return f"{d} day{'s' if d != 1 else ''}" + (f" {h} h" if h else "")
    if h:
        return f"{h} h" + (f" {mi} min" if mi else "")
    return f"{mi} min"


def _when_status(n: Notam, now: datetime) -> str:
    if n.is_cancellation:
        return "cancellation"
    if n.start and n.start > now:
        return f"starts in {_span((n.start - now).total_seconds() / 60)}"
    if n.end and n.end <= now:
        return f"ended {_span((now - n.end).total_seconds() / 60)} ago" + (" (estimated end - may be extended)"
                                                                            if n.end_estimated else "")
    if n.start is None:
        return "start time not recognised"
    if n.schedule:  # D) daily hours: in force only inside them
        if not n.schedule_parsed or not n.schedule_windows:
            return "valid - active only at the scheduled times (see Schedule)"
        mins = now.hour * 60 + now.minute
        for a, b in n.schedule_windows:
            inside = a <= mins < b if b > a else (mins >= a or mins < b)
            if inside:
                left = (b - mins) % 1440
                return f"in force now (scheduled period ends in {_span(left)})"
        nxt = min(((a - mins) % 1440) for a, _ in n.schedule_windows)
        start = (now + timedelta(minutes=nxt))
        if n.end and start >= n.end:
            return "valid, but no scheduled period remains"
        return f"valid, not active now - next active at {start:%H:%M} UTC" + (
            " today" if start.date() == now.date() else f" on {start:%a %d %b}") + f" (in {_span(nxt)})"
    if n.permanent:
        return "in force now (permanent)"
    if n.end:
        return f"in force now - ends in {_span((n.end - now).total_seconds() / 60)}" + (
            " (estimated)" if n.end_estimated else "")
    return "in force now - end time not recognised"


def _chip(status: str) -> tuple[str, str]:
    """Short status chip and its tone from the full status text."""
    if status == "cancellation":
        return "CANCELLATION", "ended"
    if status.startswith("starts in"):
        return "STARTS IN " + status[len("starts in "):].upper(), "future"
    if status.startswith("ended"):
        return "ENDED", "ended"
    if status.startswith("in force"):
        return ("IN FORCE - PERMANENT" if "permanent" in status else "IN FORCE"), "active"
    if status.startswith("valid, not active") or status.startswith("valid, but no"):
        return "NOT ACTIVE NOW", "inactive"
    if status.startswith("valid"):
        return "SCHEDULED - CHECK TIMES", "review"
    return "CHECK TIMES", "review"


def decode_schedule(s: str) -> str:
    """D) item in words. Only the common forms; anything else is shown as written (marked by the caller)."""
    t = s.strip().upper()
    if not t:
        return ""
    words = []
    for tok in t.replace(",", " , ").split():
        if re.fullmatch(r"\d{4}-\d{4}", tok):
            words.append(f"{tok[:2]}:{tok[2:4]}-{tok[5:7]}:{tok[7:]} UTC")
        elif re.fullmatch(r"(MON|TUE|WED|THU|FRI|SAT|SUN)-(MON|TUE|WED|THU|FRI|SAT|SUN)", tok):
            a, b = tok.split("-")
            words.append(f"{_DAYS[a]} to {_DAYS[b]}")
        elif tok in _DAYS:
            words.append(_DAYS[tok])
        elif tok in ("DAILY", "DLY"):
            words.append("every day")
        elif tok == "H24":
            words.append("24 hours")
        elif tok in ("SR", "SS", "HJ", "HN", "EXC", "AND", "BTN"):
            words.append(ABBREV.get(tok, tok).lower() if tok not in ("SR", "SS") else ABBREV[tok])
        elif tok == ",":
            words[-1:] = [words[-1] + ","] if words else []
        else:
            words.append(tok)  # shown as written
    out = " ".join(words)
    return out[:1].upper() + out[1:]


def decode_coordinates(c: str) -> str:
    m = _COORD.match(c.strip())
    if not m:
        return c
    la, lam, ns, lo, lom, ew, r = m.groups()
    out = f"{int(la)}°{lam}'{ns} {int(lo)}°{lom}'{ew}"
    if r:
        out += f", radius {int(r)} NM"
    return out


def _levels(n: Notam) -> str:
    if n.lower_limit or n.upper_limit:
        lo = n.lower_limit or "?"
        hi = n.upper_limit or "?"
        return f"{_limit(lo)} to {_limit(hi)}"
    if n.lower_fl is None and n.upper_fl is None:
        return ""
    if n.lower_fl == 0 and n.upper_fl == 999:
        return "all levels"
    lo = "surface" if n.lower_fl == 0 else f"FL{n.lower_fl:03d}"
    hi = "unlimited" if n.upper_fl == 999 else f"FL{n.upper_fl:03d}"
    return f"{lo} to {hi}"


def _limit(s: str) -> str:
    t = s.strip().upper()
    return {"SFC": "surface", "GND": "ground", "UNL": "unlimited"}.get(t, t.replace("AMSL", " above mean sea level")
                                                                       .replace("AGL", " above ground level").strip())


def decode_text(text: str) -> tuple[list[Word], list[str]]:
    """E) text word by word. Numbers, designators and identifiers are kept as written; an unknown word is kept as
    written and reported - never guessed."""
    words: list[Word] = []
    unknown: list[str] = []
    for tok in _TOKEN.findall(text.upper()):
        if tok.isspace():
            words.append(Word(" "))
            continue
        core = tok.rstrip(".,;:")
        tail = tok[len(core):]
        if not core:
            words.append(Word(tok))
            continue
        if core in KEEP:
            words.append(Word(tok, core, meaning=KEEP[core]))
        elif re.fullmatch(r"FL\d{3}", core):
            words.append(Word(tok))
        elif core in ABBREV:
            words.append(Word(ABBREV[core] + tail, core))
        elif (m := _NUM_UNIT.match(core)):
            unit = {"FT": "ft", "M": "m", "NM": "NM", "KM": "km", "KT": "kt", "DEG": "°", "MIN": "min", "HR": "h"}[m[2]]
            words.append(Word(f"{m[1]}{'' if unit == '°' else ' '}{unit}{tail}", core))
        elif re.fullmatch(r"[\d/.\-]+[LCR]?(/\d+[LCR]?)?", core) or re.fullmatch(r"[A-Z]\d{0,3}[A-Z]?", core) \
                or re.fullmatch(r"[A-Z]{4}", core) and core.startswith("X") or re.fullmatch(r"[A-Z]\d{4}/\d{2}", core):
            words.append(Word(tok))  # 09/27, B2, A0190/26, codes: as written
        elif "/" in core and all(p in KEEP or p in ABBREV for p in core.split("/")):
            words.append(Word(tok, core, meaning=" / ".join(KEEP.get(p) or ABBREV[p] for p in core.split("/")))
                         if all(p in KEEP for p in core.split("/")) else
                         Word("/".join(p if p in KEEP else ABBREV[p] for p in core.split("/")) + tail, core))
        elif _PLAIN_WORD.fullmatch(core):  # an ordinary English word (CONSTRUCTION): lower case, not an abbreviation
            words.append(Word(core.lower() + tail, core))
        else:
            words.append(Word(tok, core, known=False))
            if core not in unknown:
                unknown.append(core)
    return _sentence_case(words), unknown


def _sentence_case(words: list[Word]) -> list[Word]:
    """Capital letter at the start and after a full stop (only on a decoded lower-case word)."""
    cap = True
    for i, w in enumerate(words):
        if not w.text.strip():
            continue
        if cap and w.known and w.text[:1].islower():
            words[i] = Word(w.text[:1].upper() + w.text[1:], w.original, w.known, w.meaning)
        cap = w.text.rstrip().endswith(".")
    return words


# Short subject names for the title line (standard abbreviations, as in a briefing): 'ILS RWY 12 unserviceable'.
SHORT_SUBJECT = {
    "MR": "RWY", "MX": "TWY", "MY": "Rapid exit TWY", "MT": "THR", "MN": "Apron", "MP": "Stands", "MK": "Parking area",
    "MD": "Declared distances", "MA": "Movement area", "MS": "Stopway", "MC": "Clearway", "MW": "Strip / shoulder",
    "FA": "Aerodrome", "FF": "RFF", "FU": "Fuel", "FT": "RVR (transmissometer)", "FM": "MET service",
    "IC": "ILS", "IG": "GP", "IL": "LOC", "IN": "LOC", "ID": "DME (ILS)", "IS": "ILS CAT I", "IT": "ILS CAT II",
    "IU": "ILS CAT III", "IO": "Outer marker", "IM": "Middle marker",
    "LA": "Approach lights", "LC": "RWY centre line lights", "LE": "RWY edge lights", "LH": "High intensity RWY lights",
    "LI": "RWY end identifier lights", "LP": "PAPI", "LV": "VASIS", "LT": "THR lights", "LZ": "TDZ lights",
    "LX": "TWY centre line lights", "LY": "TWY edge lights", "LR": "All landing area lighting", "LB": "Aerodrome beacon",
    "LK": "CAT II approach lighting",
    "NA": "All radio navigation facilities", "NB": "NDB", "ND": "DME", "NM": "VOR/DME", "NN": "TACAN", "NT": "VORTAC",
    "NV": "VOR", "GA": "GNSS (aerodrome)", "GW": "GNSS (area-wide)",
    "OB": "Obstacle", "OL": "Obstacle lights",
    "PA": "STAR", "PD": "SID", "PI": "Instrument approach", "PU": "Missed approach", "PH": "Holding",
    "PM": "Aerodrome operating minima", "PO": "OCA / OCH", "PT": "Transition altitude / level",
    "SA": "ATIS", "ST": "TWR", "SP": "Approach control", "SC": "ACC",
    "RD": "Danger area", "RR": "Restricted area", "RP": "Prohibited area", "RT": "Temporary restricted area",
    "CS": "SSR", "CT": "Terminal area radar", "CE": "En-route radar",
}
# Conditions shortened for the title (full text stays in the details).
SHORT_CONDITION = {"AS": "unserviceable", "LC": "closed", "AU": "not available", "AC": "withdrawn for maintenance",
                   "CT": "on test - do not use", "AW": "withdrawn", "CH": "changed", "HW": "work in progress",
                   "CA": "active", "CE": "erected", "LT": "limited", "AK": "back in normal operation",
                   "AO": "operational", "HX": "bird concentration", "LI": "closed to IFR", "LN": "closed at night"}


def runway_pairs(runways: list[str]) -> list[str]:
    """['09', '27', '12'] -> ['09/27', '12']: reciprocal runway ends joined with '/'."""
    def recip(r: str) -> str:
        n = int(r[:2])
        m = n + 18 if n <= 18 else n - 18
        side = {"L": "R", "R": "L", "C": "C"}.get(r[2:], "")
        return f"{m:02d}{side}"
    out, used = [], set()
    for r in sorted(runways):
        if r in used:
            continue
        used.add(r)
        try:
            o = recip(r)
        except ValueError:
            out.append(r)
            continue
        if o in runways and o not in used:
            used.add(o)
            out.append(f"{min(r, o)}/{max(r, o)}")
        else:
            out.append(r)
    return out


def _title(d: Decoded) -> str:
    """One short line, as a briefing would say it: 'RWY 09/27 closed', 'ILS RWY 12 unserviceable'."""
    n = d.notam
    what = d.plain_text
    q = n.q_code or ""
    if n.notam_type == "C":
        head = f"Cancels {n.referenced_id or 'an earlier NOTAM'}" + (f" - {what[:1].lower()}{what[1:]}" if what else "")
    elif d.q_known and len(q) == 5 and q[3:5] != "XX":
        subj, cond = q[1:3], q[3:5]
        name = SHORT_SUBJECT.get(subj) or (d.subject[:1].upper() + d.subject[1:])
        rw = runway_pairs(n.runways) if n.runways else []
        head = f"{name} {SHORT_CONDITION.get(cond, d.condition)}"
        if rw and subj[0] in "MILF" and subj not in ("MX", "MY", "MN", "MP", "MK", "FA", "FF", "FU", "FM"):
            head = f"{name}{' ' if subj == 'MR' else ' RWY '}{', '.join(rw)} {SHORT_CONDITION.get(cond, d.condition)}"
        elif rw:
            head += f" - RWY {', '.join(rw)}"
    elif what:
        head = what
    else:
        head = "NOTAM"
    head = head[:1].upper() + head[1:]
    if len(head) > 80:
        head = head[:77].rsplit(" ", 1)[0] + "..."
    return head


def decode(notam: Notam | str, now: Optional[datetime] = None, airport_name=None) -> Decoded:
    """``airport_name``: optional function ICAO -> name (from the Airport Database)."""
    n = parse_notam(notam) if isinstance(notam, str) else notam
    now = now or datetime.now(timezone.utc)
    d = Decoded(notam=n)
    d.kind = NOTAM_TYPE.get(n.notam_type, n.notam_type) + (f" {n.referenced_id}" if n.referenced_id else "")
    locs = []
    for loc in n.locations:
        name = airport_name(loc) if airport_name else None
        locs.append(f"{loc} ({name})" if name else loc)
    d.location = ", ".join(locs)
    q = n.q_code
    if q and len(q) == 5:
        subj, cond = q[1:3], q[3:5]
        d.subject = Q_SUBJECT.get(subj, "")
        d.condition = Q_CONDITION.get(cond, "")
        if subj == "XX" or cond == "XX":
            d.subject = d.subject or "subject in the text"
            d.condition = d.condition or "(see the text)"
            d.q_known = subj != "XX" and bool(Q_SUBJECT.get(subj))
        elif not d.subject or not d.condition:
            d.q_known = False
    else:
        d.q_known = False
    d.when = (f"{_fmt(n.start) or 'start not recognised'}  ->  "
              f"{'permanent' if n.permanent else (_fmt(n.end) + (' (estimated)' if n.end_estimated else '')) if n.end else 'end not recognised'}")
    d.when_status = _when_status(n, now)
    d.chip, d.tone = _chip(d.when_status)
    d.valid_from = _fmt(n.start) or "not recognised"
    d.valid_to = ("permanent" if n.permanent else (_fmt(n.end) + (" (estimated)" if n.end_estimated else ""))
                  if n.end else ("-" if n.is_cancellation else "not recognised"))
    d.schedule = decode_schedule(n.schedule)
    d.traffic = TRAFFIC.get(n.traffic, n.traffic)
    d.purpose = "; ".join(PURPOSE[c] for c in n.purpose if c in PURPOSE)
    d.scope = ", ".join(SCOPE[c] for c in n.scope if c in SCOPE)
    d.levels = _levels(n)
    d.area = decode_coordinates(n.coordinates) if n.coordinates else ""
    d.text, d.unknown_words = decode_text(n.text)
    d.title = _title(d)
    d.q_summary = " \u00b7 ".join(x for x in [
        f"FIR {n.fir}" if n.fir else "", d.traffic, d.scope[:1].upper() + d.scope[1:],
        ", ".join(PURPOSE_SHORT[c] for c in n.purpose if c in PURPOSE_SHORT)] if x)
    q_line = (f"{d.subject} - {d.condition}" if d.q_known else
              f"{q or '-'} (code not in the decoder's ICAO list - read the text)") if q else "no Q-code"
    d.lines = [(k, v) for k, v in [
        ("NOTAM", f"{n.notam_id or '-'} - {d.kind}"), ("Airport / location", d.location),
        ("FIR", n.fir), ("Subject (Q-code)", f"{q_line}" + (f"  [{q}]" if q and d.q_known else "")),
        ("Valid", d.when), ("Status", d.when_status), ("Schedule", d.schedule), ("Levels", d.levels),
        ("Area", d.area), ("Traffic", d.traffic), ("Purpose", d.purpose), ("Scope", d.scope)] if v]
    return d


def decode_all(text: str, now: Optional[datetime] = None, airport_name=None) -> list[Decoded]:
    from .notam import parse_notams
    return [decode(n, now, airport_name) for n in parse_notams(text)]
