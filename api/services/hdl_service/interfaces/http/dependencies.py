from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.hdl_service.apps.ports import (
    HdlRepository,
    HdlStorage,
    JobLimits,
    JobQueue,
    WaveformLimits,
)
from services.hdl_service.infras.database import get_session
from services.hdl_service.infras.queue import get_job_queue
from services.hdl_service.infras.repository import SqlAlchemyHdlRepository
from services.hdl_service.infras.storage import get_hdl_storage
from services.hdl_service.settings import (
    AUTH_ALGORITHM,
    AUTH_SECRET_KEY,
    HDL_JOB_CPU_SECONDS,
    HDL_JOB_FSIZE_BYTES,
    HDL_JOB_MAX_NOFILE,
    HDL_JOB_MAX_PROCS,
    HDL_JOB_MEMORY_BYTES,
    HDL_JOB_TIMEOUT_SECONDS,
    HDL_MAX_FILES,
    HDL_MAX_SOURCE_BYTES,
    HDL_MAX_WAVEFORM_BYTES,
    HDL_MAX_WAVEFORM_CHANGES,
    HDL_MAX_WAVEFORM_SIGNALS,
    HDL_MAX_WORKSPACE_BYTES,
    HDL_PUBLISH_MAX_BUNDLE_BYTES,
    HDL_REQUIRED_JOB_TYPES,
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_hdl_repository(session: SessionDep) -> HdlRepository:
    """Build the HDL repository for a request."""
    return SqlAlchemyHdlRepository(session, HDL_MAX_FILES, HDL_MAX_WORKSPACE_BYTES)


HdlRepositoryDep = Annotated[HdlRepository, Depends(get_hdl_repository)]

HdlStorageDep = Annotated[HdlStorage, Depends(get_hdl_storage)]

JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]


def get_waveform_limits() -> WaveformLimits:
    """Return the byte, signal, and change caps applied to waveforms."""
    return WaveformLimits(
        max_bytes=HDL_MAX_WAVEFORM_BYTES,
        max_signals=HDL_MAX_WAVEFORM_SIGNALS,
        max_changes=HDL_MAX_WAVEFORM_CHANGES,
    )


WaveformLimitsDep = Annotated[WaveformLimits, Depends(get_waveform_limits)]


def get_hdl_max_source_bytes() -> int:
    """Return the per-file source size limit in bytes."""
    return HDL_MAX_SOURCE_BYTES


MaxSourceBytesDep = Annotated[int, Depends(get_hdl_max_source_bytes)]


def get_required_job_types() -> tuple[str, ...]:
    """Return the job types a revision must have succeeded before publishing."""
    return HDL_REQUIRED_JOB_TYPES


RequiredJobTypesDep = Annotated[
    tuple[str, ...], Depends(get_required_job_types)
]


def get_max_bundle_bytes() -> int:
    """Return the byte cap applied to a deliverable bundle."""
    return HDL_PUBLISH_MAX_BUNDLE_BYTES


MaxBundleBytesDep = Annotated[int, Depends(get_max_bundle_bytes)]


def get_hdl_limits() -> JobLimits:
    """Return the resource limits applied to an EDA job."""
    return JobLimits(
        timeout_seconds=HDL_JOB_TIMEOUT_SECONDS,
        cpu_seconds=HDL_JOB_CPU_SECONDS,
        memory_bytes=HDL_JOB_MEMORY_BYTES,
        fsize_bytes=HDL_JOB_FSIZE_BYTES,
        max_procs=HDL_JOB_MAX_PROCS,
        max_nofile=HDL_JOB_MAX_NOFILE,
    )


HdlLimitsDep = Annotated[JobLimits, Depends(get_hdl_limits)]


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
