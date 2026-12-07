"""Trip kit download with the company link (OPR-TKD-001). A fake Jeppesen server - no network, fictional data."""

from __future__ import annotations

import io
import json
import os
import urllib.error
import urllib.parse

import pytest

from cleartogo.online import tripkit_fetch as tf

LINK = ("https://tripkit.jeppesen.com/?access_token=FAKETOKEN&company=Demo%20Air&company_code=DMO&hash=FAKEHASH")


class FakeJeppesen:
    """Answers like tripkit.jeppesen.com. ``valid=False`` -> the token is refused (HTTP 500, as Jeppesen does)."""

    def __init__(self, valid=True, not_covered=(), refuse_after=None):
        self.valid, self.not_covered, self.refuse_after = valid, set(not_covered), refuse_after
        self.calls: list[str] = []
        self.jobs = 0

    def __call__(self, url, timeout):
        self.calls.append(url)
        u = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.hostname == "s3.example":
            return b"%PDF-1.4 fake " + u.path.encode()
        if not self.valid or q.get("access_token") != "FAKETOKEN":
            raise urllib.error.HTTPError(url, 500, "Internal Server Error", {}, io.BytesIO(b"{}"))
        path = u.path.strip("/")
        if path == "getAvailableCoverages":
            return json.dumps([{"coverageCode": "EJEP02", "hidden": False, "displayOrder": 1}]).encode()
        if path == "tripKitPdf":
            self.jobs += 1
            if self.refuse_after is not None and self.jobs > self.refuse_after:
                raise urllib.error.HTTPError(url, 500, "Internal Server Error", {}, io.BytesIO(b"{}"))
            codes = [q["orig"], q.get("dest", "")] + q.get("alts", "").split()
            bad = [c for c in codes if c in self.not_covered]
            if bad:
                return json.dumps({"status": "FAILED", "problems": {
                    "x": [f"Alternate ICAO '{c}' was not found in your coverage EJEP02" for c in bad]}}).encode()
            return json.dumps({"status": "SUCCESS"}).encode()
        if path == "checkFileUrl":
            return json.dumps({"tripKitUrl": f"https://s3.example/{q['jobid']}.pdf"}).encode()
        raise AssertionError(url)


def codes(n):
    return [f"X{i:03d}" for i in range(n)]


def test_parse_link():
    auth = tf.parse_link(LINK)
    assert auth == {"company": "Demo Air", "company_code": "DMO", "access_token": "FAKETOKEN", "hash": "FAKEHASH"}
    for bad in ("", "hello", "https://evil.example/?access_token=a&company=b&company_code=c&hash=d",
                "http://tripkit.jeppesen.com/?access_token=a&company=b&company_code=c&hash=d",
                "https://tripkit.jeppesen.com/?company=b"):
        with pytest.raises(tf.TripkitLinkError):
            tf.parse_link(bad)


def test_expired_link_is_reported(tmp_path):
    fake = FakeJeppesen(valid=False)
    with pytest.raises(tf.TripkitLinkExpired):
        tf.download_tripkits(LINK, codes(3), str(tmp_path), get=fake, sleep=lambda s: None)
    assert not any(f.endswith(".pdf") for f in os.listdir(tmp_path))


def test_network_error(tmp_path):
    def down(url, timeout):
        raise urllib.error.URLError("no route")
    with pytest.raises(tf.TripkitNetworkError):
        tf.download_tripkits(LINK, codes(3), str(tmp_path), get=down, sleep=lambda s: None)


def test_download_batches_and_not_covered(tmp_path):
    old = tmp_path / "tripkit-01-AAAA-BBBB.pdf"
    old.write_bytes(b"old")
    mine = tmp_path / "my own chart.pdf"
    mine.write_bytes(b"keep")
    fake = FakeJeppesen(not_covered={"X003"})
    res = tf.download_tripkits(LINK, codes(20) + ["bad!"], str(tmp_path), get=fake, sleep=lambda s: None)
    assert len(res.files) == 2 and res.not_covered == ["X003"] and not res.failed
    assert not old.exists() and mine.exists()          # only our own previous files are replaced
    assert not (tmp_path / "_download").exists()
    # requests carry only ICAO codes and the link's own parameters
    assert all(u.startswith(("https://tripkit.jeppesen.com/", "https://s3.example/")) for u in fake.calls)
    log = (tmp_path / "download-log.txt").read_text()
    assert "FAKETOKEN" not in log and "X003" in log


def test_link_refused_midway_keeps_previous_trip_kit(tmp_path):
    old = tmp_path / "tripkit-01-AAAA-BBBB.pdf"
    old.write_bytes(b"old")
    fake = FakeJeppesen(refuse_after=1)
    with pytest.raises(tf.TripkitLinkExpired):
        tf.download_tripkits(LINK, codes(40), str(tmp_path), get=fake, sleep=lambda s: None)
    assert old.exists() and not (tmp_path / "_download").exists()


def test_dialog_expired_popup(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from cleartogo.ui.services import Services
    from cleartogo.ui import tripkit_import_dialog as tid
    shown = {}
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: shown.setdefault("critical", a[1:3]))
    dlg = tid.TripkitImportDialog(Services(tmp_path / "t.db"), folder=str(tmp_path))
    dlg.show_download_result(None, "expired", tid.EXPIRED_TEXT)
    assert shown["critical"][0] == "Trip kit link expired"
    assert "expired" in shown["critical"][1]
    dlg.close()
    del app


def test_settings_download_button(tmp_path, monkeypatch):
    """Settings > Jeppesen Trip Kit > 'Download charts with trip kit link...' opens the import window and asks for
    the link at once."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from cleartogo.ui.pages.settings import SettingsPage
    from cleartogo.ui.services import Services
    from cleartogo.ui import tripkit_import_dialog as tid
    called = []
    monkeypatch.setattr(tid.TripkitImportDialog, "start_download", lambda self: called.append(self))

    class Main:
        pages = []
        def status(self, msg):
            pass
    page = SettingsPage(Services(tmp_path / "s.db"), Main())
    page.refresh()
    assert "trip kit files" in page.tripkit_lbl.text()
    dlg = page.download_tripkit()
    assert called == [dlg] and dlg.isVisible()
    dlg.close()
    del app


def test_only_https_files_are_downloaded(tmp_path):
    """Security audit 2026-12-07: the trip kit server names the file to download; a 'file://' (or http) address is
    refused, so no file of this computer can be copied into the trip kit folder."""
    import urllib.error
    for url in ((tmp_path / "secret.txt").as_uri(), "http://example.com/a.pdf", "ftp://example.com/a.pdf"):
        with pytest.raises(urllib.error.URLError):
            tf._default_get(url, 5)
