"""Downloads check certificates with Windows (truststore) - operator screenshot 2026-12-24: the temperature forecast
was refused ('CERTIFICATE_VERIFY_FAILED') because Python alone did not know MET Norway's root certificate. No network
in this test."""

import ssl


def test_certificates_are_checked_by_windows_and_never_switched_off():
    from cleartogo.online import https
    ctx = https.ssl_context()
    assert type(ctx).__module__.startswith("truststore")
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


def test_every_download_uses_the_helper():
    import pathlib
    import cleartogo.online as online
    for f in pathlib.Path(online.__file__).parent.glob("*.py"):
        if f.name not in ("https.py", "app_update.py"):
            assert "urllib.request.urlopen(" not in f.read_text(encoding="utf-8"), f.name
