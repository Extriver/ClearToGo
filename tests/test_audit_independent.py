"""Safety audit 2026-11-20: independent expected-result tests (docs/AUDIT_2026-11-20.md).

Every expected value below is a LITERAL worked out by hand from the OM-A text (page cited), never computed by the
application. Boundaries are tested at the minimum (passes - 'at or above', OM-A p.343) and one reportable step below
(fails). All airports and minima are FICTIONAL.

Hand calculations (OM-A Rev 41):
  10.1.5.2.8 (p.341) VIS->RVR factor, day: HI approach + runway lighting 1.5, other lighting 1.0, none 1.0.
  10.1.5.2.10 (p.342) inexperienced captain: destination DH = max(DH + 100, 300); vis = max(vis + 750, 1500);
      alternates: planning minima but not below 300 ft / 1500 m; no VIS/RVR conversion. Operator 2026-11-23
      (Q43): at EDTO and destination alternates + 100 ft / + 750 m ON TOP of the planning minimum (min 300 / 1500).
  10.1.5.4 CAAI table (p.343): CAT I alternate -> non-precision RVR, ceiling >= MDH; NPA -> RVR + 1000 m, MDH + 200 ft.
  10.1.5.4 USA (p.345): one facility + 400 ft / + 1 SM (1600 m); two facilities (different runway numbers) + 200 ft /
      + 1/2 SM (800 m) to the higher of the two.
  10.1.5.4 Canada (p.346): one precision: greater of 600-2 and HAT + 300 / vis + 1 SM; two precision to separate
      runways: greater of 400-1 and HAT + 200 / vis + 1/2 SM.
  10.5.1.7.2 EDTO (p.707): precision DH + 200 ft, vis + 800 m; NPA MDH + 400 ft, vis + 1500 m.
  10.1.5.2.4 (p.330-333) CAT I, approach lights out: + 50 ft, + 1200 m (operator: full amount).
"""

from datetime import timedelta

import pytest

from dispatch_assistant.core.enums import AirportRole, CheckCategory, Status
from dispatch_assistant.core.models import Approach, Runway

from test_oma_rules import ETD, NOW, ap, base, run, taf

V, I, U = Status.VALID, Status.INVALID, Status.UNKNOWN
ROLE = {"DEST": AirportRole.DESTINATION, "ALT1": AirportRole.DESTINATION_ALTERNATE}
R4 = [Runway("09", 90, 3000, 45, 3000, 3000, 3000, 3000), Runway("27", 270, 3000, 45, 3000, 3000, 3000, 3000),
      Runway("18", 180, 3000, 45, 3000, 3000, 3000, 3000), Runway("36", 360, 3000, 45, 3000, 3000, 3000, 3000)]


def assess(icao, apps, body, country="Testland", inexp=False, edto=False, rwys=None, notam="NIL", taf_raw=None):
    over = {icao: ap(icao, country=country, apps=[Approach(**a.__dict__) for a in apps],
                     **({"rwys": rwys} if rwys else {}))}
    airports, data = base(**over)
    data[icao] = (data[icao][0], taf_raw if taf_raw is not None else taf(icao, body), notam)
    fk = {"commander_category": "INEXPERIENCED"} if inexp else {}
    role = ROLE[icao]
    if edto:
        fk.update(registration_override="4X-ABI", edto=True, edto_diversion_time_min=110, edto_alternates=[icao],
                  edto_eep=ETD + timedelta(minutes=60), edto_exp=ETD + timedelta(minutes=120),
                  edto_alternate_windows={icao: [60, 120]})
        role = AirportRole.EDTO_ALTERNATE
    fa = run(airports, data, **fk)
    a = next(x for x in fa.airports if x.icao == icao and x.role == role)
    pm = a.flags.get("planning_min") or {}
    return a.check(CheckCategory.WEATHER).status, pm.get("ceiling_ft"), pm.get("vis_m"), a


ILS = Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I")                       # RVR 550, lighting not entered
ILSH = Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I", lighting_class="HI")
ILSV = Approach("27", "ILS", "ILS 27", 200, 800, [], True, "CAT I", vis_kind="VIS")
RNPH = Approach("27", "RNP", "RNP 27", 500, 2000, [], False, "NPA", lighting_class="HI")  # RVR 2000
RNPO = Approach("27", "RNP", "RNP 27", 500, 2000, [], False, "NPA", lighting_class="OTHER")
RNPV = Approach("27", "RNP", "RNP 27", 500, 2000, [], False, "NPA", vis_kind="VIS")
U27 = Approach("27", "ILS", "ILS 27", 200, 805, [], True, "CAT I", vis_kind="VIS", vis_text="1/2 SM")
U09 = Approach("09", "ILS", "ILS 09", 250, 1207, [], True, "CAT I", vis_kind="VIS", vis_text="3/4 SM")
C36 = Approach("36", "ILS", "ILS 36", 200, 805, [], True, "CAT I", vis_kind="VIS", vis_text="1/2 SM")


CASES = [
    # id, icao, approaches, TAF body, kwargs, expected status, expected ceiling, expected visibility (m)
    # destination CAT I: RVR 550; HI factor 1.5 -> 400 m vis = 600 RVR passes, 350 m = 525 fails (p.341)
    ("dest-HI-400", "DEST", [ILSH], "27008KT 0400 BKN040", {}, V, 0, 550),
    ("dest-HI-350", "DEST", [ILSH], "27008KT 0350 BKN040", {}, I, 0, 550),
    # lighting not entered -> lights assumed serviceable (OPR-LGT-001, operator 2026-11-21 Q33): HI row, x 1.5
    ("dest-default-400", "DEST", [ILS], "27008KT 0400 BKN040", {}, V, 0, 550),
    ("dest-default-350", "DEST", [ILS], "27008KT 0350 BKN040", {}, I, 0, 550),
    # inexperienced destination: max(550+750, 1500) = 1500 m visibility, no conversion (p.342)
    ("dest-inexp-1500", "DEST", [ILS], "27008KT 1500 BKN040", {"inexp": True}, V, 0, 1500),
    ("dest-inexp-1400", "DEST", [ILS], "27008KT 1400 BKN040", {"inexp": True}, I, 0, 1500),
    # CAAI CAT I alternate -> NPA RVR 2000, ceiling >= MDH 500; HI 1.5: 1400 m = 2100 passes, 1300 = 1950 fails
    ("caai-cat1-1400", "ALT1", [ILSH, RNPH], "27008KT 1400 BKN005", {}, V, 500, 2000),
    ("caai-cat1-1300", "ALT1", [ILSH, RNPH], "27008KT 1300 BKN005", {}, I, 500, 2000),
    ("caai-cat1-bkn004", "ALT1", [ILSH, RNPH], "27008KT 1400 BKN004", {}, I, 500, 2000),
    # same with an inexperienced captain (operator 2026-11-23, Q43): + 100 ft / + 750 m on top -> 600 ft / 2750 m,
    # compared as visibility (p.342 no conversion)
    ("caai-cat1-inexp-2750", "ALT1", [ILSH, RNPH], "27008KT 2750 BKN006", {"inexp": True}, V, 600, 2750),
    ("caai-cat1-inexp-2700", "ALT1", [ILSH, RNPH], "27008KT 2700 BKN006", {"inexp": True}, I, 600, 2750),
    ("caai-cat1-inexp-bkn005", "ALT1", [ILSH, RNPH], "27008KT 2750 BKN005", {"inexp": True}, I, 600, 2750),
    # CAAI NPA: RVR 2000+1000 = 3000, MDH 500+200 = 700; HI: 2000 m = 3000 passes, 1900 = 2850 fails
    ("caai-npa-2000", "ALT1", [RNPH], "27008KT 2000 BKN007", {}, V, 700, 3000),
    ("caai-npa-1900", "ALT1", [RNPH], "27008KT 1900 BKN007", {}, I, 700, 3000),
    ("caai-npa-bkn006", "ALT1", [RNPH], "27008KT 2000 BKN006", {}, I, 700, 3000),
    # other lighting factor 1.0: 3000 m passes, 2900 fails
    ("caai-npa-other-3000", "ALT1", [RNPO], "27008KT 3000 BKN007", {}, V, 700, 3000),
    ("caai-npa-other-2900", "ALT1", [RNPO], "27008KT 2900 BKN007", {}, I, 700, 3000),
    # EDTO precision, chart VIS 800: 400 ft / 1600 m (p.707)
    ("edto-ils-1600", "ALT1", [ILSV], "27008KT 1600 BKN004", {"edto": True}, V, 400, 1600),
    ("edto-ils-1500", "ALT1", [ILSV], "27008KT 1500 BKN004", {"edto": True}, I, 400, 1600),
    ("edto-ils-bkn003", "ALT1", [ILSV], "27008KT 1600 BKN003", {"edto": True}, I, 400, 1600),
    # EDTO NPA, chart VIS 2000: 900 ft / 3500 m
    ("edto-npa-3500", "ALT1", [RNPV], "27008KT 3500 BKN009", {"edto": True}, V, 900, 3500),
    ("edto-npa-3400", "ALT1", [RNPV], "27008KT 3400 BKN009", {"edto": True}, I, 900, 3500),
    # EDTO + inexperienced (Q43): EDTO 400 ft / 550+800 = 1350 m, then + 100 ft / + 750 m = 500 ft / 2100 m (VIS)
    ("edto-inexp-2100", "ALT1", [ILS], "27008KT 2100 BKN005", {"edto": True, "inexp": True}, V, 500, 2100),
    ("edto-inexp-2000", "ALT1", [ILS], "27008KT 2000 BKN005", {"edto": True, "inexp": True}, I, 500, 2100),
    ("edto-inexp-bkn004", "ALT1", [ILS], "27008KT 2100 BKN004", {"edto": True, "inexp": True}, I, 500, 2100),
    # EDTO + Canada (two precision, separate runways) + inexperienced: 600 ft / 2410 m + 100 / + 750 = 700 / 3160
    ("edto-can-inexp", "ALT1", [U27, C36], "36008KT 3SM BKN007",
     {"country": "CA", "edto": True, "inexp": True, "rwys": R4}, V, 700, 3160),
    ("edto-can-inexp-bkn006", "ALT1", [U27, C36], "36008KT 3SM BKN006",
     {"country": "CA", "edto": True, "inexp": True, "rwys": R4}, I, 700, 3160),
    # USA one facility: 600 ft / 805+1600 = 2405 m; 1 1/2 SM (2414) passes, 1 1/4 SM (2012) fails
    ("usa-1fac-1.5sm", "ALT1", [U27], "27008KT 1 1/2SM OVC006", {"country": "US"}, V, 600, 2405),
    ("usa-1fac-1.25sm", "ALT1", [U27], "27008KT 1 1/4SM OVC006", {"country": "US"}, I, 600, 2405),
    ("usa-1fac-ovc005", "ALT1", [U27], "27008KT 2SM OVC005", {"country": "US"}, I, 600, 2405),
    # USA two facilities (27 and 09: different numbers): higher 250 ft / 1207 m + 200 / + 800 = 450 ft / 2007 m
    ("usa-2fac-1.25sm", "ALT1", [U27, U09], "27008KT 1 1/4SM BKN005", {"country": "US"}, V, 450, 2007),
    ("usa-2fac-1sm", "ALT1", [U27, U09], "27008KT 1SM BKN005", {"country": "US"}, I, 450, 2007),
    ("usa-2fac-bkn004", "ALT1", [U27, U09], "27008KT 1 1/2SM BKN004", {"country": "US"}, I, 450, 2007),
    # Canada one precision: greater of 600-2 (3219 m) and 500 ft / 1 1/2 SM -> 600 ft / 3219 m
    ("can-1p-2sm", "ALT1", [U27], "27008KT 2SM BKN006", {"country": "CA"}, V, 600, 3219),
    ("can-1p-1.5sm", "ALT1", [U27], "27008KT 1 1/2SM BKN006", {"country": "CA"}, I, 600, 3219),
    # 09/27 is ONE physical runway -> not 'separate runways' -> still the one-precision row
    ("can-same-rwy", "ALT1", [U27, Approach("09", "ILS", "ILS 09", 200, 805, [], True, "CAT I", vis_kind="VIS",
                                            vis_text="1/2 SM")], "27008KT 1SM BKN004", {"country": "CA"}, I, 600, 3219),
    # Canada two precision, separate runways 27 and 36: greater of 400-1 and 400 ft / 1 SM -> 400 ft / 1609 m
    ("can-2p-1sm", "ALT1", [U27, C36], "36008KT 1SM BKN004", {"country": "CA", "rwys": R4}, V, 400, 1609),
    ("can-2p-3/4sm", "ALT1", [U27, C36], "36008KT 3/4SM BKN004", {"country": "CA", "rwys": R4}, I, 400, 1609),
    ("can-2p-bkn003", "ALT1", [U27, C36], "36008KT 1SM BKN003", {"country": "CA", "rwys": R4}, I, 400, 1609),
    # EDTO + Canada stacked: EDTO 400 ft / 805+800 = 1605 m; Canada one precision: max(600, 700) / max(3219, 3214)
    ("edto-can-bkn007", "ALT1", [U27], "27008KT 2SM BKN007", {"country": "CA", "edto": True}, V, 700, 3219),
    ("edto-can-bkn006", "ALT1", [U27], "27008KT 2SM BKN006", {"country": "CA", "edto": True}, I, 700, 3219),
    # EDTO + USA stacked: EDTO 400 ft / 1605 m; USA one facility + 400 / + 1600 = 800 ft / 3205 m
    ("edto-usa-2sm", "ALT1", [U27], "27008KT 2SM BKN008", {"country": "US", "edto": True}, V, 800, 3205),
    ("edto-usa-bkn007", "ALT1", [U27], "27008KT 3SM BKN007", {"country": "US", "edto": True}, I, 800, 3205),
    ("edto-usa-1.75sm", "ALT1", [U27], "27008KT 1 3/4SM BKN008", {"country": "US", "edto": True}, I, 800, 3205),
    # USA destination, precision: ceiling at or above DH (p.343) - OVC002 passes, OVC001 fails
    ("usa-dest-ovc002", "DEST", [U27], "27008KT 1SM OVC002", {"country": "US"}, V, 200, 805),
    ("usa-dest-ovc001", "DEST", [U27], "27008KT 1SM OVC001", {"country": "US"}, I, 200, 805),
]


@pytest.mark.parametrize("cid,icao,apps,body,kw,status,ceiling,vis", CASES, ids=[c[0] for c in CASES])
def test_independent_expected_minima(cid, icao, apps, body, kw, status, ceiling, vis):
    st, c, v, _ = assess(icao, apps, body, **kw)
    assert (c, v) == (ceiling, vis), f"{cid}: requirement {c} ft / {v} m, expected {ceiling} ft / {vis} m"
    assert st == status, f"{cid}: {st.value}, expected {status.value}"


def test_independent_als_penalty_cat1():
    # RWY 27 approach lights out -> CAT I 550 + 1200 = 1750 m (p.330-333, full amount)
    s, e = NOW - timedelta(hours=1), NOW + timedelta(days=2)
    n = f"A0001/26 NOTAMN\nQ) XXXX/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {s:%y%m%d%H%M} C) {e:%y%m%d%H%M}\nE) RWY 27 ALS U/S"
    st, c, v, _ = assess("DEST", [ILS], "27008KT 9999 BKN040", notam=n)
    assert v == 1750 and st == V


@pytest.mark.parametrize("why,taf_raw", [
    ("no TAF", ""),
    ("unreadable TAF", "TAF ALT1 XXXXXX GARBAGE"),
    ("expired TAF", taf("ALT1", "27008KT 9999 SCT040", start=NOW - timedelta(hours=30))),
    ("TAF ends before the window", f"TAF ALT1 {NOW - timedelta(minutes=30):%d%H%M}Z {NOW:%d%H}/"
                                   f"{NOW + timedelta(hours=2):%d%H} 27008KT 9999 SCT040"),
    ("no cloud group", taf("ALT1", "27008KT 9999")),
])
def test_independent_missing_weather_is_never_valid(why, taf_raw):
    st, *_ = assess("ALT1", [ILSV], "", edto=True, taf_raw=taf_raw)
    assert st == U, why


@pytest.mark.parametrize("e_text,q", [("RWY 09/27 CLSD", "QMRLC"), ("AD CLSD", "QFALC")])
def test_independent_closures_are_invalid(e_text, q):
    s, e = NOW - timedelta(hours=1), NOW + timedelta(days=2)
    n = f"A0001/26 NOTAMN\nQ) XXXX/{q}/IV/NBO/A/000/999/\nA) DEST B) {s:%y%m%d%H%M} C) {e:%y%m%d%H%M}\nE) {e_text}"
    *_, a = assess("DEST", [ILS, RNPV], "27008KT 9999 BKN040", notam=n)
    assert a.status == I
