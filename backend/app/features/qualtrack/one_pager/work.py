from collections import defaultdict
from datetime import timezone

from sqlalchemy import select

from app.features.qualtrack.models import ComplaintShopWork, ComplaintOnePagerPhoto
from app.features.qualtrack.one_pager.layout import SECTIONS


LABELS = {key: label for _, fields in SECTIONS for key, label in fields}


def photo_info(photo):
    return {"id": photo.id, "category": photo.category, "filename": photo.filename,
            "caption": photo.caption, "stage": photo.stage, "included": photo.included, "work_id": photo.work_id}


def work_history(db, complaint_ids):
    history = defaultdict(list)
    if not complaint_ids:
        return history
    records = db.scalars(select(ComplaintShopWork).where(ComplaintShopWork.complaint_id.in_(complaint_ids))
                         .order_by(ComplaintShopWork.created_at, ComplaintShopWork.id)).all()
    photos = defaultdict(list)
    if records:
        for photo in db.scalars(select(ComplaintOnePagerPhoto)
                                .where(ComplaintOnePagerPhoto.complaint_id.in_(complaint_ids),
                                       ComplaintOnePagerPhoto.work_id.is_not(None))
                                .order_by(ComplaintOnePagerPhoto.id)):
            photos[photo.complaint_id, photo.work_id].append(photo_info(photo))
    for record in records:
        history[record.complaint_id].append({
            "id": record.id, "shop": record.shop, "author": record.author, "task_id": record.task.id,
            "created_at": record.created_at.replace(tzinfo=timezone.utc),
            "changes": [{"key": key, "label": LABELS.get(key, key), "previous": record.previous_values.get(key, ""), "value": value}
                        for key, value in record.changes.items()],
            "selected_photo_ids": sorted(link.photo_id for link in record.selections), "photos": photos[record.complaint_id, record.id],
        })
    return history
