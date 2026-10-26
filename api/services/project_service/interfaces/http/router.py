from fastapi import APIRouter

from services.project_service.apps.get_greeting import get_greeting
from services.project_service.interfaces.http.schemas import GreetingResponse

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    """Report service liveness."""
    return {"status": "ok"}


@router.get("/api/v1/hello", response_model=GreetingResponse)
def hello() -> GreetingResponse:
    """Return the greeting displayed on the dashboard home page."""
    greeting = get_greeting()
    return GreetingResponse(message=greeting.message)
