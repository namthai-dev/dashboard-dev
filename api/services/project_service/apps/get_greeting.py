from services.project_service.domains.greeting import Greeting


def get_greeting() -> Greeting:
    """Return the welcome greeting for the dashboard home page."""
    return Greeting(message="Hello World from the ASIC Dashboard API")
