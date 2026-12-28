from datetime import date
from io import BytesIO
from uuid import UUID
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy import case, func, select, text, update
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.features.qualtrack.tasks import Database, LEGACY_SHOPS, PRIORITIES, PRIORITIES_ORDER, SHOPS, STATUSES
from app.features.qualtrack.tasks import ActiveShop, Priority, ShopTaskInput, add_task, now, require_enabled
from app.features.qualtrack.intake.parser import MAX_UPLOAD_BYTES, car_line_shop, normalized, row_fingerprint, typed_fields
from app.features.qualtrack.filters import ComplaintTextFilters, complaint_text_conditions
from app.features.qualtrack.insights import InsightFilters, complaint_insights, insight_conditions, report_insights
from app.features.qualtrack.advanced_insights import advanced_analysis
from app.features.qualtrack.vehicle_history import vehicle_history, vehicle_summaries
from app.features.qualtrack.models import (
    ComplaintImport, ComplaintSourceRow, ComplaintVehiclePosition, ComplaintWorkbook, ImportedComplaint, QualityTask,
)
from app.shared.vehicles.positions import InspectionPosition, MAX_PREVIEW_LENGTH, matching_vehicle_model, position_values
from app.features.qualtrack.intake.workbooks import resolve_review, upload_tracker

router = APIRouter(prefix="/api/qualtrack")
PAGE_SIZE = 25
ComplaintView = Literal["unassigned", "assigned", "all"]


@router.post("/complaints/import", status_code=201, dependencies=[Depends(require_enabled)])
def upload_complaints(db: Database, file: UploadFile):
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(422, "Choose an Excel .xlsx file.")
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "The Excel file exceeds the 16 MB upload limit.")
    return upload_tracker(db, filename[:255], data, route_complaints, refresh_task)


def complaint_statement(view):
    rank = case(PRIORITIES_ORDER, value=ImportedComplaint.excel_priority, else_=len(PRIORITIES_ORDER))
    source = (
        select(func.max(ComplaintSourceRow.id))
        .where(ComplaintSourceRow.complaint_id == ImportedComplaint.id,
               ComplaintSourceRow.fingerprint == ImportedComplaint.fingerprint)
        .correlate(ImportedComplaint).scalar_subquery()
    )
    statement = (
        select(ImportedComplaint, QualityTask.shop, QualityTask.status, ComplaintImport.workbook_id,
               ComplaintImport.filename, ComplaintSourceRow.sheet, ComplaintSourceRow.row_number)
        .outerjoin(QualityTask, ImportedComplaint.task_id == QualityTask.id)
        .outerjoin(ComplaintSourceRow, ComplaintSourceRow.id == source)
        .outerjoin(ComplaintImport, ComplaintImport.id == ComplaintSourceRow.run_id)
    )
    if view == "unassigned":
        statement = statement.where(ImportedComplaint.task_id.is_(None))
    if view == "assigned":
        statement = statement.where(ImportedComplaint.task_id.is_not(None))
    return statement.order_by(rank, ImportedComplaint.id.desc())


@router.get("/insights", dependencies=[Depends(require_enabled)])
def insights(db: Database, filters: Annotated[InsightFilters, Query()]):
    return complaint_insights(db, filters)


@router.get("/insights/report", dependencies=[Depends(require_enabled)])
def insights_report(db: Database, filters: Annotated[InsightFilters, Query()]):
    report = report_insights(db, filters)
    report["advanced"], _ = advanced_analysis(db, filters, report["months"])
    return report


class ComplaintFilters(InsightFilters, ComplaintTextFilters):
    view: ComplaintView = "all"
    p2_metric: Literal["failure_modes", "failure_waterfall", "new_known", "asd", "raybg", "mce", "warranty", "mode"] | None = None
    p2_bucket: str = Field(default="", max_length=64)
    p2_period: str = Field(default="", max_length=32)


class ComplaintPageFilters(ComplaintFilters):
    offset: int = Field(default=0, ge=0)


def filtered_complaints(db, filters):
    # Waterfall bars can refer to earlier FYs outside the selected start date.
    query_scope = filters.model_copy(update={"date_from": None, "month": None}) if filters.p2_metric == "failure_waterfall" else filters
    statement = complaint_statement(filters.view).where(*insight_conditions(query_scope), *complaint_text_conditions(filters))
    if filters.p2_metric:
        scope = InsightFilters.model_validate(filters.model_dump())
        _, selections = advanced_analysis(db, scope)
        ids = selections.get((filters.p2_metric, filters.p2_bucket, filters.p2_period), set())
        statement = statement.where(ImportedComplaint.id.in_(sorted(ids)))
    return statement


def public_complaint(complaint, shop, status, workbook_id=None, filename=None, sheet=None, row_number=None):
    return {
        "id": complaint.id, "task_id": complaint.task_id, "shop": shop, "priority": complaint.excel_priority, "vin": complaint.vin,
        "status": status, "complaint": complaint.complaint, "car_line": complaint.car_line,
        "model": complaint.model, "reason": complaint.reason, "aggregate": complaint.aggregate,
        "escalation_date": complaint.escalation_date, "mileage_km": complaint.mileage_km,
        "vehicle_age_days": complaint.vehicle_age_days, "source_file": filename or complaint.source_file,
        "source_sheet": sheet or complaint.source_sheet, "source_row": row_number or complaint.source_row or None,
        "fields": complaint.fields, "workbook_id": workbook_id,
    }


@router.get("/complaints", dependencies=[Depends(require_enabled)])
def list_complaints(db: Database, filters: Annotated[ComplaintPageFilters, Query()]):
    statement = filtered_complaints(db, filters)
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = db.execute(statement.offset(filters.offset).limit(PAGE_SIZE)).all()
    summaries = vehicle_summaries(db, [row[0].vin for row in rows])
    return {
        "total": total, "limit": PAGE_SIZE,
        "items": [{**public_complaint(*row), "vehicle_history": summaries.get(row[0].vin)} for row in rows],
    }


class ManualIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    shop: ActiveShop
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    complaint: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]
    aggregate: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] = ""
    priority: Priority | None = None
    escalation_date: date
    mileage_km: float | None = Field(default=None, ge=0, le=1e12)
    vehicle_age_days: int | None = Field(default=None, ge=0, le=1e6)


@router.post("/complaints", status_code=201, dependencies=[Depends(require_enabled)])
def create_manual_issue(payload: ManualIssueInput, db: Database):
    # A stable request identifier also survives Excel export and re-import.
    external_id = "Manual-" + str(payload.request_id)
    reason = PRIORITIES.get(payload.priority, "")
    fields = {
        "Complaint ID": external_id,
        "Car line": SHOPS[payload.shop],
        "Model": payload.model,
        "Administrative Reason": reason,
        "VOC": payload.complaint,
        "Aggregate": payload.aggregate,
        "Escalation date": payload.escalation_date.isoformat(),
    }
    if payload.mileage_km is not None:
        fields["KMS"] = str(payload.mileage_km)
    if payload.vehicle_age_days is not None:
        fields["Days"] = str(payload.vehicle_age_days)
    fingerprint = row_fingerprint({normalized(key): value for key, value in fields.items()})

    # Serialize request retries with complaint imports and task creation.
    db.execute(text("BEGIN IMMEDIATE"))
    existing = db.scalar(select(ImportedComplaint).where(ImportedComplaint.external_id == external_id))
    if existing is not None:
        if existing.fingerprint != fingerprint or existing.excel_priority != payload.priority:
            raise HTTPException(409, "This issue was already saved with different details. Open a new issue to continue.")
        task = db.get(QualityTask, existing.task_id)
        return public_complaint(existing, task.shop if task else None, task.status if task else None)

    complaint = ImportedComplaint(
        fingerprint=fingerprint, source_file="Manual entry", source_sheet="", source_row=0,
        fields=fields, complaint=payload.complaint, car_line=fields["Car line"],
        model=payload.model, reason=reason, excel_priority=payload.priority,
        aggregate=payload.aggregate, escalation_date=fields["Escalation date"], **typed_fields(fields),
    )
    db.add(complaint)
    db.flush()
    task = add_task(complaint_task(complaint, payload.shop), db)
    complaint.task_id = task.id
    db.commit()
    return public_complaint(complaint, task.shop, task.status)


def sync_imported_task_priorities(db: Session):
    excel_priority = (
        select(ImportedComplaint.excel_priority).where(ImportedComplaint.task_id == QualityTask.id).scalar_subquery()
    )
    linked_task_ids = select(ImportedComplaint.task_id).where(ImportedComplaint.task_id.is_not(None))
    db.execute(
        update(QualityTask)
        .where(QualityTask.id.in_(linked_task_ids), QualityTask.priority.is_distinct_from(excel_priority))
        .values(priority=excel_priority, version=QualityTask.version + 1)
    )


def route_complaints(db: Session, complaint_ids: list[int] | None = None):
    statement = select(ImportedComplaint).where(ImportedComplaint.task_id.is_(None))
    if complaint_ids is not None:
        statement = statement.where(ImportedComplaint.id.in_(complaint_ids))
    assigned = 0
    for complaint in db.scalars(statement).all():
        shop = car_line_shop(complaint.car_line)
        if shop is None:
            continue
        task = add_task(complaint_task(complaint, shop), db)
        complaint.task_id = task.id
        assigned += 1
    db.flush()
    return assigned


def task_content(complaint):
    vehicle = complaint.model or complaint.car_line
    source = "Manual issue" if not complaint.source_row else "Excel complaint"
    context = [f"{source} #{complaint.id}"]
    if len(complaint.complaint) > 500:
        context.append(f"Full complaint: {complaint.complaint}")
    context.extend(f"{key}: {value}" for key, value in (
        ("Vehicle", vehicle), ("Escalation date", complaint.escalation_date),
    ) if value)
    context.extend(f"{key}: {value}" for key, value in complaint.fields.items()
                   if normalized(key) in {"action taken on veh", "plant action", "action taken"} and value)
    return {"part": (complaint.aggregate or vehicle or "Escalated complaint")[:255],
            "defect": complaint.complaint[:500], "notes": "\n\n".join(context)[:12000]}


def complaint_task(complaint, shop):
    return ShopTaskInput(shop=shop, priority=complaint.excel_priority, **task_content(complaint))


def refresh_task(db, complaint):
    if complaint.task_id is None:
        return
    task = db.get(QualityTask, complaint.task_id)
    values = {**task_content(complaint), "priority": complaint.excel_priority}
    if any(getattr(task, key) != value for key, value in values.items()):
        for key, value in values.items():
            setattr(task, key, value)
        task.version += 1
        task.updated_at = now()


@router.get("/complaints/imports", dependencies=[Depends(require_enabled)])
def list_imports(db: Database):
    runs = db.scalars(select(ComplaintImport).order_by(ComplaintImport.id.desc()).limit(20))
    return [{"id": run.id, "workbook_id": run.workbook_id, "filename": run.filename, "status": run.status,
             "started_at": run.started_at, "counts": run.counts, "error": run.error,
             "reused_run_id": run.reused_run_id} for run in runs]


@router.get("/complaints/workbooks/{workbook_id}", dependencies=[Depends(require_enabled)])
def download_workbook(workbook_id: int, db: Database):
    workbook = db.get(ComplaintWorkbook, workbook_id)
    if workbook is None:
        raise HTTPException(404, "Workbook was not found.")
    return spreadsheet_response(workbook.contents, workbook.filename)


@router.get("/complaints/review", dependencies=[Depends(require_enabled)])
def list_review(db: Database, offset: Annotated[int, Query(ge=0)] = 0):
    pending = (select(func.min(ComplaintSourceRow.id).label("id"))
               .where(ComplaintSourceRow.outcome == "review").group_by(ComplaintSourceRow.fingerprint).subquery())
    total = db.scalar(select(func.count()).select_from(pending))
    rows = db.execute(select(ComplaintSourceRow, ComplaintImport.filename)
                      .join(pending, ComplaintSourceRow.id == pending.c.id)
                      .join(ComplaintImport, ComplaintImport.id == ComplaintSourceRow.run_id)
                      .order_by(ComplaintSourceRow.id.desc()).offset(offset).limit(PAGE_SIZE)).all()
    candidate_ids = {candidate for row, _ in rows for candidate in row.candidate_ids}
    candidates = {item.id: item for item in db.scalars(
        select(ImportedComplaint).where(ImportedComplaint.id.in_(candidate_ids))
    )}
    return {"total": total, "limit": PAGE_SIZE, "items": [
        {"id": row.id, "filename": filename, "sheet": row.sheet, "row_number": row.row_number,
         "reason": row.review_note, "fields": row.fields,
         "candidates": [{"id": item.id, "fingerprint": item.fingerprint, "complaint": item.complaint,
                         "fields": item.fields, "car_line": item.car_line, "escalation_date": item.escalation_date}
                        for candidate in row.candidate_ids if (item := candidates.get(candidate))]}
        for row, filename in rows
    ]}


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["update", "keep_separate"]
    complaint_id: int | None = None
    expected_fingerprint: str | None = None

    @model_validator(mode="after")
    def check_target(self):
        has_target = self.complaint_id is not None or self.expected_fingerprint is not None
        if self.action == "update" and (self.complaint_id is None or not self.expected_fingerprint):
            raise ValueError("Select the existing complaint to update.")
        if self.action == "keep_separate" and has_target:
            raise ValueError("A separate complaint cannot have an existing target.")
        return self


@router.post("/complaints/review/{row_id}", dependencies=[Depends(require_enabled)])
def review_complaint(row_id: int, decision: ReviewDecision, db: Database):
    return resolve_review(db, row_id, decision.complaint_id, decision.expected_fingerprint,
                          refresh_task, route_complaints)


def spreadsheet_response(contents, filename):
    return Response(contents, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"})


@router.get("/complaints/export.xlsx", dependencies=[Depends(require_enabled)])
def export_complaints(db: Database, filters: Annotated[ComplaintFilters, Query()]):
    rows = db.execute(filtered_complaints(db, filters)).all()
    columns = {"car line": "Car line", "model": "Model", "administrative reason": "Administrative Reason", "voc": "VOC"}
    for complaint, *_ in rows:
        for header in complaint.fields:
            key = normalized(header)
            if key and not key.startswith("qualtrack "):
                columns.setdefault(key, header)
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Complaints")
    sheet.freeze_panes = "A2"
    sheet.append([*columns.values(), "QualTrack Complaint ID", "QualTrack Shop", "QualTrack Priority",
                  "QualTrack Status", "QualTrack Source File", "QualTrack Source Sheet", "QualTrack Source Row"])
    for complaint, shop, status, _, filename, source_sheet, row_number in rows:
        raw = {normalized(header): value for header, value in complaint.fields.items()}
        for key, value in (("car line", complaint.car_line), ("model", complaint.model),
                           ("administrative reason", complaint.reason), ("voc", complaint.complaint)):
            if not raw.get(key):
                raw[key] = value
        values = [raw.get(key, "") for key in columns]
        values.extend([complaint.id, (SHOPS | LEGACY_SHOPS).get(shop, ""),
                       PRIORITIES.get(complaint.excel_priority, ""), STATUSES.get(status, ""),
                       filename or complaint.source_file, source_sheet or complaint.source_sheet,
                       row_number or complaint.source_row or None])
        cells = []
        for value in values:
            cell = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value)
            if isinstance(value, str):
                cell.data_type = "s"
            cells.append(cell)
        sheet.append(cells)
    stream = BytesIO()
    workbook.save(stream)
    return spreadsheet_response(stream.getvalue(), "qualtrack-complaints.xlsx")



class ComplaintVehicleEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=0)
    vehicle_model: Annotated[str, StringConstraints(max_length=80)] | None = None
    defect_position: InspectionPosition | None = None
    position_preview: Annotated[str, StringConstraints(max_length=MAX_PREVIEW_LENGTH)] | None = None


def existing_complaint(db, complaint_id):
    complaint = db.get(ImportedComplaint, complaint_id)
    if complaint is None:
        raise HTTPException(404, "Complaint was not found.")
    return complaint


@router.get("/complaints/{complaint_id}", dependencies=[Depends(require_enabled)])
def get_complaint(complaint_id: int, db: Database):
    row = db.execute(
        complaint_statement("all").where(ImportedComplaint.id == complaint_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Complaint was not found.")
    return {**public_complaint(*row), "vehicle_history": vehicle_summaries(db, [row[0].vin]).get(row[0].vin)}


@router.get("/complaints/{complaint_id}/vehicle-history", dependencies=[Depends(require_enabled)])
def complaint_vehicle_history(complaint_id: int, db: Database):
    complaint = existing_complaint(db, complaint_id)
    if not complaint.vin:
        raise HTTPException(422, "This complaint has no recorded VIN.")
    return vehicle_history(db, complaint.vin)


def complaint_vehicle_model(complaint):
    return matching_vehicle_model(complaint.model or complaint.car_line or "")


def public_vehicle_position(complaint, row):
    model = complaint_vehicle_model(complaint)
    position = row.defect_position if row and model and row.vehicle_model == model else None
    return {
        "version": row.version if row else 0,
        "vehicle_model": model,
        "vehicle_name": complaint.model or complaint.car_line,
        "defect_position": position,
        "position_model_url": (
            f"/api/inspections/vehicles/{row.vehicle_model}/models/{position['version']}"
            if position and position.get("kind") == "3d" else None
        ),
        "marked_image_url": (
            f"/api/qualtrack/complaints/{complaint.id}/vehicle-position/image?v={row.version}"
            if position else None
        ),
    }


@router.get("/complaints/{complaint_id}/vehicle-position", dependencies=[Depends(require_enabled)])
def get_complaint_vehicle_position(complaint_id: int, db: Database):
    complaint = existing_complaint(db, complaint_id)
    return public_vehicle_position(complaint, db.get(ComplaintVehiclePosition, complaint_id))


@router.put("/complaints/{complaint_id}/vehicle-position", dependencies=[Depends(require_enabled)])
def save_complaint_vehicle_position(complaint_id: int, payload: ComplaintVehicleEdit, db: Database):
    complaint = existing_complaint(db, complaint_id)
    row = db.get(ComplaintVehiclePosition, complaint_id)
    conflict = "This vehicle mark changed. Reopen the issue and try again."
    if payload.version != (row.version if row else 0):
        raise HTTPException(409, conflict)

    expected_model = complaint_vehicle_model(complaint)
    if expected_model is None or payload.vehicle_model != expected_model:
        raise HTTPException(400, "The vehicle model must match this complaint.")

    position = payload.defect_position.model_dump(mode="json", exclude_none=True) if payload.defect_position else None
    if row and row.vehicle_model == payload.vehicle_model and row.defect_position == position and not payload.position_preview:
        return public_vehicle_position(complaint, row)

    values = position_values(payload.vehicle_model, payload.defect_position, payload.position_preview)
    if row is None:
        row = ComplaintVehiclePosition(complaint_id=complaint_id, **values)
        db.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
    try:
        db.commit()
    except (IntegrityError, StaleDataError) as exc:
        db.rollback()
        raise HTTPException(409, conflict) from exc
    db.refresh(row)
    return public_vehicle_position(complaint, row)


@router.get("/complaints/{complaint_id}/vehicle-position/image", dependencies=[Depends(require_enabled)])
def get_complaint_vehicle_image(complaint_id: int, db: Database):
    complaint = existing_complaint(db, complaint_id)
    row = db.get(ComplaintVehiclePosition, complaint_id)
    if row is None or row.vehicle_model != complaint_vehicle_model(complaint) or not row.defect_position or not row.marked_image_data:
        raise HTTPException(404, "Marked vehicle image was not found.")
    return Response(row.marked_image_data, media_type="image/png", headers={"Cache-Control": "no-cache"})
