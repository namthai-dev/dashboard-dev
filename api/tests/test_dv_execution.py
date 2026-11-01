import hashlib
import io
import zipfile
from dataclasses import replace

import pytest

from services.dv_service.apps.execution import run_dv_job
from services.dv_service.apps.ports import JobLimits
from services.dv_service.domains.entities import (
    ArtifactKind,
    DvTestStatus,
    RunStatus,
)
from services.dv_service.domains.errors import ToolTimeout
from tests.dv_fakes import (
    FakeDvRunRepository,
    FakeDvStorage,
    FakeTestRunner,
)

LIMITS = JobLimits(
    timeout_seconds=5,
    cpu_seconds=5,
    memory_bytes=256 * 1024 * 1024,
    fsize_bytes=1024 * 1024,
    max_procs=16,
    max_nofile=64,
)
MAX_UNCOMPRESSED = 16 * 1024 * 1024
BUNDLE_KEY = "deliverables/release/bundle.zip"
SOURCES = {
    "project.yaml": b"name: counter\n",
    "src/rtl/counter.v": b"module counter; endmodule\n",
    "src/tb/counter_tb.sv": b"module counter_tb; endmodule\n",
}


def build_bundle(entries: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in (entries or SOURCES).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def seed_prepared(
    repository: FakeDvRunRepository,
    storage: FakeDvStorage,
    names: list[str] | None = None,
    *,
    with_refs: bool = True,
):
    """Seed a queued run with a stored bundle and pending tests."""
    data = build_bundle()
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run()
    if with_refs:
        run = replace(
            run,
            bundle_key=BUNDLE_KEY,
            bundle_sha256=hashlib.sha256(data).hexdigest(),
            bundle_size_bytes=len(data),
        )
        repository.runs[run.id] = run
    repository.seed_tests(run.id, names or ["counter_tb"])
    return run


@pytest.mark.anyio
async def test_passing_testcase_succeeds_the_run(repository, storage) -> None:
    run = seed_prepared(repository, storage)
    runner = FakeTestRunner(vcds=[("wave.vcd", b"$end$\n")])

    await run_dv_job(
        run.id, repository, storage, runner, LIMITS, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.SUCCEEDED
    assert finished.error_message is None

    test = repository.tests_by_run[run.id][0]
    assert test.status is DvTestStatus.PASS
    assert test.exit_code == 0
    assert test.log_artifact_id is not None
    assert test.vcd_artifact_id is not None

    artifacts = list(repository.artifacts.values())
    assert {artifact.kind for artifact in artifacts} == {
        ArtifactKind.LOG,
        ArtifactKind.VCD,
    }
    assert artifacts[0].object_key in storage.objects
    assert all(
        artifact.object_key in storage.objects for artifact in artifacts
    )
    assert runner.calls == [
        ("counter_tb", ["src/rtl/counter.v", "src/tb/counter_tb.sv"])
    ]


@pytest.mark.anyio
async def test_failing_testcase_fails_the_run_and_keeps_its_log() -> None:
    repository = FakeDvRunRepository()
    storage = FakeDvStorage()
    run = seed_prepared(repository, storage)
    runner = FakeTestRunner(exit_codes={"counter_tb": 1}, log="simulation failed\n")

    await run_dv_job(
        run.id, repository, storage, runner, LIMITS, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert finished.error_message == "1 of 1 testcases failed"

    test = repository.tests_by_run[run.id][0]
    assert test.status is DvTestStatus.FAIL
    assert test.exit_code == 1
    log = repository.artifacts[test.log_artifact_id]
    assert log.kind is ArtifactKind.LOG
    assert storage.objects[log.object_key] == b"simulation failed\n"


@pytest.mark.anyio
async def test_one_failure_among_several_tests_fails_the_run() -> None:
    repository = FakeDvRunRepository()
    storage = FakeDvStorage()
    run = seed_prepared(repository, storage, names=["counter_tb", "alu_tb"])
    runner = FakeTestRunner(exit_codes={"alu_tb": 2})

    await run_dv_job(
        run.id, repository, storage, runner, LIMITS, MAX_UNCOMPRESSED
    )

    assert repository.runs[run.id].status is RunStatus.FAILED
    assert repository.runs[run.id].error_message == "1 of 2 testcases failed"
    statuses = {
        test.name: test.status for test in repository.tests_by_run[run.id]
    }
    assert statuses == {"counter_tb": DvTestStatus.PASS, "alu_tb": DvTestStatus.FAIL}


@pytest.mark.anyio
async def test_runner_exception_records_a_failure() -> None:
    repository = FakeDvRunRepository()
    storage = FakeDvStorage()
    run = seed_prepared(repository, storage)
    runner = FakeTestRunner(exception=OSError("boom"))

    await run_dv_job(
        run.id, repository, storage, runner, LIMITS, MAX_UNCOMPRESSED
    )

    test = repository.tests_by_run[run.id][0]
    assert test.status is DvTestStatus.FAIL
    log = repository.artifacts[test.log_artifact_id]
    assert b"boom" in storage.objects[log.object_key]


@pytest.mark.anyio
async def test_timeout_records_a_failure() -> None:
    repository = FakeDvRunRepository()
    storage = FakeDvStorage()
    run = seed_prepared(repository, storage)
    runner = FakeTestRunner(exception=ToolTimeout("too slow"))

    await run_dv_job(
        run.id, repository, storage, runner, LIMITS, MAX_UNCOMPRESSED
    )

    test = repository.tests_by_run[run.id][0]
    assert test.status is DvTestStatus.FAIL
    log = repository.artifacts[test.log_artifact_id]
    assert b"Timed out" in storage.objects[log.object_key]


@pytest.mark.anyio
async def test_cancelled_run_is_not_executed() -> None:
    repository = FakeDvRunRepository()
    storage = FakeDvStorage()
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(run, status=RunStatus.CANCELLED)
    runner = FakeTestRunner()

    await run_dv_job(
        run.id, repository, storage, runner, LIMITS, MAX_UNCOMPRESSED
    )

    assert runner.calls == []
    assert repository.runs[run.id].status is RunStatus.CANCELLED


@pytest.mark.anyio
async def test_run_without_bundle_reference_fails() -> None:
    repository = FakeDvRunRepository()
    storage = FakeDvStorage()
    run = seed_prepared(repository, storage, with_refs=False)

    await run_dv_job(
        run.id, repository, storage, FakeTestRunner(), LIMITS, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert finished.error_message == "Run has no deliverable bundle"


@pytest.mark.anyio
async def test_bundle_checksum_mismatch_fails() -> None:
    repository = FakeDvRunRepository()
    storage = FakeDvStorage()
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(
        repository.runs[run.id], bundle_sha256="0" * 64
    )

    await run_dv_job(
        run.id, repository, storage, FakeTestRunner(), LIMITS, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "SHA-256" in finished.error_message


@pytest.fixture
def repository() -> FakeDvRunRepository:
    return FakeDvRunRepository()


@pytest.fixture
def storage() -> FakeDvStorage:
    return FakeDvStorage()
