from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.auth_service.apps.errors import EmailAlreadyRegistered
from services.auth_service.domains.user import User
from services.auth_service.infras.models import UserModel


def _to_domain(model: UserModel) -> User:
    return User(
        id=model.id,
        email=model.email,
        password_hash=model.password_hash,
        created_at=model.created_at,
    )


class SqlAlchemyUserRepository:
    """PostgreSQL-backed implementation of the user repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_email(self, email: str) -> User | None:
        model = await self._session.scalar(
            select(UserModel).where(UserModel.email == email)
        )
        return _to_domain(model) if model is not None else None

    async def get_by_id(self, user_id: UUID) -> User | None:
        model = await self._session.get(UserModel, user_id)
        return _to_domain(model) if model is not None else None

    async def get_by_ids(self, user_ids: list[UUID]) -> list[User]:
        models = await self._session.scalars(
            select(UserModel).where(UserModel.id.in_(user_ids))
        )
        return [_to_domain(model) for model in models]

    async def add(self, email: str, password_hash: str) -> User:
        model = UserModel(email=email, password_hash=password_hash)
        self._session.add(model)

        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise EmailAlreadyRegistered from error

        await self._session.refresh(model)
        return _to_domain(model)
