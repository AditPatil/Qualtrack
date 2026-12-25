import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.database.migrations import initialize_database
from app.features.qualtrack.routes import router as qualtrack_router
from app.shared.vehicles.routes import router as vehicle_router
from app.runtime.model_runtime import qualtrack_runtime, vision_runtime, select_service


@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(initialize_database)
    try:
        yield
    finally:
        await asyncio.gather(asyncio.to_thread(qualtrack_runtime.close), asyncio.to_thread(vision_runtime.close))


def create_app():
    app = FastAPI(title="Qualtrack API", lifespan=lifespan)
    app.include_router(qualtrack_router)
    app.include_router(vehicle_router)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/model-runtime")
    def runtime_status():
        return qualtrack_runtime.status()

    return app


app = create_app()
