"""OM-A page viewer: shows the original PDF page (tables are often images, so the page itself is the source).

Opened from rule references, e.g. the [OM-A] links in the minima summary (operator 2026-11-18: "have the source in
front of me"). The page numbers come from each rule's notes ('PDF p.330-333').
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QVBoxLayout


def rule_pages(notes: str) -> list[int]:
    """'PDF p.330-333 (OM-A ...)' -> [330, 331, 332, 333]; 'PDF p.314-315, 342' -> [314, 315, 342]."""
    m = re.search(r"PDF p\.\s*([\d\s,\-]+)", notes or "")
    if not m:
        return []
    pages: list[int] = []
    for part in m.group(1).split(","):
        a, _, b = part.strip().partition("-")
        if a.strip().isdigit():
            lo = int(a)
            hi = int(b) if b.strip().isdigit() else lo
            pages.extend(range(lo, min(hi, lo + 30) + 1))
    return pages


def oma_pdf(repo) -> Optional[Path]:
    from ..config import oma_document_file
    """The OM-A PDF registered in the OM-A Library (stored copy), else a PDF in the library folder."""
    try:
        for d in repo.list_oma_documents():
            found = oma_document_file(d.file_path)
            if found:
                return found
    except Exception:  # noqa: BLE001 - no library yet
        pass
    from ..config import oma_library_dir
    pdfs = sorted(Path(oma_library_dir()).glob("*.pdf"))
    return pdfs[0] if pdfs else None


class PdfPageView(QScrollArea):
    """The original PDF page as an image (tables in the OM-A are often images - the page is the source)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.setWidget(self.label)
        self.doc = None
        self.path: Optional[Path] = None
        self.page = 0
        self.zoom = 1.0

    def open(self, pdf: Path) -> bool:
        if self.path == Path(pdf) and self.doc is not None:
            return True
        self.close_doc()
        try:
            import pymupdf
            self.doc = pymupdf.open(str(pdf))
            self.path = Path(pdf)
            return True
        except Exception:  # noqa: BLE001 - missing / unreadable file: caller shows the text instead
            self.doc, self.path = None, None
            return False

    @property
    def page_count(self) -> int:
        return self.doc.page_count if self.doc is not None else 0

    def show_page(self, page: int) -> int:
        if self.doc is None:
            return 0
        page = max(1, min(page, self.doc.page_count))
        self.page = page
        pix = self.doc[page - 1].get_pixmap(dpi=int(110 * self.zoom))
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        self.label.setPixmap(QPixmap.fromImage(img))
        return page

    def zoom_by(self, f: float) -> None:
        self.zoom = max(0.5, min(3.0, self.zoom * f))
        if self.page:
            self.show_page(self.page)

    def close_doc(self) -> None:
        if self.doc is not None:
            self.doc.close()
        self.doc, self.path = None, None


class OmaPageDialog(QDialog):
    def __init__(self, pdf: Path, pages: list[int], title: str, parent=None, find: str = ""):
        super().__init__(parent)
        import pymupdf
        self.doc = pymupdf.open(str(pdf))
        self.pages = pages or [1]
        self.page = self.pages[0]
        if find:  # open on the page of the rule's range that contains the table / text named in the link
            hit = next((pg for pg in self.pages if 1 <= pg <= self.doc.page_count
                        and find.lower() in self.doc[pg - 1].get_text().lower()), None)
            self.page = hit or self.page
        self.zoom = 1.0
        self.setWindowTitle(f"OM-A - {title}")
        self.resize(900, 1000)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.info = QLabel("")
        self.info.setObjectName("Muted")
        prev, nxt = QPushButton("< Previous"), QPushButton("Next >")
        zin, zout = QPushButton("Zoom +"), QPushButton("Zoom -")
        prev.clicked.connect(lambda: self.show_page(self.page - 1))
        nxt.clicked.connect(lambda: self.show_page(self.page + 1))
        zin.clicked.connect(lambda: self._zoom(1.2))
        zout.clicked.connect(lambda: self._zoom(1 / 1.2))
        for w in (prev, nxt):
            top.addWidget(w)
        top.addWidget(self.info, 1)
        for w in (zout, zin):
            top.addWidget(w)
        lay.addLayout(top)
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self.view)
        lay.addWidget(sa, 1)
        self.title = title
        self.show_page(self.page)

    def _zoom(self, f: float) -> None:
        self.zoom = max(0.5, min(3.0, self.zoom * f))
        self.show_page(self.page)

    def show_page(self, page: int) -> None:
        page = max(1, min(page, self.doc.page_count))
        self.page = page
        pix = self.doc[page - 1].get_pixmap(dpi=int(110 * self.zoom))
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        self.view.setPixmap(QPixmap.fromImage(img))
        ref = (f"rule pages {self.pages[0]}-{self.pages[-1]}" if len(self.pages) > 1 else f"rule page {self.pages[0]}")
        self.info.setText(f"  {self.title}  ·  PDF page {page} of {self.doc.page_count}  ·  {ref}")

    def closeEvent(self, e) -> None:  # noqa: N802 - Qt API
        self.doc.close()
        super().closeEvent(e)


def open_rule_source(parent, repo, rule_id: str, find: str = "") -> Optional[QDialog]:
    """Show the OM-A page(s) of a rule. Explains what is missing instead of failing silently."""
    rule = repo.load_ruleset().get(rule_id)
    pages = rule_pages(rule.notes if rule else "")
    if not pages and rule is not None:
        # not an OM-A page (e.g. the operator's USA / Canada sheet, OPR-USCAN-001): show the rule as recorded
        return show_rule_text(parent, rule)
    if not pages:
        QMessageBox.information(parent, "OM-A source", f"{rule_id}: no OM-A page recorded for this rule.")
        return None
    pdf = oma_pdf(repo)
    if pdf is None:
        QMessageBox.information(parent, "OM-A source",
                                "No OM-A is registered on this PC. Open OM-A Library -> 'Register OM-A document "
                                f"(PDF)' and choose your OM-A PDF. Then the source pages open here.\n\n({rule_id}: PDF "
                                f"page {pages[0]})")
        return None
    dlg = OmaPageDialog(pdf, pages, f"{rule_id} {rule.title if rule else ''}".strip(), parent, find=find)
    dlg.show()
    return dlg


def rule_text_html(rule) -> str:
    """The rule as recorded (title, source, status, text, notes) - for rules that have no OM-A page."""
    from html import escape
    status = getattr(rule.verification_status, "value", str(rule.verification_status))
    rows = [("Source", rule.reference), ("Revision", rule.revision), ("Status", status)]
    h = [f"<h3>{escape(rule.rule_id)} - {escape(rule.title)}</h3><table cellpadding='3'>"]
    h += [f"<tr><td><b>{k}</b></td><td>{escape(str(v))}</td></tr>" for k, v in rows if v]
    h.append("</table>")
    h.append("<p>" + escape(rule.description).replace("; ", ";<br>").replace(". ", ".<br>") + "</p>")
    if rule.notes:
        h.append(f"<p style='color:gray'><b>Notes:</b> {escape(rule.notes)}</p>")
    return "".join(h)


def show_rule_text(parent, rule) -> QDialog:
    from PySide6.QtWidgets import QTextBrowser
    dlg = QDialog(parent)
    dlg.setWindowTitle(f"{rule.rule_id} - source")
    dlg.resize(760, 600)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel("This rule is not an OM-A page - its text as recorded in the rules:"))
    view = QTextBrowser(dlg)
    view.setHtml(rule_text_html(rule))
    lay.addWidget(view)
    close = QPushButton("Close", dlg)
    close.clicked.connect(dlg.close)
    lay.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
    dlg.show()
    return dlg
