import logging
import subprocess
from datetime import UTC, datetime, timedelta
from typing import ClassVar
from uuid import UUID

from arq import func, run_worker
from arq.connections import RedisSettings
from arq.worker import Function

from services.hdl_service.apps.job_runner import run_job
from services.hdl_service.apps.ports import JobLimits
from services.hdl_service.infras.database import session_factory
from services.hdl_service.infras.eda.toolchain import build_toolchain
from services.hdl_service.infras.repository import SqlAlchemyHdlRepository
from services.hdl_service.infras.storage import get_hdl_storage
from services.hdl_service.settings import (
    HDL_JOB_CPU_SECONDS,
    HDL_JOB_FSIZE_BYTES,
    HDL_JOB_MAX_NOFILE,
    HDL_JOB_MAX_PROCS,
    HDL_JOB_MEMORY_BYTES,
    HDL_JOB_STALE_SECONDS,
    HDL_JOB_TIMEOUT_SECONDS,
    HDL_MAX_FILES,
    HDL_MAX_WORKSPACE_BYTES,
    HDL_QUEUE_NAME,
    HDL_WORKER_MAX_JOBS,
    REDIS_URL,
)

logger = logging.getLogger(__name__)

_VERSION_PROBES = (["iverilog", "-V"], ["yosys", "-V"], ["netlistsvg", "--version"])
_VERSION_PROBE_TIMEOUT_SECONDS = 5


def _job_limits() -> JobLimits:
    """Build the resource limits applied to each job from settings."""
    return JobLimits(
        timeout_seconds=HDL_JOB_TIMEOUT_SECONDS,
        cpu_seconds=HDL_JOB_CPU_SECONDS,
        memory_bytes=HDL_JOB_MEMORY_BYTES,
        fsize_bytes=HDL_JOB_FSIZE_BYTES,
        max_procs=HDL_JOB_MAX_PROCS,
        max_nofile=HDL_JOB_MAX_NOFILE,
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


async def run_hdl_job(ctx: dict, job_id: str) -> None:
    """Execute one queued HDL job by its UUID string."""
    async with session_factory() as session:
        repository = SqlAlchemyHdlRepository(
            session, HDL_MAX_FILES, HDL_MAX_WORKSPACE_BYTES
        )
        await run_job(
            UUID(job_id),
            repository,
            get_hdl_storage(),
            build_toolchain(),
            _job_limits(),
        )


async def startup(ctx: dict) -> None:
    """Fail jobs left RUNNING by a dead worker and log the EDA tool versions."""
    cutoff = datetime.now(UTC) - timedelta(seconds=HDL_JOB_STALE_SECONDS)
    async with session_factory() as session:
        repository = SqlAlchemyHdlRepository(
            session, HDL_MAX_FILES, HDL_MAX_WORKSPACE_BYTES
        )
        failed = await repository.mark_stale_jobs_failed(cutoff)
    logger.info("Marked %s stale HDL jobs as failed", failed)

    for command in _VERSION_PROBES:
        _log_tool_version(command)


class WorkerSettings:
    """arq worker configuration for the HDL job queue."""

    # A job runs at most two tool invocations (compile+vvp or yosys+netlistsvg)
    # plus two 5 s version probes, so the backstop must exceed the per-tool budget.
    functions: ClassVar[list[Function]] = [
        func(run_hdl_job, timeout=HDL_JOB_TIMEOUT_SECONDS * 3, max_tries=1)
    ]
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
    queue_name = HDL_QUEUE_NAME
    max_jobs = HDL_WORKER_MAX_JOBS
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
