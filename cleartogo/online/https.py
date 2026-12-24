"""HTTPS opening for the allowed downloads (TAF / METAR, NAT tracks, runway list, trip kit, temperature, license key
list). Certificates are checked by WINDOWS (``truststore``), as in Edge / Chrome: Windows fetches a missing root
certificate when needed and knows a company's own inspection certificate. Python's own check only knows the roots
already on the PC, so a server whose root Windows had not fetched yet (e.g. MET Norway, HARICA root - operator
screenshot 2026-12-24 'CERTIFICATE_VERIFY_FAILED') was refused. The check is never switched off."""

from __future__ import annotations

import ssl
import urllib.request
from functools import lru_cache


@lru_cache(maxsize=1)
def ssl_context() -> ssl.SSLContext:
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001 - truststore missing / not usable: Python's own check (still verified)
        return ssl.create_default_context()


def urlopen(req, timeout: float):
    """``urllib.request.urlopen`` with the Windows certificate check."""
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())  # noqa: S310 - https only callers
