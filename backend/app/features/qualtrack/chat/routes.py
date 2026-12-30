import asyncio
import logging
from contextlib import asynccontextmanager, closing, suppress
from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field, StringConstraints

from app.runtime.model_runtime import vision_runtime, open_chat_session, qualtrack_runtime
from app.features.qualtrack.chat import attachment_store as attachments
from app.features.qualtrack.chat.attachment_extract import EXTENSIONS, MAX_BYTES, extract
from app.features.qualtrack.insights import InsightFilters
from app.features.qualtrack.tasks import require_enabled

log = logging.getLogger(__name__)


def active_sessions():
    with qualtrack_runtime.condition:
        qualtrack_runtime.expire_leases()
        return {str(token) for token in qualtrack_runtime.leases}


async def sweep_expired():
    while True:
        try:
            await asyncio.to_thread(attachments.sweep, active_sessions)
        except Exception:
            log.exception("Could not clean up expired QualTrack attachments")
        await asyncio.sleep(10)


@asynccontextmanager
async def attachment_lifecycle(_app):
    task = asyncio.create_task(sweep_expired())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        try:
            await asyncio.to_thread(attachments.sweep, set)
        except Exception:
            log.exception("Could not clean up QualTrack attachments during shutdown")


router = APIRouter(prefix="/api/qualtrack", dependencies=[Depends(require_enabled)], lifespan=attachment_lifecycle)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=900)]


class ChatRequest(BaseModel):
    session_id: UUID
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=700)]
    filters: InsightFilters = Field(default_factory=InsightFilters)
    history: list[ChatTurn] = Field(default_factory=list, max_length=4)
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=attachments.MAX_ATTACHMENTS)


@router.post("/chat/sessions/{token}")
def begin_session(token: UUID):
    return open_chat_session(token)


@router.post("/chat/sessions/{token}/heartbeat")
def renew_session(token: UUID):
    return qualtrack_runtime.lease(token)


@router.post("/chat/sessions/{token}/end", status_code=204) 
def end_session(token: UUID):
    qualtrack_runtime.release_lease(token)
    attachments.sweep(active_sessions)


@router.post("/chat/sessions/{token}/attachments", status_code=201)
def upload_attachment(token: UUID, file: UploadFile):
    qualtrack_runtime.check_lease(token)
    filename = PurePosixPath((file.filename or "").replace("\\", "/")).name
    if len(filename) > 240 or any(ord(char) < 32 for char in filename):
        raise HTTPException(422, "The attachment filename is invalid.")
    extension = PurePosixPath(filename).suffix.casefold()
    if extension not in EXTENSIONS:
        raise HTTPException(422, "Choose an XLSX, DOCX, PPTX, PDF or CSV file.")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Choose a file up to 20 MB.")
    session = str(token)
    with attachments.storage_lock:
        qualtrack_runtime.check_lease(token)
        existing = attachments.duplicate(session, data, extension)
        if existing:
            return {**existing, "duplicate": True}
    try:
        extracted = extract(data, extension)
    except ImportError as exc:
        log.exception("QualTrack attachment parser dependency is missing")
        raise HTTPException(503, "The document parser is unavailable. Check the backend dependencies.") from exc
    except ValueError as exc:
        # Use messages defined by the upload validator. Third-party errors may
        # include document content or internal details.
        detail = str(exc)
        if not detail.startswith(("Choose ", "This ", "The Office ", "The file ", "No content ")):
            detail = "The document could not be read. Check that it opens in its original application."
        raise HTTPException(422, detail) from exc
    except Exception as exc:
        log.exception("Could not parse QualTrack attachment")
        raise HTTPException(422, "The document could not be read. Check that it opens in its original application.") from exc
    with attachments.storage_lock:
        qualtrack_runtime.check_lease(token)
        try:
            attachment = attachments.save(session, filename, extension, data, extracted)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    if extension in {".xlsx", ".csv"} and extracted.tables and not attachment.get("duplicate"):
        try:
            qualtrack_runtime.call("review_attachment", session, attachment["id"], lease=token)
        except (HTTPException, RuntimeError):
            # The extracted table is usable, and the worker can retry review when asked.
            log.debug("Attachment header review deferred", exc_info=True)
    return attachment


@router.delete("/chat/sessions/{token}/attachments/{document_id}", status_code=204)
def remove_attachment(token: UUID, document_id: UUID):
    qualtrack_runtime.check_lease(token)
    attachments.delete(str(token), str(document_id))


def verify_attachments(token, session, ids):
    qualtrack_runtime.check_lease(token)
    if not (attachments.DATA / "attachments.db").is_file():
        raise HTTPException(404, "An attachment is unavailable in this chat.")
    with closing(attachments.database(readonly=True)) as db:
        if len(attachments.owned_documents(db, session, ids)) != len(ids):
            raise HTTPException(404, "An attachment is unavailable in this chat.")


@router.post("/chat")
def ask(request: ChatRequest):
    token = request.session_id
    filters = request.filters.model_dump(mode="json", exclude_none=True)
    history = [turn.model_dump() for turn in request.history]
    ids = tuple(dict.fromkeys(map(str, request.attachment_ids)))
    try:
        if not ids:
            return qualtrack_runtime.call("ask", request.question, filters, history, lease=token)
        session = str(token)
        verify_attachments(token, session, ids)
        prepared = qualtrack_runtime.call(
            "prepare_attachments", session, ids, request.question, filters, history, lease=token,
        )
        if "tracker_only" in prepared:
            return prepared["tracker_only"]
        if "direct_answer" in prepared:
            verify_attachments(token, session, ids)
            return prepared["direct_answer"]
        asset = prepared.pop("asset")
        if asset:
            try:
                image = attachments.image_preview(session, ids, asset.pop("asset_id"))
                if image:
                    observation = vision_runtime.call(
                        "ask_image", image, "image/jpeg", request.question, [],
                    )
                    prepared["evidence"].insert(0, {**asset, "excerpt": observation[:750]})
            except (HTTPException, OSError, RuntimeError):
                prepared["warnings"].append("The vision model could not read the selected attachment image.")
        verify_attachments(token, session, ids)
        result = qualtrack_runtime.call(
            "answer_attachments", request.question, prepared, lease=token,
        )
        verify_attachments(token, session, ids)
        return result
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc

