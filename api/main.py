from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.auth_service.interfaces.http.router import router as auth_router
from services.dft_service.interfaces.http.router import router as dft_router
from services.dv_service.infras.queue import close_run_queue
from services.dv_service.interfaces.http.router import router as dv_router
from services.hdl_service.infras.queue import close_job_queue
from services.hdl_service.interfaces.http.router import router as hdl_router
from services.pnr_service.infras.queue import close_pnr_queue
from services.pnr_service.interfaces.http.router import router as pnr_router
from services.project_service.interfaces.http.router import router as project_router
from services.rtl_service.interfaces.http.router import router as rtl_router
from services.signoff_service.interfaces.http.router import (
    router as signoff_router,
)
from services.sta_service.interfaces.http.router import router as sta_router
from services.synthesis_service.infras.queue import close_synthesis_queue
from services.synthesis_service.interfaces.http.router import (
    router as synthesis_router,
)
from services.workflow_service.interfaces.http.router import (
    router as workflow_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Release process-wide resources when the API shuts down."""
    yield
    await close_job_queue()
    await close_run_queue()
    await close_synthesis_queue()
    await close_pnr_queue()


def create_app() -> FastAPI:
    """Build the API application hosting every service's HTTP routes."""
    app = FastAPI(
        title="ASIC Design Flow Dashboard API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(project_router)
    app.include_router(auth_router)
    app.include_router(rtl_router)
    app.include_router(workflow_router)
    app.include_router(hdl_router)
    app.include_router(dv_router)
    app.include_router(synthesis_router)
    app.include_router(dft_router)
    app.include_router(sta_router)
    app.include_router(pnr_router)
    app.include_router(signoff_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report service liveness."""
        return {"status": "ok"}

    return app


app = create_app()
