import pytest

pymupdf = pytest.importorskip("pymupdf")

from dispatch_assistant.data.database import Database  # noqa: E402
from dispatch_assistant.data.repository import Repository  # noqa: E402


def _make_pdf(path):
    doc = pymupdf.open()
    pages = [
        "CHAPTER 10  REVISION:41  10-AUG-2026\n10.1.4.2. Fire Fighting and Rescue Services (RFFS)\nA320 200 6",
        "CHAPTER 6  REVISION:\n CREW COMPOSITION 40  01-JUL-2026\n6.1.4. Crewing of Inexperienced Flight Crew Members",
    ]
    for text in pages:
        p = doc.new_page()
        p.insert_text((72, 72), text, fontsize=10)
    doc.set_toc([[1, "10.1.4.2. Fire Fighting and Rescue Services (RFFS)", 1],
                 [1, "6.1.4. Crewing of Inexperienced Flight Crew Members", 2]])
    doc.save(str(path))


def test_register_index_search(tmp_path, monkeypatch):
    monkeypatch.setenv("DISPATCH_DATA_DIR", str(tmp_path / "data"))
    pdf = tmp_path / "oma.pdf"
    _make_pdf(pdf)
    repo = Repository(Database(tmp_path / "x.db"))
    doc_id = repo.register_oma_document(pdf, "TEST OM-A", "41", None)
    assert repo.register_oma_document(pdf, "TEST OM-A", "41", None) == doc_id  # same file not duplicated
    p1 = repo.oma_page(doc_id, 1)
    p2 = repo.oma_page(doc_id, 2)
    assert p1["revision"] == "41" and p1["section"].startswith("10.1.4.2")
    assert p2["revision"] == "40" and p2["date"] == "01-JUL-2026"
    hits = repo.search_oma("inexperienced", doc_id)
    assert [h["page"] for h in hits] == [2]
    assert [s.number for s in repo.oma_sections(doc_id)] == ["10.1.4.2", "6.1.4"]
