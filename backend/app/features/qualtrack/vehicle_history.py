from collections import Counter, defaultdict
from datetime import timezone

from sqlalchemy import select
from app.database.models import Shop as ShopRecord
from sqlalchemy.orm import lazyload, selectinload

from app.features.qualtrack.intake.parser import complaint_values, normalized, typed_fields
from app.features.qualtrack.models import Complaint, QualityTask, TaskEvent, ComplaintSourceRow, ComplaintImport, ComplaintOnePager, Vehicle, complaint_query
from app.features.qualtrack.one_pager.work import work_history


def mode_key(complaint, label):
    aggregate = normalized(complaint.aggregate)
    if aggregate == "sw":
        aggregate = "software"
    return (aggregate, " ".join(label.casefold().split())) if label else None


def effective_mode(complaint, overrides):
    if overrides is not None and "failure_mode" in overrides:
        value = overrides["failure_mode"].strip()
        return value if value and normalized(value) not in {"", "na", "n a", "unknown", "not recorded", "tbd", "0"} else None
    return complaint.finding("failure_mode")


def summary(rows):
    dates = [complaint.escalated_on for complaint, _, _ in rows if complaint.escalated_on]
    modes = defaultdict(set)
    for complaint, _, overrides in rows:
        key = mode_key(complaint, effective_mode(complaint, overrides))
        if key and complaint.escalated_on:
            modes[key].add(complaint.escalated_on)
    return {"total": len(rows), "first_date": min(dates, default=None), "latest_date": max(dates, default=None),
            "open": sum(status in ("open", "in_progress") for _, status, _ in rows),
            "repeated_modes": sum(len(days) > 1 for days in modes.values())}


def vehicle_summaries(db, vins):
    groups = defaultdict(list)
    vins = sorted({vin for vin in vins if vin})
    for offset in range(0, len(vins), 400):
        rows = db.execute(complaint_query(Complaint, QualityTask.status, ComplaintOnePager.overrides)
                          .outerjoin(ComplaintOnePager, ComplaintOnePager.complaint_id == Complaint.id)
                          .options(lazyload(Complaint.source), lazyload(Complaint.tracker), lazyload(Complaint.dealership))
                          .where(Vehicle.vin.in_(vins[offset:offset + 400])))
        for complaint, status, overrides in rows:
            groups[complaint.vin].append((complaint, status, overrides))
    return {vin: summary(rows) for vin, rows in groups.items()}


def vehicle_history(db, vin):
    rows = list(db.execute(complaint_query(Complaint, QualityTask.status, ShopRecord.code, ComplaintOnePager.overrides)
                           .outerjoin(ComplaintOnePager, ComplaintOnePager.complaint_id == Complaint.id)
                           .where(Vehicle.vin == vin)
                           .order_by(Complaint.escalated_on.is_(None), Complaint.escalated_on, Complaint.id)))
    task_ids = [item.task_id for item, _, _, _ in rows if item.task_id]
    events = defaultdict(list)
    if task_ids:
        for event in db.scalars(select(TaskEvent).where(TaskEvent.task_id.in_(task_ids)).order_by(TaskEvent.created_at, TaskEvent.id)):
            events[event.task_id].append({"id": event.id, "date": event.created_at.replace(tzinfo=timezone.utc),
                                         "from_shop": event.from_shop, "to_shop": event.to_shop,
                                         "previous_status": event.previous_status, "status": event.status})
    ids = {item.id for item, _, _, _ in rows}
    shop_work = work_history(db, ids)
    pending = []
    for row, filename in db.execute(select(ComplaintSourceRow, ComplaintImport.filename).options(selectinload(ComplaintSourceRow.candidates))
                                    .join(ComplaintImport, ComplaintSourceRow.run_id == ComplaintImport.id)
                                    .where(ComplaintSourceRow.outcome == "review")):
        if ids.intersection(row.candidate_ids) or typed_fields(row.fields)["vin"] == vin:
            values = complaint_values(row.fields)
            pending.append({"id": row.id, "file": filename, "sheet": row.sheet, "row": row.row_number,
                            "date": values["escalated_on"], "voc": values["complaint"]})
    seen = {}
    duplicate_counts = Counter((item.escalated_on, normalized(item.complaint)) for item, _, _, _ in rows if item.escalated_on)
    complaints = []
    for item, status, shop, overrides in rows:
        label = effective_mode(item, overrides)
        key = mode_key(item, label)
        recurrence = ("unknown" if not key or not item.escalated_on else "first" if key not in seen
                      else "same_day" if seen[key] == item.escalated_on else "recurring")
        if key and item.escalated_on:
            seen.setdefault(key, item.escalated_on)
        actions = []
        for title, key, date_key in (
            ("Vehicle action", "vehicle_action", None), ("Plant action", "plant_action", None),
            ("Root cause", "root_cause", None), ("ICA", "ica", "ica_date"), ("PCA", "pca", "pca_date"),
            ("Plant / RRT response", None, "plant_response"), ("Vehicle reported", None, "vehicle_reported"),
            ("Vehicle delivery", None, "delivered"), ("RRT closure", None, "closed"),
        ):
            value = item.finding(key) if key else None
            on = item.finding(date_key) if date_key else None
            if value or on:
                actions.append({"label": title, "text": value, "date": on})
        complaints.append({"id": item.id, "date": item.escalated_on, "raw_date": item.escalation_date,
                           "model": item.model, "aggregate": item.aggregate, "voc": item.complaint,
                           "failure_mode": label, "recurrence": recurrence, "status": status, "shop": shop,
                           "possible_duplicate": duplicate_counts[item.escalated_on, normalized(item.complaint)] > 1,
                           "raybg": item.classification.raybg, "actions": actions, "events": events[item.task_id], "shop_work": shop_work[item.id],
                           "mileage_km": item.mileage_km, "source_file": item.source_file, "source_row": item.source_row})
    return {"vin": vin, "summary": summary([(item, status, overrides) for item, status, _, overrides in rows]),
            "complaints": complaints, "pending_review": pending}
