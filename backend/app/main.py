import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from app.database.migrations import initialize_database
from app.features.qualtrack.routes import router as qualtrack_router
from app.shared.vehicles.routes import router as vehicle_router
from app.core.llm import LLAMA_URL
from app.runtime.model_runtime import check_llama, qualtrack_runtime, vision_runtime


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
        status = qualtrack_runtime.status()
        status["base_url"] = LLAMA_URL
        try:
            check_llama("qualtrack")
        except HTTPException as exc:
            status.update(status="failed", error=exc.detail, llama_connected=False)
        else:
            status["llama_connected"] = True
        return status

    return app


app = create_app()
