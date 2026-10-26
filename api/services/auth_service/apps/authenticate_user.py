from services.auth_service.apps.errors import InvalidCredentials
from services.auth_service.apps.ports import UserRepository
from services.auth_service.domains.user import User
from services.auth_service.security import verify_password


async def authenticate_user(
    repository: UserRepository, email: str, password: str
) -> User:
    """Return the user matching the credentials, or raise InvalidCredentials."""
    user = await repository.get_by_email(email.strip().lower())

    if user is None or not verify_password(password, user.password_hash):
        raise InvalidCredentials

    return user
