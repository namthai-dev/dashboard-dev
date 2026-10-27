from fastapi import FastAPI

from services.auth_service.interfaces.http.router import router as auth_router
from services.hdl_service.interfaces.http.router import router as hdl_router
from services.project_service.interfaces.http.router import router as project_router
from services.rtl_service.interfaces.http.router import router as rtl_router
from services.workflow_service.interfaces.http.router import (
    router as workflow_router,
)


def create_app() -> FastAPI:
    """Build the API application hosting every service's HTTP routes."""
    app = FastAPI(title="ASIC Design Flow Dashboard API", version="0.1.0")
    app.include_router(project_router)
    app.include_router(auth_router)
    app.include_router(rtl_router)
    app.include_router(workflow_router)
    app.include_router(hdl_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report service liveness."""
        return {"status": "ok"}

    return app


app = create_app()
