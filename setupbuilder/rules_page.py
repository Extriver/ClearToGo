"""'ClearToGo rules' tab: build an airline's ClearToGo OM-A rules file from its OM-A (operator 2026-12-11).

Left: the steps (airline, fleet, then every rule with its status). Middle: the form of the selected step. Right: the
airline's OM-A PDF - search it, read the page, 'Use this page' records the page for the rule. Values are typed by the
dispatcher; nothing is read from the PDF into the form."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import ctg_rules as cr

STATUS_MARK = {"empty": ("○", "#9aa5b4"), "partial": ("◐", "#b7791f"), "filled": ("●", "#1363df"),
               "checked": ("✓", "#1e7d46")}
FLEET_COLS = [("family", "Family (OM-A key)"), ("code", "ICAO type"), ("name", "Name"),
              ("engine_count", "Engines"), ("approach_category", "Approach cat."),
              ("min_runway_width_m", "Min runway width (m)"), ("registrations", "Registrations (comma separated)")]


def _lbl(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lab


def _btn(text: str, fn=None, name: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if fn:
        b.clicked.connect(fn)
    return b


class PdfViewer(QWidget):
    """The airline's OM-A: search, page image, zoom. Read only."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.path = ""
        self.page_no = 0
        self.zoom = 1.3
        self.fit = True  # zoom to the width of the panel until the dispatcher zooms by hand
        self.hits: list[str] = []
        self._text: list[str] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        docs = QHBoxLayout()
        docs.addWidget(_lbl("Document:", "Muted"))
        self.doc_pick = QComboBox()
        self.doc_pick.currentIndexChanged.connect(lambda _i: self.open(self.doc_pick.currentData() or ""))
        docs.addWidget(self.doc_pick, 1)
        lay.addLayout(docs)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the OM-A (e.g. tailwind, RFFS, 10.1.5.4)")
        self.search.returnPressed.connect(self.run_search)
        top.addWidget(self.search, 1)
        top.addWidget(_btn("Search", self.run_search))
        lay.addLayout(top)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(4)
        chip_row = QWidget()
        chip_row.setLayout(self.chips)
        lay.addWidget(chip_row)
        self.results = QListWidget()
        self.results.setMaximumHeight(130)
        self.results.hide()
        self.results.itemClicked.connect(lambda it: self.show_page(it.data(Qt.ItemDataRole.UserRole)))
        lay.addWidget(self.results)
        nav = QHBoxLayout()
        nav.addWidget(_btn("‹", lambda: self.show_page(self.page_no - 1)))
        self.page_in = QLineEdit()
        self.page_in.setFixedWidth(60)
        self.page_in.returnPressed.connect(self._goto)
        nav.addWidget(self.page_in)
        self.of = _lbl("", "Muted")
        nav.addWidget(self.of)
        nav.addWidget(_btn("›", lambda: self.show_page(self.page_no + 1)))
        nav.addStretch(1)
        nav.addWidget(_btn("Fit", self._fit))
        nav.addWidget(_btn("−", lambda: self._zoom(1 / 1.2)))
        nav.addWidget(_btn("+", lambda: self._zoom(1.2)))
        self.use_page = _btn("Use this page", name="Primary")
        self.use_page.setToolTip("Record this PDF page as the OM-A page of the rule you are entering.")
        nav.addWidget(self.use_page)
        lay.addLayout(nav)
        self.image = QLabel("Choose the airline's OM-A PDF in step 1.")
        self.image.setStyleSheet("background: #e9edf3; color: #5b6b7f; padding: 12px;")
        self.image.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.image.setObjectName("Muted")
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.image)
        self.scroll.setStyleSheet("QScrollArea { background: #e9edf3; border: 1px solid #dfe5ee; border-radius: 6px; }")
        lay.addWidget(self.scroll, 1)

    @property
    def current_name(self) -> str:
        return self.doc_pick.currentText() if self.doc_pick.count() else "OM-A"

    def set_documents(self, docs: list[tuple[str, str]], show: str = "") -> None:
        """The documents of the project (name, path); keeps the one shown unless ``show`` names another."""
        want = show or self.current_name
        self.doc_pick.blockSignals(True)
        self.doc_pick.clear()
        for name, path in docs:
            self.doc_pick.addItem(name, path)
        i = self.doc_pick.findText(want)
        self.doc_pick.setCurrentIndex(max(i, 0))
        self.doc_pick.blockSignals(False)
        self.open(self.doc_pick.currentData() or "")

    def select(self, name: str) -> bool:
        i = self.doc_pick.findText(name)
        if i < 0:
            return False
        self.doc_pick.setCurrentIndex(i)
        return True

    def open(self, path: str) -> str:
        """Open the PDF ('' = close). Returns a problem text, or ''."""
        if path == self.path and self.doc is not None:
            return ""
        self.doc, self.path, self._text = None, path, []
        self.results.clear()
        self.results.hide()
        if not path:
            self.image.setPixmap(QPixmap())
            self.image.setText("Choose the airline's OM-A PDF in step 1.")
            self.of.setText("")
            self.page_in.setText("")
            self.search.setText("")
            return ""
        try:
            import pymupdf
            self.doc = pymupdf.open(path)
            if not self.doc.is_pdf:
                raise ValueError("not a PDF document")
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self.doc = None
            self.image.setText(f"The OM-A cannot be opened: {exc}")
            return str(exc)
        self.show_page(0)
        return ""

    def set_chips(self, words: list[str]) -> None:
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.chips.addWidget(_lbl("Look for:", "Muted"))
        for w in words:
            b = _btn(w, lambda _=False, t=w: (self.search.setText(t), self.run_search()))
            b.setStyleSheet("QPushButton { padding: 3px 9px; border-radius: 10px; font-size: 9pt; }")
            self.chips.addWidget(b)
        self.chips.addStretch(1)

    def _page_text(self, i: int) -> str:
        if not self._text:
            from PySide6.QtWidgets import QApplication
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._text = [p.get_text("text") or "" for p in self.doc]
            finally:
                QApplication.restoreOverrideCursor()
        return self._text[i]

    def run_search(self) -> None:
        self.results.clear()
        q = self.search.text().strip()
        self.results.setVisible(bool(self.doc and q))
        if not self.doc or not q:
            return
        ql = q.lower()
        n = 0
        for i in range(len(self.doc)):
            text = self._page_text(i)
            at = text.lower().find(ql)
            if at < 0:
                continue
            snippet = " ".join(text[max(0, at - 40): at + 80].split())
            it = QListWidgetItem(f"p.{i + 1}   …{snippet}…")
            it.setData(Qt.ItemDataRole.UserRole, i)
            self.results.addItem(it)
            n += 1
            if n >= 200:
                break
        if n == 0:
            self.results.addItem("Not found in the text. Tables printed as pictures cannot be searched - "
                                 "page through the chapter.")

    def show_page(self, i: Any) -> None:
        if self.doc is None or not isinstance(i, int):
            return
        i = max(0, min(i, len(self.doc) - 1))
        self.page_no = i
        page = self.doc[i]
        import pymupdf
        if self.fit and page.rect.width:
            self.zoom = max(0.5, min(4.0, (self.scroll.viewport().width() - 24) / page.rect.width))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(self.zoom, self.zoom))
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
        pm = QPixmap.fromImage(img.copy())
        q = self.search.text().strip()
        if q:
            from PySide6.QtGui import QPainter
            painter = QPainter(pm)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 214, 0, 90))
            for r in page.search_for(q):
                painter.drawRect(int(r.x0 * self.zoom), int(r.y0 * self.zoom), int(r.width * self.zoom),
                                 int(r.height * self.zoom))
            painter.end()
        self.image.setPixmap(pm)
        self.page_in.setText(str(i + 1))
        self.of.setText(f"of {len(self.doc)}")

    def _goto(self) -> None:
        t = self.page_in.text().strip()
        if t.isdigit():
            self.show_page(int(t) - 1)

    def _zoom(self, f: float) -> None:
        self.fit = False
        self.zoom = max(0.5, min(4.0, self.zoom * f))
        self.show_page(self.page_no)

    def _fit(self) -> None:
        self.fit = True
        self.show_page(self.page_no)

    def resizeEvent(self, ev) -> None:  # noqa: N802 - keep the page at the panel width
        super().resizeEvent(ev)
        if self.fit and self.doc is not None:
            if not hasattr(self, "_refit"):
                self._refit = QTimer(self)
                self._refit.setSingleShot(True)
                self._refit.setInterval(150)
                self._refit.timeout.connect(lambda: self.show_page(self.page_no))
            self._refit.start()


class RulesPage(QWidget):
    """One airline project at a time."""

    def __init__(self, store=None, folder: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.store = store
        self.folder = folder or cr.PROJECTS
        self.project: Optional[dict] = None
        self.current = ""  # "setup" / "fleet" / rule ID
        self._loading = False
        self._fields: dict[tuple, tuple[QWidget, dict]] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        head = QHBoxLayout()
        head.addWidget(_lbl("ClearToGo rules", "H1"))
        head.addSpacing(16)
        self.pick = QComboBox()
        self.pick.setMinimumWidth(230)
        self.pick.currentIndexChanged.connect(self._pick)
        head.addWidget(self.pick)
        head.addWidget(_btn("New airline…", self.new_project))
        head.addWidget(_btn("Open a rules file…", self.open_pack))
        self.delete_btn = _btn("Delete airline…", self.delete_project)
        head.addWidget(self.delete_btn)
        head.addSpacing(16)
        head.addWidget(_btn("Export data sheet…", self.export_sheet))
        head.addWidget(_btn("Import data sheet…", self.import_sheet))
        head.addStretch(1)
        self.progress = _lbl("", "Muted")
        head.addWidget(self.progress)
        self.export_btn = _btn("Export rules file…", self.export, name="Primary")
        head.addWidget(self.export_btn)
        root.addLayout(head)
        intro = _lbl("Build the OM-A rules file an airline imports in ClearToGo (Settings › OM-A rules). Open their OM-A "
                     "on the right, go through each step and type the values as written in their manual. Every rule "
                     "arrives in ClearToGo as DRAFT, to be verified by the airline. Projects are saved on this "
                     "computer only (they hold the airline's confidential OM-A values).", "Muted", wrap=True)
        root.addWidget(intro)
        exrow = QHBoxLayout()
        exrow.addWidget(_lbl("Example airline (shown next to each rule, never exported):", "Muted"))
        self.example_pick = QComboBox()
        self.example_pick.setMinimumWidth(200)
        self.example_pick.currentIndexChanged.connect(self._example_changed)
        exrow.addWidget(self.example_pick)
        exrow.addStretch(1)
        root.addLayout(exrow)
        self.example: Optional[dict] = None
        split = QSplitter(Qt.Orientation.Horizontal)
        self.steps = QListWidget()
        self.steps.setObjectName("Airlines")
        self.steps.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.steps.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.steps.currentItemChanged.connect(lambda cur, _p: self._show(cur))
        left = QFrame()
        left.setObjectName("Panel")
        ll = QVBoxLayout(left)
        ll.addWidget(_lbl("STEPS", "SideTitle"))
        ll.addWidget(self.steps, 1)
        self.legend = _lbl("○ empty   ◐ started   ● filled   ✓ checked", "Muted")
        ll.addWidget(self.legend)
        split.addWidget(left)
        mid = QFrame()
        mid.setObjectName("Panel")
        ml = QVBoxLayout(mid)
        self.editor_scroll = QScrollArea()
        self.editor_scroll.setWidgetResizable(True)
        self.editor_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.editor_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.editor_scroll.setStyleSheet("QScrollArea { background: white; border: none; }")
        ml.addWidget(self.editor_scroll)
        split.addWidget(mid)
        right = QFrame()
        right.setObjectName("Panel")
        rl = QVBoxLayout(right)
        self.pdf = PdfViewer()
        self.pdf.use_page.clicked.connect(self._use_page)
        rl.addWidget(self.pdf)
        split.addWidget(right)
        split.setSizes([300, 600, 560])
        root.addWidget(split, 1)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self.save)
        self.reload_projects()

    # ------------------------------------------------------------ projects

    def reload_projects(self, select: str = "") -> None:
        self._loading = True
        self.pick.clear()
        self.pick.addItem("— choose an airline —", None)
        self.example_pick.clear()
        self.example_pick.addItem("(none)", "")
        want = cr.settings(self.folder).get("example", "")
        for name, path in cr.list_projects(self.folder):
            self.pick.addItem(name, str(path))
            self.example_pick.addItem(name, name)
        self.example_pick.setCurrentIndex(max(0, self.example_pick.findData(want)))
        self._loading = False
        i = self.pick.findText(select) if select else -1
        self.pick.setCurrentIndex(max(i, 0))
        if i < 0:
            self._set_project(None)

    def _pick(self) -> None:
        if self._loading:
            return
        path = self.pick.currentData()
        if not path:
            self._set_project(None)
            return
        try:
            self._set_project(cr.load(Path(path)))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "ClearToGo rules", f"The project cannot be opened: {exc}")
            self._set_project(None)

    def _ask_airline(self, default: str = "") -> str:
        names = sorted({c.name for c in self.store.customers()}) if self.store is not None else []  # no key list here
        if names:
            name, ok = QInputDialog.getItem(self, "New airline", "Airline (from your license record, or type a new "
                                            "name):", names, names.index(default) if default in names else 0, True)
        else:
            name, ok = QInputDialog.getText(self, "New airline", "Airline name:", text=default)
        name = (name or "").strip()
        if not ok or not name:
            return ""
        if cr.project_path(name, self.folder).exists():
            QMessageBox.information(self, "ClearToGo rules", f"There is already a project for {name}: it is opened.")
        return name

    def new_project(self, name: str = "") -> None:
        name = name or self._ask_airline()
        if not name:
            return
        path = cr.project_path(name, self.folder)
        if not path.exists():
            cr.save(cr.new_project(name), self.folder)
        self.reload_projects(select=cr.load(path)["airline"])

    def open_pack(self, path: str = "", name: str = "") -> None:
        """Start a project from an existing ClearToGo rules file (e.g. to update it for a new OM-A revision)."""
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open a ClearToGo rules file", "", "Rules file (*.json)")
            if not path:
                return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            name = name or self._ask_airline()
            if not name:
                return
            project = cr.project_from_pack(data, name)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "ClearToGo rules", f"Nothing was opened: {exc}")
            return
        target = cr.project_path(name, self.folder)
        if target.exists() and QMessageBox.question(
                self, "ClearToGo rules", f"Replace the existing project of {name} with the values of this file?") \
                != QMessageBox.StandardButton.Yes:
            return
        cr.save(project, self.folder)
        self.reload_projects(select=name)
        QMessageBox.information(self, "ClearToGo rules", "The values of the file are in the project. Every rule is "
                                "marked 'not checked': go through each one against the OM-A before exporting.")

    def _example_changed(self) -> None:
        if self._loading:
            return
        data = cr.settings(self.folder)
        data["example"] = self.example_pick.currentData() or ""
        cr.save_settings(data, self.folder)
        self._set_project(self.project, keep=self.current)

    def delete_project(self, confirm: bool = True) -> bool:
        if self.project is None:
            return False
        name = self.project["airline"]
        if confirm and QMessageBox.question(
                self, "Delete airline",
                f"Delete the project of {name}?\n\nEverything entered for {name} in this tab is removed from the "
                "list (the file is moved to the 'deleted' folder in rules-projects). Their license keys and the PDFs "
                "are not touched.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        self._save_timer.stop()
        self.project = None  # nothing may save it again
        try:
            cr.delete_project(name, self.folder)
        except OSError as exc:
            QMessageBox.warning(self, "Delete airline", f"Not deleted: {exc}")
            return False
        self.reload_projects()
        return True

    def _title_row(self, title: str, what: str, clean) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(_lbl(title, "H2", wrap=True), 1)
        b = _btn("Clean", lambda: self.clean_step(what, clean))
        b.setToolTip(f"Empty this page: {what}.")
        row.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def clean_step(self, what: str, clean, confirm: bool = True) -> bool:
        if self.project is None:
            return False
        if confirm and QMessageBox.question(
                self, "Clean this page", f"Empty this page?\n\nThis removes {what}.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        clean(self.project)
        self.save()
        self._set_project(self.project, keep=self.current)
        return True

    def _set_project(self, project: Optional[dict], keep: str = "") -> None:
        self.project = project
        self.example = cr.example_project(self.folder, exclude=project["airline"]) if project else None
        self.pdf.set_documents(self._docs(), show="OM-A")
        if project is None:
            self.pdf.set_chips([])
        self._fill_steps(keep or "setup")

    def save(self) -> None:
        if self.project:
            cr.save(self.project, self.folder)

    def _changed(self) -> None:
        if not self._loading and self.project:
            self._save_timer.start()
            self._refresh_marks()

    # ------------------------------------------------------------ steps list

    def _fill_steps(self, select: str = "") -> None:
        self.steps.blockSignals(True)
        self.steps.clear()
        if self.project is None:
            self.steps.blockSignals(False)
            self._editor(_lbl("Choose an airline above, or click 'New airline…'.", "Muted", wrap=True))
            self.progress.setText("")
            self.export_btn.setEnabled(False)
            self.delete_btn.setEnabled(False)
            return
        self.export_btn.setEnabled(True)
        self.delete_btn.setEnabled(True)
        for key, text in (("setup", "1   Airline and OM-A"), ("fleet", "2   Fleet and registrations"),
                          ("reminders", "3   Reminders (other OM-A requirements)")):
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, key)
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            self.steps.addItem(it)
        last_cat = None
        ids = cr.rule_ids(self.project)
        cats: list[str] = []
        for rid in ids:
            c = cr.template_for(rid)[0]["cat"]
            if c not in cats:
                cats.append(c)
        for rid in sorted(ids, key=lambda r: cats.index(cr.template_for(r)[0]["cat"])):  # one group per category
            t, _fam = cr.template_for(rid)
            if t["cat"] != last_cat:
                head = QListWidgetItem(t["cat"].upper())
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                head.setForeground(QColor("#5b6b7f"))
                self.steps.addItem(head)
                last_cat = t["cat"]
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, rid)
            self.steps.addItem(it)
        self.steps.blockSignals(False)
        self._refresh_marks()
        for i in range(self.steps.count()):
            if self.steps.item(i).data(Qt.ItemDataRole.UserRole) == (select or "setup"):
                self.steps.setCurrentRow(i)
                break

    def _refresh_marks(self) -> None:
        if not self.project:
            return
        for i in range(self.steps.count()):
            it = self.steps.item(i)
            rid = it.data(Qt.ItemDataRole.UserRole)
            if not rid or rid in ("setup", "fleet", "reminders"):
                continue
            st = cr.rule_status(self.project, rid)
            mark, color = STATUS_MARK[st]
            opt = "   (optional)" if rid in cr.OPTIONAL else ""
            it.setText(f"{mark}   {cr.title_of(rid)}{opt}")
            it.setForeground(QColor(color if st != "empty" else "#16243a"))
            it.setToolTip(f"{cr.title_of(rid)}\n{rid} - {st}")
        done, total = cr.progress(self.project)
        self.progress.setText(f"{done} of {total} rules checked")

    def _show(self, item: Optional[QListWidgetItem]) -> None:
        self._save_timer.stop()
        self.save()
        key = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not key or self.project is None:
            return
        self.current = key
        if key == "setup":
            self._setup_editor()
        elif key == "fleet":
            self._fleet_editor()
        elif key == "reminders":
            self._reminders_editor()
        else:
            self._rule_editor(key)

    def _editor(self, w: QWidget) -> None:
        w.setObjectName("Editor")
        w.setStyleSheet("#Editor { background: white; }")
        old = self.editor_scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.editor_scroll.setWidget(w)

    # ------------------------------------------------------------ step 1

    def _setup_editor(self) -> None:
        p = self.project
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(self._title_row("Airline and OM-A", "the OM-A, document name, revision and other documents of "
                                      "this step (the airline name and the rules stay)", cr.clean_setup))
        form = QFormLayout()
        name = QLineEdit(p["airline"])
        name.setReadOnly(True)
        form.addRow("Airline", name)
        pdf_row = QHBoxLayout()
        self.pdf_path = QLineEdit(p.get("oma_pdf", ""))
        self.pdf_path.setReadOnly(True)
        pdf_row.addWidget(self.pdf_path, 1)
        pdf_row.addWidget(_btn("Choose…", self._choose_pdf))
        holder = QWidget()
        holder.setLayout(pdf_row)
        form.addRow("OM-A (PDF)", holder)
        title = QLineEdit(p.get("oma_title", ""))
        title.setPlaceholderText(f"e.g. {p['airline']} Operations Manual Part A")
        title.textChanged.connect(lambda t: (p.__setitem__("oma_title", t), self._changed()))
        form.addRow("Document name", title)
        rev = QLineEdit(p.get("revision", ""))
        rev.setPlaceholderText("e.g. 12 (used for every rule unless a rule has its own)")
        rev.textChanged.connect(lambda t: (p.__setitem__("revision", t), self._changed()))
        form.addRow("OM-A revision", rev)
        lay.addLayout(form)
        lay.addSpacing(10)
        lay.addWidget(_lbl("Other documents", "H2"))
        lay.addWidget(_lbl("Add the airline's Operations Specifications, the FCOM of each type, OM Part B pages or any "
                           "other PDF you read from. Any layout is fine (scanned pages too): you read them in the "
                           "viewer on the right and type the values - nothing needs converting.", "Muted", wrap=True))
        self.doc_list = QListWidget()
        self.doc_list.setMaximumHeight(130)
        self._fill_doc_list()
        lay.addWidget(self.doc_list)
        drow = QHBoxLayout()
        drow.addWidget(_btn("Add document…", self._add_doc))
        drow.addWidget(_btn("Remove selected", self._remove_doc))
        drow.addStretch(1)
        lay.addLayout(drow)
        lay.addWidget(_lbl("The PDFs stay where they are; the project only remembers where. They are never copied, "
                           "uploaded or read into the form: you read them and type the values.", "Muted", wrap=True))
        lay.addWidget(_lbl("Next: step 2, the airline's aircraft families and registrations (from the Operations "
                           "Specifications).", "Muted", wrap=True))
        lay.addSpacing(10)
        lay.addWidget(_lbl("Two ways to fill the rules", "H2"))
        how = _lbl(
            "<b>A. The airline fills a data sheet</b> (their OM-A never leaves them): click <b>Export data sheet…</b> "
            "and send the Excel file (they write their aircraft types in it themselves). When it comes back, click <b>Import data "
            "sheet…</b>: every value goes into its rule and every problem is listed. Then go through each rule below "
            "and tick 'I checked'.<br><br>"
            "<b>B. You read their OM-A</b>: choose the PDF above, then go through each rule. Every rule says what to "
            "find and where it usually is; the <b>Example</b> box shows how the example airline (chosen at the top) "
            "did it, with a button to open that page in its manual.<br><br>"
            "Either way, nothing is guessed: a value the OM-A does not give stays empty and ClearToGo shows "
            "'insufficient data' for the checks that need it.", wrap=True)
        how.setTextFormat(Qt.TextFormat.RichText)
        how.setStyleSheet("background:#eef3fb; border-radius:6px; padding:10px;")
        lay.addWidget(how)
        lay.addStretch(1)
        self._editor(w)
        self.pdf.set_chips(["operations specifications", "contents"])
        self._own_doc("")

    def _docs(self) -> list[tuple[str, str]]:
        if not self.project:
            return []
        out = [("OM-A", self.project.get("oma_pdf", ""))] if self.project.get("oma_pdf") else []
        out += [(d["name"], d["path"]) for d in self.project.get("documents", []) if d.get("path")]
        ex = self.example
        if ex:
            if ex.get("oma_pdf"):
                out.append((self._ex_doc("OM-A"), ex["oma_pdf"]))
            out += [(self._ex_doc(d["name"]), d["path"]) for d in ex.get("documents", []) if d.get("path")]
        return out

    def _own_doc(self, name: str) -> None:
        """Show the airline's own document for the step (its OM-A if it has no such document)."""
        if name and self.pdf.select(name):
            return
        if self.pdf.current_name.startswith("Example: ") or name:
            self.pdf.select("OM-A")

    def _ex_doc(self, name: str) -> str:
        return f"Example: {self.example['airline']} {name}"

    def _fill_doc_list(self) -> None:
        self.doc_list.clear()
        for d in self.project.get("documents", []):
            it = QListWidgetItem(f"{d['name']}   —   {d['path']}")
            it.setData(Qt.ItemDataRole.UserRole, d["name"])
            self.doc_list.addItem(it)
        if not self.project.get("documents"):
            self.doc_list.addItem("(none yet)")

    def _add_doc(self, path: str = "", name: str = "") -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Add a document", "", "PDF (*.pdf)")
            if not path:
                return
        if not name:
            choices = (["Operations Specifications"] + [f"FCOM {f}" for f in cr.families(self.project)]
                       + ["FCOM", "OM Part B", "Other"])
            name, ok = QInputDialog.getItem(self, "Add a document", "What is this document? (you can type a name)",
                                            choices, 0, True)
            name = (name or "").strip()
            if not ok or not name:
                return
        if name == "OM-A" or any(d["name"] == name for d in self.project.get("documents", [])):
            QMessageBox.warning(self, "ClearToGo rules", f"There is already a document named '{name}'.")
            return
        problem = self.pdf.open(path)
        if problem:
            QMessageBox.warning(self, "ClearToGo rules", f"This PDF cannot be opened: {problem}")
            self.pdf.set_documents(self._docs())
            return
        self.project.setdefault("documents", []).append({"name": name, "path": path})
        self._fill_doc_list()
        self.pdf.set_documents(self._docs(), show=name)
        self._changed()

    def _remove_doc(self) -> None:
        it = self.doc_list.currentItem()
        name = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not name:
            return
        self.project["documents"] = [d for d in self.project.get("documents", []) if d["name"] != name]
        self._fill_doc_list()
        self.pdf.set_documents(self._docs())
        self._changed()

    def _choose_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "The airline's OM-A", "", "PDF (*.pdf)")
        if not path:
            return
        problem = self.pdf.open(path)
        if problem:
            QMessageBox.warning(self, "ClearToGo rules", f"This PDF cannot be opened: {problem}")
            self.pdf.set_documents(self._docs())
            return
        self.project["oma_pdf"] = path
        self.pdf_path.setText(path)
        self.pdf.set_documents(self._docs(), show="OM-A")
        self._changed()

    # ------------------------------------------------------------ step 2

    def _fleet_editor(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(self._title_row("Fleet and registrations", "every aircraft family and registration of this step "
                                      "(values already entered in the rules stay and come back if a family is "
                                      "added again)", cr.clean_fleet))
        lay.addWidget(_lbl("One row per aircraft family as the OM-A tables name it (e.g. the column headings of the "
                           "crosswind table). ClearToGo lists these families in its type drop-downs and builds one "
                           "FCOM rule per family. Registrations: from the Ops Specs, separated by commas.", "Muted",
                           wrap=True))
        self.fleet = QTableWidget(0, len(FLEET_COLS))
        self.fleet.setHorizontalHeaderLabels([c[1] for c in FLEET_COLS])
        self.fleet.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.fleet.horizontalHeader().setStretchLastSection(True)
        self.fleet.verticalHeader().setVisible(False)
        self.fleet.setMinimumHeight(220)
        for f in self.project.get("fleet", []):
            self._fleet_row(f)
        for c, width in enumerate((120, 90, 150, 70, 100, 150)):
            self.fleet.setColumnWidth(c, width)
        self.fleet.itemChanged.connect(lambda _i: self._fleet_changed())
        lay.addWidget(self.fleet)
        row = QHBoxLayout()
        row.addWidget(_btn("Add family", lambda: (self._fleet_row({}), self._fleet_changed())))
        row.addWidget(_btn("Remove selected", self._fleet_remove))
        row.addStretch(1)
        lay.addLayout(row)
        self.fleet_msg = _lbl("", "Muted", wrap=True)
        lay.addWidget(self.fleet_msg)
        lay.addStretch(1)
        self._editor(w)
        self.pdf.set_chips(["operations specifications", "registration", "list of airplanes"])
        self._own_doc("Operations Specifications")

    def _fleet_row(self, f: dict) -> None:
        self.fleet.blockSignals(True)
        r = self.fleet.rowCount()
        self.fleet.insertRow(r)
        for c, (key, _t) in enumerate(FLEET_COLS):
            v = f.get(key, "")
            if key == "registrations":
                v = ", ".join(v or [])
            self.fleet.setItem(r, c, QTableWidgetItem("" if v is None else str(v)))
        self.fleet.blockSignals(False)

    def _fleet_remove(self) -> None:
        rows = sorted({i.row() for i in self.fleet.selectedIndexes()}, reverse=True)
        if rows and QMessageBox.question(self, "ClearToGo rules", "Remove the selected families? Values entered "
                                         "for them stay in the project and come back if the family is added "
                                         "again.") == QMessageBox.StandardButton.Yes:
            for r in rows:
                self.fleet.removeRow(r)
            self._fleet_changed()

    def _fleet_changed(self) -> None:
        fleet, msgs = [], []
        for r in range(self.fleet.rowCount()):
            cell = {k: (self.fleet.item(r, c).text().strip() if self.fleet.item(r, c) else "")
                    for c, (k, _t) in enumerate(FLEET_COLS)}
            f = {"family": cell["family"].upper(), "code": cell["code"].upper(), "name": cell["name"],
                 "approach_category": cell["approach_category"].upper(),
                 "registrations": [x.strip().upper() for x in cell["registrations"].replace(";", ",").split(",")
                                   if x.strip()]}
            for k in ("engine_count", "min_runway_width_m"):
                f[k] = int(cell[k]) if cell[k].isdigit() else None
                if cell[k] and not cell[k].isdigit():
                    msgs.append(f"Row {r + 1}: '{cell[k]}' is not a whole number.")
            if f["approach_category"] and f["approach_category"] not in ("A", "B", "C", "D"):
                msgs.append(f"Row {r + 1}: approach category must be A, B, C or D.")
            fleet.append(f)
        self.project["fleet"] = fleet
        self.fleet_msg.setText(" ".join(msgs))
        self._changed()
        self._fill_steps("fleet")

    # ------------------------------------------------------------ step 3: reminders

    REM_COLS = [("text", "Requirement (as the OM-A gives it)", 320), ("ref", "OM-A section, page", 120),
                ("airports", "Airports (ICAO)", 110), ("countries", "Countries", 100),
                ("roles", "Airport roles", 150), ("aircraft", "Aircraft types", 100), ("edto_only", "EDTO only", 70)]

    def _reminders_editor(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(self._title_row("Reminders (other OM-A requirements)", "every reminder of this step",
                                      cr.clean_reminders))
        how = _lbl(
            "OM-A requirements ClearToGo cannot check by itself, for example <i>'Airport XXXX: daylight operations "
            "only'</i> or <i>'EDTO flights: inform maintenance control before dispatch'</i>. On every flight they "
            "concern, ClearToGo shows the requirement as an item to check; the dispatcher must tick it before the "
            "flight is cleared.<br><br>"
            "<b>Where it applies</b> - leave a column empty for 'any':<br>"
            "&nbsp;• <b>Airports</b> / <b>Countries</b>: only at these airports / in these countries (country as written "
            "in the airport records).<br>"
            "&nbsp;• <b>Airport roles</b>: Departure, Destination, Destination alternate, Take-off alternate, "
            "En-route alternate, EDTO alternate.<br>"
            "&nbsp;• <b>Aircraft types</b>: the types of step 2. <b>EDTO only</b>: Yes = only on EDTO flights.<br>"
            "With no airport, country or role, the reminder concerns the whole flight and is shown once (on the "
            "departure).", wrap=True)
        how.setTextFormat(Qt.TextFormat.RichText)
        how.setStyleSheet("background:#eef3fb; border-radius:6px; padding:10px;")
        lay.addWidget(how)
        self.rem_table = QTableWidget(0, len(self.REM_COLS))
        self.rem_table.setHorizontalHeaderLabels([c[1] for c in self.REM_COLS])
        self.rem_table.horizontalHeader().setStretchLastSection(True)
        self.rem_table.verticalHeader().setVisible(False)
        self.rem_table.setWordWrap(True)
        self.rem_table.setMinimumHeight(260)
        for c, (_k, _t, width) in enumerate(self.REM_COLS):
            self.rem_table.setColumnWidth(c, width)
        self._rem_typed = []
        for rem in self.project.get("reminders", []):
            self._rem_row(cr.reminder_cells(rem))
        self.rem_table.itemChanged.connect(lambda _i: self._rem_changed())
        lay.addWidget(self.rem_table)
        row = QHBoxLayout()
        row.addWidget(_btn("Add reminder", lambda: (self._rem_row({}), self._rem_changed())))
        row.addWidget(_btn("Remove selected", self._rem_remove))
        row.addStretch(1)
        lay.addLayout(row)
        self.rem_msg = _lbl("", wrap=True)
        lay.addWidget(self.rem_msg)
        lay.addWidget(_lbl("Tip: select a reminder, open its page in the viewer and click 'Use this page'.", "Muted",
                           wrap=True))
        lay.addStretch(1)
        self._editor(w)
        self._rem_summary()
        self.pdf.set_chips(["only", "prohibited", "not permitted", "special airport", "must"])
        self._own_doc("")

    def _rem_row(self, cells: dict) -> None:
        self.rem_table.blockSignals(True)
        r = self.rem_table.rowCount()
        self.rem_table.insertRow(r)
        for c, (k, _t, _w) in enumerate(self.REM_COLS):
            self.rem_table.setItem(r, c, QTableWidgetItem(str(cells.get(k, ""))))
        self.rem_table.blockSignals(False)

    def _rem_remove(self) -> None:
        rows = sorted({i.row() for i in self.rem_table.selectedIndexes()}, reverse=True)
        if rows and QMessageBox.question(self, "ClearToGo rules", "Remove the selected reminders?") \
                == QMessageBox.StandardButton.Yes:
            for r in rows:
                self.rem_table.removeRow(r)
            self._rem_changed()

    def _rem_changed(self) -> None:
        rems, self._rem_typed = [], []
        for r in range(self.rem_table.rowCount()):
            cells = {k: (self.rem_table.item(r, c).text() if self.rem_table.item(r, c) else "")
                     for c, (k, _t, _w) in enumerate(self.REM_COLS)}
            rem, probs = cr.parse_reminder(cells)
            if any(str(v).strip() for v in cells.values()):  # an empty row is not a reminder
                rems.append(rem)
                self._rem_typed += [f"Reminder {len(rems)}: {p}" for p in probs]
        self.project["reminders"] = rems
        self._rem_summary()
        self._changed()

    def _rem_summary(self) -> None:
        rems = self.project.get("reminders", [])
        probs = list(dict.fromkeys(getattr(self, "_rem_typed", []) + cr.reminder_problems(self.project)))
        lines = [f"{i}. {cr.reminder_scope(r)}" for i, r in enumerate(rems, start=1)]
        text = "<br>".join(lines) or "No reminders yet."
        if probs:
            text += "<br><span style='color:#b42318'>" + "<br>".join(probs) + "</span>"
        self.rem_msg.setText(text)
        self.rem_msg.setTextFormat(Qt.TextFormat.RichText)

    # ------------------------------------------------------------ rules

    def _rule_editor(self, rid: str) -> None:
        t, fam = cr.template_for(rid)
        e = cr.entry(self.project, rid)
        spec = cr.expand(t["spec"], self.project, fam)
        self._loading = True
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(self._title_row(cr.title_of(rid) + ("   (optional)" if rid in cr.OPTIONAL else ""),
                                      "every value, section, page, revision, note and tick of this rule",
                                      lambda p, r=rid: cr.clean_rule(p, r)))
        lay.addWidget(_lbl(rid, "Muted"))
        guide = _lbl(t["guide"].replace("{FAM}", fam or ""), wrap=True)
        guide.setStyleSheet("background:#eef3fb; border-radius:6px; padding:8px;")
        lay.addWidget(guide)
        if cr.where(rid):
            lay.addWidget(_lbl("Where to look: " + cr.where(rid).replace("{FAM}", fam or ""), "Muted", wrap=True))
        self._example_box(lay, rid)
        ref = QHBoxLayout()
        self.r_section = QLineEdit(e.get("section", ""))
        self.r_section.setMinimumWidth(120)
        self.r_section.setPlaceholderText("OM-A section, e.g. 8.1.3.2")
        self.r_page = QLineEdit(str(e.get("page", "")))
        self.r_page.setPlaceholderText("Page")
        self.r_page.setFixedWidth(150)
        self.r_rev = QLineEdit(e.get("revision", ""))
        self.r_rev.setPlaceholderText(f"Rev. ({self.project.get('revision') or 'from step 1'})")
        self.r_rev.setFixedWidth(110)
        for wdg, key in ((self.r_section, "section"), (self.r_page, "page"), (self.r_rev, "revision")):
            wdg.textChanged.connect(lambda txt, k=key: self._set_meta(rid, k, txt))
        ref.addWidget(self.r_section, 1)
        ref.addWidget(self.r_page)
        ref.addWidget(self.r_rev)
        lay.addLayout(ref)
        go = _btn("Show this page", lambda: self._show_ref(rid))
        go.setVisible(bool(str(e.get("page", "")).strip()))
        self.r_page.textChanged.connect(lambda txt: go.setVisible(bool(txt.strip())))
        lay.addWidget(go, 0, Qt.AlignmentFlag.AlignLeft)
        self.not_in = QCheckBox("This OM-A does not give these values")
        self.not_in.setToolTip("Leave them empty: in ClearToGo the checks that need them show INSUFFICIENT DATA.")
        self.not_in.setChecked(bool(e.get("not_in_oma")))
        self.not_in.toggled.connect(lambda on: self._set_meta(rid, "not_in_oma", on))
        if t["spec"]:
            lay.addWidget(self.not_in)
        self._fields = {}
        if t.get("auto") == "registrations":
            regs = "; ".join(f"{f}: {', '.join(cr.registrations(self.project, f)) or '-'}"
                             for f in cr.families(self.project))
            lay.addWidget(_lbl(f"From step 2: {regs or 'no families yet'}", "Muted", wrap=True))
        elif not t["spec"]:
            lay.addWidget(_lbl("No values: only confirm where the OM-A says it.", "Muted", wrap=True))
        else:
            form = QFormLayout()
            form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
            for path, leaf in cr.leaves(spec):
                wdg = self._field(rid, path, leaf, cr.get_path(e.get("values", {}), path))
                unit = leaf.get("u", "")
                label = _lbl(cr.field_label(path) + (f"  ({unit})" if unit else ""), wrap=True)
                label.setMinimumWidth(160)
                label.setToolTip(leaf.get("note", ""))
                form.addRow(label, wdg)
            if not cr.leaves(spec):
                lay.addWidget(_lbl("Add the aircraft families in step 2 first.", "Muted"))
            lay.addLayout(form)
        self.r_msg = _lbl("", wrap=True)
        self.r_msg.setStyleSheet("color:#b42318;")
        lay.addWidget(self.r_msg)
        note = QLineEdit(e.get("note", ""))
        note.setPlaceholderText("Note for the airline (optional), e.g. 'table on p.355 is a picture'")
        note.textChanged.connect(lambda txt: self._set_meta(rid, "note", txt))
        lay.addWidget(note)
        bottom = QHBoxLayout()
        self.checked = QCheckBox("I checked these values against the OM-A")
        self.checked.setChecked(bool(e.get("checked")))
        self.checked.toggled.connect(lambda on: self._set_checked(rid, on))
        bottom.addWidget(self.checked)
        bottom.addStretch(1)
        bottom.addWidget(_btn("Next ›", self._next, name="Primary"))
        lay.addLayout(bottom)
        lay.addStretch(1)
        self._editor(w)
        self._loading = False
        self.pdf.set_chips(t["find"])
        if not self._show_ref(rid):
            self._own_doc(t.get("doc", "").replace("{FAM}", fam or ""))

    def _example_box(self, lay: QVBoxLayout, rid: str) -> None:
        ex = self.example
        got = cr.example_for(ex, rid) if ex else None
        if not got:
            return
        box = QFrame()
        box.setStyleSheet("QFrame { background:#fff8e6; border:1px solid #f0d68a; border-radius:6px; }"
                          "QLabel { background: transparent; border: none; }")
        bl = QVBoxLayout(box)
        bl.addWidget(_lbl(f"<b>Example - how {ex['airline']} entered it</b>", wrap=True))
        where = " · ".join(x for x in (f"Section {got['section']}" if got["section"] else "",
                                       f"page {got['page']}" if got["page"] else "",
                                       f"Rev {got['revision']}" if got["revision"] else "") if x)
        if where:
            bl.addWidget(_lbl(where, wrap=True))
        if got["not_in_oma"]:
            bl.addWidget(_lbl(f"Not given in {ex['airline']}'s OM-A (left empty).", wrap=True))
        lines = got["lines"]
        shown = "<br>".join(f"{a}: <b>{b}</b>" for a, b in lines[:14])
        if len(lines) > 14:
            shown += f"<br>… and {len(lines) - 14} more"
        if shown:
            vals = _lbl(shown, wrap=True)
            vals.setTextFormat(Qt.TextFormat.RichText)
            bl.addWidget(vals)
        if got["note"]:
            bl.addWidget(_lbl("Note: " + got["note"], "Muted", wrap=True))
        doc, page = cr.page_ref(got["page"])
        if page is not None and self.pdf.doc_pick.findText(self._ex_doc(doc)) >= 0:
            bl.addWidget(_btn(f"Show this in the {ex['airline']} {doc}",
                              lambda: self.show_example(rid)), 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(box)

    def show_example(self, rid: str) -> bool:
        """Open the example airline's manual at the page recorded for its matching rule."""
        got = cr.example_for(self.example, rid) if self.example else None
        if not got:
            return False
        doc, page = cr.page_ref(got["page"])
        if page is None or not self.pdf.select(self._ex_doc(doc)):
            return False
        m = re.search(r"\d+(?:\.\d+)+", got["section"]) if doc == "OM-A" else None
        self.pdf.search.setText(m.group(0) if m else "")  # highlighted where it is printed on the page
        self.pdf.results.hide()
        self.pdf.show_page(page - 1)
        return True

    def _show_ref(self, rid: str) -> bool:
        """Show the page recorded for the rule ('12' = OM-A page 12, 'FCOM XY10 p.40' = that document)."""
        doc, page = cr.page_ref(str((self.project["rules"].get(rid) or {}).get("page", "")))
        if page is None:
            return False
        if self.pdf.current_name != doc and not self.pdf.select(doc):
            return False
        self.pdf.show_page(page - 1)
        return True

    def _field(self, rid: str, path: tuple, leaf: dict, value: Any) -> QWidget:
        k = leaf["t"]
        if k in ("bool", "choice"):
            box = QComboBox()
            opts = ["", "Yes", "No"] if k == "bool" else [""] + leaf["choices"]
            box.addItems(opts)
            cur = ("Yes" if value else "No") if k == "bool" and value is not None else (value or "")
            box.setCurrentIndex(max(0, box.findText(str(cur))))
            box.currentTextChanged.connect(
                lambda txt: self._set_value(rid, path, leaf, None if not txt else
                                            (txt == "Yes" if k == "bool" else txt), box))
            wdg = box
        elif k == "rows":
            ed = QPlainTextEdit(cr.format_value(value, leaf))
            ed.setPlaceholderText("one per line: " + "; ".join(leaf["cols"]))
            ed.setFixedHeight(90)
            ed.textChanged.connect(lambda: self._typed(rid, path, leaf, ed.toPlainText(), ed))
            wdg = ed
        else:
            ed = QLineEdit(cr.format_value(value, leaf))
            hint = {"ints": " / ".join(leaf.get("labels", [])), "texts": ", ".join(leaf.get("choices") or [])}
            ed.setPlaceholderText(hint.get(k) or leaf.get("note", "") or cr.kind_hint(leaf))
            ed.textChanged.connect(lambda txt: self._typed(rid, path, leaf, txt, ed))
            wdg = ed
        wdg.setToolTip(leaf.get("note", ""))
        self._fields[path] = (wdg, leaf)
        return wdg

    def _typed(self, rid: str, path: tuple, leaf: dict, text: str, wdg: QWidget) -> None:
        try:
            v = cr.parse_value(text, leaf)
        except ValueError as exc:
            wdg.setStyleSheet("border: 1px solid #b42318;")
            self.r_msg.setText(f"{cr.field_label(path)}: {exc}")
            return
        wdg.setStyleSheet("")
        self.r_msg.setText("")
        self._set_value(rid, path, leaf, v, wdg)

    def _set_value(self, rid: str, path: tuple, leaf: dict, v: Any, wdg: QWidget) -> None:
        if self._loading:
            return
        e = cr.entry(self.project, rid)
        cr.set_path(e.setdefault("values", {}), path, v)
        self._uncheck(rid)
        self._changed()

    def _set_meta(self, rid: str, key: str, v: Any) -> None:
        if self._loading:
            return
        cr.entry(self.project, rid)[key] = v
        if key in ("page", "not_in_oma", "section"):
            self._uncheck(rid)
        self._changed()

    def _uncheck(self, rid: str) -> None:
        e = cr.entry(self.project, rid)
        if e.get("checked"):
            e["checked"] = False
            self.checked.blockSignals(True)
            self.checked.setChecked(False)
            self.checked.blockSignals(False)

    def _set_checked(self, rid: str, on: bool) -> None:
        if self._loading:
            return
        e = cr.entry(self.project, rid)
        e["checked"] = on
        if on:
            missing = cr.problems(self.project, rid)
            if missing:
                e["checked"] = False
                self.checked.blockSignals(True)
                self.checked.setChecked(False)
                self.checked.blockSignals(False)
                self.r_msg.setText("Not yet: " + " ".join(m.split(": ", 1)[-1] for m in missing))
                return
        self.r_msg.setText("")
        self._changed()

    def _use_page(self) -> None:
        if self.project is None or self.pdf.doc is None or self.current in ("", "setup", "fleet"):
            return
        if self.current == "reminders":
            row = self.rem_table.currentRow()
            if row < 0:
                QMessageBox.information(self, "ClearToGo rules", "Select the reminder the page belongs to first.")
                return
            sec = (self.rem_table.item(row, 1).text() if self.rem_table.item(row, 1) else "").split(", p.")[0]
            self.rem_table.setItem(row, 1, QTableWidgetItem(", ".join(x for x in (sec.strip(),
                                                                                  f"p.{self.pdf.page_no + 1}") if x)))
            return
        n = self.pdf.page_no + 1
        name = self.pdf.current_name
        if name.startswith("Example: "):
            QMessageBox.information(self, "ClearToGo rules", "This page is from the example airline's manual. Choose "
                                    f"{self.project['airline']}'s own document above the page first.")
            return
        self.r_page.setText(str(n) if name == "OM-A" else f"{name} p.{n}")

    def _next(self) -> None:
        for i in range(self.steps.currentRow() + 1, self.steps.count()):
            if self.steps.item(i).flags() & Qt.ItemFlag.ItemIsSelectable:
                self.steps.setCurrentRow(i)
                return

    # ------------------------------------------------------------ data sheet

    def export_sheet(self, path: str = "", quiet: bool = False) -> Optional[Path]:
        if self.project is None:
            return None
        self.save()
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, "Export the data sheet for the airline",
                str(Path.home() / "Desktop" / f"{cr.slug(self.project['airline'])}-ClearToGo-data-sheet.xlsx"),
                "Excel (*.xlsx)")
            if not path:
                return None
        from . import ctg_sheet
        try:
            ctg_sheet.export_sheet(self.project, Path(path))
        except (OSError, ValueError) as exc:
            if not quiet:
                QMessageBox.warning(self, "Data sheet", f"Not saved: {exc}")
            return None
        if not quiet:
            QMessageBox.information(
                self, "Data sheet saved",
                f"Saved: {path}\n\nSend it to {self.project['airline']}. They fill in the white cells from their own "
                "OM-A, Ops Specs and FCOM (instructions on the first sheet, '1 Start') and send it back. Then click "
                "'Import data sheet…'.")
        return Path(path)

    def import_sheet(self, path: str = "", quiet: bool = False) -> Optional[dict]:
        if self.project is None:
            return None
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import the airline's data sheet", "", "Excel (*.xlsx)")
            if not path:
                return None
        from . import ctg_sheet
        self.save()
        backup = json.loads(json.dumps(self.project))
        try:
            res = ctg_sheet.import_sheet(self.project, Path(path))
        except (OSError, ValueError) as exc:
            self.project = backup
            if not quiet:
                QMessageBox.warning(self, "Data sheet", f"Nothing was imported: {exc}")
            return None
        self.save()
        self._set_project(self.project, keep="fleet")
        if not quiet:
            msg = (f"{res['values']} values in {res['rules']} rules, {res['families']} aircraft families, "
                   f"{res['registrations']} registrations, "
                   f"{res.get('reminders', 0)} reminders.\n\nEvery rule that changed is marked 'not checked': go "
                   "through each one before exporting the rules file.")
            if res["problems"]:
                more = f"\n… and {len(res['problems']) - 30} more." if len(res["problems"]) > 30 else ""
                msg += "\n\nNot imported - ask the airline to correct these:\n• " + "\n• ".join(
                    res["problems"][:30]) + more
            QMessageBox.information(self, "Data sheet imported", msg)
        return res

    # ------------------------------------------------------------ export

    def export(self, path: str = "", quiet: bool = False) -> Optional[Path]:
        if self.project is None:
            return None
        self.save()
        probs = cr.problems(self.project)
        if probs:
            more = f"\n… and {len(probs) - 25} more." if len(probs) > 25 else ""
            if not quiet:
                QMessageBox.warning(self, "Not ready to export", "Finish these first:\n\n• " +
                                    "\n• ".join(probs[:25]) + more)
            return None
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, "Export ClearToGo rules file",
                str(Path.home() / "Desktop" / f"{cr.slug(self.project['airline'])}-oma_rules.json"),
                "Rules file (*.json)")
            if not path:
                return None
        cr.write_pack(self.project, Path(path))
        if not quiet:
            QMessageBox.information(
                self, "Rules file exported",
                f"Saved: {path}\n\nSend it to {self.project['airline']} with their license key (it contains their "
                "OM-A values: only to them, never published). They import it in ClearToGo: Settings › OM-A rules › "
                "'Import OM-A rules...'. Every rule arrives as DRAFT; they verify each one in Operational Rules.")
        return Path(path)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(1300, 760)
