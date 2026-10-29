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
DV_MAX_BUNDLE_BYTES = int(os.environ.get("DV_MAX_BUNDLE_BYTES", "268435456"))
DV_MAX_UNCOMPRESSED_BYTES = int(
    os.environ.get("DV_MAX_UNCOMPRESSED_BYTES", "268435456")
)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
DV_QUEUE_NAME = os.environ.get("DV_QUEUE_NAME", "dv-jobs")
DV_RUN_TIMEOUT_SECONDS = int(os.environ.get("DV_RUN_TIMEOUT_SECONDS", "300"))
DV_RUN_CPU_SECONDS = int(os.environ.get("DV_RUN_CPU_SECONDS", "300"))
DV_RUN_MEMORY_BYTES = int(os.environ.get("DV_RUN_MEMORY_BYTES", "536870912"))
DV_RUN_FSIZE_BYTES = int(os.environ.get("DV_RUN_FSIZE_BYTES", "52428800"))
DV_RUN_MAX_PROCS = int(os.environ.get("DV_RUN_MAX_PROCS", "64"))
DV_RUN_MAX_NOFILE = int(os.environ.get("DV_RUN_MAX_NOFILE", "256"))
DV_RUN_STALE_SECONDS = int(os.environ.get("DV_RUN_STALE_SECONDS", "3600"))
DV_WORKER_MAX_JOBS = int(os.environ.get("DV_WORKER_MAX_JOBS", "2"))
DV_MAX_WAVEFORM_BYTES = int(os.environ.get("DV_MAX_WAVEFORM_BYTES", "52428800"))
DV_MAX_WAVEFORM_SIGNALS = int(os.environ.get("DV_MAX_WAVEFORM_SIGNALS", "256"))
DV_MAX_WAVEFORM_CHANGES = int(os.environ.get("DV_MAX_WAVEFORM_CHANGES", "200000"))
