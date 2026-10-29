from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.dv_service.infras.queue import close_run_queue
from services.dv_service.interfaces.http.router import router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Release the run queue's Redis pool when the service shuts down."""
    yield
    await close_run_queue()


def create_app() -> FastAPI:
    """Build the DV service FastAPI application."""
    app = FastAPI(
        title="ASIC Design Flow DV API", version="0.1.0", lifespan=lifespan
    )
    app.include_router(router)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report service liveness."""
        return {"status": "ok"}

    return app
