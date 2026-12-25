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


def _xlsx(path, sheets: dict) -> None:
    """A minimal real .xlsx (shared strings + inline strings), written without any Excel library."""
    import zipfile
    from xml.sax.saxutils import escape
    shared: list[str] = []
    files = {}
    wb_sheets, rels = [], []
    for n, (name, rows) in enumerate(sheets.items(), start=1):
        xml_rows = []
        for r, row in enumerate(rows, start=1):
            cells = []
            for c, val in enumerate(row):
                ref = f"{chr(65 + c)}{r}"
                if val == "":
                    continue
                if c % 2:  # alternate shared and inline strings
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(val)}</t></is></c>')
                else:
                    shared.append(val)
                    cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
            xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
        files[f"xl/worksheets/sheet{n}.xml"] = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
                                                f'2006/main"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
        wb_sheets.append(f'<sheet name="{name}" sheetId="{n}" r:id="rId{n}"/>')
        rels.append(f'<Relationship Id="rId{n}" Type="worksheet" Target="worksheets/sheet{n}.xml"/>')
    files["xl/workbook.xml"] = ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                f'<sheets>{"".join(wb_sheets)}</sheets></workbook>')
    files["xl/_rels/workbook.xml.rels"] = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                                           f'relationships">{"".join(rels)}</Relationships>')
    files["xl/sharedStrings.xml"] = ('<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                                     + "".join(f"<si><t>{escape(s)}</t></si>" for s in shared) + "</sst>")
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)


def test_excel_list_with_headings_and_other_columns(tmp_path):
    from cleartogo.data.approval_list import parse_table
    f = tmp_path / "XY10 airports.xlsx"
    _xlsx(f, {"List": [["Fictional Air - authorised airports", ""], ["", ""],
                       ["No.", "Airport name", "IATA", "ICAO", "Remarks"],
                       ["1", "Fictional One", "XAA", "XDMA", ""], ["2", "Fictional Two", "XAB", "xdmb", "seasonal"],
                       ["3", "Broken", "XAC", "XDM", ""], ["", "", "", "", ""]]})
    es = parse_table(f)
    assert [(e.icao, e.iata) for e in es] == [("XDMA", "XAA"), ("XDMB", "XAB"), ("", "")]
    assert es[2].needs_review and "row 6" in es[2].source_ref  # never guessed - kept for review


def test_excel_list_with_two_column_pairs_and_csv_without_headings(tmp_path):
    from cleartogo.data.approval_list import parse_table
    f = tmp_path / "pairs.xlsx"
    _xlsx(f, {"A": [["ICAO", "IATA", "ICAO", "IATA"], ["XDMA", "XAA", "XDMB", "XAB"], ["XDMB", "XAB", "XDMA", "XAA"]]})
    es = parse_table(f)
    assert len(es) == 4 and all(e.icao and not e.issues for e in es)  # repetition is expected in pair tables
    c = tmp_path / "list.csv"
    c.write_text("XDMA;XAA;Fictional One\nXDMB;XAB;Fictional Two\n", encoding="utf-8")
    assert [(e.icao, e.iata) for e in parse_table(c)] == [("XDMA", "XAA"), ("XDMB", "XAB")]


def test_table_files_that_cannot_be_read_are_refused_clearly(tmp_path):
    from cleartogo.data.approval_list import parse_table
    old = tmp_path / "list.xls"
    old.write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(ValueError, match="save the list as .xlsx"):
        parse_table(old)
    junk = tmp_path / "names.csv"
    junk.write_text("Name,Town\nFictional,Somewhere\n", encoding="utf-8")
    with pytest.raises(ValueError, match="No ICAO column"):
        parse_table(junk)
    fake = tmp_path / "fake.xlsx"
    fake.write_text("not a zip", encoding="utf-8")
    with pytest.raises(ValueError, match="not a readable Excel"):
        parse_table(fake)


def test_repository_imports_an_excel_list(tmp_path):
    f = tmp_path / "list.xlsx"
    _xlsx(f, {"S": [["ICAO", "IATA"], ["EGLL", "LHR"], ["XDMA", "XAA"]]})
    repo = Repository(Database(tmp_path / "e.db"))
    res = repo.import_approval_list("XY10", f, "FICTIONAL")
    assert res["rows"] == 2 and repo.approval_families_loaded() == ["XY10"]
    assert repo.get_airport("EGLL").type_approvals["XY10"]["markings"] == []


def test_operator_removes_duplicates_and_adds_notes():
    # operator 2026-12-25 (Q15): duplicates listed by mistake dropped (first row kept); notes are information only
    from cleartogo.data.approval_list import operator_fixes
    es = [E(1, "XAAA", "AAA"), E(2, "XBBB", "BBB"), E(3, "XAAA", "AAA"), E(4, "XCCC", "CC")]
    es.append(E(5, "XEEE", ""))
    es.append(E(7, "XGGG", "GGG"))
    operator_fixes(es, [["XCCC", "CC", "XCCC", "CCC", "fictional IATA"]], ["XAAA"], {"XBBB": "closed in 2020"},
                   ["XEEE"], ["XGGG"])                                  # XGGG taken off the list
    validate(es)
    assert [e.row for e in es] == [1, 2, 4, 5] and not any(e.issues for e in es)   # XEEE: no IATA, not an issue
    assert "no IATA code" in es[3].note and validate([E(6, "XFFF", "")])[0].issues == ["IATA code missing"]
    assert es[1].note == "OPERATOR NOTE: closed in 2020" and es[2].iata == "CCC"


def test_a_new_pack_corrects_the_stored_list_without_a_new_import(tmp_path, monkeypatch):
    from cleartogo.core.enums import RuleSourceType
    from cleartogo.rules.rule import Rule, RuleSet
    repo = Repository(Database(tmp_path / "r.db"))
    es = validate([E(1, "XAAA", "AA"), E(2, "XBBB", "BBB"), E(3, "XBBB", "BBB"), E(4, "XDDD", "DDD")])
    repo.store_approval_list("XY10", es, "FICTIONAL", "list.pdf", "abc")
    monkeypatch.setattr(repo, "load_ruleset", lambda: RuleSet([]))
    assert repo.reapply_approval_fixes() == 0                       # no fixes: nothing touched
    rule = Rule("OPR-APL-001", "test", "", RuleSourceType.DISPATCHER, "Airports",
                parameters={"corrections": {"XY10": [["XAAA", "AA", "XAAA", "AAA", "fictional"]]},
                            "remove_duplicates": {"XY10": ["XBBB"]}, "notes": {"XY10": {"XDDD": "closed"}}})
    monkeypatch.setattr(repo, "load_ruleset", lambda: RuleSet([rule]))
    assert repo.reapply_approval_fixes() == 1
    rows = repo.approval_entries("XY10")
    assert [(r.row_no, r.iata, r.needs_review) for r in rows] == [(1, "AAA", False), (2, "BBB", False),
                                                                    (4, "DDD", False)]
    assert "closed" in rows[2].note
    assert repo.reapply_approval_fixes() == 0                       # applied once only
    assert len([x for x in repo.approval_lists() if x.aircraft_family == "XY10"]) == 2   # old list kept inactive
