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

from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import Optional

from ..core.enums import AirportRole
from ..core.models import Approach
from ..core.units import M_PER_SM, parse_number, to_metres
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


def _runway_number(rwy: str) -> str:
    return "".join(ch for ch in rwy if ch.isdigit())


def _candidates(ctx: AirportContext, res: MinimaResult) -> list[Approach]:
    aps = [ap for ap in ctx.available_approaches if ap.category != "VISUAL"]
    # no runway data at all (published approaches only): wind suitability is unknown, not "unsuitable" - the
    # wind check reports it as not evaluated
    if ctx.wind_ok_runways is not None and ctx.airport is not None and ctx.airport.runways:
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
    """CAT II/III operating limitation: crosswind <= 20 kt (15 kt US), tailwind <= 10 kt (OM-A 10.1.5.2.6/7)."""
    w = ctx.runway_wind.get(ap.runway)
    if w is None:
        return True
    res.rule_refs.append(R_TW)
    us = ctx.airport is not None and ctx.airport.region == "USA"
    xw_lim = ctx.rules.param(R_TW, "cat23_max_crosswind_us_kt" if us else "cat23_max_crosswind_kt", 20)
    tw_lim = ctx.rules.param(R_TW, "cat23_max_tailwind_kt", 10)
    fid = f"FCOM-{ctx.aircraft.oma_family}-LIM-01" if ctx.aircraft and ctx.aircraft.oma_family else ""
    auto = ctx.rules.param(fid, "autoland") if fid else None
    if isinstance(auto, dict):
        res.rule_refs.append(fid)
        xw_lim = min(xw_lim, auto.get("crosswind_kt", xw_lim))
        tw_lim = min(tw_lim, auto.get("tailwind_kt", tw_lim))
        reg = ctx.flight.registration.strip().upper()
        ar = (auto.get("crosswind_auto_rollout_kt") or {}).get(reg)
        if ar is not None and ar < xw_lim:
            xw_lim = ar
            res.problems.append(f"{reg}: CAT II/III crosswind limited to {ar} kt with automatic rollout "
                                "(FCOM LIM-AFS-20).")
    xw, tw = w
    if xw > xw_lim or tw > tw_lim:
        res.problems.append(f"{ap.label}: {ap.category} not usable - forecast XW {xw:.0f} kt / TW {tw:.0f} kt exceeds "
                            f"CAT II/III limits {xw_lim}/{tw_lim} kt (OM-A 10.1.5.2.6/7).")
        return False
    return True


def planning_options(ctx: AirportContext) -> MinimaResult:
    res = _planning_options(ctx)
    apply_vis_kind(ctx, res)
    return res


def _planning_options(ctx: AirportContext) -> MinimaResult:
    role = ctx.role
    if role in (AirportRole.DESTINATION, AirportRole.DEPARTURE):
        return _landing_options(ctx)
    if ctx.airport is not None and not ctx.airport.country.strip():
        # the OM-A gives separate USA / Canada alternate tables, keyed on the airport country (SYS-001);
        # also for EDTO alternates, where the USA / Canada table is stacked on the EDTO minima (audit 2026-11-20)
        res = MinimaResult("ALTERNATE", "OM-A 10.1.5.4 alternate weather minima", rule_refs=[R_ALT, R_USA, R_CAN])
        res.problems.append(f"{ctx.icao}: country not recorded - the alternate minima table (CAAI / USA / Canada, "
                            "OM-A 10.1.5.4) cannot be selected. Enter the country in the airport record"
                            + (f" ({ctx.airport.country_source})." if ctx.airport.country_source else "."))
        return res
    if role == AirportRole.EDTO_ALTERNATE:
        if ctx.airport is not None and ctx.airport.region == "USA":
            # operator 2026-11-17: EDTO penalties at every EDTO airport; a US airport also gets the USA table
            # (OM-A 10.1.5.4, p.345) on top of them (stacked)
            res = _usa_alternate(ctx, edto=True)
            res.problems.insert(0, f"US EDTO airport (country '{ctx.airport.country}'): EDTO minima (10.5.1.7.2) "
                                   "first, then the USA table (10.1.5.4, p.345) on top - operator 2026-11-17.")
            return res
        if ctx.airport is not None and ctx.airport.region == "CANADA":
            # operator 2026-11-17: the Canada table applies whenever a Canadian airport is used; as an EDTO airport
            # the 10.5.1.7.2 EDTO minima are applied first and the Canada table on top of them (stacked)
            res = _canada_alternate(ctx, edto=True)
            res.problems.insert(0, f"Canadian EDTO airport (country '{ctx.airport.country}'): EDTO minima "
                                   "(10.5.1.7.2) first, then the Canada table (10.1.5.4) on top - operator 2026-11-17.")
            return res
        return _edto_options(ctx)
    if role == AirportRole.ENROUTE_ALTERNATE and ctx.airport is not None and ctx.airport.region == "":
        # operator 2026-11-17 (Q30): a 60-min en-route airport outside the USA / Canada is planned on its PUBLISHED
        # minima (landing minima: chart -> OM-A floors -> NOTAM penalties), with no alternate-table additions
        res = _landing_options(ctx)
        res.table = "Published minima - 60-min en-route airport (not EDTO)"
        src = f", {ctx.airport.country_source}" if ctx.airport.country_source else ", airport record"
        res.problems.insert(0, f"60-min en-route airport outside the USA / Canada (country '{ctx.airport.country}'"
                               f"{src}): published minima, no alternate-table additions - operator 2026-11-17 (Q30).")
        return res
    res = _alternate_table(ctx)
    if ctx.airport is not None:
        table = {"USA": "USA", "CANADA": "Canada"}.get(ctx.airport.region, "CAAI")
        src = f", {ctx.airport.country_source}" if ctx.airport.country_source else ", airport record"
        res.problems.insert(0, f"{table} table selected: airport country '{ctx.airport.country}'{src}.")
        if role == AirportRole.ENROUTE_ALTERNATE:
            res.problems.insert(1, "60-min en-route airport (not EDTO): "
                                f"{table} table only (operator 2026-11-17).")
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
    return mdh + add, vis, f"circling MDH {mdh} ft (chart {h}, min 1000) + {add} ft = {mdh + add} ft, visibility {vis} m"


def _circling(ctx: AirportContext, h: int, v: int, res: MinimaResult) -> tuple[int, int]:
    res.rule_refs.append(R_CIRC)
    min_mdh = ctx.rules.param(R_CIRC, "min_mdh_ft", 1000)
    add = ctx.rules.param(R_CIRC, "ceiling_add_ft", 500)
    vis = ctx.rules.param(R_CIRC, "visibility_m", 5000)
    mdh = max(h, min_mdh)
    return mdh + add, max(v, vis)


def _inexperienced_dest(ctx: AirportContext, h: int, v: int, res: MinimaResult) -> tuple[int, int]:
    if not ctx.flight.commander_inexperienced:
        return h, v
    res.rule_refs.append(R_INEXP)
    p = lambda k, d: ctx.rules.param(R_INEXP, k, d)  # noqa: E731
    return (max(h + p("dest_height_add_ft", 100), p("dest_height_floor_ft", 300)),
            max(v + p("dest_vis_add_m", 750), p("dest_vis_floor_m", 1500)))


def _inexperienced_alt(ctx: AirportContext, opt: MinimaOption, res: MinimaResult) -> MinimaOption:
    if not ctx.flight.commander_inexperienced:
        return opt
    res.rule_refs.append(R_INEXP)
    hf = ctx.rules.param(R_INEXP, "alt_height_floor_ft", 300)
    vf = ctx.rules.param(R_INEXP, "alt_vis_floor_m", 1500)
    roles = ctx.rules.param(R_INEXP, "add_on_top_roles") or []
    ah, av = ctx.rules.param(R_INEXP, "alt_height_add_ft"), ctx.rules.param(R_INEXP, "alt_vis_add_m")
    if ctx.role.name in roles and ah is not None and av is not None:
        # operator 2026-11-23 (Q43, confirmed): EDTO / destination alternates - + 100 ft / + 750 m ON TOP of the
        # planning minimum after all penalties (EDTO margin, USA / Canada table, NOTAM), not below the floor
        c, v = max(opt.ceiling_ft + ah, hf), max(opt.vis_m + av, vf)
        return replace(opt, ceiling_ft=c, vis_m=v, description=opt.description +
                       f"; inexperienced captain on top: {opt.ceiling_ft} ft / {opt.vis_m} m +{ah} ft / +{av} m "
                       f"(at least {hf} ft / {vf} m) = {c} ft / {v} m")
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
        h, v = _inexperienced_dest(ctx, ap.minimum_height_ft, ap.minimum_visibility_m, res)
        if ap.category == "CIRCLING":
            c, vis = _circling(ctx, h, v, res)
            desc = f"{ap.label} circling: ceiling {c} ft, visibility {vis} m (ISRAIR circling policy)"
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
    res = MinimaResult("ALTERNATE", "OM-A 10.1.5.4 CAAI alternate planning minima table", rule_refs=[R_ALT])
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
            opt = MinimaOption(best.minimum_height_ft or 0, best.minimum_visibility_m or 0,
                               f"{ap.label} (CAT I) -> non-precision RVR {best.minimum_visibility_m} m, ceiling >= "
                               f"MDH {best.minimum_height_ft} ft (from {best.label})", [ap.label, best.label])
        elif ap.category == "NPA":
            opt = MinimaOption(ap.minimum_height_ft + npa_add_h, ap.minimum_visibility_m + npa_add_v,
                               f"{ap.label} (NPA) -> RVR {ap.minimum_visibility_m}+{npa_add_v} m, ceiling >= MDH "
                               f"{ap.minimum_height_ft}+{npa_add_h} ft", [ap.label])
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
        ca, va = prec.get("ceiling_add_ft", 200), prec.get("vis_add_m", 800)
        return h + ca, v + va, f"DH {h}+{ca} ft, visibility {v}+{va} m"
    if category == "NPA":
        ca, va = npa.get("ceiling_add_ft", 400), npa.get("vis_add_m", 1500)
        return h + ca, v + va, f"MDH {h}+{ca} ft, visibility {v}+{va} m"
    if category == "CIRCLING":
        c, v2, txt = circling_policy(h, v, rules)
        ca, va = npa.get("ceiling_add_ft", 400), npa.get("vis_add_m", 1500)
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
        m = edto_dispatch_minima(ap.category, ap.minimum_height_ft, ap.minimum_visibility_m, ctx.rules)
        if m is None:
            continue
        res.options.append(_inexperienced_alt(ctx, MinimaOption(m[0], m[1], f"{ap.label} ({ap.category}): {m[2]}",
                                                                [ap.label]), res))
    return res


# --------------------------------------------------------------------------- USA alternate table


def _usa_alternate(ctx: AirportContext, edto: bool = False) -> MinimaResult:
    """OM-A 10.1.5.4 USA table (p.345). ``edto``: US EDTO airport (operator 2026-11-17) - the 10.5.1.7.2 EDTO minima
    of each approach are computed first and the USA table is applied ON TOP of them (stacked). The CAT II / CAT III
    rows are fixed values, not increments: with EDTO the higher of the EDTO result and the fixed value is used."""
    if edto:
        res = MinimaResult("ALTERNATE", "OM-A 10.5.1.7.2 EDTO minima + OM-A 10.1.5.4 USA table (stacked)",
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
            return h, v, ""
        m = edto_dispatch_minima(ap.category, h, v, ctx.rules)
        if m is None:
            return None
        if ap.category == "CIRCLING" and R_CIRC not in res.rule_refs:
            res.rule_refs.append(R_CIRC)
        return m[0], m[1], f"EDTO {m[2]} = {m[0]} ft / {m[1]} m; then USA "

    ca1, va1 = one.get("ceiling_add_ft", 400), one.get("vis_add_m", 1600)
    for ap in base:
        st = start(ap)
        if st is None:
            continue
        h, v, first = st
        res.options.append(_inexperienced_alt(ctx, MinimaOption(
            h + ca1, v + va1, f"{ap.label}: {first}one facility {h}+{ca1} ft / {v}+{va1} m = {h + ca1} ft / "
            f"{v + va1} m", [ap.label], vis_kind="VIS"), res))
    ca2, va2 = two.get("ceiling_add_ft", 200), two.get("vis_add_m", 800)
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
            h + ca2, v + va2, f"{a.label} + {b.label}: {first}two facilities, higher {h} ft / {v} m +{ca2} ft / "
            f"+{va2} m = {h + ca2} ft / {v + va2} m", [a.label, b.label], vis_kind="VIS"), res))
    if cat23:
        for cat, row, dflt in (("CAT II", c2, (300, 1200, 1200)), ("CAT III", c3, (200, 800, 550))):
            c, v, rv = row.get("ceiling_ft", dflt[0]), row.get("vis_m", dflt[1]), row.get("rvr_m", dflt[2])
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


# --------------------------------------------------------------------------- Canada alternate table


def _rvr_as_visibility_note(ap: Approach, res: MinimaResult) -> None:
    if ap.vis_kind == "RVR":
        res.problems.append(f"{ap.label}: only an RVR ({ap.vis_text}) is entered - this table adds to the VISIBILITY "
                            "minimum, so the RVR value is used as visibility. Enter the chart visibility too "
                            "(e.g. 'RVR 18 or 1/2').")


def _canada_alternate(ctx: AirportContext, edto: bool = False) -> MinimaResult:
    """OM-A 10.1.5.4 Canada table. ``edto``: Canadian EDTO airport (operator 2026-11-17) - the 10.5.1.7.2 EDTO
    minima of each approach are computed first and the Canada table is applied ON TOP of them (stacked)."""
    if edto:
        res = MinimaResult("ALTERNATE", "OM-A 10.5.1.7.2 EDTO minima + OM-A 10.1.5.4 Canada table (stacked)",
                           rule_refs=[R_EDTO, R_CAN])
    else:
        res = MinimaResult("ALTERNATE", "OM-A 10.1.5.4 Canada alternate planning minima", rule_refs=[R_CAN, R_DEST])
    cands = [ap for ap in _candidates(ctx, res) if ap.alternate_minima_authorized]
    # CAT II / III need the LVO approval, crew qualification and their wind limits - with or without EDTO
    cat23 = _cat23_allowed(ctx, res)  # (audit 2026-11-20: was checked for EDTO only)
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
    for ap in cands:
        _rvr_as_visibility_note(ap, res)

    def opt(row: dict, ap: Approach, label: str) -> Optional[MinimaOption]:
        # each approach is evaluated with its OWN HAT and visibility (never the HAT of one approach combined with
        # the visibility of another); the best option wins, i.e. the lowest usable approach is used
        h, v = ap.minimum_height_ft or 0, ap.minimum_visibility_m or 0
        first = ""
        if edto:
            m = edto_dispatch_minima(ap.category, h, v, ctx.rules)
            if m is None:
                return None
            if ap.category == "CIRCLING" and R_CIRC not in res.rule_refs:
                res.rule_refs.append(R_CIRC)
            h, v = m[0], m[1]
            first = f"EDTO {m[2]} = {h} ft / {v} m; then Canada "
        elif ap.category == "CIRCLING":
            if R_CIRC not in res.rule_refs:
                res.rule_refs.append(R_CIRC)
            h, v, txt = circling_policy(h, v, ctx.rules)
            first = f"{txt}; then Canada "
        c = max(row["base_ceiling_ft"], h + row["add_ft"])
        sm = _published_sm(ap) if not first else None
        if sm is not None:
            # chart printed in statute miles and the table adds statute miles: add in SM, convert once - two rounded
            # halves (805 + 805 m) would require 1610 m for 1 SM = 1609 m (audit 2026-11-20)
            add_sm = round(row["add_m"] / M_PER_SM * 16) / 16
            vis = max(row["base_vis_m"], to_metres(sm + add_sm, "SM") or v + row["add_m"])
        else:
            vis = max(row["base_vis_m"], v + row["add_m"])
        return MinimaOption(c, vis, f"{ap.label}: {first}{label}: greater of {row['base_ceiling_ft']} ft / "
                            f"{row['base_vis_m']} m and {h}+{row['add_ft']} ft / {v}+{row['add_m']} m = {c} ft / {vis} m "
                            "(ground visibility)", [ap.label], vis_kind="VIS")

    def add(row: dict, ap: Approach, label: str) -> None:
        o = opt(row, ap, label)
        if o is not None:
            res.options.append(_inexperienced_alt(ctx, o, res))

    separate = {rwy_phys.get(ap.runway, ap.runway) for ap in prec}
    for ap in prec:
        if len(separate) >= 2 and p("two_precision"):
            add(p("two_precision"), ap, "two+ precision, separate runways")
        if p("one_precision"):
            add(p("one_precision"), ap, "one usable precision approach")
    if not prec and p("npa_only"):
        for ap in npa:
            add(p("npa_only"), ap, "non-precision only")
    return res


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
