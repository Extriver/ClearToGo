"""Today's flights (Home): every saved flight on one board - Upcoming / Airborne / Archive, its status and what is
left to resolve, a preview of the selected flight and the notices (new / updated packages).

Redesign 'Today's flights' (operator 2026-12-24, mockup approved). The status and the 'to resolve' list come from the
flight's own calculation (engine/flight_todo.py, saved with the flight); nothing is decided here.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.enums import Status
from ...palette import c as pal

COLS = ["STD", "Flight", "Route", "Aircraft", "Captain", "Status", "To resolve", "Departs in", "#"]
ID_COL, STATUS_COL = 8, 5
SEGMENTS = ("upcoming", "airborne", "archive")
TONE = {"VALID": "valid", "CONDITIONAL": "cond", "INVALID": "invalid", "UNKNOWN": "unknown"}


def _status_of(result: dict) -> tuple[str, str]:
    """(chip text, palette tone) of a saved flight."""
    from ...engine.flight_todo import LABEL
    r = result or {}
    if r.get("package") == "new":
        return "NEW PACKAGE", "import"
    if r.get("package_updated"):
        return "PACKAGE UPDATED", "import"
    v = r.get("verdict")
    if not v and r:  # flights saved before 2026-12-24
        v = ("INVALID" if r.get("edto") == "NO-GO" or r.get("not_suitable") else
             "UNKNOWN" if r.get("edto") == "NOT CONFIRMED" or r.get("insufficient") else
             "VALID" if r.get("airports") else "")
    if not v:
        return "NOT CALCULATED", "muted"
    return LABEL.get(Status(v), v), TONE.get(v, "unknown")


def _resolve_text(result: dict) -> tuple[str, str]:
    """(first thing to resolve, tone)."""
    r = result or {}
    if r.get("package") == "new":
        return "Choose captain, then calculate", "text"
    if r.get("package_updated"):
        return "New package files - open to re-import", "text"
    todo = r.get("todo") or []
    if todo:
        st, title, text = todo[0]
        more = f"  (+{len(todo) - 1} more)" if len(todo) > 1 else ""
        return f"{title.split('·')[0].strip()}: {text}{more}", TONE.get(st, "text")
    if not r:
        return "Open to calculate", "muted"
    return "Nothing", "muted"


def _hm(delta: timedelta) -> str:
    m = max(int(delta.total_seconds() // 60), 0)
    if m >= 48 * 60:
        return f"{m // 1440} d"
    return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"


class Chip(QLabel):
    def __init__(self, text: str, tone: str):
        super().__init__(text)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bg = {"muted": "panel2", "import": "import_bg"}.get(tone, f"{tone}_bg")
        fg = "import" if tone == "import" else tone
        self.setStyleSheet(f"background:{pal(bg)}; color:{pal(fg)}; font-weight:700; font-size:8pt; "
                           "padding:2px 9px; border-radius:10px;")
        self.setFixedHeight(21)


ROLE_WORD = {"DEP": "departure", "DEST": "destination", "ALTN": "dest. alternate", "EDTO": "EDTO airport",
             "60 MIN": "60-min airport", "T/O ALTN": "take-off altn"}
RESULT_WORD = {"VALID": "OK", "CONDITIONAL": "check", "INVALID": "below minima", "UNKNOWN": "no data"}


class MiniTimeline(QWidget):
    """Preview card: per airport the time its weather is checked (its window), coloured by the result, with the
    window times and the result in words; dashed STD / STA lines (operator 2026-12-24: 'what am I supposed to
    understand from it?')."""

    ROW = 34

    def __init__(self):
        super().__init__()
        self.wins: list = []
        self.std = self.sta = None
        self.setFixedHeight(0)

    def set_data(self, wins: list, std, sta) -> None:
        self.wins, self.std, self.sta = wins, std, sta
        self.setFixedHeight(len(wins) * self.ROW + 20 if wins else 0)
        self.setVisible(bool(wins))
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt API
        if not self.wins:
            return
        ts = [datetime.fromisoformat(t) for w in self.wins for t in (w[3], w[4])]
        ts += [t for t in (self.std, self.sta) if t]
        lo, hi = min(ts) - timedelta(minutes=20), max(ts) + timedelta(minutes=20)
        span = (hi - lo).total_seconds() or 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont(self.font())
        f.setPointSizeF(8)
        bold = QFont(f)
        bold.setWeight(QFont.Weight.DemiBold)
        x0, x1 = 2.0, self.width() - 2.0
        x = lambda t: x0 + (t - lo).total_seconds() / span * (x1 - x0)  # noqa: E731
        bottom = len(self.wins) * self.ROW
        for t, name in ((self.std, "STD"), (self.sta, "STA")):
            if not t:
                continue
            xx = x(t)
            pen = QPen(QColor(pal("muted")), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            for i in range(len(self.wins)):  # under the bars (drawn first): never across a window or the text lines
                y = i * self.ROW
                p.drawLine(QPointF(xx, y + 16), QPointF(xx, y + (self.ROW if i == len(self.wins) - 1 else 30)))
            p.setFont(f)
            label = f"{name} {t:%H%M}Z"
            w = 70
            left = min(max(xx - w / 2, x0), x1 - w)
            p.drawText(QRectF(left, bottom + 3, w, 14), Qt.AlignmentFlag.AlignCenter, label)
        for i, (icao, role, st, s, e) in enumerate(self.wins):
            y = i * self.ROW
            a_t, b_t = datetime.fromisoformat(s), datetime.fromisoformat(e)
            col = QColor(pal(TONE.get(st, "unknown")))
            p.setFont(bold)
            p.setPen(QColor(pal("text")))
            p.drawText(QRectF(x0, y, 60, 15), Qt.AlignmentFlag.AlignVCenter, icao)
            p.setFont(f)
            p.setPen(QColor(pal("muted")))
            p.drawText(QRectF(x0 + 40, y, 120, 15), Qt.AlignmentFlag.AlignVCenter, ROLE_WORD.get(role, role.lower()))
            when = f"{a_t:%H%M}" + (f"-{b_t:%H%M}Z" if b_t > a_t else "Z")
            p.setPen(col)
            p.drawText(QRectF(x1 - 170, y, 170, 15), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{when}  {RESULT_WORD.get(st, st.lower())}")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal("panel2")))
            p.drawRoundedRect(QRectF(x0, y + 20, x1 - x0, 4), 2, 2)
            p.setBrush(col)
            a, b = x(a_t), x(b_t)
            p.drawRoundedRect(QRectF(a, y + 18, max(b - a, 6), 8), 3, 3)
        p.end()


class FlightPreview(QFrame):
    """Right-hand card of the board: the selected flight, what to resolve, its timeline, Open flight."""

    def __init__(self, board: "DashboardPage"):
        super().__init__()
        self.board = board
        self.setObjectName("PreviewCard")
        self.setFixedWidth(340)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(6)
        h = QHBoxLayout()
        self.title = QLabel("")
        self.title.setObjectName("PreviewTitle")
        h.addWidget(self.title, 1)
        self.chip_box = QHBoxLayout()
        h.addLayout(self.chip_box)
        v.addLayout(h)
        self.sub = QLabel("")
        self.sub.setObjectName("Muted")
        self.sub.setWordWrap(True)
        v.addWidget(self.sub)
        v.addSpacing(8)
        self.todo_head = QLabel("TO RESOLVE")
        self.todo_head.setObjectName("ListHead")
        v.addWidget(self.todo_head)
        self.todo = QLabel("")
        self.todo.setWordWrap(True)
        self.todo.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.todo)
        v.addSpacing(8)
        self.tl_head = QLabel("WEATHER WINDOWS (UTC)")
        self.tl_head.setObjectName("ListHead")
        v.addWidget(self.tl_head)
        self.tl_note = QLabel("When each airport's forecast is checked against its minima. Colour = result.")
        self.tl_note.setObjectName("Muted")
        self.tl_note.setWordWrap(True)
        v.addWidget(self.tl_note)
        self.mini = MiniTimeline()
        v.addWidget(self.mini)
        v.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.archive_btn = QPushButton("Move to archive")
        self.archive_btn.clicked.connect(lambda: board._archive_flow(board.segment != "archive"))
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setObjectName("Danger")
        self.delete_btn.clicked.connect(board._delete_flow)
        row.addWidget(self.archive_btn, 1)
        row.addWidget(self.delete_btn)
        v.addLayout(row)
        self.open_btn = QPushButton("Open flight")
        self.open_btn.setObjectName("Primary")
        self.open_btn.clicked.connect(lambda: board.open_flow())
        v.addWidget(self.open_btn)
        self.show_flow(None)

    def show_flow(self, f: Optional[dict]) -> None:
        while self.chip_box.count():
            w = self.chip_box.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        empty = f is None
        for w in (self.todo_head, self.open_btn, self.archive_btn, self.delete_btn):
            w.setVisible(not empty)
        if empty:
            self.title.setText("No flight selected")
            self.sub.setText("Select a flight, import a flight package or start a new flight.")
            self.todo.setText("")
            self.tl_head.hide()
            self.tl_note.hide()
            self.mini.set_data([], None, None)
            self.setStyleSheet("")
            return
        r = f["result"] or {}
        text, tone = _status_of(r)
        self.chip_box.addWidget(Chip(text, tone))
        edge = pal(tone) if tone != "muted" else pal("border")
        self.setStyleSheet(f"QFrame#PreviewCard {{ background:{pal('panel')}; border:1px solid {pal('border')}; "
                           f"border-left:4px solid {edge}; border-radius:12px; }}")
        self.title.setText(f"{f['flight_number'] or '-'}   {(f['route'] or '').replace('-', ' → ')}")
        bits = [f"{f.get('aircraft') or ''} {f.get('reg') or ''}".strip(),
                f"STD {f['std']:%d %b %H%MZ}" if f["std"] else "", f"STA {f['sta']:%H%MZ}" if f.get("sta") else "",
                f"EDTO {r['edto']}" if r.get("edto") else ""]
        self.sub.setText("  ·  ".join(b for b in bits if b))
        todo = r.get("todo") or []
        if r.get("package") == "new":
            items = [("import", "<b>New package</b>: choose the captain, then the flight is calculated.")]
        elif r.get("package_updated"):
            items = [("import", "<b>Package updated</b>: open the flight to re-import the new files.")]
        else:
            items = [(TONE.get(st, "unknown"), f"<b>{escape(title)}</b>: {escape(txt)}") for st, title, txt in todo]
        if not items:
            items = [("muted", "Nothing to resolve." if r else "Not calculated yet - open the flight.")]
        self.todo_head.setText(f"TO RESOLVE ({len(todo)})" if todo else "TO RESOLVE")
        self.todo.setText("".join(f"<p style='margin:0 0 6px 0'><span style='color:{pal(t)}'>&#9679;</span>"
                                  f"&nbsp; {x}</p>" for t, x in items[:6]))
        wins = r.get("windows") or []
        self.mini.set_data(wins, f["std"], f.get("sta"))
        self.tl_head.setVisible(bool(wins))
        self.tl_note.setVisible(bool(wins))
        self.archive_btn.setText("Move back to active" if self.board.segment == "archive" else "Move to archive")


class NoticeBar(QFrame):
    """One place for what the program did by itself (new / updated packages, flights moved to the archive)."""

    def __init__(self, board: "DashboardPage"):
        super().__init__()
        self.board = board
        self.setObjectName("NoticeBar")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 6, 8, 6)
        self.text = QLabel("")
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setWordWrap(True)
        h.addWidget(self.text, 1)
        self.dismiss = QPushButton("Dismiss")
        self.dismiss.clicked.connect(self._dismiss)
        h.addWidget(self.dismiss)
        self.hide()

    def show_notices(self, notices: list[str]) -> None:
        self.text.setText("&nbsp;&nbsp;·&nbsp;&nbsp;".join(notices[-4:]))
        self.setVisible(bool(notices))

    def _dismiss(self) -> None:
        if hasattr(self.board.main, "notices"):
            self.board.main.notices.clear()
        self.hide()


class DashboardPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.segment = "upcoming"
        self._flows: dict[int, dict] = {}
        self._seg: dict[str, list] = {k: [] for k in SEGMENTS}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # ---- title, search, import, new flight
        head = QHBoxLayout()
        head.setSpacing(8)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        self.date_lbl = QLabel("")
        self.date_lbl.setObjectName("Muted")
        title = QLabel("Today's flights")
        title.setObjectName("PageTitle")
        tv.addWidget(self.date_lbl)
        tv.addWidget(title)
        head.addLayout(tv, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search flight, airport, registration")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.setStyleSheet("QLineEdit { padding: 5px 10px; min-height: 24px; }")
        self.search.textChanged.connect(lambda _t: self._fill())
        self.t_import = QPushButton("Import flight package")
        self.t_import.setObjectName("Import")
        self.t_import.setToolTip("Open a flight package folder: the flight is filled in and calculated after you "
                                 "choose the captain. New packages in the flight packages folder (Settings) are "
                                 "added to the board automatically.")
        self.t_import.clicked.connect(lambda: self._import_package())
        self.t_new = QPushButton("New flight")
        self.t_new.setObjectName("Primary")
        self.t_new.setToolTip("Start a new flight (paste the AFP or enter it).")
        self.t_new.clicked.connect(self._new_flight)
        for w in (self.search, self.t_import, self.t_new):
            w.setFixedHeight(34)
            head.addWidget(w, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(head)

        self.notice = NoticeBar(self)
        lay.addWidget(self.notice)

        # ---- segments + refresh
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.seg_btns: dict[str, QPushButton] = {}
        self._seg_group = QButtonGroup(self)
        tips = {"upcoming": "Flights that have not departed yet (STD ahead).",
                "airborne": "Departed, STA not passed yet.",
                "archive": "Flights whose STA has passed (or moved here by hand)."}
        for key in SEGMENTS:
            b = QPushButton(key.title())
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setMinimumWidth(118)
            b.setToolTip(tips[key])
            self._seg_group.addButton(b)
            b.clicked.connect(lambda _c=False, k=key: self.set_segment(k))
            seg.addWidget(b)
            self.seg_btns[key] = b
        self.seg_btns["upcoming"].setChecked(True)
        seg.addSpacing(8)
        self.refresh_btn = QPushButton()  # drawn icon, not a font symbol (see dispatch_flow._button_icons)
        self.refresh_btn.setObjectName("RowButton")
        self.refresh_btn.setFixedSize(32, 30)
        self.refresh_btn.setAccessibleName("Refresh")
        self.refresh_btn.setToolTip("Look in the flight packages folder now (new / updated packages) and update the "
                                    "board. Also done every minute.")
        self.refresh_btn.clicked.connect(self.refresh_now)
        seg.addWidget(self.refresh_btn)
        seg.addStretch(1)
        self.info_lbl = QLabel("")
        self.info_lbl.setObjectName("Muted")
        seg.addWidget(self.info_lbl)
        lay.addLayout(seg)
        self._button_icons()

        # ---- board | preview
        main_row = QHBoxLayout()
        main_row.setSpacing(12)
        self.flows = QTableWidget(0, len(COLS))
        self.flows.setObjectName("Board")
        self.flows.setHorizontalHeaderLabels([c.upper() for c in COLS])
        self.flows.setColumnHidden(ID_COL, True)
        self.flows.verticalHeader().setVisible(False)
        self.flows.verticalHeader().setDefaultSectionSize(46)
        self.flows.setShowGrid(False)
        self.flows.setWordWrap(False)
        self.flows.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.flows.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.flows.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.flows.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setHighlightSections(False)
        for c, w in enumerate((70, 80, 124, 130, 118, 150, 0, 96)):
            if w:
                hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
                self.flows.setColumnWidth(c, w)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.flows.itemSelectionChanged.connect(self._selected)
        self.flows.doubleClicked.connect(lambda *_: self.open_flow())
        self.flows.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.flows.customContextMenuRequested.connect(self._menu)
        main_row.addWidget(self.flows, 1)
        self.preview = FlightPreview(self)
        main_row.addWidget(self.preview)
        lay.addLayout(main_row, 1)
        self.empty_lbl = QLabel("", self.flows.viewport())
        self.empty_lbl.setObjectName("Muted")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.hide()

        # the 'departs in' times move on by themselves
        self._clock = QTimer(self)
        self._clock.setInterval(60_000)
        self._clock.timeout.connect(lambda: self.refresh() if self.isVisible() else None)
        self._clock.start()

    # ------------------------------------------------------------------ helpers
    def _button_icons(self) -> None:
        from ..main_window import svg_icon
        from .dispatch_flow import IMPORT_ICON, REFRESH_ICON
        self.refresh_btn.setIcon(QIcon(svg_icon(REFRESH_ICON, pal("text"), 16)))
        self.refresh_btn.setIconSize(QSize(16, 16))
        self.t_import.setIcon(QIcon(svg_icon(IMPORT_ICON, pal("import"), 16)))
        self.t_import.setIconSize(QSize(16, 16))

    def _flow_id(self) -> Optional[int]:
        row = self.flows.currentRow()
        if row < 0 or self.flows.item(row, ID_COL) is None:
            return None
        return int(self.flows.item(row, ID_COL).text())

    def set_segment(self, key: str) -> None:
        self.segment = key
        self.seg_btns[key].setChecked(True)
        self._fill()

    def notices_changed(self) -> None:
        self.notice.show_notices(list(getattr(self.main, "notices", [])))

    # ------------------------------------------------------------------ actions
    def _new_flight(self) -> None:
        self.main.navigate("Dispatch Flow")
        self.main.page("Dispatch Flow").new_flight()

    def refresh_now(self) -> None:
        page = self.main.page("Dispatch Flow")
        if page is not None and hasattr(page, "refresh_now"):
            page.refresh_now()                    # the board updates when the packages are read
        self.refresh()

    def _import_package(self, folder: str = "") -> None:
        """Choose the package folder here (Cancel stays on this page); the flight then opens, is filled in, the
        captain asked and the flight calculated."""
        from .dispatch_flow import packages_folder
        if not folder:
            start = packages_folder(auto_only=False)
            folder = QFileDialog.getExistingDirectory(self, "Flight package folder", str(start) if start else "")
        if not folder:
            return
        self.main.navigate("Dispatch Flow")
        self.main.page("Dispatch Flow").import_flight_package([folder])

    def open_flow(self, *_args) -> None:
        fid = self._flow_id()
        if fid is None:
            return
        self.main.navigate("Dispatch Flow")
        self.main.page("Dispatch Flow").load_flow(fid)

    def _archive_flow(self, archived: bool) -> None:
        fid = self._flow_id()
        if fid is None:
            return
        page = self.main.page("Dispatch Flow")
        if archived and page is not None and not page.may_archive(fid):
            return
        self.services.repo.set_flow_archived(fid, archived)
        if page is not None and hasattr(page, "refresh_flights"):
            page.refresh_flights()
        self.refresh()

    def _delete_flow(self) -> None:
        fid = self._flow_id()
        if fid is None:
            return
        f = self._flows.get(fid, {})
        label = f"{f.get('flight_number') or ''} {f.get('route') or ''}".strip()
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

    def _menu(self, pos) -> None:
        if self.flows.itemAt(pos) is None:
            return
        m = QMenu(self)
        m.addAction("Open flight", self.open_flow)
        if self.segment == "archive":
            m.addAction("Move back to active", lambda: self._archive_flow(False))
        else:
            m.addAction("Move to archive", lambda: self._archive_flow(True))
        m.addSeparator()
        m.addAction("Delete...", self._delete_flow)
        m.exec(self.flows.viewport().mapToGlobal(pos))

    def keyPressEvent(self, e) -> None:  # noqa: N802 - Qt API
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.flows.hasFocus():
            self.open_flow()
            return
        if e.key() == Qt.Key.Key_Delete and self.flows.hasFocus():
            self._delete_flow()
            return
        super().keyPressEvent(e)

    def _selected(self) -> None:
        fid = self._flow_id()
        self.preview.show_flow(self._flows.get(fid) if fid is not None else None)

    def on_theme(self) -> None:
        self._button_icons()
        self.refresh()

    # ------------------------------------------------------------------ data
    @staticmethod
    def segment_of(f: dict, now: datetime) -> str:
        from ...data.package_inbox import is_archived
        if is_archived(f.get("sta"), now, f.get("archived")):
            return "archive"
        return "airborne" if f["std"] and f["std"] <= now else "upcoming"

    def refresh(self) -> None:
        now = datetime.now(timezone.utc)
        self.date_lbl.setText(f"{now:%A %d %B %Y}  ·  {now:%H:%M} UTC")
        flows = self.services.repo.list_flows(500)
        self._flows = {f["id"]: f for f in flows}
        self._seg = {k: [] for k in SEGMENTS}
        for f in flows:
            self._seg[self.segment_of(f, now)].append(f)
        far = now + timedelta(days=3650)
        self._seg["upcoming"].sort(key=lambda f: f["std"] or far)
        self._seg["airborne"].sort(key=lambda f: f.get("sta") or far)
        self._seg["archive"].sort(key=lambda f: f["std"] or f["updated_at"] or now, reverse=True)
        for k in SEGMENTS:
            self.seg_btns[k].setText(f"{k.title()} ({len(self._seg[k])})")
        self.notices_changed()
        self._fill(now)

    def _fill(self, now: Optional[datetime] = None) -> None:
        now = now or datetime.now(timezone.utc)
        keep = self._flow_id()
        q = self.search.text().strip().upper()
        rows = [f for f in self._seg.get(self.segment, [])
                if not q or q in " ".join(str(f.get(k) or "") for k in ("flight_number", "route", "reg",
                                                                          "aircraft")).upper()]
        self.flows.setHorizontalHeaderItem(7, QTableWidgetItem(
            {"upcoming": "DEPARTS IN", "airborne": "LANDS IN", "archive": "STA"}[self.segment]))
        self.flows.setRowCount(0)
        bold = QFont(self.flows.font())
        bold.setBold(True)
        for r, f in enumerate(rows):
            self.flows.insertRow(r)
            res = f["result"] or {}
            cap = {"EXPERIENCED": "Experienced", "INEXPERIENCED": "Inexperienced"}.get(f.get("captain") or "", "")
            if self.segment == "upcoming":
                when = _hm(f["std"] - now) if f["std"] else "-"
            elif self.segment == "airborne":
                when = _hm(f["sta"] - now) if f.get("sta") else "-"
            else:
                when = f"{f['sta']:%d %b %H%MZ}" if f.get("sta") else "-"
            todo, tone = _resolve_text(res)
            text, st_tone = _status_of(res)
            vals = [f"{f['std']:%H%MZ}" if f["std"] else "-", f["flight_number"] or "-",
                    (f["route"] or "").replace("-", " → "),
                    f"{f.get('aircraft') or ''} {f.get('reg') or ''}".strip() or "-",
                    cap or "Choose…", "", todo, when, str(f["id"])]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c == 1:
                    it.setFont(bold)
                elif c == 4 and not cap:
                    it.setForeground(QColor(pal("cond")))
                    it.setFont(bold)
                elif c == 5:
                    it.setData(Qt.ItemDataRole.UserRole, text)  # the chip shows it
                elif c == 6:
                    it.setToolTip(val)
                    it.setForeground(QColor(pal(tone if tone in ("invalid", "unknown", "cond", "muted") else "text")))
                    if tone == "invalid":
                        it.setFont(bold)
                elif c in (3, 7):
                    it.setForeground(QColor(pal("muted")))
                if c == 0 and f["std"]:
                    it.setToolTip(f"{f['std']:%d %b %Y %H%MZ}")
                self.flows.setItem(r, c, it)
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            holder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(6, 0, 6, 0)
            hl.addWidget(Chip(text, st_tone))
            hl.addStretch(1)
            self.flows.setCellWidget(r, STATUS_COL, holder)
        self.empty_lbl.setText({"upcoming": "No upcoming flights. Import a flight package or start a new flight.",
                                "airborne": "No flight in the air.",
                                "archive": "No archived flights."}[self.segment])
        self.empty_lbl.setVisible(not rows)
        self._place_empty()
        ids = [int(self.flows.item(r, ID_COL).text()) for r in range(self.flows.rowCount())]
        if rows:
            self.flows.selectRow(ids.index(keep) if keep in ids else 0)
        else:
            self.preview.show_flow(None)
        page = self.main.page("Dispatch Flow") if hasattr(self.main, "page") else None
        look = getattr(page, "_last_look", None)
        self.info_lbl.setText("Sorted by " + {"upcoming": "STD", "airborne": "STA", "archive": "STD, latest first"}[
            self.segment] + (f"  ·  packages folder looked at {look:%H:%MZ}" if look else ""))

    def _place_empty(self) -> None:
        self.empty_lbl.setGeometry(0, 40, self.flows.viewport().width(), 40)

    def resizeEvent(self, e) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(e)
        self._place_empty()


__all__ = ["DashboardPage"]
