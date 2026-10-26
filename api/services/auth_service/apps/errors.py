class EmailAlreadyRegistered(Exception):
    """Raised when an account already exists for the email."""


class InvalidCredentials(Exception):
    """Raised when an email and password pair does not match an account."""
