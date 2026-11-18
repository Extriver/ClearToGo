"""OM-A source pages opened from rule references (operator 2026-11-18). Uses a generated 3-page test PDF, never the
real OM-A (proprietary)."""

import os

import pytest

from dispatch_assistant.ui.oma_page_dialog import rule_pages


def test_rule_pages_from_notes():
    assert rule_pages("PDF p.330-333 (OM-A 10-42..45), verified") == [330, 331, 332, 333]
    assert rule_pages("PDF p.314-315, 342 (OM-A 10-26/27)") == [314, 315, 342]
    assert rule_pages("PDF p.346 (OM-A 10-58)") == [346]
    assert rule_pages("no page") == []


def test_viewer_opens_on_the_page_with_the_table(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    pymupdf = pytest.importorskip("pymupdf")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    pdf = tmp_path / "test_oma.pdf"
    doc = pymupdf.open()
    for text in ("Chapter start (TEST)", "Definitions (TEST)", "MINIMUM VALUES table (TEST)"):
        doc.new_page().insert_text((72, 72), text)
    doc.save(str(pdf))
    doc.close()
    from dispatch_assistant.ui.oma_page_dialog import OmaPageDialog
    d = OmaPageDialog(pdf, [1, 2, 3], "TEST rule", find="MINIMUM VALUES")
    assert d.page == 3 and "PDF page 3 of 3" in d.info.text()
    d.show_page(99)  # clamped to the document
    assert d.page == 3
    d.close()


def test_minima_summary_links_to_oma_pages():
    from test_oma_rules import base, run
    from dispatch_assistant.core.enums import AirportRole
    from dispatch_assistant.reports.html_report import minima_summary
    airports, data = base()
    fa = run(airports, data)
    alt = next(a for a in fa.airports if a.role == AirportRole.DESTINATION_ALTERNATE)
    html = minima_summary(alt)
    assert "href='rule:OMA-10.1.5.4-03'" in html  # CAAI alternate table
    assert "click to open the OM-A page" in html


def test_oma_library_shows_the_real_page(tmp_path, monkeypatch):
    """Operator 2026-11-18: the OM-A Library search tab shows the original page; extracted text on request."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    pymupdf = pytest.importorskip("pymupdf")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    monkeypatch.setenv("DISPATCH_DATA_DIR", str(tmp_path / "data"))  # never touch the real library
    pdf = tmp_path / "test_oma.pdf"
    doc = pymupdf.open()
    for text in ("CHAPTER 10 REVISION:41 page one (TEST)", "CHAPTER 10 REVISION:41 page two (TEST)"):
        doc.new_page().insert_text((72, 72), text)
    doc.save(str(pdf))
    doc.close()
    from dispatch_assistant.ui.main_window import MainWindow
    from dispatch_assistant.ui.services import Services
    services = Services(tmp_path / "lib.db")
    doc_id = services.repo.register_oma_document(pdf, "TEST OM-A", "41", None)
    win = MainWindow(services)
    page = win.page("OM-A Library")
    page.refresh()
    page._show_page(doc_id, 1)
    assert page.page_image.isVisibleTo(page) and page.page_image.label.pixmap() is not None
    assert not page.page_view.isVisibleTo(page)
    page._show_page(doc_id, 2)
    assert page.cur_page == (doc_id, 2)
    page._show_page(doc_id, 99)  # clamped to the last page
    assert page.cur_page == (doc_id, 2)
    page.text_mode.setChecked(True)  # extracted text instead of the page
    assert page.page_view.isVisibleTo(page) and "page two" in page.page_view.toPlainText()
    page.page_image.close_doc()
    win.close()
