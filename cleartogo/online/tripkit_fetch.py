"""Download Jeppesen Trip Kits (terminal charts) with the company's trip kit link.

Operator decision 2026-12-04 (rule OPR-TKD-001): the dispatcher pastes the trip kit link from the company's Jeppesen
access; the app downloads the terminal charts of the authorised airports in batches into the local trip kit folder.
The link carries an access token - it is a credential: it is never written into the project, the database or a log.
A link Jeppesen refuses is reported as expired (``TripkitLinkExpired``). The requests carry only the ICAO codes, the
parameters of the link itself and a generic client name.

Pure module (no Qt / DB)."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Callable, Optional

BASE = "https://tripkit.jeppesen.com/"
USER_AGENT = "ClearToGo/1.0"
MAX_BYTES = 1_000_000_000  # largest trip kit file read (a real one is tens of MB)
COVERAGE = "EJEP02"          # WORLDWIDE TERMINAL CHARTS EFB COVERAGE
BATCH = 15                   # airports per trip kit job
POLL_S = 7.0
POLL_MAX = 90                # ~10 minutes per job
_LINK_KEYS = ("company", "company_code", "access_token", "hash")


class TripkitLinkError(ValueError):
    """The pasted text is not a trip kit link."""


class TripkitLinkExpired(RuntimeError):
    """Jeppesen refuses the link (expired or no longer valid)."""


class TripkitNetworkError(RuntimeError):
    """Jeppesen could not be reached."""


@dataclass
class TripkitDownload:
    files: list[str] = field(default_factory=list)
    not_covered: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)      # ICAOs of batches that failed for another reason
    cancelled: bool = False


def parse_link(link: str) -> dict:
    """The authentication parameters of a trip kit link. Raises TripkitLinkError."""
    try:
        parts = urllib.parse.urlsplit((link or "").strip())
    except ValueError as exc:
        raise TripkitLinkError("This is not a Jeppesen trip kit link.") from exc
    if parts.scheme != "https" or parts.hostname != "tripkit.jeppesen.com":
        raise TripkitLinkError("This is not a Jeppesen trip kit link (it must start with https://tripkit.jeppesen.com/).")
    q = urllib.parse.parse_qs(parts.query)
    missing = [k for k in _LINK_KEYS if not q.get(k)]
    if missing:
        raise TripkitLinkError("The trip kit link is incomplete (missing: " + ", ".join(missing) + ").")
    return {k: q[k][0] for k in _LINK_KEYS}


def _default_get(url: str, timeout: float) -> bytes:
    # Security audit 2026-12-07: the trip kit server names the file to download; only an https address is fetched
    # (a 'file://' answer would have copied a file of this computer) and the size is capped.
    if not url.lower().startswith("https://"):
        raise urllib.error.URLError("the trip kit server gave an address that is not https - not downloaded")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    from .https import urlopen
    with urlopen(req, timeout) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise urllib.error.URLError("the trip kit download is too large")
    return data


def _q(params: dict) -> str:
    return urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def check_link(auth: dict, get: Optional[Callable] = None, timeout: float = 30.0) -> None:
    """Ask Jeppesen which chart coverages the link gives. Raises TripkitLinkExpired / TripkitNetworkError."""
    get = get or _default_get
    try:
        data = json.loads(get(BASE + "getAvailableCoverages?" + _q(auth), timeout))
    except urllib.error.HTTPError as exc:          # Jeppesen answers an invalid token with an HTTP error (500)
        raise TripkitLinkExpired(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TripkitNetworkError(str(getattr(exc, "reason", exc))) from exc
    except ValueError as exc:
        raise TripkitLinkExpired("unexpected answer") from exc
    if not isinstance(data, list) or not data:
        raise TripkitLinkExpired("no chart coverage for this link")
    if not any(isinstance(c, dict) and c.get("coverageCode") == COVERAGE for c in data):
        raise TripkitLinkExpired(f"the link has no {COVERAGE} terminal chart coverage")


def _job(batch: list[str], auth: dict, get: Callable, sleep: Callable, cancelled: Callable) -> tuple:
    """One trip kit job: (pdf bytes or None, ICAOs not in the coverage, link refused)."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    job = str(uuid.uuid4())
    p = {"orig": batch[0], "dest": batch[1] if len(batch) > 1 else "", "alts": " ".join(batch[2:]),
         "flightnum": "", "coverage": COVERAGE, "enrcharttype": "4", "includetermcharts": "true",
         "includeenroute": "false", "incorigarrs": "false", "incorigapps": "true", "incdestdept": "false",
         "incalts": "true", "incnotes": "false", "incstrip": "false", "inccomms": "false",
         "includetailored": "false", "includefleetnotesalternates": "false", "includetailoredopnotes": "false",
         "jobid": job, **auth, "accessurl": BASE + "?" + _q(auth), "departuredate": now, "arrivaldate": now,
         "chartdateforalternates": now, "autorouterepair": "true", "route": "", "fleet": "", "incfams": "false"}
    try:
        r = json.loads(get(BASE + "tripKitPdf?" + _q(p), 120))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 500):
            return None, set(), True
        raise
    probs = r.get("problems") or {}
    if r.get("status") != "SUCCESS" and not probs:
        return None, set(), False
    chk = BASE + "checkFileUrl?" + _q({"jobid": job, **auth})
    for _ in range(POLL_MAX):
        if probs or cancelled():
            break
        sleep(POLL_S)
        s = json.loads(get(chk, 60))
        if s.get("tripKitUrl"):
            return get(s["tripKitUrl"], 600), set(), False
        probs = s.get("problems") or {}
        if s.get("status") == "FAILED" and not probs:
            break
    return None, set(re.findall(r"'([A-Z0-9]{4})' was not found", json.dumps(probs))), False


def download_tripkits(link: str, icaos: list[str], folder: str, progress: Optional[Callable] = None,
                      cancelled: Optional[Callable] = None, get: Optional[Callable] = None,
                      sleep: Callable = time.sleep) -> TripkitDownload:
    """Download the terminal charts of ``icaos`` into ``folder``.

    The new PDFs are collected in a sub-folder first; the old trip kit PDFs are replaced only when every batch was
    downloaded (a partial download leaves the previous trip kit untouched). Raises TripkitLinkError,
    TripkitLinkExpired (also when Jeppesen refuses the link part-way) and TripkitNetworkError."""
    auth = parse_link(link)
    get = get or _default_get
    cancelled = cancelled or (lambda: False)
    check_link(auth, get)
    codes = sorted({c.strip().upper() for c in icaos if re.fullmatch(r"[A-Za-z0-9]{4}", (c or "").strip())})
    out = TripkitDownload()
    tmp = os.path.join(folder, "_download")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    batches = [codes[i:i + BATCH] for i in range(0, len(codes), BATCH)]
    new: list[str] = []
    for n, batch in enumerate(batches, 1):
        if cancelled():
            out.cancelled = True
            break
        if progress:
            progress(f"{batch[0]}-{batch[-1]}", n - 1, len(batches))
        b = list(batch)
        for _attempt in range(8):
            try:
                data, bad, refused = _job(b, auth, get, sleep, cancelled)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                shutil.rmtree(tmp, ignore_errors=True)
                raise TripkitNetworkError(str(getattr(exc, "reason", exc))) from exc
            if refused:
                shutil.rmtree(tmp, ignore_errors=True)
                raise TripkitLinkExpired("refused during the download")
            if data:
                path = os.path.join(tmp, f"tripkit-{n:02d}-{b[0]}-{b[-1]}.pdf")
                with open(path, "wb") as f:
                    f.write(data)
                new.append(path)
                break
            if not bad:
                out.failed += b
                break
            out.not_covered += sorted(bad)
            b = [c for c in b if c not in bad]
            if not b:
                break
    if progress:
        progress("", len(batches), len(batches))
    if out.cancelled or out.failed or not new:
        shutil.rmtree(tmp, ignore_errors=True)
        return out
    for f in os.listdir(folder):                       # replace the previous downloaded trip kit (only our files)
        if re.fullmatch(r"tripkit-\d\d-[A-Z0-9]{4}-[A-Z0-9]{4}\.pdf", f):
            os.remove(os.path.join(folder, f))
    for p in new:
        dest = os.path.join(folder, os.path.basename(p))
        os.replace(p, dest)
        out.files.append(dest)
    shutil.rmtree(tmp, ignore_errors=True)
    with open(os.path.join(folder, "download-log.txt"), "a", encoding="utf-8") as log:
        log.write(f"{datetime.now(UTC):%Y-%m-%d %H:%MZ}: {len(out.files)} files, {len(codes)} airports; "
                  f"not in coverage: {' '.join(out.not_covered) or '-'}\n")
    return out
