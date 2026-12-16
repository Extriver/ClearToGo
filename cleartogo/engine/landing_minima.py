"""Landing-minima layer: published minima -> OM-A company floors -> equipment penalties.

Calculation order (operator decision 2026-11-16, register Q23-Q26):
  1. published minimum (Jeppesen entry or airport database), with its own unit / VIS-RVR kind
  2. OM-A lowest minima ("higher of" published and OM-A, per element):
       NPA   - OMA-10.1.5.2.3-01: lowest MDH per navaid; lowest MDH / visibility / RVR per facility class
       CAT I - OMA-10.1.5.2.4-01: DH 200 ft; RVR / visibility per facility class (+135 m RVR / +200 m VIS per
               complete 50 ft of DH above 200 ft)
  3. equipment penalties from the pasted NOTAMs (full amount of "up to" values, operator decision)
  = adjusted LANDING minimum. Planning increments (alternate tables, EDTO) are added to it afterwards by minima.py.

Every step is recorded with its rule reference. Where the OM-A does not define a case (combination of penalties,
Note 4 together with a +50 ft penalty, equipment without a listed penalty), the step is flagged for review
(CONDITIONAL) - never silently combined.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Optional

from ..core.enums import Status
from ..core.models import Approach
from . import region_rules

R_NPA = "OMA-10.1.5.2.3-01"
R_CAT1 = "OMA-10.1.5.2.4-01"

CLASS_NAMES = {"FULL": "full facilities (ALS 720 m or more)", "INTERMEDIATE": "intermediate facilities (ALS 420-719 m)",
               "BASIC": "basic facilities (ALS less than 420 m)", "NIL": "nil approach light facilities"}


@dataclass
class CalcStep:
    layer: str  # PUBLISHED / OM-A FLOOR / EQUIPMENT / PLANNING / EDTO / NOTE
    text: str
    ref: str = ""
    height_ft: Optional[int] = None  # value after this step
    vis_m: Optional[int] = None
    eq: str = ""  # EQUIPMENT steps: the outage kind (ALS, HIRL, OM, RVR...) - links the penalty to its NOTAM(s)


@dataclass
class LandingMinima:
    approach: Approach  # adjusted copy (minimum_height_ft / minimum_visibility_m = landing minimum)
    steps: list[CalcStep] = field(default_factory=list)
    status: Status = Status.VALID  # CONDITIONAL / UNKNOWN when a step could not be determined
    reasons: list[str] = field(default_factory=list)


def navaid_of(approach_type: str) -> str:
    t = approach_type.upper().replace(" ", "")
    if t in ("LOC", "LLZ", "LOCALIZER"):
        return "LLZ"
    if t in ("VOR/DME", "VORDME"):
        return "VOR/DME"
    if t == "VOR":
        return "VOR"
    if t == "NDB" or t.startswith("NDB"):
        return "NDB"
    if t == "LDA":
        return "LDA"
    return ""  # RNAV / RNP / GNSS / SRA ...: no navaid-specific value in the OM-A


def _kind_label(kind: str) -> str:
    return {"RVR": "RVR", "VIS": "visibility"}.get(kind, "visibility/RVR")


def compute_landing_minima(ap: Approach, aircraft_cat: str, outages: dict[str, str], rules,
                           family: str = "", region: str = "") -> LandingMinima:
    """``outages``: equipment kind -> 'out' | 'possible' for the approach runway (ALS, HIRL, REIL, RCL, TDZL, OM,
    MM, RVR). ``family``: the aircraft's OM-A family (CAT II/III: the approved minima of the Ops Specs apply).
    ``region``: USA / CANADA - the operator's sheet (OPR-USCAN-001) replaces the OM-A CAT I table and adds its
    CAT II / III values. Returns the adjusted approach and the calculation record."""
    res = LandingMinima(replace(ap))
    h, v = ap.minimum_height_ft, ap.minimum_visibility_m
    kind = ap.vis_kind
    pub = f"{'DH' if ap.category in ('CAT I', 'CAT II', 'CAT III') else 'MDH'} {h} ft, " \
          f"{ap.vis_text or f'{_kind_label(kind)} {v} m'}"
    res.steps.append(CalcStep("PUBLISHED", f"{ap.label}: {pub}" + (f" ({ap.source})" if ap.source else ""),
                              "", h, v))
    if h is None or v is None:
        return res
    cls = (ap.approach_lighting or "").upper()
    sheet_cat1 = ap.category == "CAT I" and region_rules.value(rules, region, "cat1") is not None
    if ap.category in ("NPA", "CAT I") and cls not in CLASS_NAMES and not sheet_cat1:
        # operator 2026-11-18 (OPR-LGT-001): lights present and serviceable unless a NOTAM says otherwise
        cls = str(rules.param("OPR-LGT-001", "unknown_facility_class", "BASIC") or "BASIC").upper()
        if cls not in CLASS_NAMES:
            cls = "BASIC"
        res.steps.append(CalcStep("NOTE", f"Approach lighting not entered - {CLASS_NAMES[cls]} assumed "
                                          "(lights serviceable unless NOTAM, OPR-LGT-001).", "OPR-LGT-001", h, v))
    if ap.category in ("NPA", "CAT I") and not aircraft_cat and not sheet_cat1:
        _flag(res, "Aircraft approach category not recorded - OM-A lowest minima (10.1.5.2.3 / 10.1.5.2.4) cannot be "
                   "selected. Enter the category in the aircraft type.", Status.UNKNOWN)
        return res
    if ap.category == "NPA":
        h, v = _npa(res, ap, aircraft_cat, cls, kind, h, v, outages, rules)
    elif sheet_cat1:
        h, v = _cat1_region(res, ap, region, kind, h, v, outages, rules)
    elif ap.category == "CAT I":
        h, v = _cat1(res, ap, aircraft_cat, cls, kind, h, v, outages, rules)
    elif ap.category in ("CAT II", "CAT III"):
        h, v = _lvo_approval(res, ap, family, h, v, rules)
        h, v = _cat23_region(res, ap, region, h, v, rules)
        res.steps.append(CalcStep("NOTE", f"{ap.category}: ground / airborne equipment requirements (OM-A "
                                          "10.1.5.2.6 / 10.1.5.2.7) are not evaluated automatically.", "", h, v))
    res.approach.minimum_height_ft, res.approach.minimum_visibility_m = h, v
    if (h, v) != (ap.minimum_height_ft, ap.minimum_visibility_m):
        res.steps.append(CalcStep("LANDING", f"Adjusted landing minimum: {h} ft / {_kind_label(kind)} {v} m",
                                  "", h, v))
    return res


def _floor(res: LandingMinima, what: str, cur: int, floor: Optional[int], text: str, ref: str, h: int, v: int,
           unit: str) -> int:
    if floor is None:
        return cur
    if floor > cur:
        res.steps.append(CalcStep("OM-A FLOOR", f"{what} raised {cur} -> {floor} {unit}: {text}", ref,
                                  floor if what.startswith(("MDH", "DH")) else h,
                                  floor if not what.startswith(("MDH", "DH")) else v))
        return floor
    res.steps.append(CalcStep("OM-A FLOOR", f"{what} {cur} {unit} not below OM-A lowest {floor} {unit} ({text}).", ref,
                              h, v))
    return cur


R_OPSPEC = "OMA-2.3.1-01"


def _lvo_approval(res, ap, family, h, v, rules):
    """CAT II / CAT III: never below the minima the Operations Specifications approve for the aircraft family
    (OM-A 2.3.1: CAT II and CAT IIIA RVR / DH) - the higher of published and approved, per element."""
    spec = rules.param(R_OPSPEC, family) if family else None
    if not isinstance(spec, dict):
        return h, v
    key, name = ("cat2", "CAT II") if ap.category == "CAT II" else ("cat3a", "CAT IIIA")
    appr = spec.get(key)
    dh, rvr = (appr.get("dh_ft"), appr.get("rvr_m")) if isinstance(appr, dict) else (None, None)
    if dh is None or rvr is None:
        _flag(res, f"{family}: the approved {name} minima (DH / RVR) are not in the OM-A rules (Operations "
                   "Specifications 2.3.1) - check the approval before using this approach.")
        return h, v
    h = _floor(res, "DH", h, int(dh), f"{family} {name} approval (Ops Specs)", R_OPSPEC, h, v, "ft")
    v = _floor(res, "RVR", v, int(rvr), f"{family} {name} approval (Ops Specs)", R_OPSPEC, h, v, "m")
    return h, v


def _flag(res: LandingMinima, text: str, status: Status = Status.CONDITIONAL) -> None:
    res.reasons.append(text)
    res.status = status if res.status == Status.VALID or status == Status.UNKNOWN else res.status
    res.steps.append(CalcStep("REVIEW", text))


def _npa(res, ap, cat, cls, kind, h, v, outages, rules):
    p = lambda k, d=None: rules.param(R_NPA, k, d)  # noqa: E731
    rules.get(R_NPA)
    nav = navaid_of(ap.approach_type)
    lowest = (p("lowest_mdh_by_navaid") or {}).get(nav)
    if lowest is not None:
        h = _floor(res, "MDH", h, lowest, f"lowest MDH for {nav}", R_NPA, h, v, "ft")
    elif nav == "" or nav == "LDA":
        res.steps.append(CalcStep("NOTE", f"No OM-A lowest MDH listed for {ap.approach_type} (10.1.5.2.3 lists "
                                          "LLZ, VOR, VOR/DME, NDB).", R_NPA, h, v))
    row = ((p("class_minima") or {}).get(cat) or {}).get(cls)
    if cls == "NIL" or row is None:
        _flag(res, f"OM-A non-precision minimum values not defined for {CLASS_NAMES.get(cls, cls)} / category {cat} "
                   "(10.1.5.2.3) - review.")
    else:
        mdh_min, vis_min, rvr_min = row
        h = _floor(res, "MDH", h, mdh_min, f"category {cat}, {CLASS_NAMES[cls]}", R_NPA, h, v, "ft")
        v = _floor(res, _kind_label(kind), v, rvr_min if kind == "RVR" else vis_min,
                   f"category {cat}, {CLASS_NAMES[cls]}", R_NPA, h, v, "m")
    if nav == "NDB":
        v = _floor(res, _kind_label(kind), v, p("ndb_min_vis_m"), "NDB lowest authorised visibility (note 4)",
                   R_NPA, h, v, "m")
    if nav == "LLZ" and ap.faf_mm:
        v = _floor(res, _kind_label(kind), v, p("loc_faf_mm_min_vis_m"),
                   "LOC with FAF and MM, lowest authorised visibility (note 5)", R_NPA, h, v, "m")
    pen = p("penalties") or {}
    applied = []
    for eq, key, notes in (("ALS", "ALS", "notes 1 / 2"), ("HIRL", "HIRL_REIL", "note 3"),
                           ("REIL", "HIRL_REIL", "note 3")):
        state = outages.get(eq)
        if not state:
            continue
        if key == "HIRL_REIL" and "HIRL_REIL" in [k for k, _ in applied]:
            continue  # HIRL or REIL: one penalty
        add = (pen.get(key) or {}).get(nav)
        if add is None:
            _flag(res, f"{eq} inoperative{' (possibly)' if state == 'possible' else ''}: no OM-A penalty listed for "
                       f"{ap.approach_type} approaches (10.1.5.2.3 {notes}) - review.")
            continue
        applied.append((key, add))
        v += add
        res.steps.append(CalcStep("EQUIPMENT", f"{eq} inoperative{' (possibly in force)' if state == 'possible' else ''}"
                                               f" - {ap.approach_type} approach: +{add} m ({notes})", R_NPA, h, v, eq=eq))
        if state == "possible":
            _flag(res, f"{eq} outage possibly in force - penalty applied, confirm the NOTAM.")
    if len(applied) > 1:
        _flag(res, "Several equipment penalties on one approach: combination not defined in the OM-A - added "
                   "together (conservative), review.")
    return h, v


def _cat1(res, ap, cat, cls, kind, h, v, outages, rules):
    p = lambda k, d=None: rules.param(R_CAT1, k, d)  # noqa: E731
    rules.get(R_CAT1)
    tbl_cats = p("table_categories") or ["C"]
    if cat not in tbl_cats:
        _flag(res, f"OM-A CAT I minimum values are given for category {', '.join(tbl_cats)} only (10.1.5.2.4) - "
                   f"not defined for category {cat}.", Status.UNKNOWN)
        return h, v
    if cls == "NIL" or cls not in (p("rvr_m") or {}):
        _flag(res, f"OM-A CAT I minimum values not defined for {CLASS_NAMES.get(cls, cls)} (10.1.5.2.4) - review.",
              Status.UNKNOWN)
        return h, v
    dh_min = p("dh_min_ft", 200)
    if dh_min is None:  # value left empty in the rules file: never guessed
        _flag(res, "OM-A lowest CAT I DH is not in the OM-A rules (10.1.5.2.4) - review.", Status.UNKNOWN)
        return h, v
    h = _floor(res, "DH", h, dh_min, "lowest CAT I DH", R_CAT1, h, v, "ft")
    per = p("per_50ft") or {}
    steps50 = max(0, (h - dh_min) // 50)  # complete 50 ft increments (note 4)
    base = (p("rvr_m") if kind == "RVR" else p("vis_m")) or {}
    inc = per.get("rvr_m" if kind == "RVR" else "vis_m")
    if inc is None:  # an OM-A without a per-50-ft increment (rules file value left empty)
        if steps50 and p("note4_apply", True):
            _flag(res, f"OM-A increase per 50 ft of DH above the lowest DH is applied but its value is not in the "
                       f"OM-A rules (10.1.5.2.4) - DH {h} ft, review.", Status.UNKNOWN)
        steps50, inc = 0, 0
    if steps50 and not p("note4_apply", True):
        # operator 2026-11-18 (register Q32 open): note 4 not applied until the partial-step question is decided -
        # the result is below the OM-A text, so it is flagged for review on every approach it affects
        _flag(res, f"OM-A note 4 (+{inc} m per 50 ft of DH above {dh_min} ft) not applied - operator decision pending "
                   f"(register Q32). DH {h} ft: note 4 would add at least +{steps50 * inc} m.")
        steps50 = 0
    floor_v = base.get(cls)
    txt = f"{CLASS_NAMES[cls]}" + (f", DH {h} ft = {steps50} x 50 ft above {dh_min} ft -> +{steps50 * inc} m (note 4)"
                                   if steps50 else "")
    v = _floor(res, _kind_label(kind), v, floor_v + steps50 * inc if floor_v is not None else None, txt, R_CAT1, h, v,
               "m")
    pen = p("penalties") or {}
    up = p("up_to")  # the OM-A wording for 'up to' penalties: the full amount is applied (conservative)
    up_to = ("'up to' applied in full" + (f" - OM-A: {up}" if up and str(up).lower() not in
                                          ("full_amount", "full amount") else ""))
    applied, dh_added = [], False
    for eq, key, note in (("OM", "OM_MM", "note 5"), ("MM", "OM_MM", "note 5"), ("ALS", "ALS", "note 6"),
                          ("HIRL", "LIGHTS", "note 7"), ("RCL", "LIGHTS", "note 7"), ("TDZL", "LIGHTS", "note 7"),
                          ("RVR", "RVR_NA", "note 8")):
        state = outages.get(eq)
        if not state or key in [k for k, _ in applied]:
            continue
        row = pen.get(key) or {}
        add_ft, add_m = row.get("ft", 0), row.get("m", 0)
        if add_ft is None or add_m is None:  # value left empty in the rules file: never guessed
            _flag(res, f"{eq} {'not available' if eq == 'RVR' else 'inoperative'}: the OM-A penalty ({note}) is not "
                       "in the OM-A rules (10.1.5.2.4) - minima cannot be determined, review.", Status.UNKNOWN)
            continue
        applied.append((key, add_m))
        h += add_ft
        v += add_m
        dh_added |= add_ft > 0
        what = f"+{add_ft} ft HAT and +{add_m} m" if add_ft else f"+{add_m} m"
        res.steps.append(CalcStep("EQUIPMENT", f"{eq} {'not available' if eq == 'RVR' else 'inoperative'}"
                                               f"{' (possibly in force)' if state == 'possible' else ''}: {what} "
                                               f"({note}; {up_to})", R_CAT1, h, v, eq=eq))
        if state == "possible":
            _flag(res, f"{eq} outage possibly in force - penalty applied, confirm the NOTAM.")
    if dh_added:
        incs = " / ".join(f"+{per[k]} m {n}" for k, n in (("rvr_m", "RVR"), ("vis_m", "visibility"))
                          if per.get(k) is not None)
        _flag(res, f"DH increased by an equipment penalty: whether note 4 ({incs or 'increase'} per 50 ft) "
                   "also applies is not defined in the OM-A - not added, review.")
    if len(applied) > 1:
        _flag(res, "Several equipment penalties on one approach: combination not defined in the OM-A - added "
                   "together (conservative), review.")
    return h, v


def _cat1_region(res, ap, region, kind, h, v, outages, rules):
    """USA / Canada (operator sheet, OPR-USCAN-001): CAT I lowest values 1/2 SM or RVR 1800 ft. The OM-A 10.1.5.2.4
    facility table, note 4 and its equipment penalties are not used there (operator 2026-12-16)."""
    rules.get(region_rules.R_USCAN)
    c1 = region_rules.value(rules, region, "cat1") or {}
    name = region_rules.label(region)
    res.steps.append(CalcStep("NOTE", f"{region_rules.NAMES[region]} airport: CAT I per the operator sheet - OM-A "
                                      "10.1.5.2.4 (facility table, note 4, equipment penalties) not used.",
                              region_rules.R_USCAN, h, v))
    if kind == "RVR" and c1.get("rvr_ft") is not None:
        v = _floor(res, "RVR", v, region_rules.ft_m(c1["rvr_ft"]), f"CAT I RVR {c1['rvr_ft']} ft - {name}",
                   region_rules.R_USCAN, h, v, "m")
    elif c1.get("vis_sm") is not None:
        v = _floor(res, _kind_label(kind), v, region_rules.sm_m(c1["vis_sm"]),
                   f"CAT I visibility {c1['vis_sm']:g} SM - {name}", region_rules.R_USCAN, h, v, "m")
    out = sorted(k for k in outages if k in ("OM", "MM", "ALS", "HIRL", "RCL", "TDZL", "RVR"))
    if out:
        _flag(res, f"{', '.join(out)} {'not available' if out == ['RVR'] else 'inoperative'} (NOTAM): the OM-A "
                   "10.1.5.2.4 penalties are not used at USA / Canada airports - use the chart minima for the "
                   "inoperative equipment (enter them as the approach minimum), review.")
    return h, v


def _cat23_region(res, ap, region, h, v, rules):
    """USA / Canada (operator sheet): CAT II / CAT III lowest RVR, and the RVR notes (all RVRs controlling...)."""
    s = region_rules.sheet(rules, region)
    if not s:
        return h, v
    rules.get(region_rules.R_USCAN)
    name = region_rules.label(region)
    ft = s.get("cat2_rvr_ft" if ap.category == "CAT II" else "cat3_rvr_ft")
    if isinstance(ft, (int, float)) and not isinstance(ft, bool):
        v = _floor(res, "RVR", v, region_rules.ft_m(ft), f"{ap.category} RVR {ft:g} ft - {name}",
                   region_rules.R_USCAN, h, v, "m")
    for n in s.get("notes") or []:
        if str(n).upper().startswith(ap.category.upper()):
            res.steps.append(CalcStep("NOTE", f"{region_rules.NAMES[region]}: {n}", region_rules.R_USCAN, h, v))
    return h, v
