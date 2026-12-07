"""OM-A document library: registration, text index and search."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.enums import RuleSourceType
from ..oma_page_dialog import PdfPageView
from ..widgets import FieldSpec, FormDialog, fill_table, hbox, make_table, page_header

DOC_FIELDS = [
    FieldSpec("title", "Document title", required=True),
    FieldSpec("revision", "Revision / amendment", required=True),
    FieldSpec("effective_date", "Effective date (YYYY-MM-DD)"),
    FieldSpec("notes", "Notes", "multiline"),
]


def _validate(v: dict):
    if v.get("effective_date"):
        try:
            date.fromisoformat(v["effective_date"])
        except ValueError:
            return "Effective date must be YYYY-MM-DD."
    return None


class OmaLibraryPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.docs = []
        self.results = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("OM-A Library",
                                  "Controlled copies of the OM-A, indexed by page, section and chapter revision. "
                                  "Tables embedded as images are flagged - always confirm against the page."))
        reg = QPushButton("Register OM-A document (PDF)…")
        reg.setObjectName("Primary")
        reg.clicked.connect(self._register)
        reindex = QPushButton("Re-index selected")
        reindex.clicked.connect(self._reindex)
        lay.addLayout(hbox(reg, reindex, None))

        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # ---- search tab
        st = QWidget()
        sl = QVBoxLayout(st)
        self.doc_combo = QComboBox()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search the OM-A text (e.g. 'alternate minima', 'RFFS', 'inexperienced')…")
        self.query.returnPressed.connect(self._search)
        go = QPushButton("Search")
        go.clicked.connect(self._search)
        self.page_no = QLineEdit()
        self.page_no.setPlaceholderText("PDF page")
        self.page_no.setMaximumWidth(80)
        self.page_no.returnPressed.connect(self._open_page_no)
        sl.addLayout(hbox(QLabel("Document"), self.doc_combo, self.query, go, QLabel("Go to page"), self.page_no))
        split = QSplitter(Qt.Orientation.Vertical)
        self.res_table = make_table(["Page", "Section", "Rev", "Date", "Images", "Text"])
        self.res_table.itemSelectionChanged.connect(self._show_result)
        self.page_view = QPlainTextEdit()  # extracted text (searchable / copyable)
        self.page_view.setReadOnly(True)
        self.page_image = PdfPageView()  # the original page (operator 2026-11-18: tables are images)
        self.page_info = QLabel("")
        self.page_info.setObjectName("Muted")
        self.page_info.setWordWrap(True)
        self.cur_page = (None, 0)
        prev_b, next_b = QPushButton("< Previous"), QPushButton("Next >")
        zin, zout = QPushButton("Zoom +"), QPushButton("Zoom -")
        prev_b.clicked.connect(lambda: self._show_page(self.cur_page[0], self.cur_page[1] - 1))
        next_b.clicked.connect(lambda: self._show_page(self.cur_page[0], self.cur_page[1] + 1))
        zin.clicked.connect(lambda: self.page_image.zoom_by(1.2))
        zout.clicked.connect(lambda: self.page_image.zoom_by(1 / 1.2))
        self.text_mode = QCheckBox("Extracted text")
        self.text_mode.setToolTip("Show the text extracted from the page (copy / search) instead of the page itself. "
                                  "Tables that are images are missing from the text.")
        self.text_mode.toggled.connect(lambda _b: self._show_page(*self.cur_page))
        pv = QWidget()
        pvl = QVBoxLayout(pv)
        pvl.setContentsMargins(0, 0, 0, 0)
        pvl.addWidget(self.page_info)
        pvl.addLayout(hbox(prev_b, next_b, None, self.text_mode, zout, zin))
        pvl.addWidget(self.page_image, 1)
        pvl.addWidget(self.page_view, 1)
        self.page_view.hide()
        split.addWidget(self.res_table)
        split.addWidget(pv)
        split.setSizes([260, 420])
        sl.addWidget(split, 1)
        tabs.addTab(st, "Search")

        # ---- documents / rules tab
        dt = QWidget()
        dl = QVBoxLayout(dt)
        g = QGroupBox("Registered documents")
        gl = QVBoxLayout(g)
        self.docs_table = make_table(["Title", "Revision", "Effective", "Imported (UTC)", "Status", "SHA-256",
                                      "Stored copy"])
        gl.addWidget(self.docs_table)
        dl.addWidget(g, 1)
        g2 = QGroupBox("OM-A rules in the rule base (verify in Operational Rules)")
        g2l = QVBoxLayout(g2)
        self.rules = make_table(["Rule ID", "Title", "Reference", "Revision", "Verification", "Page ref"])
        g2l.addWidget(self.rules)
        dl.addWidget(g2, 2)
        tabs.addTab(dt, "Documents && OM-A rules")

    # ------------------------------------------------------------------ data

    def refresh(self) -> None:
        self.docs = self.services.repo.list_oma_documents()
        fill_table(self.docs_table, [[d.title, d.revision, d.effective_date or "", f"{d.imported_at:%d %b %Y %H:%M}",
                                      d.status, d.sha256[:16] + "…", d.file_path] for d in self.docs])
        cur = self.doc_combo.currentData()
        self.doc_combo.clear()
        for d in self.docs:
            self.doc_combo.addItem(f"{d.title} (rev {d.revision})", d.id)
        if cur is not None:
            idx = self.doc_combo.findData(cur)
            if idx >= 0:
                self.doc_combo.setCurrentIndex(idx)
        rules = [r for r in self.services.repo.list_rules() if r.source_type == RuleSourceType.OMA]
        fill_table(self.rules, [[r.rule_id, r.title, r.reference, r.revision or "-", r.verification_status.value,
                                 r.notes] for r in rules])

    def _current_doc_id(self):
        return self.doc_combo.currentData()

    def _search(self) -> None:
        doc_id = self._current_doc_id()
        if doc_id is None:
            QMessageBox.information(self, "No document", "Register an OM-A document first.")
            return
        self.results = self.services.repo.search_oma(self.query.text(), doc_id)
        fill_table(self.res_table, [[r["page"], r["section"], r["revision"], r["date"],
                                     "yes" if r["has_images"] else "", r["snippet"]] for r in self.results])
        self.main.status(f"{len(self.results)} page(s) found.")

    def _show_result(self) -> None:
        row = self.res_table.currentRow()
        if 0 <= row < len(self.results):
            self._show_page(self._current_doc_id(), self.results[row]["page"])

    def _open_page_no(self) -> None:
        try:
            self._show_page(self._current_doc_id(), int(self.page_no.text()))
        except ValueError:
            pass

    def _show_page(self, doc_id, page_no: int) -> None:
        if doc_id is None or page_no < 1:
            return
        self.cur_page = (doc_id, page_no)
        doc = next((d for d in self.docs if d.id == doc_id), None)
        from ...config import oma_document_file
        pdf = oma_document_file(doc.file_path) if doc else None
        image = (not self.text_mode.isChecked() and pdf is not None and pdf.exists()
                 and self.page_image.open(pdf))
        if image:
            page_no = self.page_image.show_page(page_no)
            self.cur_page = (doc_id, page_no)
        self.page_image.setVisible(bool(image))
        self.page_view.setVisible(not image)
        p = self.services.repo.oma_page(doc_id, page_no)
        if p is None:
            self.page_info.setText(f"Page {page_no} not found.")
            self.page_view.clear()
            return
        warn = (" This page contains images - tables or figures may be missing from the extracted text; "
                "check the original PDF page.") if p["has_images"] and not image else ""
        if not image and not self.text_mode.isChecked():
            warn += " (Stored copy of the PDF not found - showing the extracted text.)"
        self.page_info.setText(f"PDF page {p['page']} · {p['section'] or '(no section)'} · chapter revision "
                               f"{p['revision'] or '?'} ({p['date'] or '?'}){warn}")
        self.page_view.setPlainText(p["text"])

    def _register(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select OM-A document", "", "PDF (*.pdf);;All files (*)")
        if not path:
            return
        d = FormDialog("Register OM-A document", DOC_FIELDS, {"title": Path(path).stem}, self, validator=_validate,
                       note="The file is copied into the library folder with its SHA-256 checksum and its text is "
                            "indexed for search.")
        if not d.exec():
            return
        v = d.result_values
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.services.repo.register_oma_document(
                Path(path), v["title"], v["revision"],
                date.fromisoformat(v["effective_date"]) if v["effective_date"] else None, v["notes"])
        except Exception as exc:  # noqa: BLE001 - show any extraction error to the user
            QMessageBox.warning(self, "Registration failed", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh()
        self.main.status("Document registered and indexed.")

    def _reindex(self) -> None:
        row = self.docs_table.currentRow()
        doc_id = self.docs[row].id if 0 <= row < len(self.docs) else self._current_doc_id()
        if doc_id is None:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            n = self.services.repo.index_oma_document(doc_id)
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh()
        self.main.status(f"Indexed {n} pages.")
