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
