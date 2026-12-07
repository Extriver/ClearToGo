"""ClearToGo license keys (operator 2026-12-06: the application is sold - it opens only with a valid license key).

A license key is a text block ``CTG1.<data>.<signature>``:
- data: who it is for, when it was issued, when it expires (or never) and, optionally, the computers it may run on;
- signature: Ed25519, made with the operator's PRIVATE key, which never leaves the operator's computer
  (the separate License Manager program, outside this project). The application holds only the PUBLIC key below: it can check a key, never make one.

Checked on the computer, without any network access (no live data - CLAUDE.md). Pure: no Qt, no database.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

PRODUCT = "ClearToGo"
KEY_PREFIX = "CTG1"
LICENSE_FILE = "license.key"
WARN_DAYS = 30  # remind the user this many days before the license expires
# Public half of the operator's signing key (the private half: %USERPROFILE%\ClearToGo-license-keys, never committed)
PUBLIC_KEY = "rk42topSKY8eQU6X_t32MnECgYPDDMad41phcSYFpak"


class LicenseError(ValueError):
    pass


@dataclass
class License:
    license_id: str
    customer: str
    issued: date
    expires: Optional[date] = None  # None = no expiry; otherwise valid up to and including this day
    machines: list[str] = field(default_factory=list)  # computer codes; empty = any computer
    note: str = ""

    @property
    def summary(self) -> str:
        exp = f"valid until {self.expires:%d %b %Y}" if self.expires else "no expiry"
        where = "any computer" if not self.machines else f"{len(self.machines)} computer(s)"
        return f"{self.customer} - {exp}, {where} (license {self.license_id})"


@dataclass
class LicenseStatus:
    valid: bool
    reason: str
    license: Optional[License] = None
    days_left: Optional[int] = None

    @property
    def warn(self) -> bool:
        return self.valid and self.days_left is not None and self.days_left <= WARN_DAYS

    @property
    def text(self) -> str:
        if not self.valid:
            return self.reason
        out = f"Licensed to {self.license.summary}."
        if self.warn:
            out += f" Expires in {self.days_left} day(s) - ask for a new license key."
        return out


# ---------------------------------------------------------------- computer code

def _machine_guid() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                return str(winreg.QueryValueEx(k, "MachineGuid")[0])
        except OSError:
            pass
    import uuid
    return f"node-{uuid.getnode():x}"


def machine_code(guid: Optional[str] = None) -> str:
    """This computer's code (from the Windows installation id, hashed - nothing personal), e.g. 'A1B2-C3D4-E5F6-0718'."""
    h = hashlib.sha256(f"{PRODUCT}|{guid or _machine_guid()}".encode()).hexdigest()[:16].upper()
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def _norm_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


# ---------------------------------------------------------------- key text

def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _payload(lic: License) -> dict:
    return {"v": 1, "p": PRODUCT, "id": lic.license_id, "customer": lic.customer, "issued": lic.issued.isoformat(),
            "expires": lic.expires.isoformat() if lic.expires else None,
            "machines": [_norm_code(m) for m in lic.machines if _norm_code(m)], "note": lic.note}


def sign(lic: License, private_key) -> str:
    """Make the key text. ``private_key``: cryptography Ed25519PrivateKey (operator's computer only)."""
    data = _b64e(json.dumps(_payload(lic), separators=(",", ":"), sort_keys=True).encode())
    sig = private_key.sign(f"{KEY_PREFIX}.{data}".encode())
    return f"{KEY_PREFIX}.{data}.{_b64e(sig)}"


def parse(text: str, public_key: Optional[str] = None) -> License:
    """Check the signature and read the license. Raises LicenseError."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key = "".join((text or "").split())  # pasted keys may be wrapped over several lines
    parts = key.split(".")
    if len(parts) != 3 or parts[0] != KEY_PREFIX:
        raise LicenseError("This is not a ClearToGo license key.")
    pub = public_key or PUBLIC_KEY
    if pub.startswith("__"):
        raise LicenseError("This copy of ClearToGo has no license verification key.")
    try:
        Ed25519PublicKey.from_public_bytes(_b64d(pub)).verify(_b64d(parts[2]), f"{parts[0]}.{parts[1]}".encode())
        d = json.loads(_b64d(parts[1]))
    except (InvalidSignature, ValueError):
        raise LicenseError("The license key is not valid (damaged, changed or not issued for ClearToGo).") from None
    if not isinstance(d, dict) or d.get("p") != PRODUCT or d.get("v") != 1:
        raise LicenseError("The license key is not for this product.")
    try:
        return License(str(d["id"]), str(d["customer"]), date.fromisoformat(d["issued"]),
                       date.fromisoformat(d["expires"]) if d.get("expires") else None,
                       [str(m) for m in d.get("machines") or []], str(d.get("note") or ""))
    except (KeyError, TypeError, ValueError):
        raise LicenseError("The license key is not valid (incomplete).") from None


def check(text: str, today: Optional[date] = None, machine: Optional[str] = None,
          public_key: Optional[str] = None) -> LicenseStatus:
    """Valid for this computer today? Never raises."""
    if not (text or "").strip():
        return LicenseStatus(False, "No license key entered.")
    try:
        lic = parse(text, public_key)
    except LicenseError as exc:
        return LicenseStatus(False, str(exc))
    today = today or datetime.now(timezone.utc).date()
    if lic.machines and _norm_code(machine or machine_code()) not in {_norm_code(m) for m in lic.machines}:
        return LicenseStatus(False, f"This license key is not for this computer (computer code {machine or machine_code()})."
                                    " Send the computer code to get a key for it.", lic)
    if lic.expires and today > lic.expires:
        return LicenseStatus(False, f"The license expired on {lic.expires:%d %b %Y}. Ask for a new license key.", lic,
                             (lic.expires - today).days)
    return LicenseStatus(True, "", lic, (lic.expires - today).days if lic.expires else None)


# ---------------------------------------------------------------- installed key

def installed_key(data: Path) -> str:
    p = Path(data) / LICENSE_FILE
    return p.read_text(encoding="utf-8").strip() if p.is_file() else ""


def installed_status(data: Path, **kw) -> LicenseStatus:
    return check(installed_key(data), **kw)


def install(text: str, data: Path, **kw) -> LicenseStatus:
    """Save the key if it is valid for this computer; an invalid key changes nothing."""
    st = check(text, **kw)
    if st.valid:
        Path(data).mkdir(parents=True, exist_ok=True)
        (Path(data) / LICENSE_FILE).write_text("".join(text.split()) + "\n", encoding="utf-8")
    return st


def required() -> bool:
    """The installed application always needs a license; running from the source code (development) only when
    CLEARTOGO_REQUIRE_LICENSE=1 is set (to try it)."""
    import os
    return bool(getattr(sys, "frozen", False)) or os.environ.get("CLEARTOGO_REQUIRE_LICENSE") == "1"
