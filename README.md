# Flight Dispatch Operations & Compliance Assistant

Windows desktop decision-support tool for airline flight dispatchers. It assesses departure, destination
and alternate airports as VALID / CONDITIONAL / UNKNOWN / INVALID, and explains each result.

> **Decision-support tool. Not an approved dispatch release system.** Phase 1 contains no OM-A content.
> Every operational parameter is either DEMO (fictional) or a PLACEHOLDER awaiting the airline's documentation.

## Run (Windows)

Double-click `run.bat`. Or, from a terminal in this folder:

```
.venv\Scripts\python.exe -m dispatch_assistant
```

First-time setup on a new PC (Python 3.11+ required):

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The database is created at `data\dispatch.db` and seeded with fictional demo airports (XDMA-XDMD),
demo aircraft types (DMO1, DMO2) and the preliminary rule library.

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
