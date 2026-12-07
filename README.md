# ClearToGo - dispatch compliance check

Windows desktop decision-support tool for airline flight dispatchers. It assesses departure, destination
and alternate airports as VALID / CONDITIONAL / UNKNOWN / INVALID, and explains each result.

> **Decision-support tool. Not an approved dispatch release system.** Phase 1 contains no OM-A content.
> Every operational parameter is either DEMO (fictional) or a PLACEHOLDER awaiting the airline's documentation.

## Run (Windows)

Double-click `run.bat`. Or, from a terminal in this folder:

```
.venv\Scripts\python.exe -m cleartogo
```

First-time setup on a new PC (Python 3.11+ required):

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The database is created at `data\dispatch.db` and seeded with fictional demo airports (XDMA-XDMD),
demo aircraft types (DMO1, DMO2) and the preliminary rule library.

## Installed application (work computers)

Every push to `main` builds an installer and publishes it to the public repo
https://github.com/Extriver/ClearToGo-releases (`.github/workflows/release.yml`, version 1.0.<commits>).
**The installer contains no OM-A content.** `rules/oma_rev41.py` is left out of the build, and
`packaging/check_no_oma.py` stops the release if any OM-A text, PDF or database is found in it.

**One-time setup (GitHub)**
1. Create the public repo `Extriver/ClearToGo-releases` with a README (so it has one commit).
2. Create a fine-grained token: Repository access = `ClearToGo-releases` only; Permissions > Contents = Read and write.
3. In this repo, open Settings > Secrets and variables > Actions > New repository secret.
   Name it `RELEASES_TOKEN` and paste the token as the value.
4. Push to `main`, or start the "Release" workflow by hand (Actions tab).

**Work computer**
1. Download `ClearToGo-win-Setup.exe` from https://github.com/Extriver/ClearToGo-releases/releases/latest
   and run it. It installs per user and needs no admin rights.
2. On this (development) computer, open Settings > Data backup > **Export data backup...**. The file holds the
   database, the OM-A library, the OM-A rules and the waypoints. It is company-confidential, so move it only on
   company media.
3. On the work computer, open Settings > Data backup > **Import data backup...**. The app restarts with your data.
   - To bring only the OM-A rules, use Settings > OM-A rules > **Import OM-A rules...** with a pack made by
     **Export OM-A rules pack...**.
   - Until the OM-A rules are imported, every result is UNKNOWN.
4. Trip kit charts are not in the backup. Download them in Settings > Jeppesen Trip Kit with the company link.

**License key.** The installed ClearToGo opens only with a license key. The first start shows the computer code
(Copy). Make a key on the operator's computer with the separate License Manager program: customer, expiry (or none), computer codes
(or empty = any computer). Then paste it into ClearToGo and click Activate (later: Settings > License). The signing key
in `%USERPROFILE%\ClearToGo-license-keys` must stay private: keep a backup on company media; without it no new keys can
be made.

**Moving from 'Dispatch Assistant' (rebrand 2026-12-06).** The old app cannot update itself to ClearToGo. Install `ClearToGo-win-Setup.exe` once (step 1 above). On its first start ClearToGo copies the data and settings of the old installation (`%LOCALAPPDATA%\DispatchAssistant`) into its own data folder `%LOCALAPPDATA%\ClearToGo-data`; the old folder is not changed. Then uninstall 'Dispatch Assistant' in Windows Settings > Apps.

**Updates.** The app checks at start and every hour, or on demand with Settings > Updates > Check for updates (installs a newer version at once, no question).
When a new version exists, **Update to x.y.z** appears in the status bar.

When the OM-A rules change (`oma_rev41.py`), export a new OM-A rules pack and import it on the work computers.
Updates never carry OM-A content.

Local build without publishing: `powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Pack`
(output in `build\releases`).

## Quick tour

1. **Dashboard** → *Run demo scenario* loads and assesses fictional flight DMO101.
2. **Flight Assessment**: enter the flight and airports, then paste METAR / TAF / NOTAM text for each airport
   (choose the airport in the *Operational data* box). Type `NIL` in the NOTAM box only after confirming
   that no NOTAMs exist. Then click **Run assessment**.
3. Read the result tree and the full report. Every assessment is saved under **Assessment History**.

## Tests

```
.venv\Scripts\python.exe -m pytest
```

## Documentation

- `docs/ARCHITECTURE.md`: structure and design decisions
- `docs/PROJECT_STATUS.md`: implemented features, outstanding tasks, information required
- `docs/DATA_SOURCES.md`: investigation of authorised weather / NOTAM / airport data sources
