"""The application's own title bar (operator 2026-12-26, mockup option A 'one bar, app colours' + the flight's
GO / NO-GO): logo and name, where you are (Flights > ...), the open flight with its result, the UTC clock and the
window buttons, in the theme colours (Day / Night).

Windows behaviour is kept: the bar is a native caption area (WM_NCHITTEST -> HTCAPTION), so dragging, Aero
snap, double-click to maximise, Win+arrows and the system menu work as with the standard bar; the window keeps its
resize borders, shadow and (Windows 11) rounded corners. Elsewhere (offscreen tests, other systems) the bar moves
the window with ``startSystemMove``. Settings > 'Standard Windows title bar' brings the normal bar back
(``NATIVE_KEY``, after a restart). Display only - no business logic.
"""

from __future__ import annotations

import ctypes
import sys
from datetime import datetime, timezone
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QWidget

from .. import APP_NAME, palette
from ..core.enums import Status

NATIVE_KEY = "ui/native_title_bar"   # True = the standard Windows title bar (Settings)
BAR_H = 44
BORDER = 6                           # resize border inside the window (px, logical)
WORD = {Status.INVALID: "NO-GO", Status.UNKNOWN: "NOT CONFIRMED", Status.CONDITIONAL: "CHECK",
        Status.VALID: "GO"}


def use_custom_bar() -> bool:
    return not QSettings().value(NATIVE_KEY, False, type=bool)


class WindowButton(QAbstractButton):
    """Minimise / maximise-restore / close, drawn (crisp at any scaling); close turns red on hover."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(46, BAR_H)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setToolTip({"min": "Minimise", "max": "Maximise", "close": "Close"}[kind])
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def sizeHint(self):  # noqa: N802 - Qt API
        return QSize(46, BAR_H)

    def paintEvent(self, _e):  # noqa: N802 - Qt API
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        hover, down = self.underMouse(), self.isDown()
        fg = QColor(palette.c("text"))
        if self.kind == "close" and (hover or down):
            p.fillRect(self.rect(), QColor("#C42B1C" if down else "#E81123"))
            fg = QColor("#FFFFFF")
        elif hover or down:
            p.fillRect(self.rect(), QColor(palette.c("hover")))
        pen = QPen(fg, 1.0)
        pen.setCosmetic(True)
        p.setPen(pen)
        cx, cy = self.width() / 2, self.height() / 2
        if self.kind == "min":
            p.drawLine(QPointF(cx - 5, cy + 0.5), QPointF(cx + 5, cy + 0.5))
        elif self.kind == "max":
            win = self.window()
            if win is not None and win.isMaximized():      # restore: two overlapping squares
                p.drawRect(QRectF(cx - 5, cy - 3, 8, 8))
                p.drawLine(QPointF(cx - 3, cy - 5), QPointF(cx + 5, cy - 5))
                p.drawLine(QPointF(cx + 5, cy - 5), QPointF(cx + 5, cy + 3))
            else:
                p.drawRect(QRectF(cx - 5, cy - 5, 10, 10))
        else:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.drawLine(QPointF(cx - 5, cy - 5), QPointF(cx + 5, cy + 5))
            p.drawLine(QPointF(cx - 5, cy + 5), QPointF(cx + 5, cy - 5))
        p.end()


class FlightChip(QFrame):
    """'TST111  LLBG → KJFK   GO' - the open flight and its result; click = back to the flight."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TitleFlight")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Open this flight (Dispatch Flow)")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.text = QLabel()
        self.badge = QLabel()
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setFixedHeight(20)
        lay.addWidget(self.text)
        lay.addWidget(self.badge)
        self.status: Optional[Status] = None

    def mouseReleaseEvent(self, e):  # noqa: N802 - Qt API
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def restyle(self) -> None:
        self.setStyleSheet("QFrame#TitleFlight { background:transparent; border:none; }")
        self.text.setStyleSheet(f"color:{palette.c('text')}; background:transparent;")
        st = self.status
        if st is None:
            self.badge.setText("NOT CALCULATED")
            col, bg = palette.c("muted"), palette.c("hover")
        else:
            self.badge.setText(WORD.get(st, st.value))
            col, bg = palette.status_color(st), palette.status_bg(st)
        self.badge.setStyleSheet(f"color:{col}; background:{bg}; border:1px solid {col}; border-radius:10px; "
                                 "font-weight:800; font-size:8pt; padding:0 9px;")


class TitleBar(QFrame):
    """The bar itself. ``set_section`` (rail entry), ``set_flight`` (Dispatch Flow), ``tick`` (clock)."""

    flight_clicked = Signal()

    def __init__(self, window: QWidget, logo: Optional[QPixmap] = None):
        super().__init__(window)
        self.win = window
        self.setObjectName("AppTitleBar")
        self.setFixedHeight(BAR_H)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 0, 0)
        lay.setSpacing(10)
        self.logo = QLabel()
        if logo is not None and not logo.isNull():
            self.logo.setPixmap(logo.scaled(QSize(22, 22), Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(self.logo)
        self.name = QLabel(APP_NAME)
        lay.addWidget(self.name)
        self.slash = QLabel("/")
        lay.addWidget(self.slash)
        self.section = QLabel("")
        lay.addWidget(self.section)
        self.sep = QLabel("\u203a")
        lay.addWidget(self.sep)
        self.flight = FlightChip()
        self.flight.clicked.connect(self.flight_clicked)
        lay.addWidget(self.flight)
        self.sep.hide()
        self.flight.hide()
        lay.addStretch(1)
        self.clock = QLabel()
        self.clock.setObjectName("TitleClock")
        self.clock.setFixedHeight(26)
        self.clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addSpacing(10)
        self.buttons = {k: WindowButton(k) for k in ("min", "max", "close")}
        self.buttons["min"].clicked.connect(window.showMinimized)
        self.buttons["max"].clicked.connect(self.toggle_max)
        self.buttons["close"].clicked.connect(window.close)
        for b in self.buttons.values():
            lay.addWidget(b)
        self.restyle()
        self.tick()

    # ---- content
    def set_section(self, name: str) -> None:
        self.section.setText(name)

    def set_flight(self, text: str, status: Optional[Status]) -> None:
        """text '' = no flight open (the chip is hidden)."""
        self.flight.text.setText(text)
        self.flight.status = status
        self.flight.setVisible(bool(text))
        self.sep.setVisible(bool(text))
        self.flight.restyle()

    def tick(self) -> None:
        self.clock.setText(datetime.now(timezone.utc).strftime("%d %b  %H:%M:%S UTC"))

    def restyle(self) -> None:
        c = palette.c
        self.setStyleSheet(f"QFrame#AppTitleBar {{ background:{c('panel')}; border:none; "
                           f"border-bottom:1px solid {c('border')}; }}")
        self.name.setStyleSheet(f"color:{c('text')}; font-weight:800; font-size:10.5pt; background:transparent;")
        for w in (self.slash, self.sep):
            w.setStyleSheet(f"color:{c('muted')}; background:transparent;")
        self.section.setStyleSheet(f"color:{c('muted')}; background:transparent;")
        self.clock.setStyleSheet(f"color:{c('text')}; background:{c('hover')}; border:1px solid {c('border')}; "
                                 "border-radius:6px; padding:0 10px; font-family:Consolas,'Cascadia Mono',"
                                 "monospace; font-weight:700; font-size:8.5pt;")
        self.flight.restyle()
        for b in self.buttons.values():
            b.update()

    # ---- window actions (also used when the native caption is not available)
    def toggle_max(self) -> None:
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()
        self.buttons["max"].setToolTip("Restore" if self.win.isMaximized() else "Maximise")

    def is_caption(self, local) -> bool:
        """True where a press should move the window: the bar, its labels - not the buttons or the flight chip."""
        w = self.childAt(local)
        while w is not None and w is not self:
            if isinstance(w, (QAbstractButton, FlightChip)):
                return False
            w = w.parentWidget()
        return True

    def mouseDoubleClickEvent(self, e):  # noqa: N802 - Qt API (non-Windows fallback)
        if e.button() == Qt.MouseButton.LeftButton and self.is_caption(e.position().toPoint()):
            self.toggle_max()

    def mousePressEvent(self, e):  # noqa: N802 - Qt API (non-Windows fallback)
        if e.button() == Qt.MouseButton.LeftButton and self.is_caption(e.position().toPoint()):
            h = self.win.windowHandle()
            if h is not None:
                h.startSystemMove()
        super().mousePressEvent(e)


# =========================================================================== Windows: native caption + borders

WM_NCCALCSIZE, WM_NCHITTEST = 0x0083, 0x0084
HTCLIENT, HTCAPTION = 1, 2
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 10, 11, 12, 13, 14, 15, 16, 17


def prepare_window(win) -> None:
    """Frameless for Qt (no frame margins), but keep the Windows caption / thick-frame styles: snap, the
    minimise / maximise animation, the shadow and the rounded corners stay."""
    win.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
    if sys.platform != "win32":
        return
    try:
        from ctypes import wintypes
        hwnd = int(win.winId())
        user32 = ctypes.windll.user32
        GWL_STYLE = -16
        WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00080000
        WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x00020000, 0x00010000
        user32.GetWindowLongW.restype = ctypes.c_long
        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        user32.SetWindowLongW(hwnd, GWL_STYLE, style | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU
                              | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)

        class MARGINS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]
        dwm = ctypes.windll.dwmapi
        dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 1, 0)))   # the shadow
        pref = ctypes.c_int(2)                                                         # DWMWCP_ROUND (Win 11)
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        SWP = 0x0001 | 0x0002 | 0x0004 | 0x0020                # NOSIZE | NOMOVE | NOZORDER | FRAMECHANGED
        user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP)
        _ = wintypes  # noqa: F841
    except Exception:  # noqa: BLE001 - the bar still works (startSystemMove), only the native extras are missing
        pass


def native_event(win, bar: TitleBar, event_type, message):
    """MainWindow.nativeEvent body. Returns (handled, result) or None (= let Qt handle it)."""
    if sys.platform != "win32" or bytes(event_type) != b"windows_generic_MSG":
        return None
    from ctypes import wintypes
    msg = wintypes.MSG.from_address(int(message))
    if msg.message == WM_NCCALCSIZE and msg.wParam:
        if win.isMaximized():
            # a maximised window overlaps the screen by its border: fit the client area to the work area
            class RECT(ctypes.Structure):
                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long),
                            ("bottom", ctypes.c_long)]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT), ("rcWork", RECT),
                            ("dwFlags", ctypes.c_ulong)]
            user32 = ctypes.windll.user32
            user32.MonitorFromWindow.restype = ctypes.c_void_p
            mon = user32.MonitorFromWindow(msg.hWnd, 2)          # MONITOR_DEFAULTTONEAREST
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if mon and user32.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(mi)):
                r = RECT.from_address(msg.lParam)                 # NCCALCSIZE_PARAMS.rgrc[0]
                r.left, r.top, r.right, r.bottom = (mi.rcWork.left, mi.rcWork.top, mi.rcWork.right,
                                                    mi.rcWork.bottom)
                if (mi.rcWork.bottom - mi.rcWork.top) == (mi.rcMonitor.bottom - mi.rcMonitor.top):
                    r.bottom -= 2                                 # auto-hide taskbar: leave it a way to appear
        return True, 0
    if msg.message == WM_NCHITTEST:
        pos = bar.mapFromGlobal(QCursor.pos())
        local = win.mapFromGlobal(QCursor.pos())
        w, h = win.width(), win.height()
        if not win.isMaximized():
            left, right = local.x() < BORDER, local.x() >= w - BORDER
            top, bottom = local.y() < BORDER, local.y() >= h - BORDER
            hit = {(True, False, True, False): HTTOPLEFT, (False, True, True, False): HTTOPRIGHT,
                   (True, False, False, True): HTBOTTOMLEFT, (False, True, False, True): HTBOTTOMRIGHT,
                   (True, False, False, False): HTLEFT, (False, True, False, False): HTRIGHT,
                   (False, False, True, False): HTTOP, (False, False, False, True): HTBOTTOM}.get(
                (left, right, top, bottom))
            if hit is not None:
                return True, hit
        if bar.isVisible() and bar.rect().contains(pos) and bar.is_caption(pos):
            return True, HTCAPTION
        return True, HTCLIENT        # buttons, chip and the pages: Qt's own (never left to DefWindowProc)
    return None


__all__ = ["BAR_H", "NATIVE_KEY", "TitleBar", "native_event", "prepare_window", "use_custom_bar"]
