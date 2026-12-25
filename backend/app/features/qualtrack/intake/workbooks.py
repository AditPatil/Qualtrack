from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.sqlite import insert

from app.features.qualtrack.tasks import now
from app.features.qualtrack.intake.parser import ANALYSIS_HEADERS, complaint_values, detailed_tracker, normalized, read_complaints
from app.features.qualtrack.models import ComplaintImport, ComplaintSourceRow, ComplaintWorkbook, ImportedComplaint

PARSER_VERSION = "2"
COUNT_KEYS = ("imported", "updated", "assigned", "unmapped", "duplicates", "review", "skipped")


def create_import(db, filename, data):
    digest = sha256(data).hexdigest()
    db.execute(insert(ComplaintWorkbook).values(
        sha256=digest, filename=filename, contents=data, uploaded_at=now(),
    ).on_conflict_do_nothing(index_elements=["sha256"]))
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


def upload_tracker(db, filename, data, route_complaints, refresh_task):
    run_id, workbook_id = create_import(db, filename, data)
    try:
        previous = previous_import(db, workbook_id)
        if previous is not None:
            return complete_duplicate(db, db.get(ComplaintImport, run_id), previous)
        db.rollback()
        rows = read_complaints(data, filename)
        # Serialize the comparison and task insert so simultaneous uploads cannot both create an issue.
        db.execute(text("BEGIN IMMEDIATE"))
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
            db.add(ComplaintSourceRow(
                run_id=run_id, complaint_id=complaint.id if complaint else None,
                sheet=row["source_sheet"], row_number=row["source_row"], fields=row["fields"],
                fingerprint=row["fingerprint"], outcome=outcome, candidate_ids=candidates, review_note=review_note,
            ))
            counts[outcome] += 1
            if complaint is not None:
                touched_ids.add(complaint.id)
            if outcome == "imported":
                new_ids.add(complaint.id)
            if outcome in {"imported", "updated"}:
                changed.append(complaint.id)
                refresh_task(db, complaint)
        db.flush()
        for offset in range(0, len(changed), 400):
            counts["assigned"] += route_complaints(db, changed[offset:offset + 400])
        counts["unmapped"] = sum(
            1 for complaint_id in set(changed) if db.get(ImportedComplaint, complaint_id).task_id is None
        )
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
    complaint = db.scalar(select(ImportedComplaint).where(ImportedComplaint.fingerprint == fingerprint))
    if complaint is None:
        complaint = db.scalar(
            select(ImportedComplaint).join(ComplaintSourceRow, ComplaintSourceRow.complaint_id == ImportedComplaint.id)
            .where(ComplaintSourceRow.fingerprint == fingerprint).order_by(ComplaintSourceRow.id).limit(1)
        )
    if complaint is not None:
        return "duplicates", complaint, [], None

    external_id = values["external_id"]
    candidates = list(db.scalars(select(ImportedComplaint).where(ImportedComplaint.external_id == external_id))) if external_id else []
    if len(candidates) == 1:
        complaint = candidates[0]
        if complaint.id not in touched_ids and not (values["vin"] and complaint.vin and values["vin"] != complaint.vin):
            apply_snapshot(complaint, values)
            return "updated", complaint, [], None
    if candidates:
        return "review", None, [item.id for item in candidates], "Complaint ID matches, but the records conflict."

    if values["vin"]:
        detailed = detailed_tracker(values["fields"])
        same_vehicle = db.scalars(select(ImportedComplaint).where(ImportedComplaint.vin == values["vin"]))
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
    complaint = ImportedComplaint(**values)
    db.add(complaint)
    db.flush()
    return "imported", complaint, [], None


def apply_snapshot(complaint, values):
    # A later basic tracker may omit the analytics columns entirely. Retain the
    # recorded classification until the next snapshot supplies that field.
    incoming = values["fields"]
    supplied = {normalized(key) for key in incoming}
    retained = {key: value for key, value in complaint.fields.items()
                if any(normalized(key) in group and not supplied.intersection(group) for group in ANALYSIS_HEADERS)}
    values = {**values, "fields": {**retained, **incoming}}
    for key, value in values.items():
        setattr(complaint, key, value)


def resolve_review(db, row_id, complaint_id, expected_fingerprint, refresh_task, route_complaints):
    db.execute(text("BEGIN IMMEDIATE"))
    row = db.get(ComplaintSourceRow, row_id)
    if row is None or row.outcome != "review":
        raise HTTPException(409, "This import row is no longer awaiting review.")
    existing = db.scalar(select(ImportedComplaint).where(ImportedComplaint.fingerprint == row.fingerprint))
    if existing is not None:
        if complaint_id is not None and existing.id != complaint_id:
            raise HTTPException(409, "This source row is already linked to another complaint.")
        complaint = existing
    else:
        run = db.get(ComplaintImport, row.run_id)
        values = {
            "fingerprint": row.fingerprint, "source_file": run.filename, "source_sheet": row.sheet,
            "source_row": row.row_number, **complaint_values(row.fields),
        }
        if complaint_id is None:
            complaint = ImportedComplaint(**values)
            db.add(complaint)
            db.flush()
        else:
            complaint = db.get(ImportedComplaint, complaint_id)
            if complaint is None or complaint_id not in row.candidate_ids or complaint.fingerprint != expected_fingerprint:
                raise HTTPException(409, "The candidate changed. Reload the review details and try again.")
            apply_snapshot(complaint, values)
            refresh_task(db, complaint)

    db.execute(update(ComplaintSourceRow).where(
        ComplaintSourceRow.fingerprint == row.fingerprint, ComplaintSourceRow.outcome == "review",
    ).values(complaint_id=complaint.id, outcome="resolved"))
    db.flush()
    route_complaints(db, [complaint.id])
    db.commit()
    return {"complaint_id": complaint.id}
