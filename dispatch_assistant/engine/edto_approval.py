"""EDTO maximum diversion time per registration (pure: no Qt, no database).

- Ops Specs (OM-A 2.3.1, rule OMA-2.3.1-01): EDTO-approved registrations and their maximum diversion time (120 min).
- Operator statement 2026-12-06 (rule OPR-EDTO180-001): some registrations are approved for 180 min; the OM-A is not
  updated yet, so 120 min stays available for them and the dispatcher chooses 120 or 180 per EDTO alternate.
- Maximum diversion distance: OM-A 10.5.2 Table 3 (rule OMA-10.5.2-01); for 180 min where the OM-A gives none, the
  operator value in OPR-EDTO180-001 - otherwise unknown (None), never derived.
"""

from __future__ import annotations

from typing import Optional

R_OPSPEC = "OMA-2.3.1-01"
R_EDTO_OPS = "OMA-10.5.2-01"
R_EDTO180 = "OPR-EDTO180-001"
BASE_MIN = 120


def _norm(reg: str) -> str:
    return (reg or "").upper().replace("-", "").strip()


def approved_180(rules, registration: str) -> bool:
    """Registration approved for EDTO 180 min (operator statement, OPR-EDTO180-001)."""
    regs = rules.param(R_EDTO180, "registrations", []) or []
    return bool(registration) and _norm(registration) in {_norm(r) for r in regs}


def edto_minutes_options(rules, registration: str) -> list[int]:
    """EDTO diversion times the dispatcher can choose for this aircraft: [120] or [120, 180]."""
    return [BASE_MIN, 180] if approved_180(rules, registration) else [BASE_MIN]


def max_diversion_min(rules, family: str, registration: str) -> Optional[int]:
    """Approved maximum diversion time: 180 for OPR-EDTO180-001 registrations, else the Ops Specs value."""
    if approved_180(rules, registration):
        return int(rules.param(R_EDTO180, "max_diversion_min", 180) or 180)
    spec = rules.param(R_OPSPEC, family) if family else None
    mx = spec.get("edto_max_diversion_min") if isinstance(spec, dict) else None
    return int(mx) if mx is not None else None


def diversion_distance(rules, family: str, minutes: int) -> tuple[Optional[float], str]:
    """(maximum diversion distance in NM, source) for the type and time; (None, why) when not known."""
    table = (rules.param(R_EDTO_OPS, "max_diversion_distance_nm") or {}).get(family) or {}
    dist = table.get(str(minutes))
    if dist:
        return float(dist), f"OM-A 10.5.2 Table 3 ({minutes} min)"
    if minutes != BASE_MIN:
        own = (rules.param(R_EDTO180, "max_diversion_distance_nm") or {}).get(family)
        if own:
            return float(own), f"operator value ({R_EDTO180}, {minutes} min)"
        return None, (f"{family or 'this aircraft'} {minutes} min distance not in the OM-A and not entered in rule "
                      f"{R_EDTO180}")
    return None, f"{family or 'this aircraft'} {minutes} min distance not configured (OM-A 10.5.2)"
