"""Airline data sheet: an Excel workbook the airline fills in from its own manuals (operator 2026-12-11, simplified).

Layout (one idea per sheet, answers go in the yellow cells, grey = not used, nothing is locked):
  1 Start     - a few yes / no questions (EDTO? USA? Canada? tankering?); a 'No' skips that sheet or topic.
  2 Fleet     - one row per aircraft type (up to MAX_TYPES); the order sets the type columns of every other sheet.
  3 Aircraft  - one row per registration, with the FCOM values that differ per aircraft.
  then one sheet per subject (Approvals, Airports, RFF, Crew, Weather, Alternates, Take-off, Wind, EDTO, Fuel):
              a blue band per topic with what it is, one 'where in your manual' cell, then one row per value with
              its unit; the answer goes in 'All aircraft' or in the column of each aircraft type.
Import fills the project, lists every cell it could not read (nothing guessed) and marks every changed rule
'not checked'. The sheet carries ClearToGo's own wording and the project's own values - never the example airline's."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from . import ctg_rules as cr

SHEET_FORMAT = "ctg-setup/data-sheet 2"
MAX_TYPES = 6
FAM = "{FAM}"
FLEET_HEAD = ["Aircraft type (as your OM-A tables name it)", "ICAO type code", "Name", "Engines",
              "Approach category (A-D)", "Minimum runway width (m)"]
FLEET_KEYS = ["family", "code", "name", "engine_count", "approach_category", "min_runway_width_m"]
# subject sheets: template category -> sheet name
SHEETS = [("Fleet", "Approvals"), ("Airports", "Airports"), ("RFF", "RFF"), ("Crew", "Crew"),
          ("Weather", "Weather"), ("Alternates", "Alternates"), ("Take-off", "Take-off"), ("Wind", "Wind"),
          ("EDTO", "EDTO"), ("Fuel", "Fuel")]
# Start sheet: question, the category or rule set to 'not in our manual' when the answer is No
START = [
    ("Do you operate EDTO / ETOPS flights?", "EDTO"),
    ("Do you operate to the USA, and does your OM-A have USA-only alternate minima?", "OMA-10.1.5.4-04"),
    ("Do you operate to Canada, and does your OM-A have Canada-only alternate minima?", "OMA-10.1.5.4-05"),
    ("Does your OM-A have an economical fuel tankering policy?", "OMA-10.1.8.2-02"),
]
C_KEY, C_Q, C_UNIT, C_HOW, C_ALL = 1, 2, 3, 4, 5  # then the type columns, then the comment
C_TYPE0 = 6
C_NOTE = C_TYPE0 + MAX_TYPES

REM_SHEET = "Reminders"
REM_ROWS = 40
REM_HEAD = [("Requirement (as the dispatcher should read it)", "text", 60),
            ("Where in your manual (section, page)", "ref", 22), ("Airports (ICAO, comma between)", "airports", 18),
            ("Countries", "countries", 14), ("Airport roles", "roles", 24), ("Aircraft types", "aircraft", 14),
            ("EDTO flights only (Yes / No)", "edto_only", 14)]
REM_HELP = [
    "Other requirements of your manual that a dispatcher must check by hand, one per row. Leave a column empty for "
    "'any'.",
    "Example: 'Daylight operations only' | 8.1.3, p.210 | XDMA | | Destination, Destination alternate | | No",
    "Airport roles: Departure, Destination, Destination alternate, Take-off alternate, En-route alternate, "
    "EDTO alternate.",
    "With no airport, country or role, the requirement concerns the whole flight and is shown once per flight.",
]
NAVY, BAND, FILL_IN, NOT_USED = "16243A", "DCE8FB", "FFF2CC", "E7E9ED"  # yellow = fill in, grey = not used


def _rows(t: dict) -> list[tuple[tuple, dict]]:
    """(path with '{FAM}' kept, leaf) of a template rule; runway codes expanded; per-registration values left out
    (they are on the Aircraft sheet)."""
    out = []

    def walk(spec, path):
        if cr.is_leaf(spec):
            out.append((path, spec))
            return
        for k, v in spec.items():
            if k == "{RWYCC}":
                for c in cr.RWYCC:
                    walk(v, path + (c,))
            elif k != "{REG}":
                walk(v, path + (k,))
    walk(t["spec"], ())
    return out


def _split(rows):
    """An 'ints' value (e.g. MDH / VIS / RVR) gets one row per number: (path, leaf, part index or None)."""
    for path, leaf in rows:
        if leaf["t"] == "ints":
            for i in range(len(leaf["labels"])):
                yield path, leaf, i
        else:
            yield path, leaf, None


def _part_label(leaf: dict, part: Optional[int]) -> tuple[str, str]:
    """('MDH', 'ft') for the part 'MDH ft' of an 'ints' value; ('', unit) for a whole value."""
    if part is None:
        return "", leaf.get("u", "")
    words = leaf["labels"][part].split()
    return (" ".join(words[:-1]), words[-1]) if len(words) > 1 else (words[0], leaf.get("u", ""))


def _per_type(t: dict, path: tuple) -> bool:
    return FAM in t["id"] or FAM in path


def _question(t: dict, path: tuple) -> str:
    shown = tuple(k for k in path if k != FAM)
    return cr.field_label(shown) if shown else t["title"].replace(" {FAM}", "").replace("{FAM} ", "")


def _concrete(t: dict, path: tuple, fam: Optional[str]) -> tuple[str, tuple]:
    return t["id"].replace(FAM, fam or ""), tuple(fam if k == FAM else k for k in path)


def _reg_columns() -> list[tuple[str, tuple, tuple, dict]]:
    """Per-registration values: (template rule ID, path before {REG}, path after {REG}, leaf)."""
    out = []

    def walk(spec, path, tid):
        if cr.is_leaf(spec):
            return
        for k, v in spec.items():
            if k == "{REG}":
                for sub, leaf in ([((), v)] if cr.is_leaf(v) else cr.leaves(v)):
                    out.append((tid, path, sub, leaf))
            else:
                walk(v, path + (k,), tid)
    for t in cr.TEMPLATE:
        walk(t["spec"], (), t["id"])
    return out


def _reg_title(prefix: tuple, sub: tuple, leaf: dict) -> str:
    u = leaf.get("u", "")
    return cr.field_label(prefix + sub) + (f" ({u})" if u else "")


def _cell_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _show(v: Any, leaf: dict) -> str:
    if v is None:
        return ""
    if leaf["t"] == "bool":
        return "Yes" if v else "No"
    return cr.format_value(v, leaf)


def _parse(text: str, leaf: dict) -> Any:
    s = text.strip()
    if not s:
        return None
    if leaf["t"] == "bool":
        low = s.lower()
        if low in ("yes", "y", "true", "1"):
            return True
        if low in ("no", "n", "false", "0"):
            return False
        raise ValueError(f"'{s}' must be Yes or No")
    if leaf["t"] == "choice":
        for c in leaf["choices"]:
            if c.lower() == s.lower():
                return c
        raise ValueError(f"'{s}' must be one of {', '.join(leaf['choices'])}")
    return cr.parse_value(s, leaf)


def _how(leaf: dict) -> str:
    note = leaf.get("note", "")
    hint = cr.kind_hint(leaf)
    hint = hint[:1].upper() + hint[1:]
    return f"{hint}. {note[:1].upper() + note[1:]}" if note and note.lower() not in hint.lower() else hint


def ref_text(e: dict) -> str:
    """'8.1.3.4, p.120' from a rule's section and page."""
    sec, page = str(e.get("section", "")).strip(), str(e.get("page", "")).strip()
    doc, n = cr.page_ref(page)
    p = f"p.{n}" if n is not None else page  # the document is named by the question ('your FCOM')
    return ", ".join(x for x in (sec, p) if x)


def parse_ref(text: str, doc: str) -> tuple[str, str]:
    """'8.1.3.4, p.120' -> ('8.1.3.4', '120'). For a rule read in another document (FCOM, Ops Specs) the page
    becomes '<document> p.N' (it is not an OM-A page)."""
    s = text.strip()
    m = re.search(r"(?i)\b(?:p\.?|page|pg\.?)\s*(\d+)", s)
    page = m.group(1) if m else ""
    section = ((s[:m.start()] + s[m.end():]) if m else s).strip(" ,;-")
    if page and doc not in ("OM-A", ""):
        page = f"{doc} p.{page}"
    return section, page


# ---------------------------------------------------------------- export

def export_sheet(project: dict, out: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    fams = cr.families(project)
    if len(fams) > MAX_TYPES:
        raise ValueError(f"The data sheet has room for {MAX_TYPES} aircraft types.")
    navy, band, yellow, grey = (PatternFill("solid", fgColor=c) for c in (NAVY, BAND, FILL_IN, NOT_USED))
    thin = Side(style="thin", color="C9D2DE")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    muted = Font(italic=True, color="5B6B7F")

    def heading(ws, cols):
        for c, text in enumerate(cols, start=1):
            cell = ws.cell(1, c, text)
            cell.font, cell.fill, cell.alignment = Font(bold=True, color="FFFFFF"), navy, wrap
        ws.row_dimensions[1].height = 32

    def answer(cell, value=""):
        cell.value = value
        if isinstance(value, str) and value.startswith("="):
            # text typed by the airline is never written back as a formula (security test 2026-12-11:
            # '=HYPERLINK(...)' / '=cmd|...' in a reminder came back as a live formula on the next export)
            cell.data_type = "s"
        cell.fill, cell.border, cell.alignment = yellow, box, wrap

    def unused(cell):
        cell.fill, cell.border = grey, box

    wb = Workbook()

    # 1 Start
    st = wb.active
    st.title = "1 Start"
    st["A1"] = f"ClearToGo data sheet - {project['airline']}"
    st["A1"].font = Font(bold=True, size=15)
    intro = [
        "ClearToGo checks every flight against your Operations Manual. This workbook asks for the values it needs.",
        "Type your answers in the YELLOW cells. Grey cells do not apply. You do not need to send us your manuals.",
        "",
        "How it works:",
        "  1. Answer the questions below. A 'No' means you can skip that sheet or topic.",
        "  2. Sheet '2 Fleet': your aircraft types, one per row. Their order sets the type columns on the other sheets.",
        "  3. Sheet '3 Aircraft': one row per registration.",
        "  4. Every other sheet is one subject. For each blue topic, write where your manual gives it (section and "
        "page), then type each value in the unit shown: in 'All aircraft', or in the column of each type.",
        "  5. Sheet 'Reminders' (last): any other requirement a dispatcher must check by hand, one per row.",
        "",
        "If your manual does not give a value, leave it empty. Never estimate: an empty value makes ClearToGo show",
        "'insufficient data' for the checks that need it, which is safe - a wrong value is not.",
        "Every value arrives in ClearToGo as DRAFT: your flight operations department verifies each one before use.",
        "This workbook contains your company's operational data: keep it within your company and the people setting",
        "up ClearToGo for you.",
    ]
    for i, line in enumerate(intro, start=3):
        st.cell(i, 1, line)
    st.cell(6, 1).font = Font(bold=True)
    r0 = len(intro) + 4
    st.cell(r0, 1, "Questions (Yes / No)").font = Font(bold=True, size=12)
    dv = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    st.add_data_validation(dv)
    for i, (q, _key) in enumerate(START):
        st.cell(r0 + 1 + i, 1, q).alignment = wrap
        c = st.cell(r0 + 1 + i, 2)
        answer(c, project.get("sheet_start", {}).get(q, ""))
        dv.add(c)
    st.column_dimensions["A"].width = 110
    st.column_dimensions["B"].width = 12
    st["Z1"] = SHEET_FORMAT
    st.column_dimensions["Z"].hidden = True

    # 2 Fleet
    fl = wb.create_sheet("2 Fleet")
    heading(fl, FLEET_HEAD)
    for i in range(MAX_TYPES):
        f = project["fleet"][i] if i < len(project.get("fleet", [])) else {}
        for c, k in enumerate(FLEET_KEYS, start=1):
            answer(fl.cell(i + 2, c), _cell_text(f.get(k)))
    for c, w in enumerate((40, 16, 26, 10, 16, 18), start=1):
        fl.column_dimensions[fl.cell(1, c).column_letter].width = w
    fl.cell(MAX_TYPES + 3, 1, f"Up to {MAX_TYPES} types, one per row. Example: XY10 | XY1A | Example jet | 2 | C | "
                              "45").font = muted

    # 3 Aircraft
    ac = wb.create_sheet("3 Aircraft")
    cols = _reg_columns()
    heading(ac, ["Registration", "Aircraft type (as on '2 Fleet')"] + [_reg_title(p, s, leaf)
                                                                       for _t, p, s, leaf in cols])
    regs = [(reg, f["family"]) for f in project.get("fleet", []) for reg in f.get("registrations", [])]
    for i in range(max(60, len(regs) + 20)):
        reg, fam = regs[i] if i < len(regs) else ("", "")
        vals = []
        for tid, p, s, _leaf in cols:
            e = (project["rules"].get(tid.replace(FAM, fam)) or {}) if fam else {}
            vals.append(_cell_text(cr.get_path(e.get("values", {}), p + (reg,) + s)) if reg else "")
        for c, v in enumerate([reg, fam] + vals, start=1):
            answer(ac.cell(i + 2, c), v)
    for c in range(1, 3 + len(cols)):
        ac.column_dimensions[ac.cell(1, c).column_letter].width = 16 if c <= 2 else 24
    ac.freeze_panes = "B2"

    # subject sheets
    type_head = [f"=IF('2 Fleet'!A{i + 2}=\"\",\"Type {i + 1}\",'2 Fleet'!A{i + 2})" for i in range(MAX_TYPES)]
    for cat, name in SHEETS:
        ws = wb.create_sheet(name)
        heading(ws, ["key", "Question", "Unit", "How to answer", "All aircraft"] + type_head + ["Comment"])
        yes_no = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
        ws.add_data_validation(yes_no)
        choice_dvs: dict[str, DataValidation] = {}
        for t in (t for t in cr.TEMPLATE if t["cat"] == cat):
            r = ws.max_row + 2
            ws.cell(r, C_Q, t["title"].replace("{FAM}", "each type") + ("   (optional)" if t["id"] in cr.OPTIONAL
                                                                        else ""))
            for c in range(C_Q, C_NOTE + 1):
                ws.cell(r, c).fill = band
            ws.cell(r, C_Q).font = Font(bold=True, size=11)
            explain = t["guide"].replace("{FAM}", "each type")
            if cr.WHERE.get(t["id"]):
                explain += "\nUsually: " + cr.WHERE[t["id"]]
            ws.cell(r + 1, C_Q, explain).alignment = wrap
            ws.cell(r + 1, C_Q).font = Font(color="3D4B5E")
            ws.merge_cells(start_row=r + 1, start_column=C_Q, end_row=r + 1, end_column=C_NOTE)
            ws.row_dimensions[r + 1].height = 15 * (len(explain) // 150 + 2)
            rr = r + 2
            doc = (t.get("doc") or "OM-A").replace("{FAM}", "").strip()
            ws.cell(rr, C_KEY, f"{t['id']}|@ref")
            ws.cell(rr, C_Q, f"Where does your {doc} give this?").font = Font(bold=True)
            ws.cell(rr, C_HOW, "Section and page, e.g. 8.1.3.4, p.120")
            if FAM in t["id"]:
                unused(ws.cell(rr, C_ALL))
                for i in range(MAX_TYPES):
                    e = project["rules"].get(t["id"].replace(FAM, fams[i])) if i < len(fams) else None
                    answer(ws.cell(rr, C_TYPE0 + i), ref_text(e or {}))
            else:
                answer(ws.cell(rr, C_ALL), ref_text(project["rules"].get(t["id"]) or {}))
                for i in range(MAX_TYPES):
                    unused(ws.cell(rr, C_TYPE0 + i))
            if t.get("auto") == "registrations":
                ws.cell(rr + 1, C_Q, "The registrations are taken from the '3 Aircraft' sheet.").font = muted
                continue
            if not t["spec"]:
                ws.cell(rr + 1, C_Q, "No values: only say where your manual defines it.").font = muted
                continue
            for path, leaf, part in _split(_rows(t)):
                rv = ws.max_row + 1
                ws.cell(rv, C_KEY, f"{t['id']}|{json.dumps(list(path))}" + (f"#{part}" if part is not None else ""))
                name, unit = _part_label(leaf, part)
                ws.cell(rv, C_Q, _question(t, path) + (f"  ›  {name}" if name else "")).alignment = wrap
                ws.cell(rv, C_UNIT, unit)
                ws.cell(rv, C_HOW, "Whole number" if part is not None else _how(leaf)).alignment = wrap
                if _per_type(t, path):
                    targets = [(C_TYPE0 + i, fams[i] if i < len(fams) else None) for i in range(MAX_TYPES)]
                    unused(ws.cell(rv, C_ALL))
                else:
                    targets = [(C_ALL, "")]
                    for i in range(MAX_TYPES):
                        unused(ws.cell(rv, C_TYPE0 + i))
                for c, fam in targets:
                    v = None
                    if fam is not None:
                        rid, cpath = _concrete(t, path, fam)
                        v = cr.get_path((project["rules"].get(rid) or {}).get("values", {}), cpath)
                    cell = ws.cell(rv, c)
                    if part is not None:
                        answer(cell, str(v[part]) if isinstance(v, list) and len(v) > part else "")
                        continue
                    answer(cell, _show(v, leaf))
                    if leaf["t"] == "bool":
                        yes_no.add(cell)
                    elif leaf["t"] == "choice":
                        key = ",".join(leaf["choices"])
                        if key not in choice_dvs:
                            choice_dvs[key] = DataValidation(type="list", formula1=f'"{key}"', allow_blank=True)
                            ws.add_data_validation(choice_dvs[key])
                        choice_dvs[key].add(cell)
                note = ws.cell(rv, C_NOTE)  # optional: white, not yellow
                note.border, note.alignment = box, wrap
        for c, w in ((C_KEY, 3), (C_Q, 46), (C_UNIT, 10), (C_HOW, 34), (C_ALL, 16), (C_NOTE, 28)):
            ws.column_dimensions[ws.cell(1, c).column_letter].width = w
        for i in range(MAX_TYPES):
            ws.column_dimensions[ws.cell(1, C_TYPE0 + i).column_letter].width = 13
        ws.column_dimensions["A"].hidden = True
        ws.freeze_panes = "C2"
        for i in range(MAX_TYPES):  # a type column turns grey while its row on '2 Fleet' is empty
            col = ws.cell(1, C_TYPE0 + i).column_letter
            ws.conditional_formatting.add(f"{col}2:{col}{ws.max_row}", FormulaRule(
                formula=[f'AND($A2<>"",{col}$1="Type {i + 1}")'], fill=PatternFill(fill_type="solid", start_color=NOT_USED, end_color=NOT_USED), stopIfTrue=True))  # no type yet
    # Reminders: OM-A requirements ClearToGo cannot compute - shown on the flight for the dispatcher to confirm
    rm = wb.create_sheet(REM_SHEET)
    heading(rm, [t for t, _k, _w in REM_HEAD])
    rems = project.get("reminders", [])
    yes_no = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    rm.add_data_validation(yes_no)
    for i in range(max(REM_ROWS, len(rems) + 10)):
        cells = cr.reminder_cells(rems[i]) if i < len(rems) else {}
        for c, (_t, k, _w) in enumerate(REM_HEAD, start=1):
            answer(rm.cell(i + 2, c), cells.get(k, ""))
        yes_no.add(rm.cell(i + 2, len(REM_HEAD)))
    for c, (_t, _k, w) in enumerate(REM_HEAD, start=1):
        rm.column_dimensions[rm.cell(1, c).column_letter].width = w
    rm.freeze_panes = "A2"
    foot = rm.max_row + 2
    for j, line in enumerate(REM_HELP):
        rm.cell(foot + j, 1, line).font = muted
    for ws in wb.worksheets:  # Excel refuses a workbook with an empty drop-down list
        ws.data_validations.dataValidation = [d for d in ws.data_validations.dataValidation if d.sqref.ranges]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)


# ---------------------------------------------------------------- import

REG_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,11}$")


def import_sheet(project: dict, path: Path) -> dict:
    """Fill the project from a returned data sheet. Returns {values, rules, families, registrations, problems}.
    Empty cells leave the project unchanged; every rule touched becomes 'not checked'."""
    from openpyxl import load_workbook

    try:
        wb = load_workbook(path, data_only=True)
    except Exception as exc:  # noqa: BLE001 - shown to the user
        raise ValueError(f"This is not a readable Excel workbook (.xlsx): {exc}") from None
    if "1 Start" not in wb.sheetnames or wb["1 Start"]["Z1"].value != SHEET_FORMAT:
        raise ValueError("This workbook is not a ClearToGo data sheet of this version: export a new one and send "
                         "it to the airline.")
    problems: list[str] = []
    touched: set[str] = set()
    n_values = 0

    # fleet: fixed slots - slot i is the type of column 'Type i' on every subject sheet
    old = {f.get("family"): f for f in project.get("fleet", [])}
    slots: list[Optional[str]] = []
    fleet = []
    for i, row in enumerate(wb["2 Fleet"].iter_rows(min_row=2, max_row=MAX_TYPES + 1, values_only=True), start=2):
        cells = [_cell_text(x) for x in list(row)[:len(FLEET_KEYS)]] + [""] * len(FLEET_KEYS)
        fam = cells[0].upper()
        if not fam:
            slots.append(None)
            if any(cells[1:len(FLEET_KEYS)]):
                problems.append(f"2 Fleet row {i}: the aircraft type is empty.")
            continue
        if fam in slots:
            problems.append(f"2 Fleet row {i}: {fam} is listed twice.")
            slots.append(None)
            continue
        slots.append(fam)
        f = dict(old.get(fam) or {"family": fam, "registrations": []})
        f["family"] = fam
        for k, v in zip(FLEET_KEYS[1:], cells[1:len(FLEET_KEYS)]):
            if not v:
                continue
            if k in ("engine_count", "min_runway_width_m"):
                if not v.isdigit():
                    problems.append(f"2 Fleet row {i}: '{v}' is not a whole number.")
                    continue
                f[k] = int(v)
            elif k == "approach_category":
                if v.upper() not in ("A", "B", "C", "D"):
                    problems.append(f"2 Fleet row {i}: approach category '{v}' must be A, B, C or D.")
                    continue
                f[k] = v.upper()
            else:
                f[k] = v.upper() if k == "code" else v
        fleet.append(f)
    if fleet:
        project["fleet"] = fleet
    fams = cr.families(project)

    # start questions: a 'No' marks those rules 'not in our manual'
    answers = {}
    for row in wb["1 Start"].iter_rows(min_row=1, max_col=2, values_only=True):
        q, a = _cell_text(row[0]), _cell_text(row[1])
        for text, key in START:
            if q != text:
                continue
            answers[text] = a
            if a and a.lower() not in ("yes", "no"):
                problems.append(f"1 Start: '{a}' must be Yes or No ({text})")
            if a.lower() == "no":
                for t in cr.TEMPLATE:
                    if key in (t["cat"], t["id"]):
                        for rid in ([t["id"].replace(FAM, f) for f in fams] if FAM in t["id"] else [t["id"]]):
                            e = cr.entry(project, rid)
                            if not e.get("not_in_oma"):
                                e["not_in_oma"] = True
                                touched.add(rid)
    project["sheet_start"] = answers

    # aircraft
    cols = _reg_columns()
    regs: dict[str, list[str]] = {}
    seen = set()
    for i, row in enumerate(wb["3 Aircraft"].iter_rows(min_row=2, values_only=True), start=2):
        cells = [_cell_text(x) for x in row] + [""] * (2 + len(cols))
        if not any(cells):
            continue
        reg, fam = cells[0].upper(), cells[1].upper()
        if not reg or not fam:
            problems.append(f"3 Aircraft row {i}: registration and aircraft type are both needed.")
            continue
        if fam not in fams:
            problems.append(f"3 Aircraft row {i}: type {fam} is not on '2 Fleet'.")
            continue
        if not REG_RE.match(reg):
            problems.append(f"3 Aircraft row {i}: '{reg[:30]}' is not a registration (letters, digits and '-').")
            continue
        if reg in seen:
            problems.append(f"3 Aircraft row {i}: {reg} is listed twice.")
            continue
        seen.add(reg)
        regs.setdefault(fam, []).append(reg)
        for (tid, prefix, sub, leaf), text in zip(cols, cells[2:2 + len(cols)]):
            if not text:
                continue
            try:
                v = _parse(text, leaf)
            except ValueError as exc:
                problems.append(f"3 Aircraft row {i} ({reg}, {_reg_title(prefix, sub, leaf)}): {exc}")
                continue
            rid = tid.replace(FAM, fam)
            e = cr.entry(project, rid)
            if cr.get_path(e.get("values", {}), prefix + (reg,) + sub) != v:
                cr.set_path(e.setdefault("values", {}), prefix + (reg,) + sub, v)
                touched.add(rid)
            n_values += 1
    if regs:
        for f in project["fleet"]:
            f["registrations"] = regs.get(f["family"], [])

    # subject sheets
    templates = {t["id"]: t for t in cr.TEMPLATE}
    parts: dict[tuple, dict] = {}  # (rule, path) -> {part: number, '_where': row text} of split values
    for _cat, name in SHEETS:
        if name not in wb.sheetnames:
            problems.append(f"The sheet '{name}' is missing.")
            continue
        for i, row in enumerate(wb[name].iter_rows(min_row=2, values_only=True), start=2):
            cells = list(row) + [None] * (C_NOTE + 1)
            key = _cell_text(cells[C_KEY - 1])
            if "|" not in key:
                continue
            tid, raw = key.split("|", 1)
            part = None
            if "#" in raw:
                raw, idx = raw.rsplit("#", 1)
                part = int(idx)
            t = templates.get(tid)
            if t is None:
                continue
            path = () if raw == "@ref" else tuple(json.loads(raw))
            per = FAM in tid or FAM in path
            targets = [(C_TYPE0 + n, slots[n] if n < len(slots) else None) for n in range(MAX_TYPES)] if per \
                else [(C_ALL, None)]
            q = "where it is given" if raw == "@ref" else _question(t, path)
            if per and _cell_text(cells[C_ALL - 1]):  # a grey cell: never dropped silently
                problems.append(f"{name} row {i} - {q}: written in 'All aircraft', but this is asked per aircraft "
                                "type - write it in the column of each type.")
            if not per and any(_cell_text(cells[C_TYPE0 - 1 + n]) for n in range(MAX_TYPES)):
                problems.append(f"{name} row {i} - {q}: written in a type column, but this has one answer for all "
                                "aircraft - write it in 'All aircraft'.")
            for c, fam in targets:
                text = _cell_text(cells[c - 1])
                if not text:
                    continue
                if per and fam is None:
                    problems.append(f"{name} row {i}: an answer in the column of an aircraft type that is not on "
                                    "'2 Fleet' - ignored.")
                    continue
                if raw == "@ref":
                    rid = tid.replace(FAM, fam or "")
                    sec, page = parse_ref(text, (t.get("doc") or "OM-A").replace(FAM, fam or ""))
                    e = cr.entry(project, rid)
                    for k, v in (("section", sec), ("page", page)):
                        if v and v != e.get(k):
                            e[k] = v
                            touched.add(rid)
                    continue
                rid, cpath = _concrete(t, path, fam)
                leaf = cr.get_path(cr.expand(t["spec"], project, fam), cpath)
                if not cr.is_leaf(leaf):
                    continue
                if part is not None:
                    got = parts.setdefault((rid, cpath), {"_where": f"{name} - {_question(t, path)}"
                                                                    + (f" ({fam})" if fam else ""), "_leaf": leaf})
                    if not re.fullmatch(r"-?\d+", text):
                        problems.append(f"{name} row {i}{f' ({fam})' if fam else ''} - {_question(t, path)}: "
                                        f"'{text}' is not a whole number")
                        got["_bad"] = True
                    else:
                        got[part] = int(text)
                    continue
                try:
                    v = _parse(text, leaf)
                except ValueError as exc:
                    problems.append(f"{name} row {i}{f' ({fam})' if fam else ''} - {_question(t, path)}: {exc}")
                    continue
                e = cr.entry(project, rid)
                if cr.get_path(e.get("values", {}), cpath) != v:
                    cr.set_path(e.setdefault("values", {}), cpath, v)
                    touched.add(rid)
                n_values += 1
            note = _cell_text(cells[C_NOTE - 1])
            if note and raw != "@ref":
                for fam in ([s for s in slots if s] if per else [None]):
                    e = cr.entry(project, tid.replace(FAM, fam or ""))
                    if note not in e.get("note", ""):
                        e["note"] = "; ".join(x for x in (e.get("note", ""), note) if x)
                        touched.add(tid.replace(FAM, fam or ""))
    for (rid, cpath), got in parts.items():
        n = len(got["_leaf"]["labels"])
        if got.get("_bad"):
            continue
        if any(k not in got for k in range(n)):
            problems.append(f"{got['_where']}: fill all {n} numbers ({' / '.join(got['_leaf']['labels'])}) or none.")
            continue
        v = [got[k] for k in range(n)]
        e = cr.entry(project, rid)
        if cr.get_path(e.get("values", {}), cpath) != v:
            cr.set_path(e.setdefault("values", {}), cpath, v)
            touched.add(rid)
        n_values += 1
    for rid in touched:
        cr.entry(project, rid)["checked"] = False
    n_rem = 0
    if REM_SHEET in wb.sheetnames:  # sheets exported before 2026-12-11 have no reminders: nothing changes
        rems = []
        for i, row in enumerate(wb[REM_SHEET].iter_rows(min_row=2, max_col=len(REM_HEAD), values_only=True),
                                start=2):
            cells = {k: _cell_text(v) for (_t, k, _w), v in zip(REM_HEAD, row)}
            if cells["text"] == REM_HELP[0]:  # the help lines under the table
                break
            if not any(cells.values()):
                continue
            rem, probs = cr.parse_reminder(cells)
            problems += [f"{REM_SHEET} row {i}: {p}" for p in probs]
            if rem["text"]:
                rems.append(rem)
        if rems:  # an empty sheet leaves the reminders unchanged, like every other empty cell
            project["reminders"] = rems
        n_rem = len(rems)
    return {"values": n_values, "reminders": n_rem, "rules": len(touched), "families": len(fams),
            "registrations": len(cr.registrations(project)), "problems": problems}
