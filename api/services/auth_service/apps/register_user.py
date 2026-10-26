from services.auth_service.apps.errors import EmailAlreadyRegistered
from services.auth_service.apps.ports import UserRepository
from services.auth_service.domains.user import User
from services.auth_service.security import hash_password


async def register_user(repository: UserRepository, email: str, password: str) -> User:
    """Create a user with a hashed password."""
    normalized_email = email.strip().lower()

    if await repository.get_by_email(normalized_email) is not None:
        raise EmailAlreadyRegistered

    return await repository.add(normalized_email, hash_password(password))
