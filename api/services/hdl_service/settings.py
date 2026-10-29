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

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
HDL_QUEUE_NAME = os.environ.get("HDL_QUEUE_NAME", "hdl-jobs")
HDL_MAX_SOURCE_BYTES = int(os.environ.get("HDL_MAX_SOURCE_BYTES", "1048576"))
HDL_MAX_WORKSPACE_BYTES = int(os.environ.get("HDL_MAX_WORKSPACE_BYTES", "10485760"))
HDL_MAX_FILES = int(os.environ.get("HDL_MAX_FILES", "1000"))
HDL_MAX_PATH_LENGTH = int(os.environ.get("HDL_MAX_PATH_LENGTH", "512"))
HDL_JOB_TIMEOUT_SECONDS = int(os.environ.get("HDL_JOB_TIMEOUT_SECONDS", "300"))
HDL_JOB_CPU_SECONDS = int(os.environ.get("HDL_JOB_CPU_SECONDS", "300"))
HDL_JOB_MEMORY_BYTES = int(os.environ.get("HDL_JOB_MEMORY_BYTES", "536870912"))
HDL_JOB_FSIZE_BYTES = int(os.environ.get("HDL_JOB_FSIZE_BYTES", "52428800"))
HDL_JOB_MAX_PROCS = int(os.environ.get("HDL_JOB_MAX_PROCS", "64"))
HDL_JOB_MAX_NOFILE = int(os.environ.get("HDL_JOB_MAX_NOFILE", "256"))
HDL_JOB_STALE_SECONDS = int(os.environ.get("HDL_JOB_STALE_SECONDS", "3600"))
HDL_WORKER_MAX_JOBS = int(os.environ.get("HDL_WORKER_MAX_JOBS", "2"))
HDL_MAX_WAVEFORM_BYTES = int(os.environ.get("HDL_MAX_WAVEFORM_BYTES", "52428800"))
HDL_MAX_WAVEFORM_SIGNALS = int(os.environ.get("HDL_MAX_WAVEFORM_SIGNALS", "256"))
HDL_MAX_WAVEFORM_CHANGES = int(os.environ.get("HDL_MAX_WAVEFORM_CHANGES", "200000"))
HDL_REQUIRED_JOB_TYPES = tuple(
    value.strip()
    for value in os.environ.get(
        "HDL_REQUIRED_JOB_TYPES", "COMPILE,SIMULATE,SYNTHESIZE"
    ).split(",")
    if value.strip()
)
HDL_PUBLISH_MAX_BUNDLE_BYTES = int(
    os.environ.get("HDL_PUBLISH_MAX_BUNDLE_BYTES", "268435456")
)
