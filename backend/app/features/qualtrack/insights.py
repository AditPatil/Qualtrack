from collections import Counter
from datetime import date
from typing import Literal

from pydantic import Field
from sqlalchemy import String, case, cast, func, select

from app.features.qualtrack.filters import EscalationDates, escalation_date_conditions
from app.features.qualtrack.tasks import Priority, Shop, Status
from app.features.qualtrack.models import MODEL, Complaint, QualityTask, Reason, Vehicle, complaint_query
from app.database.models import Aggregate, CarLine, Shop as ShopRecord
from app.database.master_rules_v1 import canonical_label


class InsightFilters(EscalationDates):
    shop: Shop | Literal["unassigned"] | None = None
    priority: Priority | Literal["other"] | None = None
    status: Status | Literal["unassigned"] | None = None
    month: str | None = Field(default=None, pattern=r"^(?:[0-9]{4}-(?:0[1-9]|1[0-2])|unknown)$")
    aggregate: str | None = None
    vehicle: str | None = None
    aggregate_group: str | None = None
    production_batch: str | None = None


MONTH = func.substr(cast(Complaint.escalated_on, String), 1, 7)
AGGREGATE = func.trim(func.coalesce(Aggregate.name, ""))
VEHICLE = func.coalesce(func.nullif(func.lower(func.trim(MODEL)), ""),
                        func.nullif(func.lower(func.trim(CarLine.name)), ""), "unknown")
AGGREGATE_GROUP = case({"sw": "software", "paint / rust": "paint & rust", "cab/hvac": "cab",
                        "cab / hvac": "cab"}, value=func.lower(AGGREGATE),
                       else_=func.coalesce(func.nullif(func.lower(AGGREGATE), ""), "unknown"))

YEAR = cast(Vehicle.production_year, String)
PRODUCTION_BATCH = case(
    (Vehicle.production_month.is_(None), func.coalesce(YEAR, "unknown")),
    else_=YEAR + "-" + case((Vehicle.production_month < 10, "0"), else_="") + cast(Vehicle.production_month, String),
)


def insight_conditions(filters):
    conditions = escalation_date_conditions(filters)
    for value, field, missing in (
        (filters.shop, ShopRecord.code, "unassigned"),
        (filters.priority, Reason.priority, "other"),
        (filters.status, QualityTask.status, "unassigned"),
        (filters.month, MONTH, "unknown"),
    ):
        if value is not None:
            conditions.append(field.is_(None) if value == missing else field == value)
    if filters.aggregate is not None:
        conditions.append(func.lower(AGGREGATE) == canonical_label("aggregates", filters.aggregate).lower())
    for value, column in ((canonical_label("vehicle_models", filters.vehicle).lower() if filters.vehicle else None, VEHICLE), (canonical_label("aggregates", filters.aggregate_group).lower() if filters.aggregate_group else None, AGGREGATE_GROUP),
                          (filters.production_batch, PRODUCTION_BATCH)):
        if value is not None:
            conditions.append(column == value)
    return conditions


def fiscal_year(month):
    year, number = map(int, month.split("-"))
    return year + (number >= 4)


def fiscal_quarter(month):
    return (int(month[5:]) - 4) % 12 // 3 + 1


def month_range(first, last):
    year, month = map(int, first.split("-"))
    while f"{year:04d}-{month:02d}" <= last:
        yield f"{year:04d}-{month:02d}"
        year, month = year + (month == 12), month % 12 + 1


def report_insights(db, filters):
    def groups(scope, *columns):
        return db.execute(complaint_query(*columns, func.count())
                          .where(*insight_conditions(scope)).group_by(*columns)).all()

    # Coverage is determined before applying model/aggregate filters, so a month with
    # records for other models can correctly contribute a zero to the selected series.
    available = sorted(month for month, _ in groups(InsightFilters(), MONTH) if month)
    coverage = db.execute(select(func.min(Complaint.escalated_on),
                                 func.max(Complaint.escalated_on))).one()
    selected = groups(filters, MONTH, VEHICLE, AGGREGATE_GROUP, PRODUCTION_BATCH)
    historical_scope = filters.model_copy(update={"date_from": None, "month": None})
    historical = groups(historical_scope, MONTH, VEHICLE, AGGREGATE_GROUP)
    start = filters.date_from.isoformat()[:7] if filters.date_from else ""
    end = filters.date_to.isoformat()[:7] if filters.date_to else "9999-12"
    recorded_months = [month for month in available if start <= month <= end and
                       (not filters.month or month == filters.month)]
    months = list(month_range(recorded_months[0], recorded_months[-1])) if recorded_months else []
    recorded = set(recorded_months)
    history_months = [month for month in available if month <= end]
    reference_year = fiscal_year(months[-1]) if months else (fiscal_year(history_months[-1]) if history_months else None)
    previous_years = range(reference_year - 2, reference_year) if reference_year else []

    totals, vehicles, aggregates, batch_totals = Counter(), Counter(), Counter(), Counter()
    for month, vehicle, aggregate, batch, count in selected:
        totals[month] += count
        vehicles[vehicle, month] += count
        aggregates[aggregate, month] += count
        batch_totals[batch] += count

    history_totals, history_aggregates = Counter(), Counter()
    for month, _, aggregate, count in historical:
        if month:
            history_totals[month] += count
            history_aggregates[aggregate, month] += count

    def averages(counter, key=None):
        result = []
        for year in previous_years:
            covered = [month for month in history_months if fiscal_year(month) == year]
            count = sum(counter[month if key is None else (key, month)] for month in covered)
            result.append({"year": year, "average": round(count / len(covered), 2) if covered else None,
                           "months": len(covered)})
        return result

    def series(counter):
        keys = sorted({key for key, _ in counter}, key=lambda key: (-sum(counter[key, m] for m in months), key))
        return [{"key": key, "counts": [counter[key, month] if month in recorded else None for month in months]} for key in keys]

    years = sorted({fiscal_year(month) for month in history_months})
    quarters = []
    for year in years:
        values = []
        for quarter in range(1, 5):
            covered = [month for month in history_months if fiscal_year(month) == year and fiscal_quarter(month) == quarter]
            values.append({"quarter": quarter, "count": sum(history_totals[month] for month in covered) if covered else None,
                           "months": len(covered)})
        quarters.append({"year": year, "quarters": values})

    return {
        "coverage": {"first": coverage[0], "last": coverage[1]},
        "financial_years": sorted({fiscal_year(month) for month in available}, reverse=True),
        "vehicles": sorted(value for value, _ in groups(InsightFilters(), VEHICLE)),
        "aggregate_groups": sorted(value for value, _ in groups(InsightFilters(), AGGREGATE_GROUP)),
        "batch_options": sorted(value for value, _ in groups(InsightFilters(), PRODUCTION_BATCH)),
        "months": months,
        "monthly_counts": [totals[month] if month in recorded else None for month in months],
        "missing_dates": totals[None],
        "averages": averages(history_totals),
        "vehicle_trends": series(vehicles),
        "aggregate_trends": [{**row, "averages": averages(history_aggregates, row["key"])} for row in series(aggregates)],
        "production_batches": [{"batch": batch, "count": count} for batch, count in sorted(batch_totals.items())],
        "fiscal_comparison": quarters,
    }


def complaint_insights(db, filters):
    def groups(*columns):
        query = (
            complaint_query(*columns, func.count())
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
            for shop, priority, count in groups(ShopRecord.code, Reason.priority)
        ],
        "aggregates": [{"aggregate": name, "count": count} for name, count in aggregates[:8]],
    }
