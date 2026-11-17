"""Qt stylesheet built from the current palette (Day / Night, see ``palette.py``) and the theme switch."""

from __future__ import annotations

from .. import palette
from ..palette import c

FONT = "Segoe UI"
HEAD = "Bahnschrift SemiBold"  # DIN-style Windows font for titles
MONO = "Consolas"
SETTINGS_ORG, SETTINGS_APP, SETTINGS_KEY = "DispatchAssistant", "DispatchAssistant", "ui/theme"


def build_stylesheet() -> str:
    p = {k: c(k) for k in palette.PALETTES[palette.mode()]}
    r = 3 if palette.mode() == "day" else 2
    return f"""
* {{ font-family: '{FONT}'; font-size: 9pt; }}
QMainWindow, QWidget {{ background-color: {p['bg']}; color: {p['text']}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QFrame#Sidebar {{ background-color: {p['side']}; border-right: 1px solid {p['border']}; }}
QListWidget#Nav {{ background: transparent; border: none; outline: none; }}
QListWidget#Nav::item {{ padding: 7px 16px; margin: 0; color: {p['side_text']}; border-left: 2px solid transparent; }}
QListWidget#Nav::item:selected {{ background-color: {p['side_sel']}; color: {p['text']}; border-left: 2px solid {p['accent']};
    font-weight: 600; }}
QListWidget#Nav::item:hover {{ color: {p['text']}; }}
QLabel#AppTitle {{ font-family: '{HEAD}'; font-size: 12pt; color: {p['text']}; padding: 18px 16px 0 16px; }}
QLabel#AppSub {{ color: {p['muted']}; padding: 2px 16px 16px 16px; font-size: 8pt; }}
QLabel#PageTitle {{ font-family: '{HEAD}'; font-size: 15pt; color: {p['text']}; padding: 4px 0 2px 0; }}
QLabel#Muted {{ color: {p['muted']}; }}
QWidget#TopBar {{ background-color: {p['banner_bg']}; border-bottom: 1px solid {p['border']}; }}
QLabel#Banner {{ color: {p['banner_fg']}; padding: 6px 16px; font-size: 8pt; }}
QLabel#Clock {{ color: {p['text']}; font-family: '{MONO}'; font-size: 9pt; padding: 0 16px; }}
QFrame#Card {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px; }}
QLabel#CardValue {{ font-family: '{HEAD}'; font-size: 22pt; }}
QLabel#CardLabel {{ color: {p['muted']}; font-size: 8pt; }}
QGroupBox {{ border: 1px solid {p['border']}; border-radius: {r}px; margin-top: 18px; padding: 10px 8px 8px 8px;
             background-color: {p['panel']}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 0px; padding: 0 0 4px 1px; color: {p['muted']};
             font-family: '{HEAD}'; font-size: 9pt; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDateEdit, QDateTimeEdit, QTimeEdit, QDoubleSpinBox {{
    background-color: {p['input']}; border: 1px solid {p['border']}; border-radius: {r}px; padding: 4px 6px;
    color: {p['text']}; selection-background-color: {p['accent']}; selection-color: {p['accent_text']}; }}
QPlainTextEdit, QTextEdit {{ font-family: '{MONO}'; font-size: 9pt; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QSpinBox:focus {{
    border: 1px solid {p['accent']}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {p['muted']}; }}
QComboBox QAbstractItemView {{ background-color: {p['panel']}; border: 1px solid {p['border']};
    selection-background-color: {p['sel']}; selection-color: {p['sel_text']}; }}
QPushButton {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px; padding: 5px 14px;
    color: {p['text']}; }}
QPushButton:hover {{ border: 1px solid {p['muted']}; }}
QPushButton:pressed {{ background-color: {p['panel2']}; }}
QPushButton:disabled {{ color: {p['muted']}; }}
QPushButton#Primary {{ background-color: {p['accent']}; border: 1px solid {p['accent']}; color: {p['accent_text']};
    font-weight: 600; padding: 7px 14px; }}
QPushButton#Danger {{ color: {p['invalid']}; border: 1px solid {p['invalid']}; }}
QTableWidget, QTreeWidget, QListWidget {{ background-color: {p['panel']}; border: 1px solid {p['border']};
    gridline-color: {p['border']}; alternate-background-color: {p['panel2']}; }}
QHeaderView::section {{ background-color: {p['panel2']}; color: {p['muted']}; border: none;
    border-bottom: 1px solid {p['border']}; padding: 5px 6px; font-size: 8pt; font-weight: 600; }}
QTableWidget::item {{ padding: 2px 4px; }}
QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{
    background-color: {p['sel']}; color: {p['sel_text']}; }}
QTabWidget::pane {{ border: 1px solid {p['border']}; background-color: {p['panel']}; }}
QTabBar::tab {{ background-color: {p['bg']}; color: {p['muted']}; padding: 6px 14px; border: none;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; }}
QTextBrowser {{ background-color: {p['panel']}; border: 1px solid {p['border']}; font-family: '{FONT}';
    font-size: 9pt; padding: 6px; }}
QScrollArea {{ border: none; background: transparent; }}
QSplitter::handle {{ background-color: {p['bg']}; width: 8px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: {p['border']}; min-height: 24px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; }}
QScrollBar::handle:horizontal {{ background: {p['border']}; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid {p['border']}; background: {p['input']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border: 1px solid {p['accent']}; }}
QRadioButton {{ spacing: 6px; padding-right: 14px; }}
QRadioButton::indicator {{ width: 12px; height: 12px; border: 1px solid {p['muted']}; border-radius: 7px;
    background: {p['input']}; }}
QRadioButton::indicator:checked {{ border: 4px solid {p['accent']}; width: 6px; height: 6px; }}
QStatusBar {{ background-color: {p['side']}; color: {p['muted']}; border-top: 1px solid {p['border']}; }}
QFrame#BoardHead {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px; }}
QLabel#BoardRoute {{ font-family: '{HEAD}'; font-size: 17pt; }}
QLabel#KvLabel {{ color: {p['muted']}; font-size: 7.5pt; font-weight: 600; }}
QLabel#KvValue {{ font-family: '{MONO}'; font-size: 10.5pt; }}
QLabel#Verdict {{ font-family: '{HEAD}'; font-size: 14pt; }}
QLabel#StopRole {{ color: {p['muted']}; font-size: 7.5pt; font-weight: 700; }}
QLabel#StopIcao {{ font-family: '{HEAD}'; font-size: 17pt; }}
QLabel#StopWin {{ color: {p['muted']}; font-family: '{MONO}'; font-size: 8.5pt; }}
QLabel#StopValue {{ font-family: '{MONO}'; }}
QFrame#DetailPane {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px; }}
QLabel#DetailTitle {{ font-family: '{HEAD}'; font-size: 12pt; }}
QTextBrowser#DetailCalc {{ border: none; border-left: 1px solid {p['border']}; border-radius: 0; }}
QFrame#Drawer {{ background-color: {p['panel']}; border-left: 1px solid {p['border']}; }}
QLabel#DrawerTitle {{ font-family: '{HEAD}'; font-size: 13pt; }}
QToolTip {{ background-color: {p['panel']}; color: {p['text']}; border: 1px solid {p['border']}; padding: 4px; }}
"""


def status_color(status: str) -> str:
    return palette.status_color(status)


def saved_mode() -> str:
    """Theme chosen in Settings (per Windows user), default Night."""
    from PySide6.QtCore import QSettings
    m = QSettings(SETTINGS_ORG, SETTINGS_APP).value(SETTINGS_KEY, palette.DEFAULT_MODE)
    return m if m in palette.PALETTES else palette.DEFAULT_MODE


def apply_theme(app, mode: str, save: bool = True) -> None:
    """Switch the whole application to ``mode`` ('day' / 'night')."""
    palette.set_mode(mode)
    app.setStyleSheet(build_stylesheet())
    if save:
        from PySide6.QtCore import QSettings
        QSettings(SETTINGS_ORG, SETTINGS_APP).setValue(SETTINGS_KEY, palette.mode())


# backwards compatibility (stylesheet of the default theme)
STYLESHEET = build_stylesheet()
