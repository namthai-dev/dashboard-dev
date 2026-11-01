import logging
import subprocess
from datetime import UTC, datetime, timedelta
from typing import ClassVar
from uuid import UUID

from arq import func, run_worker
from arq.connections import RedisSettings
from arq.worker import Function

from services.synthesis_service.apps.execution import run_synthesis_job
from services.synthesis_service.apps.ports import JobLimits
from services.synthesis_service.infras.database import session_factory
from services.synthesis_service.infras.eda.yosys_tools import YosysTools
from services.synthesis_service.infras.repository import (
    SqlAlchemySynthesisRunRepository,
)
from services.synthesis_service.infras.storage import get_synthesis_storage
from services.synthesis_service.settings import (
    REDIS_URL,
    SYNTHESIS_MAX_UNCOMPRESSED_BYTES,
    SYNTHESIS_QUEUE_NAME,
    SYNTHESIS_RUN_CPU_SECONDS,
    SYNTHESIS_RUN_FSIZE_BYTES,
    SYNTHESIS_RUN_MAX_NOFILE,
    SYNTHESIS_RUN_MAX_PROCS,
    SYNTHESIS_RUN_MEMORY_BYTES,
    SYNTHESIS_RUN_STALE_SECONDS,
    SYNTHESIS_RUN_TIMEOUT_SECONDS,
    SYNTHESIS_WORKER_MAX_JOBS,
)

logger = logging.getLogger(__name__)

_VERSION_PROBES = (["yosys", "-V"], ["netlistsvg", "--version"])
_VERSION_PROBE_TIMEOUT_SECONDS = 5
_JOB_TIMEOUT_MULTIPLE = 4


def _run_limits() -> JobLimits:
    """Build the resource limits applied to each tool invocation."""
    return JobLimits(
        timeout_seconds=SYNTHESIS_RUN_TIMEOUT_SECONDS,
        cpu_seconds=SYNTHESIS_RUN_CPU_SECONDS,
        memory_bytes=SYNTHESIS_RUN_MEMORY_BYTES,
        fsize_bytes=SYNTHESIS_RUN_FSIZE_BYTES,
        max_procs=SYNTHESIS_RUN_MAX_PROCS,
        max_nofile=SYNTHESIS_RUN_MAX_NOFILE,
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


async def run_synthesis(ctx: dict, run_id: str) -> None:
    """Execute one prepared synthesis run by its UUID string."""
    async with session_factory() as session:
        await run_synthesis_job(
            UUID(run_id),
            SqlAlchemySynthesisRunRepository(session),
            get_synthesis_storage(),
            YosysTools(),
            _run_limits(),
            SYNTHESIS_MAX_UNCOMPRESSED_BYTES,
        )


async def startup(ctx: dict) -> None:
    """Fail runs left RUNNING by a dead worker and log the tool versions."""
    cutoff = datetime.now(UTC) - timedelta(seconds=SYNTHESIS_RUN_STALE_SECONDS)
    async with session_factory() as session:
        failed = await SqlAlchemySynthesisRunRepository(
            session
        ).mark_stale_runs_failed(cutoff)
    logger.info("Marked %s stale synthesis runs as failed", failed)

    for command in _VERSION_PROBES:
        _log_tool_version(command)


class WorkerSettings:
    """arq worker configuration for the synthesis queue."""

    functions: ClassVar[list[Function]] = [
        func(
            run_synthesis,
            name="run_synthesis_job",
            timeout=SYNTHESIS_RUN_TIMEOUT_SECONDS * _JOB_TIMEOUT_MULTIPLE,
            max_tries=1,
        )
    ]
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
    queue_name = SYNTHESIS_QUEUE_NAME
    max_jobs = SYNTHESIS_WORKER_MAX_JOBS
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
