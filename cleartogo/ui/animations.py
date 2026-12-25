"""Smooth UI animations (operator 2026-12-25): a short fade when a tab / page changes and a press pulse on buttons.

Display only - nothing in the results depends on it. One application-wide event filter, so new windows and tabs get
it too. The opacity effect is removed when an animation ends (no lasting drawing cost). Setting 'ui/animations'
(Settings > Appearance); off by default in headless runs (tests)."""

from __future__ import annotations

import os

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPropertyAnimation
from PySide6.QtWidgets import QGraphicsOpacityEffect, QPushButton, QStackedWidget, QToolButton, QWidget

SETTING_KEY = "ui/animations"
FADE_MS = 170
PRESS_MS = 150


def enabled() -> bool:
    from .theme import app_settings
    st = app_settings()
    if st.contains(SETTING_KEY):
        return str(st.value(SETTING_KEY)).lower() in ("true", "1")
    return os.environ.get("QT_QPA_PLATFORM", "") != "offscreen"


def set_enabled(on: bool) -> None:
    from .theme import app_settings
    app_settings().setValue(SETTING_KEY, bool(on))


def _animate(w: QWidget, ms: int, start: float, end: float, middle: float | None = None) -> None:
    eff = w.graphicsEffect()
    if eff is not None and not isinstance(eff, QGraphicsOpacityEffect):
        return  # the widget has its own effect: leave it alone
    old = getattr(w, "_ctg_anim", None)
    if old is not None:
        try:
            old.stop()
        except RuntimeError:
            pass
    if eff is None:
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", w)
    anim.setDuration(ms)
    anim.setStartValue(start)
    if middle is not None:
        anim.setKeyValueAt(0.4, middle)
    anim.setEndValue(end)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def done() -> None:
        try:
            if w.graphicsEffect() is eff:
                w.setGraphicsEffect(None)
        except RuntimeError:  # the widget is gone
            pass
    anim.finished.connect(done)
    w._ctg_anim = anim
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


def fade_in(w: QWidget) -> None:
    _animate(w, FADE_MS, 0.0, 1.0)


def press_pulse(w: QWidget) -> None:
    _animate(w, PRESS_MS, 1.0, 1.0, middle=0.6)


class Animator(QObject):
    """Application event filter: a page shown in a stack (tab change, navigation) fades in; a button pulses when
    pressed."""

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802 - Qt name
        t = ev.type()
        if t == QEvent.Type.Show:
            if isinstance(obj, QWidget) and isinstance(obj.parentWidget(), QStackedWidget) and enabled():
                fade_in(obj)
        elif t == QEvent.Type.MouseButtonPress:
            if isinstance(obj, (QPushButton, QToolButton)) and obj.isEnabled() and enabled():
                press_pulse(obj)
        return False


def install(app) -> Animator:
    a = Animator(app)
    app.installEventFilter(a)
    app._ctg_animator = a
    return a
