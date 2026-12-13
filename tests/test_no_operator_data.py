"""The installer is sold to other operators (operator 2026-12-07): the program carries no operator information
(name, flight numbers, registrations, fleet) - it comes from the imported OM-A rules pack. Uses fictional values."""

import ast
import re
import sys
from pathlib import Path

import pytest

from cleartogo.core.enums import Status
from cleartogo.core.models import AircraftType
from cleartogo.rules import oma_pack
from cleartogo.rules.oma_rev41 import SUPERSEDES, oma_aircraft, oma_rules
from cleartogo.rules.rule import RuleSet

ROOT = Path(__file__).resolve().parent.parent / "cleartogo"
FORBIDDEN = re.compile(r"(?i:israir)|\bCAAI\b|\bIAR ?\d|\bIAR \(|\bLLBG\b|(?i:\bisrael)|\b6H ?\d|\bISR ?\d|\b4X-?(?:[A-Z]{3}\b|\.\.\.)|OM-A Rev(ision)? ?\d|(?i:OMA_REV\d+\.pdf)")


def _shipped_strings(path: Path):
    """String constants of a module as compiled for the installer: docstrings and comments are left out
    (Nuitka --python-flag=no_docstrings)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            yield node.lineno, node.value


def test_the_installed_program_carries_no_operator_information():
    hits = []
    # the ClearToGo Setup Builder ships in the same installer (2026-12-12)
    for path in [*ROOT.rglob("*.py"), *(ROOT.parent / "setupbuilder").rglob("*.py")]:
        if path.name == "oma_rev41.py":  # left out of the installer (packaging/build.ps1)
            continue
        for line, text in _shipped_strings(path):
            if FORBIDDEN.search(text):
                hits.append(f"{path.relative_to(ROOT.parent)}:{line}: {text[:80]!r}")
    assert not hits, "Operator information in the installer:\n" + "\n".join(hits)


def test_registrations_and_fleet_are_in_the_pack_not_the_program():
    pack = oma_pack.parse_pack(oma_pack.make_pack(oma_rules(), SUPERSEDES, aircraft=oma_aircraft()))
    assert any(r.rule_id == "OPR-EDTO180-001" and r.parameters["registrations"] for r in pack.rules)
    assert {a.code for a in pack.aircraft} == {a.code for a in oma_aircraft()}
    a = next(x for x in pack.aircraft if x.code == "A330")
    assert a.min_runway_width_m == 45 and a.oma_family == "A330" and not a.is_demo
    assert "aircraft types" in pack.summary


def test_a_pack_made_before_the_fleet_was_added_still_imports():
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    data.pop("aircraft")
    assert oma_pack.parse_pack(data).aircraft == []


@pytest.mark.parametrize("bad, msg", [
    ({"name": "X"}, "code"),
    ({"code": "X1", "name": "X", "min_runway_width_m": "wide"}, "number"),
    ({"code": "X1", "name": "X", "max_crosswind_kt": True}, "number"),
    ({"code": "X1", "name": 5}, "text"),
])
def test_a_wrong_aircraft_in_a_pack_is_refused(bad, msg):
    data = oma_pack.make_pack(oma_rules(), SUPERSEDES)
    data["aircraft"] = [bad]
    with pytest.raises(oma_pack.PackError, match=msg):
        oma_pack.parse_pack(data)


def test_installed_program_takes_the_fleet_from_the_imported_pack(tmp_path, monkeypatch):
    """Without the OM-A module (installed application) the fleet comes from this computer's pack, else none."""
    from cleartogo.rules import library
    monkeypatch.setitem(sys.modules, "cleartogo.rules.oma_rev41", None)  # import fails as in the installer
    monkeypatch.setattr(oma_pack, "installed_pack_path", lambda: tmp_path / "oma_rules.json")
    oma_pack._cache.clear()
    assert library.oma_fleet() == []
    fleet = [AircraftType("XY1", "FICTIONAL JET", 2, data_source="OM-A: test", approach_category="C", oma_family="A320")]
    oma_pack.write_pack(tmp_path / "oma_rules.json", oma_rules(), SUPERSEDES, fleet)
    oma_pack._cache.clear()
    assert [a.code for a in library.oma_fleet()] == ["XY1"]
    oma_pack._cache.clear()


def test_an_incomplete_rule_base_makes_every_result_unknown():
    from cleartogo.engine.airport_engine import REQUIRED_OMA_RULES, oma_gate_checks
    full = RuleSet(oma_rules())
    assert oma_gate_checks(full) == []
    assert oma_gate_checks(RuleSet([]))[0].title == "OM-A rules not imported"
    part = RuleSet([r for r in oma_rules() if r.rule_id != "OMA-10.1.5.2.1-01"])  # no circling policy
    gate = oma_gate_checks(part)
    assert gate and gate[0].status == Status.UNKNOWN and "OMA-10.1.5.2.1-01" in gate[0].reasons[0]
    assert set(REQUIRED_OMA_RULES) <= {r.rule_id for r in oma_rules()}


def test_every_oma_rule_the_engine_reads_is_required():
    used = set()
    for path in (ROOT / "engine").glob("*.py"):
        used |= set(re.findall(r'"(OMA-[0-9A-Za-z.\-]+)"', path.read_text(encoding="utf-8")))
    # a name prefix ('OMA-REM-': the optional OM-A reminders, operator 2026-12-11) is not a rule the engine reads
    used = {u for u in used if not u.endswith("-")}
    from cleartogo.engine.airport_engine import REQUIRED_OMA_RULES
    assert used <= set(REQUIRED_OMA_RULES), sorted(used - set(REQUIRED_OMA_RULES))


def test_no_fleet_family_is_built_into_the_program():
    """The type drop-downs, the flight-plan type lookup, the list corrections and the RFF flow rule take the
    operator's families from the OM-A pack - no shipped module may carry them as fixed strings (operator
    2026-12-11)."""
    fams = {a.oma_family for a in oma_aircraft() if a.oma_family}
    assert fams
    hits = []
    for path in ROOT.rglob("*.py"):
        if path.name == "oma_rev41.py":  # left out of the installer
            continue
        for line, text in _shipped_strings(path):
            if text.strip().upper() in fams:
                hits.append(f"{path.relative_to(ROOT)}:{line}: {text!r}")
    assert not hits, "Fleet family fixed in the program:\n" + "\n".join(hits)


def test_fleet_families_come_from_the_pack_types_and_lists(tmp_path, monkeypatch):
    from cleartogo.data.database import Database
    from cleartogo.data.fleet import fleet_families
    from cleartogo.data.repository import Repository
    from cleartogo.rules import library
    monkeypatch.setitem(sys.modules, "cleartogo.rules.oma_rev41", None)  # installed application
    monkeypatch.setattr(oma_pack, "installed_pack_path", lambda: tmp_path / "oma_rules.json")
    oma_pack._cache.clear()
    try:
        assert library.oma_fleet() == []
        repo = Repository(Database(tmp_path / "f.db"))
        assert fleet_families(repo) == []  # a new customer without a pack: nothing built in
        oma_pack.write_pack(tmp_path / "oma_rules.json", oma_rules(), SUPERSEDES,
                            [AircraftType("XY1", "FICTIONAL JET", 2, data_source="OM-A: test", oma_family="XY10")])
        oma_pack._cache.clear()
        repo.save_aircraft(AircraftType("XY2", "FICTIONAL JET 2", 2, data_source="test", oma_family="xy20"))
        repo.save_aircraft(AircraftType("DMO9", "DEMO", 2, data_source="demo", oma_family="DMO", is_demo=True))
        assert fleet_families(repo) == ["XY10", "XY20"]  # demo types never appear
    finally:
        oma_pack._cache.clear()
