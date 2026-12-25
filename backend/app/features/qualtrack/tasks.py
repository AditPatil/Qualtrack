import json
import os
import re
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.features.qualtrack.filters import (
    ComplaintTextFilters, EscalationDates, complaint_text_conditions, escalation_date_conditions,
)
from app.features.qualtrack.models import ImportedComplaint, QualityTask, TaskEvent
from app.features.qualtrack.vehicle_history import vehicle_summaries

ActiveShop = Literal["punch_altroz", "harrier_safari", "nexon", "curvv", "tiago_tigor", "sierra"]
Shop = ActiveShop | Literal["nexon_curvv", "ev"]
Priority = Literal["early_failure", "repetitive", "safety"]
Status = Literal["open", "in_progress", "completed"]
Database = Annotated[Session, Depends(get_db)]

SHOPS = {
    "punch_altroz": "Altroz / Punch",
    "harrier_safari": "Harrier / Safari",
    "nexon": "Nexon",
    "curvv": "Curvv",
    "tiago_tigor": "Tiago / Tigor",
    "sierra": "Sierra",
}
LEGACY_SHOPS = {"nexon_curvv": "Nexon / Curvv", "ev": "EV"}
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


class ShopTaskInput(BaseModel):
    shop: ActiveShop
    priority: Priority | None
    part: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    sub_part: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] = ""
    defect: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=12000)] = ""


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status
    version: int


@router.get("/config")
def config(db: Database):
    legacy = db.scalars(select(QualityTask.shop).where(
        QualityTask.shop.in_(LEGACY_SHOPS), QualityTask.inspection_id.is_(None)
    ).distinct())
    return {"enabled": enabled(), "shops": SHOPS, "legacy_shops": {key: LEGACY_SHOPS[key] for key in legacy},
            "shop_labels": SHOPS | LEGACY_SHOPS, "priorities": PRIORITIES, "statuses": STATUSES}


def match_key(fields: ShopTaskInput):
    def normalize(value):
        return " ".join(re.findall(r"\w+", value.casefold()))

    return json.dumps([fields.shop, *(normalize(getattr(fields, name)) for name in ("part", "sub_part", "defect"))],
                      ensure_ascii=False)


def add_task(payload: ShopTaskInput, db: Session):
    timestamp = now()
    task = QualityTask(**payload.model_dump(), origin_shop=payload.shop, match_key=match_key(payload), status="open",
                       created_at=timestamp, updated_at=timestamp)
    db.add(task)
    db.flush()
    db.add(TaskEvent(
        task_id=task.id,
        to_shop=payload.shop, status=task.status, created_at=timestamp,
    ))
    return task


class TaskFilters(ComplaintTextFilters, EscalationDates):
    shop: Shop
    view: Literal["assigned", "outgoing"] = "assigned"
    priority: Priority | Literal["other"] | None = None
    status: Status | None = None


@router.get("/tasks", dependencies=[Depends(require_enabled)])
def list_tasks(db: Database, filters: Annotated[TaskFilters, Query()]):
    shop = filters.shop
    statement = (
        select(QualityTask, ImportedComplaint.reason, ImportedComplaint.id,
               ImportedComplaint.model, ImportedComplaint.escalation_date, ImportedComplaint.vin)
        .outerjoin(ImportedComplaint, ImportedComplaint.task_id == QualityTask.id)
        .where(QualityTask.inspection_id.is_(None))
    )
    if filters.view == "assigned":
        statement = statement.where(QualityTask.shop == shop)
    else:
        transfers = select(TaskEvent.task_id).where(TaskEvent.from_shop == shop, TaskEvent.to_shop != shop)
        statement = statement.where(QualityTask.shop != shop, QualityTask.id.in_(transfers))
    if filters.priority == "other":
        statement = statement.where(QualityTask.priority.is_(None))
    elif filters.priority:
        statement = statement.where(QualityTask.priority == filters.priority)
    if filters.status:
        statement = statement.where(QualityTask.status == filters.status)
    statement = statement.where(
        *escalation_date_conditions(filters),
        *complaint_text_conditions(filters, QualityTask.part, QualityTask.sub_part, QualityTask.defect, QualityTask.notes),
    )
    rank = case(PRIORITIES_ORDER, value=QualityTask.priority, else_=len(PRIORITIES_ORDER))
    rows = db.execute(statement.order_by(rank, QualityTask.updated_at.desc(), QualityTask.id.desc())).all()
    summaries = vehicle_summaries(db, [row[5] for row in rows])
    return [
        {"id": task.id, "version": task.version, "shop": task.shop, "status": task.status,
         "priority": task.priority, "administrative_reason": reason, "complaint_id": complaint_id,
         "model": model, "escalation_date": escalation_date, "inspection_id": None, "part": task.part,
         "sub_part": task.sub_part, "defect": task.defect, "notes": task.notes, "image_url": None,
         "vin": vin, "vehicle_history": summaries.get(vin)}
        for task, reason, complaint_id, model, escalation_date, vin in rows
    ]


@router.patch("/tasks/{task_id}", status_code=204, dependencies=[Depends(require_enabled)])
def update_task(task_id: int, payload: TaskUpdate, db: Database):
    task = db.get(QualityTask, task_id)
    if task is None or task.inspection_id is not None:
        raise HTTPException(404, "Task was not found.")
    if payload.version != task.version:
        raise HTTPException(409, "This task changed. Refresh the queue and try again.")
    if task.status == payload.status:
        return
    timestamp = now()
    completed_shop = None
    if payload.status == "completed":
        completed_shop = task.completed_shop or task.shop
    event = TaskEvent(task_id=task_id, from_shop=task.shop, to_shop=task.shop,
                      previous_status=task.status, status=payload.status, created_at=timestamp)
    result = db.execute(
        update(QualityTask).where(QualityTask.id == task_id, QualityTask.version == payload.version)
        .values(status=payload.status, completed_shop=completed_shop,
                updated_at=timestamp, version=payload.version + 1)
    )
    if not result.rowcount:
        raise HTTPException(409, "This task changed. Refresh the queue and try again.")
    db.add(event)
    db.commit()


@router.get("/tasks/{task_id}/history", dependencies=[Depends(require_enabled)])
def task_history(task_id: int, db: Database):
    task = db.get(QualityTask, task_id)
    if task is None or task.inspection_id is not None:
        raise HTTPException(404, "Task was not found.")
    events = db.scalars(select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.id.desc()))
    return [{"id": event.id, "from_shop": event.from_shop, "to_shop": event.to_shop,
             "previous_status": event.previous_status, "status": event.status,
             "from_agencies": event.from_agencies, "to_agencies": event.to_agencies,
             "created_at": event.created_at.replace(tzinfo=timezone.utc)} for event in events]
