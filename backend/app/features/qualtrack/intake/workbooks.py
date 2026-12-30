from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import func, select, update

from app.database.models import Vehicle
from app.database.master_rules_v1 import label_key
from app.database.session import begin_write
from app.features.qualtrack.intake.records import accept_source, apply_snapshot
from app.database.master_data import register
from app.features.qualtrack.tasks import now, route_complaints
from app.features.qualtrack.intake.parser import complaint_values, detailed_tracker, normalized, read_complaints
from app.features.qualtrack.models import ComplaintImport, ComplaintSourceRow, ComplaintWorkbook, Complaint, ReviewCandidate

PARSER_VERSION = "4"
COUNT_KEYS = ("imported", "updated", "assigned", "unmapped", "duplicates", "review", "skipped")


def create_import(db, filename, data):
    digest = sha256(data).hexdigest()
    register(db, ComplaintWorkbook, sha256=digest, filename=filename, contents=data, uploaded_at=now())
    workbook_id = db.scalar(select(ComplaintWorkbook.id).where(ComplaintWorkbook.sha256 == digest))
    run = ComplaintImport(workbook_id=workbook_id, filename=filename, parser_version=PARSER_VERSION,
                          status="processing", started_at=now())
    db.add(run)
    db.flush()
    run_id = run.id
    db.commit()
    return run_id, workbook_id


def previous_import(db, workbook_id):
    return db.scalar(select(ComplaintImport).where(
        ComplaintImport.workbook_id == workbook_id, ComplaintImport.parser_version == PARSER_VERSION,
        ComplaintImport.status == "completed",
    ).order_by(ComplaintImport.id).limit(1))


def complete_duplicate(db, run, previous):
    counts = dict.fromkeys(COUNT_KEYS, 0)
    counts["duplicates"] = previous.counts["imported"] + previous.counts["updated"] + previous.counts["duplicates"]
    current_review = db.scalar(select(func.count()).select_from(ComplaintSourceRow).where(
        ComplaintSourceRow.run_id == previous.id, ComplaintSourceRow.outcome == "review",
    ))
    counts["duplicates"] += previous.counts["review"] - current_review
    counts["review"] = current_review
    counts["skipped"] = previous.counts["skipped"]
    run.reused_run_id = previous.id
    return finish_import(db, run, counts, "duplicate")


def finish_import(db, run, counts, status):
    run.counts = counts
    run.status = status
    run.finished_at = now()
    result = {"run_id": run.id, "status": status, **counts}
    db.commit()
    return result


def upload_tracker(db, filename, data):
    run_id, workbook_id = create_import(db, filename, data)
    try:
        previous = previous_import(db, workbook_id)
        if previous is not None:
            return complete_duplicate(db, db.get(ComplaintImport, run_id), previous)
        db.rollback()
        rows = read_complaints(data, filename)
        # Serialize the comparison and task insert so simultaneous uploads cannot both create an issue.
        begin_write(db)
        run = db.get(ComplaintImport, run_id)
        previous = previous_import(db, workbook_id)
        if previous is not None:
            return complete_duplicate(db, run, previous)
        counts = dict.fromkeys(COUNT_KEYS, 0)
        changed = []
        new_ids = set()
        touched_ids = set()
        for row in rows:
            outcome, complaint, candidates, review_note = match_row(db, row, new_ids, touched_ids)
            source = ComplaintSourceRow(
                run_id=run_id, complaint_id=complaint.id if complaint else None,
                sheet=row["source_sheet"], row_number=row["source_row"], fields=row["fields"],
                fingerprint=row["fingerprint"], outcome=outcome, review_note=review_note,
                candidates=[ReviewCandidate(complaint_id=key) for key in candidates],
            )
            if outcome in {"imported", "updated"}:
                accept_source(db, complaint, source)
            else:
                db.add(source)
            counts[outcome] += 1
            if complaint is not None:
                touched_ids.add(complaint.id)
            if outcome == "imported":
                new_ids.add(complaint.id)
            if outcome in {"imported", "updated"}:
                changed.append(complaint.id)
        db.flush()
        for offset in range(0, len(changed), 400):
            counts["assigned"] += route_complaints(db, changed[offset:offset + 400])
        counts["unmapped"] = db.scalar(select(func.count()).select_from(Complaint).where(
            Complaint.id.in_(changed), ~Complaint.task.has()))
        return finish_import(db, run, counts, "completed")
    except Exception as exc:
        db.rollback()
        run = db.get(ComplaintImport, run_id)
        run.status = "failed"
        run.finished_at = now()
        run.error = str(exc.detail) if isinstance(exc, HTTPException) else "Import failed while saving complaint records."
        db.commit()
        raise


def match_row(db, row, new_ids, touched_ids):
    if row["skipped"]:
        return "skipped", None, [], "Voice of Customer is missing or contains an Excel error."
    values = {key: value for key, value in row.items() if key != "skipped"}
    fingerprint = values["fingerprint"]
    linked_id = db.scalar(select(ComplaintSourceRow.complaint_id).where(
        ComplaintSourceRow.fingerprint == fingerprint, ComplaintSourceRow.complaint_id.is_not(None)
    ).order_by(ComplaintSourceRow.id).limit(1))
    if linked_id is not None:
        return "duplicates", db.get(Complaint, linked_id), [], None

    external_id = values["external_id"]
    candidates = list(db.scalars(select(Complaint).where(Complaint.external_id == external_id))) if external_id else []
    vehicle = db.scalar(select(Vehicle).filter_by(vin=values["vin"])) if values["vin"] else None
    if vehicle and vehicle.model and values["model"]:
        if vehicle.model.normalized_name != label_key(values["model"]):
            same_vin = db.scalars(select(Complaint.id).filter_by(vehicle_id=vehicle.id))
            conflicts = sorted({item.id for item in candidates}.union(same_vin))
            if conflicts:
                return "review", None, conflicts, "Vehicle model conflicts with the recorded VIN."
    if len(candidates) == 1:
        complaint = candidates[0]
        if complaint.id not in touched_ids and not (values["vin"] and complaint.vin and values["vin"] != complaint.vin):
            apply_snapshot(db, complaint, values)
            return "updated", complaint, [], None
    if candidates:
        return "review", None, [item.id for item in candidates], "Complaint ID matches, but the records conflict."

    if vehicle:
        detailed = detailed_tracker(values["fields"])
        same_vehicle = db.scalars(select(Complaint).filter_by(vehicle_id=vehicle.id))
        candidates = [
            item.id for item in same_vehicle
            if (item.id not in new_ids or (detailed and item.source_sheet != values["source_sheet"]))
            and not (external_id and item.external_id and external_id != item.external_id)
            and (detailed or (values["escalated_on"] is not None and values["escalated_on"] == item.escalated_on)
                 or normalized(values["complaint"]) == normalized(item.complaint))
        ]
        if candidates:
            note = ("The detailed tracker VIN matches an existing complaint. Compare dates and the complaint details before linking."
                    if detailed else "The VIN and escalation date or complaint text match an existing issue.")
            return "review", None, candidates, note
    complaint = apply_snapshot(db, Complaint(), values)
    return "imported", complaint, [], None


def resolve_review(db, row_id, complaint_id, expected_fingerprint):
    begin_write(db)
    row = db.get(ComplaintSourceRow, row_id)
    if row is None or row.outcome != "review":
        raise HTTPException(409, "This import row is no longer awaiting review.")
    existing = db.scalar(select(Complaint).join(ComplaintSourceRow).where(
        ComplaintSourceRow.fingerprint == row.fingerprint))
    if existing is not None:
        if complaint_id is not None and existing.id != complaint_id:
            raise HTTPException(409, "This source row is already linked to another complaint.")
        complaint = existing
    else:
        values = complaint_values(row.fields)
        if complaint_id is None:
            complaint = apply_snapshot(db, Complaint(), values)
        else:
            complaint = db.get(Complaint, complaint_id)
            if complaint is None or complaint_id not in row.candidate_ids or complaint.fingerprint != expected_fingerprint:
                raise HTTPException(409, "The candidate changed. Reload the review details and try again.")
            apply_snapshot(db, complaint, values)
        row.complaint_id = complaint.id
        row.outcome = "resolved"
        accept_source(db, complaint, row)

    db.execute(update(ComplaintSourceRow).where(
        ComplaintSourceRow.fingerprint == row.fingerprint, ComplaintSourceRow.outcome == "review",
    ).values(complaint_id=complaint.id, outcome="resolved"))
    db.flush()
    route_complaints(db, [complaint.id])
    db.commit()
    return {"complaint_id": complaint.id}
