"""EDTO reference page - OM-A 10.5 and Ops Specs 2.3.1 data from the rule base."""

from __future__ import annotations

from html import escape

from PySide6.QtWidgets import QTextBrowser, QVBoxLayout, QWidget

from ...palette import resolve
from ..widgets import page_header


class EdtoPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("EDTO Assessment",
                                  "EDTO is assessed in Flight Assessment > Crew / EDTO: tick 'EDTO flight', enter the "
                                  "planned maximum diversion time, then add each EDTO alternate with its WX window and "
                                  "choose the approach (saved in Approach Minima, or Manual). The table shows the EDTO "
                                  "planning minima; the assessment compares the TAF with them. This page shows the "
                                  "OM-A data the engine uses."))
        self.view = QTextBrowser()
        lay.addWidget(self.view, 1)

    def refresh(self) -> None:
        rules = {r.rule_id: r for r in self.services.repo.list_rules()}

        def p(rid: str, key: str, default=None):
            r = rules.get(rid)
            return r.parameters.get(key, default) if r else default

        def status(rid: str) -> str:
            r = rules.get(rid)
            return f"{rid} - {r.verification_status.value}" if r else f"{rid} - missing"

        h = ["<h3>Approvals (Operations Specifications, OM-A 2.3.1)</h3>",
             "<table cellpadding='4' border='1' style='border-collapse:collapse;border-color:var(--border);'>"
             "<tr><th>Type</th><th>EDTO-approved registrations</th><th>Threshold</th><th>Max diversion</th>"
             "<th>Max distance</th><th>OEI speed</th><th>Reference weight</th><th>LVO approach</th></tr>"]
        dist = p("OMA-10.5.2-01", "max_diversion_distance_nm", {}) or {}
        spd = p("OMA-10.5.2-01", "diversion_speed_kt", {}) or {}
        wt = p("OMA-10.5.2-01", "reference_weight_kg", {}) or {}
        from ...data.fleet import fleet_families
        # the fleet comes from the OM-A pack (and the Ops Specs rule itself), never from the program
        ops = rules.get("OMA-2.3.1-01")
        fams = sorted(set(fleet_families(self.services.repo)) |
                      {k for k, v in (ops.parameters if ops else {}).items() if isinstance(v, dict)})
        for fam in fams:
            spec = p("OMA-2.3.1-01", fam, {}) or {}
            mx = spec.get("edto_max_diversion_min")
            h.append(f"<tr><td>{fam}</td><td>{escape(', '.join(spec.get('edto_registrations', [])))}</td>"
                     f"<td>{spec.get('edto_threshold_min', '-')} min</td><td>{mx or '-'} min</td>"
                     f"<td>{(dist.get(fam) or {}).get(str(mx), '-')} NM</td><td>{spd.get(fam, '-')} kt</td>"
                     f"<td>{wt.get(fam, '-')} kg</td><td>{'yes' if spec.get('lvo_approach') else 'NO'}</td></tr>")
        # operator statement 2026-12-06: EDTO 180 min for some registrations, OM-A not yet updated (OPR-EDTO180-001)
        from ...engine.edto_approval import R_EDTO180, diversion_distance
        regs180 = p(R_EDTO180, "registrations", []) or []
        if regs180:
            for fam in fams:
                spec = p("OMA-2.3.1-01", fam, {}) or {}
                mine = [r for r in regs180 if r in spec.get("edto_registrations", []) or
                        r in (p("OMA-2.3.3-01", fam, []) or [])]
                if not mine:
                    continue
                d180, _src180 = diversion_distance(self.services.repo.load_ruleset(), fam, 180)
                h.append(f"<tr><td>{fam}</td><td>{escape(', '.join(mine))}</td>"
                         f"<td>{spec.get('edto_threshold_min', '-')} min</td><td>180 min (and 120)</td>"
                         f"<td>{f'{d180:.0f} NM' if d180 else 'unknown'}</td><td>{spd.get(fam, '-')} kt</td>"
                         f"<td>{wt.get(fam, '-')} kg</td><td>{'yes' if spec.get('lvo_approach') else 'NO'}</td></tr>")
        h.append("</table><p style='color:var(--muted);'>" + status("OMA-2.3.1-01") + "; " + status("OMA-10.5.2-01") +
                 "; " + status(R_EDTO180) + ". 180 min rows: operator statement 2026-12-06 - the OM-A (Ops Specs, "
                 "10.5.2) is not updated yet, so 120 min stays available for these aircraft. A 180 min distance not "
                 "given in OM-A 10.5.2 Table 3 is 'unknown' until entered in rule " + R_EDTO180 + ".</p>")

        prec = p("OMA-10.5.1.7-01", "precision", {}) or {}
        npa = p("OMA-10.5.1.7-01", "npa_circling", {}) or {}
        h.append("<h3>EDTO dispatch weather minima (OM-A 10.5.1.7.2)</h3>"
                 "<table cellpadding='4' border='1' style='border-collapse:collapse;border-color:var(--border);'>"
                 "<tr><th>Approach</th><th>Ceiling</th><th>Visibility</th></tr>"
                 f"<tr><td>CAT I or CAT II &amp; III</td><td>DH/DA + {prec.get('ceiling_add_ft')} ft</td>"
                 f"<td>authorised + {prec.get('vis_add_m')} m</td></tr>"
                 f"<tr><td>Non-precision or circling</td><td>MDH/MDA + {npa.get('ceiling_add_ft')} ft</td>"
                 f"<td>authorised + {npa.get('vis_add_m')} m</td></tr></table>"
                 "<p>Period of validity (10.5.1.7.3): 1 h before the earliest ETA to 1 h after the latest ETA at "
                 "each EDTO alternate; earliest / latest ETA are entered from the CFP. TAF application: "
                 "OM-A 10.1.7.4 EDTO row (transient and persistent TEMPO/PROB applicable; mean and gust winds). "
                 "Adequate airport: RFFS category 4 or above (10.5.1.4.3); the RFFS table (10.1.4.2.1) for en-route "
                 "alternates is also applied.</p><p style='color:var(--muted);'>" + status("OMA-10.5.1.7-01") + "</p>")

        f = rules.get("OMA-10.5.1.7.5-01")
        if f:
            h.append("<h3>Critical fuel scenario (OM-A 10.5.1.7.5) - checklist, not computed</h3><p>" +
                     escape(f.description) + "</p>")
        h.append("<h3>Not computed by the application</h3><ul><li>Route geometry, ETPs, CP, EEP/EXP and area of "
                 "operation plotting (from the CFP)</li><li>Critical fuel scenario quantities</li><li>EDTO maintenance "
                 "release, service check and MEL EDTO provisos</li></ul>")
        self.view.setHtml(resolve("".join(h)))

    def on_theme(self) -> None:
        self.refresh()
