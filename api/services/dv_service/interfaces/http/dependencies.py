from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.dv_service.apps.ports import (
    DvRunRepository,
    DvStorage,
    RunQueue,
    WaveformLimits,
)
from services.dv_service.infras.database import get_session
from services.dv_service.infras.queue import get_run_queue
from services.dv_service.infras.repository import SqlAlchemyDvRunRepository
from services.dv_service.infras.storage import get_dv_storage
from services.dv_service.settings import (
    AUTH_ALGORITHM,
    AUTH_SECRET_KEY,
    DV_MAX_BUNDLE_BYTES,
    DV_MAX_UNCOMPRESSED_BYTES,
    DV_MAX_WAVEFORM_BYTES,
    DV_MAX_WAVEFORM_CHANGES,
    DV_MAX_WAVEFORM_SIGNALS,
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_dv_run_repository(session: SessionDep) -> DvRunRepository:
    """Build the DV run repository for a request."""
    return SqlAlchemyDvRunRepository(session)


DvRunRepositoryDep = Annotated[DvRunRepository, Depends(get_dv_run_repository)]

DvStorageDep = Annotated[DvStorage, Depends(get_dv_storage)]

RunQueueDep = Annotated[RunQueue, Depends(get_run_queue)]


def get_max_bundle_bytes() -> int:
    """Return the byte cap applied to a downloaded deliverable bundle."""
    return DV_MAX_BUNDLE_BYTES


MaxBundleBytesDep = Annotated[int, Depends(get_max_bundle_bytes)]


def get_max_uncompressed_bytes() -> int:
    """Return the byte cap applied to an extracted deliverable bundle."""
    return DV_MAX_UNCOMPRESSED_BYTES


MaxUncompressedBytesDep = Annotated[int, Depends(get_max_uncompressed_bytes)]


def get_waveform_limits() -> WaveformLimits:
    """Return the byte, signal, and change caps applied to waveforms."""
    return WaveformLimits(
        max_bytes=DV_MAX_WAVEFORM_BYTES,
        max_signals=DV_MAX_WAVEFORM_SIGNALS,
        max_changes=DV_MAX_WAVEFORM_CHANGES,
    )


WaveformLimitsDep = Annotated[WaveformLimits, Depends(get_waveform_limits)]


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
