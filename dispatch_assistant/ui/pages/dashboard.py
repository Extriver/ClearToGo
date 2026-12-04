"""Home (Dashboard): today's operations - shortcuts, key numbers, recent flights, what needs attention.

Redesign 'Home 1' (operator 2026-12-04). Same information as before: saved Dispatch Flow flights (open / delete),
Flight Assessment results of the last 24 h, outstanding issues, rules waiting for content, information required.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.enums import VerificationStatus
from ...palette import c as pal
from ...palette import status_color
from ..widgets import fill_table, hbox, make_table

ICONS = {
    "new": '<path d="M12 5v14M5 12h14"/>',
    "flight": '<path d="M2 16l20-6-20-6 4 6-4 6z"/>',
    "map": '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v14M15 6v14"/>',
    "minima": '<path d="M3 20l7-7 4 4 7-9"/><path d="M15 8h6v6"/>',
}


class ActionTile(QPushButton):
    """Large shortcut: icon, title, one line of detail."""

    def __init__(self, icon: str, title: str, sub: str = "", primary: bool = False):
        super().__init__()
        self.icon_key, self.primary = icon, primary
        self.setObjectName("ActionTilePrimary" if primary else "ActionTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(66)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)
        self.ico = QLabel()
        self.ico.setObjectName("TileIcon")
        self.ico.setFixedSize(38, 38)
        self.ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.ico)
        tv = QVBoxLayout()
        tv.setSpacing(1)
        self.title = QLabel(title)
        self.title.setObjectName("TileTitle")
        self.sub = QLabel(sub)
        self.sub.setObjectName("TileSub")
        tv.addWidget(self.title)
        tv.addWidget(self.sub)
        lay.addLayout(tv, 1)
        for w in (self.ico, self.title, self.sub):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName(title)
        self.restyle()

    def set_text(self, title: str, sub: str) -> None:
        self.title.setText(title)
        self.sub.setText(sub)
        self.setAccessibleName(title)

    def restyle(self) -> None:
        from ..main_window import svg_icon
        col = "#FFFFFF" if self.primary else pal("accent" if self.icon_key == "flight" else "text")
        self.ico.setPixmap(svg_icon(ICONS[self.icon_key], col, 20))


class KpiTile(QFrame):
    """Key number with its label, one line of detail and a status edge."""

    def __init__(self, label: str, status: Optional[str] = None):
        super().__init__()
        self.setObjectName("Kpi")
        self.status = status
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        self.label = QLabel(label)
        self.label.setObjectName("KpiLabel")
        self.value = QLabel("-")
        self.value.setObjectName("KpiValue")
        self.sub = QLabel("")
        self.sub.setObjectName("Muted")
        for w in (self.label, self.value, self.sub):
            lay.addWidget(w)
        self.restyle()

    def set_value(self, v: str, sub: str = "") -> None:
        self.value.setText(v)
        self.sub.setText(sub)

    def restyle(self) -> None:
        edge = status_color(self.status) if self.status else pal("border")
        self.setStyleSheet(f"QFrame#Kpi {{ background:{pal('panel')}; border:1px solid {pal('border')}; "
                           f"border-left:4px solid {edge}; border-radius:12px; }}")
        self.value.setStyleSheet(f"color:{status_color(self.status)};" if self.status else "")


def _section(title: str) -> tuple[QFrame, QVBoxLayout, QHBoxLayout]:
    """White card with a bold title row; returns (card, body layout, title row for extra buttons)."""
    card = QFrame()
    card.setObjectName("HomeCard")
    v = QVBoxLayout(card)
    v.setContentsMargins(16, 14, 16, 14)
    v.setSpacing(10)
    head = QHBoxLayout()
    t = QLabel(title)
    t.setObjectName("SectionTitle")
    head.addWidget(t)
    head.addStretch(1)
    v.addLayout(head)
    return card, v, head


class DashboardPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self._last_flow: Optional[int] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        # ---- greeting
        head = QHBoxLayout()
        tv = QVBoxLayout()
        tv.setSpacing(2)
        self.date_lbl = QLabel("")
        self.date_lbl.setObjectName("Muted")
        title = QLabel("Today's operations")
        title.setObjectName("PageTitle")
        tv.addWidget(self.date_lbl)
        tv.addWidget(title)
        head.addLayout(tv, 1)
        demo_btn = QPushButton("Run demo scenario")
        demo_btn.setToolTip("Fictional demo flight (X*** airports, DMO* aircraft) in Flight Assessment.")
        demo_btn.clicked.connect(self._run_demo)
        head.addWidget(demo_btn, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(head)

        # ---- shortcuts
        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.t_new = ActionTile("new", "New flight", "Paste the AFP to start", primary=True)
        self.t_new.setToolTip("Start a new flight in Dispatch Flow (saved flights stay in the list below).")
        self.t_new.clicked.connect(self._new_flight)
        self.t_continue = ActionTile("flight", "Continue last flight", "No saved flight yet")
        self.t_continue.clicked.connect(self._continue)
        self.t_map = ActionTile("map", "EDTO Map", "Route and 120 min areas")
        self.t_map.clicked.connect(lambda: self.main.navigate("EDTO Map"))
        self.t_minima = ActionTile("minima", "Approach minima", "Published minima per airport")
        self.t_minima.clicked.connect(lambda: self.main.navigate("Approach Minima"))
        for t in (self.t_new, self.t_continue, self.t_map, self.t_minima):
            tiles.addWidget(t)
        lay.addLayout(tiles)

        # ---- key numbers
        kpis = QGridLayout()
        kpis.setHorizontalSpacing(12)
        self.k_flights = KpiTile("Flights saved (24 h)")
        self.k_bad = KpiTile("Not suitable / NO-GO", "INVALID")
        self.k_unknown = KpiTile("Cannot be confirmed", "UNKNOWN")
        self.k_rules = KpiTile("Rules waiting for you", "CONDITIONAL")
        for i, k in enumerate((self.k_flights, self.k_bad, self.k_unknown, self.k_rules)):
            kpis.addWidget(k, 0, i)
        lay.addLayout(kpis)

        # ---- recent flights (left) | attention + information required (right)
        bottom = QHBoxLayout()
        bottom.setSpacing(16)
        card, v, h = _section("Recent flights")
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.setContentsMargins(0, 8, 0, 0)
        self.flows = make_table(["Saved (UTC)", "Flight", "Route", "STD", "Result", "EDTO", "#"])
        self.flows.doubleClicked.connect(self.open_flow)
        self.flows.setColumnHidden(6, True)  # internal id
        self.flows.setMinimumHeight(150)
        self.flows.horizontalHeader().setStretchLastSection(True)
        fl.addWidget(self.flows, 1)
        open_btn, del_btn = QPushButton("Open"), QPushButton("Delete")
        open_btn.setToolTip("Reopen the selected flight in Dispatch Flow (also: double-click).")
        open_btn.clicked.connect(self.open_flow)
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._delete_flow)
        fl.addLayout(hbox(open_btn, del_btn, None))
        self.tabs.addTab(fw, "Dispatch Flow flights")
        aw = QWidget()
        al = QVBoxLayout(aw)
        al.setContentsMargins(0, 8, 0, 0)
        self.assess_stats = QLabel("")
        self.assess_stats.setObjectName("Muted")
        self.assess_stats.setWordWrap(True)
        al.addWidget(self.assess_stats)
        self.recent = make_table(["Time (UTC)", "Flight", "Date", "Route", "Alternates", "Type", "Overall",
                                  "Implemented checks", "Demo", "#"])
        self.recent.doubleClicked.connect(self._open_selected)
        self.recent.setColumnHidden(9, True)
        self.recent.horizontalHeader().setStretchLastSection(True)
        al.addWidget(self.recent, 1)
        self.tabs.addTab(aw, "Flight Assessment (24 h)")
        v.addWidget(self.tabs, 1)
        bottom.addWidget(card, 8)

        right = QVBoxLayout()
        right.setSpacing(16)
        card2, v2, _ = _section("Needs your attention")
        self.attention = QListWidget()
        self.attention.setObjectName("PlainList")
        self.attention.setWordWrap(True)
        self.attention.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        v2.addWidget(self.attention, 1)
        right.addWidget(card2, 3)
        card3, v3, _ = _section("Information required from you")
        self.required = QListWidget()
        self.required.setObjectName("PlainList")
        self.required.setWordWrap(True)
        self.required.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        v3.addWidget(self.required, 1)
        right.addWidget(card3, 2)
        bottom.addLayout(right, 5)
        lay.addLayout(bottom, 1)

    # ------------------------------------------------------------------ actions
    def _flow_id(self):
        row = self.flows.currentRow()
        if row < 0 or self.flows.item(row, 6) is None:
            return None
        return int(self.flows.item(row, 6).text())

    def _new_flight(self) -> None:
        self.main.navigate("Dispatch Flow")
        self.main.page("Dispatch Flow").new_flight()

    def _continue(self) -> None:
        if self._last_flow is None:
            self._new_flight()
            return
        self.main.navigate("Dispatch Flow")
        self.main.page("Dispatch Flow").load_flow(self._last_flow)

    def open_flow(self, *_args) -> None:
        fid = self._flow_id()
        if fid is None:
            return
        self.main.navigate("Dispatch Flow")
        self.main.page("Dispatch Flow").load_flow(fid)

    def _delete_flow(self) -> None:
        fid = self._flow_id()
        if fid is None:
            return
        label = " ".join(self.flows.item(self.flows.currentRow(), c).text() for c in (1, 2)).strip()
        if QMessageBox.question(self, "Delete flight", f"Delete saved flight {label}?") != \
                QMessageBox.StandardButton.Yes:
            return
        self.services.repo.delete_flow(fid)
        page = self.main.page("Dispatch Flow")
        if getattr(page, "flow_id", None) == fid:
            page.flow_id = None
        if page is not None and hasattr(page, "refresh_flights"):
            page.refresh_flights()
        self.refresh()

    def _run_demo(self) -> None:
        page = self.main.page("Flight Assessment")
        self.main.navigate("Flight Assessment")
        page.load_demo()
        page.run_assessment()

    def _open_selected(self) -> None:
        row = self.recent.currentRow()
        if row < 0:
            return
        aid = int(self.recent.item(row, 9).text())
        self.main.navigate("Assessment History")
        self.main.page("Assessment History").open_assessment(aid)

    def on_theme(self) -> None:
        for w in (self.t_new, self.t_continue, self.t_map, self.t_minima, self.k_flights, self.k_bad,
                  self.k_unknown, self.k_rules):
            w.restyle()
        self.refresh()

    # ------------------------------------------------------------------ data
    def _attention_item(self, status: str, title: str, sub: str) -> None:
        it = QListWidgetItem()
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 6, 2, 6)
        h.setSpacing(10)
        dot = QLabel()
        dot.setFixedSize(9, 9)
        dot.setStyleSheet(f"background:{status_color(status)}; border-radius:4px;")
        h.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        tv = QVBoxLayout()
        tv.setSpacing(1)
        t = QLabel(title)
        t.setTextFormat(Qt.TextFormat.RichText)
        t.setWordWrap(True)
        s = QLabel(sub)
        s.setObjectName("Muted")
        s.setWordWrap(True)
        tv.addWidget(t)
        tv.addWidget(s)
        h.addLayout(tv, 1)
        self.attention.addItem(it)
        self.attention.setItemWidget(it, w)
        it.setSizeHint(QSize(10, w.sizeHint().height()))

    def refresh(self) -> None:
        from html import escape
        repo = self.services.repo
        now = datetime.now(timezone.utc)
        self.date_lbl.setText(f"{now:%A %d %B %Y}  ·  {now:%H:%M} UTC")
        cutoff = now - timedelta(hours=24)

        flows = repo.list_flows(200)
        fill_table(self.flows, [[f"{f['updated_at']:%d %b %H:%M}" if f["updated_at"] else "",
                                 f["flight_number"] or "-", f["route"],
                                 f"{f['std']:%d %b %H%MZ}" if f["std"] else "",
                                 (f"{f['result'].get('suitable', 0)} suitable / {f['result'].get('not_suitable', 0)} "
                                  f"not / {f['result'].get('insufficient', 0)} no data") if f["result"] else "",
                                 f["result"].get("edto", "") if f["result"] else "", f["id"]] for f in flows])
        self._last_flow = flows[0]["id"] if flows else None
        if flows:
            f = flows[0]
            saved = f" · saved {f['updated_at']:%d %b %H:%M}" if f["updated_at"] else ""
            self.t_continue.set_text(f"Continue {f['flight_number'] or 'last flight'}",
                                     f"{(f['route'] or '').replace('-', ' → ')}{saved}")
        else:
            self.t_continue.set_text("Continue last flight", "No saved flight yet")
        day = [f for f in flows if f["updated_at"] and f["updated_at"] >= cutoff]
        res = [f["result"] or {} for f in day]
        bad = [f for f, r in zip(day, res) if r.get("edto") == "NO-GO" or r.get("not_suitable")]
        unk = [f for f, r in zip(day, res) if f not in bad and (r.get("edto") == "NOT CONFIRMED"
                                                                or r.get("insufficient"))]
        edto_n = sum(1 for r in res if r.get("edto"))
        self.k_flights.set_value(str(len(day)), f"{edto_n} with EDTO" if day else "Dispatch Flow")
        self.k_bad.set_value(str(len(bad)), ", ".join(sorted({f["flight_number"] or "-" for f in bad}))[:40]
                             or "none")
        self.k_unknown.set_value(str(len(unk)), "missing TAF, NOTAM or approach" if unk else "none")

        # Flight Assessment page: latest assessment per flight (24 h)
        rows = repo.list_assessments(500)
        recent = [r for r in rows if r["created_at"] and r["created_at"] >= cutoff]
        latest: dict[tuple, dict] = {}
        for r in recent:  # rows are newest first
            latest.setdefault((r["flight_number"], r["flight_date"]), r)
        flights = list(latest.values())
        n_inv = sum(1 for r in flights if r["implemented"] == "INVALID")
        n_cond = sum(1 for r in flights if r["implemented"] == "CONDITIONAL")
        n_unk = sum(1 for r in flights if r["implemented"] == "UNKNOWN")
        self.assess_stats.setText(
            f"{len(recent)} assessments (24 h) · latest per flight: {n_inv} INVALID · {n_cond} CONDITIONAL · "
            f"{n_unk} UNKNOWN. Counts use the 'implemented checks' status; the overall status stays UNKNOWN until "
            "the OM-A requirements are implemented. Double-click a row to open it.")
        fill_table(self.recent, [[f"{r['created_at']:%d %b %H:%M}", r["flight_number"], r["flight_date"],
                                  r["route"], r["alternates"], r["aircraft_type"], r["overall"], r["implemented"],
                                  "DEMO" if r["demo"] else "", r["id"]] for r in flights], status_cols=(6, 7))

        # needs attention: airports of the latest saved flights, then implemented-check issues
        self.attention.clear()
        seen = set()
        for f in flows[:6]:
            for icao, role, result in (f["result"] or {}).get("airports", []):
                st = {"NOT SUITABLE": "INVALID", "INSUFFICIENT DATA": "UNKNOWN"}.get(result)
                if st and (icao, role, f["flight_number"]) not in seen:
                    seen.add((icao, role, f["flight_number"]))
                    self._attention_item(st, f"<b>{escape(icao)}</b> · {escape(role)} · {escape(result.lower())}",
                                         f"{f['flight_number'] or '-'} {f['route'] or ''}"
                                         + (f" · STD {f['std']:%d %b %H%MZ}" if f["std"] else ""))
        issues = [(r["flight_number"], i) for r in flights for i in r["issues"]]
        order = {"INVALID": 0, "UNKNOWN": 1, "CONDITIONAL": 2}
        issues.sort(key=lambda x: order.get(x[1]["status"], 9))
        for fno, i in issues:
            self._attention_item(i["status"], f"<b>{escape(i['icao'])}</b> · {escape(i['check'])}",
                                 f"{fno} · {i['reason']}")
        if self.attention.count() == 0:
            self.attention.addItem("Nothing open - the latest flights have no unsuitable or unconfirmed airport.")

        rules = repo.list_rules()
        pending = [r for r in rules if r.verification_status == VerificationStatus.PLACEHOLDER]
        demo = [r for r in rules if r.verification_status == VerificationStatus.DEMO]
        self.k_rules.set_value(str(len(pending) + len(demo)),
                               f"{len(pending)} pending OM-A content · {len(demo)} demo parameters")
        self.required.clear()
        self.required.addItem("OM-A (PDF) - all applicable chapters and current revision. Register it in OM-A Library.")
        for r in pending + demo:
            if r.required_information:
                self.required.addItem(f"[{r.rule_id}] {r.required_information}")


__all__ = ["DashboardPage"]
