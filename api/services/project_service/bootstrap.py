from fastapi import FastAPI

from services.project_service.interfaces.http.router import router


def create_app() -> FastAPI:
    """Build the project service FastAPI application."""
    app = FastAPI(title="ASIC Design Flow Dashboard API", version="0.1.0")
    app.include_router(router)
    return app
