"""Tab fade and button press animations (operator 2026-12-25) - display only, cleaned up when they end."""
import time

from test_dispatch_flow import qapp  # noqa: F401


def _wait(qapp, ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        qapp.processEvents()


def test_tab_change_fades_in_and_the_effect_is_removed(qapp):
    from PySide6.QtWidgets import QLabel, QPushButton, QTabWidget
    from cleartogo.ui import animations
    animations.set_enabled(True)
    a = animations.install(qapp)
    try:
        tabs = QTabWidget()
        tabs.addTab(QLabel("one"), "One")
        page = QLabel("two")
        tabs.addTab(page, "Two")
        tabs.show()
        qapp.processEvents()
        tabs.setCurrentIndex(1)
        assert page.graphicsEffect() is not None                    # fading in
        _wait(qapp, animations.FADE_MS + 250)
        assert page.graphicsEffect() is None                        # removed at the end
        btn = QPushButton("Calculate")
        btn.show()
        animations.press_pulse(btn)
        assert btn.graphicsEffect() is not None
        _wait(qapp, animations.PRESS_MS + 250)
        assert btn.graphicsEffect() is None
        animations.set_enabled(False)                               # Settings > Appearance: off
        tabs.setCurrentIndex(0)
        assert tabs.widget(0).graphicsEffect() is None
        tabs.close()
        btn.close()
    finally:
        qapp.removeEventFilter(a)
