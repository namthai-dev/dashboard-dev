import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://asic:asic@localhost:5432/asic",
)
AUTH_SECRET_KEY = os.environ.get(
    "AUTH_SECRET_KEY", "dev-only-change-me-please-use-a-secure-key"
)
AUTH_ALGORITHM = "HS256"
