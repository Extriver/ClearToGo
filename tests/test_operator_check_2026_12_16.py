"""Operator check 2026-12-16: the USA / Canada sheet (OPR-USCAN-001) on top of the other penalties, EDTO stacking,
wind not removing an alternate runway, OM-A 10.1.5.2.4 removed. Every expected value is worked out BY HAND below
(never computed by the application). All airports and minima are FICTIONAL.

Conversions (core.units.to_metres): 1/2 SM = 805 m, 3/4 SM = 1207 m, 1 SM = 1609 m, 1 1/2 SM = 2414 m,
2 SM = 3219 m, RVR 1600 ft = 488 m, RVR 1800 ft = 549 m.
EDTO (OM-A 10.5.1.7.2): precision + 200 ft / + 800 m. Inexperienced captain at an alternate: not below 300 ft and
(USA / Canada sheet) 1 SM. Canada sheet: two precision (separate runways) + 200 ft / + 1/2 SM to the LOWER minima,
not below 400 ft / 1 SM; one precision + 300 ft / + 1 SM, not below 600 ft / 2 SM. USA sheet: one NAVAID + 400 ft /
+ 1 SM; two NAVAIDs (different runways) + 200 ft / + 1/2 SM to the HIGHER minima.
"""

from datetime import timedelta

import pytest

from cleartogo.core.enums import CheckCategory, Status
from cleartogo.core.models import Approach

from test_audit_independent import R4, assess
from test_oma_rules import NOW

V, I, U, C = Status.VALID, Status.INVALID, Status.UNKNOWN, Status.CONDITIONAL


def ils(rwy, dh, vis_sm_text, metres):
    return Approach(rwy, "ILS", f"ILS {rwy}", dh, metres, [], True, "CAT I", vis_kind="VIS", vis_text=vis_sm_text)


A27 = ils("27", 200, "1/2 SM", 805)   # like the chart in the operator's screenshot: DA(H) 641'(200'), V1/2
B36 = ils("36", 300, "3/4 SM", 1207)  # a second precision approach to a separate runway
U09 = ils("09", 250, "3/4 SM", 1207)  # same runway as 27 (09/27): not 'separate'

SCENARIOS = [
    # id, icao, approaches, TAF, kwargs, expected ceiling, expected visibility
    # 1 Canada EDTO, experienced, two precision: EDTO of A 400 ft / 1605 m (the lower), + 200 ft / + 805 m =
    #   600 ft / 2410 m (floor 400 ft / 1609 m met). One-precision row would be 700 ft / 3219 m -> 600 / 2410 used.
    ("can-edto-2p", "ALT1", [A27, B36], {"country": "CA", "edto": True, "rwys": R4}, 600, 2410),
    # 2 the screenshot: same, inexperienced captain: 300 ft / 1609 m -> EDTO 500 ft / 2409 m -> + 200 / + 805 =
    #   700 ft / 3214 m
    ("can-edto-2p-inexp", "ALT1", [A27, B36], {"country": "CA", "edto": True, "inexp": True, "rwys": R4}, 700, 3214),
    # 3 Canada EDTO, one precision, inexperienced: 500 ft / 2409 m + 300 ft / + 1609 m = 800 ft / 4018 m
    #   (floor 600 ft / 3219 m met)
    ("can-edto-1p-inexp", "ALT1", [A27], {"country": "CA", "edto": True, "inexp": True}, 800, 4018),
    # 4 Canada destination alternate, two precision: lower 200 ft / 1/2 SM + 200 ft / + 1/2 SM = 400 ft / 1 SM
    #   (1609 m), floor 400 ft / 1 SM -> 400 / 1609
    ("can-alt-2p", "ALT1", [A27, B36], {"country": "CA", "rwys": R4}, 400, 1609),
    # 5 Canada destination alternate, 09 and 27 are ONE runway -> one precision: 200 + 300 = 500 ft, 1/2 + 1 =
    #   1 1/2 SM; floor 600 ft / 2 SM -> 600 ft / 3219 m
    ("can-alt-same-rwy", "ALT1", [A27, U09], {"country": "CA", "rwys": R4}, 600, 3219),
    # 6 USA EDTO, one NAVAID: EDTO 400 ft / 1605 m + 400 ft / + 1609 m = 800 ft / 3214 m
    ("usa-edto-1nav", "ALT1", [A27], {"country": "US", "edto": True}, 800, 3214),
    # 7 USA destination alternate, one NAVAID: 200 + 400 = 600 ft; 1/2 + 1 = 1 1/2 SM = 2414 m
    ("usa-alt-1nav", "ALT1", [A27], {"country": "US"}, 600, 2414),
    # 8 USA destination alternate, two NAVAIDs to different runways (27 and 36): higher 300 ft / 1207 m + 200 ft /
    #   + 805 m = 500 ft / 2012 m; better than one NAVAID (600 ft / 2414 m)
    ("usa-alt-2nav", "ALT1", [A27, B36], {"country": "US", "rwys": R4}, 500, 2012),
    # 9 outside the USA / Canada, EDTO: EDTO increment only, chart minima (no 10.1.5.2.4 floor):
    #   200 + 200 = 400 ft, 805 + 800 = 1605 m
    ("other-edto", "ALT1", [A27], {"edto": True}, 400, 1605),
]


@pytest.mark.parametrize("cid,icao,apps,kw,ceiling,vis", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_hand_calculated_minima(cid, icao, apps, kw, ceiling, vis):
    _, c, v, a = assess(icao, apps, "27005KT 9999 BKN050", **kw)
    assert (c, v) == (ceiling, vis), f"{cid}: app {c} ft / {v} m, hand {ceiling} ft / {vis} m"


@pytest.mark.parametrize("cid,icao,apps,kw,ceiling,vis", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_forecast_at_and_below_the_minimum(cid, icao, apps, kw, ceiling, vis):
    """A forecast exactly at the minimum passes; 100 ft lower fails (OM-A p.343: at or above)."""
    cig = f"BKN{(ceiling + 99) // 100:03d}"
    low = f"BKN{(ceiling + 99) // 100 - 1:03d}"
    vis_txt = f"{max(vis, 1):04d}" if vis < 9999 else "9999"
    ok, *_ = assess(icao, apps, f"27005KT {vis_txt} {cig}", **kw)
    bad, *_ = assess(icao, apps, f"27005KT {vis_txt} {low}", **kw)
    assert ok in (V, C), cid
    assert bad == I, cid


def test_wind_does_not_remove_the_second_precision_approach():
    # scenario 2 with 35 kt across runway 36: 36 still counts -> 700 ft / 3214 m (not one-precision 800 / 4018)
    _, c, v, a = assess("ALT1", [A27, B36], "27035KT 9999 BKN050", country="CA", edto=True, inexp=True, rwys=R4)
    assert (c, v) == (700, 3214)


def test_cat1_notam_outage_no_penalty_but_review():
    # OM-A 10.1.5.2.4 removed: approach lights out adds nothing; the outage is a review item (CONDITIONAL)
    t0, t1 = NOW - timedelta(hours=1), NOW + timedelta(days=2)
    n = (f"A0001/26 NOTAMN\nQ) XXXX/QLAAS/IV/NBO/A/000/999/\nA) DEST B) {t0:%y%m%d%H%M} C) {t1:%y%m%d%H%M}\n"
         "E) RWY 27 ALS U/S")
    _, c, v, a = assess("DEST", [A27], "27005KT 9999 BKN050", country="CA", notam=n)
    calc = a.flags["minima_calc"][0]
    assert calc["landing"][:2] == [200, 805]
    assert not any(s["layer"] == "EQUIPMENT" for s in calc["steps"])
    assert any(s["layer"] == "REVIEW" and "no OM-A penalty" in s["text"] for s in calc["steps"])
    assert a.check(CheckCategory.APPROACH).status == C


def test_canada_cat1_rvr_floor_1800_ft():
    # chart RVR 1600 ft (488 m) at a Canadian destination: raised to the sheet's RVR 1800 ft (549 m)
    ap = Approach("27", "ILS", "ILS 27", 200, 488, [], True, "CAT I", vis_kind="RVR", vis_text="RVR 1600 FT")
    _, c, v, a = assess("DEST", [ap], "27005KT 9999 BKN050", country="CA")
    assert a.flags["minima_calc"][0]["landing"][:2] == [200, 549]


def test_edto_blank_country_is_unknown():
    st, *_ = assess("ALT1", [A27], "27005KT 9999 BKN050", country="", edto=True)
    assert st == U


def test_report_lines_of_the_screenshot_case():
    import re
    from cleartogo.reports.html_report import minima_summary
    *_, a = assess("ALT1", [A27, B36], "27005KT 9999 BKN050", country="CA", edto=True, inexp=True, rwys=R4)
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", minima_summary(a)))
    for line in ("1. Chart (Jeppesen) 200 ft 1/2 SM = 805 m", "Inexperienced captain 300 ft 1609 m",
                 "EDTO increment 500 ft 2409 m", "EDTO planning 700 ft VIS 3214 m",
                 "+200 ft / +805 m: Canada sheet on top"):
        assert line in t, (line, t)
    assert "10.1.5.2.4" not in t


def test_steps_are_numbered_without_gaps():
    # screenshot 2026-12-19 (BIKF): no company-minimum line -> steps were 1, 3, 3
    import re
    from cleartogo.reports.html_report import minima_rows
    _, _, _, a = assess("ALT1", [A27], "27005KT 9999 BKN050", edto=True)
    labels = [r[0] for r in minima_rows(a)[2]]
    assert [int(re.match(r"(\d+)\.", x)[1]) for x in labels] == list(range(1, len(labels) + 1)), labels
