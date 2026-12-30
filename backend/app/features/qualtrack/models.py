"""Operational schema. Original input lives only in source_records."""
from datetime import date, datetime

from sqlalchemy import (
    Boolean, CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, JSON,
    UniqueConstraint, func, select,
)
from sqlalchemy.orm import Mapped, column_property, contains_eager, mapped_column, relationship, with_expression

from app.database.models import Agency, Aggregate, CarLine, Dealership, FailureMode, Reason, Shop, Vehicle, VehicleModel
from app.database.session import Base
from app.features.qualtrack.intake.parser import normalized


class ComplaintWorkbook(Base):
    __tablename__ = "workbooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(unique=True)
    filename: Mapped[str]
    contents: Mapped[bytes] = mapped_column(deferred=True)
    uploaded_at: Mapped[datetime]


class ComplaintImport(Base):
    __tablename__ = "import_runs"
    __table_args__ = (
        CheckConstraint("status in ('processing','completed','duplicate','failed')"),
        CheckConstraint("(status = 'duplicate') = (reused_run_id IS NOT NULL)"),
        CheckConstraint("reused_run_id <> id"),
        Index("ix_runs_reuse", "workbook_id", "parser_version", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    workbook_id: Mapped[int] = mapped_column(ForeignKey("workbooks.id"))
    filename: Mapped[str]
    parser_version: Mapped[str]
    status: Mapped[str]
    counts: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    error: Mapped[str | None]
    reused_run_id: Mapped[int | None] = mapped_column(ForeignKey("import_runs.id"))
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class ReviewCandidate(Base):
    __tablename__ = "review_candidates"
    source_id: Mapped[int] = mapped_column(ForeignKey("source_records.id", ondelete="CASCADE"), primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), primary_key=True, index=True)


class ComplaintSourceRow(Base):
    __tablename__ = "source_records"
    __table_args__ = (
        UniqueConstraint("run_id", "sheet", "row_number"),
        UniqueConstraint("complaint_id", "current_revision"),
        UniqueConstraint("fingerprint", "current_revision"),
        CheckConstraint("current_revision IS NULL OR (current_revision AND complaint_id IS NOT NULL)"),
        CheckConstraint("outcome in ('imported','updated','duplicates','review','skipped','resolved','manual')"),
        CheckConstraint("(outcome in ('review','skipped')) = (complaint_id IS NULL)"),
        CheckConstraint("(outcome = 'manual' AND run_id IS NULL AND row_number IS NULL AND sheet IS NULL)"
                        " OR (outcome <> 'manual' AND run_id IS NOT NULL AND row_number IS NOT NULL"
                        " AND row_number > 0 AND sheet IS NOT NULL)"),
        Index("ix_source_review", "outcome", "fingerprint"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("import_runs.id"))
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id"))
    sheet: Mapped[str | None]
    row_number: Mapped[int | None]
    fields: Mapped[dict] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(index=True)
    outcome: Mapped[str]
    current_revision: Mapped[bool | None]
    review_note: Mapped[str | None]
    run: Mapped[ComplaintImport | None] = relationship(lazy="joined")
    candidates: Mapped[list[ReviewCandidate]] = relationship(order_by=ReviewCandidate.complaint_id)

    @property
    def candidate_ids(self):
        return [item.complaint_id for item in self.candidates]


class Classification(Base):
    __tablename__ = "complaint_classifications"
    __table_args__ = (
        CheckConstraint("new_known in ('new','known')"),
        CheckConstraint("asd in ('assembly','supplier','design','a/s','a/d','s/d','a/s/d')"),
        CheckConstraint("raybg in ('r','a','y','b','g')"),
        CheckConstraint("software in ('software','non-software')"),
        CheckConstraint("mce in ('pre-mce','mce')"),
        CheckConstraint("warranty in ('out','within')"),
    )
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    failure_mode_id: Mapped[int | None] = mapped_column(ForeignKey("failure_modes.id"), index=True)
    mode: Mapped[FailureMode | None] = relationship(lazy="joined")
    new_known: Mapped[str | None]
    asd: Mapped[str | None]
    raybg: Mapped[str | None]
    software: Mapped[str | None]
    mce: Mapped[str | None]
    warranty: Mapped[str | None]

    @property
    def failure_mode(self):
        return self.mode.name if self.mode else None


class Investigation(Base):
    """Imported observations and manually maintained findings have distinct authorship."""
    __tablename__ = "investigations"
    __table_args__ = (
        CheckConstraint("origin in ('tracker','shop')"),
        CheckConstraint("NOT failure_mode_cleared OR failure_mode_id IS NULL"),
    )
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    origin: Mapped[str] = mapped_column(primary_key=True)
    background: Mapped[str | None]
    dealer_observations: Mapped[str | None]
    dealer_action: Mapped[str | None]
    operation_feedback: Mapped[str | None]
    vehicle_action: Mapped[str | None]
    plant_action: Mapped[str | None]
    planned_action: Mapped[str | None]
    failure_mode_id: Mapped[int | None] = mapped_column(ForeignKey("failure_modes.id"), index=True)
    mode: Mapped[FailureMode | None] = relationship(lazy="joined")
    failure_mode_cleared: Mapped[bool] = mapped_column(Boolean(create_constraint=True), default=False)
    root_cause: Mapped[str | None]
    ica: Mapped[str | None]
    pca: Mapped[str | None]
    remarks: Mapped[str | None]
    ica_date: Mapped[date | None]
    pca_date: Mapped[date | None]
    plant_response: Mapped[date | None]
    vehicle_reported: Mapped[date | None]
    delivered: Mapped[date | None]
    closed: Mapped[date | None]

    @property
    def failure_mode(self):
        return "" if self.failure_mode_cleared else (self.mode.name if self.mode else None)


class QualityTask(Base):
    __tablename__ = "shop_tasks"
    __table_args__ = (
        CheckConstraint("status in ('open','in_progress','completed')"),
        CheckConstraint("version > 0"),
        Index("ix_tasks_queue", "shop_id", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), unique=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"))
    shop_record: Mapped[Shop] = relationship(lazy="joined")
    status: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    events: Mapped[list["TaskEvent"]] = relationship()

    @property
    def shop(self):
        return self.shop_record.code


class TaskEvent(Base):
    __tablename__ = "task_events"
    __table_args__ = (
        CheckConstraint("status in ('open','in_progress','completed')"),
        CheckConstraint("previous_status in ('open','in_progress','completed')"),
        Index("ix_event_history", "task_id", "id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("shop_tasks.id"))
    from_shop_id: Mapped[int | None] = mapped_column(ForeignKey("shops.id"), index=True)
    to_shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    from_shop_record: Mapped[Shop | None] = relationship(foreign_keys=[from_shop_id], lazy="joined")
    to_shop_record: Mapped[Shop] = relationship(foreign_keys=[to_shop_id], lazy="joined")
    previous_status: Mapped[str | None]
    status: Mapped[str]
    created_at: Mapped[datetime]

    @property
    def from_shop(self):
        return self.from_shop_record.code if self.from_shop_record else None

    @property
    def to_shop(self):
        return self.to_shop_record.code


class TaskAgency(Base):
    __tablename__ = "task_agencies"
    task_id: Mapped[int] = mapped_column(ForeignKey("shop_tasks.id", ondelete="CASCADE"), primary_key=True)
    agency_id: Mapped[int] = mapped_column(ForeignKey("agencies.id"), primary_key=True, index=True)
    agency: Mapped[Agency] = relationship()
    task: Mapped[QualityTask] = relationship()


class Complaint(Base):
    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint("mileage_km >= 0"),
        CheckConstraint("vehicle_age_days >= 0"),
        CheckConstraint("length(trim(complaint)) > 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id"), index=True)
    # Only populated after accepting a conflicting source observation.
    model_exception_id: Mapped[int | None] = mapped_column(ForeignKey("vehicle_models.id"), index=True)
    car_line_id: Mapped[int | None] = mapped_column(ForeignKey("car_lines.id"), index=True)
    aggregate_id: Mapped[int | None] = mapped_column(ForeignKey("aggregates.id"), index=True)
    reason_id: Mapped[int | None] = mapped_column(ForeignKey("administrative_reasons.id"), index=True)
    dealership_id: Mapped[int | None] = mapped_column(ForeignKey("dealerships.id"), index=True)
    complaint: Mapped[str]
    escalated_on: Mapped[date | None] = mapped_column(index=True)
    mileage_km: Mapped[float | None]
    vehicle_age_days: Mapped[int | None]
    external_id: Mapped[str | None] = mapped_column(index=True)
    vehicle: Mapped[Vehicle] = relationship(lazy="joined")
    exception_model: Mapped[VehicleModel | None] = relationship(lazy="joined")
    line: Mapped[CarLine | None] = relationship(lazy="joined")
    aggregate_record: Mapped[Aggregate | None] = relationship(lazy="joined")
    administrative_reason: Mapped[Reason | None] = relationship(lazy="joined")
    dealership: Mapped[Dealership | None] = relationship(lazy="joined")
    classification: Mapped[Classification] = relationship(lazy="joined")
    task: Mapped[QualityTask | None] = relationship(lazy="joined")
    source: Mapped[ComplaintSourceRow] = relationship(
        primaryjoin="and_(Complaint.id == ComplaintSourceRow.complaint_id, ComplaintSourceRow.current_revision == True)",
        viewonly=True, lazy="joined",
    )
    tracker: Mapped[Investigation] = relationship(
        primaryjoin="and_(Complaint.id == Investigation.complaint_id, Investigation.origin == 'tracker')",
        lazy="joined",
    )
    findings: Mapped[Investigation | None] = relationship(
        primaryjoin="and_(Complaint.id == Investigation.complaint_id, Investigation.origin == 'shop')",
        overlaps="tracker", lazy="joined",
    )
    excel_priority = column_property(select(Reason.priority).where(Reason.id == reason_id)
                                     .correlate_except(Reason).scalar_subquery())

    @property
    def task_id(self):
        return self.task.id if self.task else None

    @property
    def vin(self):
        return self.vehicle.vin

    @property
    def model(self):
        model = self.exception_model or self.vehicle.model
        return model.name if model else ""

    @property
    def car_line(self):
        return self.line.name if self.line else None

    @property
    def aggregate(self):
        return self.aggregate_record.name if self.aggregate_record else None

    @property
    def reason(self):
        return self.administrative_reason.description if self.administrative_reason else None

    @property
    def fields(self):
        return self.source.fields

    @property
    def fingerprint(self):
        return self.source.fingerprint

    @property
    def source_file(self):
        return self.source.run.filename if self.source.run else "Manual entry"

    @property
    def source_sheet(self):
        return self.source.sheet or ""

    @property
    def source_row(self):
        return self.source.row_number

    @property
    def escalation_date(self):
        # Preserve original display formatting even for an unparseable date.
        if "Escalation date" in self.fields:
            return self.fields["Escalation date"]
        return next((value for key, value in self.fields.items() if normalized(key) == "escalation date"),
                    self.escalated_on.isoformat() if self.escalated_on else "")

    def finding(self, key):
        value = getattr(self.findings, key, None)
        if value is not None:
            return value
        if key == "failure_mode":
            return self.classification.failure_mode
        return getattr(self.tracker, key)


MODEL_ID = func.coalesce(Complaint.model_exception_id, Vehicle.model_id)
MODEL = func.coalesce(VehicleModel.name, "")


def complaint_query(*columns):
    statement = (select(*columns).select_from(Complaint)
                 .join(Complaint.vehicle)
                 .outerjoin(VehicleModel, VehicleModel.id == MODEL_ID)
                 .outerjoin(Complaint.line)
                 .outerjoin(Complaint.aggregate_record)
                 .outerjoin(Complaint.administrative_reason)
                 .outerjoin(Complaint.task)
                 .outerjoin(Shop, Shop.id == QualityTask.shop_id))
    if any(column is Complaint for column in columns):
        statement = statement.options(contains_eager(Complaint.vehicle), contains_eager(Complaint.task).contains_eager(QualityTask.shop_record),
                                      contains_eager(Complaint.line), contains_eager(Complaint.aggregate_record),
                                      contains_eager(Complaint.administrative_reason), with_expression(Complaint.excel_priority, Reason.priority))
    return statement


class ComplaintVehiclePosition(Base):
    __tablename__ = "vehicle_marks"
    __table_args__ = (CheckConstraint("version > 0"),)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), primary_key=True)
    vehicle_model: Mapped[str | None]
    defect_position: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    marked_image_data: Mapped[bytes | None] = mapped_column(deferred=True)
    version: Mapped[int] = mapped_column(default=1)
    __mapper_args__ = {"version_id_col": version}


class ComplaintOnePager(Base):
    __tablename__ = "one_pagers"
    __table_args__ = (CheckConstraint("version > 0"),)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), primary_key=True)
    overrides: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime]


class ComplaintShopWork(Base):
    __tablename__ = "shop_work"
    complaint_id: Mapped[int] = mapped_column(ForeignKey("shop_tasks.complaint_id"), primary_key=True)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    request_id: Mapped[str] = mapped_column(unique=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    shop_record: Mapped[Shop] = relationship(lazy="joined")
    author: Mapped[str]
    changes: Mapped[dict] = mapped_column(JSON)
    previous_values: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime]
    task: Mapped[QualityTask] = relationship(lazy="joined")
    selections: Mapped[list["PhotoSelection"]] = relationship(lazy="selectin")

    @property
    def shop(self):
        return self.shop_record.code


class ComplaintOnePagerPhoto(Base):
    __tablename__ = "photos"
    __table_args__ = (
        ForeignKeyConstraint(["complaint_id", "work_id"], ["shop_work.complaint_id", "shop_work.id"]),
        CheckConstraint("category in ('complaint','plant_action')"),
        CheckConstraint("work_id IS NULL OR category = 'plant_action'"),
        CheckConstraint("stage in ('before','after','other')"),
        CheckConstraint("width > 0 AND height > 0"),
    )
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), primary_key=True)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    category: Mapped[str]
    filename: Mapped[str]
    width: Mapped[int]
    height: Mapped[int]
    image: Mapped[bytes] = mapped_column(deferred=True)
    work_id: Mapped[int | None]
    caption: Mapped[str] = mapped_column(default="")
    stage: Mapped[str] = mapped_column(default="other")
    included: Mapped[bool] = mapped_column(Boolean(create_constraint=True), default=True)


class PhotoSelection(Base):
    __tablename__ = "photo_selections"
    __table_args__ = (
        ForeignKeyConstraint(["complaint_id", "work_id"], ["shop_work.complaint_id", "shop_work.id"]),
        ForeignKeyConstraint(["complaint_id", "photo_id"], ["photos.complaint_id", "photos.id"]),
    )
    complaint_id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(primary_key=True)
    photo_id: Mapped[int] = mapped_column(primary_key=True)
