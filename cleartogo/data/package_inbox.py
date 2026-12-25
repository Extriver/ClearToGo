"""Flight packages folder: new packages become saved flights automatically (operator 2026-12-24).

The flight planning system (or a mail rule) saves each flight's package in one folder. ClearToGo looks at that folder
at start and every minute; it reads files only - nothing is sent anywhere and no mailbox is opened (operator
2026-12-24). A package is

* a sub-folder holding package files (e.g. 'XY123/'), or
* loose files in the folder itself, grouped by flight and date from their names ('OFP_XY123_23DEC2026_(...).PDF').

A new package is saved as a flight marked 'New package' with what the package gives (flight, route, STD / STA); it is
NOT calculated: the captain category and the dispatcher are not in the package, so the flight is filled in and
calculated when the dispatcher opens it. When newer files arrive for a package already imported, the flight is marked
'Package updated' (a flight not yet opened is simply refreshed). Packages of flights already archived (STD more than
its STA has passed) are not imported by the automatic look (Refresh adds them, to the archive). Files still being copied (changed in the last SETTLE seconds) wait for the next
look.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from ..parsers.flight_package import KINDS, FlightPackage, read_package

UTC = timezone.utc
SETTLE = 20.0                          # seconds without a change before a package is read (automatic look)
SETTLE_REFRESH = 3.0                   # the dispatcher pressed Refresh: read what has stopped changing
_LOOSE = re.compile(r"^([A-Z]+)\d*_([A-Z0-9]{2,8})_(\d{2}[A-Z]{3}\d{4})_", re.I)
_EXT = (".pdf", ".txt")


def sta_passed(sta: Optional[datetime], now: Optional[datetime] = None) -> Optional[bool]:
    """True / False, or None when the STA is not known."""
    if sta is None:
        return None
    if sta.tzinfo is None:
        sta = sta.replace(tzinfo=UTC)
    return sta < (now or datetime.now(UTC))


def is_archived(sta: Optional[datetime], now: Optional[datetime] = None, manual: Optional[bool] = None) -> bool:
    """A flight is in the archive once its STA has passed - never a future flight (operator 2026-12-24). No STA:
    active. ``manual``: the dispatcher's choice - False (moved back to active) always wins; True (archived by hand)
    counts only when the STA has passed or is not known."""
    if manual is False:
        return False
    passed = sta_passed(sta, now)
    if passed is None:
        return bool(manual)
    return passed


@dataclass
class PackageRef:
    key: str                         # sub-folder path, or '<folder>|<flight>_<date>' for loose files
    paths: list[str]                 # what read_package() is given
    newest: float                    # newest modification time of its files
    files: list[str] = field(default_factory=list)


def _package_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in _EXT)


def find_packages(folder: str | Path) -> list[PackageRef]:
    root = Path(folder)
    if not root.is_dir():
        return []
    out: list[PackageRef] = []
    for sub in sorted(p for p in root.iterdir() if p.is_dir()):
        files = _package_files(sub)
        if any((_LOOSE.match(f.name) and _LOOSE.match(f.name).group(1).upper() in KINDS + ("AFP",)) for f in files):
            out.append(PackageRef(str(sub.resolve()), [str(sub)], max(f.stat().st_mtime for f in files),
                                  [str(f) for f in files]))
    groups: dict[str, list[Path]] = {}
    for f in _package_files(root):
        m = _LOOSE.match(f.name)
        if m and m.group(1).upper() in KINDS + ("AFP",):
            groups.setdefault(f"{m.group(2).upper()}_{m.group(3).upper()}", []).append(f)
    for name, files in sorted(groups.items()):
        out.append(PackageRef(f"{root.resolve()}|{name}", [str(f) for f in files],
                              max(f.stat().st_mtime for f in files), [str(f) for f in files]))
    return out


def package_identity(paths: list[str], root: Optional[str | Path] = None) -> tuple[str, float]:
    """(key, newest file time) of a package given as a folder or as files - the same key ``find_packages`` gives, so
    a package imported by hand is not imported again from the packages folder (``root``)."""
    ps = [Path(p) for p in paths if p]
    if len(ps) == 1 and ps[0].is_dir():
        files = _package_files(ps[0])
        return str(ps[0].resolve()), max((f.stat().st_mtime for f in files), default=0.0)
    files = [p for p in ps if p.is_file()]
    if not files:
        return "", 0.0
    newest = max(f.stat().st_mtime for f in files)
    parents = {f.parent.resolve() for f in files}
    if len(parents) != 1:
        return "", newest
    parent = next(iter(parents))
    names = {f"{m.group(2).upper()}_{m.group(3).upper()}" for f in files if (m := _LOOSE.match(f.name))}
    if root is not None and parent == Path(root).resolve():   # loose files of the packages folder itself
        return (f"{parent}|{next(iter(names))}", newest) if len(names) == 1 else ("", newest)
    return str(parent), newest                                 # files of a package sub-folder


def package_sta(pkg: FlightPackage) -> Optional[datetime]:
    """STA of a package: the OFP's scheduled STA (HHMM, on the day of the STD or the next day), else STD + the ATC
    plan's total EET."""
    f = pkg.flight
    std = f.get("std_dt")
    hhmm = f.get("sta") or ""
    if std is not None and re.fullmatch(r"\d{4}", hhmm) and int(hhmm[:2]) < 24 and int(hhmm[2:]) < 60:
        sta = std.replace(hour=int(hhmm[:2]), minute=int(hhmm[2:]), second=0, microsecond=0)
        return sta if sta > std else sta + timedelta(days=1)
    return f.get("sta_dt")


def initial_state(pkg: FlightPackage, ref: PackageRef) -> dict:
    """What the flights list shows before the dispatcher opens the flight (the full import happens on opening)."""
    f = pkg.flight
    std, sta = f.get("std_dt"), package_sta(pkg)
    return {"flight_no": (f.get("number") or "").upper(), "dep": f.get("dep") or "",
            "dest": f.get("fpl_dest") or f.get("dest") or "",
            "std": std.isoformat() if std else "", "sta": sta.isoformat() if sta else "",
            "package": list(ref.paths), "package_key": ref.key, "package_mtime": ref.newest,
            "package_pending": True}


PENDING_RESULT = {"package": "new"}


@dataclass
class ScanResult:
    added: list[str] = field(default_factory=list)       # 'XY123 XAAA-XBBB'
    updated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)     # already flown / not readable
    to_archive: list[str] = field(default_factory=list)  # added, but already past the archive time (Refresh)
    waiting: int = 0                                      # still being copied

    @property
    def changed(self) -> bool:
        return bool(self.added or self.updated or self.to_archive)


def to_read(repo, folder: str | Path, mtime_now: Optional[float] = None, skip_cache: Optional[dict] = None,
            res: Optional[ScanResult] = None, settle: float = SETTLE) -> tuple[list[PackageRef], dict]:
    """Quick look (file times only): the packages that are new or have newer files, and the known ones. ``settle``:
    seconds without a change before a package is read (shorter for the dispatcher's Refresh)."""
    import time
    mtime_now = time.time() if mtime_now is None else mtime_now
    known = repo.flow_packages()                    # key -> {"id", "mtime", "pending", "state", "result"}
    out = []
    for ref in find_packages(folder):
        k = known.get(ref.key)
        if k and ref.newest <= (k["mtime"] or 0) + 0.5:
            continue                                # nothing new
        if skip_cache is not None and skip_cache.get(ref.key) == ref.newest:
            continue
        if mtime_now - ref.newest < settle:
            if res is not None:
                res.waiting += 1
            continue
        out.append(ref)
    return out, known


def apply(repo, ref: PackageRef, pkg: FlightPackage, known: dict, res: ScanResult, now: Optional[datetime] = None,
          skip_cache: Optional[dict] = None, flown_too: bool = False) -> None:
    """Save one package that was read (``read_package``) as a flight, or record why it is not added. ``flown_too``
    (the dispatcher pressed Refresh): a flight already past the archive time is added too - to the archive."""
    now = now or datetime.now(UTC)
    k = known.get(ref.key)
    label = f"{pkg.flight.get('number') or Path(ref.key.split('|')[-1]).name} " \
            f"{pkg.flight.get('dep', '')}-{pkg.flight.get('fpl_dest') or pkg.flight.get('dest', '')}".strip()
    if not pkg.flight.get("number"):
        if not k:
            res.skipped.append(f"{label}: flight not read ({'; '.join(pkg.problems) or 'no OFP / ATC plan'})")
        if skip_cache is not None:
            skip_cache[ref.key] = ref.newest
        return
    sta = package_sta(pkg)
    flown = not k and is_archived(sta, now)
    if flown and flown_too:
        res.to_archive.append(f"{label} (STA {sta:%d %b %H%MZ})")
    elif flown:
        res.skipped.append(f"{label}: already landed (STA {sta:%d %b %H%MZ})")
        if skip_cache is not None:
            skip_cache[ref.key] = ref.newest
        return
    state = initial_state(pkg, ref)
    if not k:
        repo.save_flow(None, state, dict(PENDING_RESULT))
        if not flown:                               # a flown one is listed in res.to_archive
            res.added.append(label)
    elif k["pending"]:                              # not opened yet: just refresh it
        repo.save_flow(k["id"], state, dict(PENDING_RESULT))
        res.updated.append(label)
    else:                                           # already worked on: keep everything, flag the new files
        st = dict(k["state"])
        st.update(package_mtime=ref.newest, package_updated=True)
        result = dict(k["result"])
        result["package_updated"] = True
        repo.save_flow(k["id"], st, result)
        res.updated.append(label)


def scan(repo, folder: str | Path, now: Optional[datetime] = None, mtime_now: Optional[float] = None,
         reader: Optional[Callable] = None, skip_cache: Optional[dict] = None, flown_too: bool = False) -> ScanResult:
    """Import the new / updated packages of ``folder`` as saved flights, in one go (the application reads the
    packages in the background: ``to_read`` -> ``read_package`` -> ``apply``). Safe to call often (only changed
    packages are read). ``skip_cache`` (key -> file time) remembers packages not added, so they are not read again
    until their files change."""
    res = ScanResult()
    refs, known = to_read(repo, folder, mtime_now, skip_cache, res)
    for ref in refs:
        apply(repo, ref, read_package(ref.paths, reader=reader), known, res, now, skip_cache, flown_too)
    return res


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _free_name(target: Path) -> Path:
    """target, or 'target (2)', 'target (3)' ... when it already exists (nothing in the archive is overwritten)."""
    if not target.exists():
        return target
    n = 2
    while (target.parent / f"{target.name} ({n})").exists():
        n += 1
    return target.parent / f"{target.name} ({n})"


def archive_package(state: dict, packages_root: str | Path, archive_root: str | Path) -> Optional[list[str]]:
    """Move an archived flight's package out of the packages folder into the archive folder (operator 2026-12-25).

    A package sub-folder is moved whole; loose files go into '<archive>/<FLIGHT>_<DATE>/'. Only packages inside the
    packages folder are moved (files imported from elsewhere stay where they are); nothing is overwritten.
    Returns the new paths for the flight (``state['package']``), or None when there is nothing to move. Raises OSError
    when a file cannot be moved (e.g. open in another program) - the files already moved are listed in the error."""
    import shutil
    root, arch = Path(packages_root), Path(archive_root)
    paths = [Path(p) for p in (state.get("package") or []) if p]
    if not paths or not root.is_dir() or _inside(arch, root) or _inside(root, arch):
        return None
    if not all(p.exists() and _inside(p, root) and p.resolve() != root.resolve() for p in paths):
        return None
    arch.mkdir(parents=True, exist_ok=True)
    if len(paths) == 1 and paths[0].is_dir():
        dest = _free_name(arch / paths[0].name)
        shutil.move(str(paths[0]), str(dest))
        return [str(dest)]
    files = [p for p in paths if p.is_file()]
    if not files:
        return None
    key = str(state.get("package_key") or "")
    name = key.split("|")[-1] if "|" in key else (files[0].parent.name if files[0].parent.resolve() != root.resolve()
                                                   else (state.get("flight_no") or "package"))
    dest = _free_name(arch / re.sub(r'[<>:"/\\|?*]', "_", name))
    dest.mkdir(parents=True)
    moved = []
    for f in files:
        shutil.move(str(f), str(dest / f.name))
        moved.append(str(dest / f.name))
    old_dir = files[0].parent
    if old_dir.resolve() != root.resolve() and old_dir.is_dir() and not any(old_dir.iterdir()):
        old_dir.rmdir()                     # the emptied package sub-folder
    return moved


def default_folder() -> Path:
    """Default packages folder: '<data folder>/flight_packages' (changeable in Settings > Flight packages)."""
    from ..config import data_dir
    return data_dir() / "flight_packages"


def ofp_route_for(folder: str | Path, callsign: str, dep: str, dest: str) -> list[tuple[str, str, float, float]]:
    """Route log points of this flight's package in the packages folder (the OFP's own flight number, departure and
    destination must match - file names carry the number in another form, e.g. XY01231) - for the Map when a flight
    plan is drawn on its own. [] when none."""
    from ..parsers.flight_package import ofp_route_of_files
    callsign = (callsign or "").upper()
    if not callsign or not Path(folder).is_dir():
        return []
    for ref in sorted(find_packages(folder), key=lambda r: r.newest, reverse=True):
        ofps = [f for f in ref.files if (m := _LOOSE.match(Path(f).name)) and m.group(1).upper() == "OFP"]
        if not ofps:
            continue
        flight, pts = ofp_route_of_files(ofps)
        if pts and (flight.get("number", "").upper(), flight.get("dep"), flight.get("dest")) == (callsign, dep, dest):
            return pts
    return []
