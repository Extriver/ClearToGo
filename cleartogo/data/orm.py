"""SQLAlchemy ORM tables."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class AirportRow(Base):
    __tablename__ = "airports"
    id: Mapped[int] = mapped_column(primary_key=True)
    icao: Mapped[str] = mapped_column(String(4), unique=True, index=True)
    iata: Mapped[str] = mapped_column(String(3), default="")
    name: Mapped[str] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(60), default="")
    jurisdiction: Mapped[str] = mapped_column(String(40), default="")
    elevation_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    operating_hours: Mapped[str] = mapped_column(String(60), default="")
    rff_category: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    data_source: Mapped[str] = mapped_column(String(200), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    oma_category: Mapped[str] = mapped_column(String(2), default="")
    authorized_uses: Mapped[list[Any]] = mapped_column(JSON, default=list)
    isolated: Mapped[bool] = mapped_column(Boolean, default=False)
    us_special_pic: Mapped[bool] = mapped_column(Boolean, default=False)

    runways: Mapped[list["RunwayRow"]] = relationship(back_populates="airport", cascade="all, delete-orphan",
                                                      order_by="RunwayRow.designator")
    approaches: Mapped[list["ApproachRow"]] = relationship(back_populates="airport", cascade="all, delete-orphan",
                                                           order_by="ApproachRow.runway")
    # Approach Minima Database (manual Jeppesen entries)
    ops_region: Mapped[str] = mapped_column(String(20), default="")
    vis_unit_default: Mapped[str] = mapped_column(String(4), default="")
    rvr_unit_default: Mapped[str] = mapped_column(String(4), default="")
    charts: Mapped[list["ApproachChartRow"]] = relationship(back_populates="airport", cascade="all, delete-orphan",
                                                            order_by="ApproachChartRow.runway")


class ApproachChartRow(Base):
    """Published approach (Jeppesen chart) entered manually."""

    __tablename__ = "approach_charts"
    id: Mapped[int] = mapped_column(primary_key=True)
    airport_id: Mapped[int] = mapped_column(ForeignKey("airports.id"))
    runway: Mapped[str] = mapped_column(String(4), default="")
    approach_type: Mapped[str] = mapped_column(String(20), default="")
    oma_category: Mapped[str] = mapped_column(String(10), default="")
    name: Mapped[str] = mapped_column(String(60), default="")
    lighting_req: Mapped[str] = mapped_column(Text, default="")
    lighting_class: Mapped[str] = mapped_column(String(8), default="")
    tdze_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    remarks: Mapped[str] = mapped_column(Text, default="")
    chart_ref: Mapped[str] = mapped_column(String(40), default="")
    chart_date: Mapped[str] = mapped_column(String(40), default="")
    last_verified: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    needs_verification: Mapped[bool] = mapped_column(Boolean, default=False)
    alternate_minima_authorized: Mapped[bool] = mapped_column(Boolean, default=True)
    approach_lighting: Mapped[str] = mapped_column(String(14), default="")
    faf_mm: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    airport: Mapped[AirportRow] = relationship(back_populates="charts")
    minima: Mapped[list["ChartMinimaRow"]] = relationship(back_populates="chart", cascade="all, delete-orphan",
                                                          order_by="ChartMinimaRow.aircraft_cat")


class ChartMinimaRow(Base):
    """Published minima of one approach for one aircraft category (A/B/C/D)."""

    __tablename__ = "approach_chart_minima"
    id: Mapped[int] = mapped_column(primary_key=True)
    chart_id: Mapped[int] = mapped_column(ForeignKey("approach_charts.id"))
    aircraft_cat: Mapped[str] = mapped_column(String(1))
    da_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    dh_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mda_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mdh_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vis_value: Mapped[str] = mapped_column(String(12), default="")
    vis_unit: Mapped[str] = mapped_column(String(4), default="")
    rvr_value: Mapped[str] = mapped_column(String(12), default="")
    rvr_unit: Mapped[str] = mapped_column(String(4), default="")
    remarks: Mapped[str] = mapped_column(Text, default="")
    chart: Mapped[ApproachChartRow] = relationship(back_populates="minima")


class RunwayRow(Base):
    __tablename__ = "runways"
    id: Mapped[int] = mapped_column(primary_key=True)
    airport_id: Mapped[int] = mapped_column(ForeignKey("airports.id"))
    designator: Mapped[str] = mapped_column(String(4))
    true_heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    length_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    width_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tora_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    toda_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    asda_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    lda_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    surface: Mapped[str] = mapped_column(String(40), default="")
    lighting: Mapped[str] = mapped_column(String(80), default="")
    # where the values come from: "" = entered by the dispatcher; e.g. "Jeppesen trip kit 10-9 ... NOT VERIFIED"
    data_source: Mapped[str] = mapped_column(String(200), default="")
    airport: Mapped[AirportRow] = relationship(back_populates="runways")


class ApproachRow(Base):
    __tablename__ = "approaches"
    id: Mapped[int] = mapped_column(primary_key=True)
    airport_id: Mapped[int] = mapped_column(ForeignKey("airports.id"))
    runway: Mapped[str] = mapped_column(String(4))
    approach_type: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(60), default="")
    minimum_height_ft: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    minimum_visibility_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    required_navaids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    is_precision: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str] = mapped_column(String(10), default="")
    alternate_minima_authorized: Mapped[bool] = mapped_column(Boolean, default=True)
    airport: Mapped[AirportRow] = relationship(back_populates="approaches")


class AircraftTypeRow(Base):
    __tablename__ = "aircraft_types"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    engine_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_crosswind_kt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_tailwind_kt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    min_runway_length_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    min_runway_width_m: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    required_rff_category: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    data_source: Mapped[str] = mapped_column(String(200), default="")
    approach_category: Mapped[str] = mapped_column(String(2), default="")
    oma_family: Mapped[str] = mapped_column(String(10), default="")
    default_vref_kt: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # operator 2026-12-25


class RuleRow(Base):
    __tablename__ = "rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(40), default="")
    source_document: Mapped[str] = mapped_column(String(200), default="")
    chapter: Mapped[str] = mapped_column(String(60), default="")
    section: Mapped[str] = mapped_column(String(60), default="")
    revision: Mapped[str] = mapped_column(String(40), default="")
    aircraft_types: Mapped[list[Any]] = mapped_column(JSON, default=list)
    jurisdictions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    conditions: Mapped[str] = mapped_column(Text, default="")
    logic_ref: Mapped[str] = mapped_column(String(80), default="")
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    severity: Mapped[str] = mapped_column(String(20), default="RESTRICTIVE")
    effective_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="PLACEHOLDER")
    required_information: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class RuleHistoryRow(Base):
    __tablename__ = "rule_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[str] = mapped_column(String(40), index=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    change_type: Mapped[str] = mapped_column(String(20))  # CREATED / MODIFIED
    reason: Mapped[str] = mapped_column(Text, default="")
    before: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    after: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)


class FlightRow(Base):
    __tablename__ = "flights"
    id: Mapped[int] = mapped_column(primary_key=True)
    flight_number: Mapped[str] = mapped_column(String(12), index=True)
    flight_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    departure: Mapped[str] = mapped_column(String(4))
    destination: Mapped[str] = mapped_column(String(4))
    alternates: Mapped[list[Any]] = mapped_column(JSON, default=list)
    registration: Mapped[str] = mapped_column(String(12), default="")
    aircraft_type: Mapped[str] = mapped_column(String(10), default="")
    etd: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    eta: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    commander_name: Mapped[str] = mapped_column(String(80), default="")
    commander_category: Mapped[str] = mapped_column(String(40), default="")
    edto: Mapped[bool] = mapped_column(Boolean, default=False)
    edto_diversion_time_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    remarks: Mapped[str] = mapped_column(Text, default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    alternate_times_min: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})
    alternate_eta_windows: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})
    std: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sta: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    times_basis: Mapped[str] = mapped_column(String(10), default="ETD/ETA")
    takeoff_alternate: Mapped[str] = mapped_column(String(4), default="")
    takeoff_alternate_time_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    crew_cat23_qualified: Mapped[bool] = mapped_column(Boolean, default=False)
    captain_narrow_runway_trained: Mapped[bool] = mapped_column(Boolean, default=False)
    edto_alternates: Mapped[list[Any]] = mapped_column(JSON, default=list)
    fuel: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})
    fuel_tankering: Mapped[bool] = mapped_column(Boolean, default=False)
    edto_eep: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    edto_exp: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    edto_alternate_windows: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})
    edto_alternate_minima: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})
    planned_approaches: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})


class FlowFlightRow(Base):
    """A Dispatch Flow flight: everything the dispatcher entered + the latest result (reopen / edit)."""

    __tablename__ = "flow_flights"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    flight_number: Mapped[str] = mapped_column(String(12), default="")
    route: Mapped[str] = mapped_column(String(40), default="")
    std: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, info={"json": "object"})


class OperationalDataRow(Base):
    """Raw METAR/TAF/NOTAM text as entered or retrieved (always retained)."""

    __tablename__ = "operational_data"
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("assessments.id"), nullable=True)
    icao: Mapped[str] = mapped_column(String(4), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # METAR / TAF / NOTAM
    raw_text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(200))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class AssessmentRow(Base):
    __tablename__ = "assessments"
    id: Mapped[int] = mapped_column(primary_key=True)
    flight_id: Mapped[int] = mapped_column(ForeignKey("flights.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    overall_status: Mapped[str] = mapped_column(String(20))
    implemented_status: Mapped[str] = mapped_column(String(20))
    engine_version: Mapped[str] = mapped_column(String(40))
    uses_demo_content: Mapped[bool] = mapped_column(Boolean, default=True)
    rules_applied: Mapped[list[Any]] = mapped_column(JSON, default=list)
    issues: Mapped[list[Any]] = mapped_column(JSON, default=list)
    report_json: Mapped[str] = mapped_column(Text)
    report_html: Mapped[str] = mapped_column(Text)
    flight: Mapped[FlightRow] = relationship()


class OmaDocumentRow(Base):
    __tablename__ = "oma_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    revision: Mapped[str] = mapped_column(String(40), default="")
    effective_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    file_path: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64), default="")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(40), default="REGISTERED - NOT YET PROCESSED")
    notes: Mapped[str] = mapped_column(Text, default="")
    page_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class ApprovalListRow(Base):
    """An imported 'Authorized Airports' list for one aircraft type (OM-A 2.3.7.2)."""

    __tablename__ = "approval_lists"
    id: Mapped[int] = mapped_column(primary_key=True)
    aircraft_family: Mapped[str] = mapped_column(String(10), index=True)
    title: Mapped[str] = mapped_column(String(200))
    source_file: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    entry_count: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")


class AirportApprovalRow(Base):
    __tablename__ = "airport_approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("approval_lists.id"), index=True)
    aircraft_family: Mapped[str] = mapped_column(String(10), index=True)
    row_no: Mapped[int] = mapped_column(Integer)
    raw_icao: Mapped[str] = mapped_column(String(20), default="")
    raw_iata: Mapped[str] = mapped_column(String(20), default="")
    icao: Mapped[str] = mapped_column(String(4), index=True, default="")
    iata: Mapped[str] = mapped_column(String(3), default="")
    marking: Mapped[str] = mapped_column(String(40), default="")
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    issues: Mapped[list[Any]] = mapped_column(JSON, default=list)
    source_ref: Mapped[str] = mapped_column(String(100), default="")
    note: Mapped[str] = mapped_column(String(200), default="")


class OmaPageRow(Base):
    """Extracted text of one OM-A page, with the section and revision it belongs to."""

    __tablename__ = "oma_pages"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("oma_documents.id"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(300), default="")
    chapter_revision: Mapped[str] = mapped_column(String(20), default="")
    chapter_date: Mapped[str] = mapped_column(String(20), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    has_images: Mapped[bool] = mapped_column(Boolean, default=False)


class OmaSectionRow(Base):
    __tablename__ = "oma_sections"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("oma_documents.id"), index=True)
    level: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(30), default="")
    title: Mapped[str] = mapped_column(String(300))
    start_page: Mapped[int] = mapped_column(Integer)
    end_page: Mapped[int] = mapped_column(Integer)
