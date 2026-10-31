from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.workflow_service.apps.ports import (
    FlowRepository,
    HandoffRepository,
    SignoffApprovalRepository,
)
from services.workflow_service.infras.database import get_session
from services.workflow_service.infras.repository import (
    SqlAlchemyFlowRepository,
    SqlAlchemyHandoffRepository,
    SqlAlchemySignoffApprovalRepository,
)
from services.workflow_service.settings import AUTH_ALGORITHM, AUTH_SECRET_KEY

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)


def get_handoff_repository(session: SessionDep) -> HandoffRepository:
    """Build the handoff repository for a request."""
    return SqlAlchemyHandoffRepository(session)


HandoffRepositoryDep = Annotated[
    HandoffRepository, Depends(get_handoff_repository)
]


def get_flow_repository(session: SessionDep) -> FlowRepository:
    """Build the flow repository for a request."""
    return SqlAlchemyFlowRepository(session)


FlowRepositoryDep = Annotated[FlowRepository, Depends(get_flow_repository)]


def get_signoff_approval_repository(
    session: SessionDep,
) -> SignoffApprovalRepository:
    """Build the signoff approval repository for a request."""
    return SqlAlchemySignoffApprovalRepository(session)


SignoffApprovalRepositoryDep = Annotated[
    SignoffApprovalRepository, Depends(get_signoff_approval_repository)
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
