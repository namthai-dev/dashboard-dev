from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.hdl_service.infras.queue import close_job_queue
from services.hdl_service.interfaces.http.router import router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Release the job queue's Redis pool when the service shuts down."""
    yield
    await close_job_queue()


def create_app() -> FastAPI:
    """Build the HDL service FastAPI application."""
    app = FastAPI(
        title="ASIC Design Flow HDL API", version="0.1.0", lifespan=lifespan
    )
    app.include_router(router)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report service liveness."""
        return {"status": "ok"}

    return app
