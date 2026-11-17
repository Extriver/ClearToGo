"""TAF split into its groups, each marked as relevant (overlapping the airport's time window) or not.

A group is relevant when the period in which its elements apply overlaps [window start, window end]: BASE and FM
until the next FM; BECMG from its start until the next FM (it changes only the elements it lists, the others of the
preceding BASE / FM still apply); TEMPO / PROB during their own period. Display only - the assessment uses
the same periods (checks._forecast_periods).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from ..parsers.taf import parse_taf


def _t(d: Optional[datetime]) -> str:
    return f"{d:%d/%H%MZ}" if d else "?"


def taf_window_view(taf_raw: str, start: Optional[datetime], end: Optional[datetime],
                    reference: Optional[datetime] = None) -> Optional[dict]:
    """{"header", "window", "groups": [{"kind", "raw", "period", "relevant"}], "remarks"} or None (no TAF)."""
    if not (taf_raw or "").strip():
        return None
    taf = parse_taf(taf_raw, reference or start)
    if not taf.groups:
        return {"header": taf_raw.strip(), "window": "", "groups": [], "remarks": "", "unparsed": True}
    if start and end and end <= start:  # a single time (departure ETD): look at that moment
        end = start + timedelta(minutes=1)
    fm_starts = sorted(g.start for g in taf.groups[1:] if g.kind == "FM" and g.start)

    def in_force(i, g) -> tuple:
        """Period in which the group's elements apply: BASE / FM until the next FM; a BECMG changes only the
        elements it lists and applies from its start until the next FM; TEMPO / PROB during their own period."""
        if i == 0:
            return taf.valid_from, (fm_starts[0] if fm_starts else taf.valid_to)
        if g.kind in ("FM", "BECMG"):
            return g.start, next((s for s in fm_starts if g.start and s > g.start), taf.valid_to)
        return g.start, g.end
    header = " ".join(x for x in ("TAF", "AMD" if taf.amended else "", taf.station,
                                  f"{taf.issued_at:%d%H%MZ}" if taf.issued_at else "",
                                  f"{taf.valid_from:%d%H}/{taf.valid_to:%d%H}" if taf.valid_from and taf.valid_to
                                  else "") if x)
    groups = []
    for i, g in enumerate(taf.groups):
        if i == 0:  # BASE: from the start of validity until the first FM
            period = f"{_t(taf.valid_from)}-{_t(fm_starts[0] if fm_starts else taf.valid_to)}"
        elif g.kind == "FM":
            nxt = next((s for s in fm_starts if g.start and s > g.start), taf.valid_to)
            period = f"{_t(g.start)}-{_t(nxt)}"
        else:
            period = f"{_t(g.start)}-{_t(g.end)}"
        f, t = in_force(i, g)
        rel = bool(start and end and f and t and f < end and t > start)
        groups.append({"kind": "BASE" if i == 0 else g.kind, "raw": g.raw, "period": period, "relevant": rel})
    window = (f"{start:%d/%H%MZ}" if end - start <= timedelta(minutes=1) else f"{start:%d/%H%MZ}-{end:%d/%H%MZ}") \
        if start and end else ""
    return {"header": header, "window": window, "groups": groups, "remarks": taf.remarks,
            "temperature": " ".join(taf.temperature_groups), "unparsed": bool(taf.unparsed)}
