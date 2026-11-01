import logging
import subprocess
from datetime import UTC, datetime, timedelta
from typing import ClassVar
from uuid import UUID

from arq import func, run_worker
from arq.connections import RedisSettings
from arq.worker import Function

from services.pnr_service.apps.execution import run_pnr_job
from services.pnr_service.apps.ports import JobLimits
from services.pnr_service.infras.database import session_factory
from services.pnr_service.infras.eda.openroad_tools import OpenRoadTools
from services.pnr_service.infras.repository import SqlAlchemyPnrRunRepository
from services.pnr_service.infras.storage import get_pnr_storage
from services.pnr_service.settings import (
    PDK_ROOT,
    PNR_FLOW_SCRIPT,
    PNR_MAX_UNCOMPRESSED_BYTES,
    PNR_QUEUE_NAME,
    PNR_RUN_CPU_SECONDS,
    PNR_RUN_FSIZE_BYTES,
    PNR_RUN_MAX_NOFILE,
    PNR_RUN_MAX_PROCS,
    PNR_RUN_MEMORY_BYTES,
    PNR_RUN_STALE_SECONDS,
    PNR_RUN_TIMEOUT_SECONDS,
    PNR_WORKER_MAX_JOBS,
    REDIS_URL,
)

logger = logging.getLogger(__name__)

_VERSION_PROBES = (["openroad", "-version"], ["yosys", "-V"])
_VERSION_PROBE_TIMEOUT_SECONDS = 5
_JOB_TIMEOUT_MULTIPLE = 2


def _run_limits() -> JobLimits:
    """Build the resource limits applied to each tool invocation."""
    return JobLimits(
        timeout_seconds=PNR_RUN_TIMEOUT_SECONDS,
        cpu_seconds=PNR_RUN_CPU_SECONDS,
        memory_bytes=PNR_RUN_MEMORY_BYTES,
        fsize_bytes=PNR_RUN_FSIZE_BYTES,
        max_procs=PNR_RUN_MAX_PROCS,
        max_nofile=PNR_RUN_MAX_NOFILE,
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


async def run_pnr(ctx: dict, run_id: str) -> None:
    """Execute one prepared PnR run by its UUID string."""
    async with session_factory() as session:
        await run_pnr_job(
            UUID(run_id),
            SqlAlchemyPnrRunRepository(session),
            get_pnr_storage(),
            OpenRoadTools(),
            _run_limits(),
            PDK_ROOT,
            PNR_FLOW_SCRIPT,
            PNR_MAX_UNCOMPRESSED_BYTES,
        )


async def startup(ctx: dict) -> None:
    """Fail runs left RUNNING by a dead worker and log the tool versions."""
    cutoff = datetime.now(UTC) - timedelta(seconds=PNR_RUN_STALE_SECONDS)
    async with session_factory() as session:
        failed = await SqlAlchemyPnrRunRepository(
            session
        ).mark_stale_runs_failed(cutoff)
    logger.info("Marked %s stale PnR runs as failed", failed)

    for command in _VERSION_PROBES:
        _log_tool_version(command)


class WorkerSettings:
    """arq worker configuration for the PnR queue."""

    functions: ClassVar[list[Function]] = [
        func(
            run_pnr,
            name="run_pnr_job",
            timeout=PNR_RUN_TIMEOUT_SECONDS * _JOB_TIMEOUT_MULTIPLE,
            max_tries=1,
        )
    ]
    redis_settings = RedisSettings.from_dsn(REDIS_URL)
    queue_name = PNR_QUEUE_NAME
    max_jobs = PNR_WORKER_MAX_JOBS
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
