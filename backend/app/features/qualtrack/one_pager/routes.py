from io import BytesIO
from pathlib import PurePath
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.sqlite import insert

from app.features.qualtrack.tasks import Database, LEGACY_SHOPS, SHOPS, now, require_enabled
from app.features.qualtrack.complaints import spreadsheet_response
from app.features.qualtrack.models import ComplaintOnePager, ComplaintOnePagerPhoto, ImportedComplaint, QualityTask
from app.features.qualtrack.one_pager.layout import FIELD_LIMITS, LONG_FIELDS, PHOTO_LABELS, PHOTOS_PER_CATEGORY, SECTIONS, initial_values

router = APIRouter(prefix="/api/qualtrack/complaints/{complaint_id}/one-pager",
                   dependencies=[Depends(require_enabled)])
PhotoCategory = Literal["complaint", "plant_action"]
MAX_PHOTO_BYTES = 10 * 1024 * 1024


class DraftUpdate(BaseModel):
    version: int = Field(ge=0)
    overrides: dict[str, str]

    @field_validator("overrides")
    @classmethod
    def validate_fields(cls, values):
        for key, value in values.items():
            if key not in FIELD_LIMITS or len(value) > FIELD_LIMITS[key]:
                raise ValueError(f"Invalid value for one-pager field {key}.")
        return values


def find_complaint(db, complaint_id):
    complaint = db.get(ImportedComplaint, complaint_id)
    if complaint is None:
        raise HTTPException(404, "Complaint not found.")
    return complaint


def photos_for(db, complaint_id):
    return db.scalars(
        select(ComplaintOnePagerPhoto)
        .where(ComplaintOnePagerPhoto.complaint_id == complaint_id)
        .order_by(ComplaintOnePagerPhoto.id)
    ).all()


def photo_info(photo):
    return {"id": photo.id, "category": photo.category, "filename": photo.filename}


def draft_data(db, complaint):
    draft = db.get(ComplaintOnePager, complaint.id)
    defaults = initial_values(complaint)
    overrides = draft.overrides if draft else {}
    task = db.get(QualityTask, complaint.task_id) if complaint.task_id else None
    return {
        "id": complaint.id, "model": complaint.model, "shop_id": task.shop if task else None,
        "shop": (SHOPS | LEGACY_SHOPS).get(task.shop) if task else None,
        "sections": [{"label": title, "fields": [
            {"key": key, "label": label, "limit": FIELD_LIMITS[key], "multiline": key in LONG_FIELDS}
            for key, label in fields
        ]} for title, fields in SECTIONS],
        "values": {**defaults, **overrides}, "defaults": defaults, "overrides": overrides,
        "version": draft.version if draft else 0,
        "photo_categories": PHOTO_LABELS, "photo_limit": PHOTOS_PER_CATEGORY,
        "photos": [photo_info(photo) for photo in photos_for(db, complaint.id)],
    }


@router.get("")
def get_one_pager(complaint_id: int, db: Database):
    return draft_data(db, find_complaint(db, complaint_id))


@router.put("")
def save_one_pager(complaint_id: int, payload: DraftUpdate, db: Database):
    complaint = find_complaint(db, complaint_id)
    if payload.version:
        statement = (update(ComplaintOnePager)
                     .where(ComplaintOnePager.complaint_id == complaint_id, ComplaintOnePager.version == payload.version)
                     .values(overrides=payload.overrides, version=payload.version + 1, updated_at=now()))
    else:
        statement = (insert(ComplaintOnePager)
                     .values(complaint_id=complaint_id, overrides=payload.overrides, version=1, updated_at=now())
                     .on_conflict_do_nothing(index_elements=["complaint_id"]))
    if not db.execute(statement).rowcount:
        raise HTTPException(409, "This one-pager changed. Reload it before saving again.")
    db.commit()
    return draft_data(db, complaint)


def photo_content(file):
    data = file.file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "Photos must be 10 MB or smaller.")
    try:
        with Image.open(BytesIO(data)) as original:
            if original.format not in {"JPEG", "PNG", "WEBP"} or original.width * original.height > 24000000:
                raise HTTPException(422, "Choose a JPEG, PNG, or WebP photo under 24 megapixels.")
            image = ImageOps.exif_transpose(original).convert("RGB")
            image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, format="JPEG", quality=88)
            return image.width, image.height, output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "The file could not be read as an image.") from exc


@router.post("/photos/{category}", status_code=201)
def add_photo(complaint_id: int, category: PhotoCategory, file: UploadFile, db: Database):
    width, height, data = photo_content(file)
    db.execute(text("BEGIN IMMEDIATE"))
    find_complaint(db, complaint_id)
    count = db.scalar(select(func.count()).select_from(ComplaintOnePagerPhoto).where(
        ComplaintOnePagerPhoto.complaint_id == complaint_id, ComplaintOnePagerPhoto.category == category,
    ))
    if count >= PHOTOS_PER_CATEGORY:
        raise HTTPException(409, f"Each section accepts up to {PHOTOS_PER_CATEGORY} photos.")
    name = PurePath((file.filename or "Photo").replace("\\", "/")).name[:255] or "Photo"
    photo = ComplaintOnePagerPhoto(complaint_id=complaint_id, category=category, filename=name,
                                  width=width, height=height, image=data)
    db.add(photo)
    db.commit()
    return photo_info(photo)


def find_photo(db, complaint_id, photo_id):
    photo = db.get(ComplaintOnePagerPhoto, photo_id)
    if photo is None or photo.complaint_id != complaint_id:
        raise HTTPException(404, "Photo not found.")
    return photo


@router.get("/photos/{photo_id}")
def get_photo(complaint_id: int, photo_id: int, db: Database):
    return Response(find_photo(db, complaint_id, photo_id).image, media_type="image/jpeg")


@router.delete("/photos/{photo_id}", status_code=204)
def delete_photo(complaint_id: int, photo_id: int, db: Database):
    db.delete(find_photo(db, complaint_id, photo_id))
    db.commit()


@router.get("/export.{extension}")
def export_one_pager(complaint_id: int, extension: Literal["xlsx", "pptx"], db: Database):
    from app.features.qualtrack.one_pager.exports import excel_report, powerpoint_report

    complaint = find_complaint(db, complaint_id)
    values = draft_data(db, complaint)["values"]
    photos = photos_for(db, complaint_id)
    filename = f"qualtrack-complaint-{complaint_id}.{extension}"
    if extension == "xlsx":
        return spreadsheet_response(excel_report(complaint_id, values, photos), filename)
    return Response(powerpoint_report(complaint_id, values, photos),
                    media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
