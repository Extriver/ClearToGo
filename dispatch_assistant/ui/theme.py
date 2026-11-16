"""Dark operations-centre theme."""

from __future__ import annotations

from ..reports.html_report import STATUS_COLORS

BG = "#0f141a"
PANEL = "#161d26"
PANEL_2 = "#1c2530"
BORDER = "#243040"
TEXT = "#d8dee6"
MUTED = "#8b98a9"
ACCENT = "#3aa0ff"
WARN_BG = "#3a2a00"
WARN_FG = "#ffd479"

STYLESHEET = f"""
* {{ font-family: 'Segoe UI', Arial; font-size: 10pt; }}
QMainWindow, QWidget {{ background-color: {BG}; color: {TEXT}; }}
QLabel, QCheckBox {{ background: transparent; }}
QFrame#Sidebar {{ background-color: {PANEL}; border-right: 1px solid {BORDER}; }}
QListWidget#Nav {{ background: transparent; border: none; outline: none; }}
QListWidget#Nav::item {{ padding: 9px 14px; margin: 1px 6px; border-radius: 4px; color: {MUTED}; }}
QListWidget#Nav::item:selected {{ background-color: {PANEL_2}; color: {TEXT}; border-left: 3px solid {ACCENT}; }}
QListWidget#Nav::item:hover {{ background-color: {PANEL_2}; }}
QLabel#AppTitle {{ font-size: 12pt; font-weight: 600; color: {TEXT}; padding: 14px 14px 2px 14px; }}
QLabel#AppSub {{ color: {MUTED}; padding: 0 14px 12px 14px; font-size: 8pt; }}
QLabel#PageTitle {{ font-size: 15pt; font-weight: 600; padding: 2px 0 6px 0; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Banner {{ background-color: {WARN_BG}; color: {WARN_FG}; padding: 5px 10px; font-weight: 600; }}
QLabel#Clock {{ color: {ACCENT}; font-family: Consolas, monospace; font-size: 11pt; padding: 0 10px; }}
QFrame#Card {{ background-color: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; }}
QLabel#CardValue {{ font-size: 22pt; font-weight: 600; }}
QLabel#CardLabel {{ color: {MUTED}; font-size: 9pt; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 6px; margin-top: 14px; padding: 8px 6px 6px 6px;
             background-color: {PANEL}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {ACCENT}; font-weight: 600; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDateEdit, QDateTimeEdit, QTimeEdit, QDoubleSpinBox {{
    background-color: {BG}; border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 6px; color: {TEXT};
    selection-background-color: {ACCENT}; }}
QPlainTextEdit, QTextEdit {{ font-family: Consolas, 'Courier New', monospace; font-size: 9pt; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus {{ border: 1px solid {ACCENT}; }}
QComboBox QAbstractItemView {{ background-color: {PANEL}; border: 1px solid {BORDER}; selection-background-color: {ACCENT}; }}
QPushButton {{ background-color: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 4px; padding: 6px 14px; }}
QPushButton:hover {{ border: 1px solid {ACCENT}; }}
QPushButton:pressed {{ background-color: {BORDER}; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton#Primary {{ background-color: #1f5fa8; border: 1px solid {ACCENT}; font-weight: 600; }}
QPushButton#Primary:hover {{ background-color: #2670c2; }}
QPushButton#Danger {{ border: 1px solid #a83232; }}
QTableWidget, QTreeWidget, QListWidget {{ background-color: {PANEL}; border: 1px solid {BORDER};
    gridline-color: {BORDER}; alternate-background-color: {PANEL_2}; }}
QHeaderView::section {{ background-color: {PANEL_2}; color: {MUTED}; border: none; border-right: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER}; padding: 5px; font-weight: 600; }}
QTableWidget::item:selected, QTreeWidget::item:selected {{ background-color: #1f3b5c; color: {TEXT}; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; background-color: {PANEL}; }}
QTabBar::tab {{ background-color: {PANEL_2}; color: {MUTED}; padding: 6px 14px; border: 1px solid {BORDER};
    border-bottom: none; }}
QTabBar::tab:selected {{ color: {TEXT}; background-color: {PANEL}; border-top: 2px solid {ACCENT}; }}
QTextBrowser {{ background-color: {BG}; border: 1px solid {BORDER}; font-family: 'Segoe UI'; font-size: 10pt; }}
QSplitter::handle {{ background-color: {BORDER}; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 24px; }}
QScrollBar:horizontal {{ background: {BG}; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 4px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {BORDER}; background: {BG}; border-radius: 3px; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; }}
QStatusBar {{ background-color: {PANEL}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QToolTip {{ background-color: {PANEL_2}; color: {TEXT}; border: 1px solid {BORDER}; }}
"""


def status_color(status: str) -> str:
    return STATUS_COLORS.get(status, "#6b7787")
