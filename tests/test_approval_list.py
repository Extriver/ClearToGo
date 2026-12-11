import pytest

from cleartogo.data.approval_list import ApprovalEntry, validate
from cleartogo.data.fleet import family_in_name

pymupdf = pytest.importorskip("pymupdf")

from cleartogo.data.database import Database  # noqa: E402
from cleartogo.data.repository import Repository  # noqa: E402


def E(row, a, b):
    return ApprovalEntry(row, a, b)


def test_validation_flags_without_correcting():
    es = validate([E(1, "LLBG", "TLV"), E(2, "HYD", "VOHS"), E(3, "PEK", "ZBA"), E(4, "EPWA", "WA"),
                   E(5, "EYKI", ""), E(6, "LPFR", "FAO"), E(7, "EKVG", "FAO"), E(8, "UWKD", "KZN"),
                   E(9, "UWKD", "KZN")])
    by = {e.row: e for e in es}
    assert by[1].icao == "LLBG" and not by[1].issues
    assert by[2].icao == "VOHS" and by[2].iata == "HYD" and "swapped" in by[2].issues[0]
    assert by[3].icao == "" and by[3].needs_review
    assert by[4].icao == "EPWA" and "incomplete" in by[4].issues[0]
    assert "missing" in by[5].issues[0]
    assert any("also listed under EKVG" in i for i in by[6].issues)
    assert any("duplicate" in i for i in by[8].issues) and any("duplicate" in i for i in by[9].issues)


def test_a330_transcription():
    from cleartogo.data.approval_list import cross_check
    from cleartogo.rules.oma_rev41 import a330_entries
    es = a330_entries()
    icaos = {e.icao for e in es if e.icao}
    assert {"KJFK", "BIKF", "ZBAA", "VOHS", "ZSPD", "ZGSZ", "HTZA", "LIMC", "EPRZ"} <= icaos
    assert len(es) == 34 * 2 + 22 + 11 + 3 + 18
    bkk = next(e for e in es if e.iata == "BKK")  # operator correction: ICAO added
    assert bkk.icao == "VTBS" and not bkk.needs_review and "OPERATOR CORRECTION" in bkk.note
    lfpg = next(e for e in es if e.icao == "LFPG")
    assert lfpg.iata == "CDG" and "'CGD'" in lfpg.note  # source value kept in the note
    assert not any("duplicate" in i for e in es for i in e.issues)  # pair table - repetition expected
    cross_check(es, {"UCFM": {"FRU"}, "LFPG": {"CDG"}}, "A320")
    assert any("differs from the A320" in i for e in es if e.icao == "UCFM" for i in e.issues)
    assert not any("differs from the A320" in i for e in es if e.icao == "LFPG" for i in e.issues)
    for icao, iata in (("VOHS", "HYD"), ("ZSPD", "PVG"), ("ZGSZ", "SZX")):
        e = next(x for x in es if x.icao == icao)
        assert e.iata == iata and not e.issues and "OPERATOR CORRECTION" in e.note


def test_a320_corrections():
    from cleartogo.data.approval_list import apply_corrections, corrections_table
    from cleartogo.rules.oma_rev41 import oma_rules
    rows = next(r for r in oma_rules() if r.rule_id == "OPR-APL-001").parameters["corrections"]["A320"]
    es = [E(1, "PEK", "ZBA"), E(2, "LLBG", "TLV")]
    apply_corrections(es, corrections_table(rows), lambda e: (e.raw_icao, e.raw_iata))
    validate(es)
    assert es[0].icao == "ZBAA" and es[0].iata == "PEK" and not es[0].issues and "'PEK' / 'ZBA'" in es[0].note
    assert es[1].icao == "LLBG" and not es[1].note


def test_family_in_name_uses_the_fleet_of_this_computer():
    fams = ["XY10", "XY20"]  # fictional families
    assert family_in_name("XY10.pdf", fams) == "XY10"
    assert family_in_name("xy-20 3.pdf", fams) == "XY20"
    assert family_in_name("A320.pdf", fams) is None  # nothing built into the program
    assert family_in_name("XY10 XY20.pdf", fams) is None  # ambiguous: the dispatcher chooses


def _make_list_pdf(path):
    doc = pymupdf.open()
    p = doc.new_page(width=300, height=200)
    p.insert_text((50, 30), "ICAO", fontsize=8)
    p.insert_text((100, 30), "IATA", fontsize=8)
    rows = [("LLBG", "TLV", (0, 0, 0), None), ("UUEE", "SVO", (1, 0, 0), None), ("EGLL", "LHR", (0, 0, 0), 0.65)]
    for i, (a, b, col, fill) in enumerate(rows):
        y = 50 + i * 15
        if fill is not None:
            p.draw_rect(pymupdf.Rect(48, y - 9, 130, y + 3), color=None, fill=(fill, fill, fill))
        p.insert_text((50, y), a, fontsize=8, color=col)
        p.insert_text((100, y), b, fontsize=8, color=col)
    doc.save(str(path))


def test_import_and_lookup(tmp_path):
    pdf = tmp_path / "A320.pdf"
    _make_list_pdf(pdf)
    repo = Repository(Database(tmp_path / "x.db"))
    res = repo.import_approval_list("A320", pdf, "TEST A320 LIST")
    assert res["rows"] == 3 and res["matched"] == 3 and res["red"] == 1 and res["grey"] == 1
    assert repo.approval_families_loaded() == ["A320"]
    stub = repo.get_airport("UUEE")  # not in airport DB -> reference stub with approval
    assert stub.reference_stub and stub.type_approvals["A320"]["markings"] == ["RED TEXT"]
    assert repo.get_airport("EGLL").type_approvals["A320"]["markings"] == ["GREY SHADING"]
    assert repo.get_airport("LLBG").type_approvals["A320"]["markings"] == []
    assert repo.get_airport("KJFK") is None
    # re-import replaces the active list
    repo.import_approval_list("A320", pdf, "TEST A320 LIST v2")
    assert len([x for x in repo.approval_lists() if x.active]) == 1
    assert len(repo.approval_entries("A320")) == 3


def test_import_applies_the_operator_corrections_from_the_rule_base(tmp_path, monkeypatch):
    """The corrections come from rule OPR-APL-001 (OM-A pack), never from the program; other families untouched."""
    from cleartogo.core.enums import RuleSourceType
    from cleartogo.rules.rule import Rule, RuleSet
    pdf = tmp_path / "list.pdf"
    _make_list_pdf(pdf)
    repo = Repository(Database(tmp_path / "c.db"))
    rule = Rule("OPR-APL-001", "test", "", RuleSourceType.DISPATCHER, "Airports",
                parameters={"corrections": {"XY10": [["UUEE", "SVO", "UUEE", "XXA", "fictional correction"]]}})
    monkeypatch.setattr(repo, "load_ruleset", lambda: RuleSet([rule]))
    repo.import_approval_list("xy10", pdf, "FICTIONAL")
    fixed = next(e for e in repo.approval_entries("xy10") if e.icao == "UUEE")
    assert fixed.iata == "XXA" and "fictional correction" in fixed.note
    repo.import_approval_list("XY20", pdf, "FICTIONAL 2")
    assert next(e for e in repo.approval_entries("XY20") if e.icao == "UUEE").iata == "SVO"
    monkeypatch.setattr(repo, "load_ruleset", lambda: RuleSet([]))  # a customer without the rule: nothing corrected
    repo.import_approval_list("XY10", pdf, "FICTIONAL 3")
    assert next(e for e in repo.approval_entries("XY10") if e.icao == "UUEE").iata == "SVO"
