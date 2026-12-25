"""FICTIONAL demonstration data.

Every airport, aircraft type, weather report and NOTAM in this module is
invented for software testing. ICAO-like codes use the unassigned 'X' prefix
(XDMA, XDMB, XDMC, XDMD) so they cannot be mistaken for real aerodromes.

Weather and NOTAM texts are generated relative to the current UTC time so the
demo scenario is always "current" when loaded.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from ..core.models import AircraftType, AirportDataInput, AirportInfo, Approach, Flight, Runway

DEMO_SOURCE = "FICTIONAL DEMO DATA (cleartogo.data.demo)"
DEMO_DATA_SOURCE_LABEL = "FICTIONAL DEMO DATA - not for operational use"


def demo_airports() -> list[AirportInfo]:
    return [
        AirportInfo(
            icao="XDMA", name="DEMO ALPHA INTERNATIONAL (FICTIONAL)", iata="XDA", country="Demoland",
            jurisdiction="DEMO-AUTH", elevation_ft=150, latitude=32.0, longitude=34.9,
            operating_hours="H24", rff_category=9, is_demo=True, data_source=DEMO_DATA_SOURCE_LABEL,
            oma_category="A", authorized_uses=["DESTINATION", "ALTERNATE"],
            runways=[
                Runway("09", 92, 3200, 45, 3200, 3400, 3200, 3100, "ASPHALT", "HIRL, CL, RCLM, ALS CAT I"),
                Runway("27", 272, 3200, 45, 3200, 3400, 3200, 3000, "ASPHALT", "HIRL, CL, RCLM, ALS CAT I"),
            ],
            approaches=[
                Approach("09", "ILS", "ILS Z RWY 09", 200, 550, ["IAL"], True, "CAT I", approach_lighting="FULL", vis_kind="RVR"),
                Approach("27", "ILS", "ILS RWY 27", 200, 550, ["IAZ"], True, "CAT I", approach_lighting="FULL", vis_kind="RVR"),
                Approach("27", "RNP", "RNP RWY 27 (LNAV)", 350, 1200, [], False, "NPA", approach_lighting="FULL", vis_kind="RVR"),
            ],
        ),
        AirportInfo(
            icao="XDMB", name="DEMO BRAVO REGIONAL (FICTIONAL)", iata="XDB", country="Demoland",
            jurisdiction="DEMO-AUTH", elevation_ft=420, operating_hours="H24", rff_category=8, is_demo=True,
            data_source=DEMO_DATA_SOURCE_LABEL, oma_category="A", authorized_uses=["DESTINATION", "ALTERNATE"],
            runways=[
                Runway("12", 118, 2800, 45, 2800, 2800, 2800, 2650, "ASPHALT", "HIRL, CL, RCLM, ALS CAT I"),
                Runway("30", 298, 2800, 45, 2800, 2800, 2800, 2700, "ASPHALT", "HIRL, RCLM, SALS"),
            ],
            approaches=[
                Approach("12", "ILS", "ILS RWY 12", 200, 550, ["IBR"], True, "CAT I", approach_lighting="FULL", vis_kind="RVR"),
                Approach("30", "RNP", "RNP RWY 30 (LNAV)", 420, 1500, [], False, "NPA", approach_lighting="FULL", vis_kind="RVR"),
                Approach("30", "VOR", "VOR RWY 30", 480, 1600, ["BRV"], False, "NPA", approach_lighting="FULL", vis_kind="RVR"),
            ],
        ),
        AirportInfo(
            icao="XDMC", name="DEMO CHARLIE FIELD (FICTIONAL)", iata="XDC", country="Demoland",
            jurisdiction="DEMO-AUTH", elevation_ft=90, operating_hours="H24", rff_category=7, is_demo=True,
            data_source=DEMO_DATA_SOURCE_LABEL, oma_category="B", authorized_uses=["ALTERNATE"],
            runways=[
                Runway("06", 58, 2600, 45, 2600, 2600, 2600, 2600, "CONCRETE", "HIRL, RCLM"),
                Runway("24", 238, 2600, 45, 2600, 2600, 2600, 2450, "CONCRETE", "HIRL, CL, RCLM, ALS CAT I"),
            ],
            approaches=[
                Approach("24", "ILS", "ILS RWY 24", 200, 550, ["ICH"], True, "CAT I", approach_lighting="FULL", vis_kind="RVR"),
                Approach("24", "RNP", "RNP RWY 24 (LNAV)", 360, 1300, [], False, "NPA", approach_lighting="FULL", vis_kind="RVR"),
                Approach("06", "VOR", "VOR RWY 06", 500, 1800, ["CHV"], False, "NPA", approach_lighting="FULL", vis_kind="RVR"),
            ],
        ),
        AirportInfo(
            icao="XDMD", name="DEMO DELTA MUNICIPAL (FICTIONAL)", iata="XDD", country="Demoland",
            jurisdiction="DEMO-AUTH", elevation_ft=1200, operating_hours="H24", rff_category=7, is_demo=True,
            data_source=DEMO_DATA_SOURCE_LABEL, oma_category="A", authorized_uses=["ALTERNATE"],
            runways=[
                Runway("17", 172, 2400, 45, 2400, 2400, 2400, 2300, "ASPHALT", "MIRL, RCLM"),
                Runway("35", 352, 2400, 45, 2400, 2400, 2400, 2300, "ASPHALT", "MIRL, RCLM"),
            ],
            approaches=[
                Approach("35", "RNP", "RNP RWY 35 (LNAV)", 300, 1000, [], False, "NPA", approach_lighting="FULL", vis_kind="RVR"),
                Approach("17", "NDB", "NDB RWY 17", 650, 2000, ["DL"], False, "NPA", approach_lighting="FULL", vis_kind="RVR"),
            ],
        ),
    ]


def oma_aircraft() -> list[AircraftType]:
    """The operator's fleet types: built into the source copy (``oma_rev41.py``), else from this computer's OM-A
    rules pack. The installer carries no operator fleet (operator 2026-12-07)."""
    from ..rules.library import oma_fleet
    return oma_fleet()




def _builtin_fleet_record(ac: AircraftType) -> bool:
    """A fleet record made by the application (source copy / OM-A pack), not by the operator: its data source starts
    with the OM-A reference ("OM-A: 2.3.1/..."; before 2026-12-07 it had the operator's name in front)."""
    return "OM-A: 2.3.1" in ac.data_source[:40]


def demo_aircraft() -> list[AircraftType]:
    return [
        AircraftType("DMO1", "DEMO TWIN JET (FICTIONAL)", 2, max_crosswind_kt=30, max_tailwind_kt=10,
                     min_runway_length_m=2000, min_runway_width_m=30, required_rff_category=7, is_demo=True, approach_category="C",
                     data_source=DEMO_DATA_SOURCE_LABEL),
        AircraftType("DMO2", "DEMO WIDEBODY (FICTIONAL)", 2, max_crosswind_kt=35, max_tailwind_kt=10,
                     min_runway_length_m=2700, min_runway_width_m=45, required_rff_category=9, is_demo=True, approach_category="C",
                     data_source=DEMO_DATA_SOURCE_LABEL),
    ]


# --------------------------------------------------------------------------- scenario


def _ddhhmm(d: datetime) -> str:
    return f"{d:%d%H%M}"


def _ddhh(d: datetime) -> str:
    return f"{d:%d%H}"


def _notam_dt(d: datetime) -> str:
    return f"{d:%y%m%d%H%M}"


def _floor_hour(d: datetime) -> datetime:
    return d.replace(minute=0, second=0, microsecond=0)


def demo_scenario(now: Optional[datetime] = None) -> tuple[Flight, dict[str, AirportDataInput]]:
    """Return the demo flight and the (fictional) operational data per airport."""
    now = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    etd = now + timedelta(minutes=90)
    etd = etd.replace(minute=(etd.minute // 5) * 5)
    eta = etd + timedelta(hours=3, minutes=30)
    obs = now.replace(minute=20 if now.minute >= 20 else 50) - (timedelta(hours=0) if now.minute >= 20
                                                                  else timedelta(hours=1))
    issue = _floor_hour(now) - timedelta(minutes=40)
    v_from = _floor_hour(now)
    v_to = v_from + timedelta(hours=24)
    yy = now.year % 100

    flight = Flight(
        flight_number="DMO101", flight_date=etd.date(), departure="XDMA", destination="XDMB",
        alternates=["XDMC", "XDMD"], registration="X-DEMO", aircraft_type="DMO1", etd=etd, eta=eta,
        commander_name="DEMO CAPTAIN", commander_category="EXPERIENCED", edto=False,
        remarks="FICTIONAL DEMONSTRATION FLIGHT", is_demo=True,
        std=etd, sta=eta, times_basis="STD/STA",
    )

    # --- XDMA departure: good weather; runway closure scheduled outside the window; cancelled NOTAM
    sched_start = (etd + timedelta(hours=6)).hour
    sched_end = (sched_start + 2) % 24
    xdma = AirportDataInput(
        icao="XDMA", is_demo=True, source=DEMO_SOURCE, entered_at=now,
        metar_raw=f"METAR XDMA {_ddhhmm(obs)}Z 25008KT 9999 FEW030 18/09 Q1015 NOSIG",
        taf_raw=(f"TAF XDMA {_ddhhmm(issue)}Z {_ddhh(v_from)}/{_ddhh(v_to)} 26010KT 9999 FEW030 "
                 f"BECMG {_ddhh(v_from + timedelta(hours=10))}/{_ddhh(v_from + timedelta(hours=12))} 30015KT"),
        notam_raw=(
            f"A0201/{yy:02d} NOTAMN\n"
            f"Q) XDZZ/QMRLC/IV/NBO/A/000/999/3200N03454E005\n"
            f"A) XDMA B) {_notam_dt(now - timedelta(days=1))} C) {_notam_dt(now + timedelta(days=10))}\n"
            f"D) DAILY {sched_start:02d}00-{sched_end:02d}00\n"
            f"E) RWY 09/27 CLSD DUE TO MAINT\n\n"
            f"A0202/{yy:02d} NOTAMN\n"
            f"Q) XDZZ/QMXLC/IV/M/A/000/999/3200N03454E005\n"
            f"A) XDMA B) {_notam_dt(now - timedelta(hours=5))} C) {_notam_dt(now + timedelta(days=3))} EST\n"
            f"E) TWY B BTN TWY B2 AND B4 CLSD\n\n"
            f"A0190/{yy:02d} NOTAMN\n"
            f"Q) XDZZ/QOBCE/IV/M/A/000/005/3200N03454E005\n"
            f"A) XDMA B) {_notam_dt(now - timedelta(days=4))} C) {_notam_dt(now + timedelta(days=4))}\n"
            f"E) CRANE ERECTED 450M S OF THR RWY 27, HGT 180FT AMSL, LGTD\n\n"
            f"A0203/{yy:02d} NOTAMC A0190/{yy:02d}\n"
            f"Q) XDZZ/QOBXX/IV/M/A/000/005/3200N03454E005\n"
            f"A) XDMA B) {_notam_dt(now - timedelta(hours=2))}\n"
            f"E) CRANE REMOVED"
        ),
    )

    # --- XDMB destination: ILS RWY 12 U/S; TEMPO low cloud around ETA; wind favours RWY 30
    t_start = _floor_hour(eta) - timedelta(hours=1)
    t_end = _floor_hour(eta) + timedelta(hours=2)
    xdmb = AirportDataInput(
        icao="XDMB", is_demo=True, source=DEMO_SOURCE, entered_at=now,
        metar_raw=f"METAR XDMB {_ddhhmm(obs)}Z 29012KT 9999 SCT025 BKN040 16/10 Q1012",
        taf_raw=(f"TAF XDMB {_ddhhmm(issue)}Z {_ddhh(v_from)}/{_ddhh(v_to)} 30012G22KT 9999 SCT025 BKN040 "
                 f"TEMPO {_ddhh(t_start)}/{_ddhh(t_end)} 2000 -RA BR BKN003 "
                 f"PROB30 TEMPO {_ddhh(t_start)}/{_ddhh(t_end)} TSRA BKN012CB"),
        notam_raw=(
            f"B0455/{yy:02d} NOTAMN\n"
            f"Q) XDZZ/QICAS/I/NBO/A/000/999/3130N03500E025\n"
            f"A) XDMB B) {_notam_dt(now - timedelta(hours=2))} C) {_notam_dt(now + timedelta(days=2))} EST\n"
            f"E) ILS RWY 12 U/S\n\n"
            f"B0460/{yy:02d} NOTAMN\n"
            f"Q) XDZZ/QLPAS/IV/NBO/A/000/999/3130N03500E005\n"
            f"A) XDMB B) {_notam_dt(now - timedelta(hours=6))} C) {_notam_dt(now + timedelta(days=1))}\n"
            f"E) PAPI RWY 30 U/S"
        ),
    )

    # --- XDMC alternate: good weather, RFF reduced by NOTAM below aircraft requirement
    xdmc = AirportDataInput(
        icao="XDMC", is_demo=True, source=DEMO_SOURCE, entered_at=now,
        metar_raw=f"METAR XDMC {_ddhhmm(obs)}Z 24010KT CAVOK 20/08 Q1014",
        taf_raw=f"TAF XDMC {_ddhhmm(issue)}Z {_ddhh(v_from)}/{_ddhh(v_to)} 24010KT 9999 SCT040",
        notam_raw=(
            f"C0077/{yy:02d} NOTAMN\n"
            f"Q) XDZZ/QFFCH/IV/NBO/A/000/999/3115N03430E005\n"
            f"A) XDMC B) {_notam_dt(now - timedelta(days=1))} C) {_notam_dt(now + timedelta(days=5))}\n"
            f"E) RFF CAT REDUCED TO CAT 5"
        ),
    )

    # --- XDMD alternate: prevailing fog after BECMG; NOTAM not machine-interpretable
    b_start = _floor_hour(eta) - timedelta(hours=3)
    xdmd = AirportDataInput(
        icao="XDMD", is_demo=True, source=DEMO_SOURCE, entered_at=now,
        metar_raw=f"METAR XDMD {_ddhhmm(obs)}Z 18006KT 6000 BR SCT008 BKN015 11/10 Q1018",
        taf_raw=(f"TAF XDMD {_ddhhmm(issue)}Z {_ddhh(v_from)}/{_ddhh(v_to)} 18006KT 6000 BR BKN015 "
                 f"BECMG {_ddhh(b_start)}/{_ddhh(b_start + timedelta(hours=1))} 1200 BR OVC004"),
        notam_raw=(
            f"D0310/{yy:02d} NOTAMN\n"
            f"Q) XDZZ/QXXXX/IV/NBO/A/000/999/3050N03520E005\n"
            f"A) XDMD B) {_notam_dt(now - timedelta(days=2))} C) PERM\n"
            f"E) SEE AIP SUP 045/{yy:02d} FOR PROCEDURES DURING CONSTRUCTION PHASE 2"
        ),
    )
    return flight, {"XDMA": xdma, "XDMB": xdmb, "XDMC": xdmc, "XDMD": xdmd}


def seed_reference_data(repo) -> dict[str, int]:
    """Insert demo airports/aircraft that do not exist yet, and sync rules. Never overwrites."""
    added_ap = 0
    existing = set(repo.airport_codes())
    for a in demo_airports():
        current = repo.get_airport(a.icao, reference_runways=False) if a.icao in existing else None
        if current is None:
            repo.save_airport(a)
            added_ap += 1
        elif current.is_demo and current != a:
            repo.save_airport(a)  # fictional demo records are refreshed to the current definition
    added_ac = sync_oma_aircraft(repo, demo_aircraft())
    added_rules = repo.sync_default_rules()
    try:  # the operator's list corrections from the OM-A pack reach the stored lists (OPR-APL-001)
        repo.reapply_approval_fixes()
    except Exception:  # never stop the start for this
        pass
    return {"airports": added_ap, "aircraft": added_ac, "rules": added_rules}


def sync_oma_aircraft(repo, extra: Optional[list[AircraftType]] = None) -> int:
    """Insert the operator fleet types (source copy / imported OM-A pack) and the given extra types that do not exist
    yet; refresh a built-in fleet record, keeping a tailwind value the operator may have entered. Returns the number
    added. Records the operator created themselves are never changed."""
    added = 0
    existing = {a.code: a for a in repo.list_aircraft()}
    for ac in (extra or []) + oma_aircraft():
        cur = existing.get(ac.code)
        if cur is None:
            repo.save_aircraft(ac)
            added += 1
        elif _builtin_fleet_record(cur) and cur != ac:
            if cur.max_tailwind_kt is not None:
                ac.max_tailwind_kt = cur.max_tailwind_kt
            if cur.default_vref_kt is not None:          # the operator's default Vref is kept too
                ac.default_vref_kt = cur.default_vref_kt
            repo.save_aircraft(ac)
    return added
