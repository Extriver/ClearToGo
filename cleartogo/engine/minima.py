"""Planning minima per OM-A Rev 41 (10.1.5.2.1, 10.1.5.2.10, 10.1.5.4).

``planning_options`` returns every planning-minima option that the OM-A allows
for an airport in a given role. The weather check evaluates the forecast
against each option and keeps the most favourable result, because the
dispatcher may plan any suitable approach.

Rules used:
  OMA-10.1.5.4-02  destination minima (ceiling >= MDH for NPA/circling; USA/Canada also DH)
  OMA-10.1.5.4-03  CAAI destination-alternate table
  OMA-10.1.5.4-04  USA alternate table
  OMA-10.1.5.4-05  Canada alternate table
  OMA-10.1.5.2.1-01 circling policy (MDH >= 1000 ft, ceiling MDH + 500, visibility 5000 m)
  OMA-10.1.5.2.10-01 inexperienced captain
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Optional

from ..core.enums import AirportRole
from ..core.models import Approach
from ..core.units import M_PER_SM, parse_number, to_metres
from ..rules.rule import need
from . import region_rules
from .context import AirportContext

R_DEST = "OMA-10.1.5.4-02"
R_ALT = "OMA-10.1.5.4-03"
R_USA = "OMA-10.1.5.4-04"
R_CAN = "OMA-10.1.5.4-05"
R_CIRC = "OMA-10.1.5.2.1-01"
R_INEXP = "OMA-10.1.5.2.10-01"
R_OPSPEC = "OMA-2.3.1-01"
R_TW = "OMA-10.3.18.3.4.4-02"
R_EDTO = "OMA-10.5.1.7-01"
R_CONV = "OMA-10.1.5.2.8-01"
R_LGT = "OPR-LGT-001"  # lights serviceable unless NOTAM (operator 2026-11-18 / 2026-11-21)


@dataclass
class MinimaOption:
    ceiling_ft: int  # 0 = no ceiling requirement
    vis_m: int
    description: str
    approaches: list[str] = field(default_factory=list)
    # "VIS" (compare with visibility), "RVR" (compare with reported RVR, or forecast visibility converted per
    # OM-A 10.1.5.2.8) or "" (legacy entry: unspecified - reported RVR if available, else visibility)
    vis_kind: str = ""
    rvr_factor: Optional[float] = None  # VIS -> RVR factor allowed for this option; None = conversion not allowed
    vis_note: str = ""
    # alternative RVR requirement, used only when an RVR is REPORTED (e.g. USA CAT III: 1/2 SM or RVR 1800 ft)
    rvr_alt_m: Optional[int] = None

    @property
    def vis_label(self) -> str:
        return f"{'RVR' if self.vis_kind == 'RVR' else 'visibility'} {self.vis_m} m"


@dataclass
class MinimaResult:
    purpose: str  # LANDING (destination / departure return) or ALTERNATE
    table: str
    options: list[MinimaOption] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    rule_refs: list[str] = field(default_factory=list)


def _region(ctx: AirportContext) -> str:
    return ctx.airport.region if ctx.airport else ""


def _sheet(ctx: AirportContext, res: Optional["MinimaResult"] = None) -> Optional[dict]:
    """USA / Canada operator sheet values for this airport (OPR-USCAN-001), or None."""
    s = region_rules.sheet(ctx.rules, _region(ctx))
    if s is not None and res is not None and region_rules.R_USCAN not in res.rule_refs:
        res.rule_refs.append(region_rules.R_USCAN)
    return s


def _runway_number(rwy: str) -> str:
    return "".join(ch for ch in rwy if ch.isdigit())


def _candidates(ctx: AirportContext, res: MinimaResult) -> list[Approach]:
    """Approaches the planning minima may use. At every alternate (EDTO, destination, take-off, en-route) the
    forecast wind does not remove a runway: a runway unusable only because of the weather still counts as an
    approach / NAVAID (operator 2026-12-16, register Q51 (h)); the wind check reports the wind on its own. Only the
    destination / departure use the wind-suitable runways. If NO approach runway is suitable for the wind, the wind
    still removes them (the airport cannot be used at all - never a silent pass, e.g. with reference runways where the
    wind check is at most CONDITIONAL)."""
    aps = [ap for ap in ctx.available_approaches if ap.category != "VISUAL"]
    wind = (ctx.role in (AirportRole.DESTINATION, AirportRole.DEPARTURE) or ctx.wind_ok_runways is None
            or not any(ap.runway in ctx.wind_ok_runways for ap in aps))
    # no runway data at all (published approaches only): wind suitability is unknown, not "unsuitable" - the
    # wind check reports it as not evaluated
    if wind and ctx.wind_ok_runways is not None and ctx.airport is not None and ctx.airport.runways:
        suitable = [ap for ap in aps if ap.runway in ctx.wind_ok_runways]
        dropped = sorted({ap.runway for ap in aps} - set(ctx.wind_ok_runways))
        if dropped:
            res.problems.append("Runway(s) " + ", ".join(dropped) + " not suitable (wind) - their approaches "
                                "are not used for planning minima (OM-A 10.1.5.4: only suitable runways).")
        aps = suitable
    out = []
    for ap in aps:
        if ap.minimum_height_ft is None or ap.minimum_visibility_m is None:
            res.problems.append(f"{ap.label}: minima not recorded in the airport database.")
            continue
        out.append(ap)
    return out


def _cat23_allowed(ctx: AirportContext, res: MinimaResult) -> bool:
    ac = ctx.aircraft
    if ac and ac.oma_family:
        spec = ctx.rules.param(R_OPSPEC, ac.oma_family)
        res.rule_refs.append(R_OPSPEC)
        if isinstance(spec, dict) and not spec.get("lvo_approach", False):
            if ctx.flight.crew_cat23_qualified:
                res.problems.append(f"CAT II/III not used: {ac.oma_family} has no low-visibility approach approval "
                                    "in the Operations Specifications (OM-A 2.3.1).")
            return False
    if ctx.flight.commander_inexperienced:
        res.rule_refs.append(R_INEXP)
        if not ctx.rules.param(R_INEXP, "cat23_allowed", False):
            return False
    return bool(ctx.flight.crew_cat23_qualified)


def _cat23_wind_ok(ctx: AirportContext, ap: Approach, res: MinimaResult) -> bool:
    """CAT II/III operating limitation: OM-A crosswind / tailwind limits (10.1.5.2.6/7), and the FCOM autoland
    crosswind / tailwind / headwind limits of the aircraft family. A limit left empty in the rules is not applied
    and the approach is not used (never a built-in value, SYS-001)."""
    w = ctx.runway_wind.get(ap.runway)
    if w is None:
        return True
    res.rule_refs.append(R_TW)
    us = ctx.airport is not None and ctx.airport.region == "USA"
    xw_sheet = (_sheet(ctx, res) or {}).get("cat23_max_crosswind_kt")  # USA 15 / Canada 20 kt (operator sheet)
    lims = {"XW": [xw_sheet if xw_sheet is not None else
                   ctx.rules.param(R_TW, "cat23_max_crosswind_us_kt" if us else "cat23_max_crosswind_kt", 20)],
            "TW": [ctx.rules.param(R_TW, "cat23_max_tailwind_kt", 10)], "HW": []}
    fid = f"FCOM-{ctx.aircraft.oma_family}-LIM-01" if ctx.aircraft and ctx.aircraft.oma_family else ""
    auto = ctx.rules.param(fid, "autoland") if fid else None
    if isinstance(auto, dict):
        res.rule_refs.append(fid)
        for k, key in (("XW", "crosswind_kt"), ("TW", "tailwind_kt"), ("HW", "headwind_kt")):
            if key in auto:
                lims[k].append(auto[key])
        reg = ctx.flight.registration.strip().upper()
        ar = (auto.get("crosswind_auto_rollout_kt") or {}).get(reg)
        if ar is not None:
            lims["XW"].append(ar)
            if all(x is not None and ar < x for x in lims["XW"][:-1]):
                res.problems.append(f"{reg}: CAT II/III crosswind limited to {ar} kt with automatic rollout "
                                    "(FCOM LIM-AFS-20).")
    empty = [k for k, v in lims.items() if any(x is None for x in v)]
    if empty:
        names = {"XW": "crosswind", "TW": "tailwind", "HW": "headwind"}
        res.problems.append(f"{ap.label}: {ap.category} not used - the CAT II/III "
                            f"{' / '.join(names[k] for k in empty)} limit is not in the OM-A / FCOM rules.")
        return False
    xw_lim, tw_lim = min(lims["XW"]), min(lims["TW"])
    hw_lim = min(lims["HW"]) if lims["HW"] else None
    xw, tw = w
    hw = (ctx.flags.get("runway_headwind") or {}).get(ap.runway, 0.0)
    if xw > xw_lim or tw > tw_lim:
        res.problems.append(f"{ap.label}: {ap.category} not usable - forecast XW {xw:.0f} kt / TW {tw:.0f} kt exceeds "
                            f"CAT II/III limits {xw_lim}/{tw_lim} kt (OM-A 10.1.5.2.6/7).")
        return False
    if hw_lim is not None and hw > hw_lim:
        res.problems.append(f"{ap.label}: {ap.category} not usable - forecast headwind {hw:.0f} kt exceeds the "
                            f"autoland headwind limit {hw_lim} kt ({fid}).")
        return False
    return True


def planning_options(ctx: AirportContext) -> MinimaResult:
    res = _planning_options(ctx)
    apply_vis_kind(ctx, res)
    return res


def _planning_options(ctx: AirportContext) -> MinimaResult:
    """Planning minima by airport role (operator procedure 2026-11-24, 'בדיקת מינימה מצטברת'): the operating minimum
    first (approach available after NOTAM / crew / aircraft limits), then ONE planning increment for the role."""
    role = ctx.role
    if role in (AirportRole.DESTINATION, AirportRole.DEPARTURE):
        return _landing_options(ctx)
    if role == AirportRole.EDTO_ALTERNATE:
        # USA / Canada with the operator sheet (OPR-USCAN-001): the EDTO increment, then the sheet's alternate
        # increments ON TOP (operator 2026-12-16: 'on top of all the other penalties, not instead').
        # Without the sheet: EDTO increment only (procedure 2026-11-24).
        region = ctx.airport.region if ctx.airport else ""
        if (ctx.airport is not None and not ctx.airport.country.strip()
                and any(region_rules.sheet(ctx.rules, r) for r in region_rules.NAMES)):
            # the sheet increments depend on the airport country - unknown country = UNKNOWN (SYS-001, audit D10)
            res = MinimaResult("ALTERNATE", "OM-A 10.5.1.7.2 EDTO dispatch weather minima",
                               rule_refs=[R_EDTO, region_rules.R_USCAN])
            res.problems.append(f"{ctx.icao}: country not recorded - whether the USA / Canada alternate increments "
                                "(operator sheet OPR-USCAN-001) go on top of the EDTO increment cannot be decided. "
                                "Enter the country in the airport record"
                                + (f" ({ctx.airport.country_source})." if ctx.airport.country_source else "."))
            return res
        alt = (region_rules.sheet(ctx.rules, region) or {}).get("alternate") if region else None
        if region == "USA" and isinstance(alt, dict) and _sheet_add(alt.get("one_navaid")):
            return _usa_alternate(ctx, edto=True)
        if region == "CANADA" and isinstance(alt, dict) and any(
                _sheet_canada_row(alt.get(k)) for k in ("two_precision", "one_precision", "npa_only")):
            return _canada_alternate(ctx, edto=True)
        return _edto_options(ctx)
    if role == AirportRole.ENROUTE_ALTERNATE:
        # 60-min en-route airport (not EDTO), any region: planned on its PUBLISHED minima (landing minima: chart ->
        # OM-A floors -> NOTAM penalties), no alternate-table addition (Q30; procedure 2026-11-24)
        res = _landing_options(ctx)
        res.table = "Published minima - 60-min en-route airport (not EDTO)"
        res.problems.insert(0, "60-min en-route airport (not EDTO): published minima, no alternate-table addition "
                               "(Q30 / procedure 2026-11-24).")
        return res
    if ctx.airport is not None and not ctx.airport.country.strip():
        # the OM-A gives separate USA / Canada alternate tables, keyed on the airport country (SYS-001)
        res = MinimaResult("ALTERNATE", "OM-A 10.1.5.4 alternate weather minima", rule_refs=[R_ALT, R_USA, R_CAN])
        res.problems.append(f"{ctx.icao}: country not recorded - the alternate minima table (standard / USA / Canada, "
                            "OM-A 10.1.5.4) cannot be selected. Enter the country in the airport record"
                            + (f" ({ctx.airport.country_source})." if ctx.airport.country_source else "."))
        return res
    res = _alternate_table(ctx)
    if ctx.airport is not None:
        table = {"USA": "USA", "CANADA": "Canada"}.get(ctx.airport.region, "Standard")
        src = f", {ctx.airport.country_source}" if ctx.airport.country_source else ", airport record"
        res.problems.insert(0, f"{table} table selected: airport country '{ctx.airport.country}'{src}.")
    return res


def _alternate_table(ctx: AirportContext) -> MinimaResult:
    region = ctx.airport.region if ctx.airport else ""
    if region == "USA":
        return _usa_alternate(ctx)
    if region == "CANADA":
        return _canada_alternate(ctx)
    return _caai_alternate(ctx)


def conversion_factor(rules, category: str, lighting_class: str,
                      outages: Optional[dict] = None) -> tuple[Optional[float], str]:
    """OM-A 10.1.5.2.8 VIS -> RVR factor for planning (day factor), or None if conversion is not allowed.

    Lighting row (operator 2026-11-21, Q33): the class entered on the chart; if none, the OPR-LGT-001 default
    (full lights = HI approach + runway lighting). A NOTAM outage of the approach or runway lights on that runway
    ('out' or 'possible') removes the HI row."""
    p = lambda k, d=None: rules.param(R_CONV, k, d)  # noqa: E731
    if category in (p("not_for_categories") or ["CAT II", "CAT III"]):
        return None, f"no VIS/RVR conversion for {category} (OM-A 10.1.5.2.8) - an RVR is required"
    if not p("apply_to_forecast_visibility", False):
        return None, "VIS/RVR conversion for forecasts not configured (OM-A 10.1.5.2.8) - RULE NOT CONFIGURED"
    cls = (lighting_class or "").upper()
    note = ""
    if cls not in ("HI", "OTHER", "NONE"):
        default = rules.param(R_LGT, "unknown_conversion_class")
        if default in ("HI", "OTHER", "NONE"):
            cls, note = default, " (lighting not entered - lights assumed serviceable, OPR-LGT-001)"
        else:
            cls = p("unknown_lighting_class", "NONE")
            note = " (approach lighting not entered - 'no lighting' factor used)"
    out = [k for k in ("ALS", "HIRL") if (outages or {}).get(k)]
    if cls == "HI" and out:
        cls, note = "OTHER", f" (NOTAM: {' / '.join(out)} out or possibly out - HI row not used)"
    period = p("planning_period", "day")
    f = ((p("factors") or {}).get(cls) or {}).get(period)
    if f is None:
        return None, f"no VIS/RVR factor for lighting {cls} ({period}) in OM-A 10.1.5.2.8"
    names = {"HI": "HI approach + runway lighting", "OTHER": "other lighting", "NONE": "no lighting"}
    return f, f"VIS x {f} ({names[cls]}, {period}, OM-A 10.1.5.2.8){note}"


def apply_vis_kind(ctx: AirportContext, res: MinimaResult) -> None:
    """Tell each option whether its visibility value is a VIS or an RVR requirement (from the approaches it is
    based on). If any of its approaches is RVR-based, the option is treated as an RVR requirement."""
    by_label = {ap.label: ap for ap in ctx.available_approaches}
    no_conv = ctx.flight.commander_inexperienced and not ctx.rules.param(R_INEXP, "vis_rvr_conversion_allowed", False)
    for opt in res.options:
        aps = [by_label[x] for x in opt.approaches if x in by_label]
        if no_conv and opt.vis_kind != "VIS":
            opt.vis_kind, opt.rvr_factor = "VIS", None
            opt.description += " [inexperienced captain: compared as visibility, no VIS/RVR conversion (OM-A 10.1.5.2.10)]"
            if R_INEXP not in res.rule_refs:
                res.rule_refs.append(R_INEXP)
            continue
        if opt.vis_kind:  # set by the table itself (USA / Canada tables: visibility)
            texts = [f"{ap.label}: published {ap.vis_text}" for ap in aps if ap.vis_text]
            if texts:
                opt.description += " [" + "; ".join(texts) + "]"
            continue
        kinds = {ap.vis_kind for ap in aps}
        if "RVR" in kinds:
            opt.vis_kind = "RVR"
            factors = [conversion_factor(ctx.rules, ap.category, ap.lighting_class,
                                         ctx.notam_effects.outages_for(ap.runway) if ctx.notam_effects else None)
                       for ap in aps
                       if ap.vis_kind == "RVR"]
            if any(f is None for f, _ in factors):
                opt.rvr_factor, opt.vis_note = None, next(n for f, n in factors if f is None)
            else:
                opt.rvr_factor, opt.vis_note = min(factors)
            if R_CONV not in res.rule_refs:
                res.rule_refs.append(R_CONV)
        elif kinds == {"VIS"}:
            opt.vis_kind = "VIS"
        texts = [f"{ap.label}: published {ap.vis_text}" for ap in aps if ap.vis_text]
        if texts:
            opt.description += " [" + "; ".join(texts) + "]"


# --------------------------------------------------------------------------- helpers


def circling_policy(h: int, v: int, rules) -> tuple[int, int, str]:
    """OM-A 10.1.5.2.1 Israir circling policy: MDH = higher of chart and 1000 ft; required ceiling = MDH + 500 ft,
    visibility 5000 m. Operator 2026-11-17: the +500 ft applies to EVERY circling approach; any table additions
    (EDTO / USA / Canada) are added ON TOP of this ceiling and visibility."""
    mdh = max(h, rules.param(R_CIRC, "min_mdh_ft", 1000))
    add = rules.param(R_CIRC, "ceiling_add_ft", 500)
    vis = max(v, rules.param(R_CIRC, "visibility_m", 5000))
    floor = rules.param(R_CIRC, "min_mdh_ft", 1000)
    return mdh + add, vis, f"circling MDH {mdh} ft (chart {h}, min {floor}) + {add} ft = {mdh + add} ft, visibility {vis} m"


def _circling(ctx: AirportContext, h: int, v: int, res: MinimaResult) -> tuple[int, int]:
    res.rule_refs.append(R_CIRC)
    min_mdh = ctx.rules.param(R_CIRC, "min_mdh_ft", 1000)
    add = ctx.rules.param(R_CIRC, "ceiling_add_ft", 500)
    vis = ctx.rules.param(R_CIRC, "visibility_m", 5000)
    mdh = max(h, min_mdh)
    return mdh + add, max(v, vis)


def _inexperienced_dest(ctx: AirportContext, h: int, v: int, res: MinimaResult, rvr: bool = False) -> tuple[int, int]:
    if not ctx.flight.commander_inexperienced:
        return h, v
    res.rule_refs.append(R_INEXP)
    p = lambda k, d: ctx.rules.param(R_INEXP, k, d)  # noqa: E731
    h2 = max(h + p("dest_height_add_ft", 100), p("dest_height_floor_ft", 300))
    iv = _inexp_vis(ctx, res)
    if iv is not None:  # USA / Canada sheet: higher of minimum + 1/2 SM or 1 SM (RVR: + 2400 ft or 5000 ft)
        add, floor = iv[1] if rvr else iv[0]
        return h2, max(v + add, floor)
    return h2, max(v + p("dest_vis_add_m", 750), p("dest_vis_floor_m", 1500))


def _inexp_vis(ctx: AirportContext, res: MinimaResult) -> Optional[tuple[tuple[int, int], tuple[int, int]]]:
    """USA / Canada inexperienced-captain visibility (operator sheet): ((VIS add, VIS floor), (RVR add, RVR floor))
    in metres, or None (OM-A 10.1.5.2.10 values apply)."""
    iv = (_sheet(ctx, res) or {}).get("inexperienced_vis")
    if not isinstance(iv, dict) or any(iv.get(k) is None for k in ("add_sm", "min_sm", "add_rvr_ft", "min_rvr_ft")):
        return None
    return ((region_rules.sm_m(iv["add_sm"]), region_rules.sm_m(iv["min_sm"])),
            (region_rules.ft_m(iv["add_rvr_ft"]), region_rules.ft_m(iv["min_rvr_ft"])))


def _captain_first(ctx: AirportContext) -> bool:
    """Inexperienced captain at a role where the captain's minimum is set BEFORE the planning increment
    (operator procedure 2026-11-24: destination alternates and EDTO alternates)."""
    return bool(ctx.flight.commander_inexperienced) and \
        ctx.role.name in (ctx.rules.param(R_INEXP, "captain_first_roles") or [])


def _captain_minimum(ctx: AirportContext, h: int, v: int, res: MinimaResult) -> tuple[int, int, str]:
    """Inexperienced captain's own minimum at an alternate (OM-A 10.1.5.2.10: not less than 300 ft / 1500 m), set
    first; the EDTO increment or the alternate table is then added to it (procedure 2026-11-24, examples 6 / 10)."""
    if not _captain_first(ctx):
        return h, v, ""
    if R_INEXP not in res.rule_refs:
        res.rule_refs.append(R_INEXP)
    hf = ctx.rules.param(R_INEXP, "alt_height_floor_ft")
    vf = ctx.rules.param(R_INEXP, "alt_vis_floor_m")
    if hf is None or vf is None:
        res.problems.append("Inexperienced captain minimum (OM-A 10.1.5.2.10) not configured in the rule.")
        return h, v, ""
    iv = _inexp_vis(ctx, res)
    if iv is not None:
        vf = max(vf, iv[0][1])  # USA / Canada sheet: not below 1 SM
    h2, v2 = max(h, hf), max(v, vf)
    return h2, v2, (f"inexperienced captain minimum {h2} ft / {v2} m (not below {hf} ft / {vf} m, chart "
                    f"{h} ft / {v} m); then ")


def _inexperienced_alt(ctx: AirportContext, opt: MinimaOption, res: MinimaResult) -> MinimaOption:
    if not ctx.flight.commander_inexperienced or _captain_first(ctx):
        return opt  # captain-first roles: the captain's minimum was already applied before the increment
    res.rule_refs.append(R_INEXP)
    hf = ctx.rules.param(R_INEXP, "alt_height_floor_ft", 300)
    vf = ctx.rules.param(R_INEXP, "alt_vis_floor_m", 1500)
    iv = _inexp_vis(ctx, res)
    if iv is not None:
        vf = max(vf, iv[0][1])  # USA / Canada sheet: not below 1 SM
    # other alternates (take-off alternate): OM-A 10.1.5.2.10 - the planning minima, not less than 300 ft / 1500 m
    if opt.ceiling_ft < hf or opt.vis_m < vf:
        opt = MinimaOption(max(opt.ceiling_ft, hf), max(opt.vis_m, vf),
                           opt.description + f"; inexperienced captain floor {hf} ft / {vf} m", opt.approaches)
    else:  # checked, no change - recorded so the calculation shows the rule was applied (operator 2026-11-23)
        opt.description += f"; inexperienced captain floor {hf} ft / {vf} m already met"
    return opt


# --------------------------------------------------------------------------- landing (destination / return)


def _landing_options(ctx: AirportContext) -> MinimaResult:
    res = MinimaResult("LANDING", "OM-A 10.1.5.4 destination minima", rule_refs=[R_DEST])
    region = ctx.airport.region if ctx.airport else ""
    cat23 = _cat23_allowed(ctx, res)
    for ap in _candidates(ctx, res):
        assert ap.minimum_height_ft is not None and ap.minimum_visibility_m is not None
        if ap.category in ("CAT II", "CAT III"):
            if not cat23:
                res.problems.append(f"{ap.label}: {ap.category} minima not used (no LVO approval for the type, crew "
                                    "not marked CAT II/III qualified, or inexperienced captain).")
                continue
            if not _cat23_wind_ok(ctx, ap, res):
                continue
        h, v = _inexperienced_dest(ctx, ap.minimum_height_ft, ap.minimum_visibility_m, res, ap.vis_kind == "RVR")
        if ap.category == "CIRCLING":
            c, vis = _circling(ctx, h, v, res)
            desc = f"{ap.label} circling: ceiling {c} ft, visibility {vis} m (OM-A circling policy)"
        elif ap.category == "NPA":
            c, vis = h, v
            desc = f"{ap.label} (NPA): ceiling >= MDH {c} ft, RVR/visibility {vis} m"
        else:
            c = h if region in ("USA", "CANADA") else 0
            vis = v
            desc = (f"{ap.label} ({ap.category}): RVR/visibility {vis} m"
                    + (f", ceiling >= DH {c} ft ({region.title()})" if c else ""))
        if ctx.flight.commander_inexperienced:
            desc += " [inexperienced captain minima]"
        res.options.append(MinimaOption(c, vis, desc, [ap.label]))
    return res


# --------------------------------------------------------------------------- CAAI alternate table


def _caai_alternate(ctx: AirportContext) -> MinimaResult:
    res = MinimaResult("ALTERNATE", "OM-A 10.1.5.4 alternate planning minima table", rule_refs=[R_ALT])
    cat23 = _cat23_allowed(ctx, res)
    cands = _candidates(ctx, res)
    npa_add_h = ctx.rules.param(R_ALT, "npa_ceiling_add_ft", 200)
    npa_add_v = ctx.rules.param(R_ALT, "npa_vis_add_m", 1000)
    for ap in cands:
        assert ap.minimum_height_ft is not None and ap.minimum_visibility_m is not None
        if not ap.alternate_minima_authorized:
            res.problems.append(f"{ap.label}: chart states alternate minima not authorised - not used.")
            continue
        same_rwy = [x for x in cands if x.runway == ap.runway and x is not ap and x.alternate_minima_authorized]
        if ap.category in ("CAT II", "CAT III"):
            if not cat23:
                res.problems.append(f"{ap.label}: {ap.category} credit not used (no LVO approval for the type, crew "
                                    "qualification not confirmed, or inexperienced captain).")
                continue
            if not _cat23_wind_ok(ctx, ap, res):
                continue
            cat1 =[x for x in same_rwy if x.category == "CAT I"]
            if not cat1:
                res.problems.append(f"{ap.label}: no CAT I minima for RWY {ap.runway} in the database - "
                                    "'CAT I RVR' cannot be determined.")
                continue
            best = min(cat1, key=lambda x: x.minimum_visibility_m)  # type: ignore[arg-type, return-value]
            opt = MinimaOption(0, best.minimum_visibility_m or 0,
                               f"{ap.label} ({ap.category}) -> CAT I RVR {best.minimum_visibility_m} m "
                               "(table row CAT II & III; RVR only)", [ap.label, best.label])
        elif ap.category == "CAT I":
            npas = [x for x in same_rwy if x.category == "NPA"]
            if not npas:
                res.problems.append(f"{ap.label} (CAT I): G/S out (LOC) minima for RWY {ap.runway} not entered - "
                                    "'non-precision RVR / MDH' cannot be determined. Enter them with 'Runways & "
                                    "minima…'.")
                continue
            best = min(npas, key=lambda x: (x.minimum_visibility_m, x.minimum_height_ft))  # type: ignore
            h, v, cap = _captain_minimum(ctx, best.minimum_height_ft or 0, best.minimum_visibility_m or 0, res)
            opt = MinimaOption(h, v, f"{ap.label} (CAT I) -> {cap}non-precision RVR {v} m, ceiling >= "
                               f"MDH {h} ft (from {best.label})", [ap.label, best.label])
        elif ap.category == "NPA":
            h, v, cap = _captain_minimum(ctx, ap.minimum_height_ft, ap.minimum_visibility_m, res)
            opt = MinimaOption(h + npa_add_h, v + npa_add_v,
                               f"{ap.label} (NPA) -> {cap}RVR {v}+{npa_add_v} m, ceiling >= MDH "
                               f"{h}+{npa_add_h} ft", [ap.label])
        elif ap.category == "CIRCLING":
            c, v = _circling(ctx, ap.minimum_height_ft, ap.minimum_visibility_m, res)
            opt = MinimaOption(c, v, f"{ap.label} (circling) -> ceiling {c} ft, visibility {v} m", [ap.label])
        else:
            continue
        res.options.append(_inexperienced_alt(ctx, opt, res))
    return res


# --------------------------------------------------------------------------- EDTO en-route alternate


EDTO_APPROACH_TYPES = ["CAT I", "CAT II", "CAT III", "NPA", "CIRCLING"]


def edto_dispatch_minima(category: str, h: int, v: int, rules) -> Optional[tuple[int, int, str]]:
    """OM-A 10.5.1.7.2 EDTO dispatch weather minima for one approach: (ceiling ft, visibility m, description).

    CAT I / CAT II / CAT III: DH/DA + 200 ft, authorised visibility + 800 m.
    Non-precision / circling: MDH/MDA + 400 ft, authorised visibility + 1500 m. Circling: the ISRAIR circling policy
    first (OM-A 10.1.5.2.1: MDH >= 1000 ft, ceiling MDH + 500 ft, visibility >= 5000 m), then + 400 ft / + 1500 m
    on top (operator 2026-11-17)."""
    prec = rules.param(R_EDTO, "precision") or {}
    npa = rules.param(R_EDTO, "npa_circling") or {}
    if category in ("CAT I", "CAT II", "CAT III"):
        ca, va = need(R_EDTO, prec, "ceiling_add_ft", 200, "precision"), need(R_EDTO, prec, "vis_add_m", 800, "precision")
        return h + ca, v + va, f"DH {h}+{ca} ft, visibility {v}+{va} m"
    if category == "NPA":
        ca, va = (need(R_EDTO, npa, "ceiling_add_ft", 400, "npa_circling"),
                  need(R_EDTO, npa, "vis_add_m", 1500, "npa_circling"))
        return h + ca, v + va, f"MDH {h}+{ca} ft, visibility {v}+{va} m"
    if category == "CIRCLING":
        c, v2, txt = circling_policy(h, v, rules)
        ca, va = (need(R_EDTO, npa, "ceiling_add_ft", 400, "npa_circling"),
                  need(R_EDTO, npa, "vis_add_m", 1500, "npa_circling"))
        return c + ca, v2 + va, f"{txt}; then {c}+{ca} ft, visibility {v2}+{va} m"
    return None


def _edto_options(ctx: AirportContext) -> MinimaResult:
    res = MinimaResult("ALTERNATE", "OM-A 10.5.1.7.2 EDTO dispatch weather minima", rule_refs=[R_EDTO])
    cat23 = _cat23_allowed(ctx, res)
    for ap in _candidates(ctx, res):
        assert ap.minimum_height_ft is not None and ap.minimum_visibility_m is not None
        if ap.category in ("CAT II", "CAT III"):
            if not cat23:
                res.problems.append(f"{ap.label}: {ap.category} not used (LVO approval / crew qualification).")
                continue
            if not _cat23_wind_ok(ctx, ap, res):
                continue
        if ap.category == "CIRCLING":
            res.rule_refs.append(R_CIRC)
        # inexperienced captain: his minimum first, then the EDTO increment (procedure 2026-11-24, example 6)
        h, v, cap = _captain_minimum(ctx, ap.minimum_height_ft, ap.minimum_visibility_m, res)
        m = edto_dispatch_minima(ap.category, h, v, ctx.rules)
        if m is None:
            continue
        res.options.append(_inexperienced_alt(ctx, MinimaOption(m[0], m[1], f"{ap.label} ({ap.category}): {cap}{m[2]}",
                                                                [ap.label]), res))
    return res


# --------------------------------------------------------------------------- USA alternate table


def _usa_alternate(ctx: AirportContext, edto: bool = False) -> MinimaResult:
    """OM-A 10.1.5.4 USA table (p.345), destination / take-off alternates in the USA. ``edto``: EDTO alternate with
    the operator sheet (OPR-USCAN-001) - the EDTO increment first, then the sheet's USA increments on top (operator
    2026-12-16). Without the sheet EDTO alternates get the EDTO increment only (procedure 2026-11-24)."""
    if edto:
        res = MinimaResult("ALTERNATE", "OM-A 10.5.1.7.2 EDTO minima + USA alternate increments (stacked)",
                           rule_refs=[R_EDTO, R_USA])
    else:
        res = MinimaResult("ALTERNATE", "OM-A 10.1.5.4 USA alternate weather minima", rule_refs=[R_USA, R_DEST])
    cat23 = _cat23_allowed(ctx, res)
    p = lambda k: ctx.rules.param(R_USA, k) or {}  # noqa: E731
    one, two, c2, c3 = p("one_facility"), p("two_facilities"), p("cat2"), p("cat3")
    cands = [ap for ap in _candidates(ctx, res) if ap.alternate_minima_authorized]
    base = [ap for ap in cands if ap.category in ("CAT I", "NPA", "CIRCLING")]
    for ap in base:
        _rvr_as_visibility_note(ap, res)

    def start(ap: Approach) -> Optional[tuple[int, int, str]]:
        """(height, visibility, text) the USA increments are added to: published, or the EDTO minima."""
        h, v = ap.minimum_height_ft or 0, ap.minimum_visibility_m or 0
        if not edto:
            if ap.category == "CIRCLING":
                if R_CIRC not in res.rule_refs:
                    res.rule_refs.append(R_CIRC)
                c, v2, txt = circling_policy(h, v, ctx.rules)
                return c, v2, f"{txt}; then USA "
            h2, v2, cap = _captain_minimum(ctx, h, v, res)  # inexperienced captain first (procedure 2026-11-24)
            return h2, v2, (cap + "USA ") if cap else ""
        h, v, cap = _captain_minimum(ctx, h, v, res)  # inexperienced captain first, then EDTO (example 6)
        m = edto_dispatch_minima(ap.category, h, v, ctx.rules)
        if m is None:
            return None
        if ap.category == "CIRCLING" and R_CIRC not in res.rule_refs:
            res.rule_refs.append(R_CIRC)
        return m[0], m[1], f"{cap}EDTO {m[2]} = {m[0]} ft / {m[1]} m; then USA "

    ca1, va1 = need(R_USA, one, "ceiling_add_ft", 400, "one_facility"), need(R_USA, one, "vis_add_m", 1600, "one_facility")
    alt = (_sheet(ctx, res) or {}).get("alternate") or {}
    tag = ""
    if _sheet_add(alt.get("one_navaid")):  # USA operator sheet (OPR-USCAN-001): add 400 ft & 1 SM
        ca1, va1 = _sheet_add(alt["one_navaid"])
        tag = " (USA sheet)"
    if any(_sheet_add(alt.get(k)) for k in ("one_navaid", "two_navaids", "cat2", "cat3")):
        res.table += " (USA sheet)"
    for ap in base:
        st = start(ap)
        if st is None:
            continue
        h, v, first = st
        res.options.append(_inexperienced_alt(ctx, MinimaOption(
            h + ca1, _vsum(v, va1), f"{ap.label}: {first}one facility{tag} {h}+{ca1} ft / {v}+{va1} m = {h + ca1} ft / "
            f"{_vsum(v, va1)} m", [ap.label], vis_kind="VIS"), res))
    ca2, va2 = (need(R_USA, two, "ceiling_add_ft", 200, "two_facilities"),
                need(R_USA, two, "vis_add_m", 800, "two_facilities"))
    if _sheet_add(alt.get("two_navaids")):  # USA sheet: add 200 ft & 1/2 SM to the HIGHER minima
        ca2, va2 = _sheet_add(alt["two_navaids"])
    straight = [ap for ap in base if ap.category in ("CAT I", "NPA")]
    for a, b in combinations(straight, 2):
        if _runway_number(a.runway) == _runway_number(b.runway):
            continue  # must be different runway numbers
        sa, sb = start(a), start(b)
        if sa is None or sb is None:
            continue
        h, v = max(sa[0], sb[0]), max(sa[1], sb[1])
        first = "EDTO minima of each approach; then USA " if edto else ""
        res.options.append(_inexperienced_alt(ctx, MinimaOption(
            h + ca2, _vsum(v, va2), f"{a.label} + {b.label}: {first}two facilities{tag}, higher {h} ft / {v} m +{ca2} ft / "
            f"+{va2} m = {h + ca2} ft / {_vsum(v, va2)} m", [a.label, b.label], vis_kind="VIS"), res))
    if cat23 and (_sheet_add(alt.get("cat2")) or _sheet_add(alt.get("cat3"))):
        # USA operator sheet: CAT II - add 300 ft & 3/4 SM, CAT III - add 200 ft & 1/2 SM to the approach minimum
        # (operator 2026-12-16: added on top; at an EDTO alternate on top of the EDTO minima)
        for cat, key in (("CAT II", "cat2"), ("CAT III", "cat3")):
            add = _sheet_add(alt.get(key))
            if add is None:
                continue
            for ap in (x for x in cands if x.category == cat and _cat23_wind_ok(ctx, x, res)):
                h, v, first = ap.minimum_height_ft or 0, ap.minimum_visibility_m or 0, ""
                if edto:
                    st = start(ap)
                    if st is None:
                        continue
                    h, v, first = st
                res.options.append(_inexperienced_alt(ctx, MinimaOption(
                    h + add[0], _vsum(v, add[1]), f"{ap.label}: {first}usable {cat} ILS (USA sheet) {h}+{add[0]} ft / "
                    f"{v}+{add[1]} m = {h + add[0]} ft / {_vsum(v, add[1])} m", [ap.label], vis_kind="VIS"), res))
    elif cat23:
        for cat, row, dflt in (("CAT II", c2, (300, 1200, 1200)), ("CAT III", c3, (200, 800, 550))):
            c, v, rv = (need(R_USA, row, "ceiling_ft", dflt[0], cat), need(R_USA, row, "vis_m", dflt[1], cat),
                        need(R_USA, row, "rvr_m", dflt[2], cat))
            if not edto:
                # the CAT II / III wind limits apply here too, not only with EDTO (audit 2026-11-20)
                usable = [ap for ap in cands if ap.category == cat and _cat23_wind_ok(ctx, ap, res)]
                if usable:
                    res.options.append(MinimaOption(c, v, f"usable {cat} ILS: {c} ft / visibility {v} m or reported "
                                                    f"RVR {rv} m", [usable[0].label], vis_kind="VIS", rvr_alt_m=rv))
                continue
            for ap in (x for x in cands if x.category == cat):
                if not _cat23_wind_ok(ctx, ap, res):
                    continue
                st = start(ap)
                if st is None:
                    continue
                h, ev, _ = st
                cc, vv, rr = max(h, c), max(ev, v), max(ev, rv)
                res.options.append(MinimaOption(cc, vv, f"{ap.label}: EDTO {h} ft / {ev} m; then USA {cat} row "
                                                f"{c} ft / {v} m (RVR {rv} m): higher = {cc} ft / visibility {vv} m or "
                                                f"reported RVR {rr} m", [ap.label], vis_kind="VIS", rvr_alt_m=rr))
    elif edto and any(ap.category in ("CAT II", "CAT III") for ap in cands):
        res.problems.append("CAT II/III not used (LVO approval / crew qualification).")
    return res


def _sheet_add(row) -> Optional[tuple[int, int]]:
    """(add ft, add m) of an operator-sheet alternate row {"add_ft", "add_sm"}, or None."""
    if not isinstance(row, dict) or row.get("add_ft") is None or row.get("add_sm") is None:
        return None
    return int(row["add_ft"]), region_rules.sm_m(row["add_sm"])


def _sheet_canada_row(row) -> Optional[dict]:
    """Operator-sheet Canada row {"add_ft", "add_sm", "min_ft", "min_sm"} as the OM-A table row keys."""
    add = _sheet_add(row)
    if add is None or row.get("min_ft") is None or row.get("min_sm") is None:
        return None
    return {"base_ceiling_ft": int(row["min_ft"]), "base_vis_m": region_rules.sm_m(row["min_sm"]),
            "add_ft": add[0], "add_m": add[1], "add_sm": float(row["add_sm"])}


# --------------------------------------------------------------------------- Canada alternate table


def _rvr_as_visibility_note(ap: Approach, res: MinimaResult) -> None:
    if ap.vis_kind == "RVR":
        res.problems.append(f"{ap.label}: only an RVR ({ap.vis_text}) is entered - this table adds to the VISIBILITY "
                            "minimum, so the RVR value is used as visibility. Enter the chart visibility too "
                            "(e.g. 'RVR 18 or 1/2').")


def _canada_alternate(ctx: AirportContext, edto: bool = False) -> MinimaResult:
    """OM-A 10.1.5.4 Canada table (p.346), destination / take-off alternates in Canada.

    Operator procedure 2026-11-24 ('בדיקת מינימה מצטברת'): an inexperienced captain's minimum is set first and the
    table is applied to it; with two precision approaches to separate runways the HIGHER of the two approaches is
    used (example 4; the operator sheet uses the LOWER, 2026-12-16). ``edto``: EDTO alternate with the operator sheet
    (OPR-USCAN-001) - the EDTO increment first, then the sheet's Canada increments on top (operator 2026-12-16).
    Without the sheet EDTO alternates get the EDTO increment only (procedure 2026-11-24)."""
    if edto:
        res = MinimaResult("ALTERNATE", "OM-A 10.5.1.7.2 EDTO minima + Canada alternate increments (stacked)",
                           rule_refs=[R_EDTO, R_CAN])
    else:
        res = MinimaResult("ALTERNATE", "OM-A 10.1.5.4 Canada alternate planning minima", rule_refs=[R_CAN, R_DEST])
    cands = [ap for ap in _candidates(ctx, res) if ap.alternate_minima_authorized]
    # CAT II / III need the LVO approval, crew qualification and their wind limits (audit 2026-11-20)
    cat23 = _cat23_allowed(ctx, res)
    usable = []
    for ap in cands:
        if ap.category in ("CAT II", "CAT III"):
            if not cat23:
                res.problems.append(f"{ap.label}: {ap.category} not used (LVO approval / crew qualification).")
                continue
            if not _cat23_wind_ok(ctx, ap, res):
                continue
        usable.append(ap)
    cands = usable
    rwy_phys = {rw.designator: rw.physical_id for rw in (ctx.airport.runways if ctx.airport else [])}
    prec = [ap for ap in cands if ap.category in ("CAT I", "CAT II", "CAT III")]
    npa = [ap for ap in cands if ap.category in ("NPA", "CIRCLING")]
    p = lambda k: ctx.rules.param(R_CAN, k) or {}  # noqa: E731
    alt = (_sheet(ctx, res) or {}).get("alternate") or {}
    sheet_rows = {k: _sheet_canada_row(alt.get(k)) for k in ("two_precision", "one_precision", "npa_only")}
    if any(sheet_rows.values()):
        # Canada operator sheet (OPR-USCAN-001, 2026-12-16): its rows replace the OM-A table rows
        p = lambda k: sheet_rows.get(k) or ctx.rules.param(R_CAN, k) or {}  # noqa: E731
        res.table += " (Canada sheet)"
    for ap in cands:
        _rvr_as_visibility_note(ap, res)

    def start(ap: Approach) -> Optional[tuple[int, int, Optional[float], str]]:
        """(height, visibility, visibility in SM if exact, text) the table is applied to (None: no EDTO minima)."""
        h, v = ap.minimum_height_ft or 0, ap.minimum_visibility_m or 0
        first = ""
        if edto:
            h2, v2, cap = _captain_minimum(ctx, h, v, res)  # inexperienced captain first, then EDTO (example 6)
            m = edto_dispatch_minima(ap.category, h2, v2, ctx.rules)
            if m is None:
                return None
            if ap.category == "CIRCLING" and R_CIRC not in res.rule_refs:
                res.rule_refs.append(R_CIRC)
            return m[0], m[1], None, f"{cap}EDTO {m[2]} = {m[0]} ft / {m[1]} m; then "
        if ap.category == "CIRCLING":
            if R_CIRC not in res.rule_refs:
                res.rule_refs.append(R_CIRC)
            h, v, txt = circling_policy(h, v, ctx.rules)
            first = f"{txt}; then "
        h2, v2, cap = _captain_minimum(ctx, h, v, res)
        sm = _published_sm(ap) if not first and (h2, v2) == (h, v) else None
        return h2, v2, sm, first + cap

    def build(row: dict, h: int, v: int, sm: Optional[float], label: str, aps: list[Approach], first: str) -> None:
        for k in ("base_ceiling_ft", "base_vis_m", "add_ft", "add_m"):
            need(R_CAN, row, k, where=label)
        c = max(row["base_ceiling_ft"], h + row["add_ft"])
        if sm is not None:
            # chart printed in statute miles and the table adds statute miles: add in SM, convert once - two rounded
            # halves (805 + 805 m) would require 1610 m for 1 SM = 1609 m (audit 2026-11-20)
            add_sm = row.get("add_sm") or round(row["add_m"] / M_PER_SM * 16) / 16
            vis = max(row["base_vis_m"], to_metres(sm + add_sm, "SM") or _vsum(v, row["add_m"]))
        else:
            vis = max(row["base_vis_m"], _vsum(v, row["add_m"]))
        names = " + ".join(ap.label for ap in aps)
        res.options.append(_inexperienced_alt(ctx, MinimaOption(
            c, vis, f"{names}: {first}Canada {label}: greater of {row['base_ceiling_ft']} ft / {row['base_vis_m']} m "
            f"and {h}+{row['add_ft']} ft / {v}+{row['add_m']} m = {c} ft / {vis} m (ground visibility)",
            [ap.label for ap in aps], vis_kind="VIS"), res))

    two = p("two_precision")
    lower = bool(sheet_rows.get("two_precision"))
    if two:
        for a, b in combinations(prec, 2):
            if rwy_phys.get(a.runway, a.runway) == rwy_phys.get(b.runway, b.runway):
                continue  # 'separate runways': physically separate (09/27 is one runway)
            sa, sb = start(a), start(b)
            if sa is None or sb is None:
                continue
            if lower:
                # Canada sheet: add to the LOWER minima - each approach of the pair is a candidate; the most
                # favourable result is used, i.e. the lower minima
                for ap, st in ((a, sa), (b, sb)):
                    build(two, st[0], st[1], st[2], "two precision approaches, separate runways - lower minima "
                          f"(with {(b if ap is a else a).label})", [ap], st[3])
                continue
            hi = sa if sa[1] >= sb[1] else sb
            h, v = max(sa[0], sb[0]), max(sa[1], sb[1])
            sm = hi[2] if hi[1] == v else None
            first = "; ".join(x for x in dict.fromkeys([sa[3], sb[3]]) if x)
            build(two, h, v, sm, "two precision approaches, separate runways - higher of the two", [a, b],
                  (first + " " if first else ""))
    if p("one_precision"):
        for ap in prec:
            st = start(ap)
            if st is None:
                continue
            h, v, sm, first = st
            build(p("one_precision"), h, v, sm, "one usable precision approach", [ap], first)
    if not prec and p("npa_only"):
        for ap in npa:
            st = start(ap)
            if st is None:
                continue
            h, v, sm, first = st
            build(p("npa_only"), h, v, sm, "non-precision only", [ap], first)
    return res


def _exact_sm(m: int) -> Optional[float]:
    """The statute-mile value (1/16 steps) whose conversion is exactly m metres, else None (805 -> 0.5)."""
    x = round(m / M_PER_SM * 16) / 16
    return x if x > 0 and to_metres(x, "SM") == m else None


def _vsum(v: int, add: int) -> int:
    """Visibility + increment. When both are statute-mile values (chart '1/2 SM' + sheet '1/2 SM') they are added
    in SM and converted once: 805 + 805 m would require 1610 m for 1 SM = 1609 m (audit 2026-11-20; KPHL
    2026-12-25 failed a 1 SM forecast by 1 m). Metre values (OM-A 800 / 1500 m ...) are added as they are."""
    a, b = _exact_sm(v), _exact_sm(add)
    return to_metres(a + b, "SM") if a is not None and b is not None else v + add


def _published_sm(ap: Approach) -> Optional[float]:
    """Published visibility in statute miles when the chart value was entered in SM ('1/2 SM'), else None."""
    t = (ap.vis_text or "").strip().upper()
    if ap.vis_kind != "VIS" or not t.endswith("SM"):
        return None
    return parse_number(t[:-2].strip())


def best_lowest_minimum(ctx: AirportContext) -> Optional[tuple[int, int, bool]]:
    """Lowest published straight-in minimum (height, vis) among available approaches, and whether only
    circling approaches exist - used by the 'dispatch without alternate' conditions."""
    aps = [ap for ap in ctx.available_approaches if ap.minimum_height_ft is not None
           and ap.minimum_visibility_m is not None and ap.category != "VISUAL"]
    if not aps:
        return None
    straight = [ap for ap in aps if ap.is_straight_in]
    pool = straight or aps
    h = min(ap.minimum_height_ft for ap in pool)  # type: ignore[type-var]
    v = min(ap.minimum_visibility_m for ap in pool)  # type: ignore[type-var]
    return h, v, not straight
