"""Render a FlightAssessment as a self-contained HTML report.

The HTML is restricted to the subset supported by Qt's rich-text engine
(QTextBrowser) so it renders both in the application and in a web browser.
"""

from __future__ import annotations

import re
from html import escape
from typing import Optional

from ..core.enums import AirportRole, CheckCategory, Status, combine_status
from ..core.models import AirportAssessment, CheckResult, FlightAssessment
from ..palette import resolve

STATUS_COLORS = {
    Status.VALID.value: "var(--valid)",
    Status.CONDITIONAL.value: "var(--cond)",
    Status.UNKNOWN.value: "var(--unknown)",
    Status.INVALID.value: "var(--invalid)",
    Status.NOT_APPLICABLE.value: "var(--na)",
}


SHORT_TITLES = {
    "DATA": "Data", "AVAILABILITY": "Hours", "RUNWAY": "RWY", "WIND": "Wind", "APPROACH": "APCH",
    "WEATHER": "WX", "RFF": "RFF", "NOTAM": "NOTAM", "COMMANDER": "CMD", "OMA": "AUTH", "REGULATORY": "REG",
    "TAKEOFF_MINIMA": "T/O min",
}


def badge(status: str) -> str:
    color = STATUS_COLORS.get(status, "var(--na)")
    return (f'<span style="background-color:{color}; color:var(--badge_text); font-weight:bold; white-space:nowrap;">'
            f'&nbsp;{escape(status)}&nbsp;</span>')


def _ul(items: list[str]) -> str:
    if not items:
        return ""
    return "<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>"


def _edto_table(fa: FlightAssessment, edto: list[AirportAssessment]) -> str:
    from ..engine.flight_engine import edto_alternate_decision
    chk = next((c for c in fa.flight_checks if c.category == CheckCategory.EDTO), None)
    head = (f"<p>{badge(chk.status.value)} <b>{escape(chk.reasons[0])}</b></p>" if chk and chk.reasons else "")
    rows = []
    for a in edto:
        d = edto_alternate_decision(a)
        rows.append(f"<tr><td><a href='#{escape(a.icao)}_{escape(a.role.name)}'><b>{escape(a.icao)}</b></a></td>"
                    f"<td>{escape(d['window'])}</td><td>{badge(d['status'].value)}<br>{escape(d['decision'])}</td>"
                    f"<td>{'<br>'.join(f'{escape(k)} {badge(v.value)}' for k, v in d['checks'].items())}</td>"
                    f"<td>{escape(d['required']) or '-'}</td><td>{_ul(d['taf_lines']) or escape(d['action']) or '-'}</td>"
                    f"<td>{_ul(d['to_check']) or '-'}</td></tr>")
    return ("<h2>EDTO en-route alternates (OM-A 10.5.1.7)</h2>" + head +
            "<table width='100%' cellspacing='0' cellpadding='4' border='1' "
            "style='border-color:var(--border); border-collapse:collapse;'><tr><th>Airport</th><th>WX window</th>"
            "<th>Decision</th><th>Checks</th><th>EDTO dispatch minima</th><th>TAF in the window</th><th>Also check</th></tr>"
            + "".join(rows) + "</table>")


def _dt(d) -> str:
    return f"{d:%d %b %Y %H:%MZ}" if d else "-"


def _check_rows(checks: list[CheckResult]) -> str:
    rows = []
    for c in checks:
        tag = " <i>(pending implementation)</i>" if c.pending_implementation else ""
        rows.append(
            f"<tr><td width='26%'><b>{escape(c.title)}</b>{tag}</td><td width='12%'>{badge(c.status.value)}</td>"
            f"<td>{_ul(c.reasons) or '-'}"
            + (f"<div style='color:var(--muted);'>{_ul(c.details)}</div>" if c.details else "")
            + (f"<div style='color:var(--muted);'>Rules: {escape(', '.join(c.rule_refs))}</div>" if c.rule_refs else "")
            + "</td></tr>")
    return ("<table width='100%' cellspacing='0' cellpadding='4' border='1' "
            "style='border-color:var(--border); border-collapse:collapse;'>" + "".join(rows) + "</table>")


SUITABILITY = {Status.VALID.value: "SUITABLE", Status.CONDITIONAL.value: "SUITABLE (with conditions)",
               Status.INVALID.value: "NOT SUITABLE", Status.UNKNOWN.value: "INSUFFICIENT DATA",
               Status.NOT_APPLICABLE.value: "N/A"}


def suitability(status: str) -> str:
    return SUITABILITY.get(status, status)


def _minima_section_raw(a: AirportAssessment) -> str:
    """Calculation record: published -> OM-A floors -> equipment penalties -> planning (purpose) -> forecast."""
    calc = a.flags.get("minima_calc") or []
    wx = a.check(CheckCategory.WEATHER)
    if not calc and not wx:
        return ""
    colors = {"PUBLISHED": "var(--info)", "OM-A FLOOR": "var(--text)", "EQUIPMENT": "var(--cond)", "LANDING": "var(--valid)",
              "REVIEW": "var(--review)", "NOTE": "var(--muted)"}
    rows = []
    for c in calc:
        rows.append(f"<tr><td colspan='3'><b>{escape(c['approach'])}</b> &nbsp; {badge(c['status'])}</td></tr>")
        for st in c["steps"]:
            rows.append(f"<tr><td width='14%' style='color:{colors.get(st['layer'], 'var(--text)')};'>"
                        f"{escape(st['layer'])}</td><td>{escape(st['text'])}</td>"
                        f"<td width='16%'>{escape(st['ref'])}</td></tr>")
    if wx:
        applied = [d for d in wx.details if d.startswith(("Minima applied", "Planning minima ("))]
        purpose = {"DESTINATION": "Destination (landing minima)", "DESTINATION_ALTERNATE": "Destination alternate",
                   "TAKEOFF_ALTERNATE": "Take-off alternate", "EDTO_ALTERNATE": "EDTO en-route alternate",
                   "DEPARTURE": "Departure"}.get(a.role.name, a.role.value)
        plan_refs = [r for r in wx.rule_refs if r.startswith(("OMA-10.5", "OMA-10.1.5.4", "OMA-10.1.5.2",
                                                                 "OMA-10.1.5.3"))]
        for d in applied:
            rows.append(f"<tr><td style='color:var(--valid);'>PLANNING</td><td><b>{escape(purpose)}</b>: "
                        f"{escape(d.split(': ', 1)[-1])}</td><td>{escape(', '.join(plan_refs))}</td></tr>")
        fc = [x for x in wx.reasons + wx.details if x.startswith(("TAF", "METAR (current)"))]
        for x in fc:
            rows.append(f"<tr><td style='color:var(--info);'>FORECAST</td><td>{escape(x)}</td><td></td></tr>")
        result = combine_status([wx.status] + [Status(c["status"]) for c in calc])
        why = wx.reasons[0] if wx.reasons and wx.status != Status.VALID else             next((r for c in calc for r in c["reasons"]), "")
        rows.append(f"<tr><td><b>RESULT</b></td><td>{badge(result.value)} <b>{escape(suitability(result.value))}"
                    f"</b>" + (f" - {escape(why)}" if why and result != Status.VALID else "") + "</td><td></td></tr>")
    return ("<h3>Minima calculation</h3><table width='100%' cellspacing='0' cellpadding='3' border='1' "
            "style='border-color:var(--border); border-collapse:collapse;'>" + "".join(rows) + "</table>")


def taf_section(a: AirportAssessment) -> str:
    """The TAF under the calculation, groups in the airport's window highlighted (by time)."""
    from ..engine.taf_view import taf_window_view
    v = taf_window_view(a.taf_raw, a.window_start, a.window_end)
    if v is None:
        return ("<h3>TAF</h3><p style='color:var(--muted);'>No TAF provided for this airport.</p>")
    if not v["groups"]:
        return f"<h3>TAF</h3><p><code>{escape(v['header'])}</code></p>"
    rows = [f"<tr><td colspan='3' style='font-family:Consolas,monospace;'><b>{escape(v['header'])}</b></td></tr>"]
    # the group whose period fails the check in the window is marked red (redesign 2026-12-24): the same period
    # results as the timeline (flags['taf_timeline'], the weather check's own comparison) - display only
    norm = lambda s: " ".join((s or "").split())  # noqa: E731
    ws, we = a.window_start, a.window_end
    if ws and we and we <= ws:
        from datetime import timedelta
        we = ws + timedelta(minutes=1)
    worst: dict[str, str] = {}
    for p_ in (a.flags or {}).get("taf_timeline") or []:
        try:
            from datetime import datetime as _dt
            s_, e_ = _dt.fromisoformat(p_["start"]), _dt.fromisoformat(p_["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (ws and we and s_ < we and e_ > ws):
            continue
        k_ = norm(p_.get("raw"))
        order = {"INVALID": 0, "UNKNOWN": 1, "CONDITIONAL": 2}
        if p_.get("status") in order and order[p_["status"]] < order.get(worst.get(k_, ""), 9):
            worst[k_] = p_["status"]
    pm = (a.flags or {}).get("planning_min") or {}
    need = ""
    if pm.get("vis_m"):
        need = f"{'RVR ' if pm.get('vis_kind') == 'RVR' else ''}{pm['vis_m']} m" + (
            f" / {pm['ceiling_ft']} ft" if pm.get("ceiling_ft") else "")
    for g in v["groups"]:
        fails = g["relevant"] and worst.get(norm(g["raw"])) == "INVALID"
        if fails:
            style = "background-color:var(--invalid_bg); color:var(--invalid); font-weight:bold;"
            mark = ("<span style='color:var(--invalid);'>&#215; fails" + (f": needs {escape(need)}" if need else "")
                    + "</span>")
        elif g["relevant"] and worst.get(norm(g["raw"])) == "CONDITIONAL":
            # below minima, but the OM-A 10.1.7.4 table says 'may be disregarded' (dual approval SOM + PIC; at the
            # destination for persistent TEMPO also note 1) - amber; an 'applicable' group below minima is red
            # (NO GO) above (operator 2026-12-25: 'according to the OMA table')
            style = "background-color:var(--cond_bg); color:var(--cond); font-weight:bold;"
            mark = ("<span style='color:var(--cond);'>&#9888; below minima" + (f" ({escape(need)})" if need else "")
                    + " - may be disregarded only with SOM + PIC approval (OM-A 10.1.7.4)</span>")
        elif g["relevant"]:
            style = "background-color:var(--sel); color:var(--text); font-weight:bold;"
            mark = "<span style='color:var(--accent);'>&#9658; in window</span>"
        else:
            style = "color:var(--muted);"
            mark = ""
        rows.append(f"<tr style='{style}'><td width='14%' style='{style}'>{escape(g['kind'])}</td>"
                    f"<td style='font-family:Consolas,monospace; {style}'>{escape(g['raw'])}</td>"
                    f"<td width='26%' style='{style}'>{escape(g['period'])} {mark}</td></tr>")
    extra = " ".join(x for x in (v.get("temperature", ""), v.get("remarks", "")) if x)
    if extra:
        rows.append(f"<tr><td></td><td colspan='2' style='color:var(--muted); font-family:Consolas,monospace;'>"
                    f"{escape(extra)}</td></tr>")
    return (f"<h3>TAF <span style='font-size:small; color:var(--muted);'>highlighted = groups in force during "
            f"{escape(v['window'])}</span></h3><table width='100%' cellspacing='0' cellpadding='3' border='0'>"
            + "".join(rows) + "</table>")


def _pen_text(p_: dict) -> str:
    """'ALS inoperative - ILS approach: +200 m (notes 1 / 2)' -> 'ALS inoperative: +200 m'."""
    import re
    t = re.sub(r"\s*\((?:note|'up to')[^)]*\)", "", p_.get("text", ""))
    t = re.sub(r"\s*-\s*\w+ approach", "", t)
    return t.strip(" .")


def notam_anchor(notam_id: str) -> str:
    """Anchor name of a NOTAM row (ids contain '/')."""
    import re
    return "notam-" + re.sub(r"[^A-Za-z0-9]", "_", notam_id or "")


def _short_validity(v: str) -> str:
    """'01 Oct 2026 00:01Z -> 31 Dec 2026 20:59Z' -> '01 Oct 00:01Z → 31 Dec 20:59Z'."""
    import re
    return re.sub(r"(\d{2} [A-Z][a-z]{2}) \d{4} ", r"\1 ", v or "").replace(" -> ", " \u2192 ")


_SEP = "border-bottom:1px solid var(--border);"


def _sep(is_open: bool) -> str:
    return "" if is_open else f" style='{_SEP}'"


def _notam_compact(entries: list, show_why: bool, highlight: str = "", expanded=frozenset()) -> str:
    """NOTAMs tab, compact list (operator 2026-12-26, mockup option A): one line per NOTAM - effect chip, ID, the
    decoder's one-line summary, validity, chevron. Click the line = the whole NOTAM, its effect and Decode / Copy
    text open under it (no 'Read more' link). No effect = greyed. In the program only; reports keep _notam_rows."""
    from urllib.parse import quote
    rows = []

    def chip(word, key):
        return (f"<span style='background:var(--{key}_bg); color:var(--{key}); font-weight:bold; "
                f"font-size:small;'>&nbsp;{word}&nbsp;</span>")
    for it in entries:
        pens = it.get("penalties") or []
        info = it.get("info") and not pens and not it.get("caution") and not it.get("review")
        if it.get("inactive"):
            c = ("<span style='background:var(--panel2); color:var(--muted); font-weight:bold; font-size:small;'>"
                 "&nbsp;NOT IN FORCE&nbsp;</span>")
        elif it.get("caution"):
            c = chip("CAUTION", "invalid" if it.get("closure") else "cond")
        elif pens:
            c = chip("PENALTY", "cond")
        elif it.get("review"):
            c = chip("TO REVIEW", "cond")
        elif info:
            c = ("<span style='background:var(--panel2); color:var(--muted); font-weight:bold; font-size:small;'>"
                 "&nbsp;NO EFFECT&nbsp;</span>")
        else:
            c = (f"<span style='color:var(--muted); font-weight:bold; font-size:small;'>"
                 f"{escape(it.get('label', ''))}</span>")
        nid = it["id"]
        is_open = nid in expanded or (highlight and nid == highlight)
        href = f"toggle:{quote(nid, safe='')}"
        dim = it.get("inactive") or info
        col = "var(--muted)" if dim else ("var(--invalid)" if it.get("closure") else "var(--text)")
        weight = "normal" if dim else "600"
        summary = it.get("title") or it.get("text", "")
        bg = " style='background:var(--sel);'" if highlight and nid == highlight else (
            " style='background:var(--hover);'" if is_open else "")
        mark = " &nbsp;<b style='color:var(--accent);'>&#9664; from Checks</b>" if highlight and nid == highlight else ""
        tag = " (possibly in force)" if it.get("possible") and not it.get("inactive") else ""
        rows.append(
            f"<tr{bg}><td width='108' valign='middle'{_sep(is_open)}><a name='{notam_anchor(nid)}'></a>{c}</td>"
            f"<td width='86' valign='middle'{_sep(is_open)}><a href='{href}' style='color:var(--text); text-decoration:none;'>"
            f"<b>{escape(nid)}</b></a></td>"
            f"<td valign='middle'{_sep(is_open)}><a href='{href}' style='color:{col}; font-weight:{weight}; text-decoration:none;'>"
            f"{escape(summary)}</a>{mark}</td>"
            f"<td align='right' valign='middle' style='white-space:nowrap; color:var(--muted); {_SEP if not is_open else ''}"
            f"font-family:Consolas,monospace; font-size:small;'>{escape(_short_validity(it.get('validity', '')))}"
            f"{escape(tag)}</td>"
            f"<td width='22' align='center' valign='middle'{_sep(is_open)}><a href='{href}' style='color:var(--muted); "
            f"text-decoration:none;'>{'&#9662;' if is_open else '&#9656;'}</a></td></tr>")
        if is_open:
            effect = []
            for p_ in pens:
                effect.append(f"<b style='color:var(--cond);'>&#9650; Penalty applied: {escape(_pen_text(p_))} on "
                              f"{escape(p_['approach'])}</b>" + (" <span style='color:var(--cond);'>(approach used "
                              "for the minima)</span>" if p_.get("used") else " <span style='color:var(--muted);'>"
                              "(other approach, not used)</span>"))
            if show_why and it.get("why"):
                effect.append(f"<span style='color:var(--review);'>Why flagged: {escape(it['why'])}</span>")
            if info:
                effect.append(f"<span style='color:var(--muted);'>No effect: {escape(it['info'])}</span>")
            if it.get("inactive"):
                effect.append("<span style='color:var(--muted);'>Not in force during the window / cancelled.</span>")
            if not it.get("inactive") and not info and not pens and not it.get("why"):
                effect.append(f"<span style='color:var(--muted);'>{escape(it.get('label', ''))}</span>")
            q = quote(nid, safe="")
            acts = (f"<a href='decode:{q}' style='color:var(--text); text-decoration:none; font-weight:600;'>"
                    f"Decode</a> &nbsp;&nbsp; <a href='copy:{q}' style='color:var(--text); text-decoration:none; "
                    "font-weight:600;'>Copy text</a>")
            rows.append(
                f"<tr style='background:var(--hover);'><td style='{_SEP}'></td><td colspan='4' style='padding:2px 8px 10px 0; {_SEP}'>"
                f"<span style='font-family:Consolas,monospace;'>{escape(it.get('full') or it.get('text', ''))}</span>"
                f"<br>{'<br>'.join(effect)}"
                f"<table width='100%' cellspacing='0' cellpadding='0'><tr><td></td><td align='right'>{acts}</td></tr>"
                f"</table></td></tr>")
    # one thin line between the NOTAMs (Qt rich text: cell borders need border-collapse)
    return ("<table width='100%' cellspacing='0' cellpadding='6' border='0' style='border-collapse:collapse;'>"
            + "".join(rows) + "</table>")


def _notam_rows(entries: list, edge: str, show_why: bool, highlight: str = "", decode: bool = False,
                expanded=None) -> str:
    if expanded is not None:      # the program's NOTAMs tab: compact list (option A, operator 2026-12-26)
        return _notam_compact(entries, show_why, highlight, expanded)
    rows = []
    for it in entries:
        tag = (" (not in force in the window / cancelled)" if it.get("inactive") else
               " (possibly in force)" if it["possible"] else "")
        why = (f"<br><span style='color:var(--review);'>why flagged: {escape(it.get('why', ''))}</span>"
               if show_why and it.get("why") else "")
        pens = it.get("penalties") or []
        pen = "".join(
            f"<br><b style='color:var(--cond);'>&#9650; Penalty applied: {escape(_pen_text(p_))} on "
            f"{escape(p_['approach'])}</b>"
            + (" <span style='color:var(--cond);'>(approach used for the minima)</span>" if p_.get("used") else
               " <span style='color:var(--muted);'>(other approach, not used)</span>")
            for p_ in pens)
        label = (f"<span style='background:var(--cond_bg); color:var(--cond); font-weight:bold;'>&nbsp;PENALTY&nbsp;"
                 f"</span><br>{escape(it['label'])}" if pens else escape(it["label"]))
        if it.get("review"):  # no automatic check: the dispatcher reviews it (SYS-002)
            label = (f"<span style='background:var(--cond_bg); color:var(--cond); font-weight:bold;'>&nbsp;TO REVIEW"
                     f"&nbsp;</span><br>{label}")
        elif it.get("info") and not pens and not it.get("caution"):   # no effect on this flight: greyed
            label = (f"<span style='background:var(--panel2); color:var(--muted); font-weight:bold;'>&nbsp;INFO"
                     f"&nbsp;</span><br>{label}")
        if it.get("caution"):  # operator 2026-12-24: CAUTION only on these categories
            cc = "invalid" if it.get("closure") else "cond"
            label = (f"<span style='background:var(--{cc}_bg); color:var(--{cc}); font-weight:bold;'>&nbsp;CAUTION"
                     f"&nbsp;</span><br>{label}")
        bg = " style='background:var(--cond_bg);'" if any(p_.get("used") for p_ in pens) else ""
        row_edge, text_col = edge, ""
        info_line = ""
        if it.get("inactive"):
            row_edge, text_col = "var(--muted)", " color:var(--muted);"
        elif it.get("info") and not pens and not it.get("caution") and not it.get("review"):
            row_edge, text_col = "var(--muted)", " color:var(--muted);"
            info_line = f"<br><span style='color:var(--muted);'>no effect: {escape(it['info'])}</span>"
        elif it.get("closure"):  # runway / aerodrome closure in red (operator 2026-12-13)
            bg = " style='background:var(--invalid_bg);'"
            row_edge, text_col = "var(--invalid)", " color:var(--invalid); font-weight:bold;"
        mark = ""
        if highlight and it["id"] == highlight:  # opened from the Checks tab: show which NOTAM it is
            bg = " style='background:var(--sel);'"
            mark = " &nbsp;<b style='color:var(--accent);'>&#9664; from Checks</b>"
        from urllib.parse import quote
        more = (f" &nbsp;<a href='notam:{quote(it['id'], safe='')}'>Read more - full NOTAM</a>"
                if it.get("cut") else "")  # short NOTAMs are already shown in full
        if decode:  # plain-language window (operator 2026-12-13); only in the program, not in exported reports
            more += f" &nbsp;<a href='decode:{quote(it['id'], safe='')}'>Decode &#9656;</a>"
        # the anchor sits in the label cell: placed before the id, Qt splits the bold id text in two
        rows.append(f"<tr{bg}><td width='24%' style='color:{row_edge}; font-weight:bold;'>"
                    f"<a name='{notam_anchor(it['id'])}'></a>{label}</td>"
                    f"<td><b>{escape(it['id'])}</b>{mark} "
                    f"<span style='color:var(--muted);'>{escape(it['validity'])}"
                    f"{escape(tag)}</span><br><span style='font-family:Consolas,monospace;{text_col}'>"
                    f"{escape(it['text'])}</span>{more}{pen}{why}{info_line}</td></tr>")
    return "<table width='100%' cellspacing='0' cellpadding='4' border='0'>" + "".join(rows) + "</table>"


def rwycc_section(a: AirportAssessment, decode: bool = False) -> str:
    """Reported runway condition codes (SNOWTAM / dispatcher, operator 2026-12-14)."""
    from ..parsers.snowtam import RWYCC_TERM
    rep = a.flags.get("rwycc") or {}
    if not rep:
        return ""
    seen, rows = set(), []
    for d, v in sorted(rep.items()):
        if v["runway"] in seen:
            continue
        seen.add(v["runway"])
        low = v["rwycc"]
        col = "var(--invalid)" if low <= 2 else "var(--cond)" if low <= 4 else "var(--text)"
        num = v["source"].split()[1] if v["source"].startswith("SNOWTAM ") else ""
        link = (f" &nbsp;<a href='decode:SNOWTAM%20{escape(num)}' style='color:var(--accent); text-decoration:none;'>"
                "Decode &#9656;</a>" if decode and num else "")
        rows.append(f"<tr><td><b>RWY {escape(v['runway'])}</b></td><td style='color:{col};'><b>{escape(v['codes'])}"
                    f"</b> (lowest {low} - {RWYCC_TERM.get(low, '?')})</td><td style='color:var(--muted);'>"
                    f"{escape(v['source'])}{link}</td></tr>")
    return ("<h3>Runway condition <span style='font-size:small; color:var(--muted);'>RWYCC reported - used only "
            "when lower than the code assumed from the weather</span></h3>"
            "<table cellspacing='0' cellpadding='3'>" + "".join(rows) + "</table>")


def notam_section(a: AirportAssessment, highlight: str = "", decode: bool = False, show_all: bool = False,
                  hidden_groups: frozenset = frozenset(), expanded=None) -> str:
    """NOTAMs tab (operator 2026-12-24): by default only the NOTAMs marked CAUTION (runway / airport closure,
    declared distances, curfew / hours, ILS inoperative) and those that raised a minimum (penalty); every other NOTAM
    is counted and named by ID with 'Show all NOTAMs' - never hidden silently (SYS-002). ``show_all``: every NOTAM
    of the airport, the CAUTION ones marked. ``hidden_groups``: kinds the dispatcher unticked in the filter
    (operator 2026-12-25, `notam_view.GROUPS`) - not listed, but counted with their kinds; CAUTION NOTAMs are always
    listed. Display only: the checks are unchanged."""
    from ..engine.notam_view import GROUP_TITLE, relevant_notams
    v = relevant_notams(a)
    rc = rwycc_section(a, decode)
    if v is None:
        return rc + "<h3>NOTAMs</h3><p style='color:var(--muted);'>No NOTAMs provided for this airport.</p>"
    caution_ids = {e["id"] for e in v["caution"]}

    def keep(entries):
        return [e for e in entries if e["id"] in caution_ids or e.get("group", "other") not in hidden_groups]

    def filtered_note(entries):
        gone = [e for e in entries if e not in keep(entries)]
        if not gone:
            return ""
        kinds = ", ".join(dict.fromkeys(GROUP_TITLE.get(e.get("group", "other"), "Other") for e in gone))
        return (f"<p style='color:var(--muted);'>{len(gone)} NOTAM(s) not listed by your filter ({escape(kinds)}): "
                + ", ".join(escape(e["id"]) for e in gone[:30]) + (" ..." if len(gone) > 30 else "")
                + " - change the filter above the list to see them.</p>")
    parts = [rc]
    if show_all:
        n_rel = sum(1 for e in v["all"] if not e.get("inactive") and (e.get("caution") or e.get("penalties")
                                                                        or e.get("review") or not e.get("info")))
        parts.append(f"<h3>All NOTAMs ({len(v['all'])}) - {n_rel} relevant, marked first "
                     "<span style='font-size:small; color:var(--muted);'>CAUTION = runway / airport closure, TORA / "
                     "TODA / LDA change, curfew / hours, ILS inoperative · PENALTY = raised a minimum · TO REVIEW = "
                     "no automatic check · NO EFFECT = no effect on this flight (greyed) · click a NOTAM to open it"
                     "</span> &nbsp;"
                     "<a href='notams:caution' style='font-size:small; color:var(--accent);'>Show relevant only</a></h3>")
        parts.append(_notam_rows(keep(v["all"]), "var(--accent)", True, highlight, decode, expanded))
        parts.append(filtered_note(v["all"]))
        return "".join(parts)
    shown = v["caution"] + v["penalty"]
    parts.append(f"<h3>CAUTION ({len(v['caution'])}) <span style='font-size:small; color:var(--muted);'>runway / "
                 "airport closure, TORA / TODA / LDA change, curfew / hours, ILS inoperative - in force during the "
                 "window</span></h3>")
    parts.append(_notam_rows(v["caution"], "var(--accent)", False, highlight, decode, expanded) if v["caution"] else
                 "<p style='color:var(--muted);'>No CAUTION NOTAM in force during the window.</p>")
    if keep(v["penalty"]):
        parts.append("<h3>Used in the minima <span style='font-size:small; color:var(--muted);'>NOTAMs that raised "
                     "a minimum (penalty)</span></h3>" + _notam_rows(keep(v["penalty"]), "var(--cond)", False,
                                                                     highlight, decode, expanded))
    shown_ids = {e["id"] for e in shown}
    others = [e for e in v["all"] if e["id"] not in shown_ids]
    if others:
        review = [e["id"] for e in v["review"] if e["id"] not in shown_ids]
        ids = ", ".join(escape(e["id"]) for e in others[:30]) + (" ..." if len(others) > 30 else "")
        parts.append(f"<p style='color:var(--muted);'>{len(others)} other NOTAM(s) not marked CAUTION"
                     + (f" ({len(review)} with no automatic check - see them in 'Show all')" if review else "")
                     + f": {ids}<br><a href='notams:all'><b>Show all NOTAMs ({len(v['all'])})</b></a></p>")
    parts.append(filtered_note(v["penalty"]))
    return "".join(parts)


def _airport_section(a: AirportAssessment) -> str:
    h = [f"<a name='{escape(a.icao)}_{escape(a.role.name)}'></a>",
         f"<h2>{escape(a.role.value)}: {escape(a.icao)} - {escape(a.airport_name)} &nbsp; "
         f"<span style='font-size:small;'>{escape(suitability(a.status.value))}</span></h2>",
         f"<p>Overall: {badge(a.status.value)} &nbsp; Implemented checks: {badge(a.implemented_checks_status.value)}"
         f" &nbsp; Assessed period: <b>{_dt(a.window_start)} - {_dt(a.window_end)}</b>"
         + (" &nbsp; <span style='color:var(--cond);'><b>DEMO DATA</b></span>" if a.is_demo_data else "") + "</p>",
         _check_rows(a.checks)]
    h.append(_minima_section(a))
    h.append(resolve(taf_section(a)))
    h.append(resolve(notam_section(a, show_all=True)))  # the report keeps every NOTAM

    h.append("<h3>Weather</h3>")
    if a.metar_raw:
        h.append(f"<p><b>METAR</b> <code>{escape(a.metar_raw)}</code></p>{_ul(a.metar_summary)}")
    else:
        h.append("<p><b>METAR:</b> <span style='color:var(--unknown);'>not provided</span></p>")
    if a.taf_raw:
        h.append(f"<p><b>TAF</b> <code>{escape(a.taf_raw)}</code></p><pre>{escape(chr(10).join(a.taf_summary))}</pre>")
    else:
        h.append("<p><b>TAF:</b> <span style='color:var(--unknown);'>not provided</span></p>")

    h.append("<h3>NOTAMs</h3>")
    if a.notam_items:
        rows = []
        for n in a.notam_items:
            review = "<br><b style='color:var(--cond);'>MANUAL REVIEW</b>" if n.get("manual_review") else ""
            rows.append(
                f"<tr><td width='14%'><b>{escape(n.get('id') or '')}</b><br>{escape(n.get('type') or '')} "
                f"{escape(n.get('q_code') or '')}</td>"
                f"<td width='12%'>{badge(n.get('status', 'UNKNOWN'))}<br>{escape(n.get('activity') or '')}{review}</td>"
                f"<td><b>{escape(n.get('category') or '')}</b> ({escape(n.get('confidence') or '')}): "
                f"{escape(n.get('interpretation') or '')}<br>{escape(n.get('note') or '')}"
                f"<br><span style='color:var(--muted);'>Validity: {escape(n.get('validity') or '')}"
                f" - {escape(n.get('activity_reason') or '')}</span>"
                f"<br><code style='color:var(--muted);'>{escape(n.get('raw') or '')}</code></td></tr>")
        h.append("<table width='100%' cellspacing='0' cellpadding='4' border='1' "
                 "style='border-color:var(--border); border-collapse:collapse;'>" + "".join(rows) + "</table>")
    else:
        h.append("<p>No NOTAMs analysed.</p>")

    if a.runway_rows:
        h.append("<h3>Runways</h3><table cellspacing='0' cellpadding='3' border='1' "
                 "style='border-color:var(--border); border-collapse:collapse;'>"
                 "<tr><th>RWY</th><th>Hdg (T)</th><th>Length</th><th>Width</th><th>TORA</th><th>LDA</th>"
                 "<th>Status</th><th>Remarks</th></tr>")
        for r in a.runway_rows:
            h.append(f"<tr><td>{escape(str(r['runway']))}</td><td>{r['heading_true'] or '-'}</td>"
                     f"<td>{r['length_m'] or '-'}</td><td>{r['width_m'] or '-'}</td><td>{r['tora_m'] or '-'}</td>"
                     f"<td>{r['lda_m'] or '-'}</td><td>{badge(r['status'])}</td>"
                     f"<td>{escape('; '.join(r['remarks']))}</td></tr>")
        h.append("</table>")
    if a.approach_rows:
        h.append("<h3>Approaches</h3><table cellspacing='0' cellpadding='3' border='1' "
                 "style='border-color:var(--border); border-collapse:collapse;'>"
                 "<tr><th>Approach</th><th>DH/MDH ft</th><th>Vis/RVR m</th><th>Navaids</th>"
                 "<th>Status</th><th>Remarks</th></tr>")
        for r in a.approach_rows:
            h.append(f"<tr><td>{escape(r['approach'])}</td><td>{r['minimum_height_ft'] or '-'}</td>"
                     f"<td>{r['minimum_visibility_m'] or '-'}</td><td>{escape(r['navaids'] or '-')}</td>"
                     f"<td>{badge(r['status'])}</td><td>{escape('; '.join(r['remarks']))}</td></tr>")
        h.append("</table>")

    h.append("<h3>Data sources</h3><ul>")
    for s in a.data_sources:
        h.append(f"<li><b>{escape(s.kind)}</b>: {escape(s.source)}"
                 + (f" (entered/retrieved {_dt(s.timestamp)})" if s.timestamp else "")
                 + (f" - {escape(s.note)}" if s.note else "") + "</li>")
    h.append("</ul>")
    if a.parse_messages:
        h.append("<h3>Parser messages</h3>" + _ul(a.parse_messages))
    missing = a.missing_info
    if missing:
        h.append("<h3>Missing information</h3>" + _ul(missing))
    return "\n".join(h)


def _render_html_raw(fa: FlightAssessment, tankering=None) -> str:
    f = fa.flight
    parts = [
        "<html><head><meta charset='utf-8'><title>Assessment "
        f"{escape(f.flight_number)}</title></head>"
        "<body style='background-color:var(--bg); color:var(--text); font-family:Segoe UI, Arial; font-size:10pt;'>",
    ]
    for d in fa.disclaimers:
        parts.append(f"<p style='background-color:var(--banner_bg); color:var(--banner_fg); padding:6px;'><b>{escape(d)}</b></p>")
    parts.append(f"<h1>Flight {escape(f.flight_number or '-')} &nbsp; {escape(f.departure)} &rarr; "
                 f"{escape(f.destination)}</h1>")
    parts.append(
        "<table cellpadding='3'>"
        f"<tr><td>Date</td><td><b>{f.flight_date or '-'}</b></td><td>&nbsp;&nbsp;Aircraft</td>"
        f"<td><b>{escape(f.aircraft_type or '-')}</b> {escape(f.registration)}</td></tr>"
        f"<tr><td>STD</td><td>{_dt(f.std)}</td><td>&nbsp;&nbsp;STA</td><td>{_dt(f.sta)}</td></tr>"
        f"<tr><td>{'ETD' if f.times_basis != 'STD/STA' else 'Dep (STD)'}</td><td><b>{_dt(f.etd)}</b></td>"
        f"<td>&nbsp;&nbsp;{'ETA' if f.times_basis != 'STD/STA' else 'Arr (STA)'}</td><td><b>{_dt(f.eta)}</b> "
        f"<span style='color:var(--muted);'>(assessed on {escape(f.times_basis)})</span></td></tr>"
        f"<tr><td>Alternates</td><td><b>{escape(', '.join(f.alternates) or 'none')}</b></td>"
        f"<td>&nbsp;&nbsp;Commander</td><td><b>{escape(f.commander_name or '-')}</b> "
        f"(category: {escape(f.commander_category or 'not entered')})</td></tr>"
        + (f"<tr><td>Dispatcher</td><td><b>{escape(f.dispatcher_name)}</b></td><td></td><td></td></tr>"
           if getattr(f, "dispatcher_name", "") else "") +
        f"<tr><td>EDTO</td><td><b>{'YES' if f.edto else 'NO'}</b>"
        f"{(' - ' + str(f.edto_diversion_time_min) + ' min') if f.edto and f.edto_diversion_time_min else ''}</td>"
        f"<td>&nbsp;&nbsp;Generated</td><td>{_dt(fa.generated_at)} (engine {escape(fa.engine_version)})</td></tr>"
        "</table>")
    parts.append(f"<h2>Overall assessment: {badge(fa.status.value)} &nbsp; "
                 f"<span style='font-size:10pt;'>Implemented checks only: {badge(fa.implemented_checks_status.value)}</span></h2>")
    parts.append("<p style='color:var(--muted);'>'Overall' includes requirements still pending implementation "
                 "(OM-A, regulatory, commander experience), which are UNKNOWN until supplied. "
                 "'Implemented checks only' shows the result of the checks currently implemented "
                 "(DEMO parameters) and is NOT an operational approval.</p>")

    if tankering is not None:
        parts.append(tankering_section(tankering))
    edto = [a for a in fa.airports if a.role == AirportRole.EDTO_ALTERNATE]
    if edto:
        parts.append(_edto_table(fa, edto))
    main = [a for a in fa.airports if a.role != AirportRole.EDTO_ALTERNATE]
    parts.append("<h2>Airport summary</h2><table cellspacing='0' cellpadding='4' border='1' "
                 "style='border-color:var(--border); border-collapse:collapse;'>"
                 "<tr><th>Role</th><th>Airport</th><th>Overall</th><th>Implemented</th>"
                 + "".join(f"<th title='{escape(c.title)}'>{escape(SHORT_TITLES.get(c.category.name, c.title))}</th>"
                           for c in (main[0].checks if main else []))
                 + "</tr>")
    for a in main:
        parts.append(f"<tr><td>{escape(a.role.value)}</td><td><a href='#{escape(a.icao)}_{escape(a.role.name)}'>"
                     f"<b>{escape(a.icao)}</b></a></td><td>{badge(a.status.value)}</td>"
                     f"<td>{badge(a.implemented_checks_status.value)}</td>"
                     + "".join(f"<td>{badge(c.status.value)}</td>" for c in a.checks) + "</tr>")
    parts.append("</table>")

    parts.append("<h2>Flight-level checks</h2>" + _check_rows(fa.flight_checks))
    for a in fa.airports:
        parts.append("<hr>" + _airport_section(a))

    parts.append("<hr><h2>Rules applied</h2><table cellspacing='0' cellpadding='3' border='1' "
                 "style='border-color:var(--border); border-collapse:collapse;'>"
                 "<tr><th>Rule ID</th><th>Title</th><th>Source type</th><th>Reference</th><th>Rev</th>"
                 "<th>Verification</th></tr>")
    for r in fa.rules_applied:
        color = "var(--valid)" if r.verification_status in ("VERIFIED", "SYSTEM") else "var(--cond)"
        parts.append(f"<tr><td>{escape(r.rule_id)}</td><td>{escape(r.title)}</td><td>{escape(r.source_type)}</td>"
                     f"<td>{escape(r.reference)}</td><td>{escape(r.revision)}</td>"
                     f"<td style='color:{color};'><b>{escape(r.verification_status)}</b></td></tr>")
    parts.append("</table>")

    all_missing: list[str] = []
    for _, c in fa.all_checks():
        for m in c.missing_info:
            if m not in all_missing:
                all_missing.append(m)
    if all_missing:
        parts.append("<h2>Information required</h2>" + _ul(all_missing))
    parts.append("</body></html>")
    return "\n".join(parts)


def _minima_section(a: AirportAssessment) -> str:
    """Minima calculation of one airport (HTML, colours of the current theme)."""
    return resolve(_minima_section_raw(a))


def render_html(fa: FlightAssessment, tankering=None) -> str:
    """Full assessment report (HTML, colours of the current theme). ``tankering``: TankeringResult or None."""
    return resolve(_render_html_raw(fa, tankering))


def tankering_section(res) -> str:
    """Short 'Fuel tankering' section (operator 2026-12-20): landing OAT, source, verdict, moisture. Advice only."""
    color = {"VALID": "var(--valid)", "CONDITIONAL": "var(--cond)", "INVALID": "var(--invalid)"}.get(
        res.status.value, "var(--muted)")
    when = f" &middot; landing {res.landing_time:%d %H%MZ}" if res.landing_time else ""
    oat = (f"<b>{res.oat_c:g} &deg;C</b> ({escape(res.oat_source)})" if res.oat_c is not None
           else (escape(res.oat_source) if res.oat_source else "unknown"))
    out = [f"<h2>Fuel tankering (destination)</h2><p>Temperature at landing: {oat}{when}<br>"
           f"<b style='color:{color};'>{escape(res.verdict)}</b></p>"]
    if res.reasons:
        out.append(_ul(res.reasons))
    out.append(f"<p style='color:var(--muted);'>Advice only - it does not change the assessment result. Rules: "
               f"{escape(', '.join(res.rule_refs))}"
               + (". Weather data from MET Norway (CC BY 4.0)" if "OPR-TMP-001" in res.rule_refs else "")
               + ".</p>")
    return "".join(out)


# ------------------------------------------------------------------ plain-language minima summary
# Operator 2026-11-18: the step-by-step audit table was too hard to read. The summary shows, for the approach that
# is used, how the minimum was built in at most five lines (chart -> company minimum -> NOTAM equipment -> planning
# addition -> needed in the TAF) and the forecast against it. The full record stays available (_minima_section).

_PURPOSE = {"DESTINATION": "Destination",
            "DESTINATION_ALTERNATE": "Alternate planning",
            "TAKEOFF_ALTERNATE": "T/O alternate planning",
            "EDTO_ALTERNATE": "EDTO planning",
            "ENROUTE_ALTERNATE": "60-min airport planning"}


def table_label(table: str, role_name: str) -> str:
    """Short name of the planning table used ('EDTO + Canada table', 'USA table', ...)."""
    t = table or ""
    if "EDTO" in t and "Canada" in t:
        return "EDTO + Canada table"
    if "EDTO" in t and "USA" in t:
        return "EDTO + USA table"
    for key, name in (("USA", "USA alternate table"), ("Canada", "Canada alternate table"), ("EDTO", "EDTO minima"),
                      ("Published", "published minima")):
        if key in t:
            return name
    return "landing minimum" if role_name == "DESTINATION" else "standard alternate table"


_TABLE_RULES = {"EDTO + Canada table": ["OMA-10.5.1.7-01", "OMA-10.1.5.4-05"],
                "EDTO + USA table": ["OMA-10.5.1.7-01", "OMA-10.1.5.4-04"],
                "USA alternate table": ["OMA-10.1.5.4-04"], "Canada alternate table": ["OMA-10.1.5.4-05"],
                "EDTO minima": ["OMA-10.5.1.7-01"], "standard alternate table": ["OMA-10.1.5.4-03"],
                "landing minimum": ["OMA-10.1.5.4-02"]}
# words that locate the table inside a rule's page range (the viewer opens on that page)
_FIND = {"OMA-10.5.1.7-01": "EDTO dispatch weather minima",
         "OMA-10.1.5.4-05": "Canada Only", "OMA-10.1.5.4-04": "Alternate Airport Approach Facility"}


def _src(rule_id: str, text: str = "OM-A") -> str:
    """Link that opens the OM-A page(s) of a rule in the app."""
    from urllib.parse import quote
    find = _FIND.get(rule_id, "")
    return (f"<a href='rule:{rule_id}" + (f"?find={quote(find)}" if find else "") + f"'>{escape(text)}</a>")


def _raised_text(step_text: str) -> str:
    """'visibility raised 805 -> 1000 m: full facilities (ALS 720 m or more), DH ...' ->
    'visibility raised 805 -> 1000 m (full facilities)'."""
    import re
    head, _, why = step_text.partition(": ")
    why = re.sub(r"\([^)]*\)", "", why.split(",")[0]).strip()
    return head.replace("->", "&rarr;") + (f" ({escape(why)})" if why else "")


def _m(v) -> str:
    return "-" if v is None else f"{v} m"


def _ft(v) -> str:
    return "-" if v is None else f"{v} ft"


def _clean(text: str) -> str:
    """Drop rule-note jargon from a step text for the summary."""
    import re
    text = re.sub(r"\s*\((?:OM-A[^)]*|note[^)]*|Jeppesen[^)]*)\)", "", text)
    return re.sub(r"\s*\[[^\]]*\]", "", text).strip(" .")


def _sheet_row_name(desc: str, used: list) -> str:
    """The USA / Canada penalty row of the chosen option, in the words of the operator sheet."""
    names = " + ".join(re.sub(r"\s*\(CAT [A-E]\)$", "", u) for u in used)
    for pat, text in ((r"two facilities", "2 NAVAIDs, add to the HIGHER minima"), (r"one facility", "1 NAVAID"),
                      (r"usable CAT III ILS", "CAT III"), (r"usable CAT II ILS", "CAT II"),
                      (r"two precision approaches.*lower minima", "2 precision approaches, add to the LOWER minima"),
                      (r"two precision approaches", "2 precision approaches"),
                      (r"one usable precision approach", "1 precision approach"),
                      (r"non-precision only", "no precision approach")):
        if re.search(pat, desc):
            return f"{text} ({names})" if names else text
    return ""


def minima_rows(a: AirportAssessment):
    """Steps of the minimum of the approach used: (chosen calc, planning minimum, rows, checks, hints, calc, wx) or
    None. rows = (step, ceiling, visibility, what happened (HTML), flag 'raised' / ''). Shared by the summary and the
    result panel (operator 2026-12-04)."""
    calc = a.flags.get("minima_calc") or []
    pm = a.flags.get("planning_min") or {}
    wx = a.check(CheckCategory.WEATHER)
    used = pm.get("approaches") or []
    chosen = next((c for c in calc if c["approach"] in used), calc[0] if calc else None)
    if chosen is None and not pm:
        return None
    rows, checks, hints = [], [], []
    if chosen:
        steps = chosen["steps"]
        pub = next((s for s in steps if s["layer"] == "PUBLISHED"), None)
        if pub:
            # 'ILS RWY 22 (CAT C): DH 300 ft, 1/2 SM (Jeppesen ...)' -> '1/2 SM'
            body_txt = pub["text"].split(": ", 1)[-1].split(" (")[0]
            vis_txt = body_txt.split(", ", 1)[-1] if ", " in body_txt else _m(pub.get("v"))
            converted = pub.get("v") and ("SM" in vis_txt or "FT" in vis_txt)
            rows.append(("1. Chart (Jeppesen)", _ft(pub.get("h")),
                         vis_txt + (f" = {pub['v']} m" if converted else ""), "as published", ""))
        floors = [s for s in steps if s["layer"] == "OM-A FLOOR"]
        raised = [s for s in floors if " raised " in s["text"]]
        last = (floors[-1] if floors else pub) or {}
        if floors:
            what = "; ".join(_raised_text(s["text"]) for s in raised)
            src = next((s["ref"] for s in reversed(floors) if s.get("ref")), "")
            sheet = src.startswith("OPR-USCAN")  # USA / Canada: operator sheet, not the OM-A table (2026-12-16)
            rows.append(("2. Company minimum (USA / Canada sheet)" if sheet else "2. Company minimum (OM-A)",
                         _ft(last.get("h")), _m(last.get("v")),
                         (("&#9650; " + what) if raised else "no change - chart is at or above it")
                         + (f" &nbsp;[{_src(src, 'operator sheet' if sheet else 'OM-A')}]" if src else ""),
                         "raised" if raised else ""))
        for s in steps:
            if s["layer"] == "NOTE" and "not entered" in s["text"]:
                pass  # lights serviceable unless NOTAM (OPR-LGT-001) - standard assumption, no note needed
            elif s["layer"] == "NOTE":
                hints.append(_clean(s["text"]))
            elif s["layer"] == "REVIEW":
                checks.append(s["text"])
        eq = [s for s in steps if s["layer"] == "EQUIPMENT"]
        if eq:
            rows.append(("3. NOTAM equipment out", _ft(eq[-1].get("h")), _m(eq[-1].get("v")),
                         "&#9650; " + "; ".join(
                             escape(_clean(s["text"])) + (f" (NOTAM {escape(', '.join(s['notams']))})"
                                                          if s.get("notams") else "") for s in eq), "raised"))
        elif any(s["layer"] == "REVIEW" and "(NOTAM): no OM-A penalty" in s["text"] for s in steps):
            # CAT I: OM-A 10.1.5.2.4 not used (operator 2026-12-16) - the outage is shown, no penalty is added
            txt = next(s["text"] for s in steps if s["layer"] == "REVIEW" and "(NOTAM): no OM-A penalty" in s["text"])
            rows.append(("3. NOTAM equipment out", _ft(last.get("h")), _m(last.get("v")),
                         "&#9888; " + escape(_clean(txt)), "raised"))
        else:  # always say whether a NOTAM penalty applies (operator 2026-11-18)
            provided = bool(a.notam_items) or "NIL" in (a.flags.get("notam_nil") or "")
            nil_ok = a.check(CheckCategory.NOTAM) is not None and a.check(CheckCategory.NOTAM).status != Status.UNKNOWN
            rows.append(("3. NOTAM equipment out", _ft(last.get("h")), _m(last.get("v")),
                         "none - no equipment outage in the NOTAMs for this approach" if (provided or nil_ok)
                         else "not checked - NOTAMs not provided", ""))
    if pm:
        purpose = _PURPOSE.get(a.role.name, a.role.value)
        desc = pm.get("description", "")
        n = len(rows) + 1
        need_c = f"{pm['ceiling_ft']} ft" if pm.get("ceiling_ft") else "not required"
        land = (chosen or {}).get("landing") or [None, None]
        label = table_label(pm.get("table", ""), a.role.name)
        inexp_link = _src("OMA-10.1.5.2.10-01")
        plan_c, plan_v = pm.get("ceiling_ft") or 0, pm["vis_m"]
        # procedure 2026-11-24: at destination / EDTO alternates the inexperienced captain's minimum comes FIRST, the
        # planning increment is added to it - own line before the planning line
        cap = re.search(r"inexperienced captain minimum (\d+) ft / (\d+) m \(not below (\d+) ft / (\d+) m, chart "
                        r"(\d+) ft / (\d+) m\)", desc)
        # step-down (alternate table, operator 2026-12-24 'we use step down'): the planning value comes from ANOTHER
        # approach - CAT I -> the non-precision minima of the same runway, CAT II / III -> the CAT I RVR. Its own line,
        # BEFORE the captain's minimum (which is applied to the stepped-down minima)
        # only the standard OM-A table steps down ('CAT I -> non-precision', 'CAT II/III -> CAT I RVR'); the USA /
        # Canada tables never do (operator 2026-12-26: 'USA and Canada don't work with the step-down method, only the
        # penalties') - two approaches there are the '2 NAVAIDs' / '2 precision approaches' rows, not a step-down
        stepped = re.search(r"\((?:CAT I|CAT II|CAT III)\) ->", desc) and not re.search(r"USA|Canada", pm.get("table", ""))
        base = next((c for c in calc if len(used) > 1 and c["approach"] == used[-1]), None) \
            if a.role.name != "DESTINATION" and stepped else None
        if base is not None:
            b_land = base.get("landing") or [None, None]
            lvo = re.search(r"\((CAT II|CAT III)\) ->", desc)
            frm = re.sub(r"\s*\(CAT [A-E]\)$", "", used[0]) if used else "the approach"
            to = re.sub(r"\s*\(CAT [A-E]\)$", "", base["approach"])
            what = (f"stepped down from {frm} ({lvo[1]}) to {to} (CAT I): CAT I RVR, no ceiling" if lvo else
                    f"stepped down from {frm} (CAT I) to {to} (non-precision): its RVR, ceiling at or above its MDH")
            rows.append((f"{n}. Step-down (alternate table)", "not required" if lvo else _ft(b_land[0]), _m(b_land[1]),
                         escape(what) + f" &nbsp;[{_src('OMA-10.1.5.4-03')}]", "raised"))
            n += 1
            land = b_land
        if cap:
            changed = (cap[1], cap[2]) != (cap[5], cap[6])
            rows.append((f"{n}. Inexperienced captain", f"{cap[1]} ft", f"{cap[2]} m",
                         (f"captain's minimum on the step-down minima: not below {cap[3]} ft / {cap[4]} m"
                          if base is not None else f"captain's minimum first: not below {cap[3]} ft / {cap[4]} m")
                         + (" - raised" if changed else " - chart already above it, no change")
                         + f" &nbsp;[{inexp_link}]", "raised" if changed else ""))
            n += 1
        floor = re.search(r"inexperienced captain floor (\d+) ft / (\d+) m( already met)?", desc)
        if floor:  # take-off alternates (OM-A 10.1.5.2.10): planning minima, but not below the floor - own line
            rows.append((f"{n}. Inexperienced captain", f"min {floor[1]} ft", f"min {floor[2]} m",
                         ("not below " + f"{floor[1]} ft / {floor[2]} m for alternates - "
                          + ("the planning minimum is already above it, no change" if floor[3] else "minimum raised"))
                         + f" &nbsp;[{inexp_link}]", ""))
            n += 1
        # EDTO + USA / Canada sheet stacked (operator 2026-12-16): the EDTO increment on its own line, the sheet
        # increment on the planning line
        edto_st = re.search(r"EDTO [^;]*?= (\d+) ft / (\d+) m; then", desc) \
            if "stacked" in (pm.get("table") or "") else None
        if edto_st:
            e_base = [int(cap[1]), int(cap[2])] if cap else land
            e_c, e_v = int(edto_st[1]), int(edto_st[2])
            diff = (f"{e_c - e_base[0]:+d} ft / {e_v - e_base[1]:+d} m: " if e_base[0] is not None
                    and e_base[1] is not None else "")
            rows.append((f"{n}. EDTO increment", f"{e_c} ft", f"{e_v} m",
                         escape(diff + "EDTO minima (OM-A 10.5.1.7.2)") + f" &nbsp;[{_src('OMA-10.5.1.7-01')}]",
                         "raised"))
            n += 1
            cap = None
            land = [e_c, e_v]
            label = "USA sheet on top" if "USA" in (pm.get("table") or "") else "Canada sheet on top"
        if a.role.name == "DESTINATION" and "inexperienced captain minima" in desc:
            why = ("inexperienced captain: DH + 100 ft (at least 300 ft), visibility + 750 m (at least 1500 m)"
                   + (" (ceiling at least DH: USA / Canada)" if pm.get("ceiling_ft") and pm.get("vis_kind") else ""))
        elif a.role.name == "DESTINATION":
            why = "landing minimum - nothing added" + (" (ceiling at least DH: USA / Canada)"
                                                       if pm.get("ceiling_ft") and pm.get("vis_kind") else "")
        else:
            ref_land = [int(cap[1]), int(cap[2])] if cap else land
            adds = []
            if ref_land[0] is not None and ref_land[1] is not None:
                if plan_c and plan_c != ref_land[0]:
                    adds.append(f"{plan_c - ref_land[0]:+d} ft")
                if plan_v != ref_land[1]:
                    adds.append(f"{plan_v - ref_land[1]:+d} m")
            row_name = _sheet_row_name(desc, used) if re.search(r"USA|Canada", pm.get("table") or "") else ""
            if row_name:  # USA / Canada: which penalty row was used (operator 2026-12-26: penalties, no step-down)
                label = f"{label} - {row_name}"
            if base is not None:  # step-down shown on its own line above
                why = (f"{label}: step-down" + (" + inexperienced captain's minimum" if cap else "")
                       + (f", {' / '.join(adds)}" if adds else ""))
            else:
                why = f"{' / '.join(adds)}: {label}" if adds else f"{label}: no addition"
        links = " ".join(_src(r) for r in _TABLE_RULES.get(label, []))
        if "sheet" in (pm.get("table") or ""):
            links = _src("OPR-USCAN-001", "operator sheet")  # USA / Canada sheet values (2026-12-16)
            if "EDTO" in (pm.get("table") or "") and not edto_st:
                links = _src("OMA-10.5.1.7-01") + " + " + links  # EDTO increment, then the sheet on top
        if a.role.name == "DESTINATION" and "inexperienced captain minima" in desc:
            links = (links + " " + inexp_link).strip()
        kind = "RVR" if pm.get("vis_kind") == "RVR" else "VIS"
        rows.append((f"{n}. {purpose}", need_c, f"{kind} {plan_v} m",
                     escape(why) + (f" &nbsp;[{links}]" if links else ""), ""))
        if "inexperienced captain" in desc:
            hints.append("Inexperienced captain: the forecast visibility is compared as visibility (no VIS/RVR "
                         "conversion).")
    # number the steps in order (a step that does not apply, e.g. no company minimum, leaves no gap: 1, 2, 3...)
    rows = [(f"{i}. " + re.sub(r"^\d+\.\s*", "", r[0]),) + tuple(r[1:]) for i, r in enumerate(rows, 1)]
    return chosen, pm, rows, checks, hints, calc, wx


def _minima_summary_raw(a: AirportAssessment) -> str:
    built = minima_rows(a)
    if built is None:
        return ""
    chosen, pm, rows, checks, hints, calc, wx = built
    used = pm.get("approaches") or []
    h = [f"<h3 style='margin-bottom:2px'>How the minimum was built</h3>"
         f"<p style='color:var(--muted); margin-top:0'>Approach used: <b style='color:var(--text)'>"
         f"{escape(chosen['approach'] if chosen else ', '.join(used) or '-')}</b></p>"]
    hdr = ("<tr><th align='left'>Step</th><th align='left'>Ceiling / DH</th><th align='left'>Visibility</th>"
           "<th align='left'>What happened</th></tr>")
    if not rows:
        return ""
    body = []
    for i, (step, c, v, why, flag) in enumerate(rows):
        last_row = i == len(rows) - 1 and pm
        style = " style='background:var(--panel2)'" if last_row else ""
        col = "var(--cond)" if flag == "raised" else "var(--muted)"
        body.append(f"<tr{style}><td>{'<b>' if last_row else ''}{escape(step)}{'</b>' if last_row else ''}</td>"
                    f"<td>{'<b>' if last_row else ''}{escape(c)}{'</b>' if last_row else ''}</td>"
                    f"<td>{'<b>' if last_row else ''}{escape(v)}{'</b>' if last_row else ''}</td>"
                    f"<td style='color:{col}'>{why}</td></tr>")
    if pm:
        body.append("<tr><td colspan='4' style='color:var(--muted)'>The last line is what the TAF must show in the "
                    "window.</td></tr>")
    h.append("<table width='100%' cellspacing='0' cellpadding='4' border='0'>" + hdr + "".join(body) + "</table>")
    h.append(_country_box(a, chosen, pm))
    # forecast against it
    fw = (a.flags.get("forecast_worst") or {}).get("all")
    if wx and fw is not None and pm:
        vis = "10 km or more" if fw[0] and fw[0] >= 9999 else _m(fw[0])
        cig = "no ceiling" if fw[1] is None else _ft(fw[1])
        ok = wx.status in (Status.VALID, Status.CONDITIONAL)
        mark = ("<b style='color:var(--valid)'>&#10004; meets</b>" if ok else
                "<b style='color:var(--invalid)'>&#10008; below</b>" if wx.status == Status.INVALID else
                "<b style='color:var(--unknown)'>not assessed</b>")
        h.append(f"<p><b>Forecast in the window (worst):</b> visibility {escape(vis)}, ceiling {escape(cig)} "
                 f"&nbsp; {mark}</p>")
    for title, items, col in (("Check", checks, "var(--cond)"), ("Note", hints, "var(--muted)")):
        if items:
            h.append(f"<p style='color:{col}; margin:4px 0'><b>{title}:</b> " + "<br>".join(escape(x) for x in items)
                     + "</p>")
    # not a list of every saved approach (operator 2026-11-18): only approaches that a NOTAM penalty made worse and
    # that were therefore not used - so it is visible why another runway was chosen
    penalised = [c for c in calc if c is not chosen and any(s["layer"] == "EQUIPMENT" for s in c["steps"])]
    if penalised and chosen:
        h.append("<p style='color:var(--muted); margin:4px 0'>Not used: " + "; ".join(
            f"{escape(c['approach'])} - " + escape("; ".join(_clean(s["text"]) for s in c["steps"]
                                                            if s["layer"] == "EQUIPMENT"))
            for c in penalised) + f" &rarr; {escape(chosen['approach'])} used instead.</p>")
    refs = sorted({s["ref"] for c in ([chosen] if chosen else []) for s in c["steps"] if s.get("ref")}
                  | ({r for r in wx.rule_refs if r.startswith("OMA-")} if wx else set()))
    if refs:
        h.append("<p style='color:var(--muted); font-size:small; margin-top:6px'>Rules (click to open the OM-A "
                 "page): " + ", ".join(_src(r, r) for r in refs) + "</p>")
    return "".join(h)


def _country_box(a: AirportAssessment, chosen: Optional[dict], pm: dict) -> str:
    """USA / Canada airport: which country rule applied, the unit conversions made and the result in statute miles
    (operator 2026-11-28: 'add that you made the conversion and penalties needed')."""
    region = a.flags.get("region") or ""
    if region not in ("USA", "CANADA"):
        return ""
    name = "USA" if region == "USA" else "Canada"
    lines = []
    if a.flags.get("region_sheet") is False:
        # operator 2026-12-19: a USA / Canada airport calculated WITHOUT the sheet must say so plainly
        lines.append(f"&#9888; The operator's USA / Canada sheet (rule OPR-USCAN-001) is NOT in the OM-A rules on this "
                     f"computer - the {name} penalties of the sheet are NOT added. Import the latest OM-A rules pack "
                     "(Settings > OM-A rules > Import) and restart ClearToGo.")
    pub = next((s for s in (chosen or {}).get("steps", []) if s["layer"] == "PUBLISHED"), None)
    conv = []
    if pub:
        body = pub["text"].split(": ", 1)[-1].split(" (")[0]
        for part in body.split(", "):
            if "SM" in part.upper() and pub.get("v"):
                conv.append(f"{part} = {pub['v']} m (1 SM = 1609 m)")
            elif "FT" in part.upper() and "RVR" in part.upper() and pub.get("v"):
                conv.append(f"{part} = {pub['v']} m (1 ft = 0.3048 m)")
    lines.append("Chart units converted: " + "; ".join(conv) + "." if conv else
                 "Chart values already in metres - no unit conversion.")
    role = a.role.name
    if role == "DESTINATION":
        c = pm.get("ceiling_ft")
        lines.append(f"{name} destination: the ceiling must be at or above the DH / MDH (OM-A 10.1.5.4, p.343)"
                     + (f" - applied: ceiling at least {c} ft." if c else "."))
    elif role == "EDTO_ALTERNATE" and "sheet" in (pm.get("table") or ""):
        lines.append(f"EDTO alternate in {name}: the EDTO increment (OM-A 10.5.1.7.2) first, then the {name} "
                     "alternate increments of the operator's USA / Canada sheet ON TOP (OPR-USCAN-001, operator "
                     "2026-12-16) - see the planning line; visibility compared as visibility (no VIS/RVR conversion "
                     "credit).")
    elif role == "EDTO_ALTERNATE":
        land = (chosen or {}).get("landing") or [None, None]
        pc, pv = pm.get("ceiling_ft") or 0, pm.get("vis_m")
        nums = ""
        if land[0] is not None and land[1] is not None and pv is not None:
            nums = (f" EDTO increment (OM-A 10.5.1.7.2): {land[0]} ft / {land[1]} m {pc - land[0]:+d} ft / "
                    f"{pv - land[1]:+d} m = {pc} ft / {pv} m.")
        lines.append(f"EDTO alternate in {name}: the {name} operating minimum + the EDTO increment only.{nums} The "
                     f"{name} alternate increments are NOT added on top (company procedure 2026-11-24, one planning "
                     "increment per airport role).")
    elif role == "ENROUTE_ALTERNATE":
        lines.append(f"60-min en-route airport in {name}: published minima, no alternate-table addition (Q30).")
    elif role in ("DESTINATION_ALTERNATE", "TAKEOFF_ALTERNATE"):
        if "sheet" in (pm.get("table") or ""):
            lines.append(f"{name} alternate increments of the operator's USA / Canada sheet applied (OPR-USCAN-001) - "
                         "see the planning line; visibility compared as visibility (no VIS/RVR conversion credit).")
        else:
            lines.append(f"{name} alternate table applied (OM-A 10.1.5.4, {name} only, "
                         f"{'p.345' if region == 'USA' else 'p.346'}) - see the planning line; visibility compared "
                         "as visibility (no VIS/RVR conversion credit).")
    if pm.get("vis_m"):
        from ..parsers.common import parse_visibility_sm_token
        steps = ["1/4", "1/2", "3/4", "1", "1+1/4", "1+1/2", "1+3/4", "2", "2+1/2", "3", "4", "5", "6"]
        ok = next((x for x in steps if (parse_visibility_sm_token(x + "SM" if "+" not in x else
                                                                  x.split("+")[0] + "+" + x.split("+")[1] + "SM")
                                        or 0) >= pm["vis_m"]), None)
        lines.append(f"Required visibility {pm['vis_m']} m - lowest TAF value that meets it: "
                     + (f"{ok.replace('+', ' ')}SM." if ok else "more than 6SM."))
    items = "".join(f"<li>{escape(x)}</li>" for x in lines)
    return (f"<p style='margin:8px 0 2px'><b>{name} airport ({escape(a.flags.get('country') or '')}) - rules "
            f"applied</b></p><ul style='margin-top:0'>{items}</ul>")


def minima_summary(a: AirportAssessment) -> str:
    """Plain-language minima summary (HTML, colours of the current theme)."""
    return resolve(_minima_summary_raw(a))
