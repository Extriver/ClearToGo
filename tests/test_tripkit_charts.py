"""Chart viewer: where each chart is in the trip kit, and the 'Chart' buttons (operator 2026-12-04).
Fictional charts only (XAAA)."""

from __future__ import annotations

import os

import pymupdf
import pytest

from dispatch_assistant.data.tripkit_charts import INDEX_NAME, chart_index, find_chart, index_ready
from test_tripkit_import import draw_chart


@pytest.fixture
def kit(tmp_path):
    doc = pymupdf.open()
    draw_chart(doc)                                                    # 11-1 ILS or LOC Rwy 09
    draw_chart(doc, ref="12-1", title="RNP Rwy 27", ils_da="345'", ils_dh="(210')")
    draw_chart(doc, icao="XBBB", ref="11-1", title="ILS Rwy 18")
    doc.save(tmp_path / "tripkit-01-XAAA-XBBB.pdf")
    return tmp_path


def test_index_and_find(kit):
    assert not index_ready(str(kit))
    idx = chart_index(str(kit))
    assert index_ready(str(kit)) and (kit / INDEX_NAME).exists()
    assert [p.ref for p in idx["XAAA"]] == ["11-1", "12-1"] and [p.page for p in idx["XBBB"]] == [3]
    pages = idx["XAAA"]
    assert find_chart(pages, "12-1").page == 2
    imported = "Imported from Jeppesen Trip Kit (tripkit-01-XAAA-XBBB.pdf, page 1): 11-1 ..."
    assert find_chart(pages, "", imported).page == 1
    assert find_chart(pages, "", "", "27", "RNP").ref == "12-1"     # manual entry without chart reference
    assert find_chart(pages, "", "", "09", "ILS").ref == "11-1"
    assert find_chart(pages, "99-9") is None
    # cached: a changed file is indexed again
    os.utime(kit / "tripkit-01-XAAA-XBBB.pdf", (1, 1))
    assert not index_ready(str(kit))


def test_viewer_and_buttons(kit, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    import dispatch_assistant.config as config
    monkeypatch.setattr(config, "tripkit_dir", lambda: kit)
    from dispatch_assistant.ui import chart_viewer
    from dispatch_assistant.core.models import ApproachChart
    rnp = ApproachChart("XAAA", "27", "RNP", "NPA", chart_ref="12-1")
    v = chart_viewer.show_chart(None, "XAAA", rnp)
    assert v is not None and v.current().ref == "12-1" and v.img.pixmap() is not None
    v._step(-1)
    assert v.current().ref == "11-1"
    v.close()
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    assert chart_viewer.show_chart(None, "XZZZ") is None and "No Jeppesen trip kit charts for XZZZ" in told[0]
    del app
