"""Manual airport / minima entry dialog and runway-number heading fallback."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_editor_creates_airport_from_stub(qapp, tmp_path):
    from dispatch_assistant.data.approval_list import ApprovalEntry, validate
    from dispatch_assistant.ui.airport_editor import AirportEditorDialog
    from dispatch_assistant.ui.services import Services

    s = Services(tmp_path / "e.db")
    s.repo.store_approval_list("A320", validate([ApprovalEntry(1, "LLBG", "TLV")]), "T", "x", "0")
    assert s.repo.get_airport("LLBG").reference_stub
    d = AirportEditorDialog(s, "LLBG")
    d.name.setText("BEN GURION")
    d.rff.setValue(10)
    d._add_row(d.rwy, ["12", "3112", "45", "", "", "", "HIRL CL RCLM"])
    d._add_row(d.rwy, ["30", "3112", "45", "", "", "", "HIRL CL RCLM"])
    d._add_row(d.app, ["12", "ILS", "", "200", "550", "", ""])
    d._add_row(d.app, ["30", "RNP", "", "400", "1200", "", "N"])
    info = d.build()
    assert [a.category for a in info.approaches] == ["CAT I", "NPA"]
    assert info.approaches[1].alternate_minima_authorized is False
    s.repo.save_airport(info)
    a = s.repo.get_airport("LLBG")
    assert not a.reference_stub and len(a.runways) == 2 and "A320" in a.type_approvals


def test_editor_gs_out_minima(qapp, tmp_path):
    from dispatch_assistant.ui.airport_editor import AirportEditorDialog
    from dispatch_assistant.ui.services import Services

    d = AirportEditorDialog(Services(tmp_path / "g.db"), "ZZZZ")
    d.name.setText("TEST")
    d._add_row(d.rwy, ["12", "3000", "45", "", "", "", ""])
    d._add_row(d.app, ["12", "ILS", "CAT I", "200", "550", "IZZ", "Y", "380", "1300"])
    info = d.build()
    assert [(a.approach_type, a.category, a.minimum_height_ft) for a in info.approaches] == \
        [("ILS", "CAT I", 200), ("LOC", "NPA", 380)]
    d._add_row(d.app, ["12", "RNP", "", "400", "1500", "", "", "380", ""])
    with pytest.raises(ValueError):
        d.build()


def test_editor_validation(qapp, tmp_path):
    from dispatch_assistant.ui.airport_editor import AirportEditorDialog
    from dispatch_assistant.ui.services import Services

    d = AirportEditorDialog(Services(tmp_path / "v.db"), "ZZZZ")
    d.name.setText("TEST")
    d._add_row(d.rwy, ["12", "3000", "", "", "", "", ""])
    d._add_row(d.app, ["30", "ILS", "", "200", "550", "", ""])  # runway 30 not in table
    with pytest.raises(ValueError, match="not in the runway table"):
        d.build()


def test_heading_from_runway_number():
    from datetime import datetime, timedelta, timezone
    from dispatch_assistant.core.enums import CheckCategory, Status
    from dispatch_assistant.core.models import AirportDataInput, AirportInfo, Approach, Flight, Runway
    from dispatch_assistant.data.demo import demo_aircraft
    from dispatch_assistant.engine import assess_flight
    from dispatch_assistant.rules import RuleSet, default_rules

    now = datetime(2026, 11, 16, 10, tzinfo=timezone.utc)
    ap = AirportInfo("ZZZZ", "TEST", operating_hours="H24", rff_category=9,
                     runways=[Runway("27", None, 3000, 45, 3000, None, None, 3000)],
                     approaches=[Approach("27", "ILS", "ILS 27", 200, 550, [], True, "CAT I")])
    fl = Flight("T", (now + timedelta(hours=1)).date(), "ZZZZ", "ZZZZ", [], aircraft_type="DMO1",
                etd=now + timedelta(hours=1), eta=now + timedelta(hours=4))
    taf = f"TAF ZZZZ {now - timedelta(minutes=30):%d%H%M}Z {now:%d%H}/{now + timedelta(hours=24):%d%H} 27010KT 9999 SCT040"
    inp = {"ZZZZ": AirportDataInput("ZZZZ", "", taf, "NIL", entered_at=now)}
    fa = assess_flight(fl, {"ZZZZ": ap}.get, demo_aircraft()[0], inp, RuleSet(default_rules()), now=now)
    w = next(a for a in fa.airports if a.role.name == "DESTINATION").check(CheckCategory.WIND)
    assert w.status == Status.CONDITIONAL and any("runway number" in x for x in w.reasons)
