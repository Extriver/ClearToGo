"""Render a FlightAssessment as a self-contained HTML report.

The HTML is restricted to the subset supported by Qt's rich-text engine
(QTextBrowser) so it renders both in the application and in a web browser.
"""

from __future__ import annotations

from html import escape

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
    for g in v["groups"]:
        if g["relevant"]:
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


def _notam_rows(entries: list, edge: str, show_why: bool) -> str:
    rows = []
    for it in entries:
        tag = " (possibly in force)" if it["possible"] else ""
        why = (f"<br><span style='color:var(--review);'>why flagged: {escape(it.get('why', ''))}</span>"
               if show_why and it.get("why") else "")
        rows.append(f"<tr><td width='24%' style='color:{edge}; font-weight:bold;'>{escape(it['label'])}</td>"
                    f"<td><b>{escape(it['id'])}</b> <span style='color:var(--muted);'>{escape(it['validity'])}"
                    f"{escape(tag)}</span><br><span style='font-family:Consolas,monospace;'>"
                    f"{escape(it['text'])}</span>{why}</td></tr>")
    return "<table width='100%' cellspacing='0' cellpadding='4' border='0'>" + "".join(rows) + "</table>"


def notam_section(a: AirportAssessment) -> str:
    """NOTAMs under the TAF: first those needing a manual review (full text, why), then the other NOTAMs relevant
    for dispatch in the airport's window (closures, runways, approaches, equipment, RFF, fuel)."""
    from ..engine.notam_view import relevant_notams
    v = relevant_notams(a)
    if v is None:
        return "<h3>NOTAMs</h3><p style='color:var(--muted);'>No NOTAMs provided for this airport.</p>"
    parts = []
    if v["review"]:
        parts.append(f"<h3 style='color:var(--review);'>NOTAMs to review ({len(v['review'])}) "
                     "<span style='font-size:small; color:var(--muted);'>in force during the window, no automatic "
                     "check - read and decide</span></h3>" + _notam_rows(v["review"], "var(--review)", True))
    parts.append("<h3>NOTAMs <span style='font-size:small; color:var(--muted);'>relevant for dispatch, in force "
                 "during the window</span></h3>")
    parts.append(_notam_rows(v["items"], "var(--accent)", False) if v["items"] else
                 "<p style='color:var(--muted);'>No other dispatch-relevant NOTAM in force during the window.</p>")
    if v["hidden"]:
        parts.append(f"<p style='color:var(--muted); font-size:small;'>{v['hidden']} other NOTAM(s) not shown "
                     "(taxiway / apron / lights not used for minima / airspace / general / not relevant for the "
                     "operator)</p>")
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
    h.append(resolve(notam_section(a)))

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


def _render_html_raw(fa: FlightAssessment) -> str:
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


def render_html(fa: FlightAssessment) -> str:
    """Full assessment report (HTML, colours of the current theme)."""
    return resolve(_render_html_raw(fa))
