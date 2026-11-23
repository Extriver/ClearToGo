# Security test (penetration test) — 2026-11-23

**Target:** Flight Dispatch Operations & Compliance Assistant v0.2.0, commit `55d7d53` plus the fixes below.
**Tester:** Claude (AI assistant), at the owner's request, on the owner's PC.
**Regression tests:** `tests/test_security.py` (54 tests, one group per fixed finding).

> **This test does not show that the application is secure.** It shows what was tried, what was found, and what was
> fixed. Several weaknesses are still open (see "Remaining risks"), and some areas were not tested at all.

## 1. Executive summary

The application is a single-user desktop program with no network code, no login and no AI component. That removes
most classic attack surface: there is no server to attack, no credentials to steal and no remote input. The
realistic threats are (a) **hostile or damaged input** pasted or imported by the dispatcher, and (b) **another
program or person changing the local files** (database, rule values, the program itself).

Fifteen findings: **high: 2 fixed, 1 mitigated, 1 open; medium: 3 fixed, 1 open; low: 2 fixed, 3 open;
2 informational.** No critical finding: nothing found lets an imported file or pasted text run code or write files.

The three most important results:

1. **A rule value of `NaN` or an empty inexperienced-captain crosswind cap produced a false VALID** (PT-01, PT-02).
   The rule editor accepted both. An alternate below its minima was shown as VALID. Fixed, with tests.
2. **Operational values can be changed in the database file with no trace** (PT-04, PT-10). Rules now show a warning
   when they differ from their last recorded change. Approach minima, airport data and saved flights still have no
   change history: this needs a new database table, which is your decision.
3. **Where the program is installed decides who can change it** (PT-09). In `C:\AI Projects\...` every Windows
   account on the PC can modify the program files and the database. Not fixed: it is a deployment setting.

## 2. Scope

| Area | Status |
|---|---|
| Source code (`dispatch_assistant/`, 23,000 lines), all parsers, engine, repository, UI handlers | Tested |
| SQLite database: injection, corruption, tampering, locking | Tested |
| Text and PDF import (TAF, NOTAM, briefing, approval list, OM-A), zip scan for the EDTO map | Tested, with limits (section 7) |
| Rule editing and rule deactivation | Tested |
| HTML reports (stored and exported) | Tested |
| Dependencies | Tested (`pip-audit`, 2026-11-23) |
| File permissions of the data and program folders | Inspected (`icacls`), not changed |
| Authentication, roles, sessions | Not applicable: the application has none |
| External APIs, network, update service | Not applicable: no network code exists (searched for `socket`, `urllib` requests, `requests`, `httpx`, `QNetwork`) |
| AI / prompt injection | Not applicable: no AI is used; NOTAM interpretation is rule-based code |
| Packaged executable, installer, DLL search order | Not tested: no packaged build exists |

**Safety of the test.** All dynamic tests ran against temporary databases in a scratch folder (`DISPATCH_DATA_DIR`
or `tmp_path`). The real database was copied once to the scratch folder to check the new warning for false alarms;
the copy was deleted. No operational data was changed. Nothing outside this PC was contacted except PyPI's
vulnerability database (package names and versions only).

## 3. Methodology

1. **Reconnaissance:** file inventory, data-flow map, search for dangerous functions (`eval`, `exec`, `pickle`,
   `subprocess`, `os.system`, `yaml.load`, raw SQL, `setHtml`, file writes).
2. **Static review** of every place that reads a file, writes a file, builds SQL or builds HTML.
3. **Dynamic tests** with five throw-away scripts:
   - parser fuzzing: 11 parsers x about 50 hostile inputs (540 cases), each timed;
   - rule tampering: every rule deactivated, and every rule value (including nested table cells) replaced by
     `null`, `NaN`, text, list and table, in five to six weather scenarios, comparing every check result;
   - HTML injection: a script/image payload in every text field of a flight, its airports, rules and reports;
   - database: injection strings through nine entry points, hostile minima values, damaged rows, direct edits,
     a locked file, truncated and random files;
   - files: eight malformed or disguised PDFs, a compressed-bomb zip with a path-traversal member, hostile cache files.
4. **Validation:** a finding is listed as confirmed only if it was reproduced.
5. **Fix, regression test, retest:** every fix has a test that fails on the old code; the fuzzers were rerun.

## 4. Findings summary

| ID | Severity | Title | Status |
|---|---|---|---|
| PT-01 | High | `NaN` / `Infinity` in a rule value gives a false VALID | Fixed |
| PT-02 | High | Empty inexperienced-captain crosswind cap is silently skipped | Fixed |
| PT-04 | High | A rule changed in the database file is not noticed | Mitigated (detection, not prevention) |
| PT-09 | High | Program and data folder writable by every Windows account | **Open** (deployment) |
| PT-03 | Medium | Rule checks only in the edit form, not where the rule is stored | Fixed |
| PT-05 | Medium | Approach minimum of 0 m and malformed numbers accepted | Fixed |
| PT-06 | Medium | A 200 KB file of empty lines freezes the application for 50-100 s | Fixed |
| PT-10 | Medium | No change history for minima, airports, aircraft, saved flights, deletions | **Open** (needs your decision) |
| PT-07 | Low | A damaged database gives no message; error dialog could fail without a console | Fixed |
| PT-08 | Low | Input hardening: ICAO characters, search wildcards, non-PDF read as PDF, cache file | Fixed |
| PT-11 | Low | No database backup | **Open** |
| PT-12 | Low | EDTO map learns waypoints from every zip / xml in Downloads | **Open** (documented design) |
| PT-13 | Low | Dependencies not pinned; extra packages in the environment | **Open** |
| PT-14 | Info | Deactivating DEMO-WX-008 removes the significant-weather caution | Question for you |
| PT-15 | Info | No application log file | Recommendation |

## 5. Detailed findings

### PT-01 — High — `NaN` / `Infinity` in a rule value gives a false VALID (fixed)

- **Where:** `rules/rule.py` (`RuleSet`), every engine comparison that uses a rule value.
- **Description:** Python's JSON reader accepts `NaN` and `Infinity`. The rule editor only checked "is it valid
  JSON". `NaN` compares false with everything, so "ceiling below required" was never true.
- **Evidence:** with weather `1500 m, BKN003` at the alternate (baseline: Weather INVALID):
  `OMA-10.1.5.4-03 npa_ceiling_add_ft = NaN` -> alternate Weather **VALID**;
  `OMA-10.5.1.7-01 precision.ceiling_add_ft = NaN` -> EDTO alternate Weather **VALID**.
- **Reproduce (old code):** Operational Rules -> edit `OMA-10.1.5.4-03` -> set `"npa_ceiling_add_ft": NaN` -> save.
- **Impact:** an unsuitable alternate or EDTO alternate shown as meeting the weather minima. The edit is recorded
  in the rule history, but looks like a typing slip.
- **Fix:** `RuleSet` replaces every non-finite number by "missing" and adds a warning; the engine then reports
  UNKNOWN. `Repository.update_rule` and the edit form refuse `NaN` / `Infinity`.
- **Retest:** `test_pt01_*` pass; the nested-value fuzz no longer finds a path to VALID through `NaN`.

### PT-02 — High — Empty inexperienced-captain crosswind cap is silently skipped (fixed)

- **Where:** `engine/checks.py`, `_crosswind_limit`.
- **Description:** `if cap is not None and cap < limit` — when the rule held `"max_crosswind_kt": null`, the 25 kt
  cap (OM-A 10.1.5.2.10) was not applied and the higher aircraft limit was used, with no remark.
- **Evidence:** inexperienced captain, 30 kt across the runway: baseline INVALID, with `null` -> **VALID**.
- **Fix:** a cap that is not a number makes the crosswind limit unknown -> UNKNOWN, with the reason shown.
- **Retest:** `test_pt02_*` (null, NaN, text, true) pass.
- **Note:** in the same fuzz, every other rule value set to `null` or text gave UNKNOWN, an internal-error UNKNOWN,
  or a refused assessment — never VALID for the airport.
- **Observed, not changed:** when the wind check cannot be evaluated (damaged tailwind / crosswind / narrow-runway
  value), the wind check is UNKNOWN and the airport is UNKNOWN, but the separate Weather check may read VALID,
  because it then considers every runway instead of the wind-usable ones (14 cases after the fix, all with the
  airport at UNKNOWN). The airport result is safe; the Weather line alone could be misread.

### PT-03 — Medium — Rule checks only in the edit form (fixed)

- **Where:** `ui/pages/rules.py` `_validate` versus `data/repository.py` `update_rule`.
- **Description:** "VERIFIED needs source, chapter/section and revision" and "parameters must be an object" were
  enforced by the dialog only. Any other caller of `update_rule` could store anything.
- **Fix:** `rule_problems()` in the repository refuses: non-object parameters, `NaN` / `Infinity`, a value of another
  kind than the built-in rule holds (text where a number is read, and so on), and VERIFIED without references. The
  form uses the same function. An empty value (`null`) is still accepted: it means "missing".
- **Retest:** `test_pt03_*` pass.

### PT-04 — High — A rule changed in the database file is not noticed (mitigated)

- **Where:** `data/dispatch.db`, table `rules`.
- **Description:** the rule history is written by the application. A change made with any SQLite tool bypassed it.
  For un-edited DRAFT rules the next start silently restored the built-in value; for operator-edited or VERIFIED
  rules — the intended operational state — nothing noticed the change.
- **Evidence:** `UPDATE rules SET parameters=...` raised the crosswind cap to 99 kt; the application used it and
  showed nothing.
- **Fix:** `Repository.rule_integrity_issues()` compares every rule with its last history entry. A difference is
  shown in red in the top banner on every page, listed on the Operational Rules page, and printed on every
  assessment report made with that rule base. Saving the rule again with a reason clears it.
- **Limit — stated plainly:** this is tamper *evidence* for ordinary edits. Someone who also rewrites the history
  table is not detected. A local file that the user can write cannot be made tamper-proof by the same program.
- **Retest:** `test_pt04_*` pass; no false alarm on a copy of the real database (60 rules, 61 history entries).

### PT-09 — High — Program and data folder writable by every Windows account (open)

- **Where:** `C:\AI Projects\~Public Projects\Dispatch\` — `icacls data` shows `Authenticated Users:(M)`.
- **Description:** folders created directly under `C:\` inherit "modify" for every signed-in account. Another
  account on this PC can change `dispatch.db` (rules, minima), the Python source, or the packages in `.venv`.
  Changed code runs as the dispatcher the next time the application starts.
- **Impact:** on a PC with one Windows account: little. On a shared operations PC: full control of the results and
  code execution as the dispatcher. That is why it is rated high.
- **Not fixed because** it is a property of the folder, not of the code, and changing Windows permissions on your
  PC was outside what a test should do.
- **Required action:** before operational use, install under the user profile or `Program Files` (program, read-only
  for users) and keep the data in `%LOCALAPPDATA%\DispatchAssistant` (the packaged mode already does this), or
  remove the `Authenticated Users` entry from the folder.

### PT-05 — Medium — Approach minimum of 0 m and malformed numbers accepted (fixed)

- **Where:** `core/units.py` `parse_number` / `make_visibility`, `core/models.py` `ChartMinima.validate`.
- **Evidence (old code, `Repository.save_chart`):** RVR `0`, `0.4`, `1e-9`, VIS `0`, `0/1 SM` were all stored as a
  minimum of **0 m**; `5_5_0`, `+550`, `1e5` and Arabic-Indic digits were read as numbers; `inf` and a 5,000-digit
  number raised an unhandled error; `DH = True` was stored as 1 ft.
- **Impact:** a typing slip (`0` instead of `800`) gave a published minimum that any weather satisfies.
- **Fix:** numbers are plain ASCII digits with bounded length (optional decimal part or fraction); a minimum of 0 m is
  refused; heights must be whole numbers.
- **Retest:** `test_pt05_*` pass; none of the 4 charts in the real database is affected.

### PT-06 — Medium — A file of empty lines freezes the application (fixed)

- **Where:** `parsers/briefing.py`, `_PB_START = ^\s*AERODROME INFORMATION\s*$` with multi-line search.
- **Evidence:** 200,000 line breaks (200 KB): `split_briefing` 49 s, `convert_pilot_briefing` 99 s; the time
  grows with the square of the size. The window does not respond meanwhile.
- **Fix:** the pattern now matches blanks on the same line only. Same input: under 1 s.
- **Retest:** `test_pt06_*` pass; all 540 parser fuzz cases finish in under 1 s with no error.

### PT-10 — Medium — No change history outside the rules (open)

- **What has no trace today:** approach minima (Approach Minima Database), airport data and region, aircraft
  limits, approval lists (import replaces the active list), "Checked" ticks restored from a saved flight, and
  **deleting an assessment** from the history (the record and its stored inputs disappear).
- **Also:** stored reports are plain HTML in the database with no checksum; an edited report is displayed and
  exported as it is.
- **Why not fixed:** it needs a new table (a general change log) and decisions about what to record. Project rules
  say database schema changes are asked first.
- **Recommended:** one append-only `change_log` table (when, what, before, after, reason), written by the repository
  for every save and delete of the items above; "delete assessment" becomes "mark as withdrawn".

### PT-07 — Low — Damaged database gives no message (fixed)

- **Evidence:** one rule row with an unknown `severity`, a truncated file, or a random file -> `Services()` raises.
  `run.bat` starts `pythonw` (no console), so the application simply did not appear. The error hook wrote to
  `stderr` first; with no console, or a character the console cannot print, the hook itself would fail before the
  dialog.
- **Fix:** start-up failure shows a dialog with the database path and what to do. The error hook no longer depends
  on `stderr`. The application still refuses to start on a damaged rule base: that is deliberate (fail closed).
- **Retest:** `test_pt07_*` pass.

### PT-08 — Low — Input hardening (fixed)

| Item | Before | After |
|---|---|---|
| ICAO code in `save_airport_header` | full-width or Cyrillic look-alike letters accepted | ASCII `A-Z 0-9` only |
| OM-A search | `%%` or `__` matched every page (SQL wildcards) | typed text searched literally |
| PDF import | an HTML file named `.pdf` was opened as a document and its text imported | only real PDFs |
| `waypoints.json` | any JSON values loaded as coordinates | numbers in range only |

Retest: `test_pt08_*` pass.

### PT-11 — Low — No database backup (open)

The database holds everything typed by hand (minima, airports, rule edits). SQLite commits are atomic, and a
locked file gives a clear error after 5 s, but there is no copy if the file is damaged or deleted.
**Recommended:** copy the database to `data/backups/` at start-up (SQLite backup API), keep the last 10.

### PT-12 — Low — Waypoints learned from the Downloads folder (open, documented design)

`ui/pages/edto_map.py` reads every `.zip` and `.xml` in `~/Downloads` and stores any
`<Waypoint ...><Coordinates>` it finds; a later file overwrites an earlier position. Downloads is where browser and
e-mail files land. Effect is limited to the map picture, and installed navigation data takes priority.
Zip handling itself is safe (members are read in memory, size-limited, never extracted; a traversal name had no
effect). **Recommended:** a dedicated import folder, or show which file a position came from.

### PT-13 — Low — Dependencies (open)

- `pip-audit` on the installed versions (PySide6 6.12.0, SQLAlchemy 2.1.9, PyMuPDF 2.1, and others): **no known
  vulnerabilities** on 2026-11-23.
- `requirements.txt` uses `>=` with no lock file or hashes: a new install takes whatever is newest.
- The environment holds packages the application does not import (`onnxruntime`, `numpy`, `pymupdf4llm`,
  `pymupdf_layout`, `PyYAML`, `networkx`, PySide6 WebEngine). Each is extra code that is never needed.
- **Recommended:** a pinned lock file with hashes; a clean environment from it; repeat `pip-audit` before releases.
  Not done here: reinstalling the environment could change behaviour and should be a deliberate step.

### PT-14 — Info — Deactivating DEMO-WX-008

Switching this rule off (through the editor, recorded in the history) turns the Weather check from CONDITIONAL to
VALID when thunderstorms are forecast. Deactivating any other rule never improved an airport result in the test.
This may be intended for an advisory demo rule; it is listed so that the decision is yours.

### PT-15 — Info — No log file

Nothing is logged, so nothing sensitive can leak through logs. It also means errors seen by a dispatcher cannot be
examined later. A small rotating error log in the data folder would help support.

## 6. Tested and found sound

- **SQL injection:** all queries are built by SQLAlchemy with bound parameters. Injection strings through nine
  repository entry points had no effect. The only raw SQL is the additive migration, built from the code's own
  table definitions.
- **Code execution:** no `eval`, `exec`, `pickle`, `subprocess`, `os.system` or YAML loading anywhere.
- **HTML injection:** a script/image payload placed in the flight number, registration, captain name, remarks,
  airport names, runway and approach fields, METAR, TAF, NOTAM text and ID, data source and rule fields came out
  escaped in the full report, the minima summary and the TAF / NOTAM sections (0 raw tags in 83,000 characters).
- **Path traversal / file overwrite:** files are written only to a path chosen in a save dialog, or to the OM-A
  library under a name built from a checksum and the file's base name.
- **Rule deactivation:** deactivating any of the 60 rules never moved an airport to VALID (results moved to
  UNKNOWN).
- **Secrets:** none in the code or in the 22 commits; `.gitignore` covers the database, PDFs and the data folder.
- **PDF handling:** random, empty, truncated, encrypted, 3,000-page and oversized-page PDFs were refused or read
  without a crash or long delay.

## 7. Limits of this test

- **Tested with limits:** the PDF library (MuPDF, native code) was given eight structural test files, not a
  memory-safety fuzz campaign. The UI was driven headless through its functions, not by clicking. Rule tampering
  used fictional airports in five to six weather scenarios; USA / Canada tables, RFF, take-off minima and fuel
  rules were not exercised by the tamper fuzz. Locking was tested with one external writer.
- **Not tested:** packaged executable and installer, DLL search order, power-loss durability, a database on a
  network share with several users, multi-gigabyte input files.
- **Unable to verify:** whether `pythonw` started from `run.bat` on other PCs has a usable error stream (the code
  no longer depends on it).

## 8. Recommendations, in order

1. Decide the installation layout and folder permissions before operational use (PT-09).
2. Approve a change-log table for minima, airports, aircraft, approval lists and deletions (PT-10).
3. Add a start-up database backup (PT-11).
4. Pin dependencies with hashes and rebuild the environment from the lock file (PT-13).
5. Decide whether advisory rules may be deactivated without a visible remark on the result (PT-14).
6. Give the EDTO map its own import folder (PT-12); add an error log (PT-15).

## 9. Final assessment

For a local, offline, single-user tool the code is in reasonable shape: no injection, no code-execution path from
input, consistent HTML escaping, and a fail-safe default (UNKNOWN) that held up under most tampering. The weak side
is **integrity of the local data**: until this test, a wrong or hostile rule value could produce a false VALID, and
almost nothing recorded who changed what outside the rule editor. The first is fixed; the second is only partly
addressed. The application should not be treated as having a trustworthy audit trail until PT-09 and PT-10 are
resolved.
