import pytest

from services.dv_service import worker as dv_worker
from services.dv_service.infras import queue as dv_queue
from services.pnr_service import worker as pnr_worker
from services.pnr_service.infras import queue as pnr_queue
from services.sta_service import worker as sta_worker
from services.sta_service.infras import queue as sta_queue
from services.synthesis_service import worker as synthesis_worker
from services.synthesis_service.infras import queue as synthesis_queue

CASES = [
    pytest.param(dv_worker, dv_queue, "dv", id="dv"),
    pytest.param(synthesis_worker, synthesis_queue, "synthesis", id="synthesis"),
    pytest.param(sta_worker, sta_queue, "sta", id="sta"),
    pytest.param(pnr_worker, pnr_queue, "pnr", id="pnr"),
]


@pytest.mark.parametrize(("worker", "queue", "stage"), CASES)
def test_worker_registers_the_function_the_queue_enqueues(worker, queue, stage):
    names = [item.name for item in worker.WorkerSettings.functions]

    assert names == [queue._QUEUE_FUNCTION], stage
