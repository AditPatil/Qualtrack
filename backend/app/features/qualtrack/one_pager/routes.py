from io import BytesIO
from pathlib import PurePath
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import func, select, update

from app.database.session import begin_write
from app.database.master_data import resolve_master
from app.database.models import FailureMode
from app.features.qualtrack.tasks import Database, shop_names, now, require_enabled
from app.features.qualtrack.complaints import spreadsheet_response
from app.features.qualtrack.models import (
    Complaint, ComplaintOnePager, ComplaintOnePagerPhoto, ComplaintShopWork, Investigation, PhotoSelection,
)
from app.features.qualtrack.one_pager.layout import FIELD_LIMITS, LONG_FIELDS, PHOTO_LABELS, PHOTOS_PER_CATEGORY, SECTIONS, SHOP_WORK_FIELDS, initial_values
from app.features.qualtrack.one_pager.work import photo_info, work_history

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
    complaint = db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(404, "Complaint not found.")
    return complaint


def photos_for(db, complaint_id):
    return db.scalars(
        select(ComplaintOnePagerPhoto)
        .where(ComplaintOnePagerPhoto.complaint_id == complaint_id, ComplaintOnePagerPhoto.included.is_(True))
        .order_by(ComplaintOnePagerPhoto.id)
    ).all()


def draft_data(db, complaint):
    draft = db.get(ComplaintOnePager, complaint.id)
    defaults = initial_values(complaint)
    overrides = draft.overrides if draft else {}
    task = complaint.task
    return {
        "id": complaint.id, "model": complaint.model, "shop_id": task.shop if task else None,
        "shop": shop_names(db).get(task.shop) if task else None,
        "sections": [{"label": title, "fields": [
            {"key": key, "label": label, "limit": FIELD_LIMITS[key], "multiline": key in LONG_FIELDS}
            for key, label in fields
        ]} for title, fields in SECTIONS],
        "values": {**defaults, **overrides}, "defaults": defaults, "overrides": overrides,
        "version": draft.version if draft else 0,
        "photo_categories": PHOTO_LABELS, "photo_limit": PHOTOS_PER_CATEGORY,
        "photos": [photo_info(photo) for photo in photos_for(db, complaint.id)],
        "work_history": work_history(db, [complaint.id])[complaint.id],
    }


@router.get("")
def get_one_pager(complaint_id: int, db: Database):
    return draft_data(db, find_complaint(db, complaint_id))


@router.put("")
def save_one_pager(complaint_id: int, payload: DraftUpdate, db: Database):
    begin_write(db)
    complaint = find_complaint(db, complaint_id)
    if payload.version:
        statement = (update(ComplaintOnePager)
                     .where(ComplaintOnePager.complaint_id == complaint_id, ComplaintOnePager.version == payload.version)
                     .values(overrides=payload.overrides, version=payload.version + 1, updated_at=now()))
        if not db.execute(statement).rowcount:
            raise HTTPException(409, "This one-pager changed. Reload it before saving again.")
    else:
        if db.get(ComplaintOnePager, complaint_id):
            raise HTTPException(409, "This one-pager changed. Reload it before saving again.")
        db.add(ComplaintOnePager(complaint_id=complaint_id, overrides=payload.overrides, version=1, updated_at=now()))
    db.commit()
    return draft_data(db, complaint)


def next_id(db, table, complaint_id):
    # All photo and work mutations hold the writer lock.
    last = db.scalar(select(func.max(table.id)).where(table.complaint_id == complaint_id))
    return (last or 0) + 1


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
    begin_write(db)
    find_complaint(db, complaint_id)
    count = db.scalar(select(func.count()).select_from(ComplaintOnePagerPhoto).where(
        ComplaintOnePagerPhoto.complaint_id == complaint_id, ComplaintOnePagerPhoto.category == category,
        ComplaintOnePagerPhoto.included.is_(True),
    ))
    if count >= PHOTOS_PER_CATEGORY:
        raise HTTPException(409, f"Each section accepts up to {PHOTOS_PER_CATEGORY} photos.")
    name = PurePath((file.filename or "Photo").replace("\\", "/")).name[:255] or "Photo"
    photo = ComplaintOnePagerPhoto(id=next_id(db, ComplaintOnePagerPhoto, complaint_id),
                                    complaint_id=complaint_id, category=category, filename=name,
                                  width=width, height=height, image=data)
    db.add(photo)
    db.commit()
    return photo_info(photo)


def find_photo(db, complaint_id, photo_id):
    photo = db.get(ComplaintOnePagerPhoto, (complaint_id, photo_id))
    if photo is None or photo.complaint_id != complaint_id:
        raise HTTPException(404, "Photo not found.")
    return photo


@router.get("/photos/{photo_id}")
def get_photo(complaint_id: int, photo_id: int, db: Database):
    return Response(find_photo(db, complaint_id, photo_id).image, media_type="image/jpeg")


@router.delete("/photos/{photo_id}", status_code=204)
def delete_photo(complaint_id: int, photo_id: int, db: Database, version: int | None = None):
    begin_write(db)
    photo = find_photo(db, complaint_id, photo_id)
    if photo.work_id is not None:
        if photo.included:
            draft = db.get(ComplaintOnePager, complaint_id)
            if version is not None and (draft.version if draft else 0) != version:
                raise HTTPException(409, "The one-pager changed. Reload it before removing this photo.")
            photo.included = False
            db.execute(update(ComplaintOnePager).where(ComplaintOnePager.complaint_id == complaint_id)
                       .values(version=ComplaintOnePager.version + 1, updated_at=now()))
    else:
        db.delete(photo)
    db.commit()


class WorkPhoto(BaseModel):
    caption: str = Field(default="", max_length=500)
    stage: Literal["before", "after", "other"] = "other"
    included: bool = True


class WorkUpdate(BaseModel):
    request_id: UUID
    version: int = Field(ge=0)
    task_id: int = Field(gt=0)
    shop: str = Field(max_length=30)
    author: str = Field(default="", max_length=120)
    changes: dict[str, str] = Field(default_factory=dict)
    selected_existing: list[int] = Field(max_length=PHOTOS_PER_CATEGORY)
    photos: list[WorkPhoto] = Field(default_factory=list, max_length=8)

    @field_validator("changes")
    @classmethod
    def validate_changes(cls, values):
        for key, value in values.items():
            if key not in SHOP_WORK_FIELDS or len(value) > FIELD_LIMITS[key]:
                raise ValueError(f"Invalid shop work field {key}.")
        return values


def work_data(db, complaint):
    draft = draft_data(db, complaint)
    fields = {field["key"]: field for section in draft["sections"] for field in section["fields"]}
    return {**draft, "work_fields": [fields[key] for key in SHOP_WORK_FIELDS]}


@router.get("/shop-work")
def get_shop_work(complaint_id: int, db: Database):
    return work_data(db, find_complaint(db, complaint_id))


@router.post("/shop-work", status_code=201)
def save_shop_work(complaint_id: int, db: Database, payload: Annotated[str, Form()],
                   files: Annotated[list[UploadFile] | None, File()] = None):
    try:
        submission = WorkUpdate.model_validate_json(payload)
    except ValidationError as exc:
        raise HTTPException(422, "Invalid shop work details. Check the fields and photo selections.") from exc
    files = files or []
    if len(files) != len(submission.photos):
        raise HTTPException(422, "Each uploaded photo requires its own description and selection.")
    # Decode every upload before taking the write lock; no partial work or photos survive a failure.
    images = [photo_content(file) for file in files]
    begin_write(db)
    complaint = find_complaint(db, complaint_id)
    prior = db.scalar(select(ComplaintShopWork).where(ComplaintShopWork.request_id == str(submission.request_id)))
    if prior:
        if prior.complaint_id != complaint_id:
            raise HTTPException(409, "This work update identifier is already in use.")
        db.rollback()
        return work_data(db, complaint)
    task = complaint.task
    if not task or task.id != submission.task_id or task.shop != submission.shop:
        raise HTTPException(409, "The complaint is no longer assigned to this shop. Refresh the issue.")
    draft = db.get(ComplaintOnePager, complaint_id)
    if (draft.version if draft else 0) != submission.version:
        raise HTTPException(409, "The one-pager changed. Reload the work editor before saving again.")

    existing = db.scalars(select(ComplaintOnePagerPhoto).where(
        ComplaintOnePagerPhoto.complaint_id == complaint_id, ComplaintOnePagerPhoto.category == "plant_action"
    )).all()
    work_photos = [photo for photo in existing if photo.work_id is not None]
    selected = set(submission.selected_existing)
    if not selected.issubset({photo.id for photo in work_photos}):
        raise HTTPException(422, "Select only photographs from this complaint's shop work history.")
    ordinary_count = sum(photo.work_id is None and photo.included for photo in existing)
    if ordinary_count + len(selected) + sum(photo.included for photo in submission.photos) > PHOTOS_PER_CATEGORY:
        raise HTTPException(409, f"The one-pager supports up to {PHOTOS_PER_CATEGORY} selected plant action photos. Deselect photos before adding more.")

    defaults = initial_values(complaint)
    overrides = dict(draft.overrides) if draft else {}
    current = {**defaults, **overrides}
    changes = {key: value for key, value in submission.changes.items() if value != current[key]}
    changed_selection = selected != {photo.id for photo in work_photos if photo.included}
    if not changes and not files and not changed_selection:
        raise HTTPException(422, "Enter work details, add photos, or change the one-pager photo selection.")
    if changes:
        if complaint.findings is None:
            complaint.findings = Investigation(origin="shop")
        for key, value in changes.items():
            if key == "failure_mode":
                mode = resolve_master(db, FailureMode, value)
                complaint.findings.mode = mode
                complaint.findings.failure_mode_cleared = mode is None
            else:
                setattr(complaint.findings, key, value)
            overrides.pop(key, None)
    timestamp = now()
    if draft:
        draft.overrides = overrides
        draft.version += 1
        draft.updated_at = timestamp
    else:
        db.add(ComplaintOnePager(complaint_id=complaint_id, overrides=overrides, version=1, updated_at=timestamp))

    record = ComplaintShopWork(id=next_id(db, ComplaintShopWork, complaint_id),
                               request_id=str(submission.request_id), complaint_id=complaint_id,
                               shop_id=task.shop_id, author=submission.author.strip(), changes=changes,
                               previous_values={key: current[key] for key in changes}, created_at=timestamp)
    db.add(record)
    db.flush()
    for photo in work_photos:
        photo.included = photo.id in selected
    for file, metadata, (width, height, data) in zip(files, submission.photos, images):
        name = PurePath((file.filename or "Photo").replace("\\", "/")).name[:255] or "Photo"
        photo = ComplaintOnePagerPhoto(id=next_id(db, ComplaintOnePagerPhoto, complaint_id),
                                    complaint_id=complaint_id, category="plant_action", filename=name,
                                       width=width, height=height, image=data, work_id=record.id, caption=metadata.caption.strip(),
                                       stage=metadata.stage, included=metadata.included)
        db.add(photo)
        db.flush()
        if photo.included:
            selected.add(photo.id)
    db.add_all(PhotoSelection(complaint_id=complaint_id, work_id=record.id, photo_id=key)
               for key in selected)
    db.commit()
    return work_data(db, complaint)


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
