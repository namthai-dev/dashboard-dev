from uuid import UUID

from arq.connections import ArqRedis, RedisSettings, create_pool
from arq.jobs import Job as ArqJob
from redis.exceptions import RedisError

from services.hdl_service.apps.errors import QueueUnavailable
from services.hdl_service.apps.ports import JobQueue
from services.hdl_service.settings import HDL_QUEUE_NAME, REDIS_URL

_QUEUE_FUNCTION = "run_hdl_job"
_ABORT_TIMEOUT_SECONDS = 5.0


class ArqJobQueue:
    """Redis-backed job queue using arq with a lazily created pool."""

    def __init__(self) -> None:
        self._pool: ArqRedis | None = None

    async def _get_pool(self) -> ArqRedis:
        if self._pool is None:
            self._pool = await create_pool(RedisSettings.from_dsn(REDIS_URL))
        return self._pool

    async def enqueue(self, job_id: UUID) -> None:
        """Queue a job for the worker, raising QueueUnavailable on failure."""
        try:
            pool = await self._get_pool()
            job = await pool.enqueue_job(
                _QUEUE_FUNCTION,
                str(job_id),
                _job_id=str(job_id),
                _queue_name=HDL_QUEUE_NAME,
            )
        except (OSError, RedisError) as error:
            raise QueueUnavailable from error
        if job is None:
            raise QueueUnavailable

    async def abort(self, job_id: UUID) -> bool:
        """Abort a queued or running arq job, returning whether it was aborted.

        The wait for arq's cancellation acknowledgement is bounded so a lost
        worker cannot pin the request (and its database session) forever.
        """
        try:
            pool = await self._get_pool()
            return await ArqJob(
                job_id=str(job_id), redis=pool, _queue_name=HDL_QUEUE_NAME
            ).abort(timeout=_ABORT_TIMEOUT_SECONDS)
        except TimeoutError:
            return False
        except (OSError, RedisError) as error:
            raise QueueUnavailable from error

    async def close(self) -> None:
        """Close the Redis pool, if one was created."""
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


_queue: ArqJobQueue | None = None


def get_job_queue() -> JobQueue:
    """Return the process-wide queue adapter, creating it on first use."""
    global _queue
    if _queue is None:
        _queue = ArqJobQueue()
    return _queue


async def close_job_queue() -> None:
    """Close the process-wide queue adapter's Redis pool."""
    global _queue
    if _queue is not None:
        await _queue.close()
        _queue = None
