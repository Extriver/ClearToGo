"""Flight verdict and 'to resolve' list (redesign 'Today's flights' + flight screen, operator 2026-12-24).

Built only from the airport results already calculated (engine/flow.py rows): nothing is decided here.
Status precedence INVALID > UNKNOWN > CONDITIONAL > VALID. Fuel tankering is advice only (it never changes the
dispatch result) and is listed separately. CAUTION NOTAMs (runway / airport closure, declared distances, curfew,
ILS inoperative - operator 2026-12-24 'keep it on the result') are named on the airport's item, or as their own
CAUTION item when the airport has nothing else to resolve; information only, they never change the verdict.
Pure (no Qt / DB).
"""

from __future__ import annotations

import re
from typing import Optional

from ..core.enums import Status
from .notam_view import relevant_notams

ROLE_LONG = {"DEP": "departure", "DEST": "destination", "ALTN": "destination alternate", "EDTO": "EDTO airport",
             "60 MIN": "60-min airport", "T/O ALTN": "take-off alternate"}
LABEL = {Status.INVALID: "NO-GO", Status.UNKNOWN: "NOT CONFIRMED", Status.CONDITIONAL: "CHECK",
         Status.VALID: "GO"}
ORDER = {Status.INVALID: 0, Status.UNKNOWN: 1, Status.CONDITIONAL: 2, Status.VALID: 3}
REPLACEABLE = ("EDTO", "60 MIN", "ALTN")


WARN_ONLY = ("60 MIN",)   # Q38 (operator 2026-12-26): a 60-min en-route airport that does not fit = a WARNING


def flight_status(r) -> Status:
    """The row's weight in the flight verdict: a 60-min en-route airport that is NOT SUITABLE / NO DATA warns
    (CHECK) - the airport itself keeps its own result."""
    if r.role in WARN_ONLY and r.status in (Status.INVALID, Status.UNKNOWN):
        return Status.CONDITIONAL
    return r.status


def overall(rows: list) -> Optional[Status]:
    """Worst airport status of the flight (None = nothing calculated)."""
    sts = [flight_status(r) for r in rows if r.status in ORDER]
    return min(sts, key=ORDER.get) if sts else None


_WX = re.compile(r"^(?:TAF|METAR)\b[^:]*:\s(?P<body>.+)$")
_RAW = re.compile(r"^(?P<prob>.*?)\s\[(?P<raw>[^\]]+)\](?:\s-\s.*)?\.?$")


def tidy(text: str) -> str:
    """A weather reason in a few words (operator 2026-12-25 'the description is a complete mess'):
    'TAF PROB30 25/1000Z-25/1200Z (PROB30 persistent (...)): visibility 1609 m below required visibility 1610 m
    [PROB30 2510/2512 1SM -SN BR OVC005] - applicable.' -> 'Visibility 1609 m below required 1610 m - TAF PROB30
    2510/2512 1SM -SN BR OVC005'. The full text stays in Checks / the report. Other texts unchanged."""
    t = " ".join(str(text).split())
    m = _WX.match(t)
    if not m:
        return t
    body = m["body"]
    r = _RAW.match(body)
    if not r:            # no group text to show instead of the label: keep the reason as it is
        return t
    prob = r["prob"].replace("required visibility ", "required ").rstrip(" .;")
    return f"{prob[:1].upper() + prob[1:]} - {'METAR' if t.startswith('METAR') else 'TAF'} {r['raw']}"


def _short(items: list[str], n: int = 2) -> str:
    out = [tidy(x).rstrip(" .;") for x in items if str(x).strip()][:n]
    return ". ".join(out) + ("." if out else "")


def todo_items(rows: list, tankering=None) -> list[dict]:
    """[{status, kind, icao, role, title, text, action}] most serious first.

    kind 'airport' (action 'replace' / 'notams' / 'details') or 'advice' (tankering, action 'temperature')."""
    out: list[dict] = []
    notices: list[dict] = []
    for i, r in enumerate(rows):
        caution = caution_notams(r)
        if r.status == Status.VALID and caution:
            notices.append({"status": Status.CONDITIONAL.value, "kind": "caution", "row": i, "icao": r.icao,
                            "role": r.role, "title": f"{r.icao}  ·  {ROLE_LONG.get(r.role, r.role.lower())}",
                            "text": "CAUTION NOTAM: " + caution, "action": "notams"})
        if r.status == Status.VALID or r.status not in ORDER:
            continue
        role = ROLE_LONG.get(r.role, r.role.lower())
        if r.status in (Status.INVALID, Status.UNKNOWN):
            why = [w for w in r.why if w and w.strip().upper() != (r.result or "").strip().upper()]
            text = _short(why) or (r.result or "")
            text = text[len(r.result or ""):].lstrip("; :") if r.result and text.upper().startswith(
                (r.result or "").upper() + ";") else text
        else:
            open_items = [c for c in r.conditions if c not in (r.acknowledged or [])]
            text = _short(open_items, 3) or r.result or "to check"
        notam = any("NOTAM" in str(x).upper() for x in list(r.why) + list(r.conditions))
        if caution:      # the reason first, the CAUTION NOTAMs on their own line (operator 2026-12-25)
            text = f"{text}\nCAUTION NOTAM: {caution}"
        action = ("replace" if r.role in REPLACEABLE and r.status in (Status.INVALID, Status.UNKNOWN)
                  else "notams" if notam or caution else "details")
        item = {"status": r.status.value, "kind": "airport", "row": i, "icao": r.icao, "role": r.role,
                "title": f"{r.icao}  ·  {role}", "text": text, "action": action}
        if flight_status(r) != r.status:   # Q38: warning, never a NO-GO reason
            item.update(status=Status.CONDITIONAL.value, kind="warning",
                        text=f"WARNING - the 60-min en-route airport does not fit "
                             f"({(r.result or r.status.value).lower()}): {text}")
        out.append(item)
    out.sort(key=lambda x: ORDER[Status(x["status"])])
    out += notices
    if tankering is not None and getattr(tankering, "status", Status.VALID) != Status.VALID:
        wet = " Visible moisture forecast at landing." if tankering.moisture else ""
        out.append({"status": Status.CONDITIONAL.value, "kind": "advice", "row": -1, "icao": "", "role": "",
                    "title": "Fuel tankering (advice)", "text": f"{tankering.verdict}.{wet}".replace("..", "."),
                    "action": "temperature"})
    return out


def split_by_verdict(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """(why, also): `why` = only the airports that stop the dispatch - NOT SUITABLE / NO DATA (operator 2026-12-25:
    'only the reasons of NO GO should show'); `also` = the rest (checks, CAUTION-only airports, advice), shown as
    the review checklist (`review_list`) - SYS-002: nothing hidden. A CHECK flight has an empty `why`."""
    why = [x for x in items if x["kind"] == "airport" and Status(x["status"]) in (Status.INVALID, Status.UNKNOWN)]
    return why, [x for x in items if x not in why]


_NOTAM_ITEM = re.compile(r"^NOTAM \S+ to review\b")


def _tag(text: str, n: int = 42) -> str:
    """'Wind shear forecast: WS020/19080KT.' -> 'Wind shear forecast' (the words before ':'), at most n chars."""
    t = " ".join(str(text).split()).rstrip(" .;")
    head = t.split(":", 1)[0] if ":" in t[:60] else t
    return head if len(head) <= n else head[:n].rsplit(" ", 1)[0] + "..."


def review_list(rows: list, tankering=None) -> list[dict]:
    """The 'To review before dispatch' checklist (operator 2026-12-25, mockup option A): one line per airport that is
    not NO-GO but has something to look at.

    [{row, rows, icao, role, roles, title, tags: [(text, kind, tooltip)], open: [...], reviewed, can_tick}]
    (`rows` = every row of the airport - one line per airport, all its roles; `row` = the first)
    kind 'check' (amber) / 'notam' (count of NOTAMs to review) / 'caution' (red) / 'advice'. `open` = the open
    'to check' texts - ticking 'Reviewed' acknowledges exactly those (the existing 'Checked' mechanism, so only
    CONDITIONAL items; reasons for NOT SUITABLE / NO DATA never appear here). `reviewed` = everything ticked."""
    # one line per AIRPORT (operator 2026-12-25: 'why 2 separate KJFK?'): an airport with two roles (e.g.
    # destination + EDTO airport) keeps its two checks - different time windows - but is reviewed once
    per: dict = {}
    for i, r in enumerate(rows):
        if r.status in (Status.INVALID, Status.UNKNOWN) or r.status not in ORDER:
            continue
        acked = list(r.acknowledged or [])
        open_ = [c for c in r.conditions if c not in acked] if r.status == Status.CONDITIONAL else []
        a = getattr(r, "assessment", None)
        v = relevant_notams(a) if a is not None and getattr(a, "notam_items", None) else None
        caution = (v or {}).get("caution") or []
        if not (open_ or acked or caution):
            continue
        g = per.setdefault(r.icao, {"rows": [], "roles": [], "open": [], "acked": [], "caution": {}})
        g["rows"].append(i)
        g["roles"].append(r.role)
        g["open"] += open_
        g["acked"] += acked
        g["shown"] = g.get("shown", []) + (open_ or acked)
        for e in caution:
            g["caution"].setdefault(e["id"], e)
    out = []
    for icao, g in per.items():
        tags, seen, notams = [], set(), {}
        for c in g["shown"]:
            if _NOTAM_ITEM.match(str(c)):
                notams.setdefault(str(c).split()[1], " ".join(str(c).split()))   # once per NOTAM id
                continue
            t = _tag(tidy(c))
            if t not in seen:
                seen.add(t)
                tags.append((t, "check", tidy(c)))
        if notams:
            tags.append((f"{len(notams)} NOTAM{'s' if len(notams) > 1 else ''} to review", "notam",
                         "\n".join(notams.values())))
        caution = list(g["caution"].values())
        if caution:
            tags.append((f"{len(caution)} CAUTION", "caution",
                         "\n".join(f"{e['id']} {_notam_short(e['text']) or e['label']}" for e in caution)))
        out.append({"row": g["rows"][0], "rows": g["rows"], "icao": icao, "role": g["roles"][0],
                    "roles": g["roles"],
                    "title": " + ".join(ROLE_LONG.get(x, x.lower()) for x in g["roles"]),
                    "tags": tags, "open": g["open"], "acked": g["acked"],
                    "reviewed": bool(g["acked"]) and not g["open"], "can_tick": bool(g["open"] or g["acked"])})
    out.sort(key=lambda x: (x["reviewed"], not x["can_tick"], -sum(t[1] == "check" for t in x["tags"])))
    if tankering is not None and getattr(tankering, "status", Status.VALID) != Status.VALID:
        wet = " Visible moisture forecast at landing." if tankering.moisture else ""
        out.append({"row": -1, "icao": "", "role": "", "title": "Fuel tankering (advice)",
                    "tags": [(str(tankering.verdict), "advice", f"{tankering.verdict}.{wet}".replace("..", "."))]
                    + ([("Visible moisture", "advice", wet.strip())] if wet else []),
                    "open": [], "acked": [], "reviewed": False, "can_tick": False})
    return out


def airport_list(rows: list) -> list[dict]:
    """The airports of the flight for the left column of the flight screen (layout A, operator 2026-12-25): every
    airport ONCE (all its roles), worst status first, in route order within a status.

    [{icao, rows, row, roles, title, status, reason, tags, open, acked, reviewed, can_tick}] - `reason` = why it is
    NOT SUITABLE / NO DATA (short), `tags` / ticks as in `review_list` (the items to review). Display only."""
    review = {x["icao"]: x for x in review_list(rows) if x["icao"]}
    why = {x["row"]: x["text"] for x in todo_items(rows) if x["kind"] in ("airport", "warning")}
    groups: dict = {}
    for i, r in enumerate(rows):
        if r.status not in ORDER:
            continue
        g = groups.setdefault(r.icao, {"rows": [], "roles": [], "statuses": []})
        g["rows"].append(i)
        g["roles"].append(r.role)
        g["statuses"].append(r.status)
    out = []
    for n, (icao, g) in enumerate(groups.items()):
        st = min(g["statuses"], key=ORDER.get)
        reason = ""
        if st in (Status.INVALID, Status.UNKNOWN):
            k = next(i for i, x in zip(g["rows"], g["statuses"]) if x == st)
            reason = why.get(k, "").split("\n", 1)[0]
            reason = reason if len(reason) <= 90 else reason[:90].rsplit(" ", 1)[0] + "..."
        rv = review.get(icao) or {}
        out.append({"icao": icao, "rows": g["rows"], "row": g["rows"][0], "roles": g["roles"],
                    "title": " + ".join(ROLE_LONG.get(x, x.lower()) for x in g["roles"]), "status": st,
                    "reason": reason, "tags": rv.get("tags", []), "open": rv.get("open", []),
                    "acked": rv.get("acked", []), "reviewed": rv.get("reviewed", False),
                    "can_tick": rv.get("can_tick", False), "order": n})
    out.sort(key=lambda x: (ORDER[x["status"]], x["order"]))
    return out


def caution_notams(row) -> str:
    """'A0001/26 RUNWAY CLOSED (RWY 04/22 CLSD); ...' - CAUTION NOTAMs in force at this airport, '' if none."""
    a = getattr(row, "assessment", None)
    v = relevant_notams(a) if a is not None and getattr(a, "notam_items", None) else None
    if not v:
        return ""
    return "  ·  ".join(f"{e['id']} {_notam_short(e['text']) or e['label']}" for e in v["caution"])


# where a briefing page footer / flight header runs on into the NOTAM text ('... U/S XY123 24DEC26 ...
# CREATION TIME: ...'), or the schedule / created lines of a NOTAM
_NOTAM_TAIL = re.compile(r"\s(?:[A-Z]{2,3}\d{1,4}[A-Z]?\s+\d{2}[A-Z]{3}\d{2}\b|CREATION TIME\b|CREATED:|SOURCE:)")


def _notam_short(text: str, n: int = 70) -> str:
    """The NOTAM's own words, short: 'PHL NAV ILS RWY 26 U/S' (cut at a run-on footer, at most n characters)."""
    t = " ".join(str(text or "").split())
    m = _NOTAM_TAIL.search(t)
    if m:
        t = t[:m.start()]
    t = t.rstrip(" .;,")
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "..."


def flight_result(rows: list, tankering=None) -> dict:
    """What the flights board needs from a calculated flight (saved with the flight)."""
    st = overall(rows)
    items = todo_items(rows, tankering)
    wins = []
    for r in rows:
        a = r.assessment
        if a is not None and a.window_start:
            end = a.window_end if a.window_end and a.window_end > a.window_start else a.window_start
            wins.append([r.icao, r.role, r.status.value, a.window_start.isoformat(), end.isoformat()])
    return {"verdict": st.value if st else "", "todo": [[x["status"], x["title"], x["text"]] for x in items],
            "windows": wins}


__all__ = ["LABEL", "ROLE_LONG", "airport_list", "caution_notams", "flight_result", "flight_status", "overall", "review_list", "split_by_verdict",
           "tidy", "todo_items"]
