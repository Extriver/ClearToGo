# Architecture

## Layers

```
dispatch_assistant/
├── core/        Domain dataclasses + enums (Status, AirportRole, VerificationStatus…). No dependencies.
├── parsers/     Deterministic METAR, TAF (time-aware timeline), NOTAM (ICAO + FAA domestic) parsers.
├── rules/       Rule model (full source traceability); library.py (SYSTEM/DEMO/PLACEHOLDER);
│                oma_rev41.py (OM-A Rev 41 DRAFT rules + SUPERSEDES map).
├── engine/      Assessment engine: time windows (OM-A periods), NOTAM effects, planning minima (minima.py:
│                destination, CAAI/USA/Canada alternate tables, circling, inexperienced captain), airport checks,
│                flight orchestration (alternate / take-off alternate requirements).
├── oma/         OM-A PDF text extraction and section/revision index (PyMuPDF).
├── reports/     HTML report renderer (Qt rich-text compatible; basis for PDF export later).
├── data/        SQLite via SQLAlchemy (orm, repository), provider interface, FICTIONAL demo data.
└── ui/          PySide6 desktop UI. Contains no operational logic.
tests/           pytest: parsers, engine, database, headless UI smoke test.
```

Dependency direction: `ui → data/engine/reports → rules/parsers → core`. The engine has no Qt or
database imports. `assess_flight()` is a pure function of its inputs (flight, airport lookup, aircraft,
raw data, rule set, `now`), so it is fully unit-testable.

## Assessment flow

1. `flight_engine.assess_flight` builds the airport roles (departure, destination, destination alternates).
2. For each airport, `airport_engine.assess_airport` does the following:
   - computes the assessed period (`engine/windows.py`, rules DEMO-WX-002/003/004),
   - parses the METAR, TAF and NOTAMs (the raw text is retained),
   - derives NOTAM effects for the period (`engine/notam_analysis.py`): closures, ILS/navaid outages,
     RFF, schedule (D-item) evaluation, NOTAMR/NOTAMC supersession,
   - runs the ordered checks in `engine/checks.py`. Each check returns a `CheckResult` with its status,
     reasons, details, rule references and missing information.
3. Statuses are combined conservatively: **INVALID > UNKNOWN > CONDITIONAL > VALID** (N/A ignored).
4. Flight status = flight-level checks + departure + destination. Destination and take-off alternates count
   through the alternate requirement checks (OM-A 10.1.5.4 / 10.1.5.1.1), so an unsuitable alternate does not
   fail the flight when the requirement is still met.
5. Two results are reported:
   - **Overall** includes checks pending implementation (unimplemented OM-A sections, regulatory), so it cannot
     be VALID until those exist.
   - **Implemented checks** combines only the checks currently implemented.
6. The applied rules and their verification status are listed. Any non-VERIFIED rule marks the assessment
   as demo/unverified.

## Key decisions

| Decision | Reason |
|---|---|
| Python + PySide6 + SQLite/SQLAlchemy (as proposed) | Kept. Mature, testable, and packageable with PyInstaller. No compelling reason to change. |
| Rule *parameters* live in the DB, *logic* in check functions | OM-A values can be amended through the UI, with an audit trail and no code change. A new type of logic needs a new check, which is testable. |
| Missing or stale data → UNKNOWN (SYS-001) | Never infer suitability from missing information. |
| Uninterpretable NOTAM → CONDITIONAL + manual review (SYS-002) | Never silently ignore a NOTAM. |
| TAF: BECMG transition considers old and new conditions; TEMPO/PROB evaluated separately | Conservative, time-aware evaluation. The OM-A treatment of TEMPO/PROB is configurable (DEMO-WX-007). |
| Winds use runway TRUE heading | METAR/TAF winds are true. |
| Jurisdiction field is informational only | Regulatory applicability must not be derived from geography (PH-REG-001). |
| Demo data uses `X***` codes | Cannot be mistaken for real aerodromes. |
| A rule can be VERIFIED only with document, chapter/section and revision recorded | Traceability. |

## Extending

- **New check:** add a function `(ctx) -> CheckResult` to `engine/checks.py`, append it to `AIRPORT_CHECKS`,
  reference its rule IDs, and add tests.
- **New rule:** add it to `rules/library.py` (it is synced into the DB on start without overwriting existing
  rules), or edit it in the Operational Rules page.
- **New data source:** subclass `data/providers.OperationalDataProvider`. It must return raw text with its
  source and retrieval time.
- **New regulatory framework:** planned as a rule-set selector keyed on operator / AOC / State, not on geography.
