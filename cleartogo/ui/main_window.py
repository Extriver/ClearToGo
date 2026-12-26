"""Main window: icon rail navigation + stacked pages (redesign concept B "Clean Light", operator 2026-12-04)."""

from __future__ import annotations

import sys
from datetime import datetime, timezone

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QStyle,
    QStyledItemDelegate,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, APP_SHORT_NAME, APP_TAGLINE, DISCLAIMER, __version__, palette
from .pages.airport_db import AirportDatabasePage
from .pages.approach_db import ApproachMinimaPage
from .pages.dashboard import DashboardPage
from .pages.dispatch_flow import DispatchFlowPage
from .pages.edto import EdtoPage
from .pages.edto_map import EdtoMapPage
from .pages.flight_assessment import FlightAssessmentPage
from .pages.history import HistoryPage
from .pages.reference import ReferencePage
from .pages.notam import NotamPage
from .pages.oma_library import OmaLibraryPage
from .pages.rules import RulesPage
from .pages.settings import SettingsPage
from .pages.weather import WeatherPage
from .services import Services
from .widgets import install_wheel_guard

NAV = [
    ("Dashboard", DashboardPage),
    ("Dispatch Flow", DispatchFlowPage),
    ("Flight Assessment", FlightAssessmentPage),
    ("Airport Database", AirportDatabasePage),
    ("Approach Minima", ApproachMinimaPage),
    ("Weather", WeatherPage),
    ("NOTAM Analysis", NotamPage),
    ("EDTO Assessment", EdtoPage),
    ("EDTO Map", EdtoMapPage),
    ("OM-A Library", OmaLibraryPage),
    ("Operational Rules", RulesPage),
    ("Assessment History", HistoryPage),
    ("Reference", ReferencePage),
    ("Settings", SettingsPage),
]

# redesign 2026-12-24 (operator, mockup approved): five rail entries; every other page is reached from its entry
# (flights board -> flight; Reference -> databases, OM-A, rules, tools). Each page keeps its name (navigate()).
RAIL_ITEMS = ["Dashboard", "EDTO Map", "Weather", "Reference", "Settings"]
RAIL_OF = {"Dashboard": "Dashboard", "Dispatch Flow": "Dashboard", "EDTO Map": "EDTO Map", "Weather": "Weather",
           "Settings": "Settings"}  # any other page -> Reference
NAV_GROUPS = [("FLIGHTS", RAIL_ITEMS)]
PAGE_ROLE = Qt.ItemDataRole.UserRole
SHORT_ROLE = Qt.ItemDataRole.UserRole + 1
ICON_ROLE = Qt.ItemDataRole.UserRole + 2
SEP_ROLE = Qt.ItemDataRole.UserRole + 3

# rail label and icon (24x24 stroke paths) of each page
RAIL = {
    "Dashboard": ("Flights", '<path d="M2 16l20-6-20-6 4 6-4 6z"/>'),
    "EDTO Map": ("Map", '<path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v14M15 6v14"/>'),
    "Weather": ("Weather", '<path d="M7 18h10a4 4 0 0 0 0-8 6 6 0 0 0-11.6 1.5A3.5 3.5 0 0 0 7 18z"/>'),
    "Reference": ("Reference", '<path d="M5 4h11l3 3v13H5z"/><path d="M8 10h8M8 14h8M8 18h5"/>'),
    "Settings": ("Settings", '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2'
                 'M5 19l2-2M17 7l2-2"/>'),
}
SUN = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>'
MOON = '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>'
_icons: dict = {}


def svg_icon(paths: str, color: str, size: int = 22) -> QPixmap:
    """A stroke icon (inline SVG paths) in ``color``, sharp at the screen's scaling."""
    key = (paths, color, size)
    if key not in _icons:
        from PySide6.QtSvg import QSvgRenderer
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
               f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>')
        ratio = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
        pm = QPixmap(int(size * ratio), int(size * ratio))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        QSvgRenderer(QByteArray(svg.encode())).render(p)
        p.end()
        pm.setDevicePixelRatio(ratio)
        _icons[key] = pm
    return _icons[key]


class RailDelegate(QStyledItemDelegate):
    """Rail entry: icon above a short label; selected = blue tint, hover = grey tint; separators = a thin line.
    The item text stays the full page name (tooltips, tests, navigate())."""

    def sizeHint(self, option, index):  # noqa: N802 - Qt API
        return QSize(76, 13) if index.data(SEP_ROLE) else QSize(76, 54)

    def paint(self, p, option, index):
        r = option.rect
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if index.data(SEP_ROLE):
            p.setPen(QColor(palette.c("border")))
            y = r.center().y()
            p.drawLine(r.left() + 20, y, r.right() - 20, y)
            p.restore()
            return
        sel = bool(option.state & QStyle.StateFlag.State_Selected)
        hov = bool(option.state & QStyle.StateFlag.State_MouseOver)
        box = QRectF(r.adjusted(8, 2, -8, -2))
        if sel or hov:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(palette.c("side_sel" if sel else "hover")))
            p.drawRoundedRect(box, 10, 10)
        col = palette.c("accent") if sel else palette.c("side_text")
        pm = svg_icon(index.data(ICON_ROLE) or "", col)
        p.drawPixmap(int(r.center().x() - 11), r.top() + 7, pm)
        f = QFont(option.font)
        f.setPointSizeF(7.5)
        f.setWeight(QFont.Weight.DemiBold if sel else QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(QColor(col))
        p.drawText(QRectF(r.left(), r.top() + 31, r.width(), 18), Qt.AlignmentFlag.AlignHCenter,
                   index.data(SHORT_ROLE) or "")
        p.restore()


class MainWindow(QMainWindow):
    def __init__(self, services: Services):
        super().__init__()
        self.services = services
        install_wheel_guard()  # the mouse wheel never changes a field; it scrolls the page
        self.setWindowTitle(f"{APP_NAME} - {APP_TAGLINE}  v{__version__}")
        self._fit_to_screen()
        # the application's own title bar (operator 2026-12-26, mockup A + the flight's GO / NO-GO);
        # Settings > 'Standard Windows title bar' keeps the normal one
        from .title_bar import TitleBar, prepare_window, use_custom_bar
        self.title_bar = None
        if use_custom_bar():
            prepare_window(self)

        root = QWidget()
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        body = QWidget()
        outer = QHBoxLayout(body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        rail = QFrame()
        rail.setObjectName("Rail")
        rail.setFixedWidth(84)
        sl = QVBoxLayout(rail)
        sl.setContentsMargins(0, 14, 0, 10)
        sl.setSpacing(6)
        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        logo.setToolTip(f"{APP_SHORT_NAME} - dispatch compliance check")
        from pathlib import Path
        icon = Path(__file__).resolve().parent.parent / "resources" / "app.png"
        if icon.exists():
            logo.setPixmap(QPixmap(str(icon)).scaled(QSize(34, 34), Qt.AspectRatioMode.KeepAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation))
        if use_custom_bar():     # the logo is in the title bar
            self.title_bar = TitleBar(self, QPixmap(str(icon)) if icon.exists() else None)
            self.title_bar.flight_clicked.connect(lambda: self.navigate("Dispatch Flow"))
            column.addWidget(self.title_bar)
        else:
            sl.addWidget(logo)
            sl.addSpacing(6)
        column.addWidget(body, 1)
        self.nav = QListWidget()
        self.nav.setObjectName("Nav")
        self.nav.setItemDelegate(RailDelegate(self.nav))
        self.nav.setMouseTracking(True)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # the wheel still scrolls
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        index = {n: i for i, (n, _) in enumerate(NAV)}
        self._section_of = {}
        for name in RAIL_ITEMS:
            short, paths = RAIL[name]
            it = QListWidgetItem(name)
            it.setData(PAGE_ROLE, index[name])
            it.setData(SHORT_ROLE, short)
            it.setData(ICON_ROLE, paths)
            it.setToolTip(short if name != "Dashboard" else "Today's flights")
            self.nav.addItem(it)
        for name, _ in NAV:
            self._section_of[name] = RAIL_OF.get(name, "Reference")
        sl.addWidget(self.nav, 1)
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("RailButton")
        self.theme_btn.setIconSize(QSize(22, 22))
        self.theme_btn.clicked.connect(self._toggle_theme)
        self._theme_btn_text()
        sl.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(rail)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(22, 8, 16, 8)
        top.setSpacing(14)
        banner = QLabel(DISCLAIMER)
        banner.setObjectName("Banner")
        banner.setWordWrap(True)
        banner.setMinimumHeight(36)  # the disclaimer is always readable in full (two lines)
        top.addWidget(banner, 1)
        self.banner = banner
        self.integrity_issues: list[str] = []
        topw = QWidget()
        topw.setLayout(top)
        topw.setObjectName("TopBar")
        topw.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rl.addWidget(topw)
        self.top_bar = topw
        self.refresh_integrity()

        self.stack = QStackedWidget()
        self.pages = []
        for _, cls in NAV:
            page = cls(services, self)
            self.pages.append(page)
            holder = QWidget()
            hl = QVBoxLayout(holder)
            hl.setContentsMargins(24, 18, 24, 14)
            hl.setSpacing(6)
            if RAIL_OF.get(_) is None and _ != "Reference":  # a Reference page: way back to the list
                back = QPushButton("\u2039  Reference")
                back.setObjectName("BackLink")
                back.setCursor(Qt.CursorShape.PointingHandCursor)
                back.clicked.connect(lambda: self.navigate("Reference"))
                hl.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
            hl.addWidget(page)
            self.stack.addWidget(holder)
        rl.addWidget(self.stack, 1)
        outer.addWidget(right, 1)
        self.setCentralWidget(root)

        self.notices: list[str] = []  # flights board notice bar (new / updated packages ...)
        self.current = ""
        self.nav.currentRowChanged.connect(self._on_nav)
        sb = self.statusBar()
        disc = QLabel(DISCLAIMER)
        disc.setObjectName("StatusDisclaimer")
        disc.setToolTip(DISCLAIMER)
        sb.addWidget(disc, 1)
        info = QLabel(f"v{__version__} · OM-A (DRAFT rules)")
        info.setObjectName("AppSub")
        sb.addPermanentWidget(info)
        self.clock = QLabel()
        self.clock.setObjectName("Clock")
        sb.addPermanentWidget(self.clock)
        self.clock.setVisible(self.title_bar is None)   # the UTC clock is in the title bar
        self.navigate("Dashboard")

        self._tick()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)
        # installed application: update check at start and every hour (OPR-UPD-001)
        from .updates import UpdateController
        self.updates = UpdateController(self)
        if getattr(sys, "frozen", False):
            self.updates.start()

    def refresh_integrity(self) -> None:
        """Top banner: rules changed in the database file directly (no history entry) are named in red on every
        page, until each is saved again through the rule editor. Checked at start and at every page change."""
        try:
            issues = self.services.repo.rule_integrity_issues()
        except Exception as exc:  # noqa: BLE001 - an unreadable rule base is itself the warning
            issues = [f"rule base: could not be checked ({exc})"]
        self.integrity_issues = issues
        bar = getattr(self, "top_bar", None)
        if bar is not None:
            bar.setVisible(bool(issues))  # redesign 2026-12-24: the disclaimer is on the status line
        if not issues:
            self.banner.setText(DISCLAIMER)
            self.banner.setStyleSheet("")
            return
        self.banner.setTextFormat(Qt.TextFormat.PlainText)
        self.banner.setText(f"RULE BASE WARNING: {len(issues)} rule(s) changed outside the application "
                            f"({', '.join(i.split(':')[0] for i in issues[:6])}{', ...' if len(issues) > 6 else ''})"
                            " - open Operational Rules.   " + DISCLAIMER)
        self.banner.setStyleSheet(f"color:{palette.c('invalid')}; background-color:{palette.c('invalid_bg')}; "
                                  "font-weight:600; border-radius:8px; padding:5px 10px; font-size:8.5pt;")

    def _fit_to_screen(self) -> None:
        """Size the window to the available screen area (works with any Windows display scaling)."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1500, 920)
            return
        avail = screen.availableGeometry()
        w, h = min(1500, int(avail.width() * 0.95)), min(920, int(avail.height() * 0.92))
        self.resize(w, h)
        self.move(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2)
        self._start_maximized = avail.width() < 1450 or avail.height() < 850

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        if getattr(self, "_start_maximized", False):
            self._start_maximized = False
            self.showMaximized()

    def _tick(self) -> None:
        self.clock.setText(datetime.now(timezone.utc).strftime("%d %b %Y  %H:%M:%S UTC"))
        if self.title_bar is not None:
            self.title_bar.tick()

    def _row_of(self, name: str) -> int:
        """Rail row of a page: the entry it belongs to (Dispatch Flow -> Flights, a database -> Reference)."""
        target = RAIL_OF.get(name, "Reference") if name in dict(NAV) else name
        for r in range(self.nav.count()):
            it = self.nav.item(r)
            if it.data(PAGE_ROLE) is not None and it.text() == target:
                return r
        return -1

    def current_page_name(self) -> str:
        return self.current

    def _on_nav(self, row: int) -> None:
        it = self.nav.item(row) if row >= 0 else None
        if it is None or it.data(PAGE_ROLE) is None:
            return
        self._show(it.text())

    def _show(self, name: str) -> None:
        idx = next((i for i, (n, _) in enumerate(NAV) if n == name), None)
        if idx is None:
            return
        self.current = name
        self.stack.setCurrentIndex(idx)
        r = self._row_of(name)
        if r != self.nav.currentRow():
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(r)
            self.nav.blockSignals(False)
        self.refresh_integrity()
        if self.title_bar is not None:
            self.title_bar.set_section(self._section_label(name))
        page = self.pages[idx]
        if hasattr(page, "refresh"):
            page.refresh()

    @staticmethod
    def _section_label(name: str) -> str:
        """'Flights' / 'Map' / 'Weather' / 'Settings' / 'Reference  ›  Airport Database'."""
        rail = RAIL_OF.get(name)
        if rail is not None:
            return RAIL[rail][0]
        return "Reference" if name == "Reference" else f"Reference  \u203a  {name}"

    def set_title_flight(self, text: str, status) -> None:
        """Dispatch Flow: the open flight and its result in the title bar ('' = none)."""
        if self.title_bar is not None:
            self.title_bar.set_flight(text, status)

    def nativeEvent(self, event_type, message):  # noqa: N802 - Qt API
        if getattr(self, "title_bar", None) is not None:
            from .title_bar import native_event
            try:
                out = native_event(self, self.title_bar, event_type, message)
            except Exception:  # noqa: BLE001 - never let a window message break the program
                out = None
            if out is not None:
                return out
        return super().nativeEvent(event_type, message)

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().changeEvent(event)
        if getattr(self, "title_bar", None) is not None:
            self.title_bar.buttons["max"].update()

    def navigate(self, name: str) -> None:
        """Show a page by name (also pages that have no rail entry of their own); refreshes it."""
        self._show(name)

    def notify(self, html: str) -> None:
        """One notice place (redesign 2026-12-24): shown on the flights board until dismissed."""
        self.notices.append(html)
        self.notices[:] = self.notices[-6:]
        board = self.page("Dashboard")
        if board is not None and hasattr(board, "notices_changed"):
            board.notices_changed()

    def _theme_btn_text(self) -> None:
        night = palette.mode() == "night"
        self.theme_btn.setIcon(QIcon(svg_icon(SUN if night else MOON, palette.c("side_text"))))
        self.theme_btn.setToolTip("Switch to Day mode (light)" if night else "Switch to Night mode (dark)")

    def _toggle_theme(self) -> None:
        self.apply_theme("day" if palette.mode() == "night" else "night")

    def page(self, name: str):
        for i, (n, _) in enumerate(NAV):
            if n == name:
                return self.pages[i]
        return None

    def apply_theme(self, mode: str) -> None:
        """Switch Day / Night: restyle everything and redraw the pages that paint their own colours."""
        from PySide6.QtWidgets import QApplication
        from .theme import apply_theme
        apply_theme(QApplication.instance(), mode)
        self._theme_btn_text()
        if self.title_bar is not None:
            self.title_bar.restyle()
        self.nav.viewport().update()
        self.refresh_integrity()
        for page in self.pages:
            if hasattr(page, "on_theme"):
                page.on_theme()

    def status(self, msg: str) -> None:
        self.statusBar().showMessage(msg, 8000)
