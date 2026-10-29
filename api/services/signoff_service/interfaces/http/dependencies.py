from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.signoff_service.apps.ports import SignoffRepository
from services.signoff_service.infras.database import get_session
from services.signoff_service.infras.repository import (
    SqlAlchemySignoffRepository,
)
from services.signoff_service.settings import AUTH_ALGORITHM, AUTH_SECRET_KEY

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_signoff_repository(session: SessionDep) -> SignoffRepository:
    """Build the signoff repository for a request."""
    return SqlAlchemySignoffRepository(session)


SignoffRepositoryDep = Annotated[
    SignoffRepository, Depends(get_signoff_repository)
]


def get_current_user_id(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ],
) -> UUID:
    """Return the authenticated user id or raise 401."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )
    try:
        payload = jwt.decode(
            credentials.credentials,
            AUTH_SECRET_KEY,
            algorithms=[AUTH_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        return UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        ) from error


CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]
