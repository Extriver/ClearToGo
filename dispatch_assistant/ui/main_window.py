"""Main window: sidebar navigation + stacked pages."""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, APP_SHORT_NAME, DISCLAIMER, __version__, palette
from .pages.airport_db import AirportDatabasePage
from .pages.approach_db import ApproachMinimaPage
from .pages.dashboard import DashboardPage
from .pages.dispatch_flow import DispatchFlowPage
from .pages.edto import EdtoPage
from .pages.edto_map import EdtoMapPage
from .pages.flight_assessment import FlightAssessmentPage
from .pages.history import HistoryPage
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
    ("Settings", SettingsPage),
]


class MainWindow(QMainWindow):
    def __init__(self, services: Services):
        super().__init__()
        self.services = services
        install_wheel_guard()  # the mouse wheel never changes a field; it scrolls the page
        self.setWindowTitle(f"{APP_NAME} v{__version__}")
        self._fit_to_screen()

        root = QWidget()
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(0, 0, 0, 8)
        t = QLabel(APP_SHORT_NAME)
        t.setObjectName("AppTitle")
        sub = QLabel(f"Operations & Compliance · v{__version__}\nPhase 2 · OM-A Rev 41 (DRAFT rules)")
        sub.setObjectName("AppSub")
        sl.addWidget(t)
        sl.addWidget(sub)
        self.nav = QListWidget()
        self.nav.setObjectName("Nav")
        for name, _ in NAV:
            self.nav.addItem(name)
        sl.addWidget(self.nav, 1)
        foot = QLabel("Decision support only.\nNot a dispatch release system.")
        foot.setObjectName("AppSub")
        sl.addWidget(foot)
        outer.addWidget(sidebar)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        top = QHBoxLayout()
        banner = QLabel(DISCLAIMER)
        banner.setObjectName("Banner")
        banner.setWordWrap(True)
        top.addWidget(banner, 1)
        self.banner = banner
        self.integrity_issues: list[str] = []
        self.refresh_integrity()
        self.clock = QLabel()
        self.clock.setObjectName("Clock")
        top.addWidget(self.clock)
        topw = QWidget()
        topw.setLayout(top)
        topw.setObjectName("TopBar")
        topw.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rl.addWidget(topw)

        self.stack = QStackedWidget()
        self.pages = []
        for _, cls in NAV:
            page = cls(services, self)
            self.pages.append(page)
            holder = QWidget()
            hl = QVBoxLayout(holder)
            hl.setContentsMargins(18, 12, 18, 12)
            hl.addWidget(page)
            self.stack.addWidget(holder)
        rl.addWidget(self.stack, 1)
        outer.addWidget(right, 1)
        self.setCentralWidget(root)

        self.nav.currentRowChanged.connect(self._on_nav)
        self.nav.setCurrentRow(0)
        self.statusBar().showMessage(f"Database: {services.db_path}")

        self._tick()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

    def refresh_integrity(self) -> None:
        """Top banner: rules changed in the database file directly (no history entry) are named in red on every
        page, until each is saved again through the rule editor. Checked at start and at every page change."""
        try:
            issues = self.services.repo.rule_integrity_issues()
        except Exception as exc:  # noqa: BLE001 - an unreadable rule base is itself the warning
            issues = [f"rule base: could not be checked ({exc})"]
        self.integrity_issues = issues
        if not issues:
            self.banner.setText(DISCLAIMER)
            self.banner.setStyleSheet("")
            return
        self.banner.setTextFormat(Qt.TextFormat.PlainText)
        self.banner.setText(f"RULE BASE WARNING: {len(issues)} rule(s) changed outside the application "
                            f"({', '.join(i.split(':')[0] for i in issues[:6])}{', ...' if len(issues) > 6 else ''})"
                            " - open Operational Rules.   " + DISCLAIMER)
        self.banner.setStyleSheet(f"color:{palette.c('invalid')}; font-weight:600;")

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

    def _on_nav(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        self.refresh_integrity()
        page = self.pages[row]
        if hasattr(page, "refresh"):
            page.refresh()

    def navigate(self, name: str) -> None:
        for i, (n, _) in enumerate(NAV):
            if n == name:
                if self.nav.currentRow() == i:  # already on that page: refresh it (e.g. Dashboard flight list)
                    page = self.pages[i]
                    if hasattr(page, "refresh"):
                        page.refresh()
                else:
                    self.nav.setCurrentRow(i)
                return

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
        for page in self.pages:
            if hasattr(page, "on_theme"):
                page.on_theme()

    def status(self, msg: str) -> None:
        self.statusBar().showMessage(msg, 8000)
