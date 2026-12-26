# OM-A Requirements Register

_Source: ISRAIR OM-A (GENERAL / BASIC), file `OMA_REV41.pdf`, 924 pages. Revisions are per chapter: ch.10 Rev 41
(10-AUG-2026); ch.1–3, 5–7, 9 Rev 40 (01-JUL-2026); ch.11 Rev 39 (04-NOV-2025); ch.4, 8, 12–15 Rev 38 (20-SEP-2025)._

_The operator holds no OM Part B: all operational data must come from the OM-A. Where the OM-A refers to OM-B, the
value is treated as missing and listed as a question._

_"p." = PDF page index (use **OM-A Library → Go to page**). Every implemented rule is **DRAFT**: transcribed and
checked against the rendered page, but **not yet verified by the operator**. Verify each rule in **Operational Rules**
(set it to VERIFIED, with a reason) before any operational reliance._

Status legend: ✅ implemented (DRAFT rule) · 🟡 partly implemented · ⬜ not yet implemented · ➖ informational only.

## 1. Fleet and aircraft

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| Approved airplanes: A-320-232 (4X-ABF/ABG/ABI/ABS/ABT/ABW/ABX/ABY), A-330-243 (4X-BAK/BAL) | 2.3.3 (Rev 40) | 57 | OMA-2.3.3-01 | ✅ registration checked against type |
| A320 / A330 are approach category C | 10.1.5 | 313–314 | aircraft records | ➖ |
| Crosswind limits by RWYCC, Captain, gust included (A320 38/38/29/25/20/10, A330 T/O 32/32/27/20/20/10, LDG 45/45/27/20/20/10). Table valid for runways ≥ 45 m wide and ≥ 2000 m long | 10.3.18.3.4.4 | 613–616 | OMA-10.3.18.3.4.4-01 | ✅ (table is an image, read visually) |
| F/O crosswind column (A320 T/O & LDG 25/20/10, RWYCC 3 and below not authorised; A330 T/O and LDG 25/25/10, RWYCC 3 and below not authorised); F/O during IOE = F/O limits (rem. 3). Advice: 'the F/O may not be pilot flying' - the dispatch limit stays the captain's | 10.3.18.3.4.4 rem. 3 | 613–616 | OMA-10.3.18.3.4.4-01 `fo` | ✅ advice only (2026-12-22) |
| Inexperienced captain: maximum crosswind 25 kt (same value as 10.1.5.2.10; the lower of the two is used) | 10.3.18.3.4.4 rem. 4 | 614, 616 | OMA-10.3.18.3.4.4-01 `inexperienced_captain_max_kt` | ✅ (2026-12-22) |
| F/O shall not act as PF whenever windshear or a gust value greater than 10 kt is expected | 10.3.18.3.4.4 rem. 6 (A330 rem. 5) | 614, 616 | OMA-10.3.18.3.4.4-01 `fo_pf_max_gust_kt` | ✅ advice only (Q55 confirmed) |
| Runway surface condition -> RWYCC (left part of both tables: contaminant, depth, OAT for compacted snow). Used to cross-check SNOWTAM conditions/depths against the reported RWYCC | 10.3.18.3.4.4 | 613, 615 | OMA-10.3.18.3.4.4-01 `surface_conditions` | ✅ advice only (2026-12-22) |
| Tailwind limit: "according to the aircraft limitation (refer to the OM part B)". **No numeric value anywhere in the OM-A** (all 924 pages searched, image pages included) | 10.3.18.3.4.4 rem. 7 / 6 | 614, 616 | OMA-10.3.18.3.4.4-02 | 🟡 **base value to be entered by the operator** (see Q8) |
| Short runway (< 2000 m): tailwind limit − 5 kt | 10.3.18.3.4.5 | 617 | OMA-10.3.18.3.4.4-02 | ✅ |
| CAT II/III: crosswind ≤ 20 kt (15 kt US), tailwind ≤ 10 kt | 10.1.5.2.6 / .7 | 337, 340 | OMA-10.3.18.3.4.4-02 | ✅ CAT II/III options dropped when exceeded |
| Narrow runway (30–45 m): crosswind 25 kt dry / 20 kt wet for captains with narrow-runway simulator training, otherwise 15 kt; A330 minimum width 45 m | 10.3.18.3.4.5 | 617 | OMA-10.3.18.3.4.5-01 | ✅ |
| Wind policy: gusts count for crosswind and tailwind; VRB treated as tailwind; company maximum 65 kt including gusts | 10.3.18.1.8 | 559 | OMA-10.3.18.1.8-01 | ✅ |
| F/O crosswind limits and F/O not PF when gusts > 10 kt | 10.3.18.3.4.4 | 613–616 | — | ⬜ not used (dispatch uses Captain limits) |

### Operations Specifications (CAAI, scanned images)

| Item | A320-232 | A330-243 | p. | Rule |
|---|---|---|---|---|
| Registrations | 4X-ABF, ABG, ABI, ABS, ABT, ABW, ABX, ABY | 4X-BAK, BAL | 53–55 | OMA-2.3.1-01 ✅ |
| EDTO | **only 4X-ABI, ABS, ABT**: threshold 60 min, max diversion 120 min | approved: threshold 60 min, max diversion 120 min | 53–55 | ✅ |
| LVO approach | CAT II RVR 300 / DH 100; CAT IIIA RVR 200 / DH 50 (auto-land for CAT II RVR < 350 m) | **not approved** | 53–55 | ✅ no CAT II/III credit for A330 |
| LVO take-off | RVR 175 m | **not approved** | 53–55 | ✅ (the app never plans below 400 m) |
| Area of operation | EUR, MID/ASIA, AFI | EUR, AFI, MID/ASIA, NAM, NAT | 53–55 | ➖ shown |
| Circle-to-land | authorised to 1000 ft ceiling / 5000 m | same | 53–55 | ➖ (OM-A 10.1.5.2.1 is more restrictive; see Q12) |

## 2. Aerodrome authorisation and categorisation

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| Operate only to/from pre-approved aerodromes, by use (destination / alternate / refuelling) | 2.3.7.1 | 88 | OMA-2.3.7-01 | ✅ **A320 list imported** (245 rows, 238 airports); A330 list pending; use not specified by the list (Q14) |
| No operations outside Israel to aerodromes without ATC tower service | 2.3.7.3 | 89 | OMA-2.3.7-01 | ➖ shown as information |
| New / temporary destination approval procedure (VP Ops) | 2.3.7.5 | 89–92 | — | ➖ |
| Aerodrome categories A / B / C and commander qualification for B and C | 10.1.4.3 | 303–304 | OMA-10.1.4.3-01 | 🟡 logic done; **category per airport required** |
| USA Special PIC airports | 10.1.4.3 | 304 | OMA-10.1.4.3-01 | 🟡 flag per airport; **list required** |
| Aerodrome competence validity of 12 months | 10.1.4.3 | 305 | — | ⬜ crew records not in scope |

### Authorised airports lists (per aircraft type)

| List | Source | Rows | Airports matched | Needing review | Red text | Grey shading |
|---|---|---|---|---|---|---|
| A320 | `OneDrive\桌面\Authorized airports\A320.pdf` (imported 2026-11-16) | 245 | 238 | 22 | 26 | 34 grey + 1 light grey |
| A330 | `A330 1.pdf`, `A330 2.pdf`, `a330 3.pdf`, `a330 4.pdf`, `a330 5.pdf` (scanned images, **transcribed** from the rendered images and checked row by row; imported 2026-11-16) | 122 entries | 86 | 6 | — | — |

**Colour markings** (red text, grey or blue shading) **carry no meaning**, per the operator on 2026-11-16 (closes Q13).
They are recorded for reference only.

Engine behaviour for A320/A330 flights:
- Airport on the type list → VALID.
- On the list but the entry has a data issue → CONDITIONAL.
- Not on the list → INVALID.
- List for that type not loaded → UNKNOWN.

**A330 list notes:**
- `A330 1.pdf` is a four-column table (ICAO IATA | ICAO IATA), for example LKPR → EDDB and LLER → LLBG. Both
  columns are imported as authorised; the pairing is kept as a note (Q16).
- **Entries needing review:**
  - **Corrected 2026-11-16 (operator):** BKK → VTBS (Bangkok Suvarnabhumi); LFPG "CGD" → CDG (Paris);
  - HYD/VOHS, PVG/ZSPD and SZX/ZGSZ have their codes in swapped columns (imported as VOHS, ZSPD, ZGSZ);
  - UCFM is listed with "BSZ" (the A320 list has FRU).
- The A330 list gives full ICAO codes that look like the intended entries of the unmatched A320 rows PEK/ZBA
  (→ ZBAA), PVG/ZSP (→ ZSPD), SZX/ZGS (→ ZGSZ) and OJAI "AM" (→ AMM). The A320 list was **not** changed; confirm
  under Q15.

**A320 list entries needing correction or confirmation** (the importer flags them; nothing is changed):
- **No valid ICAO, cannot be matched:** PEK/ZBA, PVG/ZSP, SZX/ZGS (columns swapped and ICAO truncated?).
- **Codes in the wrong columns:** HYD/VOHS (imported as VOHS).
- **IATA incomplete or missing:** OJAI "AM", HHMS "MS", EPWA "WA", EYKI (no IATA).
- **Same IATA under different ICAO codes:** FAO (LPFR and EKVG), LED (ULLI and EZNV), ROV (URRP and URRR).
- **Duplicates:** EGBB (rows 33/240), UWKD (96/97), LDPL (173/174), ENTC (241/243).
- **Please verify (not flagged by the software; based on general knowledge only):**
  - EGPD is Aberdeen, not GDN (Gdańsk is EPGD);
  - EKVG is Vágar (FAE), not Faro;
  - EZNV is not a valid ICAO code;
  - LRIQ is not a valid ICAO code (Florence FLR is LIRQ);
  - EYKI is not a known code;
  - EDDT (Berlin Tegel) is closed;
  - URRR (old Rostov) is closed.

## 3. Rescue and firefighting (RFFS)

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| Aircraft category: A320 = 6 (FAA Index B), A330 = 8 (FAA Index D) | 10.1.4.2 | 301 | OMA-10.1.4.2-01 | ✅ |
| Departure/destination: equal or better; one below where remission note (2) applies, never below Cat 4 | 10.1.4.2.1 | 302 | OMA-10.1.4.2.1-01 | ✅ (one below → CONDITIONAL) |
| Temporary downgrade (≤ 72 h) at departure/destination, and all take-off, destination and en-route alternates: two below, never below Cat 4 | 10.1.4.2.1 | 302–303 | OMA-10.1.4.2.1-01 | ✅ (table row split across pages, verified on image) |
| Below aircraft category: coordination with the airport operator + risk assessment | 10.1.4.2.1 | 302 | OMA-10.1.4.2.1-01 | ✅ stated as a condition |
| Aerodrome with several purposes: highest category applies | 10.1.4.2.1 note 1 | 303 | — | ⬜ |

## 4. Planning periods and forecast application

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| Destination assessed at ETA | 10.1.5.1.2, 10.1.5.4 | 315, 342 | OMA-10.1.5.4-01 | ✅ |
| Alternate: 1 h before earliest ETA to 1 h after latest ETA | 10.1.5.1.2, 10.1.5.4 | 315, 342 | OMA-10.1.5.4-01 | ✅ operator policy 2026-11-16: filled automatically as destination arrival (ETA, or STA when no ETA) −1 h to +1 h |
| Schedule vs estimates: STD/STA entered; ETD/ETA, when entered, take over | operator | — | — | ✅ |
| Take-off alternate: ETA ± 1 h | 10.1.5.1.1 | 314 | OMA-10.1.5.4-01 | ✅ |
| TAF/TREND application table: FM and BECMG; TEMPO/PROB transient vs persistent; PROB+TEMPO; gusts; remarks 1–4 (dual approval; note 1: +30 min fuel and two runways with precision approaches at the filed alternate) | 10.1.7.4 | 355–356 | OMA-10.1.7.4-01 | ✅ (table is a rotated image, read visually) |
| Below-minimum definition (RVR/vis or steady crosswind; USA/Canada also ceiling and gust); forecast VIS may be treated as RVR | 10.1.7 | 351 | OMA-10.1.7-01 | ✅ |

## 5. Minima

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| Jeppesen aerodrome operating minima apply (higher of Jeppesen / OM tables) | 10.1.5 | 313 | — | ➖ the minima in the airport DB must be Jeppesen values |
| Destination: ceiling ≥ MDH for NPA/circling; USA/Canada ceiling ≥ DH/MDH | 10.1.5.4 | 343 | OMA-10.1.5.4-02 | ✅ |
| Circling: MDH ≥ 1000 ft; ceiling = MDH + 500 ft; visibility 5000 m | 10.1.5.2.1 | 323 | OMA-10.1.5.2.1-01 | ✅ |
| CAAI destination-alternate table: CAT II/III → CAT I RVR; CAT I → NPA RVR + MDH; NPA → +1000 m / +200 ft; circling → circling | 10.1.5.4 | 343 | OMA-10.1.5.4-03 | ✅ |
| Procedures marked "alternate minima not authorised" excluded | 10.1.5.4 | 343–344 | OMA-10.1.5.4-03 | ✅ approach flag |
| USA alternate table (+400 ft/+1 SM; two facilities +200 ft/+½ SM; CAT II 300/1200; CAT III 200/550) | 10.1.5.4 | 344–346 | OMA-10.1.5.4-04 | ✅ |
| Canada alternate table | 10.1.5.4 | 346 | OMA-10.1.5.4-05 | ✅ (no-IFR-approach row not implemented) |
| Runway suitability: wind + gust within limits incl. contamination; NOTAMs | 10.1.5.4 note | 346 | wind/runway checks | ✅ |
| Take-off minima (400 m full facilities / 500 m reduced; < 400 m needs LVP) | 10.1.5.1.3 | 316–321 | OMA-10.1.5.1.3-01 | 🟡 ISRAIR table; USA/Canada tables flagged for manual check |
| NPA lowest minima / facility table | 10.1.5.2.3 | 325–328 | — | ⬜ |
| CAT I / II / III landing minima details | 10.1.5.2.4–.7 | 329–340 | — | ➖ use Jeppesen minima |
| VIS/RVR conversion table | 10.1.5.2.8 | 341 | — | ⬜ |
| Failed or downgraded ground equipment | 10.1.5.2.9 | 341 | — | ⬜ ILS/navaid outages are handled through NOTAMs only |

## 6. Commander experience

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| Inexperienced captain: less than 100 h as captain on type after the final line check | 6.1.4 (Rev 40) | 214–215 | OMA-6.1.4-01 | ➖ dispatcher selects the category |
| Destination minima: DA/MDA = max(+100 ft, 300 ft); vis = max(+750 m, 1500 m) | 10.1.5.2.10 | 342 | OMA-10.1.5.2.10-01 | ✅ |
| Alternate: planning minima but ≥ 300 ft / 1500 m | 10.1.5.2.10 | 342 | OMA-10.1.5.2.10-01 | ✅ (see question Q3) |
| No CAT II/III; max crosswind 25 kt; no VIS/RVR conversion | 10.1.5.2.10 | 342 | OMA-10.1.5.2.10-01 | ✅ |
| Canada: take-off visibility < 1200 ft needs PIC with ≥ 100 h, or a take-off alternate | 10.1.5.1.3 | 318 | — | ⬜ |

## 7. Alternates and take-off alternate

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| At least one destination alternate at or above alternate minima | 10.1.5.1.2, 10.1.5.4 | 315, 344 | OMA-10.1.5.4-06 | ✅ |
| No alternate required: ≤ 6 h AND two separate runways AND ETA ± 1 h ceiling/visibility margins; or an isolated destination with trip + 2 h fuel | 10.1.5.4 | 344 | OMA-10.1.5.4-06 | ✅ (isolated → CONDITIONAL, fuel not computed) |
| Destination considered closed (below planning minima, or no met information) → two alternates at AAM, OCC Duty Manager authorisation | 10.1.5.4.1 | 347–348 | OMA-10.1.5.4.1-01 | ✅ |
| Take-off alternate required when departure weather is below landing minima; within 60 min single-engine; alternate minima ETA ± 1 h | 10.1.5.1.1, 10.1.5.3 | 314, 342 | OMA-10.1.5.1.1-01 | ✅ |
| En-route alternates and the 60-minute rule; TEMPO/PROB/gusts disregarded for en-route alternates | 10.1.5.5 | 349 | — | ⬜ (no route model yet) |

## 8. EDTO (10.5, p.699–721)

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| EDTO applies beyond 60 min (OEI speed, still air) from an en-route alternate; aircraft certificated and operator approved | 10.5.1, 10.5.1.1 | 699 | OMA-10.5.1-01 | ✅ approval checked per registration (Ops Specs) |
| Maximum diversion time granted by CAAI (temporarily 120 min) | 10.5.1.4.1 | 702 | OMA-2.3.1-01 | ✅ planned time ≤ 120 min |
| Adequate airport: availability, authorisation, compatible navaid and authorised IAP, performance, ATS/MET, RFFS ≥ Cat 4 | 10.5.1.4.3 | 703 | OMA-10.5.1-01 | ✅ through the airport checks (availability, approach, RFF, authorisation) |
| EDTO en-route alternates selected for every EDTO segment | 10.5.1.7 | 706 | OMA-10.5.1-01 | ✅ at least one required |
| EDTO dispatch minima: CAT I/II/III DH + 200 ft, vis + 800 m; NPA/circling MDH + 400 ft, vis + 1500 m | 10.5.1.7.2 | 707 | OMA-10.5.1.7-01 | ✅ (table verified on page image) |
| Period of validity: 1 h before earliest ETA to 1 h after latest ETA | 10.5.1.7.3 | 708 | OMA-10.5.1.7-01 | ✅ (see Q9) |
| TAF application, EDTO row: transient and persistent TEMPO/PROB applicable; PROB+TEMPO deterioration may be disregarded | 10.1.7.4 | 355 | OMA-10.1.7.4-01 | ✅ |
| Crosswind within capability; NOTAMs/SNOWTAMs reviewed | 10.5.1.7.1 | 707 | wind / NOTAM checks | ✅ |
| Communication and navigation facilities | 10.5.1.7.4 | 708–709 | OMA-10.5.1-01 | ➖ dispatcher checklist |
| Critical fuel scenario (CP; 15 min hold at 1500 ft; APU; 5% wind; icing 3.5/0.5% OEI, 6/1% two-engine; 5% deterioration) | 10.5.1.7.5 | 709–710 | OMA-10.5.1.7.5-01 | ➖ checklist; fuel not computed |
| Diversion speed (A320 320 kt, A330 310 kt), reference weight, maximum diversion distance (A320 833 NM, A330 820 NM at 120 min) | 10.5.2.3 | 714–715 | OMA-10.5.2-01 | ✅ shown (area of operation) |
| EDTO maintenance release, service check, MEL provisos, degrading to non-EDTO | 10.5.1.5–.6, 10.5.2.5 | 704–706, 721 | — | ➖ dispatcher checklist |
| ETP / CP / EEP / EXP, route geometry | 10.5.1.2 | 701–702 | — | ⬜ taken from the CFP; not computed |

## 8a. Fuel policy (10.1.8, p.357–362)

The app does not compute fuel. It verifies the OFP fuel figures you enter against the OM-A.

| Requirement | OM-A ref | p. | Rule | Status |
|---|---|---|---|---|
| Required = taxi + trip + contingency + alternate + final reserve + additional + extra; block ≥ that minimum (extra is discretionary) | 10.1.8.2 | 357 | OMA-10.1.8.2-01 | ✅ |
| Contingency: 5% of trip, at least 5 min holding at 1500 ft | 10.1.8.2 | 358 | OMA-10.1.8.2-01 | ✅ (5 min verified when holding fuel flow is entered) |
| Alternate fuel when an alternate is filed; two alternates → the greater amount | 10.1.8.2 | 358 | OMA-10.1.8.2-01 | ✅ (presence; greater-amount → CONDITIONAL confirmation) |
| No alternate: 15 min holding at 1500 ft included in reserve | 10.1.8.2 | 358–359 | OMA-10.1.8.2-01 | ✅ (with holding fuel flow) |
| Final reserve: 30 min holding at 1500 ft | 10.1.8.2 | 359 | OMA-10.1.8.2-01 | ✅ (with holding fuel flow) |
| Additional fuel (critical engine-out / depressurisation scenario) | 10.1.8.2 | 359 | OMA-10.1.8.2-01 | ➖ from the OFP; EDTO critical fuel → CONDITIONAL confirmation |
| Economical fuel tankering restrictions | 10.1.8.2 | 359–360 | OMA-10.1.8.2-02 | ✅ listed when tankering is ticked (CONDITIONAL) |
| Isolated destination: 2 h reserve at normal cruise; weather ETA ± 2 h at landing minima | 10.1.8.3–.4 | 361–362 | OMA-10.1.8.3-01 | ✅ (cruise fuel flow input; ±2 h window applied) |
| PDP re-dispatch procedure | 10.1.8.3 | 360–361 | OMA-10.1.8.3-01 | ➖ in-flight decision; not assessed |

## 9. Not yet implemented, in suggested priority order

1. **EDTO route geometry** (ETP / CP / area of operation): taken from the CFP; not computed.
3. **Failed ground equipment** (10.1.5.2.9) and **LVP / approach ban** (10.4, p.688–698).
4. **En-route alternates** (10.1.5.5).
5. **USA/Canada take-off minima tables** (10.1.5.1.3).
6. **Conflict zone operations** (3.7.1, p.163).

## 10. Open questions for the operator

| # | Question | Current app behaviour |
|---|---|---|
| Q1 | **Closed 2026-11-16:** the only departure weather limitation is take-off RVR 175 m (A330: 400 m, no LVTO approval). No TAF-table application and no return-landing minima at departure; RVR < 400 m → CONDITIONAL (LVP in force). The take-off alternate is the dispatcher's decision; an entered take-off alternate is still assessed. A330 400 m and no advisory confirmed. | Applied |
| Q2 | **Closed 2026-11-16:** no departure window; the departure is assessed at ETD. | Applied (DEMO-WX-003 superseded) |
| Q3 | **Closed 2026-11-16:** 300 ft is the cloud ceiling (lowest BKN/OVC layer; VV also treated as ceiling). | Applied (already the engine behaviour) |
| Q4 | **Closed 2026-11-16:** a ceiling is required only when planning on a non-precision approach (NPA rows, the CAT I row, which uses NPA minima, and circling). The CAT II & III row (CAT I RVR) needs RVR only, with no ceiling. | Applied (already the engine behaviour) |
| Q5 | **Closed 2026-11-16:** an ILS runway always has G/S-out (LOC) minima, which are the non-precision minima for the CAT I row. Entered in the minima editor's ILS row and stored as a LOC/NPA approach. | Applied |
| Q6 | **Closed 2026-11-16:** METAR and TAF are used per their own expiry (rule OPR-WX-001). TAF: within its validity period. METAR: 2 h with TREND; 60 min without TREND (confirmed). | Applied |
| Q7 | **Closed 2026-11-16:** note 1 is checked only where the 10.1.7.4 table says "on the condition of note 1" (persistent TEMPO/PROB at the destination). (b) is verified automatically at every destination alternate entered: ≥ 2 separate physical runways, NOTAM-available, each with an operational precision approach. If not met, the deterioration applies (INVALID; destination considered closed). (a) 30 min fuel remains a dispatcher confirmation. | Applied |
| Q8 | Base **tailwind limit**. **A320 closed 2026-11-16:** from the A320 FCOM (09 JUN 26) LIM-AG-OPS, per registration/MSN (rule FCOM-A320-LIM-01). T/O: 10 kt for 4X-ABW and ABS, 15 kt for the others. LDG: 15 kt for 4X-ABX, ABY and ABT, 10 kt for the others. **A330 closed 2026-11-16:** from the A330 FCOM (19 AUG 26), rule FCOM-A330-LIM-01: tailwind 10 kt for take-off and landing (4X-BAK, BAL); engine take-off crosswind envelope 32 kt → 21 kt at 10 kt tailwind (LIM-ENG, AFM limitation); CAT II/III 35/10/20 kt. | Applied |
| Q9 | **Closed 2026-11-16 (method 1, per OM-A 10.5.1.7.3):** the earliest and latest ETA at each EDTO alternate are entered manually from the CFP (HHMM UTC); period of validity = earliest ETA − 1 h to latest ETA + 1 h. The EEP/EXP times are also entered manually; they define the EDTO segment, which is checked against ETD–ETA. | Applied |
| Q10 | **Closed 2026-11-16:** A320 EDTO maximum diversion 120 min. | Applied |
| Q11 | **Closed 2026-11-16:** the A330 is CAT I only for now. | Applied (no CAT II/III credit for the A330) |
| Q12 | **Closed 2026-11-16:** the OM-A circling policy governs (MDH ≥ 1000 ft; ceiling MDH + 500 ft; visibility 5000 m). | Applied |
| Q13 | ~~Meaning of red text / shading~~ **Closed 2026-11-16:** no meaning. | Markings ignored |
| Q14 | **Closed 2026-11-16:** the type lists authorise destination and alternate use. | Applied (rule OMA-2.3.7-01, parameter `list_authorized_uses`) |
| Q15 | A320 list corrections. **Partly closed 2026-11-16:** PEK/ZBA → ZBAA, PVG/ZSP → ZSPD, SZX/ZGS → ZGSZ. **Closed 2026-12-25 (operator), rule OPR-APL-001:** HYD/VOHS → VOHS/HYD; OJAI AMM; HHMS ASM; EPWA WAW; FAO = LPFR (EKVG → FAE); LED = ULLI; ROV = URRP; EGPD ABZ; LRIQ → LIRQ (FLR); duplicates EGBB, UWKD, LDPL, ENTC removed (first row kept); EDDT kept with the note 'closed in 2020'. Applied to the stored list when the new pack is imported. EYKI = Kaisiadorys (Lithuania), civil airport with no IATA code (operator 2026-12-25, `no_iata`). URRR row removed; EZNV/LED corrected to ENZV/SVG (Stavanger) - a misspelled copy of the ENZV row, so removed as a duplicate (operator 2026-12-25). Q15 fully closed. | Closed |
| Q16 | **Closed 2026-11-16:** in `A330 1.pdf` both columns are authorised for destination and alternate; the pairing has no meaning. | Applied |
| Q17 | A330 entries. **Partly closed 2026-11-16:** BKK → VTBS, LFPG → CDG, and VOHS / ZSPD / ZGSZ swaps corrected (operator; source values kept in the entry notes). **Closed 2026-11-16:** UCFM IATA is BSZ (A320 list corrected from FRU). | Applied - A330 list has no open entries |
| Q18 | EDTO alternate decision (implemented 2026-11-16 as the app's reading of OM-A 10.5.1.7.1/.2, to be confirmed): (a) decisive = TAF ceiling/visibility vs EDTO dispatch minima over the WX window; (b) an old/missing METAR is informational only (the OM-A names TAF, SPECI, SIGMET); (c) operating hours, RFF, NOTAMs and authorised-list status are listed 'also check' when no data was entered, they do NOT block; anything that is NOT met blocks; (d) commander, take-off minima and state-regulatory checks are not run for EDTO alternates. | Please confirm |
| Q19 | OM-A 10.1.5.2.8 VIS/RVR conversion for planning. **Decided 2026-11-16 (operator):** apply the table to forecast (TAF) visibility. App: DAY factor always (conservative), unknown lighting = 'no lighting' 1.0, no conversion for CAT II/III, reported RVR takes precedence. | Applied (OMA-10.1.5.2.8-01 DRAFT) |
| Q20 | OM-A row for APV approaches (LPV, LNAV/VNAV, RNP APCH with vertical guidance): CAT I or NPA? The app suggests NPA for RNAV/RNP types; the dispatcher selects the row per approach. **Decided 2026-11-29 (operator): LPV = CAT I row** (CYYR RNAV RWY 33, 200 ft / 1/2 SM, re-entered as LPV CAT I). LNAV/VNAV: still the dispatcher's choice. **Changed 2026-12-04 (operator): in ISRAIR LPV and LNAV/VNAV are both NPA** (NPA row; a published DA(H) is used as MDA(H)). | Decided (NPA) |
| Q21 | Canada default units. **Closed 2026-11-17 (operator):** Canadian charts print RVR in feet, like the USA: Canadian and US airports default to visibility SM and RVR feet (typed without a unit). An RVR in feet below 100 is hundreds of feet ('RVR 26' = 2600 ft). A plain number above 10 is refused at SM airports (type the unit). Chart minima 'RVR 18 or 1/2' store both values; 'DA(H) 213'(200')' uses the height. | Applied (`core/units.py`) |
| Q22 | Canada table and EDTO / en-route airports. **Decided 2026-11-17 (operator):** the Canada table (10.1.5.4, p.346) applies whenever a Canadian airport is used. Canadian **EDTO** airport (120 min; operator 2026-11-17: no 180-min EDTO for now): EDTO dispatch minima 10.5.1.7.2 first, then the Canada table **on top** (stacked: the EDTO result is the base HAT/visibility). Canadian **60-min** airport (not EDTO): Canada table only. **US EDTO airport (operator 2026-11-17):** EDTO minima first, then the USA table (p.345) on top (stacked); the USA CAT II / CAT III rows are fixed values, so the higher of the EDTO result and the fixed value is used (app reading of 'on top'). US 60-min airport: USA table only. | Applied (`engine/minima.py`) |
| Q23 | CAT I notes 5-8 'add UP TO x m' (p.332). **Decided 2026-11-16 (operator):** add the full amount. | Superseded 2026-12-16: OM-A 10.1.5.2.4 removed (Q52) |
| Q24 | OM-A lowest minima (10.1.5.2.3 / 10.1.5.2.4) vs Jeppesen published minima. **Decided 2026-11-16:** higher of the two, per element. | Applied |
| Q25 | Order. **Decided 2026-11-16:** published -> OM-A floors -> equipment penalties (= landing minimum) -> planning increments (alternate tables / EDTO). | Applied |
| Q26 | Note 4 (+135 m RVR / +200 m VIS per 50 ft DH) when a penalty adds 50 ft HAT. **Decided 2026-11-16:** not added, flagged for review (CONDITIONAL). | Applied |
| Q27 | App defaults where the OM-A is silent (conservative, please confirm): approach lighting class not entered -> Basic facilities; several outages on one approach -> penalties added together + review; outage possibly in force / NOTAM without runway -> penalty applied + review; equipment without a listed penalty (e.g. RNP with ALS U/S, NDB with HIRL U/S) -> no penalty + review; note 4 counted in complete 50 ft steps; CAT I table is Cat C only (Cat D -> UNKNOWN); CAT I with nil approach lights -> UNKNOWN. | Please confirm |
| Q28 | Not automated (listed for configuration): CAT II/III equipment requirements (10.1.5.2.6 / 10.1.5.2.7); non-EDTO en-route alternates 10.1.5.5 (TEMPO/PROB/gusts may be disregarded); approach ban 10.4.7 (in-flight). | Open |
| Q29 | US territories (Puerto Rico, Guam, US Virgin Islands, American Samoa, N. Mariana Is.): do the OM-A 'USA only' provisions (USA alternate table, CAT I USA) apply? The reference list gives them their own ISO codes; the app does not assign a country automatically there - the dispatcher enters it. | DEFERRED (operator 2026-12-26): ignore for now - the company does not fly there. Country stays entered by the dispatcher. |
| Q30 | Approach light facility class not entered. **Decided 2026-11-18 (operator):** all airport lights are present and serviceable unless a NOTAM reports an outage for a runway -> full facilities assumed (replaces the 'Basic' default of Q27). A NOTAM outage adds the OM-A penalty to that runway; planning then uses another runway if the weather / wind allow and it is not closed. | Applied (OPR-LGT-001) |
| Q30 | 60-min en-route airports outside the USA and Canada (not EDTO). **Closed 2026-11-17 (operator):** planned on the **published minima** (landing minima: chart -> OM-A lowest-minima floors -> NOTAM equipment penalties; Israir circling policy), no alternate-table additions. Destination alternates keep the CAAI table (10.1.5.4, p.343, IAR 386A). | Applied (`engine/minima.py`) |
| Q31 | Circling with the EDTO / USA / Canada tables. **Decided 2026-11-17 (operator):** the Israir circling +500 ft (10.1.5.2.1, p.323) applies to every circling approach. Base = MDH (higher of chart and 1000 ft) + 500 ft, visibility at least 5000 m; table additions go on top (EDTO +400 ft / +1500 m; USA +400 ft / +1 SM; Canada greater of standard and base + 300 ft / + 1 SM). Example MDH 700: EDTO 1900 ft / 6500 m. Before: EDTO used 1000+400 = 1400 ft, USA / Canada used the chart MDH without the policy. | Applied (`engine/minima.py`) |
| Q32 | CAT I note 4 (p.332): '+135 m RVR / +200 m visibility for each 50 ft increase in DH' - how does a partial 50 ft step count? Example DH 335 ft = 135 ft above 200 ft = 2.7 steps: complete steps only (app, 2 steps: VIS 800+400 = 1200 m, RVR 550+270 = 820 m), round up (3 steps: 1400 m / 955 m) or proportional (1340 m / 915 m). **Operator 2026-11-18: not sure yet - left open; note 4 stays applied in complete steps meanwhile** (rule parameter `note4_apply`). | Closed 2026-12-25: round up (see Q40) |
| Q33 | (Audit 2026-11-20) Approach lighting not entered: the VIS/RVR conversion (10.1.5.2.8, p.341) uses the 'no lighting' factor 1.0 (rule note of 2026-11-16), while OPR-LGT-001 (Q30, 2026-11-18) assumes FULL lights for the company-minimum floors. Should the conversion also assume HI lighting (factor 1.5), or stay at 1.0 (conservative)? The app keeps 1.0 until decided. **Decided 2026-11-21 (operator): full lights by default - lighting not entered -> HI row (x 1.5), unless a NOTAM reports the approach or runway lights out for that runway (-> other lighting, x 1.0) or the class is entered on the chart.** | Applied (OPR-LGT-001, minima.conversion_factor) |
| Q34 | (Audit) EDTO period of validity: p.707 says it starts at the earliest ETA, p.708 says one hour before the earliest ETA. The app uses p.708 (earliest ETA - 1 h to latest ETA + 1 h, Q9) - the wider, conservative window. Please confirm. | ANSWERED (operator 2026-12-26): use 'Period of Validity' (PDF p.708, OM-A 10-420): 1 h before the earliest ETA to 1 h after the latest ETA - what the app already does. No change. |
| Q35 | (Audit) Gusts at destination: the crosswind check disregards gusts at destination ('may be disregarded'), but OM-A 10.3.18.1.8 counts gusts for crosswind and 10.1.7.4 remark 3 requires dual approval for any 'may be disregarded'. Should gusts be included, or the item be a CONDITIONAL 'to check'? | ANSWERED (operator 2026-12-26): the dispatcher must see the destination gust, but as it 'may be disregarded' it must not make the flight NO-GO. Implemented: wind check shows 'with gusts XW/TW' per runway; gusts above the limits at destination = CHECK item 'may be disregarded at destination (10.1.7.4, dual approval)'. US/Canada sheet (gusts always apply) unchanged. |
| Q36 | (Audit) Runways from the pasted briefing have no true heading: the runway number x 10 (magnetic) is used with TAF winds (true). With large variation (e.g. Canada/Greenland ~15-20 deg) the crosswind can be wrong by several knots. Should such airports be CONDITIONAL, or should true headings be entered? | DEFERRED (operator 2026-12-26): ignore for now (runway number x 10 stays, with the 'approximate' note). |
| Q37 | (Audit) Dispatch Flow: 'Inexperienced captain' is a tick box - unticked means EXPERIENCED, so a forgotten tick gives the lower minima. Make it an explicit required choice (Experienced / Inexperienced)? **Decided 2026-11-21 (operator): yes - the captain is a required choice (Experienced / Inexperienced); no calculation without it. Older saved flights with the box unticked must be chosen again.** | Applied (Dispatch Flow 'Captain') |
| Q38 | (Audit) 60-min en-route alternates are assessed per airport but do not change the flight status (they are shown on their own row). Is that intended (informational), or must an unsuitable en-route alternate block the flight? | ANSWERED (operator 2026-12-26): warn that the 60-min en-route airport does not fit. Implemented: the airport keeps its own NOT SUITABLE / NO DATA result; on the flight it is a WARNING card (with 'Find replacement') and the flight verdict is at most CHECK because of it - never NO-GO. |
| Q39 | (Audit) PROB30 / PROB40 without TEMPO are handled with the TEMPO policy of 10.1.7.4. Please confirm. | ANSWERED (operator 2026-12-26): PROB30/40 alone belongs to the 'All TEMPO variations / PROB30/40' column of the 10.1.7.4 table (PROB + TEMPO has its own column) - what the app already does. No change. |
| Q40 | (Audit) Q32 is still open and the app counts note 4 in COMPLETE 50 ft steps - the least conservative of the three readings. Until decided, should the app round UP (conservative)? | **Closed 2026-12-25 (operator): round UP** (partial step = full step). Not applied today: 10.1.5.2.4 (and note 4) was removed on 2026-12-16 as irrelevant; if it ever returns, note 4 rounds up. |
| Q41 | VIS/RVR conversion (10.1.5.2.8, Q19 / Q33) on planning values. When the approach minimum is an RVR, the app keeps the EDTO result ("authorised visibility + 800 m", p.707) and the CAAI alternate result as an RVR and accepts a forecast visibility x 1.5 (HI lights, day). Example: ILS RVR 550 m at an EDTO airport -> 1350 m required, met by a TAF visibility of 900 m. Should the EDTO / alternate planning value be compared with the forecast visibility directly (no conversion), as the USA / Canada tables already are? | Open (audit 2026-11-22) |
| Q42 | Precipitation and the crosswind limit. The wind check uses the RWYCC 5 (wet) limit when rain / snow is forecast and marks it "verify the reported RWYCC" (lower limits for RWYCC 4 and below, p.613-615); the Dispatch Flow does not show this item. Show it as an item to check (always, or only for snow / freezing precipitation)? | Open (audit 2026-11-22) |
| Q43 | Inexperienced captain at EDTO and destination alternates (OM-A 10.1.5.2.10, p.342 gives only a floor of 300 ft / 1500 m for alternates). **Decided 2026-11-23 (operator, stricter than the OM-A text):** the destination increment + 100 ft / + 750 m is added ON TOP of the planning minimum (after the EDTO margin and any USA / Canada table), at least 300 ft / 1500 m, compared as visibility. Example CYYT (EDTO + Canada, two precision): 600 ft / 2410 m -> 700 ft / 3160 m. Take-off alternates: floor only. 60-min en-route airports outside USA / Canada: landing minima (Q30) with the inexperienced landing formula. | **Replaced 2026-11-24 by Q44** (captain's minimum first, then the increment) |
| Q44 | Company procedure 'מרכז השליטה - בדיקת מינימות לפי אזורי הפעלה (שיטת חישוב מצטברת)', received 2026-11-24. **Applied 2026-11-24 (operator):** (1) EDTO alternates in every region: operating minimum + EDTO increment only - never together with the USA / Canada alternate table (replaces the stacking of 2026-11-17); (2) inexperienced captain at destination and EDTO alternates: captain's minimum FIRST (OM-A 10.1.5.2.10: not below 300 ft / 1500 m), then the alternate table / EDTO increment (example 6: 300 / 1500 + 200 / 800 = 500 ft / 2300 m; replaces Q43); (3) Canada, two precision approaches to separate runways: the HIGHER of the two approaches + 200 ft / + 1/2 SM, not below 400-1 (example 4); (4) 60-min en-route airports in every region: published minima, no table addition; (5) duty manager involvement (OPR-MGR-001): forecast ceiling up to 200 ft or visibility up to 1/4 SM above the final minimum, or FZFG / FZRA - an item to check, not an addition. Not implemented (operator): runway condition code, TEMPO / PROB manager items, MEL / CDL, en-route 'precision approach' note. Destination alternate NPA: OM-A table as written (+200 ft / +1000 m). | Applied (`engine/minima.py`, `checks.manager_items`) |
| Q45 | Suggest replacement EDTO airports (operator 2026-11-29, option B: TAFs downloaded online). **Applied as DRAFT (OPR-WXN-001):** candidates = airports on the aircraft family's authorised list within the 120 min distance (OM-A 10.5.2.3.4) of the route (flight plan on the EDTO Map, else the great circle); each assessed by the same engine as a step 3 EDTO airport, WX over the whole flight STD-STA (the real window is unknown before choosing - stricter); TAF from aviationweather.gov unless one is pasted; NOTAMs not downloaded, so at best CONDITIONAL until pasted. Open: (a) is an aviationweather.gov TAF an acceptable source for dispatch, or only for the suggestion? (b) should the suggestion use the EDTO window from the ETP instead of the whole flight? **Extended 2026-11-29 (operator):** destination alternates too - authorised airports within a SEARCH radius of the destination (`dest_alt_search_nm` 400 NM, max 15; not a regulatory limit, fuel / alternate time remain the dispatcher's check), WX for arrival +/- 1 h as in step 2. After Calculate, an EDTO airport or destination alternate that is INVALID opens the suggestions by itself (once per set of failed airports). Shown (operator 2026-11-29: 'only the relevant ones'): usable airports only (VALID / CONDITIONAL) and, for EDTO, only those whose 120 min circle covers the GAP the failed airport leaves (its section of the route minus what the other step 3 airports cover), checked in the failed airport's WX window (answers (b) for replacements); airports with a TAF whose only problem is that no approach is entered are shown too (to be entered and checked); the whole gap first, at most 5 per role (`show_max`); 'Show all checked airports' lists the rest. (c) open: is 400 NM the right search radius? **Answers 2026-11-29 (operator):** (a) YES - a downloaded TAF is acceptable for the dispatch (source line kept in the TAF box); (b) replacements use the failed airport's window; (c) destination alternates = authorised airports within the 120 min distance of the route, nearest to the destination first (replaces the 400 NM radius). **EDTO gap = EDTO part of the route only** (operator: 'airports inside America are not relevant'): route beyond 60 min (FCOM 60 min distance) of every authorised airport, departure and destination. **2026-11-30 (operator):** 'Generate TAFs' button - the latest TAF of every flight airport downloaded into the TAF box (source line kept; newest TAF per airport used). | Applied (DRAFT) |
| Q46 | RFF in Dispatch Flow (operator 2026-11-29): A330 - available RFFS category below 8 (published or NOTAM) is red (NOT SUITABLE) for every role, stricter than OM-A 10.1.4.2.1 remissions; A320: no flow RFF check; unknown RFF adds nothing. Rule OPR-RFF-001. | Applied (DRAFT) |
| Q47 | NAT tracks (operator 2026-11-30): download the current OTS messages from the FAA NMS (nms.aim.faa.gov/nat) and tell whether tracks in the flight's direction are valid when it crosses 30W (validity times refer to 30W). Time at 30W from the flight plan EET/ (30W point, else the oceanic FIR entry - approximate, warned within 60 min of a limit); without it 'possible' only. Shows the track used in the flight plan (NATx or matching coordinates) and whether the cruise level is a track level. Information only - never changes a status. Rule OPR-NAT-001. Open: should a 30W time be computed from the route and speed when the flight plan has no 30W EET? | Applied (DRAFT) |
| Q48 | Jeppesen Trip Kit import (operator 2026-12-03): the trip kit holds (a) the minima printed on each approach chart (labelled 'Std/State', 'State', 'Standard' or 'TERPS') and (b) for some airports separate 'EASA AIR OPS' aeroplane minima pages (10-9S, e.g. CYQX, BKPR), which can differ from (a). The import reads (a) only and records the label as the minima basis. Which minima does Israir use - the chart (State) minima, or the EASA AIR OPS minima where Jeppesen publishes them? Also: CAT II/III and SA CAT I charts (RA/DH, no A-D table) are not imported - enter them manually where the operator is approved (Ops Specs). | **Answered 2026-12-04:** the minima printed on the approach chart (as imported). |
| Q49 | Trip kit download in the app (operator 2026-12-04): 'Download with trip kit link' downloads the terminal charts of the authorised airports (OPR-TKD-001); a link Jeppesen refuses is reported as expired. Existing manual entries were corrected to the charts 2026-12-04 (RVR entered as VIS, missing US/Canada RVR, CYYT LOC 16 1/2 -> 1 1/2 SM, CYYR LOC 08 MDH 250 -> 420, KJFK ILS 21-2 runway 04L -> 04R and LOC 04R 1 1/2 -> 1 SM, HTZA ILS Z 18 1400 -> 700 m, BIKF LOC 10 759 -> 750 m); value changes are marked 'needs verification'. | Decided |
| Q50 | EDTO 180 min (operator statement 2026-12-06): the airline is approved for EDTO 180 min for 4X-ABI (A320), 4X-BAK and 4X-BAL (A330); the OM-A is not updated yet (Ops Specs 2.3.1 and 10.5.1.4.1 / 10.5.2: 120 min; 10.5.2 note: 'A330s are able of max diversion time of 180 minutes. However, as of now, Israir is only certified ... 120 minutes'). **Applied (rule OPR-EDTO180-001, DRAFT):** for these registrations step 3 offers EDTO 120 min, EDTO 180 min and 60 min (120 not removed - operator); other aircraft 120 and 60 min. EDTO alternate minima / validity are the same for both. The 180 min circle uses OM-A 10.5.2 Table 3 where given (A320: 1,246 NM). **Open:** A330 180 min maximum diversion distance is not in the OM-A - until entered in OPR-EDTO180-001 it is unknown (no 180 min circle / suggestion radius). For reference only, FCOM A330 PRO-SPO-40A (310 kt schedule) gives 1,234 NM at 210 t and 1,220 NM at 220 t (OM-A reference weight 217 t). Update the rule when the new OM-A revision / Ops Specs arrive. | Applied (DRAFT); A330 180 min distance open |
| Q51 | USA / Canada differences sheet (A330 'Main differences: Europe - USA - Canada', Rev 8 p.3, 26 Sep 2026). The sheet states the OM-A controls where they differ; **operator decision 2026-12-16:** every USA / Canada airport (all roles) is ALWAYS calculated per the sheet, and the OM-A 10.1.5.2.4 CAT I table (facility classes, note 4, equipment penalties) is not relevant there. Rule OPR-USCAN-001 (DRAFT). Interpretations applied, to confirm: (a) USA CAT II '1000 ft / 1200 ft' - 1200 ft used (1000 ft not credited automatically); (b) USA alternate 'CAT III - add 200 ft & 1/2 SM', 'CAT II - add 300 ft & 3/4 SM' ADDED to the approach minimum - CONFIRMED by the operator 2026-12-16 (not the fixed 200-1/2 / 300-3/4 of the OM-A 10.1.5.4 USA table); (g) EDTO alternates in the USA / Canada: the sheet increments ON TOP of the EDTO increment (operator 2026-12-16: 'on top of all the other penalties, not instead') - replaces 'EDTO increment only' (procedure 2026-11-24) there; blank country at an EDTO alternate = UNKNOWN; without the sheet rule (older pack) EDTO increment only; (h) EDTO planning: the forecast weather (wind) does not remove a runway / approach - a runway unusable only because of the forecast wind still counts as a precision approach / NAVAID (operator 2026-12-16: 'you shouldn't take into account that there's only 1 precision approach only because 1 runway is unusable due to weather'); the wind check reports the wind separately. Operator 2026-12-16 (answer): the same at ALL alternates (destination, take-off, EDTO, 60-min en-route) in every country - the OM-A 10.1.5.4 'suitable runways' is not read as wind-suitable; only the destination / departure minima use the wind-suitable runways; if NO approach runway is suitable for the wind, the airport still fails (never a silent pass); (c) Canada two precision 'add to the LOWER minima' replaces the higher-of-the-two procedure (example 4, 2026-11-24) for Canada; (d) inexperienced captain at alternates: floor 1 SM (sheet) instead of 1500 m; (e) Vref not entered: aircraft category kept, item to check; (f) Canada 'LVO take-off for captains with 100 hours or more' = not for an inexperienced captain (OM-A 6.1.4: less than 100 h). Not applied: the Europe column (unchanged OM-A calculation); MID / stop-end RVR values (forecasts give one RVR - shown as notes). | Applied (DRAFT); (a)-(f) to confirm |
| Q52 | OM-A 10.1.5.2.4 (CAT I lowest values by approach-light class, note 4, equipment penalties notes 5-8). **Operator decision 2026-12-16:** irrelevant for the operator ('only for multi-engine aircraft') - removed completely, every country. CAT I = the chart minima (USA / Canada: not below the sheet's 1/2 SM / RVR 1800 ft, OPR-USCAN-001). A NOTAM equipment outage on a CAT I approach adds no penalty: it is a review item (CONDITIONAL) - use the chart minima for the inoperative equipment. Rule OMA-10.1.5.2.4-01 deleted from the rules file and from REQUIRED_OMA_RULES (existing databases keep the record, unused). Non-precision 10.1.5.2.3 unchanged. | Applied |
| Q53 | A330 maximum diversion distance for EDTO 180 min (not in OM-A 10.5.2 Table 3; needed for the 180 min map circles and suggestions). **Operator decision 2026-12-19:** use the A320 180 min value, 1246 NM (rule OPR-EDTO180-001). | Applied |
| Q54 | Fuel tankering - destination OAT (OM-A 10.1.8.2, p.360: the OAT bullets are under 'When ice accretion during flight is expected'). **Operator decision 2026-12-20:** apply the OAT limits on EVERY flight and warn of visible moisture (rain, snow, mist...) at the destination around landing; the TAF cannot give the OAT at landing -> MET Norway Locationforecast (OPR-TMP-001) or the dispatcher's value. Reading of the limits (to confirm): 'higher than 10 C' -> exactly 10 C = not recommended; 'below 5 C' -> exactly 5 C = not recommended (not 'not permitted'). Moisture codes listed in the rule (RA SN DZ SG PL GR GS IC UP BR FG) - operator to confirm the list (e.g. HZ / FU not included). Advice only: does not change the dispatch status. **Operator confirmed 2026-12-20:** exactly 10 C and exactly 5 C = not recommended; moisture list as above (HZ / FU not included). | Applied - confirmed |
| Q55 | OM-A 10.3.18.3.4.4 (2026-12-22). (a) Remark 6 'F/O shall not act as PF whenever windshear or gust value greater than 10 knots is expected': read conservatively as any reported/forecast gust above 10 kt (METAR or TAF in the window, TEMPO/PROB included) or any WS group - operator to confirm, or whether it means the gust spread (gust minus mean wind) above 10 kt. (b) The A330 table has no RWYCC 0 (less than poor) row: a reported RWYCC 0 for the A330 is UNKNOWN (no value invented) - operator to confirm 'not authorised' as for the A320. **Operator 2026-12-22:** (a) any gust above 10 kt (not the gust spread) - as implemented; (b) A330 RWYCC 0 = not authorised (captain and F/O). | Applied - confirmed |
| Q56 | Destination alternate table 10.1.5.4 ('step down', OMA-10.1.5.4-03), CAT I row 'non-precision RVR, ceiling at or above MDH': which approaches count as non-precision? **Operator 2026-12-24: LNAV/VNAV counts as non-precision** (as applied: the lowest non-precision minima of the same runway - LOC / G/S out, LNAV/VNAV, LNAV, VOR... - after the OM-A floors). | Answered - applied |
| Q57 | Destination ceiling vs DH / MDH (OMA-10.1.5.4-02). **Operator 2026-12-24: a BKN / OVC layer below the DH / MDH changes the result only for a non-precision approach** (as applied: NPA ceiling >= MDH, circling per policy; precision approach outside USA / Canada = RVR / visibility only, the DH is shown on the ceiling tile for reference). USA / Canada: **operator 2026-12-24 'keep what OM-A says'** - ceiling >= DH also for a precision approach (OM-A 10.1.5.4 USA / Canada provision), it changes the result there. | Answered - applied |
| Q58 | NOTAMs about equipment that the OM-A landing-minima penalty table does not list (RLLS lead-in lights, inner marker). **Operator 2026-12-25: check against the OM-A table - no penalty for that equipment = no effect on the minima** (information, no review item; ALS / HIRL / REIL / RCL / TDZL / OM / MM keep their penalties). Same day (OPR-NOTAM-002): FAA IAP NOTAMs reviewed only for the approach the minima use; obstacle / crane NOTAMs information unless a runway / distance / approach / procedure effect is stated; COPTER procedures not relevant; SID / ODP only at the departure airport. | Answered - applied |
