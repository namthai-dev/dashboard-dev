from dataclasses import dataclass


@dataclass(frozen=True)
class Greeting:
    """Welcome message returned by the project service."""

    message: str
