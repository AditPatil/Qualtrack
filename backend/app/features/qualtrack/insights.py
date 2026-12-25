from typing import Literal

from pydantic import Field
from sqlalchemy import func, select

from app.features.qualtrack.filters import EscalationDates, escalation_date_conditions
from app.features.qualtrack.tasks import Priority, Shop, Status
from app.features.qualtrack.models import ImportedComplaint, QualityTask


class InsightFilters(EscalationDates):
    shop: Shop | Literal["unassigned"] | None = None
    priority: Priority | Literal["other"] | None = None
    status: Status | Literal["unassigned"] | None = None
    month: str | None = Field(default=None, pattern=r"^(?:[0-9]{4}-(?:0[1-9]|1[0-2])|unknown)$")
    aggregate: str | None = None


MONTH = func.strftime("%Y-%m", ImportedComplaint.escalated_on)
AGGREGATE = func.trim(ImportedComplaint.aggregate)


def insight_conditions(filters):
    conditions = escalation_date_conditions(filters)
    for value, field, missing in (
        (filters.shop, QualityTask.shop, "unassigned"),
        (filters.priority, ImportedComplaint.excel_priority, "other"),
        (filters.status, QualityTask.status, "unassigned"),
        (filters.month, MONTH, "unknown"),
    ):
        if value is not None:
            conditions.append(field.is_(None) if value == missing else field == value)
    if filters.aggregate is not None:
        conditions.append(AGGREGATE == filters.aggregate)
    return conditions


def complaint_insights(db, filters):
    def groups(*columns):
        query = (
            select(*columns, func.count())
            .select_from(ImportedComplaint)
            .outerjoin(QualityTask, ImportedComplaint.task_id == QualityTask.id)
            .where(*insight_conditions(filters))
            .group_by(*columns)
        )
        return db.execute(query).all()

    statuses = dict(groups(QualityTask.status))
    months = sorted(groups(MONTH), key=lambda row: row[0] or "unknown")
    aggregates = sorted(groups(AGGREGATE), key=lambda row: (-row[1], row[0].casefold()))
    return {
        "total": sum(statuses.values()),
        "workload": {status or "unassigned": count for status, count in statuses.items()},
        "months": [{"month": month or "unknown", "count": count} for month, count in months],
        "shops": [
            {"shop": shop or "unassigned", "priority": priority or "other", "count": count}
            for shop, priority, count in groups(QualityTask.shop, ImportedComplaint.excel_priority)
        ],
        "aggregates": [{"aggregate": name, "count": count} for name, count in aggregates[:8]],
    }
