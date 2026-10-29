from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.pnr_service.apps.ports import PnrRunRepository, PnrStorage, RunQueue
from services.pnr_service.infras.database import get_session
from services.pnr_service.infras.queue import get_pnr_queue
from services.pnr_service.infras.repository import SqlAlchemyPnrRunRepository
from services.pnr_service.infras.storage import get_pnr_storage
from services.pnr_service.settings import (
    AUTH_ALGORITHM,
    AUTH_SECRET_KEY,
    PNR_MAX_BUNDLE_BYTES,
    PNR_MAX_UNCOMPRESSED_BYTES,
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_pnr_run_repository(session: SessionDep) -> PnrRunRepository:
    """Build the PnR run repository for a request."""
    return SqlAlchemyPnrRunRepository(session)


PnrRunRepositoryDep = Annotated[PnrRunRepository, Depends(get_pnr_run_repository)]

PnrStorageDep = Annotated[PnrStorage, Depends(get_pnr_storage)]

RunQueueDep = Annotated[RunQueue, Depends(get_pnr_queue)]


def get_max_bundle_bytes() -> int:
    """Return the byte cap applied to a deliverable bundle."""
    return PNR_MAX_BUNDLE_BYTES


MaxBundleBytesDep = Annotated[int, Depends(get_max_bundle_bytes)]


def get_max_uncompressed_bytes() -> int:
    """Return the byte cap applied to an extracted deliverable bundle."""
    return PNR_MAX_UNCOMPRESSED_BYTES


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
