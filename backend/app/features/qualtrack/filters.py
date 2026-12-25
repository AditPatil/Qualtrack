from datetime import date
from typing import Annotated

from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import or_

from app.features.qualtrack.models import ImportedComplaint

FilterText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class EscalationDates(BaseModel):
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def date_order(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("Start date must be on or before end date.")
        return self


class ComplaintTextFilters(BaseModel):
    car_line: FilterText | None = None
    model: FilterText | None = None
    reason: FilterText | None = None
    search: FilterText | None = None
    vin: FilterText | None = None


def escalation_date_conditions(filters):
    conditions = []
    if filters.date_from:
        conditions.append(ImportedComplaint.escalated_on >= filters.date_from)
    if filters.date_to:
        conditions.append(ImportedComplaint.escalated_on <= filters.date_to)
    return conditions


def complaint_text_conditions(filters, *task_columns):
    conditions = []
    for value, column in (
        (filters.car_line, ImportedComplaint.car_line),
        (filters.model, ImportedComplaint.model),
        (filters.reason, ImportedComplaint.reason),
        (filters.vin, ImportedComplaint.vin),
    ):
        if value:
            conditions.append(column.icontains(value, autoescape=True))

    if filters.search:
        columns = (ImportedComplaint.complaint, ImportedComplaint.car_line, ImportedComplaint.model,
                   ImportedComplaint.reason, ImportedComplaint.aggregate, ImportedComplaint.vin, *task_columns)
        conditions.append(or_(*(column.icontains(filters.search, autoescape=True) for column in columns)))
    return conditions
