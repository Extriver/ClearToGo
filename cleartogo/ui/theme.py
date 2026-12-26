"""Qt stylesheet built from the current palette (Day / Night, see ``palette.py``) and the theme switch."""

from __future__ import annotations

from pathlib import Path

from .. import palette
from ..palette import c

FONT = "Segoe UI"
HEAD = "Segoe UI"  # titles: same family, weight 600 (UI refresh 2026-12-04, replaces the condensed DIN font)
MONO = "Consolas"
# white tick in a ticked box (operator 2026-12-24: a 'V', not just a filled square); Qt wants forward slashes
CHECK = (Path(__file__).resolve().parent.parent / "resources" / "check.svg").as_posix()
SETTINGS_ORG, SETTINGS_APP, SETTINGS_KEY = "ClearToGo", "ClearToGo", "ui/theme"


_CHEVRONS = {
    "down": "M6 9l6 6 6-6", "left": "M15 6l-6 6 6 6", "right": "M9 6l6 6-6 6",
}


def chevron(direction: str, colour: str) -> str:
    """Path of a small chevron SVG in ``colour`` (drop-down arrows, calendar month buttons - operator 2026-12-26:
    clean, professional pickers). Written once to the temp folder; Qt wants forward slashes."""
    import tempfile
    folder = Path(tempfile.gettempdir()) / "cleartogo-icons"
    name = f"chevron-{direction}-{colour.lstrip('#').lower()}.svg"
    path = folder / name
    if not path.exists():
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_text("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='24' height='24'>"
                            f"<path d='{_CHEVRONS[direction]}' fill='none' stroke='{colour}' stroke-width='2.2' "
                            "stroke-linecap='round' stroke-linejoin='round'/></svg>", encoding="utf-8")
        except OSError:
            return ""
    return path.as_posix()


def build_stylesheet() -> str:
    p = {k: c(k) for k in palette.PALETTES[palette.mode()]}
    r = 8
    down = chevron("down", p["muted"])
    left, right = chevron("left", p["text"]), chevron("right", p["text"])
    return f"""
* {{ font-family: '{FONT}'; font-size: 9pt; }}
QMainWindow, QWidget {{ background-color: {p['bg']}; color: {p['text']}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}

/* ---- shell: icon rail (redesign "Clean Light" 2026-12-04) ---- */
QFrame#Rail {{ background-color: {p['side']}; border-right: 1px solid {p['side_border']}; }}
QFrame#Rail QWidget {{ background-color: {p['side']}; }}
QListWidget#Nav {{ background: transparent; border: none; outline: none; padding: 0; }}
QListWidget#Nav::item, QListWidget#Nav::item:hover, QListWidget#Nav::item:selected {{ background: transparent;
    border: none; color: transparent; }}
QPushButton#RailButton {{ background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 6px; }}
QPushButton#RailButton:hover {{ background-color: {p['hover']}; border: 1px solid {p['border']}; }}
QLabel#AppSub {{ color: {p['muted']}; font-size: 8pt; padding: 0; }}

/* ---- shell: top bar ---- */
QWidget#TopBar {{ background-color: {p['panel']}; border-bottom: 1px solid {p['border']}; }}
QLabel#TopTitle {{ font-family: '{HEAD}'; font-weight: 600; font-size: 12pt; color: {p['text']}; }}
QLabel#Banner {{ color: {p['muted']}; background: transparent; padding: 2px 4px; font-size: 8pt; }}
QLabel#Clock {{ color: {p['text']}; font-family: '{MONO}'; font-size: 10pt; padding: 5px 12px;
    background-color: {p['panel2']}; border: 1px solid {p['border']}; border-radius: 8px; }}

/* ---- page content ---- */
QLabel#PageTitle {{ font-family: '{HEAD}'; font-weight: 600; font-size: 16pt; color: {p['text']}; padding: 2px 0 0 0; }}
QLabel#Muted {{ color: {p['muted']}; }}
QFrame#AddRow {{ background-color: {p['accent_soft']}; border: 1px solid {p['accent']}; border-radius: {r}px; }}
QFrame#AddRow QLabel#AddRowTitle {{ color: {p['accent']}; font-weight: 600; }}
QFrame#Card {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r + 2}px; }}
QLabel#CardValue {{ font-family: '{HEAD}'; font-weight: 600; font-size: 22pt; }}
QLabel#CardLabel {{ color: {p['muted']}; font-size: 8.5pt; }}
QGroupBox {{ border: 1px solid {p['border']}; border-radius: {r + 2}px; margin-top: 22px; padding: 10px 8px 8px 8px;
             background-color: {p['panel']}; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 2px; top: 2px; padding: 0 0 4px 0;
             color: {p['text']}; background: transparent; font-family: '{HEAD}'; font-weight: 600; font-size: 9pt; }}

/* ---- inputs ---- */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDateEdit, QDateTimeEdit, QTimeEdit, QDoubleSpinBox {{
    background-color: {p['input']}; border: 1px solid {p['border']}; border-radius: {r}px; padding: 4px 6px;
    color: {p['text']}; selection-background-color: {p['accent']}; selection-color: {p['accent_text']}; min-height: 16px; }}
QPlainTextEdit, QTextEdit {{ font-family: '{MONO}'; font-size: 9pt; }}
QLineEdit:hover, QComboBox:hover, QDateTimeEdit:hover, QSpinBox:hover {{ border: 1px solid {p['muted']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QSpinBox:focus, QTextEdit:focus {{
    border: 1px solid {p['accent']}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {p['muted']}; background-color: {p['panel2']}; }}
/* drop-down lists and date pickers (operator 2026-12-26: clean, professional) */
QComboBox {{ combobox-popup: 0; padding-right: 26px; }}
QComboBox::drop-down, QDateTimeEdit::drop-down, QDateEdit::drop-down {{ subcontrol-origin: padding;
    subcontrol-position: center right; width: 26px; border: none; background: transparent; }}
QComboBox::down-arrow, QDateTimeEdit::down-arrow, QDateEdit::down-arrow {{ image: url({down}); width: 12px;
    height: 12px; }}
QComboBox::down-arrow:on {{ top: 1px; }}
QComboBox QAbstractItemView {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px;
    padding: 4px; outline: none; color: {p['text']}; }}
QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 2px 10px; border-radius: 6px; border: none; }}
QComboBox QAbstractItemView::item:hover {{ background-color: {p['hover']}; color: {p['text']}; }}
QComboBox QAbstractItemView::item:selected {{ background-color: {p['accent_soft']}; color: {p['accent']}; }}
QComboBoxPrivateContainer {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px; }}
QCalendarWidget {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px; }}
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background-color: {p['panel']};
    border-bottom: 1px solid {p['border']}; padding: 6px 6px; }}
QCalendarWidget QToolButton {{ background: transparent; color: {p['text']}; border: none; border-radius: 6px;
    padding: 4px 10px; font-family: '{HEAD}'; font-size: 10pt; font-weight: 600; }}
QCalendarWidget QToolButton:hover {{ background-color: {p['hover']}; }}
QCalendarWidget QToolButton::menu-indicator {{ image: none; width: 0; }}
QCalendarWidget QToolButton#qt_calendar_prevmonth {{ qproperty-icon: url({left}); padding: 4px; }}
QCalendarWidget QToolButton#qt_calendar_nextmonth {{ qproperty-icon: url({right}); padding: 4px; }}
QCalendarWidget QMenu {{ background-color: {p['panel']}; border: 1px solid {p['border']}; }}
QCalendarWidget QSpinBox {{ background: transparent; border: none; font-family: '{HEAD}'; font-size: 10pt;
    font-weight: 600; color: {p['text']}; selection-background-color: {p['accent']}; padding: 0 2px; }}
QCalendarWidget QSpinBox::up-button, QCalendarWidget QSpinBox::down-button {{ width: 0; border: none; }}
QCalendarWidget QAbstractItemView {{ background-color: {p['panel']}; color: {p['text']}; outline: none; border: none;
    selection-background-color: {p['accent']}; selection-color: {p['accent_text']}; font-size: 9pt; }}
QCalendarWidget QAbstractItemView::item:hover {{ background-color: {p['hover']}; color: {p['text']};
    border: 1px solid {p['border']}; border-radius: 6px; }}
QCalendarWidget QAbstractItemView::item:selected {{ background-color: {p['accent']}; color: {p['accent_text']};
    border-radius: 6px; }}

/* ---- buttons ---- */
QPushButton {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px; padding: 6px 14px;
    color: {p['text']}; font-weight: 500; }}
QPushButton:hover {{ background-color: {p['hover']}; border: 1px solid {p['muted']}; }}
QPushButton:pressed {{ background-color: {p['panel2']}; }}
QPushButton:focus {{ border: 1px solid {p['accent']}; }}
QPushButton:disabled {{ color: {p['muted']}; background-color: {p['panel2']}; border: 1px solid {p['border']}; }}
QPushButton#Primary {{ background-color: {p['primary']}; border: 1px solid {p['primary']}; color: {p['primary_text']};
    font-weight: 600; padding: 7px 16px; border-radius: 6px; }}
QPushButton#Primary:hover {{ background-color: {p['primary_hover']}; border: 1px solid {p['primary_hover']}; }}
QPushButton#Primary:pressed {{ background-color: {p['primary']}; }}
QPushButton#Import {{ background-color: {p['import_bg']}; border: 1px solid {p['import']}; color: {p['import']};
    font-weight: 600; padding: 7px 10px; }}
QPushButton#Import:hover {{ background-color: {p['import_hover']}; }}
QFrame#SegBar {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: 8px; }}
QFrame#SegDivider {{ background-color: {p['border']}; border: none; }}
QPushButton#SegButton {{ background: transparent; border: none; border-radius: 0; padding: 7px 14px; color: {p['text']}; }}
QPushButton#SegButton:hover {{ background-color: {p['hover']}; }}
QPushButton#SegButton:pressed {{ background-color: {p['panel2']}; }}
QPushButton#SegButton:disabled {{ background: transparent; border: none; color: {p['muted']}; }}
QPushButton#SegButton::menu-indicator {{ image: none; width: 0; }}
QPushButton#Danger {{ color: {p['invalid']}; border: 1px solid {p['invalid']}; background-color: transparent; }}
QPushButton#Danger:hover {{ background-color: {p['invalid_bg']}; }}

/* ---- tables / lists ---- */
QTableWidget, QTableView, QTreeWidget, QListWidget {{ background-color: {p['panel']}; border: 1px solid {p['border']};
    border-radius: {r}px; gridline-color: {p['border']}; alternate-background-color: {p['panel2']}; outline: none; }}
QGroupBox QTableWidget, QGroupBox QTableView, QGroupBox QTreeWidget {{ border: none; border-radius: 0; }}
QHeaderView {{ background-color: {p['panel2']}; border: none; }}
QHeaderView::section {{ background-color: {p['panel2']}; color: {p['muted']}; border: none;
    border-bottom: 1px solid {p['border']}; padding: 7px 8px; font-size: 8.5pt; font-weight: 600; }}
QTableCornerButton::section {{ background-color: {p['panel2']}; border: none; }}
QTableWidget::item, QTableView::item {{ padding: 3px 4px; }}
QTableWidget::item:hover, QListWidget::item:hover {{ background-color: {p['hover']}; }}
QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected {{
    background-color: {p['sel']}; color: {p['sel_text']}; }}

/* ---- tabs ---- */
QTabWidget::pane {{ border: 1px solid {p['border']}; background-color: {p['panel']}; border-radius: {r}px; top: -1px; }}
QTabBar::tab {{ background-color: {p['panel2']}; color: {p['muted']}; padding: 6px 16px; margin-right: 3px;
    margin-top: 4px; border: 1px solid {p['border']}; border-bottom: none; border-top-left-radius: 8px;
    border-top-right-radius: 8px; font-size: 9pt; font-weight: 600; }}
QTabBar::tab:hover {{ color: {p['text']}; background-color: {p['hover']}; }}
QTabBar::tab:selected {{ color: {p['accent']}; background-color: {p['panel']}; border: 1px solid {p['border']};
    border-top: 3px solid {p['accent']}; border-bottom: 1px solid {p['panel']}; margin-top: 0; }}

QTextBrowser {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r}px;
    font-family: '{FONT}'; font-size: 9pt; padding: 8px; }}
QScrollArea {{ border: none; background: transparent; }}
QSplitter::handle {{ background-color: {p['bg']}; width: 10px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['border']}; min-height: 28px; border-radius: 3px; }}
QScrollBar::handle:vertical:hover {{ background: {p['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['border']}; min-width: 28px; border-radius: 3px; }}
QScrollBar::handle:horizontal:hover {{ background: {p['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QCheckBox {{ spacing: 7px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {p['muted']}; background: {p['input']};
    border-radius: 3px; }}
QCheckBox::indicator:hover {{ border: 1px solid {p['accent']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border: 1px solid {p['accent']}; image: url({CHECK}); }}
QRadioButton {{ spacing: 7px; padding-right: 14px; }}
QRadioButton::indicator {{ width: 13px; height: 13px; border: 1px solid {p['muted']}; border-radius: 7px;
    background: {p['input']}; }}
QRadioButton::indicator:checked {{ border: 4px solid {p['accent']}; width: 7px; height: 7px; }}
QProgressBar {{ background-color: {p['panel2']}; border: 1px solid {p['border']}; border-radius: {r}px; text-align: center;
    color: {p['text']}; min-height: 16px; }}
QProgressBar::chunk {{ background-color: {p['accent']}; border-radius: {r - 1}px; }}
QStatusBar {{ background-color: {p['panel']}; color: {p['muted']}; border-top: 1px solid {p['border']}; }}
QStatusBar QLabel {{ color: {p['muted']}; }}
QMenu {{ background-color: {p['panel']}; border: 1px solid {p['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background-color: {p['sel']}; color: {p['sel_text']}; }}
QDialog {{ background-color: {p['bg']}; }}

/* ---- Home (redesign 'Home 1', 2026-12-04) ---- */
QPushButton#ActionTile, QPushButton#ActionTilePrimary {{ text-align: left; border-radius: 12px; padding: 0; }}
QPushButton#ActionTile {{ background-color: {p['panel']}; border: 1px solid {p['border']}; }}
QPushButton#ActionTile:hover {{ border: 1px solid {p['accent']}; background-color: {p['accent_soft']}; }}
QPushButton#ActionTilePrimary {{ background-color: {p['primary']}; border: 1px solid {p['primary']}; }}
QPushButton#ActionTilePrimary:hover {{ background-color: {p['primary_hover']}; border: 1px solid {p['primary_hover']}; }}
QPushButton#ActionTile QLabel#TileIcon {{ background-color: {p['side_sel']}; border-radius: 10px; }}
QPushButton#ActionTilePrimary QLabel#TileIcon {{ background-color: rgba(255,255,255,0.16); border-radius: 10px; }}
QLabel#TileTitle {{ font-weight: 600; font-size: 10pt; }}
QLabel#TileSub {{ color: {p['muted']}; font-size: 8.5pt; }}
QPushButton#ActionTilePrimary QLabel#TileTitle, QPushButton#ActionTilePrimary QLabel#TileSub {{ color: {p['primary_text']}; }}
QPushButton#ActionTileImport {{ text-align: left; border-radius: 12px; padding: 0;
    background-color: {p['import_bg']}; border: 1px solid {p['import']}; }}
QPushButton#ActionTileImport:hover {{ background-color: {p['import_hover']}; }}
QPushButton#ActionTileImport QLabel#TileIcon {{ background-color: {p['import']}; border-radius: 10px; }}
QPushButton#ActionTileImport QLabel#TileTitle {{ color: {p['import']}; }}
QLabel#KpiLabel {{ color: {p['muted']}; font-size: 8.5pt; font-weight: 500; }}
QLabel#KpiValue {{ font-family: '{HEAD}'; font-weight: 700; font-size: 20pt; }}
QFrame#HomeCard {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r + 4}px; }}
/* ---- flights board / flight screen / Reference (redesign 2026-12-24) ---- */
QTabWidget#SubTabs::pane {{ border: none; border-top: 1px solid {p['border']}; background-color: {p['panel']}; top: 0px; }}
QTabWidget#SubTabs > QTabBar {{ background: {p['panel']}; }}
QTabWidget#SubTabs > QTabBar::tab {{ background: transparent; border: none; border-bottom: 2px solid transparent;
    border-radius: 0; color: {p['muted']}; padding: 4px 12px; margin-right: 6px; margin-top: 2px; font-size: 8.5pt;
    font-weight: 500; }}
QTabWidget#SubTabs > QTabBar::tab:hover {{ color: {p['text']}; background: transparent; }}
QTabWidget#SubTabs > QTabBar::tab:selected {{ color: {p['accent']}; border: none;
    border-bottom: 2px solid {p['accent']}; background: transparent; font-weight: 600; margin-top: 2px; }}
QTableWidget#Board {{ border-radius: {r + 4}px; alternate-background-color: {p['panel']}; }}
QTableWidget#Board::item {{ border-bottom: 1px solid {p['border']}; padding: 0 8px; }}
QTableWidget#Board QHeaderView::section {{ background-color: {p['panel']}; font-size: 8pt; font-weight: 700;
    padding: 9px 8px 9px 11px; }}
QFrame#PreviewCard {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r + 4}px; }}
QLabel#PreviewTitle {{ font-family: '{HEAD}'; font-weight: 700; font-size: 12.5pt; }}
QFrame#NoticeBar {{ background-color: {p['import_bg']}; border: 1px solid {p['import']};
    border-left: 4px solid {p['import']}; border-radius: {r + 2}px; }}
QFrame#NoticeBar QLabel {{ color: {p['text']}; background: transparent; }}
QPushButton#RefTile {{ text-align: left; background-color: {p['panel']}; border: 1px solid {p['border']};
    border-radius: {r + 4}px; padding: 0; }}
QPushButton#RefTile:hover {{ border: 1px solid {p['accent']}; background-color: {p['accent_soft']}; }}
QPushButton#BackLink {{ border: none; background: transparent; color: {p['accent']}; padding: 0 2px;
    font-weight: 600; font-size: 9.5pt; text-align: left; min-height: 0px; }}
QPushButton#BackLink:hover {{ text-decoration: underline; }}
QLabel#StatusDisclaimer {{ font-size: 8pt; color: {p['muted']}; padding-left: 6px; }}
QFrame#TodoCard {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r + 2}px; }}
QFrame#TodoCard QLabel {{ background: transparent; }}
QLabel#TodoTitle {{ font-weight: 700; font-size: 10pt; }}
QFrame#EvidenceCard, QFrame#TimelineCard {{ background-color: {p['panel']}; border: 1px solid {p['border']};
    border-radius: {r + 4}px; }}
QLabel#SectionTitle {{ font-family: '{HEAD}'; font-weight: 700; font-size: 11pt; }}
QListWidget#PlainList {{ border: none; background: transparent; }}
QListWidget#PlainList::item {{ border-bottom: 1px solid {p['border']}; padding: 4px 2px; }}
QListWidget#PlainList::item:selected {{ background: {p['sel']}; color: {p['sel_text']}; }}
QTabWidget::pane:top {{ }}

/* ---- Dispatch Flow (concept B: flights list, header, verdict bar, airport table, detail) ---- */
QFrame#FlightsPanel {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r + 4}px; }}
QLabel#PanelTitle {{ font-family: '{HEAD}'; font-weight: 700; font-size: 13pt; }}
QLabel#ListHead {{ color: {p['side_head']}; font-size: 7.5pt; font-weight: 700; }}
QListWidget#FlightList {{ border: none; background: transparent; padding: 0; }}
QListWidget#FlightList::item {{ border-radius: {r + 2}px; margin: 2px 0; padding: 0; color: {p['text']}; }}
QListWidget#FlightList::item:hover {{ background-color: {p['hover']}; }}
QListWidget#FlightList::item:selected {{ background-color: {p['accent_soft']}; border: 1px solid {p['accent']};
    color: {p['text']}; }}
QFrame#BoardHead {{ background: transparent; border: none; }}
QLabel#BoardSub {{ color: {p['muted']}; }}
QLabel#BoardRoute {{ font-family: '{HEAD}'; font-weight: 700; font-size: 19pt; }}
QLabel#KvLabel {{ color: {p['muted']}; font-size: 8pt; font-weight: 600; }}
QLabel#KvValue {{ font-family: '{MONO}'; font-size: 10pt; color: {p['muted']}; }}
QFrame#VerdictBar {{ border-radius: {r + 4}px; }}
QLabel#Verdict {{ font-family: '{HEAD}'; font-weight: 700; font-size: 15pt; }}
QFrame#RouteTable {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r + 4}px; }}
QFrame#RouteHead {{ background-color: {p['panel2']}; border: none; border-bottom: 1px solid {p['border']};
    border-top-left-radius: {r + 4}px; border-top-right-radius: {r + 4}px; }}
QLabel#ColHead {{ color: {p['side_head']}; font-size: 8pt; font-weight: 600; }}
QLabel#StopRole {{ color: {p['muted']}; }}
QLabel#StopIcao {{ font-family: '{HEAD}'; font-weight: 700; font-size: 10.5pt; }}
QLabel#StopWin {{ color: {p['muted']}; font-family: '{MONO}'; font-size: 8pt; }}
QLabel#StopValue {{ font-family: '{MONO}'; }}
QPushButton#RowButton {{ padding: 3px 10px; border-radius: 6px; font-size: 8.5pt; }}
QPushButton#Segment {{ padding: 3px 12px; border-radius: 0; font-size: 8.5pt; color: {p['muted']}; }}
QPushButton#Segment:checked {{ background: {p['side_sel']}; color: {p['accent']}; font-weight: 600; border-color: {p['accent']}; }}
QPushButton#LinkButton {{ border: none; background: transparent; color: {p['accent']}; padding: 2px 4px; font-size: 8.5pt; text-align: left; }}
QPushButton#LinkButton:hover {{ text-decoration: underline; }}
QWidget#DetailLeft {{ background: transparent; }}
QFrame#CheckPanel {{ border: none; border-left: 1px solid {p['border']}; border-radius: 0; background: transparent; }}
QLabel#TileLabel {{ color: {p['muted']}; font-size: 7.5pt; font-weight: 700; }}
QFrame#DetailPane {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: {r + 4}px; }}
QLabel#DetailTitle {{ font-family: '{HEAD}'; font-weight: 700; font-size: 12pt; }}
QTextBrowser#DetailCalc {{ border: none; border-left: 1px solid {p['border']}; border-radius: 0; }}
QFrame#FlightDialog {{ background-color: {p['panel']}; border: 1px solid {p['border']}; border-radius: 16px; }}
QFrame#StepNav {{ background-color: {p['panel2']}; border: none; border-right: 1px solid {p['border']};
    border-top-left-radius: 16px; border-bottom-left-radius: 16px; }}
QFrame#StepNav QWidget {{ background: transparent; }}
QListWidget#StepList {{ border: none; background: transparent; outline: none; }}
QListWidget#StepList::item, QListWidget#StepList::item:selected, QListWidget#StepList::item:hover {{
    background: transparent; border: none; color: transparent; }}
QFrame#DialogHead {{ background: transparent; border: none; border-bottom: 1px solid {p['border']}; }}
QFrame#DialogFoot {{ background-color: {p['panel2']}; border: none; border-top: 1px solid {p['border']};
    border-bottom-right-radius: 16px; }}
QFrame#FlightDialog QScrollArea, QFrame#FlightDialog QScrollArea > QWidget > QWidget {{ background: {p['panel']}; }}
QLabel#RouteChip {{ font-family: '{MONO}'; color: {p['muted']}; background-color: {p['hover']}; border-radius: 8px;
    padding: 6px 10px; }}
QWidget#FieldBox {{ background: transparent; }}
QGroupBox#StepBox {{ border: none; margin-top: 0; padding: 0; background: transparent; }}
QLabel#FieldLabel {{ color: {p['muted']}; font-size: 8.5pt; font-weight: 600; }}
QLabel#ReadOnlyField {{ color: {p['muted']}; background-color: {p['panel2']}; border: 1px solid {p['border']};
    border-radius: {r}px; padding: 5px 8px; font-family: '{MONO}'; }}
QRadioButton#ChoiceCard {{ border: 1px solid {p['border']}; border-radius: 10px; padding: 12px 14px; background: {p['panel']}; }}
QRadioButton#ChoiceCard:hover {{ border: 1px solid {p['muted']}; }}
QRadioButton#ChoiceCard:checked {{ border: 1.5px solid {p['accent']}; background: {p['accent_soft']}; }}
QTextBrowser#Review {{ border: 1px solid {p['border']}; border-radius: {r + 2}px; font-size: 10pt; padding: 10px; }}
QLabel#DrawerTitle {{ font-family: '{HEAD}'; font-weight: 700; font-size: 13pt; }}
QToolTip {{ background-color: {p['panel']}; color: {p['text']}; border: 1px solid {p['border']}; padding: 6px;
    border-radius: 4px; }}
"""


def status_color(status: str) -> str:
    return palette.status_color(status)


DESIGN_KEY, DESIGN = "ui/design", "B"


def app_settings():
    """Per-user settings of the theme. Uses the default settings format (registry in the application; tests point it
    at a temporary INI file, so they never touch the user's real settings)."""
    from PySide6.QtCore import QSettings
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, SETTINGS_ORG, SETTINGS_APP)


OLD_SETTINGS = ("DispatchAssistant", "DispatchAssistant")  # before the rebrand to ClearToGo (2026-12-06)


def migrate_old_settings() -> int:
    """Copy the user settings of 'Dispatch Assistant' (theme, trip kit link if remembered, ...) once, when ClearToGo
    has none yet. Returns the number of values copied."""
    from PySide6.QtCore import QSettings
    new = app_settings()
    if new.allKeys():
        return 0
    old = QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, *OLD_SETTINGS)
    keys = old.allKeys()
    for k in keys:
        new.setValue(k, old.value(k))
    new.sync()
    return len(keys)


def saved_mode() -> str:
    """Theme chosen in Settings (per Windows user), default Day. The first start with the new design (concept B,
    a light design, operator 2026-12-04) opens it in Day once; Night stays one click away."""
    st = app_settings()
    if st.value(DESIGN_KEY, "") != DESIGN:
        st.setValue(DESIGN_KEY, DESIGN)
        st.setValue(SETTINGS_KEY, palette.DEFAULT_MODE)
    m = st.value(SETTINGS_KEY, palette.DEFAULT_MODE)
    return m if m in palette.PALETTES else palette.DEFAULT_MODE


# ---- Windows title bar in the app colours (operator 2026-12-04: 'make this part of the UI') ----
# Windows 11 (DWM) colours the native caption: snapping, dragging, min / max / close stay native. Older Windows or
# other platforms simply keep their own title bar.
_DWMWA_DARK, _DWMWA_BORDER, _DWMWA_CAPTION, _DWMWA_TEXT = 20, 34, 35, 36


def _colorref(hex_colour: str) -> int:
    h = hex_colour.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return r | (g << 8) | (b << 16)  # COLORREF = 0x00BBGGRR


def style_title_bar(widget) -> bool:
    """Colour the title bar of a top-level window like the app's top bar. True if Windows accepted it."""
    import sys
    from PySide6.QtGui import QGuiApplication
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows" or not widget.isWindow():
        return False
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = wintypes.HWND(int(widget.winId()))
        set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        ok = True
        values = ((_DWMWA_DARK, 1 if palette.mode() == "night" else 0), (_DWMWA_CAPTION, _colorref(c("panel"))),
                  (_DWMWA_TEXT, _colorref(c("text"))), (_DWMWA_BORDER, _colorref(c("border"))))
        for attr, value in values:
            v = ctypes.c_int(value)
            ok = set_attr(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0 and ok
        return ok
    except (AttributeError, OSError, ValueError):  # no DWM / older Windows: native title bar
        return False


class TitleBarStyler:
    """Applies ``style_title_bar`` to every window when it is shown (main window, dialogs, chart viewer)."""

    _filter = None

    @classmethod
    def install(cls, app) -> None:
        from PySide6.QtCore import QEvent, QObject

        class _Filter(QObject):
            def eventFilter(self, obj, ev):  # noqa: N802 - Qt API
                if ev.type() == QEvent.Type.Show and getattr(obj, "isWindow", None) and obj.isWindow():
                    style_title_bar(obj)
                return False
        if cls._filter is None:
            cls._filter = _Filter(app)
            app.installEventFilter(cls._filter)


class CalendarStyler:
    """Every calendar pop-up: short day names (no 'S...'), muted weekday header, no red weekends, other-month days
    greyed, today in the accent colour - applied each time it opens, so a Day / Night switch is followed
    (operator 2026-12-26)."""

    _filter = None

    @staticmethod
    def style(cal) -> None:
        from PySide6.QtCore import QDate, Qt
        from PySide6.QtGui import QColor, QFont, QPalette, QTextCharFormat
        from PySide6.QtWidgets import QCalendarWidget, QTableView
        cal.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.ShortDayNames)
        cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        cal.setGridVisible(False)
        cal.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        cal.setMinimumSize(300, 270)
        head = QTextCharFormat()
        head.setForeground(QColor(c("muted")))
        head.setFontWeight(QFont.Weight.DemiBold)
        cal.setHeaderTextFormat(head)
        plain = QTextCharFormat()
        plain.setForeground(QColor(c("text")))
        for d in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
            cal.setWeekdayTextFormat(d, plain)
        today = QTextCharFormat()
        today.setForeground(QColor(c("accent")))
        today.setFontWeight(QFont.Weight.Bold)
        cal.setDateTextFormat(QDate(), QTextCharFormat())  # clear old marks
        cal.setDateTextFormat(QDate.currentDate(), today)
        view = cal.findChild(QTableView, "qt_calendar_calendarview")
        if view is not None:
            pal = view.palette()
            pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(c("muted")))
            view.setPalette(pal)
            view.setMouseTracking(True)
            view.setAttribute(Qt.WidgetAttribute.WA_Hover, True)  # hover mark on the day under the mouse
            view.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            view.viewport().setMouseTracking(True)

    @classmethod
    def install(cls, app) -> None:
        from PySide6.QtCore import QEvent, QObject
        from PySide6.QtWidgets import QCalendarWidget

        class _Filter(QObject):
            def eventFilter(self, obj, ev):  # noqa: N802 - Qt API
                if ev.type() == QEvent.Type.Show and isinstance(obj, QCalendarWidget):
                    CalendarStyler.style(obj)
                return False
        if cls._filter is None:
            cls._filter = _Filter(app)
            app.installEventFilter(cls._filter)


def apply_theme(app, mode: str, save: bool = True) -> None:
    """Switch the whole application to ``mode`` ('day' / 'night')."""
    palette.set_mode(mode)
    app.setStyleSheet(build_stylesheet())
    for w in app.topLevelWidgets():
        if w.isVisible():
            style_title_bar(w)
    if save:
        st = app_settings()
        st.setValue(SETTINGS_KEY, palette.mode())
        st.setValue(DESIGN_KEY, DESIGN)  # a choice made with this design is never reset by the first-start rule


# backwards compatibility (stylesheet of the default theme)
STYLESHEET = build_stylesheet()
