"""Dashboard: overview of recent assessments and outstanding issues."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from PySide6.QtWidgets import QGridLayout, QGroupBox, QLabel, QListWidget, QPushButton, QVBoxLayout, QWidget

from ...core.enums import VerificationStatus
from ..widgets import Card, fill_table, hbox, make_table, page_header


class DashboardPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        new_btn = QPushButton("New flight assessment")
        new_btn.setObjectName("Primary")
        new_btn.clicked.connect(lambda: self.main.navigate("Flight Assessment"))
        demo_btn = QPushButton("Run demo scenario")
        demo_btn.clicked.connect(self._run_demo)
        lay.addLayout(hbox(page_header("Dashboard", "Active flight assessments (last 24 h) and outstanding "
                                                    "operational issues."), None, demo_btn, new_btn))

        grid = QGridLayout()
        self.c_total = Card("Assessments (24 h)")
        self.c_invalid = Card("INVALID flights", status="INVALID")
        self.c_cond = Card("CONDITIONAL flights", status="CONDITIONAL")
        self.c_unknown = Card("UNKNOWN flights", status="UNKNOWN")
        self.c_rules = Card("Rules pending OM-A content", status="UNKNOWN")
        self.c_demo = Card("Rules with DEMO parameters", status="CONDITIONAL")
        for i, c in enumerate((self.c_total, self.c_invalid, self.c_cond, self.c_unknown, self.c_rules, self.c_demo)):
            grid.addWidget(c, i // 3, i % 3)  # 2 x 3 tiles - fits scaled / small screens
        lay.addLayout(grid)
        note = QLabel("Flight counts use the 'implemented checks' status of the latest assessment of each flight. "
                      "Overall status remains UNKNOWN until OM-A requirements are implemented.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        lay.addWidget(note)

        g = QGroupBox("Latest assessment per flight (24 h)")
        gl = QVBoxLayout(g)
        self.recent = make_table(["Time (UTC)", "Flight", "Date", "Route", "Alternates", "Type", "Overall",
                                  "Implemented checks", "Demo", "#"])
        self.recent.doubleClicked.connect(self._open_selected)
        gl.addWidget(self.recent)
        lay.addWidget(g, 3)

        g2 = QGroupBox("Outstanding issues (implemented checks)")
        g2l = QVBoxLayout(g2)
        self.issues = make_table(["Flight", "Airport", "Check", "Status", "Reason"])
        g2l.addWidget(self.issues)

        g3 = QGroupBox("Information required from you")
        g3l = QVBoxLayout(g3)
        self.required = QListWidget()
        self.required.setWordWrap(True)
        g3l.addWidget(self.required)
        lay.addLayout(hbox(g2, g3), 3)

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
        for card in (self.c_total, self.c_invalid, self.c_cond, self.c_unknown, self.c_rules, self.c_demo):
            card.restyle()
        self.refresh()

    def refresh(self) -> None:
        repo = self.services.repo
        rows = repo.list_assessments(500)
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        recent = [r for r in rows if r["created_at"] and r["created_at"] >= cutoff]
        latest: dict[tuple, dict] = {}
        for r in recent:  # rows are newest first
            key = (r["flight_number"], r["flight_date"])
            latest.setdefault(key, r)
        flights = list(latest.values())
        self.c_total.set_value(str(len(recent)))
        self.c_invalid.set_value(str(sum(1 for r in flights if r["implemented"] == "INVALID")))
        self.c_cond.set_value(str(sum(1 for r in flights if r["implemented"] == "CONDITIONAL")))
        self.c_unknown.set_value(str(sum(1 for r in flights if r["implemented"] == "UNKNOWN")))

        fill_table(self.recent, [[f"{r['created_at']:%d %b %H:%M}", r["flight_number"], r["flight_date"],
                                  r["route"], r["alternates"], r["aircraft_type"], r["overall"], r["implemented"],
                                  "DEMO" if r["demo"] else "", r["id"]] for r in flights], status_cols=(6, 7))
        issue_rows = []
        for r in flights:
            for i in r["issues"]:
                issue_rows.append([r["flight_number"], i["icao"], i["check"], i["status"], i["reason"]])
        order = {"INVALID": 0, "UNKNOWN": 1, "CONDITIONAL": 2}
        issue_rows.sort(key=lambda x: order.get(x[3], 9))
        fill_table(self.issues, issue_rows, status_cols=(3,))

        rules = repo.list_rules()
        pending = [r for r in rules if r.verification_status == VerificationStatus.PLACEHOLDER]
        demo = [r for r in rules if r.verification_status == VerificationStatus.DEMO]
        self.c_rules.set_value(str(len(pending)))
        self.c_demo.set_value(str(len(demo)))
        self.required.clear()
        self.required.addItem("OM-A (PDF) - all applicable chapters and current revision. Register it in OM-A Library.")
        for r in pending + demo:
            if r.required_information:
                self.required.addItem(f"[{r.rule_id}] {r.required_information}")
