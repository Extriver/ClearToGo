"""OM-A rules pack: the transcribed OM-A rules as a file the dispatcher imports (operator 2026-12-04).

The installer is published in a PUBLIC releases repository, so it must not contain the OM-A (proprietary). The
built-in OM-A rules (``oma_rev41.py``) are left out of the installed application; on a work computer the dispatcher
imports them once with Settings > 'Import OM-A rules...' (a pack file exported on the development computer, or a
data backup). Until then no OM-A rule exists and every result is UNKNOWN (SYS-001).

The pack is plain JSON (no code is ever loaded from it): every rule is checked before it is accepted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..core.enums import RuleSourceType, Severity, VerificationStatus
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

    @property
    def summary(self) -> str:
        oma = sum(1 for r in self.rules if r.rule_id.startswith("OMA-"))
        return (f"{oma} OM-A rules, {len(self.rules) - oma} operator rules"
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
    except (ValueError, TypeError, KeyError) as exc:
        raise PackError(f"{where}: {exc}") from None
    if rule.verification_status == VerificationStatus.VERIFIED:
        # the operator verifies rules in the application (rule history), never through a file
        raise PackError(f"{where}: a pack cannot carry VERIFIED rules")
    return rule


def make_pack(rules: list[Rule], supersedes: dict[str, list[str]], now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    revs = sorted({r.revision for r in rules if r.rule_id.startswith("OMA-") and r.revision})
    return {
        "format": FORMAT, "format_version": FORMAT_VERSION,
        "exported_at": now.replace(tzinfo=None).isoformat(timespec="seconds"),
        "revision": "/".join(revs),
        "notice": "ISRAIR OM-A content - company proprietary. Keep on company computers only; never publish.",
        "supersedes": {k: list(v) for k, v in supersedes.items()},
        "rules": [rule_as_dict(r) for r in rules],
    }


def parse_pack(data: Any) -> OmaPack:
    if not isinstance(data, dict) or data.get("format") not in FORMATS:
        raise PackError("This file is not an OM-A rules pack exported by the ClearToGo.")
    if data.get("format_version") != FORMAT_VERSION:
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
    return OmaPack(rules, {k: list(v) for k, v in sup.items()}, str(data.get("exported_at") or ""),
                   str(data.get("revision") or ""))


def read_pack(path: Path) -> OmaPack:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PackError(f"The file cannot be read as an OM-A rules pack: {exc}") from None
    return parse_pack(data)


def write_pack(path: Path, rules: list[Rule], supersedes: dict[str, list[str]]) -> None:
    Path(path).write_text(json.dumps(make_pack(rules, supersedes), indent=1, ensure_ascii=False), encoding="utf-8")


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
