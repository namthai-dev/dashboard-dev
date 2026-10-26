from typing import Protocol
from uuid import UUID

from services.auth_service.domains.user import User


class UserRepository(Protocol):
    """Persistence port for users."""

    async def get_by_email(self, email: str) -> User | None: ...

    async def get_by_id(self, user_id: UUID) -> User | None: ...

    async def get_by_ids(self, user_ids: list[UUID]) -> list[User]: ...

    async def add(self, email: str, password_hash: str) -> User: ...
