"""Derive operational effects of NOTAMs for one airport and time window."""

from __future__ import annotations

import re

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from ..core.enums import Status
from ..parsers.notam import MINIMA_LIGHTS, OUT_WORDS, Activity, Notam, NotamCategory

# categories whose effect is evaluated by a dedicated check
HANDLED_BY = {
    NotamCategory.AERODROME_CLOSURE: "Airport availability / hours",
    NotamCategory.AERODROME_HOURS: "Airport availability / hours",
    NotamCategory.RUNWAY_CLOSURE: "Runway availability",
    NotamCategory.ILS_OUTAGE: "Approach availability",  # only when the NOTAM names the runway (see analyze_notams)
    NotamCategory.RFF: "Rescue & firefighting",
}
# A navaid outage (VOR / DME / NDB) is NOT in this list: published approaches are entered without their navaid
# identifiers, so the outage cannot be matched to an approach automatically - it is listed for review (SYS-002).


@dataclass
class NotamItem:
    notam: Notam
    activity: Activity
    activity_reason: str
    status: Status
    note: str
    handled_by: str = ""
    superseded: bool = False
    not_relevant: str = ""  # operator: not relevant (OPR-NOTAM-002) - reason

    def as_row(self) -> dict:
        n = self.notam
        return {
            "id": n.notam_id or "(no id)",
            "type": {"N": "NEW", "R": "REPLACE", "C": "CANCEL"}.get(n.notam_type, n.notam_type),
            "q_code": n.q_code,
            "category": n.category.value,
            "confidence": n.confidence,
            "validity": n.validity_text(),
            "activity": self.activity.value,
            "activity_reason": self.activity_reason,
            "interpretation": n.interpretation,
            "status": self.status.value,
            "note": self.note,
            "handled_by": self.handled_by,
            "manual_review": n.requires_manual_review,
            "review_reasons": list(n.review_reasons),
            "raw": n.raw,
            "not_relevant": self.not_relevant,
        }


@dataclass
class NotamEffects:
    items: list[NotamItem] = field(default_factory=list)
    aerodrome_closed: list[Notam] = field(default_factory=list)
    aerodrome_possibly_closed: list[Notam] = field(default_factory=list)
    hours_notams: list[Notam] = field(default_factory=list)
    closed_runways: dict[str, list[Notam]] = field(default_factory=dict)
    possibly_closed_runways: dict[str, list[Notam]] = field(default_factory=dict)
    ils_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    ils_possibly_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)  # '*' = runway not stated
    # glide path only (localizer still radiating): ILS approaches not usable, LOC approaches remain
    gp_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    gp_possibly_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    navaids_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    navaids_possibly_unserviceable: dict[str, list[Notam]] = field(default_factory=dict)
    approach_procedure_notams: list[Notam] = field(default_factory=list)
    rff_category: Optional[int] = None
    rff_notams: list[Notam] = field(default_factory=list)
    # landing-minima equipment (OM-A 10.1.5.2.3 / 10.1.5.2.4): runway ('*' = runway not stated) -> kind -> state
    equipment_out: dict[str, dict[str, str]] = field(default_factory=dict)
    equipment_notams: dict[str, list[Notam]] = field(default_factory=dict)  # kind -> NOTAMs

    def outages_for(self, runway: str) -> dict[str, str]:
        """kind -> 'out' | 'possible' for one runway; NOTAMs without a runway count as 'possible' everywhere."""
        out = {k: "possible" for k in self.equipment_out.get("*", {})}
        out.update(self.equipment_out.get(runway, {}))
        return out


def _add(d: dict[str, list[Notam]], key: str, n: Notam) -> None:
    d.setdefault(key, []).append(n)


_OUT_WORDS = re.compile(r"\b" + OUT_WORDS + r"\b")
_MINIMA_LIGHTS = re.compile(r"\b" + MINIMA_LIGHTS + r"\b")
_GP = re.compile(r"\b(GP|GS|GLIDE\s?PATH|GLIDE\s?SLOPE)\b")
_LOC = re.compile(r"\b(LOC|LLZ|LOCALI[SZ]ER)\b")


def glide_path_only(n: Notam) -> bool:
    """ILS NOTAM about the glide path only: Q-code subject IG, or (without a Q-code) the text names the glide path
    and not the localizer. With any other ILS Q-code the whole ILS is taken as unserviceable (conservative)."""
    subj = n.q_code[1:3].upper() if len(n.q_code) >= 3 else ""
    if subj:
        return subj == "IG"
    text = (n.text or n.raw).upper()
    return bool(_GP.search(text)) and not _LOC.search(text)


def names_minima_light(n: Notam) -> bool:
    """The NOTAM is about a light the OM-A landing minima depend on (ALS / HIRL / REIL / RCL / TDZL)."""
    subj = n.q_code[1:3].upper() if len(n.q_code) >= 3 else ""
    return subj in ("LA", "LH", "LE", "LI", "LC", "LZ") or bool(_MINIMA_LIGHTS.search((n.text or n.raw).upper()))


# 'OPERATIONAL' alone means restored - but not in 'NOT OPERATIONAL' / 'NON OPERATIONAL' (audit 2026-11-20)
_RESTORED = re.compile(r"\b(RESTORED|RESUMED|(?<!NOT )(?<!NON )(?<!NON-)OPERATIONAL|AVBL AGAIN|BACK IN SERVICE)\b")
EQUIPMENT_PATTERNS = {
    "ALS": (("LA",), re.compile(r"\b(ALS|APCH\s+LGT\w*|APPROACH\s+LIGHT\w*|SSALSR|SSALR|MALSR|MALSF|MALS|ALSF\d?|"
                                 r"SALS|SALSF|ODALS|CALVERT|HIALS)\b")),
    "HIRL": (("LH", "LE"), re.compile(r"\b(HIRL|MIRL|RWY\s+EDGE\s+LGT\w*|EDGE\s+LGT\w*|RUNWAY\s+EDGE\s+LIGHT\w*)\b")),
    "REIL": (("LI",), re.compile(r"\b(REIL|RWY\s+END\s+ID\w*|RUNWAY\s+END\s+IDENTIFIER)\b")),
    "RCL": (("LC",), re.compile(r"\b(RCLL?|CL\s+LGT\w*|CENTRE\s?LINE\s+LGT\w*|CENTER\s?LINE\s+LGT\w*|"
                                 r"CENTRE\s?LINE\s+LIGHT\w*|CENTERLINE\s+LIGHT\w*)\b")),
    "TDZL": (("LZ",), re.compile(r"\b(TDZL|TDZ\s+LGT\w*|TOUCHDOWN\s+ZONE\s+LGT\w*|TOUCHDOWN\s+ZONE\s+LIGHT\w*)\b")),
    "OM": (("IO",), re.compile(r"\b(OM|OUTER\s+MARKER)\b")),
    "MM": (("IM",), re.compile(r"\b(MM|MIDDLE\s+MARKER)\b")),
    "RVR": ((), re.compile(r"\bRVR\b")),
}


_OPERATIONAL = re.compile(r"\b(RWY|RUNWAY|TWY CLSD|TORA|TODA|ASDA|LDA|ILS|LOC|LLZ|GP|GS|VOR|DME|NDB|APCH|APPROACH|"
                          r"IAP|RNAV|RNP|MINIMA|MNM|RFF|FIRE|CAT\s*\d|HR|HOURS|HOURS OF SER|CLSD|CLOSED|PCN|PCR|"
                          r"OBST|CRANE|AD CLSD|SID|STAR|FUEL|JET|PPR|SLOT|CUSTOMS|IMMIGRATION|DE-?ICING|ATC|TWR|"
                          r"NOT AVBL|U/S|UNSERVICEABLE)\b")
_CONTACT = re.compile(r"\b(TEL|PHONE|TELEPHONE|FAX|E-?MAIL|EMAIL|WEBSITE|HANDLING AGENT|CONTACT)\b")
_AMEND_PUB = re.compile(r"^\s*AMEND\s+(PUBLICATIONS?|PUB|AIP)\b")
_MOVEMENT = re.compile(r"^\s*(TWY|TWYS|TAXIWAYS?|TAXILANE|TXL|APRON|APN|STAND|STANDS|RAMP|PARKING|PRKG|HELIPAD)\b")
_PAPI = re.compile(r"\b(PAPI|APAPI|VASI|VASIS)\b")
_COPTER = re.compile(r"\bCOPTER\b")
# an operational effect stated in the text: then the NOTAM keeps its normal handling / review
_OBST_EFFECT = re.compile(r"\b(RWY\s*\d{2}[LCR]?(/\d{2}[LCR]?)?\s+(IS\s+)?(CLSD|CLOSED)|THR|THRESHOLD|DISPLACED|TORA|TODA|"
                          r"ASDA|LDA|DECLARED|APCH|APPROACH|IAP|SID|STAR|ODP|PROC\w*|MINIMA|MNM|MDA|DA|DH|MDH|OCA|"
                          r"OCH|GLIDE|GP|PAPI|NA)\b")
_NO_PENALTY_EQUIP = re.compile(r"\b(RLLS|LEAD[- ]?IN\s+LI?GH?TS?|LEAD[- ]?IN\s+LGT\w*|IM|INNER\s+MARKER)\b")
# FAA approach procedure NOTAM: 'IAP <AIRPORT>, <CITY>. ILS OR LOC RWY 13L, AMDT 18D... RNAV (GPS) RWY 31R, ...'
_IAP_HEAD = re.compile(r"^\s*(?:[A-Z]{3,4}\s+)?IAP\b")
_IAP_APCH = re.compile(r"\b((?:ILS|LOC|LDA|SDF|RNAV|RNP|GPS|GLS|VOR|NDB|TACAN)[A-Z0-9 /()-]*?)\s+RWY\s+(\d{1,2}[LCR]?)\b")
_FAMILIES = (("ILS", "LOC", "LLZ", "LDA", "SDF", "GLS"), ("RNAV", "RNP", "GPS", "GNSS", "LPV", "LNAV", "VNAV"),
             ("VOR", "TACAN"), ("NDB",))


def _family(kind: str) -> set:
    k = kind.upper()
    return {i for i, fam in enumerate(_FAMILIES) if any(re.search(rf"\b{f}\b", k) for f in fam)}


def iap_approaches(text: str) -> list[tuple[set, str]]:
    """Approaches named by an FAA 'IAP' NOTAM: [(families, runway '04R')]; [] when it is not an IAP NOTAM or no
    approach could be read (then it stays for review - SYS-002)."""
    t = " ".join(text.upper().split())
    if not _IAP_HEAD.match(t) or "COPTER" in t:
        return []
    out = []
    for kind, rwy in _IAP_APCH.findall(t):
        fam = _family(kind)
        if fam:
            out.append((fam, rwy.zfill(3) if rwy[-1] in "LCR" else rwy.zfill(2)))
    return out


def iap_concerns(text: str, used: list[tuple[str, str]]) -> Optional[bool]:
    """Does this IAP NOTAM concern one of the approaches used for the minima (approach type, runway)?
    True / False, or None when it cannot be decided (not an IAP NOTAM, approaches not read, nothing used)."""
    named = iap_approaches(text)
    if not named or not used:
        return None
    for typ, rwy in used:
        r = (rwy or "").upper()
        r = r.zfill(3) if r and r[-1] in "LCR" else r.zfill(2)
        fam = _family(typ)
        if any(rw == r and (f & fam) for f, rw in named):
            return True
    return False
# FAA departure procedure NOTAMs: 'SID ...', 'ODP ...', 'DP ...', '... TAKEOFF MINIMUMS AND (OBSTACLE) DEPARTURE ...'
_DEP_PROC = re.compile(r"^\s*(?:[A-Z]{3,4}\s+)?(SID|ODP|DP)\b|^\s*(?:[A-Z]{3,4}\s+)?\S.*\bTAKE-?OFF\s+MINIMUMS\b")


def operator_not_relevant(n: Notam, cfg: Optional[dict]) -> str:
    """Reason why a NOTAM is not relevant for this operator (OPR-NOTAM-002), or '' (relevant / not decided)."""
    if not cfg:
        return ""
    text = " ".join((n.text or n.raw).upper().split())
    others = [t for t in (cfg.get("other_fuel_tokens") or []) if re.search(rf"\b{re.escape(t)}\b", text)]
    jets = [t for t in (cfg.get("jet_fuel_tokens") or []) if re.search(rf"\b{re.escape(t)}\b", text)]
    if others and not jets:
        return f"fuel NOTAM about {', '.join(others)} only - fleet uses {cfg.get('fleet_fuel', 'JET A-1')}"
    if cfg.get("taxiway_apron_not_relevant") and (n.category == NotamCategory.TAXIWAY or _MOVEMENT.match(text)):
        return "taxiway / apron / stand"
    if (cfg.get("non_minima_lights_not_relevant") and n.category == NotamCategory.LIGHTING
            and not equipment_outages(n) and not _PAPI.search(text) and not names_minima_light(n)):
        return "lights not used for landing minima"
    # operator 2026-12-25: helicopter-only procedures; departure procedures away from the departure airport
    if cfg.get("copter_procedures_not_relevant") and _COPTER.search(text):
        return "helicopter (COPTER) procedure"
    if (cfg.get("departure_procedures_only_at_departure") and cfg.get("airport_role")
            and cfg["airport_role"] != "DEPARTURE" and _DEP_PROC.match(text)):
        return "departure procedure (SID / ODP / take-off minimums) - used only at the departure airport"
    # operator 2026-12-25: an obstacle / crane NOTAM that states no runway, distance, approach or procedure effect
    if (cfg.get("obstacles_info_unless_operational") and n.category == NotamCategory.OBSTACLE
            and not _OBST_EFFECT.search(text)):
        return "obstacle / crane - no runway, declared distance, approach or procedure effect stated"
    # operator 2026-12-25 (Q58): equipment the OM-A landing-minima penalty table does not list (RLLS lead-in lights,
    # inner marker) - checked against that table: no penalty = no effect on the minima
    if (cfg.get("no_penalty_equipment_no_effect") and _NO_PENALTY_EQUIP.search(text) and _OUT_WORDS.search(text)
            and not equipment_outages(n) and not _OBST_EFFECT.search(_NO_PENALTY_EQUIP.sub("", text))
            and n.category in (NotamCategory.LIGHTING, NotamCategory.APPROACH_AID, NotamCategory.RUNWAY_OTHER)):
        return "no OM-A landing-minima penalty for this equipment (RLLS / inner marker) - no effect on the minima"
    if cfg.get("publication_contact_not_relevant") and not _OPERATIONAL.search(text):
        if _AMEND_PUB.search(text):
            return "publication amendment (services / contacts)"
        if _CONTACT.search(text):
            return "contact details (telephone / fax / e-mail / handling)"
    return ""


_PROCEDURE_NOTAM = re.compile(r"^\s*(?:[A-Z]{3,4}\s+)?(IAP|SID|STAR|ODP|DP)\b")
_CHART_NOTE = re.compile(r"\b(FOR|WHEN|WITH|IF)\s+(INOPERATIVE|INOP|U/S|OUT OF SERVICE|NOT AVBL)\b|"
                         r"\bWHEN\b[^.]{0,40}\b(INOP|INOPERATIVE|U/S|OUT OF SERVICE)\b")


def equipment_outages(n: Notam) -> set[str]:
    """Landing-minima equipment reported unserviceable by a NOTAM (Q-code subject or plain-language text)."""
    text = (n.text or n.raw).upper()
    # FAA procedure / chart NOTAMs (IAP, SID, STAR, ODP) and chart notes such as 'FOR INOPERATIVE ALS, INCREASE ...'
    # or 'WHEN ALS INOP ...' describe what to do IF equipment fails - they are not an outage
    if _PROCEDURE_NOTAM.match(text) or _CHART_NOTE.search(text):
        return set()
    cond = n.q_code[3:5].upper() if len(n.q_code) >= 5 else ""
    subj = n.q_code[1:3].upper() if len(n.q_code) >= 3 else ""
    outage = cond in ("AS", "AU", "AW") or bool(_OUT_WORDS.search(text))
    if not outage or _RESTORED.search(text):
        return set()
    kinds = set()
    for kind, (subjects, pattern) in EQUIPMENT_PATTERNS.items():
        if subj in subjects or pattern.search(text):
            kinds.add(kind)
    return kinds


def analyze_notams(notams: list[Notam], icao: str, start: datetime, end: datetime,
                   informational_categories: Optional[list[str]] = None,
                   operator_relevance: Optional[dict] = None) -> NotamEffects:
    info_cats = set(informational_categories or [])
    eff = NotamEffects()
    superseding = {n.referenced_id: n for n in notams if (n.is_cancellation or n.is_replacement) and n.referenced_id}

    for n in notams:
        if n.notam_id and n.notam_id in superseding:
            by = superseding[n.notam_id]
            verb = "cancelled" if by.is_cancellation else "replaced"
            eff.items.append(NotamItem(n, Activity.INACTIVE, f"{verb} by {by.notam_id}", Status.VALID,
                                       f"Superseded: {verb} by {by.notam_id}.", superseded=True))
            continue
        if n.is_cancellation:
            eff.items.append(NotamItem(n, Activity.INACTIVE, "cancellation message", Status.VALID,
                                       n.interpretation))
            continue
        if n.locations and not n.applies_to(icao):
            eff.items.append(NotamItem(n, Activity.POSSIBLE, "location mismatch", Status.CONDITIONAL,
                                       f"NOTAM location {' '.join(n.locations)} does not match {icao} - "
                                       "check that it was entered for the correct airport."))
            continue

        act, reason = n.activity(start, end)
        if act == Activity.INACTIVE:
            eff.items.append(NotamItem(n, act, reason, Status.VALID, "Not in force during the assessed period."))
            continue

        possible = act == Activity.POSSIBLE
        cat = n.category
        why_not = operator_not_relevant(n, operator_relevance)
        if why_not:  # operator decision OPR-NOTAM-002: no effect, not listed for review
            item = NotamItem(n, act, reason, Status.VALID, f"Not relevant for the operator: {why_not} "
                             "(OPR-NOTAM-002).")
            item.not_relevant = why_not
            eff.items.append(item)
            continue
        if cat == NotamCategory.AERODROME_CLOSURE:
            (eff.aerodrome_possibly_closed if possible else eff.aerodrome_closed).append(n)
        elif cat == NotamCategory.AERODROME_HOURS:
            eff.hours_notams.append(n)
        elif cat == NotamCategory.RUNWAY_CLOSURE:
            for r in n.runways:
                _add(eff.possibly_closed_runways if possible else eff.closed_runways, r, n)
        elif cat == NotamCategory.ILS_OUTAGE:
            if glide_path_only(n):
                for r in (n.runways or ["*"]):
                    _add(eff.gp_possibly_unserviceable if (possible or r == "*") else eff.gp_unserviceable, r, n)
            elif n.runways:
                for r in n.runways:
                    _add(eff.ils_possibly_unserviceable if possible else eff.ils_unserviceable, r, n)
            else:  # runway not stated: every ILS / LOC approach is possibly affected
                _add(eff.ils_possibly_unserviceable, "*", n)
        elif cat == NotamCategory.NAVAID_OUTAGE:
            for ident in n.navaids:
                _add(eff.navaids_possibly_unserviceable if possible else eff.navaids_unserviceable, ident, n)
        elif cat == NotamCategory.RFF:
            eff.rff_notams.append(n)
            if n.rff_category is not None and not possible:
                eff.rff_category = n.rff_category if eff.rff_category is None else min(eff.rff_category,
                                                                                         n.rff_category)
        elif cat in (NotamCategory.APPROACH_PROCEDURE, NotamCategory.MINIMA_CHANGE):
            eff.approach_procedure_notams.append(n)

        handled = HANDLED_BY.get(cat, "")
        if cat == NotamCategory.ILS_OUTAGE and not n.runways:
            handled = ""  # no runway stated: not decided automatically - listed for review (SYS-002)
        kinds = equipment_outages(n) if cat in (NotamCategory.LIGHTING, NotamCategory.APPROACH_AID) else set()
        if kinds:
            for rwy in (n.runways or ["*"]):
                slot = eff.equipment_out.setdefault(rwy, {})
                for k in kinds:
                    if slot.get(k) != "out":
                        slot[k] = "possible" if (possible or rwy == "*") else "out"
            for k in kinds:
                eff.equipment_notams.setdefault(k, []).append(n)
            handled = "Approach availability (OM-A landing-minima equipment penalties)"
        if n.requires_manual_review:
            # not handled automatically (e.g. no runway recognised): it must reach the dispatcher (SYS-002)
            status, handled = Status.CONDITIONAL, ""
            note = "MANUAL REVIEW REQUIRED: " + "; ".join(n.review_reasons)
        elif handled:
            status = Status.VALID
            note = f"Operational effect evaluated under '{handled}'."
        elif cat.name in info_cats:
            status = Status.VALID
            note = "Informational (category configured as informational in DEMO-NOTAM-001)."
        elif cat == NotamCategory.NAVAID_OUTAGE:
            status = Status.CONDITIONAL
            note = ("Navaid outage: not matched to an approach automatically - check that the planned approach "
                    "does not need this navaid.")
        elif cat == NotamCategory.ILS_OUTAGE:
            status = Status.CONDITIONAL
            note = "ILS outage without a runway: check which approach is affected."
        else:
            status = Status.CONDITIONAL
            note = "Active restriction without a dedicated automatic check - review operational impact."
        if possible and status == Status.VALID and not handled:
            status = Status.CONDITIONAL
            note += f" Activity uncertain: {reason}."
        eff.items.append(NotamItem(n, act, reason, status, note, handled_by=handled))
    return eff
