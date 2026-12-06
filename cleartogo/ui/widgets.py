"""Reusable UI widgets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSlider,
    QTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..palette import c as pal
from .theme import status_color


class WheelGuard(QObject):
    """The mouse wheel ignores input fields completely - it always scrolls the page (operator 2026-11-20).
      * time / number / list / slider: the wheel never changes the value, not even after a click;
      * no widget is selected (focused) by the wheel - only by a click or the Tab key;
      * an editable text box (AFP, TAF, NOTAM ...) scrolls its own text only after it was clicked; otherwise the
        wheel scrolls the page around it.
    Values change by typing, the arrow keys, the field's own buttons or its drop-down list."""

    GUARDED = (QAbstractSpinBox, QComboBox, QSlider)  # QAbstractSpinBox includes the date / time edits

    @staticmethod
    def _scroll_page(start: Optional[QWidget], event) -> bool:
        area = start
        while area is not None and not isinstance(area, QAbstractScrollArea):
            area = area.parentWidget()
        if area is None:
            return False
        QApplication.sendEvent(area.viewport(), event)
        return True

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API
        t = event.type()
        if t == QEvent.Type.Polish and isinstance(obj, QWidget) and obj.focusPolicy() == Qt.FocusPolicy.WheelFocus:
            obj.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # click / Tab still select it, the wheel does not
            return False
        if t != QEvent.Type.Wheel:
            return False
        if isinstance(obj, self.GUARDED):
            self._scroll_page(obj.parentWidget(), event)
            return True
        # editable text box: the wheel arrives at its viewport
        edit = obj.parentWidget() if isinstance(obj, QWidget) else None
        if (isinstance(edit, (QPlainTextEdit, QTextEdit)) and obj is edit.viewport() and not edit.isReadOnly()
                and not edit.hasFocus()):
            return self._scroll_page(edit.parentWidget(), event)  # no page around it: the box scrolls itself
        return False


_WHEEL_GUARD: Optional[WheelGuard] = None


def install_wheel_guard() -> None:
    """Install the wheel guard once for the whole application."""
    global _WHEEL_GUARD
    app = QApplication.instance()
    if app is None or _WHEEL_GUARD is not None:
        return
    _WHEEL_GUARD = WheelGuard(app)
    app.installEventFilter(_WHEEL_GUARD)


class FormScrollArea(QScrollArea):
    """Vertical-only scroll area for forms.

    * never scrolls sideways (labels can't be cut off when a field takes focus);
    * its minimum width always equals the content's minimum width, so it adapts to any display scaling / font.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        # last resort only: if the window really is too narrow, show a scroll bar instead of clipping fields
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def setWidget(self, widget: QWidget) -> None:  # noqa: N802 - Qt API
        super().setWidget(widget)
        widget.installEventFilter(self)
        self._update_min_width()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt API
        if obj is self.widget() and event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show,
                                                     QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._update_min_width()
        return super().eventFilter(obj, event)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self._update_min_width()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._update_min_width()

    def _update_min_width(self) -> None:
        w = self.widget()
        if w is None:
            return
        need = (max(w.minimumSizeHint().width(), w.sizeHint().width() if w.sizeHint().width() < 900 else 0)
                + self.verticalScrollBar().sizeHint().width() + 2 * self.frameWidth() + 6)
        if self.minimumWidth() != need:
            self.setMinimumWidth(need)
        if self.horizontalScrollBar().value() and self.viewport().width() >= w.minimumSizeHint().width():
            self.horizontalScrollBar().setValue(0)  # don't stay scrolled sideways when everything fits


class StatusBadge(QLabel):
    def __init__(self, status: str = "UNKNOWN", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumWidth(110)
        self.set_status(status)

    def set_status(self, status: str) -> None:
        self.status = status
        self.setText(status)
        self.setStyleSheet(f"background-color:{status_color(status)}; color:{pal('badge_text')}; font-weight:700;"
                           "border-radius:2px; padding:3px 10px;")

    def restyle(self) -> None:
        self.set_status(self.status)


class Card(QFrame):
    def __init__(self, label: str, value: str = "-", status: Optional[str] = None):
        super().__init__()
        self.setObjectName("Card")
        self.status = status
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        self.value = QLabel(value)
        self.value.setObjectName("CardValue")
        self.label = QLabel(label)
        self.restyle()
        self.label.setObjectName("CardLabel")
        lay.addWidget(self.value)
        lay.addWidget(self.label)

    def set_value(self, v: str) -> None:
        self.value.setText(v)

    def restyle(self) -> None:
        """Value colour of the current theme (status cards)."""
        self.value.setStyleSheet(f"color:{status_color(self.status)};" if self.status else "")


def page_header(title: str, subtitle: str = "") -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 4)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("Muted")
        s.setWordWrap(True)
        lay.addWidget(s)
    return w


def status_item(status: str) -> QTableWidgetItem:
    it = QTableWidgetItem(status)
    it.setForeground(QColor(status_color(status)))
    f = it.font()
    f.setBold(True)
    it.setFont(f)
    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return it


def make_table(headers: list[str], stretch_last: bool = True) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setAlternatingRowColors(True)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(stretch_last)
    return t


def fill_table(table: QTableWidget, rows: list[list[Any]], status_cols: tuple[int, ...] = ()) -> None:
    table.setRowCount(0)
    for r, row in enumerate(rows):
        table.insertRow(r)
        for c, val in enumerate(row):
            text = "" if val is None else str(val)
            item = status_item(text) if c in status_cols else QTableWidgetItem(text)
            table.setItem(r, c, item)
    table.resizeColumnsToContents()


def hbox(*widgets, stretch_end: bool = False) -> QHBoxLayout:
    lay = QHBoxLayout()
    for w in widgets:
        if w is None:
            lay.addStretch(1)
        else:
            lay.addWidget(w)
    if stretch_end:
        lay.addStretch(1)
    return lay


# --------------------------------------------------------------------------- generic form dialog


@dataclass
class FieldSpec:
    key: str
    label: str
    kind: str = "text"  # text, int, float, bool, choice, multiline, list
    choices: Optional[list[str]] = None
    required: bool = False
    tooltip: str = ""


class FormDialog(QDialog):
    """Simple data-entry dialog generated from field specs. Empty numeric fields -> None."""

    def __init__(self, title: str, fields: list[FieldSpec], values: Optional[dict[str, Any]] = None,
                 parent: Optional[QWidget] = None, note: str = "",
                 validator: Optional[Callable[[dict[str, Any]], Optional[str]]] = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        self.fields = fields
        self.validator = validator
        self.widgets: dict[str, QWidget] = {}
        values = values or {}
        lay = QVBoxLayout(self)
        if note:
            n = QLabel(note)
            n.setWordWrap(True)
            n.setObjectName("Banner")
            lay.addWidget(n)
        form = QFormLayout()
        for f in fields:
            v = values.get(f.key)
            if f.kind == "bool":
                w = QCheckBox()
                w.setChecked(bool(v))
            elif f.kind == "choice":
                w = QComboBox()
                w.addItems(f.choices or [])
                w.setEditable(False)
                if v is not None:
                    w.setCurrentText(str(v))
            elif f.kind == "multiline":
                w = QPlainTextEdit()
                w.setPlainText("" if v is None else str(v))
                w.setMinimumHeight(70)
            else:
                w = QLineEdit()
                if f.kind == "list" and isinstance(v, (list, tuple)):
                    w.setText(", ".join(str(x) for x in v))
                else:
                    w.setText("" if v is None else str(v))
            if f.tooltip:
                w.setToolTip(f.tooltip)
            self.widgets[f.key] = w
            form.addRow(f.label + (" *" if f.required else ""), w)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.result_values: dict[str, Any] = {}

    def _accept(self) -> None:
        out: dict[str, Any] = {}
        for f in self.fields:
            w = self.widgets[f.key]
            try:
                if f.kind == "bool":
                    out[f.key] = w.isChecked()  # type: ignore[attr-defined]
                    continue
                if f.kind == "choice":
                    out[f.key] = w.currentText()  # type: ignore[attr-defined]
                    continue
                text = (w.toPlainText() if f.kind == "multiline" else w.text()).strip()  # type: ignore[attr-defined]
                if f.required and not text:
                    raise ValueError(f"'{f.label}' is required")
                if f.kind == "int":
                    out[f.key] = int(text) if text else None
                elif f.kind == "float":
                    out[f.key] = float(text) if text else None
                elif f.kind == "list":
                    out[f.key] = [x.strip().upper() for x in text.split(",") if x.strip()]
                else:
                    out[f.key] = text
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid value", f"{f.label}: {exc}")
                return
        if self.validator:
            err = self.validator(out)
            if err:
                QMessageBox.warning(self, "Invalid data", err)
                return
        self.result_values = out
        self.accept()
