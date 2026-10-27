from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import EmailStr

from services.auth_service.apps.authenticate_user import authenticate_user
from services.auth_service.apps.errors import (
    EmailAlreadyRegistered,
    InvalidCredentials,
)
from services.auth_service.apps.register_user import register_user
from services.auth_service.domains.user import User
from services.auth_service.interfaces.http.dependencies import (
    CurrentUserId,
    UserRepositoryDep,
)
from services.auth_service.interfaces.http.schemas import (
    AuthResponse,
    CredentialsRequest,
    UserResponse,
)
from services.auth_service.security import create_access_token

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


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
    user_id: CurrentUserId,
) -> UserResponse:
    """Return the signed-in user."""
    user = await repository.get_by_id(user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
        )

    return UserResponse(id=user.id, email=user.email)


@router.get("/users/lookup", response_model=UserResponse)
async def lookup_user_by_email(
    repository: UserRepositoryDep,
    current_user_id: CurrentUserId,
    email: EmailStr,
) -> UserResponse:
    """Return the user with the exact email, or 404."""
    user = await repository.get_by_email(email.strip().lower())
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserResponse(id=user.id, email=user.email)


@router.get("/users", response_model=list[UserResponse])
async def lookup_users(
    repository: UserRepositoryDep,
    current_user_id: CurrentUserId,
    ids: Annotated[list[UUID] | None, Query()] = None,
) -> list[UserResponse]:
    """Return the requested users in request order, omitting unknown ids."""
    requested_ids = ids or []
    if not 1 <= len(requested_ids) <= 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide between 1 and 100 ids",
        )
    users = {user.id: user for user in await repository.get_by_ids(requested_ids)}
    return [
        UserResponse(id=user.id, email=user.email)
        for user_id in requested_ids
        if (user := users.get(user_id)) is not None
    ]


@router.get("/users/{user_id}", response_model=UserResponse)
async def lookup_user(
    repository: UserRepositoryDep,
    current_user_id: CurrentUserId,
    user_id: UUID,
) -> UserResponse:
    """Return the user with the id, or 404."""
    user = await repository.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserResponse(id=user.id, email=user.email)
