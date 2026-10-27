from services.hdl_service import worker


def test_worker_settings_abort_and_queue():
    assert worker.WorkerSettings.allow_abort_jobs is True
    assert worker.WorkerSettings.retry_jobs is False
    assert worker.WorkerSettings.queue_name == worker.HDL_QUEUE_NAME
    assert worker.WorkerSettings.max_jobs == worker.HDL_WORKER_MAX_JOBS
    assert worker.WorkerSettings.on_startup is worker.startup


def test_worker_registers_one_function():
    functions = worker.WorkerSettings.functions
    assert [item.name for item in functions] == ["run_hdl_job"]
    assert functions[0].timeout_s == worker.HDL_JOB_TIMEOUT_SECONDS * 3


def test_main_configures_info_logging_then_runs_the_worker(monkeypatch):
    calls = []
    monkeypatch.setattr(worker.logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(worker, "run_worker", lambda settings: calls.append(settings))

    worker.main()

    assert calls[0]["level"] == worker.logging.INFO
    assert calls[1] is worker.WorkerSettings
