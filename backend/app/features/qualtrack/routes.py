"""Qualtrack's API entry point."""

from fastapi import APIRouter

from app.features.qualtrack.tasks import router as tasks_router
from app.features.qualtrack.complaints import router as complaints_router
from app.features.qualtrack.chat.routes import router as chat_router
from app.features.qualtrack.one_pager.routes import router as one_pager_router

router = APIRouter()
router.include_router(tasks_router)
router.include_router(complaints_router)
router.include_router(chat_router)
router.include_router(one_pager_router)
