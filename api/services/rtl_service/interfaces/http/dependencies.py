from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.rtl_service.apps.ports import ArtifactStorage, RtlRepository
from services.rtl_service.infras.database import get_session
from services.rtl_service.infras.repository import SqlAlchemyRtlRepository
from services.rtl_service.infras.storage import get_artifact_storage
from services.rtl_service.settings import (
    AUTH_ALGORITHM,
    AUTH_SECRET_KEY,
    MAX_ARTIFACT_BYTES,
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_rtl_repository(session: SessionDep) -> RtlRepository:
    """Build the RTL repository for a request."""
    return SqlAlchemyRtlRepository(session)


RtlRepositoryDep = Annotated[RtlRepository, Depends(get_rtl_repository)]

ArtifactStorageDep = Annotated[ArtifactStorage, Depends(get_artifact_storage)]


def get_max_artifact_bytes() -> int:
    """Return the upload size limit in bytes."""
    return MAX_ARTIFACT_BYTES


MaxArtifactBytesDep = Annotated[int, Depends(get_max_artifact_bytes)]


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
