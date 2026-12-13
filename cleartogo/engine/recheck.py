"""Re-check before departure (operator 2026-12-14): the flight calculated again with the latest TAFs / NOTAMs
pasted by the dispatcher, compared airport by airport with the result already on screen.

Both results come from the same engine with the same rules and time; the only difference is the data. The new
data is ADDED to the flight's data (the engine already uses the latest TAF of an airport and applies NOTAMR /
NOTAMC to the NOTAMs they replace / cancel), so nothing pasted earlier is lost. Pure (no Qt / DB).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from ..core.enums import Status
from ..core.models import AirportDataInput
from ..parsers.notam import parse_notams
from ..parsers.taf import parse_taf
from .flow import FlowRow

RANK = {Status.VALID: 0, Status.CONDITIONAL: 1, Status.UNKNOWN: 2, Status.INVALID: 3, Status.NOT_APPLICABLE: 0}


@dataclass
class AirportChange:
    icao: str
    role: str
    before: Optional[Status]
    after: Optional[Status]
    what: list[str] = field(default_factory=list)

    @property
    def direction(self) -> str:
        if self.before is None or self.after is None or self.before == self.after:
            return "same"
        return "worse" if RANK[self.after] > RANK[self.before] else "better"


@dataclass
class NotamChange:
    kind: str       # NEW / REPLACES / CANCELS
    notam_id: str
    icao: str
    text: str
    ref: str = ""
    closure: bool = False


@dataclass
class TafChange:
    kind: str       # AMENDED / NEW ISSUE / ADDED / CORRECTED
    icao: str
    header: str
    replaces: str = ""


@dataclass
class Recheck:
    airports: list[AirportChange] = field(default_factory=list)
    notams: list[NotamChange] = field(default_factory=list)
    tafs: list[TafChange] = field(default_factory=list)

    @property
    def worse(self) -> list[AirportChange]:
        return [a for a in self.airports if a.direction == "worse"]

    @property
    def better(self) -> list[AirportChange]:
        return [a for a in self.airports if a.direction == "better"]

    @property
    def unchanged(self) -> list[AirportChange]:
        return [a for a in self.airports if a.direction == "same"]


def _taf_header(raw: str, ref: Optional[datetime]) -> tuple[str, Optional[datetime], bool, bool]:
    t = parse_taf(raw, ref)
    head = " ".join(x for x in ("TAF", "AMD" if t.amended else "", "COR" if t.corrected else "", t.station,
                                f"{t.issued_at:%d%H%MZ}" if t.issued_at else "") if x)
    return head, t.issued_at, t.amended, t.corrected


def compare_data(before: dict[str, AirportDataInput], after: dict[str, AirportDataInput],
                 ref: Optional[datetime] = None) -> tuple[list[NotamChange], list[TafChange]]:
    from ..parsers.notam import NotamCategory
    closures = (NotamCategory.AERODROME_CLOSURE, NotamCategory.RUNWAY_CLOSURE)
    notams: list[NotamChange] = []
    tafs: list[TafChange] = []
    for icao, new in after.items():
        old = before.get(icao)
        old_ids = {n.notam_id for n in parse_notams(old.notam_raw)} if old and old.notam_raw.strip() else set()
        for n in (parse_notams(new.notam_raw) if new.notam_raw.strip() else []):
            if not n.notam_id or n.notam_id in old_ids:
                continue
            kind = {"R": "REPLACES", "C": "CANCELS"}.get(n.notam_type, "NEW")
            text = " ".join((n.text or n.raw).split())
            notams.append(NotamChange(kind, n.notam_id, icao, text[:140], n.referenced_id or "",
                                      n.category in closures and n.notam_type != "C"))
        if new.taf_raw.strip() and (old is None or " ".join(old.taf_raw.split()) != " ".join(new.taf_raw.split())):
            head, issued, amd, cor = _taf_header(new.taf_raw, ref)
            if old is None or not old.taf_raw.strip():
                tafs.append(TafChange("ADDED", icao, head))
            else:
                ohead, oissued, _, _ = _taf_header(old.taf_raw, ref)
                kind = "AMENDED" if amd else "CORRECTED" if cor else "NEW ISSUE"
                tafs.append(TafChange(kind, icao, head, ohead))
    return notams, tafs


def compare(before_rows: list[FlowRow], after_rows: list[FlowRow], before: dict[str, AirportDataInput],
            after: dict[str, AirportDataInput], ref: Optional[datetime] = None) -> Recheck:
    out = Recheck()
    out.notams, out.tafs = compare_data(before, after, ref)
    old = {(r.icao, r.role): r for r in before_rows}
    seen = set()
    for r in after_rows:
        b = old.get((r.icao, r.role))
        seen.add((r.icao, r.role))
        ch = AirportChange(r.icao, r.role, b.status if b else None, r.status)
        if b is None:
            ch.what.append("airport not in the earlier result")
        elif b.status != r.status or b.why != r.why or b.conditions != r.conditions:
            for n in out.notams:  # the new data first: it is the cause
                if n.icao == r.icao:
                    ch.what.append(f"{'new' if n.kind == 'NEW' else n.kind.lower()} NOTAM {n.notam_id}: "
                                   f"{n.text[:90]}")
            for t in out.tafs:
                if t.icao == r.icao:
                    ch.what.append(f"TAF {t.kind.lower()}: {t.header}")
            new_why = _joined([w for w in r.why if w not in b.why])
            gone = [w for w in b.why if w not in r.why]
            new_cond = [c for c in r.conditions if c not in b.conditions]
            ch.what += new_why[:3] + [f"to check: {c}" for c in new_cond[:2]]
            if not new_why and gone:
                ch.what.append("no longer: " + gone[0])
            if not ch.what:
                ch.what.append(r.result)
        out.airports.append(ch)
    for (icao, role), b in old.items():
        if (icao, role) not in seen:
            out.airports.append(AirportChange(icao, role, b.status, None, ["no longer in the flight"]))
    order = {"worse": 0, "better": 1, "same": 2}
    out.airports.sort(key=lambda a: order[a.direction])
    return out


def _joined(lines: list[str]) -> list[str]:
    """A heading line ending with ':' joined to the line after it."""
    out: list[str] = []
    for x in lines:
        if out and out[-1].endswith(":"):
            out[-1] = f"{out[-1]} {x}"
        else:
            out.append(x)
    return out


def merged_text(old: str, new: str) -> str:
    """The flight's box with the new text added (old text kept: the engine uses the latest TAF and applies
    NOTAMR / NOTAMC)."""
    old, new = (old or "").rstrip(), (new or "").strip()
    if not new:
        return old
    return f"{old}\n\n{new}" if old else new
