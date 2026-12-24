"""SNOWTAM cross-check against the OM-A runway surface condition table (operator 2026-12-22). Pure.

The airline's crosswind table (rule OMA-10.3.18.3.4.4-01, parameter ``surface_conditions``) lists which runway surface
condition (contaminant, depth, OAT) belongs to which RWYCC. A SNOWTAM reports, per third, the RWYCC AND the condition
description / depth. When the table gives a LOWER code than the SNOWTAM for a third, the dispatcher is warned (advice
only - the reported RWYCC stays in use). Nothing is guessed: an unknown depth or OAT keeps every matching row and the
lowest is shown; a condition the table does not list is reported as such.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

THIRDS = ("touchdown", "midpoint", "stop-end")


@dataclass
class TableRow:
    condition: str
    depth_above: Optional[float]
    depth_max: Optional[float]
    oat_above: Optional[float]
    oat_max: Optional[float]
    rwycc: int

    def text(self) -> str:
        t = self.condition.lower()
        if self.depth_above is not None and self.depth_max is not None:
            t += f" more than {self.depth_above:g} mm up to {self.depth_max:g} mm"
        elif self.depth_max is not None:
            t += f" up to {self.depth_max:g} mm"
        elif self.depth_above is not None:
            t += f" more than {self.depth_above:g} mm"
        if self.oat_max is not None:
            t += f", OAT at or below {self.oat_max:g} C"
        if self.oat_above is not None:
            t += f", OAT above {self.oat_above:g} C"
        return t


@dataclass
class Finding:
    third: str
    condition: str
    depth: Optional[float]
    reported: int
    table: Optional[int]          # None = condition / depth not in the OM-A table
    rows: list[TableRow]
    note: str = ""


def normalize(cond: str) -> str:
    c = " ".join((cond or "").upper().replace("-", " ").split())
    return re.sub(r"\bOVER\b", "ON TOP OF", c)


def _num(s) -> Optional[float]:
    s = "" if s is None else str(s).strip()
    if not s:
        return None
    return float(s)  # ValueError -> the caller reports the row as not read


def table_rows(raw) -> tuple[list[TableRow], list[str]]:
    """Rule rows -> TableRow list + problems (a row that cannot be read is reported, never guessed)."""
    rows: list[TableRow] = []
    problems: list[str] = []
    for r in raw or []:
        try:
            if not isinstance(r, (list, tuple)) or len(r) != 6:
                raise ValueError
            cc = int(str(r[5]).strip())
            if not 0 <= cc <= 6:
                raise ValueError
            rows.append(TableRow(normalize(str(r[0])), _num(r[1]), _num(r[2]), _num(r[3]), _num(r[4]), cc))
        except (ValueError, TypeError):
            problems.append(f"surface condition row not read: {r!r}")
    return rows, problems


def _fits(v: Optional[float], above: Optional[float], upto: Optional[float]) -> bool:
    if v is None:
        return True  # unknown: every row stays possible
    if above is not None and not v > above:
        return False
    if upto is not None and not v <= upto:
        return False
    return True


def table_code(rows: list[TableRow], condition: str, depth: Optional[float],
               oat: Optional[float]) -> tuple[Optional[int], list[TableRow]]:
    """Lowest RWYCC the table gives for the condition (depth / OAT unknown -> all matching rows), + the rows."""
    c = normalize(condition)
    hits = [r for r in rows if r.condition == c and _fits(depth, r.depth_above, r.depth_max)
            and _fits(oat, r.oat_above, r.oat_max)]
    return (min(r.rwycc for r in hits) if hits else None), hits


def _depth(s: str) -> Optional[float]:
    s = (s or "").strip().upper()
    return float(s) if re.fullmatch(r"\d{1,3}", s) else None


def cross_check(codes, conditions: list[str], depths: list[str], rows: list[TableRow],
                oat: Optional[float]) -> list[Finding]:
    """Thirds where the OM-A table gives a lower RWYCC than reported, or the condition is not in the table."""
    out: list[Finding] = []
    if not conditions:
        return out
    conds = list(conditions) if len(conditions) == 3 else [conditions[0]] * 3
    deps = list(depths) if len(depths) == 3 else ([depths[0]] * 3 if depths else ["NR"] * 3)
    for i, third in enumerate(THIRDS):
        cond = normalize(conds[i])
        if not cond or cond in ("NR", "NIL"):
            continue
        d = _depth(deps[i])
        code, hits = table_code(rows, cond, d, oat)
        rep = int(codes[i])
        if code is None:
            out.append(Finding(third, cond, d, rep, None, [],
                               "not in the OM-A runway surface condition table"
                               + (f" at {d:g} mm" if d is not None and any(r.condition == cond for r in rows) else "")))
        elif code < rep:
            notes = []
            if d is None and any(r.depth_above is not None or r.depth_max is not None for r in hits):
                notes.append("depth not reported - lowest row used")
            if oat is None and any(r.oat_above is not None or r.oat_max is not None for r in hits):
                notes.append("OAT unknown - lowest row used")
            out.append(Finding(third, cond, d, rep, code, [r for r in hits if r.rwycc == code], "; ".join(notes)))
    return out
