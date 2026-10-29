from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.dft_service.apps.ports import DftRepository, DftStorage
from services.dft_service.infras.database import get_session
from services.dft_service.infras.repository import SqlAlchemyDftRepository
from services.dft_service.infras.storage import get_dft_storage
from services.dft_service.settings import (
    AUTH_ALGORITHM,
    AUTH_SECRET_KEY,
    DFT_MAX_ARTIFACT_BYTES,
    DFT_MAX_BUNDLE_BYTES,
    DFT_MAX_UNCOMPRESSED_BYTES,
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_dft_repository(session: SessionDep) -> DftRepository:
    """Build the DFT repository for a request."""
    return SqlAlchemyDftRepository(session)


DftRepositoryDep = Annotated[DftRepository, Depends(get_dft_repository)]

DftStorageDep = Annotated[DftStorage, Depends(get_dft_storage)]


def get_max_artifact_bytes() -> int:
    """Return the per-upload evidence size limit in bytes."""
    return DFT_MAX_ARTIFACT_BYTES


MaxArtifactBytesDep = Annotated[int, Depends(get_max_artifact_bytes)]


def get_max_bundle_bytes() -> int:
    """Return the byte cap applied to a published deliverable bundle."""
    return DFT_MAX_BUNDLE_BYTES


MaxBundleBytesDep = Annotated[int, Depends(get_max_bundle_bytes)]


def get_max_uncompressed_bytes() -> int:
    """Return the byte cap applied to an extracted upstream bundle."""
    return DFT_MAX_UNCOMPRESSED_BYTES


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
