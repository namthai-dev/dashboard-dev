from fastapi import FastAPI

from services.rtl_service.interfaces.http.router import router


def create_app() -> FastAPI:
    """Build the RTL service FastAPI application."""
    app = FastAPI(title="ASIC Design Flow RTL API", version="0.1.0")
    app.include_router(router)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report service liveness."""
        return {"status": "ok"}

    return app
