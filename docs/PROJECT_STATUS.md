# Project Status

_Last updated: 2026-12-04 (installed application: public installer without OM-A, OM-A rules pack, data backup, updates)_

## Phase 1: Foundation ✅
Desktop app, database, METAR/TAF/NOTAM parsers, assessment engine, rule management, history and dashboard.
See git history and `docs/ARCHITECTURE.md`.

## Phase 2: OM-A implementation 🟡 (in progress)

### Done in this stage (v0.2.0)
- **OM-A Rev 41 received** (`OMA_REV41.pdf`, 924 pages). It is registered in the app, copied with its SHA-256 checksum,
  and **text-indexed**: every page carries its section and chapter revision, and pages containing images are flagged.
  The OM-A Library page has search and a page viewer.
- **20 DRAFT OM-A rules** (`cleartogo/rules/oma_rev41.py`), each with section, PDF page, chapter revision
  and effective date. The full register is in `docs/OMA_REQUIREMENTS_REGISTER.md`. Covered:
  - fleet list;
  - RFFS (aircraft category and minimum acceptable category, including the 72-hour downgrade);
  - aerodrome categories A/B/C and authorisation;
  - planning periods;
  - the TAF/TREND application table;
  - destination minima, circling policy, and the CAAI/USA/Canada alternate tables;
  - inexperienced-captain restrictions;
  - crosswind limits by RWYCC;
  - alternate requirement, dispatch without an alternate, and the closed-destination rule;
  - take-off alternate and take-off minima.
- **9 Phase 1 DEMO/PLACEHOLDER rules superseded** automatically, with an audit-trail entry.
- **Engine changes:**
  - new planning-minima module (`engine/minima.py`): every OM-A option is evaluated and the best one used;
  - TEMPO/PROB classified as transient or persistent;
  - "may be disregarded" results become CONDITIONAL, with the dual-approval and note 1 conditions listed;
  - flight-level result follows OM-A alternate logic (an unsuitable alternate no longer fails a flight when the
    requirement is still met);
  - new checks: take-off minima, and take-off alternate requirement.
- **Data model:**
  - approach category (CAT I/II/III, NPA, circling) and "alternate minima authorised" flag;
  - airport OM-A category, authorised uses, isolated and US Special PIC flags;
  - aircraft OM-A key;
  - flight: alternate flight times, take-off alternate, CAT II/III crew qualification.
- **Additive DB migration:** existing databases gain the new columns automatically, with no data loss.
- Real aircraft records **A320 / A330** created from OM-A data (tailwind pending OM-B).
- **77 automated tests**, covering the OM-A rules (RFFS table cases, TAF application, CAAI/USA/Canada alternate
  tables, circling, inexperienced captain, crosswind, closed destination, dispatch without alternate, take-off
  alternate), the DB migration, rule supersession, the OM-A indexer and the UI workflow.

### Done in stage 2 (EDTO and wind, same day)
- The operator holds **no OM Part B**: all data comes from the OM-A.
- **Operations Specifications** (2.3.1, scanned images) transcribed:
  - EDTO approval per registration (A320 4X-ABI/ABS/ABT; A330 4X-BAK/BAL), 60 min threshold, 120 min maximum;
  - A320 low-visibility approvals (CAT II/IIIA, LVTO 175 m);
  - **no low-visibility approval for the A330**, so it plans with CAT I only.
- **EDTO module (OM-A 10.5):**
  - EDTO en-route alternates are a new airport role, with the 10.5.1.7.3 validity window from the CFP's
    earliest/latest ETA, the 10.5.1.7.2 dispatch minima and the 10.1.7.4 EDTO row of the TAF table;
  - flight-level EDTO check: approval, diversion time, alternates, area of operation (833/820 NM);
  - fuel, maintenance and navigation items are shown as a dispatcher checklist.
- **Wind:**
  - company maximum of 65 kt; narrow-runway limits; A330 minimum width 45 m;
  - short-runway tailwind reduction; CAT II/III wind limits.
- The **base tailwind value is not in the OM-A**. It is a configurable rule (OMA-10.3.18.3.4.4-02), empty until
  entered.
- 28 DRAFT OM-A rules in total; 86 tests.

### Done in stage 3 (authorised airports)
- **Per-type authorised airports lists** (OM-A 2.3.7.2): importer for ICAO/IATA PDFs that records red text and grey
  shading, and validates entries structurally (swapped, truncated, duplicate, conflicting IATA) without changing
  them.
- **A320 list imported:** 245 rows, 238 airports, 22 entries to review.
- **A330 list imported:** 5 scanned PDFs transcribed and checked against the images; 122 entries, 86 airports,
  6 to review.
- Colour markings carry no meaning (operator), so they are ignored in assessments.
- New tab: Airport Database → Authorised airports.
- The authorisation check now uses the type list: VALID / CONDITIONAL (marked or flagged) / INVALID (not listed) /
  UNKNOWN (list not loaded).
- Airports on a list but not yet in the airport database are returned as reference stubs (authorisation assessed;
  runway and approach data still UNKNOWN). 90 tests.

### Done in stage 4 (A320 FCOM)
- The operator supplied the **A320 FCOM** (`Downloads\FCOM A320 - 09JUN2026.pdf`, 4530 pages).
- New rule **FCOM-A320-LIM-01** (DRAFT): tailwind limits per registration, taken from the aircraft allocation table
  (p.27) and LIM-AG-OPS (p.4288–4289); autoland/CAT II–III wind limits (p.4317), including 4X-ABI's 15 kt crosswind
  with automatic rollout.
- An unknown registration gets the most restrictive fleet value (10 kt). A320 wind checks now produce results.
  97 tests.

- **A330 FCOM** (`Downloads\A330 FCOM - 19AUG2026.pdf`): rule FCOM-A330-LIM-01, covering tailwind 10/10 kt,
  the engine take-off crosswind envelope (32 → 21 kt with tailwind), and CAT II/III winds.
- Operator: the type lists authorise destination and alternate use (Q14, Q16 closed).
- Q1–Q3 closed:
  - departure is assessed at ETD against take-off RVR only (175 m A320, 400 m A330);
  - unedited DRAFT rules now refresh automatically from the library.
- 107 tests.

### Done in stage 5 (manual minima entry)
- Operator decision: airport and runway minima are **entered manually by the dispatcher**. There is no bulk
  import.
- New **"Runways & minima…" editor**:
  - one dialog per airport with runways and approaches/minima as editable tables;
  - opened from Flight Assessment (selected airport) and from Airport Database;
  - turns approval-list stubs into full records, saved for reuse.
- A missing true heading falls back to the runway number × 10, and the wind result is marked CONDITIONAL.
- Q4 closed (ceiling only for non-precision planning). 110 tests.

### Done in stage 6 (pasted briefings)
- Operator decision: **no live data**. New **"Paste briefing…"** in Flight Assessment: METARs, TAFs and NOTAMs
  pasted in any order are split per flight airport (by station / NOTAM A) location).
  - The latest METAR and TAF per airport are used; older ones are listed as not used.
  - Unrecognised or unassigned text is listed, never dropped.
  - An airport with no NOTAMs stays UNKNOWN unless NIL is typed.
- EDTO alternate validity follows OM-A 10.5.1.7.3 (earliest/latest ETA from the CFP, ±1 h).
- UCFM corrected to BSZ. 120 tests.

### Done in stage 7 (fuel policy, OM-A 10.1.8)
- Three DRAFT rules: OMA-10.1.8.2-01 (standard procedure), OMA-10.1.8.2-02 (tankering), OMA-10.1.8.3-01 (PDP /
  isolated destination).
- New "Fuel - OFP figures" section; the flight-level fuel check verifies the entered figures:
  contingency 5% / 5 min, final reserve 30 min, alternate fuel, 15 min holding with no alternate, isolated
  2 h reserve, block ≥ minimum, and tankering restrictions.
- Isolated destination weather is assessed at ETA ± 2 h. 129 tests.

### Done in stage 8 (EDTO map, WX windows, schedule times)
- **EDTO Map** page:
  - "IA: …" draws 60 min circles, "EA: …" draws 120 min circles on top;
  - radii: 120 min from OM-A 10.5.2.3.4 (A320 833 / A330 820 NM); 60 min from the FCOM diversion-distance tables
    at the OM-A reference weight and speed (A320 421 / A330 419 NM);
  - geodesic circles on an azimuthal equidistant map, PNG export.
- **Bundled offline data** (downloaded once 2026-11-16, public domain), in `cleartogo/resources/`:
  OurAirports coordinates and Natural Earth 1:50m coastlines.
- **EDTO alternates:** any number, each with a WX window (from/to) checked against the TAF exactly. EEP/EXP removed.
- **Flight times:** STD/STA added, and ETD/ETA take over when entered.
- **Destination alternate window:** arrival ±1 h, filled automatically.
- **Layout:** fixes for scaled displays (window fits the screen; form never clipped). 138 tests.

### Done in stage 9 (company briefing format, EDTO verdict)
- Company briefing layout is read anywhere (Paste briefing, METAR or TAF box): header `CYYR -YYR - GOOSE BAY` sets the
  station, runway line `08/26  11052 ...` is skipped, `SA`/`SP` = METAR/SPECI, `FT`/`FC` = TAF (multi-line until `=`).
  Without a header the airport of the box is used. Several airports in one box are moved to their airports.
- EDTO check headline: **GO / NO-GO / CANNOT BE CONFIRMED**, based on aircraft EDTO approval, planned diversion time
  and every EDTO alternate (EDTO dispatch minima 10.5.1.7.2 + TAF table 10.1.7.4 EDTO row) in its entered WX window.
  The dispatcher checklist (ETP/CP, critical fuel, maintenance, comms/nav) still has to be confirmed manually.
- EDTO alternates table (ICAO, WX from/to, approach CAT I/II/III/NPA/circling, RWY, DH/MDH, vis, EDTO ft/m auto):
  the EDTO dispatch minima (DH+200/vis+800, MDH+400/vis+1500, circling first raised to 1000 ft/5000 m) are shown
  as you type (`minima.edto_dispatch_minima`, same function as the engine); used when the airport DB has no minima. Runway line of the briefing gives the runways (crosswind with runway
  number as heading). Per alternate: USABLE / NOT USABLE / CANNOT BE ASSESSED + required minima + each TAF group in
  the window; report starts with an "EDTO en-route alternates" table.
- EDTO alternates only run the 10.5.1.7.1-related checks; old METAR informational; missing hours/RFF/NOTAM listed as
  "also check", not blocking (register Q18, to be confirmed).

### Done in stage 10 (Approach Minima Database, VIS / RVR)
- New page **Approach Minima**: airports (ICAO, name, country, jurisdiction, operational region, default VIS / RVR
  units, elevation) and any number of published approaches per airport / runway (type, OM-A row, chart ref, chart
  date, last verified, needs-verification flag, TDZE, lighting class per OM-A 10.1.5.2.8, lighting requirements,
  remarks) with minima per aircraft category A-D (DA, DH, MDA, MDH, VIS + unit M/KM/SM incl. fractions, RVR + unit
  M/FT, remarks). Search, country / region filters, "needs verification" filter, mark verified, delete. Tables
  `approach_charts`, `approach_chart_minima` (additive migration). No import / OCR / live data.
- Region = default units only (Europe M/M, United States SM/FT, Canada SM/M as specified, others M/M); never drives
  OM-A applicability (USA/Canada provisions stay keyed on the country).
- Engine: when an airport has published approaches they replace the legacy approach list for the assessment
  (aircraft approach category; EDTO alternates category C per OM-A 10.5.1.7.2). Published minima are LANDING minima -
  planning minima are still derived by the OM-A tables. Height from DH/MDH, or DA/MDA minus TDZE (circling: minus
  aerodrome elevation); otherwise the approach is not used (reason shown).
- VIS / RVR comparison (OMA-10.1.5.2.8-01, DRAFT): VIS minimum vs visibility; RVR minimum vs reported RVR, otherwise
  forecast visibility x factor (operator decision 2026-11-16: table applied to TAF for planning, DAY factor, unknown
  lighting = 1.0, no conversion for CAT II/III). Legacy entries keep the previous behaviour.
- EDTO table: APCH lists the airport's saved approaches + "Manual <OM-A row>"; saved minima fill RWY / DH / Vis
  (CAT C, read-only); Vis/RVR quick entry (800, 1/2SM, RVR 550, RVR 1800FT); EDTO column shows R for RVR; details box
  with region, units, approaches, published minima, EDTO planning minima and the TAF visibility needed. Result per
  alternate: Weather / Approach / NOTAM / Overall.
- Approaches without runway records are CONDITIONAL (runway availability not verified) instead of being dropped.

### Done in stage 10b (USA / Canada alternate tables re-checked, OM-A p.344-346)
- USA CAT III corrected: 1/2 SM (800 m) visibility, or RVR 1800 ft (550 m) only when an RVR is reported (was 550 m
  for any visibility). CAT II: 3/4 SM (1200 m) or reported RVR 4000 ft (1200 m).
- USA / Canada tables compare VISIBILITY (no 10.1.5.2.8 conversion credit, the tables speak of visibility).
- Canada: each approach evaluated with its own HAT and visibility (no mixing of approaches).
- Approach Minima page: "Alternate minima NOT authorised" flag (excluded from alternate tables, p.344 note).
- Destination alternate with no country recorded -> UNKNOWN (table cannot be selected) instead of the CAAI table.

### Done in stage 11 (integrated minima engine: landing layer, equipment penalties, transparency)
- One engine, layers recorded step by step with rule references (`engine/landing_minima.py`):
  published -> OM-A lowest minima (NPA 10.1.5.2.3: lowest MDH per navaid, MDH / VIS / RVR per facility class, NDB and
  LOC FAF+MM 1200 m; CAT I 10.1.5.2.4: DH 200, RVR/VIS per class, note 4 per 50 ft) -> equipment penalties from the
  pasted NOTAMs (ALS, HIRL, REIL, RCL, TDZL, OM, MM, RVR; NPA notes 1-3, CAT I notes 5-8) = landing minimum ->
  planning layer by purpose (destination / alternate CAAI-USA-Canada / take-off alternate / EDTO) -> TAF comparison.
- NOTAM analysis detects landing-minima equipment outages per runway (Q-code + text, restored NOTAMs ignored); marker
  beacon NOTAMs are no longer mistaken for ILS outages.
- Inexperienced captain: no VIS/RVR conversion (10.1.5.2.10) - compared as visibility.
- Approach Minima page: approach light facility class (Full / Intermediate / Basic / Nil) and "LOC with FAF + MM".
- Report: per airport "Minima calculation" (PUBLISHED / OM-A FLOOR / EQUIPMENT / REVIEW / LANDING / PLANNING /
  FORECAST / RESULT) and SUITABLE / SUITABLE (with conditions) / NOT SUITABLE / INSUFFICIENT DATA.
- Rules OMA-10.1.5.2.3-01, OMA-10.1.5.2.4-01 (DRAFT, tables verified on page images). Register Q23-Q28.
- Legacy approaches (Runways & minima editor) have no facility class -> Basic assumed (shown in the calculation).

### Done in stage 11b (country determined automatically)
- Airport country not entered -> taken from the bundled OurAirports reference list (ISO code, ~19,000 airports),
  used only to select the OM-A USA / Canada / CAAI provisions; a typed country always wins. US territories are not
  assigned automatically (Q29). The weather check states which table was selected and why.
- Approach Minima page: a new ICAO fills name / country / region from the reference list.

### Done in stage 12 (Dispatch Flow - operator request 2026-11-17)
- New main page **Dispatch Flow**: 1 flight (registration selects the type from OM-A 2.3.3) -> 2 destination
  alternates (arrival +/- 1 h) -> 3 EDTO? opens airports + WX windows -> 4 paste all weather / NOTAMs (company format)
  -> 5 approach per airport (saved, or "Enter approach..." as printed on the chart; saved to the Approach Minima
  Database; airport record created with name / country from the reference list) -> Calculate.
- Result: one line per airport with SEPARATE Weather (TAF vs final minima in the window) and Other (approach / minima, NOTAM closures and penalties, review flags, RFF) columns, final minima, worst forecast, window + "EDTO: GO / NO-GO"; selecting
  a line shows why, conditions and the full minima calculation.
- Result decided only by: departure take-off minima; weather vs final planning minima; approach usable (NOTAM
  ILS / navaid / runway closures, landing-minima review flags); airport / runway closed; RFF (not recorded ->
  condition). Airport data, hours, commander, regulatory and authorisation checks do not affect it
  (`engine/flow.py`). The detailed Flight Assessment page is kept for full checks.
- Engine: chosen approach per airport for any role (`Flight.planned_approaches`, `charts.chart_snapshot`);
  weather check exports the final planning minima and worst forecast.

### Done in stage 13 (USA / Canada minima as printed, Canadian en-route airports - operator 2026-11-17)
- **Units as printed on US / Canadian charts:** an airport's unit defaults now come from its record, else its country
  (USA / Canada: visibility SM, RVR feet; Q21 closed - Canada changed from RVR metres to feet). Airports created in the
  Dispatch Flow get them automatically. "Enter approach" accepts the chart text: `RVR 18` = 1800 ft (hundreds of
  feet), `RVR 18 or 1/2` (both stored; the USA / Canada tables use the visibility), `DA(H) 213'(200')` (height used,
  altitude kept). A "Read as" line shows the conversion before saving. A plain number above 10 at an SM airport is
  refused (RVR feet or metres?) instead of being guessed. Before this, `RVR 18` was read as 18 m.
- **Canadian EDTO airport:** EDTO minima 10.5.1.7.2 first, then the Canada table on top (stacked). Example ILS DH 200 /
  RVR 2600 FT: EDTO 400 ft / 1592 m -> Canada 700 ft / 3219 m. Shown as "EDTO + Canada table".
- **US EDTO airport:** EDTO minima first, then the USA table (p.345) on top. Example ILS DH 200 / VIS 1/2 SM: EDTO
  400 ft / 1605 m -> USA one facility 800 ft / 3205 m. CAT II/III rows (fixed values): higher of EDTO result and row.
  Shown as "EDTO + USA table".
- **60-min en-route airports (not EDTO):** step 3 is now "En-route airports" with a type per airport: EDTO (120 min only for now - operator 2026-11-17, no 180)
  or 60 min. 60-min airports have their own WX window and role (60 MIN), are not part of the EDTO GO / NO-GO, and use
  Canada -> Canada table, USA -> USA table; elsewhere the published minima, no additions (Q30 closed).
- **Circling (Q31):** the Israir +500 ft (10.1.5.2.1) now applies to every circling approach, with EDTO / USA /
  Canada additions on top. MDH 700: EDTO 1900 ft / 6500 m (was 1400 ft), USA 1900 ft / 6600 m, Canada 1800 ft / 6609 m.
- **Dispatch Flow step 5: Edit / Delete approach.** The dialog opens filled with the saved chart; the same chart is
  updated (other aircraft categories, TDZE, remarks kept). Changed minima / runway / OM-A row clear 'last verified'.
  An approach to a runway that is not in the runway data now says so (was: 'missing data').
- **RFF removed from the Dispatch Flow for now** (operator 2026-11-17); the Flight Assessment page still checks it.
- USA / Canada tables note when only an RVR was entered (the table adds to the visibility minimum). 226 tests.

### Done in stage 14 (design: Day / Night themes - operator 2026-11-17)
- New look across the app: neutral surfaces, one restrained accent, quiet section titles, Bahnschrift titles,
  Consolas for times / weather text, muted status colours, no emoji. Two themes: **Day** (light, ink-blue accent)
  and **Night** (graphite, amber accent), switched in Settings -> Appearance, applied live, saved per Windows user.
- All colours come from `cleartogo/palette.py` (Qt code: `c()`; HTML: `var(--name)` tokens resolved by
  `resolve()`); `ui/theme.py` builds the stylesheet. No colour literals elsewhere in the UI or reports.
- Saved assessment reports keep the colours of the theme active when they were saved.

### Done in stage 15 (Dispatch Flow as a route board - operator 2026-11-17)
- The Dispatch Flow is now a **route board**: header (route, aircraft, STD/STA, verdict such as "EDTO: GO"), a strip
  of airport cards in route order (departure, en-route by window, destination, alternates) with required vs forecast
  and a status chip, and the selected airport below: reason / action box, ceiling and visibility gauges (forecast vs
  required), Enter / Edit approach (recalculates), and the minima calculation.
- All inputs moved into an **Edit flight** drawer (same fields and behaviour as before); "Paste briefing" opens it at
  the briefing box. The board opens on the most serious airport (not suitable, then insufficient data).
- Widgets in `ui/route_board.py`; colours from the palette (Day / Night).

### Done in stage 12b (saved flights)
- Dispatch Flow saves each flight on Calculate (table `flow_flights`: all inputs incl. pasted briefing and approach
  selections + latest result). "New flight" starts a new one; earlier flights stay saved.
- Step 4 split into a TAF box and a NOTAM box (each for all airports; NIL = checked, none); NOTAMs can be imported
  from a .txt file (UTF-8 / Windows-1252), appended to the box. Both boxes are saved with the flight.
- The TAF is shown under the minima calculation (flow detail and report): each group with its period, the groups in force
  during the airport's window highlighted (`engine/taf_view.py`, same timeline as the assessment).
- Dashboard "Flights (Dispatch Flow)": Open / double-click reopens a flight in Dispatch Flow (inputs restored,
  recalculated); recalculating updates the same flight; Delete removes it. Flight no. field added.

### Done in stage 12c (NOTAMs for dispatch)
- Company 'Official Pilot Briefing' NOTAM files: aerodrome NOTAMs read per aerodrome section (validity, D) schedule);
  company / FIR / en-route items skipped (`parsers/briefing.convert_pilot_briefing`). 'CLSD FOR TKOF ONLY' is a
  restriction (review), not a landing closure. Uninterpreted NOTAMs in force are listed for manual review (SYS-002).
- Centre panel: TAF (groups in the window highlighted) and, under it, the NOTAMs relevant for dispatch in the window -
  aerodrome closure / hours, runway closure / restriction / declared distances, ILS / navaid / GNSS / procedures /
  minima, minima equipment, RFF, fuel; taxiway / apron / airspace / general hidden; uninterpreted listed by ID
  (`engine/notam_view.py`). Same blocks in the report.
- OPR-NOTAM-002 (operator 2026-11-17): fleet uses JET A-1 only - fuel NOTAMs about 100LL / AVGAS / MOGAS / UL91 only are
  not relevant; publication amendments about services / contacts and phone / fax / e-mail / handling changes are
  not relevant (anything mentioning runways, distances, approaches, navaids, minima, RFF, hours, fuel, PPR stays).
  Also not relevant (operator 2026-11-17): taxiway / apron / stand / ramp NOTAMs and lights that are not landing-minima
  equipment (status, guard, lead-on/off lights, windcone); ALS / HIRL / REIL / RCL / TDZL / markers / RVR and PAPI / VASI stay.

### Done in stage 16 (flight plan route on the EDTO map - operator 2026-11-18)
- EDTO Map: paste the **ATC flight plan (FPL)** and press Draw. The route is drawn along great circles over the
  60 / 120 min circles; RALT airports get 120 min circles automatically; the aircraft type is taken from the FPL.
- Point positions (nothing guessed): coordinates written in the route (60N020W, 5930N03000W...), bundled airports,
  bundled OurAirports navaids (VOR/NDB; the candidate along the route when an ident repeats), and waypoints learned
  automatically from EFB package flight plans (ARINC 633) in Downloads (`data/waypoints.json`). Unknown points are
  listed and bridged with a dashed line. Airways are drawn straight between entry and exit.
- **Navigraph navigation data** (operator's subscription, X-Plane 12 format via FMS Data Manager, `data/navdata`,
  git-ignored; `edto_map/navdata.py`): every FPL point is placed and airways follow their real intermediate points
  (ISR971 LLBG-KJFK: 32 of 32 points). The map states the AIRAC cycle and warns when it has expired. Without it,
  EFB-package waypoints and the bundled navaid list are used.

### Done in stage 17 (AFP in the Dispatch Flow, plain minima summary - operator 2026-11-18)
- Edit flight drawer: **Paste AFP** (ICAO FPL) fills flight number, departure, destination, registration (-> type
  from the fleet list), destination alternates and RALT airports as EDTO rows, and hands the route to the EDTO Map.
  STD = off-blocks time (item 13, DOF/ date; today if no DOF), STA = STD + total EET (item 16) - airborne time,
  no taxi time (stated in the note; editable). The EDTO WX windows are not filled.
- EDTO Map: EET from take-off (item 18 EET/) next to the route points; FIR boundary EETs listed. Waypoints larger and
  labelled without overlap.
- Minima: plain-language summary for the approach used - chart -> company minimum (OM-A) -> NOTAM equipment ->
  planning addition -> what the TAF must show, and the forecast against it (meets / below). The full step-by-step
  record stays one click away ("Show full calculation").
- **OM-A source in front of you:** [OM-A] links in the minima summary and the rule numbers open the original PDF
  page(s) of the rule in a page viewer (`ui/oma_page_dialog.py`), on the page with the table (e.g. CAT I minimum
  values, p.332). Pages come from each rule's notes. Needs the OM-A registered in the OM-A Library.
- **Penalty NOTAMs marked:** a NOTAM that caused a landing-minima equipment penalty is tagged PENALTY in the
  NOTAM list (first, tinted when the approach is the one used), with the penalty and the approach; the minima
  summary names the NOTAM. Note 4 stays applied (complete steps); rule parameter `note4_apply`, Q32 open.
- **OM-A Library search shows the real page** (with Previous / Next / Zoom) instead of the extracted text, so
  tables that are images are visible; 'Extracted text' switches back to the text for copying.
- **Full NOTAM:** every NOTAM in the Dispatch Flow list has a 'Full NOTAM' link ('Read more' when the text was
  shortened) that opens the complete NOTAM as pasted (all fields), readable and copyable.

### Done in stage 12d (flow layout, aircraft type, chart notes)
- Centre panel: coloured box = one line (what decided the result + "open Checks"); TAF / NOTAMs (n) / Checks (n)
  as tabs so each list has the full height; identical reasons from several approaches shown once.
- Dispatch Flow never offers the fictional demo aircraft; the registration decides the type (OM-A 2.3.3 fleet
  list), also for flights saved earlier with a demo type.
- FAA procedure NOTAMs (IAP / SID / STAR / ODP) and chart notes ("FOR INOPERATIVE ALS, INCREASE ...",
  "WHEN ALS INOP ...") are no longer read as equipment outages (they had added false ALS / RVR penalties).

### Done in stage 12e (lights serviceable unless NOTAM, penalty transparency)
- OPR-LGT-001 (operator 2026-11-18): lights present and serviceable unless NOTAM -> full facilities when the class is
  not entered; NOTAM outages add the OM-A penalty to that runway; the best other usable runway is planned instead.
- "How the minimum was built" always shows step 3 (NOTAM equipment out: the penalties with reason and NOTAM, or
  "none" / "not checked - NOTAMs not provided"); the list of all saved approaches is gone - only approaches not used
  because of a NOTAM penalty are named, with the runway used instead.
- Approaches tab (centre panel): every saved approach of the airport with chart, landing minimum and status for the flight
  (USED / usable / NOT USABLE + reason: runway closed, ILS U/S, wind, minima incomplete) and an Edit link;
  'Edit approach...' opens it when several approaches exist. Same-name approaches get their chart ref / entry
  number in the label (`charts.chart_labels`) so they are never mixed.
- Click an approach in the Approaches tab to use it for the flight (recalculated); every approach is still evaluated and listed,
  the planning minima must come from the chosen one (if it cannot be used the result says so - no silent switch);
  'Back to automatic (best approach)'. Same for a saved approach chosen in step 5 (`flags['forced_approach']`).

### Done in stage 12f (approaches tab, Checked boxes)
- Approaches tab: green "Recommended: <approach> - lowest minimum and the wind allows runway X; the TAF meets it"
  (or "Your choice ... Recommended: ..."); one simple line per approach (Recommended / Usable / Not usable + plain
  reason); click the status for the calculation behind it; click the name to use that approach; Edit link.
- Checks tab: each 'to check' item (incl. each flagged NOTAM separately) has a 'Checked' box. Ticked items no longer
  count for the airport's result (e.g. SUITABLE (conditions) -> SUITABLE); they are listed as "Checked by you" with
  the time, can be unticked and are saved with the flight. Reasons for NOT SUITABLE / INSUFFICIENT DATA can never
  be ticked (`flow_row(..., ack)`, `flow_summary(fa, acks)`).

### Done in stage 12g (Explanation popup, WX window date)
- "How the minimum was built" has an "Explanation" link: popup in plain words - 1 chart, 2 company minimum, 3 NOTAM
  penalties, 4 planning minimum for the role (what each OM-A table does + the arithmetic, incl. EDTO + Canada / USA
  stacked), 5 result vs the worst forecast (`engine/explain.py`, built only from the calculation record).
- A WX window open at departure (starts before ETD, ends after it) is taken on the same day.
- The AFP stays with the flight when it is edited / reopened.
- EDTO Map: draws a route pasted without the '(FPL-' message (item 15 only, `route.parse_route_only`); departure /
  destination from the start / end of the text or from the Dispatch Flow flight. The map redraws automatically after
  pasting and when the page is opened (it used to need the Draw button).
- Dispatch Flow: TAFs and NOTAMs can be imported from .txt or .pdf files (`parsers/pdf_text.py`, PDF text layer
  only; a scanned PDF is refused - no OCR, nothing guessed). The text lands in the box for checking.
- The mouse wheel never changes a time / number / list / slider (not even after a click); it scrolls the page
  (`widgets.WheelGuard`, whole app). Values change by typing, arrow keys, the field buttons or the drop-down.
  The wheel never selects (focuses) a widget, and the editable text boxes (AFP, TAF, NOTAM) scroll their own text
  only after they were clicked; otherwise the wheel scrolls the page.
- Application icon (original design: airliner on a route + green check; `tools/make_icon.py` ->
  `resources/app.ico`), shown in the window and the Windows taskbar (own AppUserModelID). Desktop shortcut
  "ClearToGo" with the icon. Taskbar placeholder fixed (2026-12-04): the main window carries its relaunch
  properties (app ID, icon, run.bat, name) so Windows 11 shows the real icon (`ui/app.py` `windows_taskbar_icon`).
- A pasted AFP in Dispatch Flow is sent to the EDTO Map and drawn at once (route + RALT circles); the flight fields
  are still filled only by 'Fill from AFP'.

### Done in stage 13 (safety audit 2026-11-20 - see docs/AUDIT_2026-11-20.md)
- Independent review (weather parsing / minima-penalty-status engine), OM-A tables re-checked on the pages,
  46 hand-calculated expected-result tests (`tests/test_audit_independent.py`), one regression test per defect
  (`tests/test_audit_regressions.py`).
- 18 defects fixed, among them: no cloud group read as 'no ceiling'; manual-review NOTAMs hidden from the flow;
  'ALS NOT OPERATIONAL' read as restored; wind not assessable still SUITABLE; CAT II/III used outside EDTO without
  approval / wind limits; EDTO alternate without country skipping the USA/Canada table; only 2 take-off items shown;
  M1/4SM; COR at equal time; blank line inside a TAF; METAR TREND ignored; Canada 1/2+1/2 SM rounding.
- Open operator questions Q33-Q40 added to the register. Not an operational approval.
- 2026-11-21: Q33 applied (full lights by default also for the VIS/RVR conversion, unless NOTAM / entered); Q37 applied (captain is a required choice in the Dispatch Flow).
- 2026-11-23: the inexperienced-captain rule is always shown in 'How the minimum was built' and the Explanation (also when the 300 ft / 1500 m alternate floor changes nothing); destination line names the +100 ft / +750 m increment.
- 2026-11-23 (Q43): inexperienced captain at EDTO and destination alternates: + 100 ft / + 750 m on top of the planning minimum (min 300 / 1500), own last line in the calculation.
- 2026-11-24 (Q44, company procedure 'בדיקת מינימה מצטברת'): EDTO increment only in every region (no USA/Canada stacking); inexperienced captain's minimum first at destination / EDTO alternates (replaces Q43); Canada two-precision row uses the higher approach; 60-min en-route airports on published minima everywhere; duty-manager alert (OPR-MGR-001); TAF '1 1/4SM' read as 2012 m (was 2011).

### Checks -> NOTAM (operator 2026-11-22)
- In the Checks tab, a 'NOTAM ... to review' item links to that NOTAM: the NOTAMs tab opens, scrolls to it and
  highlights it ('from Checks'). The 'Checked' tick is unchanged.

### Audit before release to colleagues (2026-11-22)
- Rule values re-read on the rendered OM-A pages (p.323, 326-328, 331-332, 341-346, 355, 707-708): NPA and CAT I
  lowest minima and penalties, CAAI / USA / Canada tables, EDTO additions, circling, VIS/RVR factors, inexperienced
  captain, TAF table. No difference found.
- Hand-calculated scenarios run through the Dispatch Flow page (limit and one-below-limit cases): USA destination and
  alternate (one / two facilities), Canada (EDTO stacked, non-precision only), EDTO, CAAI, circling, CAT I and NPA
  equipment penalties, note 4, closures, TAF change groups (TEMPO / PROB / BECMG / FM by role), crosswind and
  tailwind limits. All results matched.
- Fixed:
  - **NOTAM, ILS outage without a runway** ("ILS U/S"): was accepted with no effect. Now listed to review and the
    ILS / LOC approaches are marked "possibly U/S".
  - **NOTAM, navaid outage** (VOR / DME / NDB): was marked as handled although published approaches carry no navaid
    identifiers. Now always listed to review.
  - **NOTAM about ALS / HIRL / REIL / RCL / TDZL that is not a plain outage** (e.g. ALS length reduced): was hidden
    as "lights not used for landing minima". Now listed to review.
  - **REIL / HIRL / RCLL / TDZL / MALSR outage without a Q-line** (FAA style): the OM-A penalty is now applied
    (before: review only). "UNAVBL / UNAVAILABLE / NOT AVAILABLE / WITHDRAWN" count as outage words.
  - **Glide path only U/S**: the ILS approach is lost, the LOC approach of the same runway stays usable (before:
    both lost).
  - **TAF without any cloud group** (cut-off paste): ceiling is UNKNOWN, not "no ceiling" (same for a METAR).
  - **Temporary (TEMPO / PROB) wind above the limits** on the runway used: shown as an item to check in the flow.
  - **Full briefing package** (weather pages + Official Pilot Briefing in one PDF): the TAFs were dropped. Now each
    airport gets its latest TAF, runway line and NOTAMs; the page header repeated on every page is removed from the
    NOTAM text; the same package imported into both boxes gives each NOTAM once.
- Open, for the operator: VIS/RVR conversion credit on EDTO / CAAI planning values (register Q41); precipitation
  (RWYCC) is evaluated by the wind check but not shown in the flow (Q42); runway-number headings likewise (Q36).
- Not on a colleague's PC (not in Git): the OM-A PDF (register it in OM-A Library), the Navigraph data (without it
  the map places only airports, navaids and coordinates of the route) and the airport / approach database (each PC
  has its own `data/dispatch.db`).

### Security test (2026-11-23 - see docs/SECURITY_TEST_2026-11-23.md)
- Hostile input, rule tampering, database, file import and dependency tests; regression tests in
  `tests/test_security.py`.
- Fixed:
  - **`NaN` / `Infinity` in a rule value** gave a false VALID (alternate and EDTO alternate weather). Now treated as
    a missing value (UNKNOWN) and refused by the rule editor.
  - **Empty inexperienced-captain crosswind cap** was skipped (higher aircraft limit used). Now UNKNOWN.
  - **Rule checks moved into the repository** (`rule_problems`): `NaN`, a value of the wrong kind, VERIFIED without
    references.
  - **Rule changed in the database file directly:** red warning in the top banner, on the Operational Rules page and
    on every assessment report, until the rule is saved again with a reason (`rule_integrity_issues`).
  - **Approach minimum of 0 m** ('0', '0.4', '0/1 SM') and malformed numbers ('1e5', '5_5_0', non-Latin digits) are
    refused.
  - **Briefing with many empty lines** froze the window for 50-100 s. Now under 1 s.
  - **Damaged database:** a start-up dialog explains it (before: the window never appeared).
  - ICAO codes are ASCII only; OM-A search takes `%` and `_` literally; only real PDFs are read as PDF.
- Open, for the operator: folder permissions of the installation (PT-09); change history for approach minima,
  airports, aircraft, approval lists and deleted assessments - needs a new table (PT-10); database backup (PT-11);
  pinned dependencies (PT-13); may an advisory rule be deactivated without a remark on the result (PT-14).

### Find a new EDTO airport (2026-12-02)
- Dispatch Flow: 'Find a new EDTO airport' opens the suggestions for the failed EDTO airport. The chosen airport
  **replaces** the failed one (not added next to it) and the flight is recalculated.

### Jeppesen Trip Kit import (2026-12-03, register Q48)
- **Approach Minima Database -> 'Import Jeppesen trip kit...'** reads the approach charts (11- to 18- pages) of the
  trip kit PDFs in `data/tripkit/` and proposes the published minima per approach and category:
  DA(H) / MDA(H), RVR and VIS (kept separate, units as printed; US/Canada two-digit RVR = hundreds of ft, fractions
  = SM), 'ALS out' / 'TDZ or CL out' rows as remarks, circling per category, NOT APPLICABLE categories.
- **Never guessed:** a value that cannot be read with certainty is flagged and goes to 'Pages to enter manually'.
  A cross-check (threshold elevation = altitude - height must agree between the straight-in minima of a chart)
  blocks the whole chart when it fails. CAT II/III, SA CAT I and COPTER boxes are not imported (enter manually).
- Only issue-free categories are imported. Runways that already have entries in the database are **not overwritten**.
  LNAV/VNAV rows are not ticked by default (Q20). Missing airports are created from the reference airport list.
- Imported entries are **NOT VERIFIED** (source file, page and chart in the remark); 'Show chart page' shows the
  chart page next to the proposal for the check.
- Full trip kit (2,720 chart pages, 5,579 approaches incl. circling): 4,739 (85%) read with no doubt; the other 840
  are partly read or flagged for manual entry. The first read takes about 8 minutes; the result is cached
  (`minima-cache.json`).
- **Trip kit download (one-off, 2026-12-03, at the operator's request):** 18 PDFs (1.1 GB) for the airports on the
  authorised-airport lists, coverage 'WORLDWIDE TERMINAL CHARTS EFB'. Not in that coverage: EDDT, EZNV, EYKI, KMZJ,
  LLET, LLOV, LRIQ, UKCC, UTTT, URRR. The app itself does **not** download trip kits (no network); the PDFs are
  licensed to the company - local only, never in Git. The trip kit link is a credential and is not stored.
- Q48 answered (2026-12-04): the minima printed on the approach chart are used (as imported).
- **In-app download (2026-12-04, OPR-TKD-001, Q49):** 'Download with trip kit link...' in the import window downloads
  the terminal charts of the authorised airports and replaces the previous trip kit only when the whole download
  succeeded. A link Jeppesen refuses -> popup 'Trip kit link expired'. The link is remembered only in the Windows
  user settings when 'Remember' is ticked (never in the database / project).
- City index charts 21-, 31-... (second airport of a city, e.g. KJFK) are now read.
- **LPV and LNAV/VNAV = NPA (operator 2026-12-04, Q20; replaces 'LPV = CAT I'):** NPA row everywhere (approach entry
  default, trip kit import); a published DA(H) is kept as MDA(H) with a remark. CYYR LPV 33 converted (MDA 349'(200')).
  LNAV/VNAV rows are now ticked for import like other approaches.
- RVR and VIS are separate minima: separate columns in the import window (as in the Approach Minima Database).
- **Trip kit imported for all authorised airports (operator 2026-12-04):** 4,531 approaches saved as NOT VERIFIED;
  255 of 267 authorised airports now have charts (4,657 entries in total). No charts: EDDT, EYKI, EZNV, KMZJ, LLET,
  LLOV, LRIQ, UKCC, URRR, UTTT (not in the Jeppesen coverage), HHMS (values printed without RVR / VIS - enter
  manually), LGST (minima box not readable - enter manually). 627 approaches remain 'Enter manually'.
- **Settings > Jeppesen Trip Kit (operator 2026-12-04):** 'Download charts with trip kit link...' (new PC: download,
  read, import) and 'Open trip kit import...'; shows the trip kit files and the number of approaches.
- **Chart viewer (operator 2026-12-04):** 'Chart' button next to each approach in Dispatch Flow step 5, 'Chart' link
  per approach in the Approaches tab after Calculate, 'Show chart' in the Approach Minima Database. Opens the trip kit
  page of the approach (page recorded by the import, else chart reference, else runway + type) in a separate window
  with all charts of the airport, zoom and previous / next. Page index cached in `data/tripkit/chart-index.json`
  (built once, about 3 min for the full trip kit).
- Reader fixes: US stacked fractions on their own line ('RVR 24 or 1/2' - US airports 36% -> 88% read);
  approval-list airports are created by the import (get_airport returns a stub); aerodromes below sea level
  (EHAM, EHRD) accept DA/MDA below DH/MDH (down to 80 ft below MSL).
- Also corrected to the charts: HTDA ILS Y 05 -> CAT I DA(H) 450'(276'); CYYT duplicate ILS / LOC 16 entries removed.
- **Existing manual entries corrected to the charts (2026-12-04):** RVR entered as VIS (BIKF, HAAB, HKMO, HTDA, HTZA),
  missing RVR added (Canada, KJFK), and value errors fixed (operator 2026-12-04: 'fix them according to the charts'): CYYT LOC (GS out) 16
  1/2 -> 1 1/2 SM, CYYR LOC (GS out) 08 MDH 250 -> 420 ft with RVR 5000 ft / 1 SM, KJFK 21-2 ILS runway 04L -> 04R,
  KJFK LOC (GS out) 04R 1 1/2 -> 1 SM, HTZA ILS Z 18 1400 -> 700 m, BIKF LOC (GS out) 10 759 -> 750 m.

### Redesign "Clean Light" (2026-12-04, operator chose concept B of three mock-ups)
- Every page, button and option kept; layout and look changed (`palette.py`, `ui/theme.py`, `ui/main_window.py`,
  `ui/route_board.py`, `ui/pages/dispatch_flow.py`).
- Shell: white icon rail (icon + short label per page, groups separated by a line, full name in the tooltip),
  Day / Night switch at the bottom of the rail (also in Settings). Slim top bar: the safety disclaimer in full on every
  page (red when rules were changed outside the app), version, UTC clock.
- Colours: cool grey page, white cards, one blue accent, pill status labels. Day is the default; the first start with
  the new design opens in Day once (Night is one click away and is remembered).
- Dispatch Flow: saved flights list on the left (search, New flight, status of each flight; click to reopen and
  recalculate); header with flight / route / times and Edit flight, Paste TAF / NOTAM, NAT tracks, Calculate; a
  verdict bar tinted by the result with a 'Find EDTO airport / alternate' button when one fails; the airports as a
  table in route order (role, airport, approach and window, required, forecast, status, Chart button per airport);
  below it the selected airport (gauges, action, TAF / NOTAMs / Checks / Approaches) and the minima calculation.
  The table / detail split can be dragged. Still fits 1280 px at 150 % scaling.

### New flight window and Home page (2026-12-04, operator chose 'New flight 1' and 'Home 1')
- Flight entry is a centred window over the whole app (no more side panel), one step per section: Flight plan (AFP),
  Flight, Destination alternates, En-route / EDTO airports, TAF and NOTAM, Approaches, Review and calculate. The step
  list shows a tick and a one-line summary when a step is complete; any step can be opened at any time; Back / Next,
  'Calculate now' on every step, Esc or Close keeps what was entered. Flight step: fields in a grid with labels above,
  flight time shown, captain as two large choices (still required, red until chosen). The review step lists
  everything with 'Edit' links and what is missing (route, captain, TAF, NOTAM). Every field is unchanged.
- Home: date, 'Today's operations'; shortcuts (New flight, Continue the last flight, EDTO Map, Approach minima);
  key numbers (flights saved 24 h, not suitable / NO-GO, cannot be confirmed, rules waiting for you); recent flights
  (Dispatch Flow flights with Open / Delete, and the Flight Assessment results of 24 h as a second tab); 'Needs your
  attention' (unsuitable / unconfirmed airports of the latest flights, then the implemented-check issues);
  'Information required from you'. Run demo scenario kept.

### Weather tab import and result panel buttons (2026-12-04)
- Weather tab: 'Import TAF / METAR file...' (.txt or .pdf with a text layer, several airports); the text is added to
  the box and decoded at once; 'Clear' empties both boxes.
- Weather tab online (operator 2026-12-04, rule OPR-WXD-001, DRAFT): type ICAO codes (or 'Use flight airports'), tick
  TAF and / or METAR, 'Download online' - the latest reports from aviationweather.gov are added with a source line
  and decoded. Information only: nothing goes to a flight. Missing airports / failures are reported. Requests carry
  ICAO codes and the generic client name only.
- Windows title bar in the app colours (white in Day, dark panel in Night) on Windows 11, for the main window and
  every dialog; snapping, dragging and the min / max / close buttons stay native (older Windows: unchanged).
- Flight entry steps really checked (operator 2026-12-04: 'green tick even though things are missing'): green tick
  only when the step is complete and consistent; amber '!' = check it; red '!' = missing or wrong; the worst
  problem is shown under the step, all of them in its tooltip and on the review step. Checks: departure /
  destination (ICAO), aircraft type, registration (missing / not in the Ops Specs fleet list / belongs to another
  type), STA after STD, captain chosen; alternates (ICAO, not the destination); en-route rows (ICAO, WX window HHMM);
  a TAF for every airport (same splitter as the calculation), not expired, covering its time (DEP at STD, DEST /
  ALTN at STA, en-route in its WX window); NOTAM box empty; an approach saved for every airport. Heads-up only - the
  calculation decides the results; Calculate stays possible.
- Result panel: ceiling / visibility gauges on one line each; the airport table takes at most ~40 % of the height
  (more airports scroll inside it); 'Larger view' next to the tabs hides the table for full-height TAF / NOTAMs /
  Checks / Approaches.
- Dispatch Flow: Route timeline (UTC axis, departure to arrival, each airport weather window as a bar coloured by
  its result; click a bar = open the airport) with a Timeline | Table switch (remembered). Result panel "Result 1 +
  checklist": verdict line, Ceiling / Visibility tiles (forecast / required / margin), steps of the required minimum
  (chart -> company -> NOTAM -> purpose, shared with the report: html_report.minima_rows), checklist (engine
  flow.flow_checklist: failed, not determined, to check; passed folded), tabs TAF / NOTAMs / Checks / Approaches /
  Calculation (the former right-hand explanation).
- Result panel: "Show chart" (chart of the approach used) and "Change approach" menu (recommended / any usable saved approach; not usable ones greyed with the
  reason). Saved flights can be deleted from the Dispatch Flow flights list (right-click or Delete key, confirmed).
- EDTO Map: "Show NAT tracks" draws the published North Atlantic tracks (FAA NMS, OPR-NAT-001 - same download as
  the NAT tracks window), a different colour per track, letter tags at both ends, a legend with points, levels and
  validity. Named entry/exit points are placed from the Navigraph data / learned waypoints / navaids; without them
  only the coordinate points are drawn (said in the legend). No track to show (none published or download
  failed) or none valid now -> "NATS UNAVAILABLE" on the map, nothing drawn (only tracks valid now are drawn).
  Information only.
- Flights list on the left of Dispatch Flow can be hidden ("«" next to New flight; "» Flights" brings it back). The
  choice is remembered in the Windows user settings.
- Dispatch Flow result panel: Enter approach / Edit approach / Find a new EDTO airport on one compact row - more room
  for the TAF / NOTAM / Checks / Approaches tabs.

### Known limitations
- All OM-A rules are **DRAFT** until you verify them, so assessments remain non-operational.
- **Airport data:** most authorised airports have no runway/RFF data yet; approach minima can be imported from the trip kit (NOT VERIFIED until checked).
- **The base tailwind limit is not stated in the OM-A** (it refers to OM-B), so the wind check returns UNKNOWN for
  the A320/A330 until the value is entered in rule OMA-10.3.18.3.4.4-02 (question Q8).
- EDTO: ETP/CP/area geometry and critical-fuel quantities are not computed (taken from the CFP; checklist only).
- No **authorised-airport list** or **A/B/C categories** yet, so authorisation and commander checks return UNKNOWN
  for real airports.
- Not yet implemented: EDTO, fuel policy, en-route alternates / 60-minute rule, failed ground equipment, LVP /
  approach ban, USA/Canada take-off tables, the note 1(b) automatic check, and the multi-purpose RFF rule.
- No performance calculation (FLYSMART). The runway check stays CONDITIONAL.
- RWYCC is not an input: precipitation is assessed at RWYCC 5 and flagged.
- Open interpretation questions Q1–Q7 are listed in the requirements register.

### Runways from the Jeppesen trip kit airport charts (operator 2026-12-08)
- **Why:** the OurAirports list is volunteer data and can be out of date (EINN renumbered 06/24 -> 05/23 is still
  06/24 there; its heading field is also wrong at several airports - BIKF, LTFM, LPPR, HECA checked against the runway
  end coordinates).
- **Airports database > 'Import runways from trip kit…'** (`data/jeppesen_runways.py`, `data/runway_import.py`,
  `ui/runway_import_dialog.py`): reads the 10-9 airport chart pages found through each trip kit PDF's table of contents
  (252 airports in ~12 s, nothing written next to the PDFs). Per runway direction: designator, true heading (magnetic
  bearing on the diagram + the chart's variation, only if the bearing matches the runway number and the two ends are
  180 deg apart), length (label written along the runway, only if unambiguous and not shorter than TORA/LDA), width,
  LDA ('Landing beyond Threshold'), TORA ('From rwy head' footnote or value; 'NA' = take-off not available, noted),
  lighting text. TODA / ASDA / surface are not on the chart.
- Nothing is guessed: an empty cell stays empty, anything that does not fit is listed for manual entry. Ticked
  airports are saved as entered runways with `Runway.data_source` 'Jeppesen trip kit 10-9 <date> (<file> p.N) - NOT
  VERIFIED' (new additive column `runways.data_source`) and a note in the airport record; they replace the
  reference list for that airport. Airports that already have entered runways are never overwritten. Editing a runway
  makes it an entered runway.
- Checked on all 18 trip kits: 767 runways; true headings within 2.5 deg of the runway end coordinates for 684 of 686.
- An approach to a runway missing only from the reference list is UNKNOWN (not INVALID) with the advice to enter the
  runways (2026-12-08).

### Runways from the OurAirports reference list (operator 2026-12-05)
- Only 4 demo airports had runway records, so the wind check said "no runway data" at all 255 charted airports.
- Where no runways are entered, the app now uses the bundled OurAirports runway list (public domain):
  - file `resources/runways.csv`, about 32,500 runway directions at 13,019 airports;
  - built by `tools/make_runways.py`, with no download by the app;
  - true heading, plus length and width in metres.
- They are marked NOT VERIFIED (`Runway.data_source`) and are never stored. The editor and `save_airport` skip them.
- A wind result based on them is at most CONDITIONAL, with the note "check heading, length and width against the
  chart". The runway check shows the same note.
- Runways the dispatcher enters always replace the list for that airport.
- **Settings > 'Import Runway Records'** (operator 2026-12-05, rule OPR-RWY-001, network exception 5) downloads the
  current OurAirports list. Without internet, use 'From file...'.
  - The list is checked first: the expected columns must be present, with at least 1000 airports.
  - It is saved as `<data>/runways.csv` and replaces the built-in list on this computer.
  - A failed or incomplete download changes nothing.

### 60-min en-route airports in step 3 (operator 2026-12-05)
- **Type in each row.** Every step 3 row has a Type drop-down: "EDTO (120 min)" or "60 min (not EDTO)". The type can
  be changed after adding, and it is saved with the flight.
- **Flight plan RALT airports** are typed from the route, using the EDTO part of the route (beyond 60 min of every
  authorised airport and of the departure / destination).
  - No EDTO part: they come in as 60 min.
  - An EDTO part, or a route that cannot be checked (no authorised list, no 60 min distance, no route): they come in
    as EDTO, the stricter choice. The fill note says why.
- **'Suggest 60-min airports...'** lists authorised airports within the 60 min distance of the route, checked by the
  same engine as a 60-min airport: published minima, ALTERNATE row of the TAF table. The TAFs are downloaded under
  OPR-WXN-001.
  - A failed 60-min airport opens these suggestions after Calculate, and the result panel offers "Find a new 60-min
    airport...". A chosen airport takes the failed row with its WX window.
  - One window shows either EDTO or 60-min suggestions, never both. If both kinds fail, EDTO comes first.

### License keys (operator 2026-12-06: ClearToGo is to be sold)
- **The installed application opens only with a valid license key.** Running from the source code needs none,
  unless `CLEARTOGO_REQUIRE_LICENSE=1` is set.
- **What a key is.** A key (`CTG1.<data>.<signature>`) names the customer, the expiry (or none) and, optionally, the
  computer codes it may run on. It is signed with Ed25519.
  - The app holds only the public key (`cleartogo/licensing.py`).
  - It checks the key on the computer, with no network access.
- **Making keys.** The private key is in `%USERPROFILE%\ClearToGo-license-keys\private_key.pem`, outside the project
  and never committed. Keys are made with the separate **License Manager** program (`c:/AI Projects/License Manager`,
  2026-12-06: one program for ClearToGo, OCC Hub and CabinReady, with the record of every key; never in the installer).
  It reads this signing key where it is, so every key already issued stays valid; the old `issued.csv` was imported.
- **In the app.** The start-up license window shows the computer code with Copy and a box to paste the key. Settings >
  License shows the status, "Enter license key..." and "Copy computer code". A warning appears 30 days before expiry.
- An internal key "ISRAIR (internal use)" (no expiry, any computer) is in the keys folder for the operator's own
  computers.
- **Not done yet:** private update delivery for customers (the releases repo is private, so no auto-updates).
  Done since: code protection (Nuitka), operator data into packs, key list + clock protection (2026-12-07).

### Customers: fresh install, one import, updates keep everything (operator 2026-12-07)
- **A new customer** downloads the installer and gets an empty ClearToGo: fictional demo data only, no OM-A, no
  operator information. It opens only with their license key. The operator then sends their data, which they import
  once:
  - Settings > Data backup > Import: database, OM-A rules, OM-A library and waypoints;
  - or only the OM-A rules pack (Settings > OM-A rules).
- **Updates never remove anything and never need a new import.**
  - The data folder (`%LOCALAPPDATA%\ClearToGo-data`) is not touched by an update. It keeps the database, OM-A rules
    pack, OM-A library, waypoints, trip kit, license key and key list state.
  - Packs and backups of every older format still import.
  - A new version may not need an OM-A rule that the customers' packs lack.
  - `tests/test_updates_keep_data.py` checks all of this, including that starting a new version leaves every file and
    record in place.
- A restore (data backup) replaces only the database, OM-A rules, OM-A library and waypoints. The old copies are kept
  in `before-restore-<time>`. The license key and the key list state are never touched by a restore.

### Security audit (2026-12-07)
- Penetration tests of the license, key list, data backup, OM-A rules pack, report, trip kit download and searches.
  Report: `c:/AI Projects/License Manager/SECURITY_AUDIT_2026-12-07.md` (local only).
- **Fixed and retested:**
  - The trip kit download fetches only https addresses. Before, a server answer naming a `file://` address copied a
    file of this computer into the trip kit folder.
  - TAF, METAR, NAT and trip kit answers are size-capped, so a hostile server cannot fill the memory.
- **Open (operator decision):**
  - A data backup restores everything, including VERIFIED rules. Restore only your own backups.
  - The remembered trip kit link is stored in the Windows user settings as plain text.
  - A pack with text where a number belongs stops the assessment with an error (never VALID).

### License key list: revoked keys stop working (operator 2026-12-07, rule OPR-LIC-001)
- **A key works only while the License Manager lists it.** The License Manager publishes a signed list of the valid
  keys (fingerprints only, no customer names, padded with stable dummies so the number of keys does not show) to the
  PUBLIC repository `Extriver/license-lists-public` (`cleartogo/keylist.txt`) after every issue, renewal, revocation or
  deletion, or with "Publish key lists". Public since 2026-12-07 (operator): reading it gives nothing, a changed list is
  refused by its signature, and there is no access code in the program that could be extracted and misused to cut every
  customer off. The License Manager also writes the old PRIVATE copy (`Extriver/license-lists`) for versions up to
  1.0.49, which read it with a built-in access code; delete that code once every computer runs a newer version.
- **ClearToGo reads it** at start and every hour (`online/keylist.py`, network exception 6), no access code.
  - Revoked, deleted or expired: ClearToGo closes (within about an hour if it is open) and asks for a new key.
  - No connection: the last list works for 7 days, then a "Verifying the license" window with 'Try again' (the key is
    never asked for again because of a missing connection). That window also installs a newer version if there is one.
  - Never downloaded (first start offline): the same window.
  - A new key entered in the license window is checked against the list before it is saved.
- **Security (audit 2026-12-07, as in OCC Hub):** the computer clock cannot revive an expired key (GitHub's time is used
  online), and the offline days cannot be extended by editing files (state sealed for the computer, kept in every key
  backup folder, newest wins; a clock set back more than 1 h is refused offline).
- **Before the next release (operator):** License Manager > "Publish key lists" once, so the public list exists. The
  release stops without it (secret `KEYLIST_TOKEN` is no longer used by new builds).

### No operator information in the installer (operator 2026-12-07)
- The installer is sold to other operators, so the program carries **no operator name, flight numbers,
  registrations or fleet**. `tests/test_no_operator_data.py` checks every shipped string (all modules except
  `oma_rev41.py`); `packaging/check_no_oma.py` also scans the compiled build. Examples use fictional values (XY123).
- **Moved into the OM-A rules pack** (from `oma_rev41.py`):
  - the EDTO 180 registrations (rule OPR-EDTO180-001);
  - the fleet types A320 / A330 (`oma_aircraft`, pack key `aircraft`; older packs without it still import);
  - the home country (`OMA-2.3.7-01` parameter `home_countries`).
- **Every OM-A rule the calculations read** is listed in `airport_engine.REQUIRED_OMA_RULES`. If one is missing (an
  incomplete or another operator's pack), the result is UNKNOWN with the missing rules named, never a built-in number.
- OM-A library paths are re-linked to this computer's library folder when the stored folder moved.
- **Action for the operator:** `oma_rev41.py` changed. Export a new OM-A rules pack (Settings > OM-A rules) and import
  it on the work computers **before** they get this version, otherwise the fleet and the EDTO 180 registrations are
  missing there (results UNKNOWN).
- **License keys:** only the exact issued key text is accepted (a changed last base64 letter is refused), and the key is
  kept in the roaming profile and `%ProgramData%\ClearToGo` too, so it is entered once per computer and never again
  after an update.

### Rebrand: Dispatch Assistant -> ClearToGo (operator 2026-12-06)
- The app is renamed ClearToGo everywhere, with the tagline "dispatch compliance check": window, taskbar, installer,
  reports, code package `cleartogo` and GitHub repos `Extriver/ClearToGo` / `Extriver/ClearToGo-releases`.
- **Installer ID** `ClearToGo`: the program goes in `%LOCALAPPDATA%\ClearToGo`. The data folder is
  `%LOCALAPPDATA%\ClearToGo-data`, kept separate because uninstall deletes the program folder.
- **The old app does not update itself to ClearToGo.** On the work computer, install `ClearToGo-win-Setup.exe` once,
  then uninstall Dispatch Assistant.
- **First start:** ClearToGo copies the old data (`data/rebrand.py`) and the user settings (theme, trip kit link if
  remembered). The old folder is left as it was, and OM-A library paths are re-linked.
- **Old files still import:** OM-A packs and data backups exported by Dispatch Assistant.
- Web requests identify as "ClearToGo/1.0". The environment variable is `CLEARTOGO_DATA_DIR`.

### EDTO 180 min for 4X-ABI, 4X-BAK, 4X-BAL (operator statement 2026-12-06)
- The OM-A is not updated yet, so the approval is held in the operator rule **OPR-EDTO180-001** (DRAFT), which lists
  the registrations. Engine helper: `engine/edto_approval.py`.
- **Step 3 choices.** For these aircraft step 3 offers "EDTO (120 min)", "EDTO (180 min)" and "60 min (not EDTO)";
  every other aircraft offers 120 and 60 only.
  - The choice follows the registration.
  - A 180 row on an aircraft that is not approved stays visible, marked "NOT approved", and the EDTO check makes it
    INVALID.
- **Checks.** The EDTO check accepts a planned diversion time up to 180 min for these aircraft. It shows the distance
  of the circle each alternate uses. Alternate weather minima and validity are unchanged (the same for 120 and 180).
- **Map and suggestions.** The EDTO Map has an "EA 120 / 180 min" choice, set from the flight's EDTO airports.
  'Suggest EDTO airports' uses the 180 min circle when the airports concerned are 180.
- **Distances.**
  - A320, 180 min: 1,246 NM (OM-A 10.5.2 Table 3).
  - **A330, 180 min: not in the OM-A, so unknown** until the operator enters it in OPR-EDTO180-001 (register Q50).
    Until then there is no circle and no suggestion radius.
- **OM-A rules unchanged.** `oma_rev41.py` is unchanged, so no new OM-A pack is needed.

### Authorised airports lists from Excel / CSV (operator 2026-12-11)
- `approval_list.parse_table`: .xlsx (read with zipfile, no extra library) and .csv (`,` `;` tab; UTF-8 or Windows text).
  Finds the column headed ICAO (and the nearest IATA column; several pairs side by side are allowed) in the first
  15 rows, else a column of mostly 4-letter codes. Same validation and OPR-APL-001 corrections as a PDF list; rows
  that do not read cleanly stay in the list for review (never guessed). .xls is refused with "save as .xlsx".
- Airport DB > Authorised airports: one import button for PDF, Excel and CSV. Tests: `tests/test_approval_list.py`.

### OM-A reminders (operator 2026-12-11)
- OM-A requirements ClearToGo cannot compute ("Airport XXXX: daylight operations only", "EDTO: inform maintenance
  control") arrive in the OM-A rules pack as rules `OMA-REM-nnn` (category "Reminder"; the OMA- prefix keeps older
  ClearToGo versions accepting the pack). They are typed in the separate ClearToGo Setup Builder (step 3, or the
  'Reminders' sheet of the data sheet). Parameters: `text`, `airports`, `countries`, `roles` (AirportRole names),
  `aircraft` (OM-A families), `edto_only`.
- `engine/reminders.py` `check_reminders` (in AIRPORT_CHECKS and EDTO_ALTERNATE_CHECKS, category REMINDER):
  CONDITIONAL with the reminder text when it applies, VALID otherwise. No airports/countries/roles = whole flight,
  shown once on the departure. Unknown aircraft type or country: shown, with a note (never hidden by guess).
- Dispatch Flow: each reminder is a 'to check' item; the dispatcher ticks Checked (same ack as other items).
- `sync_default_rules` switches off (never deletes) an unedited DRAFT reminder that is no longer in the pack.
- Reminders are NOT in `REQUIRED_OMA_RULES`: a pack without reminders works as before. Tests: `tests/test_reminders.py`.

### New-airline demonstration (2026-12-11): data sheet -> Setup Builder -> rules file -> fresh ClearToGo
- A fictional airline filled the data sheet (saved by Excel), the Setup Builder imported it and exported the rules
  file; a fresh ClearToGo (no built-in OM-A) imported it plus an Excel authorised list and dispatched flights.
- Fixed from it: a value left empty in a rules file crashed the calculation (CAT I per-50-ft increment, lowest DH,
  equipment penalty, NOTAM fuel words, isolated reserve). Now UNKNOWN / review, never a guess.
  `tests/test_empty_rule_values.py` empties every OM-A value one at a time and runs flights (359 cases).
- The isolated-destination reserve (2 h) was written in the program: it is read from OMA-10.1.8.3-01.
- ISRAIR / Israeli wording in shipped strings (CAAI table, AOC by CAAI under IAR, IAR 522) replaced by neutral
  text ('standard alternate table'); `test_no_operator_data` now also refuses CAAI, IAR, LLBG, Israel.

### Complex-airline field test + security test (2026-12-11)
- A second fictional airline (all Start answers Yes, every row filled, zeros / decimals / lower-case codes) went
  through data sheet -> Excel -> Setup Builder -> rules file -> fresh ClearToGo. Round trip: all 253 typed values
  arrive unchanged. Then every value was changed (and emptied) one at a time over 20 complex flights.
- Values the engine did not apply, now applied (`tests/test_field_values.py`):
  - CAT II / CAT IIIA minima approved in the Ops Specs (OMA-2.3.1-01 cat2 / cat3a): never below them
    (`landing_minima._lvo_approval`, the higher of published and approved).
  - FCOM autoland headwind limit (CAT II / III not used above it); an empty CAT II/III wind limit = not used.
  - EDTO alternate RFF: not below the EDTO adequate-airport category (OMA-10.5.1-01 adequate_min_rff).
  - EDTO threshold: OMA-10.5.1-01 threshold_min when the Ops Specs value is empty.
  - EDTO without an approved maximum diversion time: UNKNOWN (was VALID 'within approved None min').
- Texts that showed the original operator's numbers now show the airline's values: fuel (contingency %, holding
  times), tankering OAT, RFF basis, inexperienced-captain crosswind, isolated-destination window, EDTO critical fuel,
  CAT I note 4 / 'up to', narrow / short runway; the Explain popup no longer states table numbers. The OM-A
  tankering policy text comes from the rule description (it was ISRAIR text in the program).
- An EMPTY OM-A / FCOM value a check needs: `RuleSet.param` raises `MissingRuleValue` (numeric default asked) and
  `rule.need()` for values inside tables; the check answers UNKNOWN 'OM-A value missing (...)' naming the rule and
  value (`airport_engine.internal_error_check`), never 'internal error'. OPR- rules keep their defaults.
  `tests/test_empty_rule_values.py` now fails on any internal error and includes fuel / EDTO / CAT II-III /
  isolated / no-alternate flights.
- Recorded only (shown, not calculated): demonstrated crosswind, FCOM nominal / minimum width, areas of operation,
  additional-fuel holding time, crosswind-table width / length, EDTO alternate validity period (entered per flight),
  isolated extra fuel (10.1.8.3 reserve is used). The Setup Builder marks them 'For reference'.
- Setup Builder: isolated extra fuel accepts decimals (1.5 h); tankering OAT labels said 'above' (the OM-A and
  ClearToGo apply them BELOW).
- Security / penetration test (separate track): rules-pack, backup, Excel/CSV/PDF, runway-list, HTML, licensing,
  network and code checks; fixes in 8d5b5e1 (pack / backup / list / runway limits) and the engine guard
  (`internal_error_check`, `tests/test_security_rule_kinds.py`); `requirements.txt` cryptography >= 50
  (46.0.3 had 13 advisories). Setup Builder 2c2c591 (no formula injection, registration check).

### Fleet drop-downs from the OM-A pack (operator 2026-12-11)
- The aircraft type drop-downs (Airport Database type filter and 'Import authorised airports list', EDTO Map
  'Aircraft', EDTO Assessment approval rows) listed the operator's two families as fixed strings. They now come from
  `data/fleet.py` `fleet_families(repo)`: the OM-A pack fleet (`oma_family`), the non-demo aircraft types in the
  database and the imported authorised lists. Without a pack the lists are empty and the list import asks for the
  family as text. The EDTO Map takes the family of the flight-plan / Flight Assessment type from the aircraft record
  (`edto_suggest_dialog.family_for`). `approval_list.family_from_name` removed (`fleet.family_in_name`).
  `tests/test_no_operator_data.py` stops any screen string equal to a pack family.
- Rest of the fleet moved out of the installer (operator 2026-12-11):
  - `OPR-RFF-001` (A330 RFF below 8 red in Dispatch Flow) moved from `rules/library.py` to `oma_rev41.py`: it reaches
    work computers in the OM-A pack; the rule sync never removes it from a database that has it. Without it the flow
    adds no RFF check (unchanged engine behaviour).
  - The A320 list corrections are rule `OPR-APL-001` in `oma_rev41.py` (`corrections` per family, rows [source ICAO,
    source IATA, ICAO, IATA, reason]); `Repository.import_approval_list` passes them to `parse_pdf`. New rule: it
    reaches work computers only with a new OM-A pack - needed only to re-import the A320 list PDF.
  - The transcribed A330 lists (`A330_TRANSCRIPTION`, `A330_CORRECTIONS`, `a330_entries`) moved to `oma_rev41.py`.
  - `edto_map.route.aircraft_family` replaced by `fleet.family_of_type(designator, families)`: series match (A332 ->
    A33*, plus a generic table such as A20N -> A32*, B38M -> B73*) against this computer's fleet only.
  - Placeholders and tooltips with the home base / operator routes / Ops Specs limits replaced by fictional or
    neutral text. `test_no_operator_data` now stops any shipped string equal to a fleet family.

### License agreement, diagnostics, add-airport strip (operator 2026-12-10/11)
- Setup wizard shows a License Agreement page (`packaging/EULA.txt`, `LicenseFile=` in `setup.iss`); updates skip it.
  Same agreement in OCC Hub (Hebrew) and CabinReady. Customer setup guides and manuals are kept outside the repo
  (`C:\AI Projects\Customer Guides`, PDFs).
- Settings > Support > "Save diagnostics..." (`cleartogo/diagnostics.py`): text report for support, capped error log
  (`logs/errors.log`); never keys, OM-A text or flight data.
- Dispatch Flow: the add rows for alternates and en-route airports are a tinted, labelled strip ("Add an airport:",
  primary "+ Add", "Remove selected"; theme `QFrame#AddRow`).

### Setup wizard and taskbar icon (operator 2026-12-09)
- **Taskbar icon** on a new computer was a placeholder: the window said it was app 'ClearToGo.App' while Velopack's
  Start menu shortcut is 'velopack.ClearToGo', so Windows could not tie them. The installed program now uses the
  shortcut's ID (`ui/app.py` `taskbar_app_id`), sets it before the window is shown, and the icon comes from the exe.
  Test pins the ID to the pack id in `build.ps1`.
- **ClearToGo-Setup.exe** (Inno Setup, `packaging/setup.iss`, images `packaging/setup_images.py`): Welcome -> desktop
  shortcut choice -> Ready -> Installing -> **License key** (computer code shown; key checked with the key list and
  saved, or 'enter later') -> Finish (Launch ClearToGo). It runs Velopack's installer silently, so location
  (`%LOCALAPPDATA%\ClearToGo`, no admin), updates and uninstall are unchanged. The key step runs the installed program
  (`--setup-info`, `--setup-activate <key file>`, `cleartogo/setup_steps.py`; key in a file, never on a command line);
  Velopack starts the program after installing: the wizard sets `CLEARTOGO_FROM_SETUP=1` only for that run, so it closes at once (Velopack 1.2.161 Setup.exe crashes on `-- args`).
- **Updates do not use the wizard** (operator 2026-12-09): installed copies update inside the program as before.
- Build: Inno Setup 6 needed (`winget install JRSoftware.InnoSetup`; the release workflow installs it). Each release
  gets ClearToGo-Setup.exe (for new computers) next to Velopack's files.

### Installed application for work computers (operator 2026-12-04)
- **Installer and updates.** A push to main runs `.github/workflows/release.yml`, which tests, builds
  (`packaging/build.ps1`: Nuitka + Velopack; PyInstaller until 2026-12-06) and publishes to the releases repo
  Extriver/ClearToGo-releases (private since 2026-12-06).
  - **Code protection (2026-12-06, product is sold).** Nuitka compiles the application's Python code to machine code
    (no .py/.pyc of ClearToGo in the installer). PyMuPDF is too large to compile (out of memory) and is copied in
    unchanged (public library). `packaging/launcher.py` sets `sys.frozen = True` (Nuitka does not; the license
    requirement, data folder and updates depend on it). The build runs `ClearToGo.exe --self-test` (PDF, license
    required, database, no OM-A module, Qt) and the OM-A gate on the compiled program (Nuitka report + scan of the
    compiled strings, with a marker string as proof the scan sees them) before anything is packed. A release build
    takes about 20-30 minutes.
  - Version 1.0.<commits>. The app installs per user to `%LOCALAPPDATA%\ClearToGo`; its data stays in
    `%LOCALAPPDATA%\ClearToGo-data`.
  - Update check at start, every hour (operator 2026-12-05) and on demand (Settings > Updates), with "Update to x.y.z" in the status bar
    (rule OPR-UPD-001, network exception 4).
  - **Settings > 'Check for updates'** (operator 2026-12-05, same logic as the SMS application) installs a newer
    version at once, with no question.
    - An "Updating ClearToGo" pop-up shows the download, counts down 3 s, then installs and restarts.
    - The status bar button does the same.
    - A failed download or install is shown in the pop-up; the application stays usable.
    - Automatic checks only show the status bar button. Unlike the SMS app, they do not force the update.
- **No OM-A in the installer.** `rules/oma_rev41.py` is excluded, and the release gate `packaging/check_no_oma.py`
  refuses a build that contains OM-A rule text, a PDF or a database.
  - The OM-A rules come from an imported **OM-A rules pack** (`rules/oma_pack.py`, JSON). Packs are checked and accept
    only OMA-/OPR-/FCOM- rules, never VERIFIED. They are imported with Settings > OM-A rules, or arrive in a backup.
  - Without them, every airport and flight is UNKNOWN ("OM-A rules not imported", SYS-001).
- **Data backup** (`data/backup.py`, Settings > Data backup) is one .zip holding the database, the OM-A library, the
  OM-A rules and the waypoints.
  - It does not include the trip kit (download that again with the company link).
  - On import the backup is checked (no unexpected or unsafe paths) and staged. It is applied at the next start,
    before the database opens. The old data is kept in `before-restore-<time>`, and the OM-A PDF paths are re-linked.
- **To do (operator, once):** create the public repo `Extriver/ClearToGo-releases` and add the secret `RELEASES_TOKEN`
  (see README "Installed application").
- **ClearToGo Setup Builder in the installer (operator 2026-12-12).** Every customer gets it; it opens only with a
  valid ClearToGo license key (same key + key list check as ClearToGo, no other network use).
  - The code (`setupbuilder/`, own icon `setupbuilder/setup_builder.ico`, generator `packaging/setup_builder_icon.py`)
    now lives in this repo. The separate private repo Extriver/ClearToGo-Setup-Builder is an older copy.
  - Started as `ClearToGo.exe --setup-builder` (`ui/app.py run_setup_builder`, `packaging/launcher.py`).
  - Start menu folder 'ClearToGo' with 'ClearToGo' and 'ClearToGo Setup Builder' (operator 2026-12-13,
    `cleartogo/shortcuts.py`): made by the Velopack install / update hooks (`online/app_update.py`) and once per version
    at a normal start; removed before uninstall. Velopack's loose 'ClearToGo' shortcut is removed only once the folder
    exists (ClearToGo can always be started).
  - Fixed 2026-12-13: 1.0.72's shortcut pointed to '<current>\\python.exe' (Nuitka's sys.executable, which does not
    exist). `config.program_exe()` finds ClearToGo.exe; also used by the taskbar relaunch command and the restart after
    a backup import (which did not restart before).
  - Build: Nuitka includes `setupbuilder` + `openpyxl` (new requirement); the self-test checks the icon and an Excel
    round trip. `test_no_operator_data` scans `setupbuilder/` too. Airline projects stay in
    `%USERPROFILE%\ClearToGo-Setup-Builder\projects` on the customer's computer.
- **NOTAM decoder (operator 2026-12-13).** `parsers/notam_decode.py` (pure) + `ui/notam_decoder.py` (list + detail
  window). The original NOTAM is shown unchanged and stays the authority; the plain-language text is for reading only
  and never used by the checks. Only standard ICAO codes are translated (Q-code subject/condition, Doc 8126; E-line
  abbreviations, Doc 8400); unknown words/codes are shown as written and marked, never guessed. The status follows
  the D) daily schedule. Opened from: Dispatch Flow NOTAMs tab ('Decode' on every NOTAM), 'show NOTAM' in Checks
  (pop-up, Checks stays open - before: switched to the NOTAMs tab) and the NOTAM Analysis page ('Decode...').
  Runway / aerodrome closures are shown in red (NOTAMs tab, exported report, decoder, NOTAM Analysis table).
  Redesign (operator 2026-12-13 'more professional, less messy'): standard abbreviations (RWY, ILS, THR, TORA...)
  kept as written with an abbreviations footnote, only cryptic ones written out (CLSD, U/S, BTN, WIP); sentence case;
  briefing-style titles ('ILS RWY 12 unserviceable', 'RWY 09/27 closed'); status chips (IN FORCE / NOT ACTIVE NOW /
  STARTS IN ... / ENDED / CANCELLATION); detail pane = header, title, summary, Validity, Details (one-row Q-line),
  original NOTAM card.
- **USA / Canada airports per the operator's differences sheet (operator 2026-12-16, register Q51).** Rule
  `OPR-USCAN-001` (DRAFT, in `rules/oma_rev41.py` only - it reaches work computers in the OM-A pack; optional, NOT in
  `REQUIRED_OMA_RULES`; Setup Builder template entry added). Every airport whose country is USA / Canada, in every
  role, is calculated with the sheet's values (`engine/region_rules.py`): CAT I lowest 1/2 SM / RVR 1800 ft instead of
  the OM-A 10.1.5.2.4 facility table, note 4 and its equipment penalties (a NOTAM outage there is a review item: use
  the chart's minima for it); CAT II / III lowest RVR (1200 ft / 700 ft) and RVR notes; CAT II/III crosswind (USA 15 /
  Canada 20 kt); approach category by Vref (new optional 'Vref (kt)' field in the Flight step, saved with the flight;
  up to 140 kt C, above D; not entered = aircraft category and an item to check); take-off minimum 600 ft RVR; Canada:
  no LVO take-off for an inexperienced captain; gusts in every role; USA RFF without reductions; inexperienced captain
  visibility (min + 1/2 SM or 1 SM; RVR min + 2400 ft or 5000 ft; alternates not below 1 SM); USA alternate increments
  (+400 ft / 1 SM, two navaids +200 ft / 1/2 SM to the higher, CAT II +300 ft / 3/4 SM, CAT III +200 ft / 1/2 SM added
  to the approach minimum); Canada rows with the two-precision row added to the LOWER minima. Sheet notes (approach ban
  point, EDCT, tarmac delay, all-RVRs-controlling) are shown as information on the airport. Conversions as for
  forecasts (1 SM = 1609 m, 1/2 SM = 805 m). Without the rule (older pack) the OM-A calculation is unchanged. **The
  operator must export a new OM-A rules pack for the work computers.**
  EDTO alternates in the USA / Canada (operator 2026-12-16): EDTO increment first, then the sheet's alternate increments ON TOP (report: separate 'EDTO increment' line, then 'USA / Canada sheet on top'); blank country at an EDTO alternate = UNKNOWN. At every alternate the forecast wind no longer removes a runway from the planning minima (a runway unusable only because of the wind still counts as a precision approach / NAVAID, operator 2026-12-16, Q51 (h)); only when no approach runway suits the wind is the airport still not usable. OM-A 10.1.5.2.4 removed completely (operator 2026-12-16, Q52): CAT I = chart minima in every country (USA / Canada: sheet floor); a NOTAM outage on a CAT I approach is a review item, no penalty.
- **Import EDTO page (operator 2026-12-24).** Step 3 button 'Import EDTO page...' (PDF / text, or a whole package):
  `parsers/edto_page.py` reads the flight package's 'CRITICAL FUEL SCENARIO' block - rule 'APPL RULE ETOPS 60/180'
  (180 -> EDTO 180, 120 -> EDTO 120, other -> dispatcher chooses), each ALTN line's airport and WX window (added, or
  the window replaced when the airport is listed - operator 2026-12-24; other airports stay). The critical point line
  and the GCD / FL / wind / temp / RF/SRP / MINF / TME columns and RMK are shown as information under the table
  (saved with the flight); nothing is calculated from them. Unreadable lines are reported, never guessed. The
  operator's sample stays in `data/flight_packages/` (not committed); tests use a fictional page.
- **Flight package import + Flight Summary (operator 2026-12-24).** Teal 'Import flight package' button under 'New flight' in the Flights panel (folder)
  or drag-and-drop of the package files / folder onto the page. `parsers/flight_package.py` (pure) reads every file of
  the planning system's package ('<KIND>_<flight>_<date>_(<print time>).PDF', kind from the name, else from the text):
  OFP (header, fuel, masses, MEL, remarks), AFP (ATC plan -> flight, STD/STA from DOF + EET, alternates; FIR entry
  times), ETOP / OFP EDTO table (newest file wins -> step 3), MET (airport METAR/TAF -> TAF box; SIGMET/AIRMET per FIR
  with phenomenon, levels, validity, timing vs the FIR entry time; identical copies shown once), NOTAM briefing (NOTAM
  box incl. SNOWTAMs; closures / aids out of service at the flight's airports and en-route NOTAMs naming an airway or
  point of the route, in force STD-1h..STA+3h), WIND (descent + en-route winds, strongest wind / lowest temp), TRACK
  (NAT tracks), MSG (dispatcher's message), SIG / GRAPH (charts shown as pictures with 'Open PDF'; nothing read from
  them; duplicates by size shown once). The package does not give the captain category or the dispatcher: a dialog
  asks both, then the flight is calculated (TAFs refreshed as usual). 'Flight Summary' window tabs: Overview, Message,
  Weather (highlights as written: gusts, WS, lowest vis / ceiling, weather codes), SIGWX, Winds, Wind / route charts,
  Closures, NAT tracks. The package path is saved with the flight (summary re-read on reopen). Briefing fixes:
  labelled item headers ('A/D LLBG ...', 'SNOWTAM BIKF ...') are read, SNOWTAMs converted, a company item ends the
  previous NOTAM; the briefing's General Information company notices are never shown. No mailbox reading / no
  network (operator 2026-12-24: drag-and-drop or a folder; a watched folder is the agreed next step, not built).
  Packages stay in `data/flight_packages/` (company data, not committed); tests use a fictional package.
- **Flight packages folder + Archive (operator 2026-12-24).** `data/package_inbox.py`: ClearToGo looks at the
  packages folder (Settings > 'Flight packages (automatic import)': folder, on/off, 'Look now'; default
  `<data folder>/flight_packages`) at start and every minute. Each package (a sub-folder per flight, or loose files
  grouped by '<flight>_<date>' from their names) becomes a saved flight 'New package' (flight, route, STD / STA only;
  files changed in the last 20 s wait). It is NOT calculated automatically: opening it fills the flight from the
  package into the same saved flight, asks the captain category + dispatcher, then calculates. Newer files for a
  flight not yet opened refresh it; for a flight already worked on they mark it 'Package updated' and opening it
  offers a re-import (captain / dispatcher kept). A package imported by hand gets the same key (no double import).
  Packages of flights already past the archive time are not imported. Packages are read in a background thread
  (about 6 s each), saved on the UI thread. Flights move to an 'Archive' list once their STA has passed - never a future flight (operator 2026-12-24;
  `is_archived`; no STA = active; a package's STA = the OFP's scheduled STA, else STD + EET). By hand: right-click
  'Move to archive' / 'Move back to active' (Home: buttons) - archiving by hand is refused before the STA; 'back to
  active' always wins; the choice survives re-saves. Refresh also adds packages already landed (to the Archive, with
  a message); the automatic look skips them - Dispatch
  Flow flights list (Active / Archive switch, active sorted by STD) and Home 'Recent flights' (Active flights /
  Archive tabs). Home has an 'Import flight package' tile; the import button has its own teal colour (palette
  'import'). Refresh buttons (⟳ next to Active / Archive, and on Home 'Recent flights'): look now, reading
  packages unchanged for 3 s (automatic look: 20 s). Files are only read; no network, no mailbox. Tests never look
  at the real folder (conftest).
- **OM-A 10.3.18.3.4.4 Wind & Runway Limitations - remarks (operator 2026-12-22, register Q55).** The captain table
  was already applied; added to rule OMA-10.3.18.3.4.4-01: the F/O column (`fo`; A320 25/20/10, A330 25/25/10, RWYCC
  3 and below not authorised) -> wind-check note 'F/O crosswind limit exceeded on RWY ...: the F/O may not be pilot
  flying' (also an F/O during IOE, remark 3; not on short / narrow runways where CM1 is PF anyway); remark 4
  inexperienced captain max 25 kt (`inexperienced_captain_max_kt`; the lower of it and 10.1.5.2.10 is the cap, shown
  in the wind details and the commander check); remark 6 F/O not PF when windshear (WS groups) or a gust above 10 kt
  is expected (`fo_pf_max_gust_kt`). The F/O notes are advice: the dispatch status uses the captain's limits. Older
  packs without the new keys: no F/O notes, cap from 10.1.5.2.10 only. **New OM-A rules pack needed.**
  Q55 answered 2026-12-22: any gust above 10 kt (not the spread); A330 RWYCC 0 = not authorised (captain and F/O).
  *SNOWTAM vs the OM-A table* (operator 2026-12-22): the table's 'runway surface condition' column is in the rule
  (`surface_conditions`, rows: condition; depth above; depth up to; OAT above; OAT at or below; RWYCC - Setup Builder
  'rows' field). `engine/runway_condition.py` compares each SNOWTAM third (condition + depth, METAR OAT for compacted
  snow) with it: when the table gives a LOWER code, or the condition / depth is not in the table, the wind check says so
  with the crosswind limit at that code. Advice only (the reported RWYCC is used; status unchanged); unknown depth /
  OAT -> lowest matching row. Older packs without the rows: no cross-check.
- **Calculate updates the TAFs first (operator 2026-12-20).** Calculate (header button, 'Calculate now', last
  step) downloads the latest TAF of every flight airport (as 'Generate TAFs', rule OPR-WXN-001) and adds only TAFs
  not already in the box; the newest TAF per airport is used. A failed download: calculated with the box, status
  line 'TAFs NOT updated'. Reopening a saved flight does not download.
- **Fuel tankering - destination temperature at landing (operator 2026-12-20, register Q54).** New Dispatch Flow tab
  'Temperature' (`engine/tankering.py`, `ui/temp_timeline.py`): OAT at landing (STA) from the dispatcher's entry, else
  the hourly MET Norway Locationforecast for the destination position (`online/temp_fetch.py`, rule OPR-TMP-001 - 7th
  network exception: only lat/lon sent; downloaded once per destination after Calculate, or with the button),
  interpolated, never extrapolated; none -> UNKNOWN. TAF TX / TN decide alone when the whole TAF period is above
  the 'not recommended' limit / below the 'not permitted' limit. OM-A 10.1.8.2 limits (rule OMA-10.1.8.2-02) on
  every flight: above 10 C may be considered, 10-5 not recommended, below 5 not permitted (minimum-refuel exception).
  Visible moisture (rule codes RA SN DZ SG PL GR GS IC UP BR FG) in the TAF groups in force around landing / the METAR
  is warned and makes 'may be considered' CONDITIONAL. Timeline: model line, METAR, TAF TX / TN, landing marker,
  limit lines. Shown in three places (operator 2026-12-20, preview option 4): a coloured badge under the flight header
  (click = Temperature tab), a line on the destination row of the airport table, and the tab. The Flight Assessment
  report has a short "Fuel tankering (destination)" section (forecast downloaded there too). The other OM-A tankering conditions are listed to confirm. Advice only (does not change the dispatch
  result). **The operator must export a new OM-A rules pack** (new parameters of OMA-10.1.8.2-02); without them the
  moisture warning says it is not configured.
- **Dispatch aids (operator 2026-12-14, mock-ups approved).** Every answer is the SAME engine run again; nothing
  changes the flight until the dispatcher applies it.
  - *Re-check before departure* (`engine/recheck.py`, `ui/recheck_dialog.py`; 'Re-check...' in the Dispatch Flow
    header and on a saved flight's right-click menu): the latest TAFs / NOTAMs / SNOWTAMs are ADDED to the flight's
    boxes (the engine uses the latest TAF and applies NOTAMR / NOTAMC), both results are calculated now and compared
    per airport (worse / better / unchanged, the new NOTAM or TAF first as the cause). 'Apply' writes the same text
    to the boxes and recalculates. A NOTAM box that said NIL loses it once NOTAMs are added (shown in the comparison).
  - *What would make it valid* (`engine/whatif.py`, `ui/whatif_dialog.py`; link in the result box and the Checks tab):
    required vs worst forecast and the shortfall; the smallest departure delay (30-min steps, 12 h, every window
    moved) that improves the airport, with the other airports that change; the other planning options already
    evaluated by the weather check (`flags['option_results']`); approaches not usable; 'Suggest airports...' for
    alternates / EDTO / 60-min airports.
  - *Timeline* (`engine/timeline.py`, `ui/timeline_dialog.py`): every airport on one UTC axis - the window, the TAF
    periods coloured by the weather check's own comparison with the minima used (`flags['taf_timeline']`) and the
    NOTAMs with an effect (D) schedules drawn per day). Display only.
  - *SNOWTAM / RWYCC* (`parsers/snowtam.py`): ICAO GRF SNOWTAMs (line and lettered formats) in either box are read
    per airport (`AirportDataInput.snowtam_raw`), never as NOTAMs; shown in the decoder (RWYCC per third with the ICAO
    RCAM braking-action words) and in the NOTAMs tab. The dispatcher can also enter a reported RWYCC per runway
    (step 5, saved with the flight, `Flight.runway_conditions`; used instead of the SNOWTAM for that runway). The wind
    check uses a reported code only when it is LOWER than the code assumed from the weather (5 with precipitation,
    else 6): crosswind limit from the OM-A table for that code (both runway ends); a code the table marks not
    authorised = runway not usable; a runway judged on a reported code is at most CONDITIONAL (verify at the time of
    use). No new OM-A value; no new required rule.
- **Dispatcher name required (operator 2026-12-13).** Dispatch Flow, Flight step, under Captain: red until typed;
  Calculate refuses without it (like the captain, Q37); every new flight starts empty; saved with the flight
  (`flow_state["dispatcher"]`, `Flight.dispatcher_name`), shown in the flight header and the report. Flights saved
  before are reopened without recalculation until the name is entered. Tests: `DEFAULT_DISPATCHER` (empty in the
  program) is set by `tests/conftest.py`; marker `dispatcher_not_named` checks the requirement.
- **En-route / EDTO airports: remove per row (operator 2026-12-13).** 'Remove selected' sat at the end of the add
  line (off the edge) and a row was hard to select: each row now has its own Remove button, 'Clear all' empties the
  list, and a click selects the whole row.

## Information required from you (next)
1. **Review the DRAFT OM-A rules** (Operational Rules page plus `docs/OMA_REQUIREMENTS_REGISTER.md`) and answer
   questions Q1–Q12.
2. ~~Base tailwind limit (Q8)~~ - closed 2026-11-16 from the A320 / A330 FCOMs (rules FCOM-A320-LIM-01 /
   FCOM-A330-LIM-01, per registration). Still welcome: any fleet-directive wind limits.
3. Authorised airports: use (Q14); A320 corrections (Q15); A330 pair-table meaning (Q16); A330 entry corrections
   (Q17); A/B/C categories; the USA Special PIC list.
4. **Airport data source** for the airports you dispatch to (Jeppesen minima, runway lighting, RFFS category),
   from an authorised source.
5. **Priority** for the next OM-A sections (suggested order: fuel 10.1.8, failed equipment and LVP 10.4, en-route
   alternates 10.1.5.5).
6. Company policy on maximum METAR age (not in the OM-A). TAF: closed 2026-12-25 - used within its own validity period, no separate age limit. Q32 / Q40 closed 2026-12-25: round up (note 4 not in use since 2026-12-16).

## Roadmap
- **Phase 2 (continue):** next OM-A sections and operator verification of DRAFT rules. Airport minima are entered
  manually.
- ~~Phase 3 – live data~~ **Cancelled (operator decision 2026-11-16):** no live weather/NOTAM feeds. The dispatcher
  pastes METAR/TAF/NOTAM text; "Paste briefing…" sorts a full briefing to the flight airports.
  **Exception (operator decision 2026-11-29, Q45):** Dispatch Flow step 3 'Suggest EDTO airports...' downloads the
  TAFs of the authorised airports within the 120 min distance of the route from aviationweather.gov (OPR-WXN-001),
  assesses them with the same engine and lists them best first. The dispatcher chooses; the TAF is then added to the
  TAF box marked as downloaded. NOTAMs are still pasted (without them a suggestion is at best CONDITIONAL).
  Step 2 'Suggest alternates...' does the same for destination alternates (authorised airports within the 120 min
  distance of the route, nearest to the destination). EDTO replacements only fill the EDTO part of the route (beyond
  60 min of every authorised airport). Downloaded TAFs are acceptable for the dispatch (Q45a). RFF: A330 below
  CAT 8 is red in the flow (Q46, OPR-RFF-001). LPV and LNAV/VNAV = NPA (Q20, operator 2026-12-04).
  **NAT tracks (operator 2026-11-30, Q47):** Dispatch Flow 'NAT tracks' downloads the FAA NMS North Atlantic track
  messages (OPR-NAT-001) and says whether tracks in the flight's direction are valid at the 30W crossing. After Calculate, a failed EDTO airport or alternate opens the suggestions by itself.
- **Phase 4 – Suitability:** RWYCC input, performance hooks, alternate ETA from distance/route.
- **Phase 5 – EDTO & crew.**
- **Phase 6:** CSV/Excel import, multi-flight sessions, PDF reports, alerts, Windows executable.
- **Step-down shown in the Calculation tab (operator 2026-12-24, LCLK screenshot).** The destination-alternate table
  (OMA-10.1.5.4-03, 'step down') was applied by the engine, but when the inexperienced captain's minimum applied the
  calculation lines hid it ('standard alternate table: no addition'). The step-down now has its own line before the
  captain line: 'Step-down (alternate table) - CAT I -> non-precision RVR, ceiling at or above MDH: uses the
  <approach> minima' (CAT II / III -> CAT I RVR). Display only; the minima are unchanged.
- **HTTPS certificates checked by Windows (2026-12-24, operator screenshot 'CERTIFICATE_VERIFY_FAILED' on the
  temperature download).** MET Norway (api.met.no) uses a HARICA root that Windows fetches only on demand; Python's
  own check knew only the roots already on the PC. All downloads now open through `online/https.py`
  (`truststore`: Windows verifies, as Edge / Chrome; also accepts a company's TLS-inspection certificate). The check
  is never switched off. New dependency `truststore` (requirements.txt / pyproject).
- **Redesign 'Today's flights' + flight screen (operator 2026-12-24, mockups approved).**
  - Rail: five entries - Flights, Map, Weather, Reference, Settings. Every page keeps its name (`navigate()`); the
    databases, OM-A Library, rules, NOTAM Analysis, EDTO Assessment, Flight Assessment (classic) and Assessment
    History open from the new Reference page (`ui/pages/reference.py`, '‹ Reference' back link), which also holds
    'rules waiting' and 'information required' (moved from Home). The disclaimer and UTC clock are on the status
    line; the top bar appears only for the rule-base warning.
  - Home = flights board (`ui/pages/dashboard.py`): Upcoming / Airborne / Archive (archive = STA passed, as before),
    columns STD, flight, route, aircraft, captain ('Choose…' in amber for new packages), status chip, first thing to
    resolve, departs / lands in; preview card with the to-resolve list and a small timeline; one notice bar for new /
    updated packages and flights added to the archive (`MainWindow.notify`, replaces the refresh popup).
  - Flight status and 'to resolve' list: `engine/flight_todo.py` (pure) from the calculated airport rows - worst
    status (INVALID > UNKNOWN > CONDITIONAL > VALID) shown as NO-GO / NOT CONFIRMED / CHECK / GO; saved with the
    flight (`verdict`, `todo`, `windows`). Fuel tankering is listed as ADVICE and never changes the verdict.
  - Flight screen (Dispatch Flow): '‹ Today's flights'; Edit flight / Re-check / NAT tracks / More (TAF / NOTAM,
    Flight Summary window, Timeline window, What would make it valid) / Calculate. Verdict headline = worst airport
    result (the EDTO verdict next to it), one card per item to resolve with 'Show on timeline' and its next step
    (Find replacement / Review NOTAMs / Show details). The airport timeline of the Timeline window is now always on
    the page (`ui/flight_timeline.py`: role + required minima per airport, NOW / STD / STA lines, click = airport);
    Table view kept. The flight package summary is a 'Flight package' tab (`FlightSummaryView`). The saved flights
    list beside the flight is replaced by the board.
  - TAF tab and report: the TAF group whose period fails the check in the window is marked red with the required
    value ('× fails: needs 1500 m / 700 ft'), from the weather check's own period results (`flags['taf_timeline']`).
  - Tests: `tests/test_flight_todo.py`; board / navigation tests updated to the new layout.
  - Follow-up (operator 2026-12-24):
    - Timeline: back to the previous route timeline on the page ('not very understandable'); the airport timeline
      (`flight_timeline.py`) is kept in code but hidden.
    - NOTAMs tab: CAUTION only for runway closure, TORA / TODA / ASDA / LDA change, aerodrome closure, curfew /
      operating hours, ILS / LOC / GP outage (`notam_view.CAUTION`), then the NOTAMs used in the minima; every other
      NOTAM is counted and named by ID with 'Show all NOTAMs' (full list, inactive ones marked). Display only - the
      checks, results and the 'NOTAMs to review' item are unchanged (SYS-002). The report keeps every NOTAM.
    - Flight package sub-tabs drawn as underlined text (`SubTabs`), so they differ from the boxed main tabs; the
      'Flight package' tab appears as soon as a package is imported.
    - Map: the real route from the OFP route log (`flight_package.ofp_route`: each point with its printed position,
      departure to destination, oceanic '6310N' shown as 63N010W). Saved with the flight (`ofp_route`) and drawn
      instead of the airways when the plan's departure / destination match - no navigation database needed.
    - Map, second pass: flights saved before the route was kept read it from their package OFP when opened; a flight
      plan drawn on the Map on its own finds its package in the packages folder (`package_inbox.ofp_route_for`,
      matched on the OFP's own flight number / departure / destination - file names carry e.g. XY01231).
    - CAUTION NOTAMs stay on the result ('keep it on the result'): named first on the airport's to-resolve item, or a
      CAUTION item for an airport that is GO (`flight_todo.caution_notams`). Information only - the verdict is
      unchanged; NOTAMs without an automatic check still raise CHECK (SYS-002).
    - NO-GO / NOT CONFIRMED (operator 2026-12-25 'show me the items why it is NO-GO'): under the verdict only the
      airports that cause it (`flight_todo.split_by_verdict`); the CHECK / CAUTION / advice items fold under
      'Also: N airport(s) to check, ...' (one click, never dropped - SYS-002). On a NOT SUITABLE item the reason comes
      first, the CAUTION NOTAMs after it. A CHECK flight still lists everything.
    - To-resolve text tidied (operator 2026-12-25 'a complete mess'): weather reasons in a few words + the TAF group
      (`flight_todo.tidy`; the full text stays in Checks / report); CAUTION NOTAMs on their own line, short, cut at a
      briefing footer that ran on into the NOTAM text.
    - FIX: statute-mile increments are added in statute miles (`minima._vsum`): USA one / two facilities, CAT II/III
      sheet rows and the Canada fallback added 805 + 805 m = 1610 m, so a 1 SM (1609 m) forecast failed by 1 m
      (KPHL, destination alternate). Metre values are added unchanged.
    - Verdict = only what stops the dispatch (operator 2026-12-25, mockup option A): the box shows the NOT SUITABLE /
      NO DATA airports (closures in force during the window in red under the reason); every other airport is one
      thin line in 'To review before dispatch' (`flight_todo.review_list`: tags, NOTAM count, CAUTION count, a
      'Reviewed' tick = the existing 'Checked' acknowledgement of all its open items; NOT SUITABLE reasons can
      never be ticked). A CHECK flight shows only the amber line + the checklist. Closures: an airport is NOT
      SUITABLE only when no usable runway / approach is left (existing engine); otherwise CAUTION tag.
    - Archive folder (operator 2026-12-25, Settings > Flight packages): when a flight is archived (STA passed or by
      hand) its package moves from the packages folder to the archive folder (`package_inbox.archive_package`:
      sub-folder whole, loose files into '<FLIGHT>_<DATE>/'; only packages inside the packages folder; nothing
      overwritten; a file in use is retried at the next minute). The flight keeps pointing at its files; its package
      key is kept so newer files still update the same flight. Empty = nothing moves.
    - NOTAMs tab filter (operator 2026-12-25 'lights are important - a filter where I tick which NOTAMs to show'):
      'Filter' drop-down above the list with one tick per kind (`notam_view.GROUPS`, kept in the user settings).
      Unticked kinds are not listed but counted by ID and kind; CAUTION kinds (closures, hours) are always listed;
      display only - checks, review items and the report are unchanged. Default (operator 2026-12-25, 'show all the notams, and mark the relevant ones'): every kind ticked (`notam_view.DEFAULT_HIDDEN` empty) and the tab opens on ALL NOTAMs, relevant first - badges CAUTION / PENALTY / TO REVIEW, the rest marked INFO and greyed with 'no effect: <reason>'; 'Show relevant only' link for the short view.
    - TAF box (operator 2026-12-25, 'below minima = NO GO, according to the OM-A table'): a group the OM-A 10.1.7.4 table makes APPLICABLE and below minima = red 'fails' (NO GO, unchanged); a group below minima that the table says 'may be disregarded' (dual approval SOM + PIC; persistent TEMPO at the destination also note 1) = amber with that condition (CHECK, unchanged). Display only. DEMO-WX-001: no separate TAF age - its own validity.
    - Q15 A320 list corrections (operator 2026-12-25) in OPR-APL-001 (`oma_rev41.py` - NEW OM-A PACK NEEDED): corrections, `remove_duplicates`, `notes`, `no_iata` (`approval_list.operator_fixes`); `Repository.reapply_approval_fixes` corrects the STORED list at start and after an OM-A pack import (no PDF re-import; old list kept inactive). EYKI = Kaisiadorys, no IATA; EZNV -> ENZV/SVG; URRR removed (`remove`). Q15 closed.
    - Second-level tabs (flight package: Overview / Winds ...) no longer cover the flight's tab bar (gap above, own pane offset). Smooth animations (operator 2026-12-25): `ui/animations.py` - a page shown in a stack (tab change, navigation) fades in (170 ms), buttons pulse when pressed (150 ms); the effect is removed at the end; Settings > Appearance 'Smooth animations' (off by default in headless runs). Setup Builder knows the new OPR-APL-001 keys (remove_duplicates, notes rows [ICAO, note], no_iata).
    - Flight screen LAYOUT A (operator 2026-12-25, mockup choice): route timeline across the top; below it a splitter - LEFT column (`body_sa`): verdict with the NO-GO reason cards (stacked to fit) and the AIRPORTS list (`flight_todo.airport_list`: every airport once, worst first, reason / items to review, 'Reviewed' tick, click = open; advice below) replacing the wide 'To review before dispatch' box; RIGHT: the chosen airport (tiles, checks) with its tabs, always on screen (no page scrolling). 'Larger view' hides the timeline and the left column.
    - Second-level tabs: tab bar base line off (`setDrawBase(False)`) - it showed as a line broken by the selected tab (Night mode). Checks tab highlighted (operator 2026-12-25): red dot = failed checks, amber = items to check (`_mark_checks_tab`, an icon so the theme's tab colours stay).
    - Flight package tab moved first in the flight tabs (operator 2026-12-25); tabs are found by widget (`_tab_i`), never by position.
    - 'To review before dispatch': one line per AIRPORT (operator 2026-12-25, 'why 2 separate KJFK?') - an airport with two roles (destination + EDTO airport) keeps both checks (different time windows) but is listed once, its NOTAMs counted once by id; the tick reviews every role.
    - FIX: FAA 'NAV ILS RWY 22L IM U/S' (inner marker) was read as an ILS outage (ILS treated unusable + CAUTION
      'ILS INOP'); now a marker NOTAM (no OM-A penalty for the inner marker) that stays for review.
    - FIX: taxiway closures naming runways as boundaries ('TWY E BTN APCH END RWY 22R AND APCH END RWY 22L CLSD')
      were read as RUNWAY closures (runways dropped from the calculation, false CAUTION / possible NOT SUITABLE);
      the subject (first word TWY / APRON / RAMP / STAND) now decides: taxiway NOTAM.
    - OPR-NOTAM-002 extended (operator 2026-12-25): COPTER procedures not relevant; SID / ODP / take-off minimums
      NOTAMs relevant only at the departure airport. IAP amendments, RLLS and markers stay for review.
    - Fewer needless CHECKs (operator 2026-12-25, OPR-NOTAM-002 (7)-(9), Q58): FAA IAP NOTAMs only for the approach
      the minima use (`checks._iap_not_used`, `notam_analysis.iap_concerns`; approach not read = review); obstacle /
      crane NOTAMs information unless a runway / distance / approach / procedure effect is stated (more obstacle
      words recognised); RLLS / inner marker = no OM-A penalty = no effect. Default Vref per aircraft type
      (Airport Database > aircraft, `AircraftType.default_vref_kt`, additive column; kept by the fleet sync): used
      for the USA / Canada approach category when the flight has no Vref - no 'Vref not entered' item then.
    - Temperature chart: the mouse shows the model temperature at that time (straight line between hourly values).
    - Header toolbar = option A 'segmented toolbar' (operator 2026-12-25): Edit flight / Re-check / NAT tracks / More in
      one bar with drawn icons, Calculate (play icon) on its own; the NAT answer colours that segment's text + icon.
    - Ceiling tile: when the planning minimum has no ceiling (precision approach at the destination outside
      USA / Canada, OMA-10.1.5.4-02) the tile shows the forecast ceiling against the DH / MDH of the approach used
      (`route_board.landing_height`: landing minimum after the company minimum / NOTAM steps, DH or MDH as printed).
      Display only - the weather check and result follow the OM-A rule as before (Q57, operator 2026-12-24: BKN / OVC
      below the DH / MDH counts only for a non-precision approach; a precision DH tile below it reads 'no effect'). A TAF without a BKN / OVC layer
      reads 'no BKN/OVC'; the ladder says 'no ceiling' instead of '-'.
    - Board preview: 'WEATHER WINDOWS (UTC)' with a one-line explanation, role, window times and the result in words
      per airport, dashed STD / STA lines.
    - Tests: CAUTION categories (`test_notam.py`), route log + packages-folder lookup (`test_flight_package.py`),
      Map (`test_fpl_route.py`), CAUTION on the result (`test_flight_todo.py`), NOTAM view tests updated.
- **TAF download shown on the flight screen (operator 2026-12-26).** Calculate already downloads the latest TAFs first
  (2026-12-20); the result is now a line under the verdict and at the top of the TAF tab: 'TAFs updated DD HHMMZ ·
  n new (ICAOs) · n already the latest · no TAF online: ...' (grey; amber when an airport has no TAF online), or a red
  'TAFs NOT updated (time) - calculated with the older TAFs in the box.' with the reason. Cleared on a new / reopened
  flight (a reopened flight was not downloaded now). Test: `test_edto_suggest.py::test_calculate_downloads_the_latest_tafs_first`.
- **TAF choice: the newest TAF that covers the period (operator 2026-12-26, LLBG screenshot).** Calculate had
  downloaded a newer LLBG TAF (valid from 26/00Z) for a flight departing 25/1400Z; 'the newest TAF is used' then
  replaced the briefing TAF (2512/2612) and the departure showed NO DATA. Now `split_briefing(..., windows)` uses,
  among several TAFs of one airport, the newest one that covers the airport's whole assessed period
  (`engine/windows.taf_periods`, all roles of the airport together); none covers -> the newest, as before (the
  checks report it). A note says which was used. Test: `test_briefing.py::test_newest_taf_that_covers_the_period_is_used`.
- **Credit (operator 2026-12-26).** Bottom of the Settings page, small plain text: 'ClearToGo was made by Aviv Cohen' (`cleartogo.AUTHOR`). Test: `test_credit.py`.
- **Map Layers (operator 2026-12-26).** 'Layers (n)' menu on the Map (remembered, QSettings `map/layers`): Route, EDTO
  circles, Flight airports by TAF result (wx_status of the flight open in Dispatch Flow, worst per airport; hover =
  role / window / result; destination alternates added to the map), Airports (all 19k bundled, IATA first, more when
  zoomed in), VOR / VOR-DME / VORTAC / TACAN, NDB, Airways (the dispatcher's Navigraph data only), Countries (borders +
  names: `resources/countries_50m.json`, Natural Earth public domain, bundled - never downloaded). Symbols and labels
  thinned by zoom (no overlaps); 'Zoom in to see ...' when a layer is too dense. Coast / borders / grid built once per
  map centre (pan / zoom 0.04-0.09 s). Weather radar: NOT built - operator 2026-12-26: left for now (the
  free radar sources are non-commercial only; a paid commercial licence would be needed). Test: `test_map_layers.py`.
- **Flight header design B (operator 2026-12-26, picture mockup).** Route strip card (departure + STD, dashed line with the aircraft and the block time, destination + STA), AIRCRAFT card (registration, type, EDTO), TANKERING card in the result colour (word, temperature at landing; click = Temperature tab). `ui/flight_header.py`; cards painted in the current theme colours.
- **Clean pickers (operator 2026-12-26).** All drop-down lists: chevron arrow, rounded list with padded rows, hover / accent selection (`combobox-popup: 0`). All calendar pop-ups (`theme.CalendarStyler`, on every open): chevron month buttons, Mon-Sun short day names, no week numbers, no red weekends, other-month days greyed, today in the accent colour.
- **USA / Canada: penalties only, no step-down (operator 2026-12-26).** The engine already used only the USA / Canada tables (operator sheet) there; the Calculation tab wrongly showed the USA '2 NAVAIDs' / Canada '2 precision' option (two approaches) as a 'Step-down' line. Now a step-down line only for the standard OM-A table, and the USA / Canada line names the penalty row used (e.g. '2 NAVAIDs, add to the HIGHER minima (ILS 04R + ILS 33L)'). Test: `test_oma_rules.py::test_usa_alternate_shows_penalty_row_not_step_down`.
- **Main buttons style A 'Ink' (operator 2026-12-26, mockup A).** Primary buttons (Calculate, New flight, Find replacement, ...) and the primary action tiles: near-black navy (#0F1B2D, hover #26364D), white text, 6 px corners; Night: light (#E6EDF5) with dark text. Palette keys `primary`, `primary_hover`, `primary_text`.
- **NOTAMs tab caution symbol (operator 2026-12-26).** A red caution triangle on the NOTAMs tab when the selected airport has CAUTION NOTAMs (next to 'NOTAMs (n caution / m)'). Header block time '12h 18m block'.
- **ClearToGo title bar (operator 2026-12-26, mockup A + 'add if the airplane GO or NO-GO').** One bar in the app colours replaces the Windows bar: logo + name, section (Flights / Map / Weather / Reference › page / Settings), the open flight ('XY123  LLBG → KJFK') with its result badge (GO / NO-GO / CHECK / NOT CONFIRMED - the same as the flight screen; click = back to the flight), UTC clock (moved from the status line), window buttons. Native caption hit-testing keeps drag, Aero snap, double-click maximise, Win+arrows, resize borders, shadow and Win 11 rounded corners; maximised = the monitor work area. Settings > Appearance > 'Standard Windows title bar' brings the normal bar back after a restart. `ui/title_bar.py`, tests `test_title_bar.py`.
- **Register answers (operator 2026-12-26).** Q35: destination gusts are shown per runway ('with gusts XW/TW'); above the limits = CHECK 'may be disregarded at destination' (10.1.7.4, dual approval), never NO-GO. Q38: a 60-min en-route airport that does not fit keeps its own NOT SUITABLE / NO DATA but is a WARNING on the flight (verdict at most CHECK because of it; 'Find replacement'). Q34 (period of validity p.708: ETA-1h to latest ETA+1h) and Q39 (PROB30/40 = the 'All TEMPO variations / PROB30/40' column) confirmed - already so, no change. Q29 and Q36 deferred.
- **NOTAMs tab: compact list (operator 2026-12-26, mockup option A; 'Read more' link removed).** One line per NOTAM: effect chip (CAUTION / PENALTY / TO REVIEW / NO EFFECT / NOT IN FORCE), ID, the decoder's one-line summary (`notam_view._title_of`: decoder title + start of the plain text - never guessed; falls back to the NOTAM's own words), validity, chevron. Click the line = the whole NOTAM text, its effect (penalty / why flagged / no-effect reason) and Decode / Copy text open under it; click again = closed. Opened from Checks = opened and highlighted. Exported reports keep the full-text layout (`_notam_rows`).
