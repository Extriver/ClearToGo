"""ClearToGo Setup Builder: build a new airline's ClearToGo OM-A rules file (operator 2026-12-11).

Moved out of the License Manager, which only handles license keys. Everything stays on this computer: the airline
projects (their OM-A values) are in %USERPROFILE%\\ClearToGo-Setup-Builder\\projects."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QVBoxLayout, QWidget

from .rules_page import RulesPage

TITLE = "ClearToGo Setup Builder"
NAVY, ACCENT, BG, BORDER, MUTED, TEXT = "#0b2545", "#1363df", "#f4f6f9", "#dfe5ee", "#5b6b7f", "#16243a"

STYLE = f"""
QWidget {{ font-family: 'Segoe UI'; font-size: 10pt; color: {TEXT}; }}
QMainWindow, #Page {{ background: {BG}; }}
QMessageBox, QInputDialog {{ background: white; }}
#TopBar {{ background: {NAVY}; }}
#AppTitle {{ color: white; font-size: 13pt; font-weight: 600; }}
#AppSub {{ color: #c9d6ea; }}
#SideTitle {{ color: {MUTED}; font-size: 8.5pt; font-weight: 600; letter-spacing: 1px; }}
QListWidget#Airlines {{ border: none; background: white; outline: 0; }}
#Card, #Panel {{ background: white; border: 1px solid {BORDER}; border-radius: 8px; }}
#H1 {{ font-size: 17pt; font-weight: 600; }}
#H2 {{ font-size: 12pt; font-weight: 600; }}
#Muted {{ color: {MUTED}; }}
QLineEdit, QComboBox, QPlainTextEdit {{ background: white; border: 1px solid {BORDER}; border-radius: 6px;
                                       padding: 6px 8px; }}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}
QPushButton {{ background: white; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ background: #eef3fb; }}
QPushButton:disabled {{ color: #a6b0bf; }}
QPushButton#Primary {{ background: {ACCENT}; color: white; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #0d4fb8; }}
QTableWidget {{ background: white; border: 1px solid {BORDER}; border-radius: 8px;
               selection-background-color: #e8f0fd; selection-color: {TEXT}; }}
QHeaderView::section {{ background: white; color: {MUTED}; font-size: 8.5pt; font-weight: 600; border: none;
                       border-bottom: 1px solid {BORDER}; padding: 8px 10px; }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid {BORDER}; selection-background-color: #e8f0fd;
                              selection-color: {TEXT}; outline: 0; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: #cdd5e0; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""


ICON_FILE = Path(__file__).resolve().parent / "setup_builder.ico"  # packaging/setup_builder_icon.py draws it


def icon() -> QIcon:
    """The Setup Builder icon (data sheet + gear on ClearToGo's navy tile); drawn if the file is missing."""
    if ICON_FILE.is_file():
        return QIcon(str(ICON_FILE))
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(NAVY))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)
    f = QFont("Segoe UI Symbol", 30)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#6ea8ff"))
    p.drawText(QRectF(0, 0, 64, 64), Qt.AlignmentFlag.AlignCenter, "✓")
    p.end()
    return QIcon(pm)


def light_palette(app: QApplication) -> None:
    """Designed light: with Windows in dark mode, Fusion would paint unstyled parts dark."""
    pal = QPalette()
    for role, color in ((QPalette.ColorRole.Window, BG), (QPalette.ColorRole.Base, "#ffffff"),
                        (QPalette.ColorRole.AlternateBase, "#fafbfd"), (QPalette.ColorRole.Text, TEXT),
                        (QPalette.ColorRole.WindowText, TEXT), (QPalette.ColorRole.Button, "#ffffff"),
                        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, "#e8f0fd"),
                        (QPalette.ColorRole.HighlightedText, TEXT), (QPalette.ColorRole.ToolTipBase, "#ffffff"),
                        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, "#8a96a8")):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    if hasattr(app, "styleHints") and hasattr(app.styleHints(), "setColorScheme"):
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)


class MainWindow(QMainWindow):
    def __init__(self, folder=None):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.resize(1500, 900)
        self.setMinimumSize(1150, 650)
        self.setStyleSheet(STYLE)
        root = QWidget()
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(54)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(22, 0, 22, 0)
        logo = QLabel()
        logo.setPixmap(icon().pixmap(28, 28))
        bl.addWidget(logo)
        bl.addSpacing(8)
        t = QLabel(TITLE)
        t.setObjectName("AppTitle")
        bl.addWidget(t)
        bl.addSpacing(16)
        s = QLabel("Set up a new airline in ClearToGo")
        s.setObjectName("AppSub")
        bl.addWidget(s)
        bl.addStretch(1)
        rl.addWidget(bar)
        self.rules = RulesPage(folder=folder)
        rl.addWidget(self.rules, 1)
        self.setCentralWidget(root)

    def closeEvent(self, ev) -> None:  # noqa: N802 - the last typed values are saved
        self.rules.save()
        super().closeEvent(ev)


APP_ID = "Extriver.ClearToGoSetupBuilder"  # own taskbar button and icon (not ClearToGo's)


def prepare(app: QApplication) -> None:
    app.setApplicationName(TITLE)
    app.setStyle("Fusion")
    app.setWindowIcon(icon())
    light_palette(app)


def main() -> int:
    """Run from the source folder. The installed program starts it with 'ClearToGo.exe --setup-builder'
    (cleartogo/ui/app.py run_setup_builder: license key required, as ClearToGo)."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    app = QApplication.instance() or QApplication(sys.argv)
    prepare(app)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
