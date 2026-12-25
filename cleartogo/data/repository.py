"""Repository: converts between ORM rows and domain objects."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from ..config import oma_library_dir
from ..core.enums import RuleSourceType, Severity, Status, VerificationStatus
from ..core.models import (
    AircraftType,
    AirportDataInput,
    AirportInfo,
    Approach,
    ApproachChart,
    ChartMinima,
    Flight,
    FlightAssessment,
    Runway,
    to_json,
)
from ..rules.library import default_rules
from ..rules.rule import Rule, RuleSet, parameter_problems
from .database import Database
from .orm import (
    AircraftTypeRow,
    AirportApprovalRow,
    AirportRow,
    ApprovalListRow,
    ApproachChartRow,
    ApproachRow,
    FlowFlightRow,
    AssessmentRow,
    ChartMinimaRow,
    FlightRow,
    OmaDocumentRow,
    OmaPageRow,
    OmaSectionRow,
    OperationalDataRow,
    RuleHistoryRow,
    RuleRow,
    RunwayRow,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: Optional[datetime]) -> Optional[datetime]:
    """SQLite drops tzinfo; all stored datetimes are UTC."""
    if d is not None and d.tzinfo is None:
        return d.replace(tzinfo=timezone.utc)
    return d


# --------------------------------------------------------------------------- conversions


def airport_to_domain(row: AirportRow) -> AirportInfo:
    return AirportInfo(
        icao=row.icao, name=row.name, iata=row.iata, country=row.country, jurisdiction=row.jurisdiction,
        elevation_ft=row.elevation_ft, latitude=row.latitude, longitude=row.longitude,
        operating_hours=row.operating_hours, rff_category=row.rff_category, is_demo=row.is_demo,
        data_source=row.data_source, notes=row.notes,
        oma_category=row.oma_category or "", authorized_uses=list(row.authorized_uses or []),
        isolated=bool(row.isolated), us_special_pic=bool(row.us_special_pic),
        runways=[Runway(r.designator, r.true_heading_deg, r.length_m, r.width_m, r.tora_m, r.toda_m,
                        r.asda_m, r.lda_m, r.surface, r.lighting, r.data_source or "") for r in row.runways],
        approaches=[Approach(a.runway, a.approach_type, a.name, a.minimum_height_ft, a.minimum_visibility_m,
                             list(a.required_navaids or []), a.is_precision, a.category or "",
                             True if a.alternate_minima_authorized is None else a.alternate_minima_authorized)
                    for a in row.approaches],
        ops_region=row.ops_region or "", vis_unit_default=row.vis_unit_default or "",
        rvr_unit_default=row.rvr_unit_default or "",
        charts=[chart_to_domain(c, row.icao) for c in row.charts],
    )


def _fill_country(info: AirportInfo) -> None:
    """Country not entered in the record -> take it from the bundled airport reference list (OurAirports, ISO
    code). Used only to select the OM-A 'USA only' / 'Canada only' provisions; a country typed by the dispatcher
    always takes precedence. US territories are not assigned automatically (the dispatcher confirms)."""
    if info.country.strip():
        return
    from .geodata import US_TERRITORIES, airport_reference
    ref = airport_reference(info.icao)
    if not ref or not ref[0]:
        return
    iso = ref[0]
    if iso in US_TERRITORIES:
        info.country_source = (f"reference list: {US_TERRITORIES[iso]} ({iso}), US territory - enter the country to "
                               "confirm which OM-A table applies")
        return
    info.country = iso
    info.country_source = "reference list (OurAirports, ISO code)"


def chart_to_domain(c: ApproachChartRow, icao: str) -> ApproachChart:
    return ApproachChart(
        icao=icao, runway=c.runway, approach_type=c.approach_type, oma_category=c.oma_category, name=c.name,
        lighting_req=c.lighting_req, lighting_class=c.lighting_class, tdze_ft=c.tdze_ft, remarks=c.remarks,
        chart_ref=c.chart_ref, chart_date=c.chart_date, last_verified=c.last_verified,
        needs_verification=bool(c.needs_verification), id=c.id,
        alternate_minima_authorized=True if c.alternate_minima_authorized is None else bool(c.alternate_minima_authorized),
        approach_lighting=c.approach_lighting or "", faf_mm=bool(c.faf_mm),
        minima=[ChartMinima(m.aircraft_cat, m.da_ft, m.dh_ft, m.mda_ft, m.mdh_ft, m.vis_value, m.vis_unit,
                            m.rvr_value, m.rvr_unit, m.remarks) for m in c.minima],
    )


def aircraft_to_domain(row: AircraftTypeRow) -> AircraftType:
    return AircraftType(row.code, row.name, row.engine_count, row.max_crosswind_kt, row.max_tailwind_kt,
                        row.min_runway_length_m, row.min_runway_width_m, row.required_rff_category,
                        row.is_demo, row.data_source, row.approach_category or "", row.oma_family or "",
                        getattr(row, "default_vref_kt", None))


def rule_to_domain(row: RuleRow) -> Rule:
    return Rule(
        rule_id=row.rule_id, title=row.title, description=row.description,
        source_type=RuleSourceType(row.source_type), category=row.category,
        source_document=row.source_document, chapter=row.chapter, section=row.section, revision=row.revision,
        aircraft_types=list(row.aircraft_types or ["ALL"]), jurisdictions=list(row.jurisdictions or ["ALL"]),
        conditions=row.conditions, logic_ref=row.logic_ref, parameters=dict(row.parameters or {}),
        severity=Severity(row.severity), effective_date=row.effective_date,
        verification_status=VerificationStatus(row.verification_status),
        required_information=row.required_information, is_active=row.is_active, notes=row.notes,
    )


def rule_to_dict(rule: Rule) -> dict[str, Any]:
    return {
        "rule_id": rule.rule_id, "title": rule.title, "description": rule.description,
        "source_type": rule.source_type.value, "category": rule.category,
        "source_document": rule.source_document, "chapter": rule.chapter, "section": rule.section,
        "revision": rule.revision, "aircraft_types": rule.aircraft_types, "jurisdictions": rule.jurisdictions,
        "conditions": rule.conditions, "logic_ref": rule.logic_ref, "parameters": rule.parameters,
        "severity": rule.severity.value,
        "effective_date": rule.effective_date.isoformat() if rule.effective_date else None,
        "verification_status": rule.verification_status.value,
        "required_information": rule.required_information, "is_active": rule.is_active, "notes": rule.notes,
    }


def rule_problems(rule: Rule) -> list[str]:
    """Why a rule cannot be stored (empty list = acceptable). Checked where the rule is written, not only in the
    edit form, so no caller can store a rule the engine cannot read safely."""
    reference = next((r.parameters for r in default_rules() if r.rule_id == rule.rule_id), None)
    out = parameter_problems(rule.parameters, reference)
    if rule.verification_status == VerificationStatus.VERIFIED and not (
            rule.source_document.strip() and rule.revision.strip() and (rule.chapter.strip() or rule.section.strip())):
        out.append("A rule can only be marked VERIFIED when source document, chapter/section and revision are "
                   "recorded.")
    return out


def _canonical(d: Optional[dict[str, Any]]) -> str:
    return json.dumps(d, sort_keys=True, default=str)


_ICAO = re.compile(r"[A-Z0-9]{4}", re.ASCII)


def _apply_rule_dict(row: RuleRow, d: dict[str, Any]) -> None:
    for k, v in d.items():
        if k == "rule_id":
            continue
        if k == "effective_date":
            v = date.fromisoformat(v) if v else None
        setattr(row, k, v)


# --------------------------------------------------------------------------- repository



def _state_time(s) -> Optional[datetime]:
    """A time saved in a flight's state (ISO text) -> aware datetime, or None."""
    if not s:
        return None
    try:
        return _aware(datetime.fromisoformat(str(s)))
    except ValueError:
        return None

class Repository:
    def __init__(self, db: Database):
        self.db = db

    # ---------------------------------------------------------------- airports

    def list_airports(self) -> list[AirportInfo]:
        with self.db.session() as s:
            rows = s.scalars(select(AirportRow).options(selectinload(AirportRow.runways),
                                                        selectinload(AirportRow.approaches),
                                                        selectinload(AirportRow.charts).selectinload(
                                                            ApproachChartRow.minima))
                             .order_by(AirportRow.icao)).all()
            return [airport_to_domain(r) for r in rows]

    def airport_codes(self) -> list[str]:
        with self.db.session() as s:
            return list(s.scalars(select(AirportRow.icao).order_by(AirportRow.icao)).all())

    def get_airport(self, icao: str, reference_runways: bool = True) -> Optional[AirportInfo]:
        """Airport record merged with its type approvals.

        No runways entered -> the runways of the bundled OurAirports list (NOT VERIFIED, operator 2026-12-05) unless
        ``reference_runways`` is False (editing / saving: they are never stored).

        If the airport is not in the airport database but appears on an approval list, a reference stub
        (no runways/approaches) is returned so the authorisation can still be assessed.
        """
        code = icao.upper()
        with self.db.session() as s:
            row = s.scalars(select(AirportRow).where(AirportRow.icao == code)
                            .options(selectinload(AirportRow.runways), selectinload(AirportRow.approaches),
                                                        selectinload(AirportRow.charts).selectinload(
                                                            ApproachChartRow.minima))).first()
            info = airport_to_domain(row) if row else None
        approvals = self.approvals_for(code)
        loaded = self.approval_families_loaded()
        if info is None:
            if not approvals:
                return None
            iata = next((a["iata"] for a in approvals.values() if a.get("iata")), "")
            info = AirportInfo(icao=code, name="(not in airport database - approval list entry only)", iata=iata,
                               data_source="Authorized airports list", reference_stub=True)
        info.type_approvals = approvals
        info.approval_lists_loaded = loaded
        _fill_country(info)
        if reference_runways and not info.runways:
            from .geodata import reference_runways as ref_rwys
            info.runways = ref_rwys(code)
        return info

    # ---------------------------------------------------------------- type approval lists (OM-A 2.3.7.2)

    def import_approval_list(self, family: str, path: Path, title: str = "") -> dict[str, Any]:
        """Import an 'Authorized Airports' list (PDF, Excel .xlsx or CSV) for one aircraft family; replaces the active
        list for that family."""
        from .approval_list import parse_pdf
        fixes, dedupe, notes, none, gone = self._approval_fixes(family)
        if Path(path).suffix.lower() == ".pdf":
            entries = parse_pdf(path, family, fixes, dedupe, notes, none, gone)
        else:  # Excel / CSV list (2026-12-11)
            from .approval_list import parse_table
            entries = parse_table(path, fixes, dedupe, notes, none, gone)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return self.store_approval_list(family, entries, title or path.stem, str(path), digest)

    def _approval_fixes(self, family: str) -> tuple:
        """(corrections, remove_duplicates, notes, no_iata, remove) for one family - the operator's fixes of its own lists come from the
        OM-A pack (rule OPR-APL-001), never from the program."""
        rs = self.load_ruleset()
        fam = family.strip().upper()

        def get(name, kind):
            v = (rs.param("OPR-APL-001", name, {}) or {})
            v = v.get(fam) if isinstance(v, dict) else None
            return v if isinstance(v, kind) else None
        return get("corrections", list), get("remove_duplicates", list), (get("notes", list) or get("notes", dict)), get("no_iata", list), get("remove", list)

    def reapply_approval_fixes(self) -> int:
        """Apply the current OPR-APL-001 fixes to the lists already stored (operator 2026-12-25: a new OM-A pack corrects
        the list without importing the PDF again). A list changes only if the fixes change something; the old list is
        kept inactive (as on a new import). Returns the number of lists updated."""
        from .approval_list import ApprovalEntry, operator_fixes, validate
        done = 0
        for lst in [x for x in self.approval_lists() if x.active]:
            fixes, dedupe, notes, none, gone = self._approval_fixes(lst.aircraft_family)
            if not (fixes or dedupe or notes or none or gone):
                continue
            rows = [r for r in self.approval_entries(lst.aircraft_family) if r.list_id == lst.id]
            if not rows:
                continue
            icaos = [r.icao for r in rows if r.icao]
            flag_dup = any("duplicate entry" in i for r in rows for i in (r.issues or [])) or len(icaos) == len(set(icaos))
            entries = []
            for r in sorted(rows, key=lambda r: r.row_no):
                m = r.marking or ""
                entries.append(ApprovalEntry(row=r.row_no, raw_icao=r.raw_icao, raw_iata=r.raw_iata,
                                             red="RED TEXT" in m,
                                             shading="LIGHT GREY" if "LIGHT GREY" in m else "GREY" if "GREY" in m else "",
                                             source_ref=r.source_ref or "", note=r.note or ""))
            validate(operator_fixes(entries, fixes, dedupe, notes, none, gone), flag_duplicates=flag_dup)
            old = [(r.row_no, r.icao, r.iata, list(r.issues or []), r.note or "") for r in sorted(rows, key=lambda r: r.row_no)]
            new = [(e.row, e.icao, e.iata, list(e.issues), e.note) for e in entries]
            if old == new:
                continue
            note = f"operator corrections (OPR-APL-001) re-applied {_now():%Y-%m-%d}"
            self.store_approval_list(lst.aircraft_family, entries, lst.title, lst.source_file, lst.sha256,
                                     notes=f"{lst.notes}; {note}" if lst.notes else note)
            done += 1
        return done

    def store_approval_list(self, family: str, entries: list, title: str, source: str, digest: str,
                            notes: str = "") -> dict[str, Any]:
        """Store validated ApprovalEntry objects as the active list for ``family`` (replaces the previous one)."""
        from .approval_list import summary
        with self.db.session() as s:
            for old in s.scalars(select(ApprovalListRow).where(ApprovalListRow.aircraft_family == family,
                                                              ApprovalListRow.active.is_(True))).all():
                old.active = False
            lst = ApprovalListRow(aircraft_family=family, title=title, source_file=source,
                                  sha256=digest, imported_at=_now(), entry_count=len(entries), notes=notes)
            s.add(lst)
            s.flush()
            s.add_all(AirportApprovalRow(list_id=lst.id, aircraft_family=family, row_no=e.row, raw_icao=e.raw_icao,
                                         raw_iata=e.raw_iata, icao=e.icao, iata=e.iata, marking=e.marking,
                                         needs_review=e.needs_review, issues=list(e.issues),
                                         source_ref=e.source_ref, note=e.note) for e in entries)
            list_id = lst.id
        sm = summary(entries)
        return {"list_id": list_id, "rows": sm["rows"], "matched": sm["matched"], "review": len(sm["review"]),
                "unmatched": len(sm["unmatched"]), "red": len(sm["red"]), "grey": len(sm["grey"])}

    def approval_families_loaded(self) -> list[str]:
        with self.db.session() as s:
            return sorted(set(s.scalars(select(ApprovalListRow.aircraft_family)
                                        .where(ApprovalListRow.active.is_(True))).all()))

    def approval_lists(self) -> list[ApprovalListRow]:
        with self.db.session() as s:
            rows = list(s.scalars(select(ApprovalListRow).order_by(ApprovalListRow.imported_at.desc())).all())
            for r in rows:
                r.imported_at = _aware(r.imported_at)  # type: ignore[assignment]
            return rows

    def approval_entries(self, family: Optional[str] = None) -> list[AirportApprovalRow]:
        with self.db.session() as s:
            stmt = (select(AirportApprovalRow).join(ApprovalListRow, AirportApprovalRow.list_id == ApprovalListRow.id)
                    .where(ApprovalListRow.active.is_(True)))
            if family:
                stmt = stmt.where(AirportApprovalRow.aircraft_family == family)
            return list(s.scalars(stmt.order_by(AirportApprovalRow.aircraft_family, AirportApprovalRow.row_no)).all())

    def approvals_for(self, icao: str) -> dict[str, dict]:
        """family -> merged approval info for one ICAO (duplicate rows merged)."""
        out: dict[str, dict] = {}
        with self.db.session() as s:
            rows = s.execute(select(AirportApprovalRow, ApprovalListRow.title)
                             .join(ApprovalListRow, AirportApprovalRow.list_id == ApprovalListRow.id)
                             .where(ApprovalListRow.active.is_(True), AirportApprovalRow.icao == icao.upper())).all()
            for r, title in rows:
                d = out.setdefault(r.aircraft_family, {"rows": [], "markings": [], "issues": [], "iata": r.iata,
                                                       "list": title, "needs_review": False, "notes": []})
                d["rows"].append(r.row_no)
                if r.note and r.note not in d["notes"]:
                    d["notes"].append(r.note)
                if r.marking and r.marking not in d["markings"]:
                    d["markings"].append(r.marking)
                for i in r.issues or []:
                    if i not in d["issues"]:
                        d["issues"].append(i)
                d["needs_review"] = d["needs_review"] or r.needs_review
        return out

    def save_airport(self, a: AirportInfo) -> None:
        """Insert or replace an airport including its runways and approaches."""
        with self.db.session() as s:
            row = s.scalars(select(AirportRow).where(AirportRow.icao == a.icao.upper())).first()
            if row is None:
                row = AirportRow(icao=a.icao.upper(), name=a.name)
                s.add(row)
            for f in ("name", "iata", "country", "jurisdiction", "elevation_ft", "latitude", "longitude",
                      "operating_hours", "rff_category", "is_demo", "data_source", "notes", "oma_category",
                      "isolated", "us_special_pic"):
                setattr(row, f, getattr(a, f))
            row.authorized_uses = list(a.authorized_uses)
            row.updated_at = _now()
            row.runways = [RunwayRow(designator=r.designator, true_heading_deg=r.true_heading_deg,
                                     length_m=r.length_m, width_m=r.width_m, tora_m=r.tora_m, toda_m=r.toda_m,
                                     asda_m=r.asda_m, lda_m=r.lda_m, surface=r.surface, lighting=r.lighting,
                                     data_source=r.data_source)
                           for r in a.runways if not r.is_reference]  # reference list: never stored
            row.approaches = [ApproachRow(runway=p.runway, approach_type=p.approach_type, name=p.name,
                                          minimum_height_ft=p.minimum_height_ft,
                                          minimum_visibility_m=p.minimum_visibility_m,
                                          required_navaids=list(p.required_navaids), is_precision=p.is_precision,
                                          category=p.category,
                                          alternate_minima_authorized=p.alternate_minima_authorized)
                              for p in a.approaches]

    # ---------------------------------------------------------------- Approach Minima Database (manual Jeppesen)

    AIRPORT_HEADER_FIELDS = ("name", "iata", "country", "jurisdiction", "elevation_ft", "ops_region",
                             "vis_unit_default", "rvr_unit_default")

    def has_airport_record(self, icao: str) -> bool:
        """True if the airport is saved in the airport database (get_airport also returns a reference stub for
        airports that are only on an approval list)."""
        with self.db.session() as s:
            return s.scalars(select(AirportRow.id).where(AirportRow.icao == icao.upper())).first() is not None

    def save_airport_header(self, a: AirportInfo) -> None:
        """Create or update the airport's identification / region fields only - runways, approaches, charts and
        OM-A data are left untouched."""
        if not _ICAO.fullmatch(a.icao.strip().upper()):  # ASCII letters / digits only (no look-alike characters)
            raise ValueError(f"'{a.icao}' is not a 4-character ICAO code.")
        with self.db.session() as s:
            row = s.scalars(select(AirportRow).where(AirportRow.icao == a.icao.upper())).first()
            if row is None:
                row = AirportRow(icao=a.icao.upper(), name=a.name or a.icao.upper(), data_source="Manual entry")
                s.add(row)
            for f in self.AIRPORT_HEADER_FIELDS:
                setattr(row, f, getattr(a, f))
            row.name = a.name or row.name or a.icao.upper()
            row.updated_at = _now()

    def chart_airports(self, search: str = "", country: str = "", region: str = "",
                       needs_verification: bool = False) -> list[AirportInfo]:
        """Airports for the Approach Minima Database, filtered (ICAO / name search, country, region)."""
        q = search.strip().upper()
        out = []
        for a in self.list_airports():
            if q and q not in a.icao and q not in a.name.upper() and q not in a.iata.upper():
                continue
            if country and a.country.upper() != country.upper():
                continue
            if region and a.ops_region.upper() != region.upper():
                continue
            if needs_verification and not any(c.verification_due for c in a.charts):
                continue
            out.append(a)
        return out

    def save_chart(self, chart: ApproachChart) -> int:
        """Insert (chart.id None) or update one approach with its category minima. Returns the chart id."""
        problems = [f"CAT {m.aircraft_cat}: {p}" for m in chart.minima for p in m.validate()]
        cats = [m.aircraft_cat for m in chart.minima]
        if len(cats) != len(set(cats)):
            problems.append("an aircraft category is entered twice")
        if problems:
            raise ValueError("; ".join(problems))
        with self.db.session() as s:
            ap = s.scalars(select(AirportRow).where(AirportRow.icao == chart.icao.upper())).first()
            if ap is None:
                raise ValueError(f"{chart.icao} is not in the airport database - save the airport first.")
            row = s.get(ApproachChartRow, chart.id) if chart.id else None
            if row is None:
                row = ApproachChartRow(airport_id=ap.id)
                s.add(row)
            for f in ("runway", "approach_type", "oma_category", "name", "lighting_req", "lighting_class", "tdze_ft",
                      "remarks", "chart_ref", "chart_date", "last_verified", "needs_verification",
                      "alternate_minima_authorized", "approach_lighting", "faf_mm"):
                setattr(row, f, getattr(chart, f))
            row.runway = chart.runway.upper()
            row.updated_at = _now()
            row.minima = [ChartMinimaRow(aircraft_cat=m.aircraft_cat, da_ft=m.da_ft, dh_ft=m.dh_ft, mda_ft=m.mda_ft,
                                         mdh_ft=m.mdh_ft, vis_value=m.vis_value.strip(), vis_unit=m.vis_unit,
                                         rvr_value=m.rvr_value.strip(), rvr_unit=m.rvr_unit, remarks=m.remarks)
                          for m in chart.minima]
            s.flush()
            return row.id

    def delete_chart(self, chart_id: int) -> None:
        with self.db.session() as s:
            row = s.get(ApproachChartRow, chart_id)
            if row:
                s.delete(row)

    def mark_chart_verified(self, chart_id: int, when: Optional[date] = None) -> None:
        with self.db.session() as s:
            row = s.get(ApproachChartRow, chart_id)
            if row:
                row.last_verified = when or _now().date()
                row.needs_verification = False
                row.updated_at = _now()

    # ---------------------------------------------------------------- Dispatch Flow flights (reopen / edit)

    def save_flow(self, flow_id: Optional[int], state: dict, result: dict) -> int:
        """Insert (flow_id None) or update a Dispatch Flow flight. Returns its id."""
        with self.db.session() as s:
            row = s.get(FlowFlightRow, flow_id) if flow_id else None
            if row is None:
                row = FlowFlightRow(created_at=_now())
                s.add(row)
            row.updated_at = _now()
            state = dict(state)
            if "archived" not in state and "archived" in (row.state or {}):
                state["archived"] = row.state["archived"]   # the dispatcher's archive choice survives a re-save
            row.flight_number = (state.get("flight_no") or "")[:12]
            row.route = f"{state.get('dep', '')}-{state.get('dest', '')}"[:40]
            row.std = datetime.fromisoformat(state["std"]) if state.get("std") else None
            row.state = dict(state)
            row.result = dict(result)
            s.flush()
            return row.id

    def list_flows(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.db.session() as s:
            rows = s.scalars(select(FlowFlightRow).order_by(FlowFlightRow.updated_at.desc()).limit(limit)).all()
            return [{"id": r.id, "created_at": _aware(r.created_at), "updated_at": _aware(r.updated_at),
                     "flight_number": r.flight_number, "route": r.route, "std": _aware(r.std),
                     "result": dict(r.result or {}), "archived": (r.state or {}).get("archived"),
                     "sta": _state_time((r.state or {}).get("sta")),
                     "aircraft": (r.state or {}).get("aircraft", ""), "reg": (r.state or {}).get("reg", ""),
                     "captain": (r.state or {}).get("captain", "")} for r in rows]

    def flow_packages(self) -> dict[str, dict[str, Any]]:
        """Saved flights that came from a flight package folder: package key -> id, file time, pending, state."""
        out: dict[str, dict[str, Any]] = {}
        with self.db.session() as s:
            for r in s.scalars(select(FlowFlightRow).order_by(FlowFlightRow.id)).all():
                st = r.state or {}
                if st.get("package_key"):
                    out[st["package_key"]] = {"id": r.id, "mtime": st.get("package_mtime") or 0,
                                              "pending": bool(st.get("package_pending")), "state": dict(st),
                                              "result": dict(r.result or {})}
        return out

    def set_flow_archived(self, flow_id: int, archived: Optional[bool]) -> None:
        """Move a saved flight to the archive (True), back to the active list (False), or let its STD decide (None).
        The flight's saved time is not changed."""
        with self.db.session() as s:
            r = s.get(FlowFlightRow, flow_id)
            if r is None:
                return
            st = dict(r.state or {})
            if archived is None:
                st.pop("archived", None)
            else:
                st["archived"] = bool(archived)
            r.state = st

    def update_flow_state(self, flow_id: int, updates: dict) -> None:
        """Change some state values of a saved flight (e.g. its package paths after the archive move) without
        changing its saved time."""
        with self.db.session() as s:
            r = s.get(FlowFlightRow, flow_id)
            if r is not None:
                st = dict(r.state or {})
                st.update(updates)
                r.state = st

    def get_flow(self, flow_id: int) -> Optional[dict[str, Any]]:
        with self.db.session() as s:
            r = s.get(FlowFlightRow, flow_id)
            return dict(r.state or {}) if r else None

    def delete_flow(self, flow_id: int) -> None:
        with self.db.session() as s:
            r = s.get(FlowFlightRow, flow_id)
            if r:
                s.delete(r)

    def delete_airport(self, icao: str) -> None:
        with self.db.session() as s:
            row = s.scalars(select(AirportRow).where(AirportRow.icao == icao.upper())).first()
            if row:
                s.delete(row)

    # ---------------------------------------------------------------- aircraft

    def list_aircraft(self) -> list[AircraftType]:
        with self.db.session() as s:
            return [aircraft_to_domain(r) for r in s.scalars(select(AircraftTypeRow).order_by(AircraftTypeRow.code))]

    def get_aircraft(self, code: str) -> Optional[AircraftType]:
        if not code:
            return None
        with self.db.session() as s:
            row = s.scalars(select(AircraftTypeRow).where(AircraftTypeRow.code == code.upper())).first()
            return aircraft_to_domain(row) if row else None

    def save_aircraft(self, a: AircraftType) -> None:
        with self.db.session() as s:
            row = s.scalars(select(AircraftTypeRow).where(AircraftTypeRow.code == a.code.upper())).first()
            if row is None:
                row = AircraftTypeRow(code=a.code.upper(), name=a.name)
                s.add(row)
            for f in ("name", "engine_count", "max_crosswind_kt", "max_tailwind_kt", "min_runway_length_m",
                      "min_runway_width_m", "required_rff_category", "is_demo", "data_source",
                      "approach_category", "oma_family", "default_vref_kt"):
                setattr(row, f, getattr(a, f))

    def delete_aircraft(self, code: str) -> None:
        with self.db.session() as s:
            s.execute(delete(AircraftTypeRow).where(AircraftTypeRow.code == code.upper()))

    # ---------------------------------------------------------------- rules

    def sync_default_rules(self) -> int:
        """Bring the rule base in line with the built-in library, without touching operator edits.

        * Library rules missing from the DB are inserted.
        * Rules still in an un-edited DEMO, PLACEHOLDER or DRAFT state are updated to the library version
          (e.g. DEMO rules SUPERSEDED by OM-A rules, DRAFT OM-A rules refined after operator answers).
        * Rules the operator has edited (any change recorded with a manual reason) or marked
          UNDER REVIEW / VERIFIED are never overwritten.
        Every change is recorded in the rule history.
        """
        changed = 0
        with self.db.session() as s:
            rows = {r.rule_id: r for r in s.scalars(select(RuleRow)).all()}
            for rule in default_rules():
                d = rule_to_dict(rule)
                row = rows.get(rule.rule_id)
                if row is None:
                    row = RuleRow(rule_id=rule.rule_id, title=rule.title, source_type=rule.source_type.value)
                    _apply_rule_dict(row, d)
                    row.updated_at = _now()
                    s.add(row)
                    s.add(RuleHistoryRow(rule_id=rule.rule_id, changed_at=_now(), change_type="CREATED",
                                         reason="Imported from built-in library", before=None, after=d))
                    changed += 1
                    continue
                if row.verification_status not in (VerificationStatus.DEMO.value,
                                                   VerificationStatus.PLACEHOLDER.value,
                                                   VerificationStatus.DRAFT.value):
                    continue  # verified / superseded: never overwrite
                before = rule_to_dict(rule_to_domain(row))
                if before == d:
                    continue
                if self._edited_by_operator(s, rule.rule_id):
                    continue
                _apply_rule_dict(row, d)
                row.updated_at = _now()
                reason = ("Superseded by OM-A rule(s)"
                          if rule.verification_status == VerificationStatus.SUPERSEDED
                          else "Built-in library definition updated")
                s.add(RuleHistoryRow(rule_id=rule.rule_id, changed_at=_now(), change_type="MODIFIED",
                                     reason=reason, before=before, after=d))
                changed += 1
            changed += self._retire_reminders(s, rows, {r.rule_id for r in default_rules()})
        return changed

    def _retire_reminders(self, s, rows: dict, current: set) -> int:
        """An OM-A reminder (OMA-REM-) the airline removed from its OM-A rules pack stops being shown: switched off,
        never deleted, with the reason in the rule history. Reminders the operator edited or verified are kept."""
        from ..engine.reminders import PREFIX
        n = 0
        for rid, row in rows.items():
            if not rid.startswith(PREFIX) or rid in current or not row.is_active:
                continue
            if row.verification_status != VerificationStatus.DRAFT.value or self._edited_by_operator(s, rid):
                continue
            before = rule_to_dict(rule_to_domain(row))
            row.is_active = False
            row.updated_at = _now()
            s.add(RuleHistoryRow(rule_id=rid, changed_at=_now(), change_type="MODIFIED",
                                 reason="No longer in the OM-A rules pack (reminder switched off)", before=before,
                                 after=rule_to_dict(rule_to_domain(row))))
            n += 1
        return n

    @staticmethod
    def _edited_by_operator(s, rule_id: str) -> bool:
        reasons = s.scalars(select(RuleHistoryRow.reason).where(RuleHistoryRow.rule_id == rule_id)).all()
        automatic = ("Imported from built-in library", "Initial import from built-in Phase 1 library",
                     "Built-in library definition updated", "No longer in the OM-A rules pack (reminder switched off)")
        # "Superseded by OM-A ..." (older databases name the revision): written by the program, not the operator
        return any(r not in automatic and not (r or "").startswith("Superseded by OM-A") for r in reasons)

    def list_rules(self) -> list[Rule]:
        with self.db.session() as s:
            return [rule_to_domain(r) for r in s.scalars(select(RuleRow).order_by(RuleRow.rule_id))]

    def load_ruleset(self) -> RuleSet:
        return RuleSet(self.list_rules(), warnings=self.rule_integrity_issues())

    def rule_integrity_issues(self) -> list[str]:
        """Rules whose stored content is not the content of their last recorded change.

        Every change made through the application (rule editor, built-in library sync) writes the new content to
        the rule history. A rule that differs from its last history entry - or has none - was changed in the
        database file directly, without a reason or a trace. This is tamper EVIDENCE for ordinary edits only: someone
        who rewrites the history as well is not detected (the database is a local file the user can write)."""
        issues: list[str] = []
        with self.db.session() as s:
            last: dict[str, Optional[dict]] = {}
            for h in s.scalars(select(RuleHistoryRow).order_by(RuleHistoryRow.changed_at, RuleHistoryRow.id)):
                last[h.rule_id] = h.after
            for row in s.scalars(select(RuleRow).order_by(RuleRow.rule_id)):
                if row.rule_id not in last or not isinstance(last[row.rule_id], dict):
                    issues.append(f"{row.rule_id}: no change history (rule not created by the application)")
                    continue
                recorded = last[row.rule_id]
                current = rule_to_dict(rule_to_domain(row))
                changed = sorted(k for k in recorded
                                 if k != "rule_id" and _canonical({"v": current.get(k)}) != _canonical({"v": recorded[k]}))
                if changed:
                    issues.append(f"{row.rule_id}: {', '.join(changed)} changed outside the application "
                                  "(no history entry)")
        return issues

    def update_rule(self, rule: Rule, reason: str) -> None:
        if not reason.strip():
            raise ValueError("A reason for the change is required (audit trail).")
        problems = rule_problems(rule)
        if problems:
            raise ValueError("Rule not saved: " + "; ".join(problems))
        with self.db.session() as s:
            row = s.scalars(select(RuleRow).where(RuleRow.rule_id == rule.rule_id)).first()
            new = rule_to_dict(rule)
            if row is None:
                row = RuleRow(rule_id=rule.rule_id, title=rule.title, source_type=rule.source_type.value)
                s.add(row)
                before = None
                change = "CREATED"
            else:
                before = rule_to_dict(rule_to_domain(row))
                change = "MODIFIED"
            _apply_rule_dict(row, new)
            row.updated_at = _now()
            s.add(RuleHistoryRow(rule_id=rule.rule_id, changed_at=_now(), change_type=change,
                                 reason=reason, before=before, after=new))

    def rule_history(self, rule_id: str) -> list[RuleHistoryRow]:
        with self.db.session() as s:
            rows = s.scalars(select(RuleHistoryRow).where(RuleHistoryRow.rule_id == rule_id)
                             .order_by(RuleHistoryRow.changed_at.desc())).all()
            for r in rows:
                r.changed_at = _aware(r.changed_at)  # type: ignore[assignment]
            return list(rows)

    # ---------------------------------------------------------------- assessments

    def save_assessment(self, fa: FlightAssessment, inputs: dict[str, AirportDataInput], html: str) -> int:
        f = fa.flight
        issues = []
        for icao, c in fa.all_checks():
            if c.status in (Status.INVALID, Status.CONDITIONAL, Status.UNKNOWN) and not c.pending_implementation:
                issues.append({"icao": icao, "check": c.title, "status": c.status.value,
                               "reason": c.reasons[0] if c.reasons else ""})
        with self.db.session() as s:
            frow = FlightRow(flight_number=f.flight_number, flight_date=f.flight_date, departure=f.departure,
                             destination=f.destination, alternates=list(f.alternates), registration=f.registration,
                             aircraft_type=f.aircraft_type, etd=f.etd, eta=f.eta, commander_name=f.commander_name,
                             commander_category=f.commander_category, edto=f.edto,
                             edto_diversion_time_min=f.edto_diversion_time_min, remarks=f.remarks,
                             is_demo=f.is_demo, created_at=_now(), alternate_times_min=dict(f.alternate_times_min),
                             alternate_eta_windows=dict(f.alternate_eta_windows), std=f.std, sta=f.sta,
                             times_basis=f.times_basis,
                             takeoff_alternate=f.takeoff_alternate,
                             takeoff_alternate_time_min=f.takeoff_alternate_time_min,
                             crew_cat23_qualified=f.crew_cat23_qualified,
                             captain_narrow_runway_trained=f.captain_narrow_runway_trained,
                             edto_alternates=list(f.edto_alternates), edto_eep=f.edto_eep, edto_exp=f.edto_exp,
                             fuel=dict(f.fuel), fuel_tankering=f.fuel_tankering,
                             edto_alternate_windows=dict(f.edto_alternate_windows),
                             edto_alternate_minima=dict(f.edto_alternate_minima),
                             planned_approaches=dict(f.planned_approaches))
            s.add(frow)
            s.flush()
            arow = AssessmentRow(flight_id=frow.id, created_at=fa.generated_at, overall_status=fa.status.value,
                                 implemented_status=fa.implemented_checks_status.value,
                                 engine_version=fa.engine_version, uses_demo_content=fa.uses_demo_content,
                                 rules_applied=[r.rule_id for r in fa.rules_applied], issues=issues,
                                 report_json=to_json(fa), report_html=html)
            s.add(arow)
            s.flush()
            for icao, d in inputs.items():
                for kind, text in (("METAR", d.metar_raw), ("TAF", d.taf_raw), ("NOTAM", d.notam_raw)):
                    if text.strip():
                        s.add(OperationalDataRow(assessment_id=arow.id, icao=icao, kind=kind, raw_text=text,
                                                 source=d.source, retrieved_at=d.entered_at, is_demo=d.is_demo))
            return arow.id

    def list_assessments(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.db.session() as s:
            rows = s.scalars(select(AssessmentRow).options(selectinload(AssessmentRow.flight))
                             .order_by(AssessmentRow.created_at.desc()).limit(limit)).all()
            return [{
                "id": r.id, "created_at": _aware(r.created_at), "flight_number": r.flight.flight_number,
                "flight_date": r.flight.flight_date, "route": f"{r.flight.departure}-{r.flight.destination}",
                "alternates": ", ".join(r.flight.alternates or []), "aircraft_type": r.flight.aircraft_type,
                "overall": r.overall_status, "implemented": r.implemented_status,
                "demo": r.uses_demo_content, "issues": list(r.issues or []), "engine": r.engine_version,
            } for r in rows]

    def get_assessment_html(self, assessment_id: int) -> str:
        with self.db.session() as s:
            row = s.get(AssessmentRow, assessment_id)
            return row.report_html if row else ""

    def delete_assessment(self, assessment_id: int) -> None:
        with self.db.session() as s:
            s.execute(delete(OperationalDataRow).where(OperationalDataRow.assessment_id == assessment_id))
            row = s.get(AssessmentRow, assessment_id)
            if row:
                s.delete(row)

    # ---------------------------------------------------------------- OM-A library

    def register_oma_document(self, source: Path, title: str, revision: str,
                              effective: Optional[date], notes: str = "", index: bool = True) -> int:
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        with self.db.session() as s:
            existing = s.scalars(select(OmaDocumentRow).where(OmaDocumentRow.sha256 == digest)).first()
            if existing is not None:
                return existing.id  # same file already registered
        target = oma_library_dir() / f"{digest[:12]}_{source.name}"
        if not target.exists():
            shutil.copy2(source, target)
        with self.db.session() as s:
            row = OmaDocumentRow(title=title, revision=revision, effective_date=effective, file_path=str(target),
                                 sha256=digest, imported_at=_now(), notes=notes)
            s.add(row)
            s.flush()
            doc_id = row.id
        if index:
            self.index_oma_document(doc_id)
        return doc_id

    def index_oma_document(self, doc_id: int) -> int:
        """Extract text and section index. Returns the number of pages indexed."""
        from ..oma import indexer
        with self.db.session() as s:
            doc = s.get(OmaDocumentRow, doc_id)
            if doc is None:
                raise ValueError(f"OM-A document {doc_id} not found")
            from ..config import oma_document_file
            path = oma_document_file(doc.file_path) or Path(doc.file_path)
        if not indexer.available():
            with self.db.session() as s:
                s.get(OmaDocumentRow, doc_id).status = "REGISTERED - text extraction library missing"
            return 0
        sections, pages = indexer.extract(path)
        with self.db.session() as s:
            s.execute(delete(OmaPageRow).where(OmaPageRow.document_id == doc_id))
            s.execute(delete(OmaSectionRow).where(OmaSectionRow.document_id == doc_id))
            s.add_all(OmaSectionRow(document_id=doc_id, level=x.level, number=x.number, title=x.title,
                                    start_page=x.start_page, end_page=x.end_page) for x in sections)
            s.add_all(OmaPageRow(document_id=doc_id, page_no=p.page_no, section=p.section,
                                 chapter_revision=p.chapter_revision, chapter_date=p.chapter_date, text=p.text,
                                 has_images=p.has_images) for p in pages)
            doc = s.get(OmaDocumentRow, doc_id)
            doc.page_count = len(pages)
            doc.status = f"INDEXED - {len(pages)} pages, {len(sections)} sections"
        return len(pages)

    def search_oma(self, query: str, doc_id: Optional[int] = None, limit: int = 300) -> list[dict[str, Any]]:
        from ..oma.indexer import snippet
        q = query.strip()
        if len(q) < 2:
            return []
        with self.db.session() as s:
            # autoescape: '%' and '_' typed by the user are searched literally, not as wildcards
            stmt = select(OmaPageRow).where(OmaPageRow.text.icontains(q, autoescape=True))
            if doc_id is not None:
                stmt = stmt.where(OmaPageRow.document_id == doc_id)
            rows = s.scalars(stmt.order_by(OmaPageRow.document_id, OmaPageRow.page_no).limit(limit)).all()
            return [{"document_id": r.document_id, "page": r.page_no, "section": r.section,
                     "revision": r.chapter_revision, "date": r.chapter_date, "has_images": r.has_images,
                     "snippet": snippet(r.text, q)} for r in rows]

    def oma_page(self, doc_id: int, page_no: int) -> Optional[dict[str, Any]]:
        with self.db.session() as s:
            r = s.scalars(select(OmaPageRow).where(OmaPageRow.document_id == doc_id,
                                                   OmaPageRow.page_no == page_no)).first()
            if r is None:
                return None
            return {"page": r.page_no, "section": r.section, "revision": r.chapter_revision,
                    "date": r.chapter_date, "text": r.text, "has_images": r.has_images}

    def oma_sections(self, doc_id: int) -> list[OmaSectionRow]:
        with self.db.session() as s:
            return list(s.scalars(select(OmaSectionRow).where(OmaSectionRow.document_id == doc_id)
                                  .order_by(OmaSectionRow.start_page, OmaSectionRow.level)).all())

    def list_oma_documents(self) -> list[OmaDocumentRow]:
        with self.db.session() as s:
            rows = list(s.scalars(select(OmaDocumentRow).order_by(OmaDocumentRow.imported_at.desc())).all())
            for r in rows:
                r.imported_at = _aware(r.imported_at)  # type: ignore[assignment]
            return rows

    # ---------------------------------------------------------------- helpers

    def build_flight_inputs(self, flight: Flight) -> tuple[Optional[AircraftType], dict[str, Optional[AirportInfo]]]:
        codes = [flight.departure, flight.destination, flight.takeoff_alternate, *flight.alternates,
                 *flight.edto_alternates]
        return self.get_aircraft(flight.aircraft_type), {c.upper(): self.get_airport(c) for c in codes if c}
