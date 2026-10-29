from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.sta_service.apps.ports import RunQueue, StaRunRepository, StaStorage
from services.sta_service.infras.database import get_session
from services.sta_service.infras.queue import get_sta_queue
from services.sta_service.infras.repository import SqlAlchemyStaRunRepository
from services.sta_service.infras.storage import get_sta_storage
from services.sta_service.settings import (
    AUTH_ALGORITHM,
    AUTH_SECRET_KEY,
    STA_MAX_BUNDLE_BYTES,
    STA_MAX_UNCOMPRESSED_BYTES,
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_sta_run_repository(session: SessionDep) -> StaRunRepository:
    """Build the STA run repository for a request."""
    return SqlAlchemyStaRunRepository(session)


StaRunRepositoryDep = Annotated[StaRunRepository, Depends(get_sta_run_repository)]

StaStorageDep = Annotated[StaStorage, Depends(get_sta_storage)]

RunQueueDep = Annotated[RunQueue, Depends(get_sta_queue)]


def get_max_bundle_bytes() -> int:
    """Return the byte cap applied to a deliverable bundle."""
    return STA_MAX_BUNDLE_BYTES


MaxBundleBytesDep = Annotated[int, Depends(get_max_bundle_bytes)]


def get_max_uncompressed_bytes() -> int:
    """Return the byte cap applied to an extracted deliverable bundle."""
    return STA_MAX_UNCOMPRESSED_BYTES


MaxUncompressedBytesDep = Annotated[int, Depends(get_max_uncompressed_bytes)]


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
