from fastapi import FastAPI

from services.auth_service.interfaces.http.router import router


def create_app() -> FastAPI:
    """Build the auth service FastAPI application."""
    app = FastAPI(title="ASIC Design Flow Auth API", version="0.1.0")
    app.include_router(router)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report service liveness."""
        return {"status": "ok"}

    return app
