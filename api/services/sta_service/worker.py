import logging
import subprocess
from datetime import UTC, datetime, timedelta
from typing import ClassVar
from uuid import UUID

from arq import func, run_worker
from arq.connections import RedisSettings
from arq.worker import Function

from services.sta_service.apps.execution import run_sta_job
from services.sta_service.apps.ports import JobLimits
from services.sta_service.infras.database import session_factory
from services.sta_service.infras.eda.opensta_tools import OpenStaTools
from services.sta_service.infras.repository import SqlAlchemyStaRunRepository
from services.sta_service.infras.storage import get_sta_storage
from services.sta_service.settings import (
    REDIS_URL,
    STA_LIBERTY_PATH,
    STA_MAX_UNCOMPRESSED_BYTES,
    STA_QUEUE_NAME,
    STA_RUN_CPU_SECONDS,
    STA_RUN_FSIZE_BYTES,
    STA_RUN_MAX_NOFILE,
    STA_RUN_MAX_PROCS,
    STA_RUN_MEMORY_BYTES,
    STA_RUN_STALE_SECONDS,
    STA_RUN_TIMEOUT_SECONDS,
    STA_WORKER_MAX_JOBS,
)

logger = logging.getLogger(__name__)

_VERSION_PROBES = (["sta", "-version"], ["yosys", "-V"])
_VERSION_PROBE_TIMEOUT_SECONDS = 5
_JOB_TIMEOUT_MULTIPLE = 4


def _run_limits() -> JobLimits:
    """Build the resource limits applied to each tool invocation."""
    return JobLimits(
        timeout_seconds=STA_RUN_TIMEOUT_SECONDS,
        cpu_seconds=STA_RUN_CPU_SECONDS,
        memory_bytes=STA_RUN_MEMORY_BYTES,
        fsize_bytes=STA_RUN_FSIZE_BYTES,
        max_procs=STA_RUN_MAX_PROCS,
        max_nofile=STA_RUN_MAX_NOFILE,
    )


def _log_tool_version(command: list[str]) -> None:
    """Log a tool's version output, tolerating a missing or hung executable."""
    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=_VERSION_PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.warning("Could not probe %s: %s", command[0], error)
        return
    logger.info("%s: %s", command[0], completed.stdout.strip() or "no output")


async def run_sta(ctx: dict, run_id: str) -> None:
    """Execute one prepared STA run by its UUID string."""
    async with session_factory() as session:
        await run_sta_job(
            UUID(run_id),
            SqlAlchemyStaRunRepository(session),
            get_sta_storage(),
            OpenStaTools(),
            _run_limits(),
            STA_LIBERTY_PATH,
            STA_MAX_UNCOMPRESSED_BYTES,
        )


async def startup(ctx: dict) -> None:
    """Fail runs left RUNNING by a dead worker and log the tool versions."""
    cutoff = datetime.now(UTC) - timedelta(seconds=STA_RUN_STALE_SECONDS)
    async with session_factory() as session:
        failed = await SqlAlchemyStaRunRepository(
            session
        ).mark_stale_runs_failed(cutoff)
    logger.info("Marked %s stale STA runs as failed", failed)

    for command in _VERSION_PROBES:
        _log_tool_version(command)


class WorkerSettings:
    """arq worker configuration for the STA queue."""

    functions: ClassVar[list[Function]] = [
        func(
            run_sta,
            name="run_sta_job",
            timeout=STA_RUN_TIMEOUT_SECONDS * _JOB_TIMEOUT_MULTIPLE,
            max_tries=1,
        )
    ]
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
    queue_name = STA_QUEUE_NAME
    max_jobs = STA_WORKER_MAX_JOBS
    allow_abort_jobs = True
    retry_jobs = False
    on_startup = startup


def main() -> None:
    """Configure INFO logging and run the worker until it is stopped."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    run_worker(WorkerSettings)


if __name__ == "__main__":
    main()
