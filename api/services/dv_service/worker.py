import logging
import subprocess
from datetime import UTC, datetime, timedelta
from typing import ClassVar
from uuid import UUID

from arq import func, run_worker
from arq.connections import RedisSettings
from arq.worker import Function

from services.dv_service.apps.execution import run_dv_job
from services.dv_service.apps.ports import JobLimits
from services.dv_service.infras.database import session_factory
from services.dv_service.infras.eda.icarus_runner import IcarusRunner
from services.dv_service.infras.repository import SqlAlchemyDvRunRepository
from services.dv_service.infras.storage import get_dv_storage
from services.dv_service.settings import (
    DV_MAX_UNCOMPRESSED_BYTES,
    DV_QUEUE_NAME,
    DV_RUN_CPU_SECONDS,
    DV_RUN_FSIZE_BYTES,
    DV_RUN_MAX_NOFILE,
    DV_RUN_MAX_PROCS,
    DV_RUN_MEMORY_BYTES,
    DV_RUN_STALE_SECONDS,
    DV_RUN_TIMEOUT_SECONDS,
    DV_WORKER_MAX_JOBS,
    REDIS_URL,
)

logger = logging.getLogger(__name__)

_VERSION_PROBES = (["iverilog", "-V"], ["vvp", "-V"])
_VERSION_PROBE_TIMEOUT_SECONDS = 5
_JOB_TIMEOUT_MULTIPLE = 10


def _run_limits() -> JobLimits:
    """Build the resource limits applied to each testcase execution."""
    return JobLimits(
        timeout_seconds=DV_RUN_TIMEOUT_SECONDS,
        cpu_seconds=DV_RUN_CPU_SECONDS,
        memory_bytes=DV_RUN_MEMORY_BYTES,
        fsize_bytes=DV_RUN_FSIZE_BYTES,
        max_procs=DV_RUN_MAX_PROCS,
        max_nofile=DV_RUN_MAX_NOFILE,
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


async def run_dv(ctx: dict, run_id: str) -> None:
    """Execute one prepared DV run by its UUID string."""
    async with session_factory() as session:
        await run_dv_job(
            UUID(run_id),
            SqlAlchemyDvRunRepository(session),
            get_dv_storage(),
            IcarusRunner(),
            _run_limits(),
            DV_MAX_UNCOMPRESSED_BYTES,
        )


async def startup(ctx: dict) -> None:
    """Fail runs left RUNNING by a dead worker and log the toolchain versions."""
    cutoff = datetime.now(UTC) - timedelta(seconds=DV_RUN_STALE_SECONDS)
    async with session_factory() as session:
        failed = await SqlAlchemyDvRunRepository(
            session
        ).mark_stale_runs_failed(cutoff)
    logger.info("Marked %s stale DV runs as failed", failed)

    for command in _VERSION_PROBES:
        _log_tool_version(command)


class WorkerSettings:
    """arq worker configuration for the DV run queue."""

    # Each testcase may compile and simulate within the per-tool budget; the
    # backstop covers a run with several testcases without capping the count.
    functions: ClassVar[list[Function]] = [
        func(
            run_dv,
            name="run_dv_job",
            timeout=DV_RUN_TIMEOUT_SECONDS * _JOB_TIMEOUT_MULTIPLE,
            max_tries=1,
        )
    ]
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
    queue_name = DV_QUEUE_NAME
    max_jobs = DV_WORKER_MAX_JOBS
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
