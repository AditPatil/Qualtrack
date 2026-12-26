from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, JSON, LargeBinary, MetaData, String, Text, UniqueConstraint
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class QualityTask(Base):
    __tablename__ = "qualtrack_shop_tasks"
    __table_args__ = (
        CheckConstraint("priority in ('early_failure', 'repetitive', 'safety')"),
        CheckConstraint("status in ('open', 'in_progress', 'completed')"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    inspection_id: Mapped[int | None] = mapped_column(ForeignKey("inspections.id"))
    part: Mapped[str] = mapped_column(String(255))
    sub_part: Mapped[str] = mapped_column(String(255))
    defect: Mapped[str] = mapped_column(String(500))
    notes: Mapped[str] = mapped_column(Text)
    origin_shop: Mapped[str] = mapped_column(String(30))
    shop: Mapped[str] = mapped_column(String(30), index=True)
    completed_shop: Mapped[str | None] = mapped_column(String(30))
    priority: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    match_key: Mapped[str] = mapped_column(String(1100), index=True)
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class TaskEvent(Base):
    __tablename__ = "qualtrack_shop_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_shop_tasks.id"), index=True)
    from_shop: Mapped[str | None] = mapped_column(String(30), index=True)
    to_shop: Mapped[str] = mapped_column(String(30))
    previous_status: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime]
    from_agencies: Mapped[list[str] | None] = mapped_column(JSON)
    to_agencies: Mapped[list[str] | None] = mapped_column(JSON)


class TaskAgency(Base):
    __tablename__ = "qualtrack_task_agencies"

    task_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_shop_tasks.id", ondelete="CASCADE"), primary_key=True)
    agency: Mapped[str] = mapped_column(String(100), primary_key=True, index=True)


class ImportedComplaint(Base):
    __tablename__ = "qualtrack_imported_complaints"

    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    source_file: Mapped[str] = mapped_column(String(255))
    source_sheet: Mapped[str] = mapped_column(String(31))
    source_row: Mapped[int]
    fields: Mapped[dict[str, str]] = mapped_column(JSON)
    complaint: Mapped[str] = mapped_column(Text)
    car_line: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    excel_priority: Mapped[str | None] = mapped_column(String(20))
    aggregate: Mapped[str] = mapped_column(Text)
    escalation_date: Mapped[str] = mapped_column(Text)
    escalated_on: Mapped[date | None] = mapped_column(index=True)
    mileage_km: Mapped[float | None]
    vehicle_age_days: Mapped[int | None]
    vin: Mapped[str | None] = mapped_column(String(64), index=True)
    external_id: Mapped[str | None] = mapped_column(String(255), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("qualtrack_shop_tasks.id"), unique=True)


class ComplaintVehiclePosition(Base):
    __tablename__ = "qualtrack_complaint_vehicle_positions"

    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("qualtrack_imported_complaints.id", ondelete="CASCADE"), primary_key=True
    )
    vehicle_model: Mapped[str | None] = mapped_column(String(80))
    defect_position: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    marked_image_data: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    version: Mapped[int] = mapped_column(default=1)

    __mapper_args__ = {"version_id_col": version}


class ComplaintWorkbook(Base):
    __tablename__ = "qualtrack_workbooks"

    id: Mapped[int] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    contents: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    uploaded_at: Mapped[datetime]


class ComplaintImport(Base):
    __tablename__ = "qualtrack_import_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    workbook_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_workbooks.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    parser_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    counts: Mapped[dict[str, int] | None] = mapped_column(JSON(none_as_null=True))
    error: Mapped[str | None] = mapped_column(Text)
    reused_run_id: Mapped[int | None] = mapped_column(ForeignKey("qualtrack_import_runs.id"))
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class ComplaintSourceRow(Base):
    __tablename__ = "qualtrack_complaint_source_rows"
    __table_args__ = (UniqueConstraint("run_id", "sheet", "row_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_import_runs.id"))
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("qualtrack_imported_complaints.id"), index=True)
    sheet: Mapped[str] = mapped_column(String(31))
    row_number: Mapped[int]
    fields: Mapped[dict[str, str]] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    outcome: Mapped[str] = mapped_column(String(20), index=True)
    candidate_ids: Mapped[list[int]] = mapped_column(JSON)
    review_note: Mapped[str | None] = mapped_column(Text)



class ComplaintOnePager(Base):
    __tablename__ = "qualtrack_one_pagers"

    complaint_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_imported_complaints.id"), primary_key=True)
    overrides: Mapped[dict[str, str]] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime]


class ComplaintShopWork(Base):
    __tablename__ = "qualtrack_complaint_shop_work"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), unique=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_imported_complaints.id"), index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_shop_tasks.id"))
    shop: Mapped[str] = mapped_column(String(30))
    author: Mapped[str] = mapped_column(String(120), default="")
    changes: Mapped[dict[str, str]] = mapped_column(JSON)
    previous_values: Mapped[dict[str, str]] = mapped_column(JSON)
    selected_photo_ids: Mapped[list[int]] = mapped_column(JSON)
    created_at: Mapped[datetime]


class ComplaintOnePagerPhoto(Base):
    __tablename__ = "qualtrack_one_pager_photos"
    __table_args__ = (CheckConstraint("category in ('complaint', 'plant_action')"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("qualtrack_imported_complaints.id"), index=True)
    category: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(255))
    width: Mapped[int]
    height: Mapped[int]
    image: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    work_id: Mapped[int | None] = mapped_column(ForeignKey("qualtrack_complaint_shop_work.id"), index=True)
    caption: Mapped[str] = mapped_column(Text, default="", server_default="")
    stage: Mapped[str] = mapped_column(String(12), default="other", server_default="other")
    included: Mapped[bool] = mapped_column(default=True, server_default="1")


def import_legacy_tasks(connection):
    connection.exec_driver_sql("""
        INSERT INTO qualtrack_shop_tasks (
            id, inspection_id, part, sub_part, defect, notes, origin_shop, shop,
            completed_shop, priority, status, match_key, version, created_at, updated_at
        )
        SELECT t.id, t.inspection_id, i.part, i.sub_part, i.defect, i.resolution,
               COALESCE((
                   SELECT json_extract(e.current, '$.shop') FROM qualtrack_task_events e
                   WHERE e.task_id = t.id ORDER BY e.id LIMIT 1
               ), t.shop), t.shop, t.completed_shop, t.priority, t.status,
               t.match_key, t.version, t.created_at, t.updated_at
        FROM qualtrack_tasks t JOIN inspections i ON i.id = t.inspection_id
    """)
    connection.exec_driver_sql("""
        INSERT INTO qualtrack_shop_events (
            id, task_id, from_shop, to_shop, previous_status, status, created_at
        )
        SELECT e.id, e.task_id, json_extract(e.previous, '$.shop'), json_extract(e.current, '$.shop'),
               json_extract(e.previous, '$.status'), json_extract(e.current, '$.status'), e.created_at
        FROM qualtrack_task_events e JOIN qualtrack_shop_tasks t ON t.id = e.task_id
    """)


def allow_unclassified_tasks(connection, inspector):
    table = QualityTask.__table__
    if any(column["name"] == "priority" and column["nullable"] for column in inspector.get_columns(table.name)):
        return

    # SQLite requires a table copy to change a column's nullability.
    metadata = MetaData()
    for foreign_key in table.foreign_keys:
        foreign_key.column.table.to_metadata(metadata)
    replacement = table.to_metadata(metadata, name="qualtrack_shop_tasks_upgrade")
    connection.execute(CreateTable(replacement))
    columns = ", ".join(column.name for column in table.columns)
    connection.exec_driver_sql(f"INSERT INTO {replacement.name} ({columns}) SELECT {columns} FROM {table.name}")
    connection.exec_driver_sql(f"DROP TABLE {table.name}")
    connection.exec_driver_sql(f"ALTER TABLE {replacement.name} RENAME TO {table.name}")
    for index in table.indexes:
        connection.execute(CreateIndex(index))
    for child in (TaskEvent, ImportedComplaint):
        if connection.exec_driver_sql(f"PRAGMA foreign_key_check({child.__tablename__})").first():
            raise RuntimeError(f"Invalid task reference in {child.__tablename__}")
