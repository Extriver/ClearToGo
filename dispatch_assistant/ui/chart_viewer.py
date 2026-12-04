"""Jeppesen chart viewer: shows the trip kit page of an approach (Dispatch Flow 'Chart' button, Approaches tab,
Approach Minima Database). Non-modal - the flight can be planned with the chart open. The trip kit PDFs are local
company-licensed files: only read here."""

from __future__ import annotations

import os
import re
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressDialog,
                               QPushButton, QScrollArea, QVBoxLayout)

from ..data.tripkit_charts import ChartPage, chart_index, find_chart, index_ready


def _ref_key(p: ChartPage):
    """Charts in Jeppesen order: 10-x airport pages, then 11- ILS, 12- RNAV ... (numbers compared as numbers)."""
    m = re.match(r"^(\d+)-(\d+)(.*)$", p.ref or "")
    return (int(m.group(1)), int(m.group(2)), m.group(3), p.page) if m else (999, 0, p.ref, p.page)


class ChartViewer(QDialog):
    def __init__(self, icao: str, pages: list[ChartPage], folder: str, select: Optional[ChartPage] = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{icao} - Jeppesen charts (trip kit)")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(900, 1000)
        self.folder = folder
        self.pages = sorted(pages, key=_ref_key)
        self.zoom = 1.0
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.combo = QComboBox()
        for p in self.pages:
            self.combo.addItem(p.label, p)
        self.combo.currentIndexChanged.connect(self.render)
        prev_b, next_b = QPushButton("<"), QPushButton(">")
        prev_b.setToolTip("Previous chart")
        next_b.setToolTip("Next chart")
        prev_b.clicked.connect(lambda: self._step(-1))
        next_b.clicked.connect(lambda: self._step(1))
        zin, zout, fit = QPushButton("Zoom +"), QPushButton("Zoom -"), QPushButton("Fit width")
        zin.clicked.connect(lambda: self._zoom(1.25))
        zout.clicked.connect(lambda: self._zoom(0.8))
        fit.clicked.connect(lambda: self._zoom(0))
        top.addWidget(QLabel("Chart"))
        top.addWidget(self.combo, 1)
        for w in (prev_b, next_b, zout, zin, fit):
            top.addWidget(w)
        lay.addLayout(top)
        self.area = QScrollArea()
        self.area.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.img = QLabel()
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.area.setWidget(self.img)
        lay.addWidget(self.area, 1)
        note = QLabel("Jeppesen Trip Kit on this PC - check the chart date against the current revision. "
                      "Licensed to the company.")
        note.setObjectName("Muted")
        lay.addWidget(note)
        if select is not None:
            i = next((k for k, p in enumerate(self.pages) if p.file == select.file and p.page == select.page), -1)
            if i >= 0:
                self.combo.setCurrentIndex(i)
        self.render()

    def current(self) -> Optional[ChartPage]:
        return self.combo.currentData()

    def _step(self, d: int) -> None:
        i = self.combo.currentIndex() + d
        if 0 <= i < self.combo.count():
            self.combo.setCurrentIndex(i)

    def _zoom(self, f: float) -> None:
        self.zoom = 1.0 if f == 0 else max(0.4, min(4.0, self.zoom * f))
        self.render()

    def render(self, *_a) -> None:
        p = self.current()
        if p is None:
            self.img.setText("No chart.")
            return
        try:
            import pymupdf
            with pymupdf.open(os.path.join(self.folder, p.file)) as doc:
                page = doc[p.page - 1]
                width = max(self.area.viewport().width() - 20, 400)
                dpi = max(40, min(400, int(72 * width / page.rect.width * self.zoom)))
                pix = page.get_pixmap(dpi=dpi)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            self.img.setPixmap(QPixmap.fromImage(img))
            self.img.resize(img.width(), img.height())
        except Exception as e:  # missing / damaged file
            self.img.setText(f"Chart page not available: {e}")
            self.img.adjustSize()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        if self.zoom == 1.0:
            self.render()


def airport_charts(parent, icao: str) -> tuple[list[ChartPage], str]:
    """Trip kit pages of an airport (builds the page index the first time, with a progress window)."""
    from ..config import tripkit_dir
    folder = str(tripkit_dir())
    if not any(f.lower().endswith(".pdf") for f in os.listdir(folder)):
        return [], folder
    if not index_ready(folder):
        dlg = QProgressDialog("Indexing the trip kit charts (first time only)...", "", 0, 0, parent)
        dlg.setCancelButton(None)
        dlg.setWindowTitle("Charts")
        dlg.setMinimumDuration(0)
        dlg.show()
        QApplication.processEvents()

        def prog(f, i, n):
            dlg.setRange(0, n)
            dlg.setValue(i)
            dlg.setLabelText(f"Indexing the trip kit charts (first time only)... {f}")
            QApplication.processEvents()
        idx = chart_index(folder, prog)
        dlg.close()
    else:
        idx = chart_index(folder)
    return idx.get(icao.upper(), []), folder


def show_chart(parent, icao: str, chart=None) -> Optional[ChartViewer]:
    """Open the chart viewer for ``icao`` at the page of ``chart`` (an ApproachChart, or None = first chart)."""
    pages, folder = airport_charts(parent, icao)
    if not pages:
        QMessageBox.information(parent, "Charts", f"No Jeppesen trip kit charts for {icao} on this PC.\n\n"
                                "Download the trip kit in Settings > Jeppesen Trip Kit.")
        return None
    sel = None
    if chart is not None:
        sel = find_chart(pages, chart.chart_ref, chart.remarks, chart.runway, chart.approach_type)
    viewer = ChartViewer(icao.upper(), pages, folder, sel, parent)
    viewer.show()
    if parent is not None:
        keep = parent.__dict__.setdefault("_chart_viewers", [])
        keep[:] = [v for v in keep if v.isVisible()] + [viewer]
    return viewer


__all__ = ["ChartViewer", "show_chart", "airport_charts"]
