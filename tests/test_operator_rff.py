"""Operator 2026-11-29 (OPR-RFF-001): in Dispatch Flow, an A330 airport with RFF below category 8 (published or
lowered by NOTAM) is red; unknown RFF adds nothing; the A320 has no flow RFF check."""

from datetime import timedelta

import pytest

from dispatch_assistant.core.enums import Status
from dispatch_assistant.engine.flow import flow_summary

from test_oma_rules import NOW, ap, base, run


def _rows(aircraft, rff, notam_cat=None):
    airports, data = base(DEST=ap("DEST", rff=rff))
    if notam_cat is not None:
        s, e = NOW - timedelta(hours=1), NOW + timedelta(hours=30)
        data["DEST"] = (data["DEST"][0], data["DEST"][1],
                        f"A0001/26 NOTAMN\nQ) XXXX/QFFCH/IV/NBO/A/000/999/\nA) DEST B) {s:%y%m%d%H%M} "
                        f"C) {e:%y%m%d%H%M}\nE) RFF CAT {notam_cat}")
    fa = run(airports, data, aircraft)
    return {r.icao: r for r in flow_summary(fa)}


def _rff_items(row):
    return [w for w in row.why if w.startswith("RFF CAT")]


@pytest.mark.parametrize("aircraft,rff,notam,red", [
    ("A330", 7, None, True),      # published 7 < 8 -> red (OM-A alone would allow it with coordination)
    ("A330", 8, None, False),
    ("A330", 9, 7, True),         # NOTAM lowers to 7
    ("A330", None, None, False),  # unknown: nothing added in the flow
    ("A320", 5, None, False),     # no flow RFF check for the A320
])
def test_a330_rff_below_8_is_red(aircraft, rff, notam, red):
    row = _rows(aircraft, rff, notam)["DEST"]
    if red:
        assert row.status == Status.INVALID and _rff_items(row)
        assert "below CAT 8" in _rff_items(row)[0] and ("NOTAM" in _rff_items(row)[0]) == (notam is not None)
    else:
        assert not _rff_items(row)
