from pydantic import BaseModel


class GreetingResponse(BaseModel):
    """HTTP representation of a greeting."""

    message: str
