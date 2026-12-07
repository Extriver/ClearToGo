"""Operator 2026-12-07: a customer installs ClearToGo once, gets the operator's data by import, and then
**an update never removes anything and never needs a new import**.

- The program and the data live in different folders (``%LOCALAPPDATA%\\ClearToGo`` / ``ClearToGo-data``): an update
  replaces only the program folder.
- Starting a new version keeps every file of the data folder (license key, key list state, OM-A rules pack, OM-A
  library, waypoints, trip kit) and every record of the database.
- A pack or backup made today imports in every later version (older formats stay readable).
- A later version must not need an OM-A rule that today's packs do not carry: it would make every customer's results
  UNKNOWN until a new import. Adding to ``REQUIRED_OMA_RULES`` is an operator decision (then tell every customer).
"""

import hashlib
import json
import sys

import pytest

from cleartogo.data import backup
from cleartogo.engine.airport_engine import REQUIRED_OMA_RULES, required_rules_missing
from cleartogo.rules import RuleSet, default_rules, oma_pack
from cleartogo.core.enums import RuleSourceType, VerificationStatus
from cleartogo.rules.rule import Rule

# The OM-A rules the calculations needed when customers first received packs (2026-12-07). IDs only.
RELEASED_REQUIRED = {
    "OMA-10.1.4.2-01", "OMA-10.1.4.2.1-01", "OMA-10.1.4.3-01", "OMA-10.1.5.1.1-01", "OMA-10.1.5.1.3-01",
    "OMA-10.1.5.2.1-01", "OMA-10.1.5.2.10-01", "OMA-10.1.5.2.3-01", "OMA-10.1.5.2.4-01", "OMA-10.1.5.2.8-01",
    "OMA-10.1.5.4-01", "OMA-10.1.5.4-02", "OMA-10.1.5.4-03", "OMA-10.1.5.4-04", "OMA-10.1.5.4-05", "OMA-10.1.5.4-06",
    "OMA-10.1.5.4.1-01", "OMA-10.1.7-01", "OMA-10.1.7.4-01", "OMA-10.1.8.2-01", "OMA-10.1.8.2-02", "OMA-10.1.8.3-01",
    "OMA-10.3.18.1.8-01", "OMA-10.3.18.3.4.4-01", "OMA-10.3.18.3.4.4-02", "OMA-10.3.18.3.4.5-01", "OMA-10.5.1-01",
    "OMA-10.5.1.7-01", "OMA-10.5.1.7.5-01", "OMA-10.5.2-01", "OMA-2.3.1-01", "OMA-2.3.3-01", "OMA-2.3.7-01",
    "OMA-6.1.4-01",
}


def test_an_update_never_needs_an_oma_rule_that_existing_packs_lack():
    new = set(REQUIRED_OMA_RULES) - RELEASED_REQUIRED
    assert not new, ("These OM-A rules would be required by the new version but are not in the packs customers "
                     f"already have - every result would turn UNKNOWN until a new import: {sorted(new)}. "
                     "Ask the operator first; if agreed, add them here and tell every customer.")


def _fictional_pack(version: int = 1) -> dict:
    """A pack as exported on 2026-12-07 (format 1), fictional text: the IDs every calculation reads."""
    rules = [Rule(rid, "Fictional rule", "Fictional text for the format test.", RuleSourceType.OMA, "OM-A",
                  parameters={}, verification_status=VerificationStatus.DRAFT) for rid in sorted(RELEASED_REQUIRED)]
    data = oma_pack.make_pack(rules, {})
    data["format_version"] = version
    return json.loads(json.dumps(data))


def test_a_pack_made_today_imports_in_every_later_version():
    pack = oma_pack.parse_pack(_fictional_pack(1))
    assert not required_rules_missing(RuleSet(pack.rules))
    with pytest.raises(oma_pack.PackError, match="not supported"):
        oma_pack.parse_pack(_fictional_pack(oma_pack.FORMAT_VERSION + 1))  # only a NEWER format is refused
    for bad in (0, "1", True, None):
        with pytest.raises(oma_pack.PackError):
            oma_pack.parse_pack(_fictional_pack(bad))


def test_a_backup_made_today_imports_in_every_later_version(tmp_path):
    import zipfile
    for version, ok in ((1, True), (backup.FORMAT_VERSION + 1, False)):
        p = tmp_path / f"b{version}.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr(backup.MANIFEST, json.dumps({"format": backup.FORMAT, "format_version": version}))
            z.writestr(backup.DB_NAME, b"SQLite format 3\x00" + b"\x00" * 100)
        if ok:
            backup.read_backup(p)
        else:
            with pytest.raises(backup.BackupError, match="newer version"):
                backup.read_backup(p)


def _snapshot(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file() and p.suffix not in (".db", ".db-wal", ".db-shm")}


def test_starting_a_new_version_keeps_every_file_and_record(monkeypatch, tmp_path):
    """The installed program (no built-in OM-A) with a customer's imported data: starting it again - as after an
    update - removes or changes nothing, and the OM-A rules stay complete (no new import)."""
    data = tmp_path / "ClearToGo-data"
    data.mkdir()
    monkeypatch.setitem(sys.modules, "cleartogo.rules.oma_rev41", None)
    monkeypatch.setenv("CLEARTOGO_DATA_DIR", str(data))
    oma_pack._cache.clear()
    from cleartogo.ui.services import Services

    # The customer's data, as after the first install + import.
    (data / "oma_rules.json").write_text(json.dumps(_fictional_pack(1)), encoding="utf-8")
    (data / "license.key").write_text("CTG1.customer.key\n", encoding="utf-8")
    (data / "keylist.txt").write_text("CTGL1.list.sig\n", encoding="utf-8")
    (data / "keylist-checked.txt").write_text("sealed\n", encoding="utf-8")
    (data / "waypoints.json").write_text('{"ABCDE": [32.0, 34.0]}', encoding="utf-8")
    (data / "oma_library").mkdir()
    (data / "oma_library" / "customer_oma.pdf").write_bytes(b"%PDF-1.4 fictional")
    (data / "tripkit").mkdir()
    (data / "tripkit" / "tripkit-01-XAAA-XBBB.pdf").write_bytes(b"%PDF fictional chart")
    first = Services(data / "dispatch.db")
    first.repo.sync_default_rules()
    counts = {t: n for t, n in _counts(data)}
    files = _snapshot(data)
    first.repo.db.engine.dispose()

    for _ in range(2):  # the new version starts (twice: first start after the update, then again)
        oma_pack._cache.clear()
        s = Services(data / "dispatch.db")
        s.repo.sync_default_rules()
        rules = RuleSet(default_rules())
        assert rules.has_oma_rules() and not required_rules_missing(rules)
        s.repo.db.engine.dispose()
        assert _snapshot(data) == files
        for table, n in _counts(data):
            assert n >= counts.get(table, 0), f"records removed from {table}"
    oma_pack._cache.clear()


def _counts(data):
    import sqlite3
    con = sqlite3.connect(data / "dispatch.db")
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return [(t, con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]) for t in tables]
    finally:
        con.close()
