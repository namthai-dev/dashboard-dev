import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+asyncpg://asic:asic@localhost:5432/asic"
)
AUTH_SECRET_KEY = os.environ.get(
    "AUTH_SECRET_KEY", "dev-only-change-me-please-use-a-secure-key"
)
AUTH_ALGORITHM = "HS256"
MINIO_ENDPOINT = os.environ.get("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = os.environ.get("MINIO_ACCESS_KEY", "asic")
MINIO_SECRET_KEY = os.environ.get("MINIO_SECRET_KEY", "asic-secret")
MINIO_BUCKET = os.environ.get("MINIO_BUCKET", "asic-artifacts")
MINIO_SECURE = os.environ.get("MINIO_SECURE", "false").lower() == "true"
DFT_MAX_ARTIFACT_BYTES = int(
    os.environ.get("DFT_MAX_ARTIFACT_BYTES", "52428800")
)
DFT_MAX_BUNDLE_BYTES = int(os.environ.get("DFT_MAX_BUNDLE_BYTES", "268435456"))
DFT_MAX_UNCOMPRESSED_BYTES = int(
    os.environ.get("DFT_MAX_UNCOMPRESSED_BYTES", "268435456")
)
