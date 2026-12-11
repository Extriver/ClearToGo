"""Security test 2026-12-11 (penetration test of the files a customer imports): OM-A rules pack, data backup,
authorised airports list (Excel / CSV) and the OurAirports runway list. A hostile or damaged file is refused with a
message - never a crash, a hang, a full memory, a file written outside the data folder or a rule made operational."""

import json
import zipfile
from datetime import datetime

import pytest

from cleartogo.core.enums import RuleSourceType, Severity, VerificationStatus
from cleartogo.core.models import AircraftType
from cleartogo.data import approval_list, backup, runway_ref
from cleartogo.rules import oma_pack
from cleartogo.rules.oma_pack import PackError, make_pack, read_pack
from cleartogo.rules.rule import Rule


def _pack() -> dict:
    r = Rule("OMA-9.9-01", "Fictional test rule", "Test only.", RuleSourceType.OMA, "Test", section="9.9",
             parameters={"limit": 10}, severity=Severity.RESTRICTIVE, verification_status=VerificationStatus.DRAFT)
    ac = AircraftType("XY10", "Example jet", 2, 30.0, None, 1800, 45, 6, is_demo=False, data_source="test",
                      approach_category="C", oma_family="XY1A")
    return make_pack([r], {}, now=datetime(2026, 12, 11), aircraft=[ac])


def _write(tmp_path, data, raw: bytes | None = None):
    p = tmp_path / "pack.json"
    p.write_bytes(raw if raw is not None else json.dumps(data).encode())
    return p


def test_the_fictional_pack_is_accepted(tmp_path):
    assert read_pack(_write(tmp_path, _pack())).rules[0].rule_id == "OMA-9.9-01"


@pytest.mark.parametrize("raw", [
    b'{"format":"cleartogo/oma-rules","x":' + b"[" * 100000 + b"]" * 100000 + b"}",  # RecursionError
    b'{"format":"cleartogo/oma-rules","x":' + b"9" * 5000 + b"}",                       # int digit limit
    b"\xff\xfe garbage",
])
def test_unreadable_pack_files_are_refused_not_crashing(tmp_path, raw):
    with pytest.raises(PackError):
        read_pack(_write(tmp_path, None, raw))


def test_an_oversized_pack_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(oma_pack, "MAX_PACK_BYTES", 100)
    with pytest.raises(PackError, match="too large"):
        read_pack(_write(tmp_path, _pack()))


@pytest.mark.parametrize("status", ["VERIFIED", "SYSTEM"])
def test_a_pack_cannot_make_a_rule_operational(tmp_path, status):
    d = _pack()
    d["rules"][0]["verification_status"] = status
    with pytest.raises(PackError, match=status):
        read_pack(_write(tmp_path, d))


def test_a_pack_cannot_switch_off_the_safety_rules(tmp_path):
    d = _pack()
    d["supersedes"] = {"SYS-001": ["OMA-9.9-01"]}
    with pytest.raises(PackError, match="SYS-"):
        read_pack(_write(tmp_path, d))


@pytest.mark.parametrize("key,value", [
    ("max_crosswind_kt", float("inf")), ("max_crosswind_kt", 1e308), ("engine_count", -5),
    ("min_runway_length_m", True), ("code", "DMO1"),
])
def test_impossible_aircraft_values_are_refused(tmp_path, key, value):
    d = _pack()
    d["aircraft"][0][key] = value
    with pytest.raises(PackError):
        read_pack(_write(tmp_path, None, json.dumps(d).encode()))  # json.dumps writes Infinity


def test_is_active_must_be_true_or_false(tmp_path):
    d = _pack()
    d["rules"][0]["is_active"] = "false"  # bool('false') is True
    with pytest.raises(PackError):
        read_pack(_write(tmp_path, d))


# ---------------------------------------------------------------- data backup

MAN = json.dumps({"format": backup.FORMAT, "format_version": 1, "created": "2026-12-11T00:00:00",
                  "contents": ["database"]})
DB = b"SQLite format 3\x00" + b"\x00" * 1000


def _zip(tmp_path, members):
    p = tmp_path / "backup.zip"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in members:
            z.writestr(n, d)
    return p


def test_a_good_backup_is_accepted(tmp_path):
    assert backup.read_backup(_zip(tmp_path, [(backup.MANIFEST, MAN), (backup.DB_NAME, DB)])).contents == ["database"]


@pytest.mark.parametrize("name", ["../../evil.txt", "oma_library/../../evil.txt", "/evil.txt", "C:/evil.txt",
                                  "oma_library/a.pdf:Zone.Identifier", "oma_library/CON", "oma_library/nul.txt",
                                  "oma_library/x."])
def test_backup_members_outside_the_data_folder_are_refused(tmp_path, name):
    with pytest.raises(backup.BackupError, match="unexpected files"):
        backup.read_backup(_zip(tmp_path, [(backup.MANIFEST, MAN), (backup.DB_NAME, DB), (name, "x")]))


@pytest.mark.parametrize("manifest", ['{"format":' + "[" * 100000 + "]" * 100000 + "}",
                                      '{"format":"cleartogo/backup","format_version":' + "9" * 5000 + "}"])
def test_a_damaged_manifest_is_refused_not_crashing(tmp_path, manifest):
    with pytest.raises(backup.BackupError):
        backup.read_backup(_zip(tmp_path, [(backup.MANIFEST, manifest), (backup.DB_NAME, DB)]))


def test_a_zip_bomb_is_refused_before_unpacking(tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "MAX_TOTAL_BYTES", 10_000)
    big = DB + b"\x00" * 50_000  # compresses to almost nothing
    with pytest.raises(backup.BackupError, match="too large"):
        backup.read_backup(_zip(tmp_path, [(backup.MANIFEST, MAN), (backup.DB_NAME, big)]))


def test_manifest_text_shown_in_the_dialog_is_plain(tmp_path):
    m = json.dumps({"format": backup.FORMAT, "format_version": 1, "created": "<b>2026</b>",
                    "app_version": "<h1>Click Yes</h1>", "contents": ["<img src=x>"]})
    info = backup.read_backup(_zip(tmp_path, [(backup.MANIFEST, m), (backup.DB_NAME, DB)]))
    assert "<" not in info.summary and ">" not in info.summary


# ---------------------------------------------------------------- authorised airports list (Excel / CSV)

WB = ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
      '<sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
RELS = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')


def _xlsx(tmp_path, sheet_xml, prolog=""):
    p = tmp_path / "list.xlsx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/workbook.xml", WB)
        z.writestr("xl/_rels/workbook.xml.rels", RELS)
        z.writestr("xl/worksheets/sheet1.xml", prolog + '<worksheet xmlns="http://schemas.openxmlformats.org/'
                   'spreadsheetml/2006/main"><sheetData>' + sheet_xml + "</sheetData></worksheet>")
    return p


def test_a_huge_cell_reference_does_not_build_a_huge_row(tmp_path):
    cell = '<c r="{}" t="inlineStr"><is><t>XDMA</t></is></c>'
    rows = approval_list.read_table_rows(_xlsx(tmp_path, f'<row>{cell.format("ZZZZZZZZZ1")}{cell.format("B1")}</row>'))
    assert rows == [("S", [["", "XDMA"]])]


def test_entity_expansion_and_external_entities_are_refused(tmp_path):
    lol = '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa">' + "".join(
        f'<!ENTITY {chr(98 + i)} "' + f"&{chr(97 + i)};" * 10 + '">' for i in range(9)) + "]>"
    with pytest.raises(ValueError):
        approval_list.read_table_rows(_xlsx(tmp_path, '<row><c t="inlineStr"><is><t>&j;</t></is></c></row>', lol))
    xxe = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///C:/Windows/win.ini">]>'
    with pytest.raises(ValueError):
        approval_list.read_table_rows(_xlsx(tmp_path, '<row><c t="inlineStr"><is><t>&e;</t></is></c></row>', xxe))


def test_an_oversized_csv_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(approval_list, "_MAX_XML", 100)
    p = tmp_path / "list.csv"
    p.write_text("ICAO,IATA\n" + "XDMA,DMA\n" * 50)
    with pytest.raises(ValueError, match="too large"):
        approval_list.read_table_rows(p)


# ---------------------------------------------------------------- OurAirports runway list

def test_infinite_or_nan_runway_values_are_dropped(monkeypatch):
    monkeypatch.setattr(runway_ref, "MIN_AIRPORTS", 1)
    cols = sorted(runway_ref.SOURCE_COLUMNS)
    row = {c: "" for c in cols}
    row.update(airport_ident="XDMA", length_ft="inf", width_ft="nan", le_ident="09", he_ident="27",
               le_heading_degT="inf", he_heading_degT="nan", closed="0", lighted="1", surface="ASP")
    text = ",".join(cols) + "\n" + ",".join(row[c] for c in cols) + "\n"
    out = runway_ref.convert(text, ["XDMA"])
    assert [r[1:5] for r in out] == [["09", "", "", ""], ["27", "", "", ""]]
