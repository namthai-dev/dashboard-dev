from uuid import UUID

from arq.connections import ArqRedis, RedisSettings, create_pool
from redis.exceptions import RedisError

from services.synthesis_service.apps.ports import RunQueue
from services.synthesis_service.domains.errors import QueueUnavailable
from services.synthesis_service.settings import REDIS_URL, SYNTHESIS_QUEUE_NAME

_QUEUE_FUNCTION = "run_synthesis_job"


class ArqRunQueue:
    """Redis-backed run queue using arq with a lazily created pool."""

    def __init__(self) -> None:
        self._pool: ArqRedis | None = None

    async def _get_pool(self) -> ArqRedis:
        if self._pool is None:
            self._pool = await create_pool(RedisSettings.from_dsn(REDIS_URL))
        return self._pool

    async def enqueue(self, run_id: UUID) -> None:
        """Queue a run for the worker, raising QueueUnavailable on failure."""
        try:
            pool = await self._get_pool()
            job = await pool.enqueue_job(
                _QUEUE_FUNCTION,
                str(run_id),
                _job_id=str(run_id),
                _queue_name=SYNTHESIS_QUEUE_NAME,
            )
        except (OSError, RedisError) as error:
            raise QueueUnavailable from error
        if job is None:
            raise QueueUnavailable

    async def close(self) -> None:
        """Close the Redis pool, if one was created."""
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


_queue: ArqRunQueue | None = None


def get_synthesis_queue() -> RunQueue:
    """Return the process-wide run queue adapter, creating it on first use."""
    global _queue
    if _queue is None:
        _queue = ArqRunQueue()
    return _queue


async def close_synthesis_queue() -> None:
    """Close the process-wide queue adapter's Redis pool."""
    global _queue
    if _queue is not None:
        await _queue.close()
        _queue = None
