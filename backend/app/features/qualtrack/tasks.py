import os
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.database.models import CarLine, Shop as ShopRecord, ShopModel
from app.features.qualtrack.filters import (
    ComplaintTextFilters, EscalationDates, complaint_text_conditions, escalation_date_conditions,
)
from app.features.qualtrack.models import MODEL_ID, Complaint, QualityTask, TaskEvent, Reason, Investigation, complaint_query
from app.features.qualtrack.vehicle_history import vehicle_summaries

Shop = Literal["punch_altroz", "harrier_safari", "nexon", "curvv", "tiago_tigor", "sierra"]
Priority = Literal["early_failure", "repetitive", "safety"]
Status = Literal["open", "in_progress", "completed"]
Database = Annotated[Session, Depends(get_db)]

PRIORITIES = {"early_failure": "Early KMS Failure", "repetitive": "Repeat Complaint", "safety": "Safety Issue"}
PRIORITIES_ORDER = {priority: rank for rank, priority in enumerate(PRIORITIES)}
STATUSES = {"open": "Open", "in_progress": "In Progress", "completed": "Completed"}

router = APIRouter(prefix="/api/qualtrack")


def enabled():
    return os.getenv("QA_QUALTRACK_TASKS_ENABLED", "1").strip().lower() in {"1", "true", "yes", "on"}


def require_enabled():
    if not enabled():
        raise HTTPException(404, "QualTrack tasks are disabled.")


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status
    version: int


def shop_names(db):
    return dict(db.execute(select(ShopRecord.code, ShopRecord.name)).all())


@router.get("/config")
def config(db: Database):
    shops = shop_names(db)
    return {"enabled": enabled(), "shops": shops, "legacy_shops": {},
            "shop_labels": shops, "priorities": PRIORITIES, "statuses": STATUSES}


def route_complaints(db: Session, complaint_ids: list[int] | None = None):
    statement = (select(Complaint.id, CarLine.default_shop_id, ShopModel.shop_id)
                 .join(Complaint.vehicle)
                 .outerjoin(CarLine, CarLine.id == Complaint.car_line_id)
                 .outerjoin(ShopModel, ShopModel.model_id == MODEL_ID)
                 .where(~Complaint.task.has()))
    if complaint_ids is not None:
        statement = statement.where(Complaint.id.in_(complaint_ids))
    assigned = 0
    for complaint_id, line_shop, model_shop in db.execute(statement).all():
        shop = line_shop or model_shop
        if shop:
            add_task(complaint_id, shop, db)
            assigned += 1
    db.flush()
    return assigned


def add_task(complaint_id, shop_id, db):
    timestamp = now()
    task = QualityTask(complaint_id=complaint_id, shop_id=shop_id, status="open", created_at=timestamp, updated_at=timestamp)
    task.events.append(TaskEvent(to_shop_id=shop_id, status=task.status, created_at=timestamp))
    db.add(task)
    return task


def task_content(complaint):
    vehicle = complaint.model or complaint.car_line
    source = "Manual issue" if not complaint.source_row else "Excel complaint"
    context = [f"{source} #{complaint.id}"]
    if len(complaint.complaint) > 500:
        context.append(f"Full complaint: {complaint.complaint}")
    context.extend(f"{key}: {value}" for key, value in (
        ("Vehicle", vehicle), ("Escalation date", complaint.escalation_date),
        ("Action taken on vehicle", complaint.finding("vehicle_action")),
        ("Plant action", complaint.finding("plant_action")),
    ) if value)
    return {"part": (complaint.aggregate or vehicle or "Escalated complaint")[:255],
            "sub_part": "", "defect": complaint.complaint[:500].strip(), "notes": "\n\n".join(context)[:12000]}


class TaskFilters(ComplaintTextFilters, EscalationDates):
    shop: Shop
    view: Literal["assigned", "outgoing"] = "assigned"
    priority: Priority | Literal["other"] | None = None
    status: Status | None = None


@router.get("/tasks", dependencies=[Depends(require_enabled)])
def list_tasks(db: Database, filters: Annotated[TaskFilters, Query()]):
    shop_id = db.scalar(select(ShopRecord.id).where(ShopRecord.code == filters.shop))
    statement = complaint_query(Complaint, QualityTask).where(QualityTask.id.is_not(None))
    if filters.view == "assigned":
        statement = statement.where(QualityTask.shop_id == shop_id)
    else:
        transfers = select(TaskEvent.task_id).where(TaskEvent.from_shop_id == shop_id, TaskEvent.to_shop_id != shop_id)
        statement = statement.where(QualityTask.shop_id != shop_id, QualityTask.id.in_(transfers))
    if filters.priority == "other":
        statement = statement.where(Reason.priority.is_(None))
    elif filters.priority:
        statement = statement.where(Reason.priority == filters.priority)
    if filters.status:
        statement = statement.where(QualityTask.status == filters.status)
    extra_search = []
    if filters.search:
        actions = select(Investigation.complaint_id).where(
            Investigation.vehicle_action.icontains(filters.search, autoescape=True) |
            Investigation.plant_action.icontains(filters.search, autoescape=True))
        extra_search.append(Complaint.id.in_(actions))
    statement = statement.where(*escalation_date_conditions(filters), *complaint_text_conditions(filters, *extra_search))
    rank = case(PRIORITIES_ORDER, value=Reason.priority, else_=len(PRIORITIES_ORDER))
    rows = db.execute(statement.order_by(rank, QualityTask.updated_at.desc(), QualityTask.id.desc())).all()
    summaries = vehicle_summaries(db, [item.vin for item, _ in rows])
    return [
        {"id": task.id, "version": task.version, "shop": task.shop, "status": task.status,
         "priority": item.excel_priority, "administrative_reason": item.reason or "", "complaint_id": item.id,
         "model": item.model, "escalation_date": item.escalation_date, "inspection_id": None,
         **task_content(item), "image_url": None, "vin": item.vin, "vehicle_history": summaries.get(item.vin)}
        for item, task in rows
    ]


@router.patch("/tasks/{task_id}", status_code=204, dependencies=[Depends(require_enabled)])
def update_task(task_id: int, payload: TaskUpdate, db: Database):
    task = db.get(QualityTask, task_id)
    if task is None:
        raise HTTPException(404, "Task was not found.")
    if payload.version != task.version:
        raise HTTPException(409, "This task changed. Refresh the queue and try again.")
    if task.status == payload.status:
        return
    timestamp = now()
    event = TaskEvent(task_id=task_id, from_shop_id=task.shop_id, to_shop_id=task.shop_id,
                      previous_status=task.status, status=payload.status, created_at=timestamp)
    result = db.execute(
        update(QualityTask).where(QualityTask.id == task_id, QualityTask.version == payload.version)
        .values(status=payload.status, updated_at=timestamp, version=payload.version + 1)
    )
    if not result.rowcount:
        raise HTTPException(409, "This task changed. Refresh the queue and try again.")
    db.add(event)
    db.commit()


@router.get("/tasks/{task_id}/history", dependencies=[Depends(require_enabled)])
def task_history(task_id: int, db: Database):
    task = db.get(QualityTask, task_id)
    if task is None:
        raise HTTPException(404, "Task was not found.")
    events = db.scalars(select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.id.desc()))
    return [{"id": event.id, "from_shop": event.from_shop, "to_shop": event.to_shop,
             "previous_status": event.previous_status, "status": event.status,
             "from_agencies": None, "to_agencies": None,
             "created_at": event.created_at.replace(tzinfo=timezone.utc)} for event in events]
