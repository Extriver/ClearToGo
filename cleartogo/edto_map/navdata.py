"""Navigation database for the EDTO map route (operator 2026-11-18): the dispatcher's own Navigraph data in X-Plane
12 format, installed with Navigraph FMS Data Manager into the local data folder (``data/navdata``, git-ignored).

Files read (format: X-Plane earth_*.dat, 'I' + version header, one record per line, '99' end):
  earth_fix.dat  lat lon ident terminal_area icao_region type [name]          -> waypoints
  earth_nav.dat  code lat lon elev freq range var ident terminal region name  -> VOR (3) / NDB (2)
  earth_awy.dat  fix1 region1 type1 fix2 region2 type2 dir level base top names(-) -> airway segments
  cycle_info.txt AIRAC cycle and validity

Licensed to the individual subscriber (personal licence): the files are never copied into the repository and the
map states the source and cycle. Used for the planning picture only.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

Node = tuple[str, str]  # (ident, icao region)


@dataclass
class NavData:
    folder: Path
    cycle: str = ""
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    points: dict[str, list[tuple[float, float, str, str]]] = field(default_factory=dict)  # ident -> (lat, lon, reg, kind)
    terminal: dict[str, list[tuple[float, float, str, str]]] = field(default_factory=dict)  # procedure-only fixes
    nodes: dict[Node, tuple[float, float]] = field(default_factory=dict)
    airways: dict[str, dict[Node, set[Node]]] = field(default_factory=dict)

    @property
    def loaded(self) -> bool:
        return bool(self.points)

    def label(self, today: Optional[date] = None) -> str:
        today = today or date.today()
        state = ""
        if self.valid_to and today > self.valid_to:
            state = " - EXPIRED, install the current cycle"
        elif self.valid_from and today < self.valid_from:
            state = " - not yet effective"
        valid = (f", valid {self.valid_from:%d %b} - {self.valid_to:%d %b %Y}" if self.valid_from and self.valid_to
                 else "")
        return f"Navigraph AIRAC {self.cycle or '?'}{valid}{state} (personal licence)"

    def candidates(self, ident: str) -> list[tuple[float, float, str]]:
        """(lat, lon, description) for every waypoint / VOR / NDB with this ident."""
        recs = self.points.get(ident) or self.terminal.get(ident, [])  # terminal fixes only as a last resort
        return [(la, lo, f"Navigraph {kind} {reg}") for la, lo, reg, kind in recs]

    def airway_path(self, name: str, a: str, a_pos: tuple[float, float], b: str, b_pos: tuple[float, float]
                    ) -> Optional[list[tuple[str, float, float]]]:
        """Points strictly between a and b along airway ``name`` (ident, lat, lon), or None if not found."""
        graph = self.airways.get(name)
        if not graph:
            return None
        starts = [n for n in graph if n[0] == a]
        ends = {n for n in graph if n[0] == b}
        if not starts or not ends:
            return None
        start = min(starts, key=lambda n: _d2(self.nodes.get(n), a_pos))
        goal = min(ends, key=lambda n: _d2(self.nodes.get(n), b_pos))
        prev: dict[Node, Optional[Node]] = {start: None}
        q = deque([start])
        while q:
            n = q.popleft()
            if n == goal:
                break
            for m in graph.get(n, ()):
                if m not in prev:
                    prev[m] = n
                    q.append(m)
        if goal not in prev:
            return None
        path = []
        n = prev[goal]
        while n is not None and n != start:
            path.append(n)
            n = prev[n]
        out = []
        for n in reversed(path):
            pos = self.nodes.get(n)
            if pos is None:
                return None
            out.append((n[0], pos[0], pos[1]))
        return out


def _d2(p: Optional[tuple[float, float]], q: tuple[float, float]) -> float:
    if p is None:
        return 1e18
    return (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2


def _records(path: Path):
    with path.open(encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if i < 2:  # 'I' / version + copyright line
                continue
            line = line.strip()
            if not line or line == "99":
                continue
            yield line.split()


def _cycle(nd: NavData) -> None:
    p = nd.folder / "cycle_info.txt"
    if not p.exists():
        return
    t = p.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"AIRAC cycle\s*:\s*(\d{4})", t)
    nd.cycle = m.group(1) if m else ""
    m = re.search(r"Valid \(from/to\)\s*:\s*(\d{2}/[A-Z]{3}/\d{4})\s*-\s*(\d{2}/[A-Z]{3}/\d{4})", t)
    if m:
        try:
            nd.valid_from = datetime.strptime(m.group(1).title(), "%d/%b/%Y").date()
            nd.valid_to = datetime.strptime(m.group(2).title(), "%d/%b/%Y").date()
        except ValueError:
            pass


def load(folder: Path) -> Optional[NavData]:
    """Read the navigation database in ``folder`` (None if earth_fix.dat is not there)."""
    folder = Path(folder)
    fix = folder / "earth_fix.dat"
    if not fix.exists():
        return None
    nd = NavData(folder)
    _cycle(nd)
    for r in _records(fix):
        if len(r) < 5:
            continue
        try:
            lat, lon = float(r[0]), float(r[1])
        except ValueError:
            continue
        ident, region = r[2], r[4]
        if r[3] != "ENRT":  # terminal waypoint (procedures): used only when no en-route point has the name
            nd.terminal.setdefault(ident, []).append((lat, lon, region, f"terminal waypoint {r[3]}"))
            continue
        nd.points.setdefault(ident, []).append((lat, lon, region, "waypoint"))
        nd.nodes[(ident, region)] = (lat, lon)
    nav = folder / "earth_nav.dat"
    if nav.exists():
        for r in _records(nav):
            if len(r) < 10 or r[0] not in ("2", "3"):
                continue
            try:
                lat, lon = float(r[1]), float(r[2])
            except ValueError:
                continue
            ident, region = r[7], r[9]
            kind = "NDB" if r[0] == "2" else "VOR"
            nd.points.setdefault(ident, []).append((lat, lon, region, kind))
            nd.nodes.setdefault((ident, region), (lat, lon))
    awy = folder / "earth_awy.dat"
    if awy.exists():
        for r in _records(awy):
            if len(r) < 11:
                continue
            a, b = (r[0], r[1]), (r[3], r[4])
            for name in r[10].split("-"):
                g = nd.airways.setdefault(name, {})
                g.setdefault(a, set()).add(b)
                g.setdefault(b, set()).add(a)
    return nd


_CACHE: dict[str, tuple[float, Optional[NavData]]] = {}


def cached(folder: Path) -> Optional[NavData]:
    """Load once per process; reload when earth_fix.dat changes (new cycle installed)."""
    fix = Path(folder) / "earth_fix.dat"
    mtime = fix.stat().st_mtime if fix.exists() else -1.0
    hit = _CACHE.get(str(folder))
    if hit and hit[0] == mtime:
        return hit[1]
    nd = load(folder) if mtime >= 0 else None
    _CACHE[str(folder)] = (mtime, nd)
    return nd
