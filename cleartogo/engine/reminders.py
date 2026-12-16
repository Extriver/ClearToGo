"""OM-A reminders (operator 2026-12-11): requirements of the airline's OM-A that the application cannot compute -
'Airport XXXX: daylight operations only', 'EDTO flights: brief the crew on ...' - shown on every matching flight as
an item the dispatcher must check (CONDITIONAL, ticked 'Checked' in Dispatch Flow). Never ignored, never decided by
the application.

A reminder is an OM-A rule ``OMA-REM-<nnn>`` (made with ClearToGo Setup Builder, carried by the OM-A rules pack).
Parameters (every list empty = no restriction):
    text       the requirement, as the OM-A gives it
    airports   ICAO codes
    countries  airport countries, as written in the airport records (the OM-A names them; not derived)
    roles      DEPARTURE / DESTINATION / DESTINATION_ALTERNATE / TAKEOFF_ALTERNATE / ENROUTE_ALTERNATE /
               EDTO_ALTERNATE
    aircraft   aircraft families (OM-A table keys, e.g. the type columns)
    edto_only  only on EDTO flights
A reminder without airports, countries or roles concerns the whole flight: it is shown once, on the departure.
Where the information to decide is missing (aircraft type or airport country unknown) the reminder is shown."""

from __future__ import annotations

from ..core.enums import AirportRole, CheckCategory, Status
from ..core.models import CheckResult
from .context import AirportContext

PREFIX = "OMA-REM-"
ROLES = {r.name for r in AirportRole}


def _upper_list(v) -> list[str]:
    return [str(x).strip().upper() for x in (v or []) if str(x).strip()] if isinstance(v, list) else []


def reminder_rules(rules) -> list:
    """Active reminder rules, in ID order (reading them records them as used by the assessment)."""
    ids = sorted(r.rule_id for r in rules.all() if r.rule_id.startswith(PREFIX))
    return [r for r in (rules.get(rid) for rid in ids) if r is not None]


def applies(params: dict, icao: str, role: AirportRole, family: str, country: str, edto: bool) -> tuple[bool, str]:
    """(shown for this airport, why it is shown although not certain - '' when certain)."""
    airports, countries = _upper_list(params.get("airports")), _upper_list(params.get("countries"))
    roles, aircraft = _upper_list(params.get("roles")), _upper_list(params.get("aircraft"))
    unsure = []
    if params.get("edto_only") and not edto:
        return False, ""
    if aircraft:
        if not family:
            unsure.append("aircraft type not known")
        elif family.upper() not in aircraft:
            return False, ""
    if not (airports or countries or roles):
        return role == AirportRole.DEPARTURE, "; ".join(unsure)  # whole flight: once
    if roles and role.name not in roles:
        return False, ""
    if airports and icao.upper() not in airports:
        return False, ""
    if countries:
        if not country.strip():
            unsure.append("airport country not recorded")
        elif country.strip().upper() not in countries:
            return False, ""
    return True, "; ".join(unsure)


def reminder_text(rule) -> str:
    text = " ".join(str(rule.parameters.get("text") or rule.description or rule.title).split())
    ref = f"OM-A {rule.section}" if rule.section.strip() else rule.rule_id
    return f"OM-A reminder ({ref}): {text}"


def _region_items(ctx: AirportContext, r: CheckResult) -> None:
    """USA / Canada airports (operator sheet OPR-USCAN-001, 2026-12-16): approach category from Vref (an item to
    check when Vref is not entered) and the sheet's notes (information)."""
    from . import region_rules
    region = ctx.airport.region if ctx.airport else ""
    s = region_rules.sheet(ctx.rules, region)
    if not s:
        return
    r.rule_refs.append(region_rules.R_USCAN)
    r.details.append(f"{region_rules.NAMES[region]} airport: calculated per the operator's USA / Canada sheet "
                     "(OPR-USCAN-001).")
    ac = ctx.flags.get("approach_category") or {}
    if ac.get("note"):
        if ac.get("vref") is None:
            r.status = Status.CONDITIONAL
            r.reasons.append(f"Approach category ({region_rules.NAMES[region]}): {ac['note']}")
        else:
            r.details.append(ac["note"])
    for n in s.get("notes") or []:
        r.details.append(f"{region_rules.NAMES[region]}: {n}")


def check_reminders(ctx: AirportContext) -> CheckResult:
    rules = reminder_rules(ctx.rules)
    r = CheckResult(CheckCategory.REMINDER, Status.VALID, title="OM-A reminders")
    _region_items(ctx, r)
    if not rules:
        r.details.append("No OM-A reminders in the rule base.")
        return r
    ac = ctx.aircraft
    family = (ac.oma_family or ac.code) if ac else ""
    country = ctx.airport.country if ctx.airport else ""
    for rule in rules:
        shown, unsure = applies(rule.parameters, ctx.icao, ctx.role, family, country, bool(ctx.flight.edto))
        if not shown:
            continue
        r.status = Status.CONDITIONAL
        r.reasons.append(reminder_text(rule) + (f" (shown: {unsure})" if unsure else ""))
        r.rule_refs.append(rule.rule_id)
    if not any(x.startswith("OM-A reminder") for x in r.reasons):
        r.details.append("No OM-A reminder applies here.")
    return r
