"""License key list (operator 2026-12-07, rule OPR-LIC-001, network exception 6): a key works only while the License
Manager lists it - a revoked or deleted key stops working.

The list holds fingerprints only (sha256 of the key text, no customer names) and is signed with the ClearToGo signing
key: ``CTGL1.<data>.<signature>``. It is read from the PUBLIC repository Extriver/license-lists-public (operator
2026-12-07): reading it gives nothing and a changed list is refused (signature), and no access code is built into the
program that could be extracted and misused. The request carries a generic client name only - no flight, weather or
user data.

Checked at start and every hour. Offline, the last list is used for GRACE days. Security (audit 2026-12-07):
- the time of the last download and the latest time seen are kept sealed for this computer (an edited or copied file is
  ignored) in the data folder and every key backup folder (the newest counts);
- online, GitHub's time (``Date``) is used, so a computer clock set back does not revive an expired key;
- offline, the days count to the latest time ever seen, and a clock far behind it is refused until the next download.
Never raises.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from .. import licensing

PREFIX = "CTGL1"
URL = "https://raw.githubusercontent.com/Extriver/license-lists-public/main/cleartogo/keylist.txt"
LIST_FILE = "keylist.txt"
STATE_FILE = "keylist-checked.txt"
GRACE = timedelta(days=7)
CLOCK_TOLERANCE = timedelta(hours=1)

LISTED, NOT_LISTED, UNAVAILABLE = "listed", "not listed", "unavailable"

CONNECT = (" Connect the computer to the internet and press 'Try again'. The license key is saved - there is no need "
           "to enter it again.")


@dataclass
class KeyListCheck:
    result: str
    reason: str = ""


def _download_from_github() -> tuple[str, Optional[datetime]]:
    """The list text and GitHub's time. Raises on any failure."""
    import urllib.request
    from email.utils import parsedate_to_datetime
    req = urllib.request.Request(URL, headers={"User-Agent": "ClearToGo/1.0", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:  # noqa: S310 - fixed https URL
            text = res.read(1_000_000).decode("utf-8", "replace")
            stamp = res.headers.get("Date")
    except Exception as exc:  # noqa: BLE001
        code = getattr(exc, "code", None)
        raise RuntimeError(f"the key list is not reachable ({code})" if code else "no connection to the key list") from None
    when = None
    try:
        when = parsedate_to_datetime(stamp).astimezone(timezone.utc) if stamp else None
    except (TypeError, ValueError):
        pass
    return text, when


# Replaced in tests: () -> (text, server time or None)
download: Callable[[], tuple[str, Optional[datetime]]] = _download_from_github


def fingerprint(key: str) -> str:
    return hashlib.sha256("".join((key or "").split()).encode("ascii", "replace")).hexdigest()


def parse_list(text: str, public_key: Optional[str] = None) -> Optional[tuple[datetime, set[str]]]:
    """(published, fingerprints) of a genuine ClearToGo key list, else None."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    parts = "".join((text or "").split()).split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        return None
    try:
        b64d, b64e = licensing._b64d, licensing._b64e
        if b64e(b64d(parts[1])) != parts[1] or b64e(b64d(parts[2])) != parts[2] or len(b64d(parts[2])) != 64:
            return None
        Ed25519PublicKey.from_public_bytes(b64d(public_key or licensing.PUBLIC_KEY)).verify(
            b64d(parts[2]), f"{parts[0]}.{parts[1]}".encode())
        d = json.loads(b64d(parts[1]))
        if not isinstance(d, dict) or d.get("p") != licensing.PRODUCT or d.get("v") != 1:
            return None
        published = datetime.strptime(d["published"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return published, {str(x).lower() for x in d["keys"]}
    except (InvalidSignature, ValueError, TypeError, KeyError, UnicodeError):
        return None


# ---------------------------------------------------------------- sealed state

def _seal_key() -> bytes:
    return hashlib.sha256(f"ClearToGo key list state v1|{licensing._machine_guid()}".encode()).digest()


def _seal(checked: datetime, high: datetime) -> str:
    body = f"{checked.isoformat()}|{high.isoformat()}"
    return body + "|" + hmac.new(_seal_key(), body.encode(), hashlib.sha256).hexdigest()


def _unseal(text: str) -> Optional[tuple[datetime, datetime]]:
    p = (text or "").strip().split("|")
    if len(p) != 3:
        return None
    mac = hmac.new(_seal_key(), f"{p[0]}|{p[1]}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, p[2]):
        return None  # edited, or copied from another computer
    try:
        return datetime.fromisoformat(p[0]), datetime.fromisoformat(p[1])
    except ValueError:
        return None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip() if path.is_file() else ""
    except OSError:
        return ""


def _write(folder: Path, name: str, text: str) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text + "\n", encoding="utf-8")
    except OSError:
        pass


def _state_dirs(data: Path) -> list[Path]:
    return licensing._dirs(Path(data))


def _read_state(data: Path) -> Optional[tuple[datetime, datetime]]:
    found = [s for s in (_unseal(_read(d / STATE_FILE)) for d in _state_dirs(data)) if s]
    return (max(s[0] for s in found), max(s[1] for s in found)) if found else None


def _write_state(data: Path, checked: datetime, high: datetime) -> None:
    text = _seal(checked, high)
    for d in _state_dirs(data):
        _write(d, STATE_FILE, text)


# ---------------------------------------------------------------- check

def check(key: str, data: Path, now: Optional[datetime] = None, public_key: Optional[str] = None) -> KeyListCheck:
    """Is this key in the License Manager's current list? Never raises."""
    data = Path(data)
    local = now or datetime.now(timezone.utc)
    cached = parse_list(_read(data / LIST_FILE), public_key)
    state = _read_state(data)
    current = None
    error = ""
    trusted = local
    try:
        text, server_time = download()
        text = text.strip()
        fresh = parse_list(text, public_key)
        if fresh is None:
            error = "the key list received is not valid"
        else:
            # An older list than the one kept (e.g. a cache not refreshed yet) never replaces it.
            if cached is None or fresh[0] >= cached[0]:
                _write(data, LIST_FILE, text)
                cached = fresh
            trusted = server_time or local
            _write_state(data, trusted, trusted)
            current = cached
    except Exception as exc:  # noqa: BLE001 - no connection, refused, ...
        error = str(exc)

    if current is None:
        clock_back = state is not None and local < state[1] - CLOCK_TOLERANCE
        if state is not None and not clock_back:
            trusted = max(local, state[1])
            if local > state[1]:
                _write_state(data, state[0], local)
        if cached is not None and state is not None and not clock_back \
                and state[0] <= trusted + timedelta(minutes=5) and trusted - state[0] <= GRACE:
            current = cached
        else:
            if cached is None or state is None:
                why = "ClearToGo needs an internet connection to download the list of license keys."
            elif clock_back:
                why = "the computer clock is earlier than the last time the license was checked."
            else:
                why = f"the list of license keys could not be reached for {GRACE.days} days."
            return KeyListCheck(UNAVAILABLE, f"The license cannot be verified: {why}{CONNECT}"
                                             + (f"\n({error})" if error else ""))

    # The expiry date against the trusted time (the start-up check used the computer clock).
    try:
        lic = licensing.parse(key, public_key)
        if lic.expires and lic.expires < trusted.date():
            return KeyListCheck(NOT_LISTED, f"The license expired on {lic.expires:%d %b %Y}. Ask for a new license key.")
    except licensing.LicenseError:
        pass
    if fingerprint(key) in current[1]:
        return KeyListCheck(LISTED)
    return KeyListCheck(NOT_LISTED, "This license key is no longer active (revoked or replaced by the supplier). "
                                    "Ask your ClearToGo supplier for a new license key.")



# ---------------------------------------------------------------- activation

def activate(text: str, data: Path) -> tuple[licensing.LicenseStatus, Optional[KeyListCheck]]:
    """Check a pasted key (signature, computer, dates, and - installed program - the License Manager's key list) and
    save it when valid. Used by the license window and by the setup wizard (ClearToGo-Setup.exe, operator
    2026-12-09). An invalid key changes nothing. Never raises."""
    st = licensing.check(text)
    kl = None
    if st.valid and licensing.required():
        # A key works only while the License Manager lists it (operator 2026-12-07): checked before it is saved.
        kl = check(text, data)
        if kl.result != LISTED:
            st = licensing.LicenseStatus(False, kl.reason, st.license)
    if st.valid:
        st = licensing.install(text, data)
    return st, kl
