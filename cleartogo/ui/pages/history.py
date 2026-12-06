"""Assessment history (audit trail)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from ..widgets import fill_table, hbox, make_table, page_header


class HistoryPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("Assessment History",
                                  "Every assessment is stored with its inputs (raw METAR/TAF/NOTAM), rules applied "
                                  "and the full report."))
        self.btn_export = QPushButton("Export HTML…")
        self.btn_export.clicked.connect(self._export)
        self.btn_delete = QPushButton("Delete")
        self.btn_delete.setObjectName("Danger")
        self.btn_delete.clicked.connect(self._delete)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.clicked.connect(self.refresh)
        lay.addLayout(hbox(None, self.btn_refresh, self.btn_export, self.btn_delete))
        split = QSplitter(Qt.Orientation.Vertical)
        self.table = make_table(["#", "Created (UTC)", "Flight", "Date", "Route", "Alternates", "Type", "Overall",
                                 "Implemented checks", "Demo", "Engine"])
        self.table.itemSelectionChanged.connect(self._show_selected)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.anchorClicked.connect(lambda url: self.browser.scrollToAnchor(url.fragment()))
        split.addWidget(self.table)
        split.addWidget(self.browser)
        split.setSizes([300, 600])
        lay.addWidget(split, 1)

    def refresh(self) -> None:
        rows = self.services.repo.list_assessments(1000)
        fill_table(self.table, [[r["id"], f"{r['created_at']:%d %b %Y %H:%M}", r["flight_number"], r["flight_date"],
                                 r["route"], r["alternates"], r["aircraft_type"], r["overall"], r["implemented"],
                                 "DEMO" if r["demo"] else "", r["engine"]] for r in rows], status_cols=(7, 8))

    def _selected_id(self):
        row = self.table.currentRow()
        if row < 0 or self.table.item(row, 0) is None:
            return None
        return int(self.table.item(row, 0).text())

    def _show_selected(self) -> None:
        aid = self._selected_id()
        if aid is not None:
            self.browser.setHtml(self.services.repo.get_assessment_html(aid))

    def open_assessment(self, aid: int) -> None:
        self.refresh()
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).text() == str(aid):
                self.table.selectRow(r)
                return

    def _export(self) -> None:
        aid = self._selected_id()
        if aid is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export report", f"assessment_{aid}.html", "HTML (*.html)")
        if path:
            Path(path).write_text(self.services.repo.get_assessment_html(aid), encoding="utf-8")
            self.main.status(f"Exported to {path}")

    def _delete(self) -> None:
        aid = self._selected_id()
        if aid is None:
            return
        if QMessageBox.question(self, "Delete assessment",
                                f"Permanently delete assessment #{aid} and its stored inputs?") \
                == QMessageBox.StandardButton.Yes:
            self.services.repo.delete_assessment(aid)
            self.browser.clear()
            self.refresh()


class ReportDialog(QDialog):
    def __init__(self, html: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Assessment report")
        self.resize(1000, 800)
        lay = QVBoxLayout(self)
        b = QTextBrowser()
        b.setHtml(html)
        lay.addWidget(b)
