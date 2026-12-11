"""OM-A rules pack: the transcribed OM-A rules as a file the dispatcher imports (operator 2026-12-04).

The installer is published in a PUBLIC releases repository, so it must not contain the OM-A (proprietary). The
built-in OM-A rules (``oma_rev41.py``) are left out of the installed application; on a work computer the dispatcher
imports them once with Settings > 'Import OM-A rules...' (a pack file exported on the development computer, or a
data backup). Until then no OM-A rule exists and every result is UNKNOWN (SYS-001).

The pack is plain JSON (no code is ever loaded from it): every rule is checked before it is accepted.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..core.enums import RuleSourceType, Severity, VerificationStatus
from ..core.models import AircraftType
from .rule import Rule, clean_parameters

FORMAT = "cleartogo/oma-rules"
FORMATS = (FORMAT, "dispatch-assistant/oma-rules")  # files exported before the rebrand to ClearToGo (2026-12-06) still import
FORMAT_VERSION = 1
PACK_FILE = "oma_rules.json"
# Rule IDs a pack may carry: OM-A rules, the operator decisions and aircraft (FCOM) limits recorded with them.
PREFIXES = ("OMA-", "OPR-", "FCOM-")


class PackError(ValueError):
    """The file is not a usable OM-A rules pack (nothing was imported)."""


@dataclass
class OmaPack:
    rules: list[Rule]
    supersedes: dict[str, list[str]]
    exported_at: str = ""
    revision: str = ""
    aircraft: list[AircraftType] = field(default_factory=list)  # operator fleet types (optional, 2026-12-07)

    @property
    def summary(self) -> str:
        oma = sum(1 for r in self.rules if r.rule_id.startswith("OMA-"))
        return (f"{oma} OM-A rules, {len(self.rules) - oma} operator rules"
                + (f", {len(self.aircraft)} aircraft types" if self.aircraft else "")
                + (f", OM-A Rev {self.revision}" if self.revision else "")
                + (f", exported {self.exported_at[:16].replace('T', ' ')}Z" if self.exported_at else ""))


def rule_as_dict(rule: Rule) -> dict[str, Any]:
    return {
        "rule_id": rule.rule_id, "title": rule.title, "description": rule.description,
        "source_type": rule.source_type.value, "category": rule.category,
        "source_document": rule.source_document, "chapter": rule.chapter, "section": rule.section,
        "revision": rule.revision, "aircraft_types": list(rule.aircraft_types),
        "jurisdictions": list(rule.jurisdictions), "conditions": rule.conditions, "logic_ref": rule.logic_ref,
        "parameters": rule.parameters, "severity": rule.severity.value,
        "effective_date": rule.effective_date.isoformat() if rule.effective_date else None,
        "verification_status": rule.verification_status.value,
        "required_information": rule.required_information, "is_active": rule.is_active, "notes": rule.notes,
    }


def _text(d: dict, key: str, where: str, required: bool = False) -> str:
    v = d.get(key, "")
    if v is None:
        v = ""
    if not isinstance(v, str) or (required and not v.strip()):
        raise PackError(f"{where}: '{key}' must be text")
    return v


def rule_from_dict(d: Any, where: str) -> Rule:
    if not isinstance(d, dict):
        raise PackError(f"{where}: not a rule")
    rid = _text(d, "rule_id", where, required=True)
    where = f"{where} ({rid})"
    if not rid.startswith(PREFIXES):
        raise PackError(f"{where}: only OM-A (OMA-), operator (OPR-) and FCOM rules can be imported")
    params = d.get("parameters") or {}
    if not isinstance(params, dict):
        raise PackError(f"{where}: parameters must be an object")
    params, bad = clean_parameters(params)
    if bad:
        raise PackError(f"{where}: parameter {', '.join(bad)} is not a number")
    lists = {}
    for k in ("aircraft_types", "jurisdictions"):
        v = d.get(k) or ["ALL"]
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise PackError(f"{where}: '{k}' must be a list of text")
        lists[k] = v
    try:
        eff = date.fromisoformat(d["effective_date"]) if d.get("effective_date") else None
        rule = Rule(
            rule_id=rid, title=_text(d, "title", where, required=True), description=_text(d, "description", where),
            source_type=RuleSourceType(d.get("source_type")), category=_text(d, "category", where),
            source_document=_text(d, "source_document", where), chapter=_text(d, "chapter", where),
            section=_text(d, "section", where), revision=_text(d, "revision", where),
            conditions=_text(d, "conditions", where), logic_ref=_text(d, "logic_ref", where), parameters=params,
            severity=Severity(d.get("severity")), effective_date=eff,
            verification_status=VerificationStatus(d.get("verification_status")),
            required_information=_text(d, "required_information", where), is_active=bool(d.get("is_active", True)),
            notes=_text(d, "notes", where), **lists)
        if not isinstance(d.get("is_active", True), bool):
            raise ValueError("'is_active' must be true or false")
    except (ValueError, TypeError, KeyError) as exc:
        raise PackError(f"{where}: {exc}") from None
    if rule.verification_status.is_operational:
        # the operator verifies rules in the application (rule history), never through a file; SYSTEM is the
        # application's own safety principles (security test 2026-12-11: SYSTEM made a pack rule operational)
        raise PackError(f"{where}: a pack cannot carry {rule.verification_status.value} rules")
    return rule


_AC_FIELDS = {"code": str, "name": str, "engine_count": int, "max_crosswind_kt": float, "max_tailwind_kt": float,
              "min_runway_length_m": int, "min_runway_width_m": int, "required_rff_category": int,
              "data_source": str, "approach_category": str, "oma_family": str}


def aircraft_from_dict(d: Any, where: str) -> AircraftType:
    if not isinstance(d, dict):
        raise PackError(f"{where}: not an aircraft type")
    vals: dict[str, Any] = {}
    for k, typ in _AC_FIELDS.items():
        v = d.get(k)
        if v is None:
            if k in ("code", "name"):
                raise PackError(f"{where}: '{k}' is missing")
            vals[k] = "" if typ is str else None
            continue
        if typ is str:
            if not isinstance(v, str):
                raise PackError(f"{where}: '{k}' must be text")
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 1e6:
            # Infinity as a crosswind limit would pass every wind (security test 2026-12-11)
            raise PackError(f"{where}: '{k}' must be a number from 0 to 1000000")
        vals[k] = typ(v) if typ is not str else v.strip()
    if not vals["code"]:
        raise PackError(f"{where}: aircraft code is empty")
    if vals["code"].upper().startswith("DMO"):
        raise PackError(f"{where}: 'DMO' codes are the fictional demonstration aircraft")
    return AircraftType(is_demo=False, **vals)


def make_pack(rules: list[Rule], supersedes: dict[str, list[str]], now: Optional[datetime] = None,
              aircraft: Optional[list[AircraftType]] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    revs = sorted({r.revision for r in rules if r.rule_id.startswith("OMA-") and r.revision})
    return {
        "format": FORMAT, "format_version": FORMAT_VERSION,
        "exported_at": now.replace(tzinfo=None).isoformat(timespec="seconds"),
        "revision": "/".join(revs),
        "notice": "Operator OM-A content - company proprietary. Keep on company computers only; never publish.",
        "supersedes": {k: list(v) for k, v in supersedes.items()},
        "rules": [rule_as_dict(r) for r in rules],
        "aircraft": [{k: getattr(a, k) for k in _AC_FIELDS} for a in (aircraft or []) if not a.is_demo],
    }


def parse_pack(data: Any) -> OmaPack:
    if not isinstance(data, dict) or data.get("format") not in FORMATS:
        raise PackError("This file is not an OM-A rules pack exported by ClearToGo.")
    # Every older format stays readable (operator 2026-12-07: an update never needs a new import - the pack installed
    # on a computer must keep working after any update). Only a NEWER format than this program knows is refused.
    v = data.get("format_version")
    if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= FORMAT_VERSION:
        raise PackError(f"OM-A rules pack format {data.get('format_version')} is not supported by this version "
                        "of the application - update the application or export the pack again.")
    raw = data.get("rules")
    if not isinstance(raw, list) or not raw:
        raise PackError("The pack contains no rules.")
    rules = [rule_from_dict(d, f"rule {i + 1}") for i, d in enumerate(raw)]
    ids = [r.rule_id for r in rules]
    if len(set(ids)) != len(ids):
        raise PackError("The pack lists a rule twice.")
    if not any(i.startswith("OMA-") for i in ids):
        raise PackError("The pack contains no OM-A rule.")
    sup = data.get("supersedes") or {}
    if not isinstance(sup, dict) or not all(isinstance(k, str) and isinstance(v, list)
                                             and all(isinstance(x, str) for x in v) for k, v in sup.items()):
        raise PackError("'supersedes' must map a rule ID to a list of rule IDs.")
    if any(k.upper().startswith("SYS-") for k in sup):
        # the application's safety principles (SYS-001 / SYS-002) can never be switched off by a file
        raise PackError("'supersedes' cannot list the application's safety rules (SYS-).")
    raw_ac = data.get("aircraft") or []  # packs exported before 2026-12-07 have none
    if not isinstance(raw_ac, list):
        raise PackError("'aircraft' must be a list.")
    aircraft = [aircraft_from_dict(d, f"aircraft {i + 1}") for i, d in enumerate(raw_ac)]
    if len({a.code for a in aircraft}) != len(aircraft):
        raise PackError("The pack lists an aircraft type twice.")
    return OmaPack(rules, {k: list(v) for k, v in sup.items()}, str(data.get("exported_at") or ""),
                   str(data.get("revision") or ""), aircraft)


MAX_PACK_BYTES = 50 * 1024 * 1024  # a real pack is well under 1 MB


def read_pack(path: Path) -> OmaPack:
    try:
        if Path(path).stat().st_size > MAX_PACK_BYTES:
            raise PackError("The file is too large to be an OM-A rules pack.")
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:  # ValueError: bad UTF-8 / JSON / a 5000-digit number
        raise PackError(f"The file cannot be read as an OM-A rules pack: {exc}") from None
    return parse_pack(data)


def write_pack(path: Path, rules: list[Rule], supersedes: dict[str, list[str]],
               aircraft: Optional[list[AircraftType]] = None) -> None:
    Path(path).write_text(json.dumps(make_pack(rules, supersedes, aircraft=aircraft), indent=1, ensure_ascii=False),
                          encoding="utf-8")


# ------------------------------------------------------------------ the pack installed on this computer

_cache: dict[str, Any] = {}


def installed_pack_path() -> Path:
    from ..config import data_dir
    return data_dir() / PACK_FILE


def installed_pack() -> Optional[OmaPack]:
    """The imported pack of this computer, or None (missing or unreadable -> no OM-A rules, results UNKNOWN)."""
    path = installed_pack_path()
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    if _cache.get("stamp") != (str(path), stamp):
        try:
            pack = read_pack(path)
        except PackError:
            pack = None
        _cache.update(stamp=(str(path), stamp), pack=pack)
    return _cache["pack"]


def install_pack(source: Path) -> OmaPack:
    """Check the file, then copy it as this computer's OM-A rules pack (the caller syncs the rule base)."""
    pack = read_pack(source)  # raises PackError: nothing changed
    target = installed_pack_path()
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(Path(source).read_bytes())
    tmp.replace(target)
    _cache.clear()
    return pack
