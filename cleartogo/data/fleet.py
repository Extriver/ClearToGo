"""The operator's aircraft families (OM-A table keys) for the type drop-downs.

The installer carries no operator fleet (operator 2026-12-07): the families come from the fleet in the OM-A rules
pack (or the source copy), the aircraft types in the database and the imported authorised airports lists. A new
customer without a pack sees an empty list until the pack is imported. Demo types never appear."""

from typing import Optional


def fleet_families(repo=None) -> list[str]:
    """Sorted OM-A families known on this computer."""
    from ..rules.library import oma_fleet
    fams = {a.oma_family for a in oma_fleet() if a.oma_family and not a.is_demo}
    if repo is not None:
        fams |= {a.oma_family for a in repo.list_aircraft() if a.oma_family and not a.is_demo}
        fams |= set(repo.approval_families_loaded())
    return sorted(f.strip().upper() for f in fams if f and f.strip())


def family_in_name(name: str, families: list[str]) -> Optional[str]:
    """The family named in a file name (e.g. 'Authorized airports XY99.pdf'), if exactly one matches."""
    n = (name or "").upper().replace("-", "").replace(" ", "")
    hits = [f for f in families if f.replace("-", "").replace(" ", "") in n]
    return hits[0] if len(hits) == 1 else None


# ICAO type designators whose first three letters differ from their series (general aviation knowledge, every
# manufacturer's common types - not a fleet). Everything else matches its series by its first three letters
# (A332 -> A33*, B789 -> B78*, E190 -> E19*).
_SERIES = {"A318": "A32", "A319": "A32", "A19N": "A32", "A20N": "A32", "A21N": "A32", "A321": "A32",
           "B38M": "B73", "B39M": "B73", "B37M": "B73", "B3XM": "B73", "BCS1": "BCS", "BCS3": "BCS",
           "A35K": "A35", "A359": "A35", "B77W": "B77", "B77L": "B77", "B772": "B77", "B773": "B77"}


def family_of_type(icao_type: str, families: list[str]) -> str:
    """The family of this computer's fleet an ICAO type designator (from a flight plan) belongs to, or "".

    Exact family first; then the designator's series against each family's series. Only families that exist on
    this computer can be returned, and only when exactly one matches."""
    t = (icao_type or "").strip().upper()
    if not t:
        return ""
    if t in families:
        return t
    series = _SERIES.get(t, t[:3])
    hits = [f for f in families if _SERIES.get(f, f[:3]) == series]
    return hits[0] if len(hits) == 1 else ""
