# Data Sources: Initial Investigation

> **Operator decision 2026-11-16: no live weather or NOTAM feeds will be integrated.** The dispatcher pastes the
> METAR/TAF/NOTAM text (per airport, or as a whole briefing via "Paste briefing…"). This document is kept for
> reference only.

_Status: preliminary. Verify current terms of use, licensing and access requirements before integrating.
Nothing here has been integrated yet. Phase 1 uses manual entry only. No scraping, and no bypassing of
authentication._

| Data | Candidate source | Access (to verify) | Notes |
|---|---|---|---|
| METAR / TAF (worldwide) | NOAA/NWS **Aviation Weather Center Data API** (aviationweather.gov) | Public HTTP API, no key; rate limits apply | Official US government source. Good first provider for Phase 3. |
| METAR / TAF | National met services / OPMET via an authorised provider | Varies | For operational use, prefer the airline's contracted OPMET feed. |
| NOTAM (US + international) | **FAA NOTAM Management Service (NMS) / FAA NOTAM API** (api.faa.gov) | Registration / approval required | Official. Check its international coverage and the current API generation. |
| NOTAM (Europe/worldwide) | **EUROCONTROL EAD** (EAD Basic is web-only; automated access needs an EAD agreement) | Account / contract | Do not automate EAD Basic web access. |
| NOTAM / weather (Canada) | **NAV CANADA** (CFPS / authorised data services) | Account / terms | Check the terms for automated access. |
| Worldwide NOTAM / airport data | **ICAO API Data Service** | Paid subscription | Official ICAO channel. |
| Airport / runway / navaids | State **AIPs** (eAIP) | Public documents, per State | Authoritative but not machine-friendly. |
| Airport / runway (reference) | OurAirports open data | Public domain | Not authoritative. Use only for bootstrapping, never as the operational source. |
| Radio navaids (EDTO map route) | OurAirports open data, `resources/navaids.csv` (downloaded once 2026-11-18) | Public domain | Map picture only. VOR/NDB positions to draw a pasted flight plan; not for navigation. |
| Navigation database (EDTO map route) | The dispatcher's own Navigraph subscription, X-Plane 12 format (earth_fix / earth_nav / earth_awy.dat, cycle_info.txt) installed with Navigraph FMS Data Manager into `data/navdata` (git-ignored) | Personal Navigraph licence (Jeppesen ForeFlight source data) - never commit or redistribute | Map picture only: places every FPL point and follows airways. The map shows the AIRAC cycle and warns when it has expired. |
| Route waypoints (EDTO map route) | Learned from the dispatcher's EFB package flight plans (ARINC 633 XML) in the Downloads folder, cached in `data/waypoints.json` (git-ignored) | Operator data, local only | Map picture only. Names without a known position are listed and bridged, never guessed. |
| All of the above | Commercial providers (e.g. Jeppesen, Lufthansa Systems Lido, NAVBLUE) | Contract | Likely what the airline already licenses. Ask Ops Control. |

## Integration design
- Each source is an `OperationalDataProvider` (`dispatch_assistant/data/providers.py`) that returns raw text,
  its source name and its retrieval time.
- The engine only ever sees `AirportDataInput`. Swapping providers needs no engine change.
- Every retrieval is stored (`operational_data` table) with its source and timestamp.
