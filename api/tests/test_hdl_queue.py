from unittest.mock import AsyncMock
from uuid import uuid4

from services.hdl_service.infras import queue as queue_module
from services.hdl_service.infras.queue import _ABORT_TIMEOUT_SECONDS, ArqJobQueue


async def test_abort_returns_false_when_arq_times_out(monkeypatch):
    async def abort(self, *, timeout=None, poll_delay=0.5):
        assert timeout == _ABORT_TIMEOUT_SECONDS
        raise TimeoutError

    monkeypatch.setattr(queue_module.ArqJob, "abort", abort)
    queue = ArqJobQueue()
    queue._get_pool = AsyncMock(return_value=object())

    assert await queue.abort(uuid4()) is False
