from collections import Counter, defaultdict
from datetime import timezone

from sqlalchemy import select

from app.features.qualtrack.intake.parser import FAILURE_MODE_HEADERS, complaint_values, normalized, typed_fields
from app.features.qualtrack.models import ImportedComplaint, QualityTask, TaskEvent, ComplaintSourceRow, ComplaintImport, ComplaintOnePager
from app.features.qualtrack.one_pager.work import work_history


def recorded_fields(complaint):
    return {normalized(key): value for key, value in complaint.fields.items() if value and not value.startswith("#")}


def failure_mode(fields):
    return next((fields[key] for key in FAILURE_MODE_HEADERS if fields.get(key) and
                 normalized(fields[key]) not in {"", "na", "n a", "unknown", "not recorded", "tbd", "0"}), None)


def mode_key(complaint, label):
    aggregate = normalized(complaint.aggregate)
    if aggregate == "sw":
        aggregate = "software"
    return (aggregate, " ".join(label.casefold().split())) if label else None


def effective_mode(complaint, overrides):
    if overrides is not None and "failure_mode" in overrides:
        value = overrides["failure_mode"].strip()
        return value if value and normalized(value) not in {"", "na", "n a", "unknown", "not recorded", "tbd", "0"} else None
    return failure_mode(recorded_fields(complaint))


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
        rows = db.execute(select(ImportedComplaint, QualityTask.status, ComplaintOnePager.overrides)
                          .outerjoin(QualityTask, ImportedComplaint.task_id == QualityTask.id)
                          .outerjoin(ComplaintOnePager, ComplaintOnePager.complaint_id == ImportedComplaint.id)
                          .where(ImportedComplaint.vin.in_(vins[offset:offset + 400])))
        for complaint, status, overrides in rows:
            groups[complaint.vin].append((complaint, status, overrides))
    return {vin: summary(rows) for vin, rows in groups.items()}


def vehicle_history(db, vin):
    rows = list(db.execute(select(ImportedComplaint, QualityTask.status, QualityTask.shop, ComplaintOnePager.overrides)
                           .outerjoin(QualityTask, ImportedComplaint.task_id == QualityTask.id)
                           .outerjoin(ComplaintOnePager, ComplaintOnePager.complaint_id == ImportedComplaint.id)
                           .where(ImportedComplaint.vin == vin)
                           .order_by(ImportedComplaint.escalated_on.is_(None), ImportedComplaint.escalated_on, ImportedComplaint.id)))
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
    for row, filename in db.execute(select(ComplaintSourceRow, ComplaintImport.filename)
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
        fields = recorded_fields(item)
        label = effective_mode(item, overrides)
        key = mode_key(item, label)
        recurrence = ("unknown" if not key or not item.escalated_on else "first" if key not in seen
                      else "same_day" if seen[key] == item.escalated_on else "recurring")
        if key and item.escalated_on:
            seen.setdefault(key, item.escalated_on)
        actions = []
        for title, keys, date_keys in (
            ("Vehicle action", ("action taken on veh", "action taken on vehicle", "action taken"), ()),
            ("Plant action", ("plant action", "plant actions"), ()),
            ("Root cause", ("root cause",), ()),
            ("ICA", ("ica",), ("ica date",)), ("PCA", ("pca",), ("pca date",)),
            ("Plant / RRT response", (), ("plant rrt response date",)),
            ("Vehicle reported", (), ("vehicle reported date",)),
            ("Vehicle delivery", (), ("car delivery date",)),
            ("RRT closure", (), ("rrt closure date",)),
        ):
            value = next((fields[k] for k in keys if fields.get(k)), None)
            on = next((fields[k] for k in date_keys if fields.get(k)), None)
            if value or on:
                actions.append({"label": title, "text": value, "date": on})
        complaints.append({"id": item.id, "date": item.escalated_on, "raw_date": item.escalation_date,
                           "model": item.model, "aggregate": item.aggregate, "voc": item.complaint,
                           "failure_mode": label, "recurrence": recurrence, "status": status, "shop": shop,
                           "possible_duplicate": duplicate_counts[item.escalated_on, normalized(item.complaint)] > 1,
                           "raybg": fields.get("raybg"), "actions": actions, "events": events[item.task_id], "shop_work": shop_work[item.id],
                           "mileage_km": item.mileage_km, "source_file": item.source_file, "source_row": item.source_row})
    return {"vin": vin, "summary": summary([(item, status, overrides) for item, status, _, overrides in rows]),
            "complaints": complaints, "pending_review": pending}
