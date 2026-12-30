from datetime import date
from typing import Annotated

from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import or_

from app.features.qualtrack.models import MODEL, Complaint, Vehicle
from app.database.models import Aggregate, CarLine, Reason
from app.database.master_rules_v1 import canonical_label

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
        conditions.append(Complaint.escalated_on >= filters.date_from)
    if filters.date_to:
        conditions.append(Complaint.escalated_on <= filters.date_to)
    return conditions


def complaint_text_conditions(filters, *extra_search):
    conditions = []
    for value, column in (
        (canonical_label("car_lines", filters.car_line), CarLine.name),
        (canonical_label("vehicle_models", filters.model), MODEL),
        (canonical_label("administrative_reasons", filters.reason), Reason.description),
        (filters.vin, Vehicle.vin),
    ):
        if value:
            conditions.append(column.icontains(value, autoescape=True))

    if filters.search:
        columns = (Complaint.complaint, CarLine.name, MODEL,
                   Reason.description, Aggregate.name, Vehicle.vin)
        aliases = [(column, canonical_label(table, filters.search)) for column, table in (
            (CarLine.name, "car_lines"), (MODEL, "vehicle_models"), (Reason.description, "administrative_reasons"),
            (Aggregate.name, "aggregates"))]
        conditions.append(or_(*(column.icontains(filters.search, autoescape=True) for column in columns),
                              *(column.icontains(value, autoescape=True) for column, value in aliases if value and value != filters.search),
                              *extra_search))
    return conditions
