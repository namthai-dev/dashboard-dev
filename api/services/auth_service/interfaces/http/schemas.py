from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class CredentialsRequest(BaseModel):
    """Email and password submitted by a user."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    """Public representation of a user."""

    id: UUID
    email: str


class AuthResponse(BaseModel):
    """Access token and user returned after authentication."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse
