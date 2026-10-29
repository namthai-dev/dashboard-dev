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
STA_LIBERTY_PATH = os.environ.get(
    "STA_LIBERTY_PATH",
    "/opt/pdk/sky130/sky130_fd_sc_hd__tt_025C_1v80.lib",
)
STA_MAX_BUNDLE_BYTES = int(os.environ.get("STA_MAX_BUNDLE_BYTES", "268435456"))
STA_MAX_UNCOMPRESSED_BYTES = int(
    os.environ.get("STA_MAX_UNCOMPRESSED_BYTES", "268435456")
)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
STA_QUEUE_NAME = os.environ.get("STA_QUEUE_NAME", "sta-jobs")
STA_RUN_TIMEOUT_SECONDS = int(os.environ.get("STA_RUN_TIMEOUT_SECONDS", "600"))
STA_RUN_CPU_SECONDS = int(os.environ.get("STA_RUN_CPU_SECONDS", "600"))
STA_RUN_MEMORY_BYTES = int(
    os.environ.get("STA_RUN_MEMORY_BYTES", "2147483648")
)
STA_RUN_FSIZE_BYTES = int(os.environ.get("STA_RUN_FSIZE_BYTES", "52428800"))
STA_RUN_MAX_PROCS = int(os.environ.get("STA_RUN_MAX_PROCS", "64"))
STA_RUN_MAX_NOFILE = int(os.environ.get("STA_RUN_MAX_NOFILE", "256"))
STA_RUN_STALE_SECONDS = int(os.environ.get("STA_RUN_STALE_SECONDS", "3600"))
STA_WORKER_MAX_JOBS = int(os.environ.get("STA_WORKER_MAX_JOBS", "2"))
