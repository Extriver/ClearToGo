"""Runways from the bundled OurAirports list where none are entered (operator 2026-12-05): NOT VERIFIED, never stored,
a wind result based on them is at most CONDITIONAL."""

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from dispatch_assistant.core.enums import CheckCategory, Status
from dispatch_assistant.core.models import REFERENCE_RUNWAYS, AirportInfo, Runway
from dispatch_assistant.data import geodata
from dispatch_assistant.data.database import Database
from dispatch_assistant.data.demo import demo_aircraft, demo_airports, demo_scenario
from dispatch_assistant.data.repository import Repository
from dispatch_assistant.engine import assess_flight
from dispatch_assistant.engine.checks import REFERENCE_NOTE
from dispatch_assistant.rules import RuleSet, default_rules

pytestmark = pytest.mark.reference_runways
NOW = datetime(2026, 11, 16, 10, 7, tzinfo=timezone.utc)


def test_bundled_list_has_true_headings_in_metres():
    rw = {r.designator: r for r in geodata.reference_runways("llbg")}
    assert {"03", "21", "08", "26", "12", "30"} <= set(rw)
    assert all(r.is_reference and r.data_source == REFERENCE_RUNWAYS for r in rw.values())
    assert 0 <= rw["12"].true_heading_deg < 360 and abs(rw["12"].true_heading_deg - rw["30"].true_heading_deg) > 170
    assert rw["08"].length_m and 1000 < rw["08"].length_m < 6000 and rw["08"].width_m
    assert geodata.reference_runways("XDMA") == [] and geodata.reference_runways("") == []


def test_repository_uses_list_only_without_entered_runways_and_never_stores_it(tmp_path):
    repo = Repository(Database(tmp_path / "r.db"))
    repo.save_airport(AirportInfo(icao="LLBG", name="Ben Gurion"))
    a = repo.get_airport("LLBG")
    assert a.runways and all(r.is_reference for r in a.runways)
    assert repo.get_airport("LLBG", reference_runways=False).runways == []
    repo.save_airport(a)  # e.g. airport header edited: the reference runways are not written
    assert repo.get_airport("LLBG", reference_runways=False).runways == []
    a.runways = [Runway("12", 121.0, 3112, 45)]  # entered by the dispatcher -> only these
    repo.save_airport(a)
    got = repo.get_airport("LLBG")
    assert [(r.designator, r.is_reference) for r in got.runways] == [("12", False)]


def _run(airports):
    f, d = demo_scenario(NOW)
    ac = {a.code: a for a in demo_aircraft()}
    return assess_flight(f, airports.get, ac.get(f.aircraft_type), d, RuleSet(default_rules()), now=NOW)


def test_wind_on_reference_runways_is_never_valid():
    base = {a.icao: a for a in demo_airports()}
    ref = {k: replace(a, runways=[replace(r, data_source=REFERENCE_RUNWAYS) for r in a.runways])
           for k, a in base.items()}
    before, after = _run(base), _run(ref)
    downgraded = 0
    for a0, a1 in zip(before.airports, after.airports):
        w0, w1 = a0.check(CheckCategory.WIND), a1.check(CheckCategory.WIND)
        assert REFERENCE_NOTE in a1.check(CheckCategory.RUNWAY).reasons
        if w1 is None or w1.status == Status.NOT_APPLICABLE:
            continue
        assert w1.status != Status.VALID
        if w0.status == Status.VALID:
            assert w1.status == Status.CONDITIONAL and REFERENCE_NOTE in w1.reasons  # same wind, other source
            downgraded += 1
    assert downgraded  # the demo has a wind result that was VALID with entered runways


# ------------------------------------------------------------------ Settings > Import Runway Records (OPR-RWY-001)

COLS = ["id", "airport_ref", "airport_ident", "length_ft", "width_ft", "surface", "lighted", "closed", "le_ident",
        "le_latitude_deg", "le_longitude_deg", "le_elevation_ft", "le_heading_degT", "le_displaced_threshold_ft",
        "he_ident", "he_latitude_deg", "he_longitude_deg", "he_elevation_ft", "he_heading_degT",
        "he_displaced_threshold_ft"]


def _ourairports_csv(n=1200, closed_first=False):
    """Fictional values in the OurAirports format, for real ICAO codes (the list is keyed on them)."""
    import csv
    import io
    codes = sorted(geodata.airport_icaos())[:n]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLS)
    for i, c in enumerate(codes):
        row = dict.fromkeys(COLS, "")
        row.update(id=i, airport_ident=c, length_ft=10000, width_ft=148, surface="ASP", lighted=1,
                   closed=1 if (closed_first and i == 0) else 0, le_ident="09", le_heading_degT=91.5,
                   he_ident="27", he_heading_degT=271.5)
        w.writerow([row[k] for k in COLS])
    # no heading listed: bearing between the thresholds (due north)
    w.writerow([9999, "", codes[1], 8000, 150, "CON", 0, 0, "18", 10.0, 20.0, "", "", "", "36", 9.9, 20.0, "", "", ""])
    return buf.getvalue().encode("utf-8"), codes


def test_import_converts_and_replaces_the_bundled_list(tmp_path, monkeypatch):
    from dispatch_assistant.data import runway_ref
    monkeypatch.setenv("DISPATCH_DATA_DIR", str(tmp_path))
    data, codes = _ourairports_csv(closed_first=True)
    info = runway_ref.install(data, tmp_path, geodata.airport_icaos(), "test file")
    assert info.airports == len(codes) - 1 and "test file" in info.text  # closed runway left out
    assert geodata.runway_list_path() == tmp_path / "runways.csv"
    rw = {r.designator: r for r in geodata.reference_runways(codes[1])}
    assert rw["09"].true_heading_deg == 91.5 and rw["09"].length_m == 3048 and rw["09"].width_m == 45
    assert abs(rw["36"].true_heading_deg - 180.0) < 0.5 or abs(rw["18"].true_heading_deg - 180.0) < 0.5
    assert geodata.reference_runways(codes[0]) == []
    assert "Imported OurAirports list" in geodata.runway_list_summary()


@pytest.mark.parametrize("data, why", [
    (b"icao,name\nLLBG,x\n", "not the OurAirports runway list"),
    (None, "Only 10 airports"),
    (b"\xff\xfe\x00bad", "not a text"),
])
def test_import_refuses_bad_lists_and_changes_nothing(tmp_path, data, why):
    from dispatch_assistant.data import runway_ref
    if data is None:
        data, _ = _ourairports_csv(n=10)
    with pytest.raises(runway_ref.RunwayListError, match=why):
        runway_ref.install(data, tmp_path, geodata.airport_icaos(), "x")
    assert not (tmp_path / "runways.csv").exists()


def test_settings_import_runway_records_button(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from dispatch_assistant.online.runway_fetch import RunwayFetch
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    monkeypatch.setenv("DISPATCH_DATA_DIR", str(tmp_path))
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[2]))
    win = MainWindow(Services(tmp_path / "s.db"))
    page = next(p for p in win.pages if type(p).__name__ == "SettingsPage")
    page.refresh()
    assert page.runway_btn.text() == "Import Runway Records"
    assert "Built-in OurAirports list" in page.runway_lbl.text()
    assert not page.import_runways()  # tests are offline: the failed download changes nothing
    assert "download failed" in warned[-1] or "network disabled" in warned[-1]
    data, codes = _ourairports_csv()
    assert page.import_runways(fetcher=lambda: RunwayFetch(data, "test"))
    assert "Imported OurAirports list" in page.runway_lbl.text() and "downloaded from OurAirports" in page.runway_lbl.text()
    f = tmp_path / "runways_dl.csv"
    f.write_bytes(data)
    assert page.import_runways_file(str(f)) and "file runways_dl.csv" in page.runway_lbl.text()
    win.close()


@pytest.fixture
def qapp():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
