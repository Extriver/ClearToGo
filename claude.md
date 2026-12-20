# Project guidance: ClearToGo - dispatch compliance check

Python 3.12 · PySide6 · SQLite/SQLAlchemy · pytest. Venv: `.venv\Scripts\python.exe`.
Run: `.venv\Scripts\python.exe -m cleartogo` (or `run.bat`). Tests: `.venv\Scripts\python.exe -m pytest`.
Status / roadmap / information still needed: `docs/PROJECT_STATUS.md`. Keep it updated at the end of every stage.

## Non-negotiable safety rules
- Never invent OM-A requirements, weather, NOTAMs or regulatory values. Unknown → PLACEHOLDER rule + UNKNOWN result.
- Missing, stale or unparseable data → UNKNOWN, never VALID (rule SYS-001).
- Uninterpretable NOTAMs → CONDITIONAL + manual review, never ignored (SYS-002). Always keep the raw text.
- Status precedence: INVALID > UNKNOWN > CONDITIONAL > VALID.
- Every operational value goes in a `Rule` (rules/library.py or DB) with source / chapter / section / revision.
  Only mark a rule VERIFIED with full references.
- Do not derive regulatory applicability from geography. Exception: where the OM-A itself gives explicit
  "USA only" / "Canada only" provisions, they are keyed on the airport country (`AirportInfo.region`).
- Demo data uses fictional `X***` airports and `DMO*` aircraft. Keep it clearly labelled.
- Business logic stays out of `ui/`. The engine stays pure (no Qt/DB imports).
- Navigraph data in `data/navdata/` is licensed to the user personally: never commit, copy into the repo or send it
  externally (like the OM-A). Tests use small fictional nav files.
- Jeppesen Trip Kit PDFs in `data/tripkit/` (and their `minima-cache.json`) are licensed to the company: never commit,
  copy into the repo or send externally. The app only READS them (`data/jeppesen_tripkit.py`, `data/tripkit_import.py`; runways from the 10-9
  airport charts: `data/jeppesen_runways.py`, `data/runway_import.py`); imported minima and runways are NOT VERIFIED. The trip kit link (access token) is a credential: never store it in the project.
  Tests draw fictional charts.
- **No live data feeds** (operator decision), with SEVEN exceptions. (1) NAT track messages downloaded from the FAA
  NMS (`online/nat_fetch.py`, rule OPR-NAT-001, operator 2026-11-30) for the 'NAT tracks' window and the EDTO Map track overlay (2026-12-04) - information only.
  (2) TAFs downloaded from aviationweather.gov for 'Generate TAFs' (TAF box, operator 2026-11-30; also automatically when Calculate is pressed, operator 2026-12-20) and the
  'Suggest EDTO airports / alternates' window (operator decision 2026-11-29, rule OPR-WXN-001, `online/taf_fetch.py`),
  and TAFs + METARs on the Weather tab for decoding only - never passed to a flight (operator 2026-12-04, rule
  OPR-WXD-001, `fetch_metars`).
  Downloaded TAFs reach the flight only when the dispatcher adds the airport, with a source line; they are then
  acceptable for the dispatch (Q45a). (3) Jeppesen Trip Kits downloaded with the company trip kit link (`online/tripkit_fetch.py`, rule OPR-TKD-001,
  operator 2026-12-04) for the minima import; the link is kept only in the Windows user settings if the dispatcher ticks
  'Remember'; a refused link = 'trip kit link expired' popup. NOTAMs are never downloaded. Weather/NOTAMs are otherwise pasted by the dispatcher; airport minima are entered manually. Requests carry
  ICAO codes and a generic client name only. (4) Application updates: the installed application reads the release
  list of the public repo Extriver/ClearToGo-releases (Velopack, `online/app_update.py`, rule OPR-UPD-001, operator
  2026-12-04) at start / every hour (2026-12-05) / 'Check for updates' - no flight, weather or user data is sent. (5) The
  OurAirports runway list (`online/runway_fetch.py`, rule OPR-RWY-001, operator 2026-12-05) on Settings > 'Import
  Runway Records' (or from a file). Reference runways (bundled `resources/runways.csv` or the imported
  `<data>/runways.csv`) are used only where no runways are entered, NOT VERIFIED, never stored, and wind on them is at
  most CONDITIONAL. (6) The license key list (`online/keylist.py`, rule OPR-LIC-001, operator 2026-12-07): the signed list of valid key fingerprints (padded with dummies) from the PUBLIC repo Extriver/license-lists-public (`cleartogo/keylist.txt`, raw.githubusercontent.com), read at start and every hour with no access code (operator 2026-12-07: nothing secret in the program to extract; the signature protects the list). A revoked or deleted key stops ClearToGo; offline, the last list for 7 days (sealed state, GitHub server time - no clock rollback). (7) The destination temperature forecast from MET Norway Locationforecast (`online/temp_fetch.py`, rule OPR-TMP-001, operator 2026-12-20) for the fuel tankering advice (`engine/tankering.py`, Dispatch Flow 'Temperature' tab): only lat/lon (4 decimals) and a generic User-Agent are sent; attribution 'MET Norway' shown; advice only, never minima. Do not add any other network data retrieval.
- **Installed application / public releases (operator 2026-12-04).** Every push to main runs
  `.github/workflows/release.yml` -> PUBLIC repo Extriver/ClearToGo-releases. The installer must carry NO OM-A content:
  `rules/oma_rev41.py` is excluded from the build (Nuitka-compiled since 2026-12-06: `--nofollow-import-to`; the build
  also runs `ClearToGo.exe --self-test`) and `packaging/check_no_oma.py` stops the release if OM-A rule text,
  a PDF or a database is found. Never move OM-A text or values into other modules (they would be published); keep
  them in `oma_rev41.py`. On work computers the OM-A rules come from an imported pack (`rules/oma_pack.py`,
  Settings > OM-A rules) or a data backup (`data/backup.py`); without them every result is UNKNOWN. New OM-A rules
  reach the work computers only through a new pack/backup - tell the operator when `oma_rev41.py` changes.
- **Name: ClearToGo** (rebrand from 'Dispatch Assistant', operator 2026-12-06; package `cleartogo`). Velopack pack id
  `ClearToGo` installs the program in `%LOCALAPPDATA%\ClearToGo` (deleted on uninstall); the data folder is
  `%LOCALAPPDATA%\ClearToGo-data` (`config.DATA_FOLDER`). Never make them the same folder. `data/rebrand.py` copies the old
  `%LOCALAPPDATA%\DispatchAssistant` data once; old pack / backup formats still import.

- **Customers: install fresh, import once, updates never remove anything (operator 2026-12-07).** A new customer
  installs an empty program (fictional demo data only, no OM-A) and gets the operator's data by import (data backup
  and/or OM-A rules pack). An update must never delete, reset or re-require anything: data stays in
  `ClearToGo-data` (never in the program folder); pack and backup formats stay readable forever (raise
  `FORMAT_VERSION` only with code that still reads every older format); never add to
  `airport_engine.REQUIRED_OMA_RULES` a rule that customers' packs lack (`tests/test_updates_keep_data.py` stops it -
  operator decision first). Database changes stay additive.
- **License keys (operator 2026-12-06, product is sold).** `cleartogo/licensing.py` (offline Ed25519 check, public key
  only). The PRIVATE signing key lives in `%USERPROFILE%\ClearToGo-license-keys` - never copy it into the project, commit
  it, print it or send it anywhere; never put it in the installer. Keys are made with the separate License Manager program
  (`c:\AI Projects\License Manager`, one program for ClearToGo, OCC Hub and CabinReady; not in this repo).
  The releases repo Extriver/ClearToGo-releases is PUBLIC again (operator 2026-12-07, after the no-operator-data and
  no-access-code checks): installed copies update from it without a login. Useless without a key.
- **No operator information in the installer (operator 2026-12-07).** No operator name, flight numbers (6H/ISR),
  registrations (4X-...) or fleet in any shipped string (`tests/test_no_operator_data.py` checks every module except
  `oma_rev41.py`; `check_no_oma.py` scans the compiled build). Operator data lives in `oma_rev41.py` and reaches work
  computers in the OM-A pack: EDTO 180 registrations (OPR-EDTO180-001), the fleet types (`oma_aircraft`, pack key
  `aircraft`), the home country (`OMA-2.3.7-01` `home_countries`). Examples use fictional values (XY123, ABC971).
  Every OM-A rule the engine reads is in `airport_engine.REQUIRED_OMA_RULES`: a missing one = UNKNOWN.
- **ClearToGo Setup Builder ships in the installer (operator 2026-12-12)**: `setupbuilder/` (this repo is now its home),
  `ClearToGo.exe --setup-builder`, Start menu folder 'ClearToGo' with both shortcuts (`cleartogo/shortcuts.py`;
  the program path is `config.program_exe()` - never `sys.executable`, which Nuitka sets to a missing python.exe), licensed with the ClearToGo key.
  No network in it beyond ClearToGo's license check; no operator data in it (checked by `test_no_operator_data`).

## Working with the OM-A (Phase 2)
- The operator has **no OM Part B**: all data must come from the OM-A. Where the OM-A says "refer to OM part B"
  (e.g. tailwind limit), treat the value as missing, make it a configurable rule parameter (None), and ask.
- The Ops Specs (2.3.1, p.53-55, scanned images) are binding approvals (EDTO per registration, LVO approvals).
- OM-A Rev 41 (`OMA_REV41.pdf`, 924 pp.) is registered and indexed in the app DB (OM-A Library). The original is in
  the user's Downloads. A copy is in `data/oma_library/` (local only; proprietary, never commit or send externally).
- Revisions are **per chapter** (ch.10 Rev 41 10-AUG-2026; ch.1-3, 5-7, 9 Rev 40; ch.11 Rev 39; ch.4, 8, 12-15 Rev 38).
  Record the revision of the page the rule comes from.
- Many tables are **embedded images** (e.g. 10.1.7.4 TAF table p.355, crosswind tables p.613-615, page-split tables).
  Text extraction misses or scrambles them. Render the page with PyMuPDF (`page.get_pixmap`, rotate if needed) and
  read it visually before transcribing. Never infer a missing cell.
- OM-A rules go in `rules/oma_rev41.py` as **DRAFT** (operator verifies them in the UI). Add the PDF page in `notes`.
  List the rules they replace in `SUPERSEDES`. Update `docs/OMA_REQUIREMENTS_REGISTER.md`.
- Interpretation questions go in the register (Q-list). Do not decide them silently.

## Conventions
- New check = function in `engine/checks.py` + entry in `AIRPORT_CHECKS` + tests (`tests/test_oma_rules.py`).
- Planning minima logic lives in `engine/minima.py` (options are evaluated; best one used).
- Published approach minima (manual Jeppesen entries) live in the Approach Minima Database (`ApproachChart`/`ChartMinima`,
  `engine/charts.py`). They are landing minima only; keep VIS and RVR separate (`core/units.py`, OMA-10.1.5.2.8-01).
- Minima order (one engine): published -> OM-A lowest minima + NOTAM equipment penalties (`engine/landing_minima.py`)
  -> planning increments by purpose (`engine/minima.py`) -> forecast comparison (`checks._compare`). Record every
  step (CalcStep with rule ref); undefined interactions are flagged for review, never combined silently.
- New rule IDs: `OMA-<section>-<nn>` for OM-A rules.
- Default rules sync into the DB at start: new rules are inserted, unedited DEMO/PLACEHOLDER rules are updated or
  superseded, and operator-edited rules are never overwritten.
- Schema changes: add columns to the ORM. `Database._add_missing_columns` migrates existing DBs additively.
  JSON dict columns need `info={"json": "object"}`.
- Headless UI test: QT_QPA_PLATFORM=offscreen (set QT_QPA_FONTDIR=C:/Windows/Fonts for screenshots).
