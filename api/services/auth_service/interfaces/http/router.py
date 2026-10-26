from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from services.auth_service.apps.authenticate_user import authenticate_user
from services.auth_service.apps.errors import (
    EmailAlreadyRegistered,
    InvalidCredentials,
)
from services.auth_service.apps.register_user import register_user
from services.auth_service.domains.user import User
from services.auth_service.interfaces.http.dependencies import UserRepositoryDep
from services.auth_service.interfaces.http.schemas import (
    AuthResponse,
    CredentialsRequest,
    UserResponse,
)
from services.auth_service.security import create_access_token, decode_access_token

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

bearer_scheme = HTTPBearer(auto_error=False)


def _auth_response(user: User) -> AuthResponse:
    return AuthResponse(
        access_token=create_access_token(user.id),
        user=UserResponse(id=user.id, email=user.email),
    )


@router.post(
    "/register", status_code=status.HTTP_201_CREATED, response_model=AuthResponse
)
async def register(
    payload: CredentialsRequest, repository: UserRepositoryDep
) -> AuthResponse:
    """Create an account and return an access token."""
    try:
        user = await register_user(repository, payload.email, payload.password)
    except EmailAlreadyRegistered as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        ) from error

    return _auth_response(user)


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: CredentialsRequest, repository: UserRepositoryDep
) -> AuthResponse:
    """Exchange credentials for an access token."""
    try:
        user = await authenticate_user(repository, payload.email, payload.password)
    except InvalidCredentials as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        ) from error

    return _auth_response(user)


@router.get("/me", response_model=UserResponse)
async def me(
    repository: UserRepositoryDep,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ] = None,
) -> UserResponse:
    """Return the signed-in user."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    try:
        user_id = decode_access_token(credentials.credentials)
    except jwt.InvalidTokenError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        ) from error

    user = await repository.get_by_id(user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    return UserResponse(id=user.id, email=user.email)
