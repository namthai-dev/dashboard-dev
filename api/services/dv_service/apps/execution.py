import asyncio
import hashlib
import logging
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.dv_service.apps.ports import (
    DvRunRepository,
    DvStorage,
    JobLimits,
    TestRunner,
)
from services.dv_service.apps.prepare import (
    discover_tests,
    extract_bundle,
    read_object,
)
from services.dv_service.domains.entities import (
    ArtifactKind,
    DvTest,
    DvTestStatus,
    RunStatus,
)
from services.dv_service.domains.errors import ToolTimeout

logger = logging.getLogger(__name__)

_ARTIFACT_KEY = "dv/runs/{run_id}/artifacts/{artifact_id}/{filename}"
_LOG_CONTENT_TYPE = "text/plain; charset=utf-8"
_VCD_CONTENT_TYPE = "text/plain"
_EMPTY_LOG = "(no output)\n"
_ERROR_MESSAGE_LIMIT = 4000


def _short_error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"[:_ERROR_MESSAGE_LIMIT]


def _artifact_filename(name: str) -> str:
    return name.replace("/", "_")[:255]


def _clean_outputs(workdir: Path) -> None:
    """Remove compilation output and waveforms left by the previous testcase."""
    build = workdir / "build"
    if build.is_dir():
        shutil.rmtree(build, ignore_errors=True)
    for path in workdir.rglob("*.vcd"):
        path.unlink(missing_ok=True)


async def _upload_artifact(
    repository: DvRunRepository,
    storage: DvStorage,
    run_id: UUID,
    kind: ArtifactKind,
    filename: str,
    content_type: str,
    data: bytes,
) -> UUID:
    """Store an artifact blob, then record its row."""
    artifact_id = uuid4()
    object_key = _ARTIFACT_KEY.format(
        run_id=run_id,
        artifact_id=artifact_id,
        filename=_artifact_filename(filename),
    )
    sha256 = hashlib.sha256(data).hexdigest()
    await run_in_threadpool(
        storage.put, object_key, BytesIO(data), len(data), content_type
    )
    await repository.add_artifact(
        artifact_id,
        run_id,
        kind,
        _artifact_filename(filename),
        content_type,
        len(data),
        sha256,
        object_key,
    )
    return artifact_id


async def _record_failure(
    repository: DvRunRepository,
    storage: DvStorage,
    run_id: UUID,
    test: DvTest,
    log: str,
) -> None:
    """Record a testcase failure with its log and no waveform."""
    artifact_id = await _upload_artifact(
        repository,
        storage,
        run_id,
        ArtifactKind.LOG,
        f"{test.name}-log.txt",
        _LOG_CONTENT_TYPE,
        log.encode("utf-8"),
    )
    await repository.record_test_result(
        test.id, DvTestStatus.FAIL, None, artifact_id, None
    )


async def _execute_test(
    repository: DvRunRepository,
    storage: DvStorage,
    runner: TestRunner,
    run_id: UUID,
    test: DvTest,
    workdir: Path,
    compile_inputs: list[str],
    limits: JobLimits,
) -> None:
    """Run one testcase and record its outcome, log, and first waveform."""
    _clean_outputs(workdir)
    try:
        execution = await runner.run(
            workdir, compile_inputs, test.top_module, limits
        )
    except ToolTimeout as error:
        await _record_failure(
            repository,
            storage,
            run_id,
            test,
            f"Timed out: {error}\n",
        )
        return
    except Exception as error:
        logger.exception("DV test %s failed unexpectedly", test.name)
        await _record_failure(
            repository, storage, run_id, test, _short_error(error)
        )
        return

    log = execution.log if execution.log else _EMPTY_LOG
    log_id = await _upload_artifact(
        repository,
        storage,
        run_id,
        ArtifactKind.LOG,
        f"{test.name}-log.txt",
        _LOG_CONTENT_TYPE,
        log.encode("utf-8"),
    )

    vcd_id = None
    for name, data in execution.vcds:
        uploaded = await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.VCD,
            f"{test.name}-{Path(name).name}",
            _VCD_CONTENT_TYPE,
            data,
        )
        if vcd_id is None:
            vcd_id = uploaded

    status = (
        DvTestStatus.PASS if execution.exit_code == 0 else DvTestStatus.FAIL
    )
    await repository.record_test_result(
        test.id, status, execution.exit_code, log_id, vcd_id
    )


async def run_dv_job(
    run_id: UUID,
    repository: DvRunRepository,
    storage: DvStorage,
    runner: TestRunner,
    limits: JobLimits,
    max_uncompressed_bytes: int,
) -> None:
    """Claim and execute a prepared DV run, recording every testcase's outcome.

    Cancellation marks the run CANCELLED and re-raises; any other failure marks
    it FAILED without raising, so one bad run cannot stop the worker loop.
    """
    run = await repository.claim_run(run_id)
    if run is None:
        return

    workdir: Path | None = None
    try:
        if (
            run.bundle_key is None
            or run.bundle_sha256 is None
            or run.bundle_size_bytes is None
        ):
            await repository.finish_run(
                run_id, RunStatus.FAILED, "Run has no deliverable bundle"
            )
            return

        data = await run_in_threadpool(read_object, storage, run.bundle_key)
        if len(data) != run.bundle_size_bytes or hashlib.sha256(data).hexdigest() != (
            run.bundle_sha256
        ):
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                "Deliverable bundle failed its SHA-256 check",
            )
            return

        workdir = Path(tempfile.mkdtemp(prefix=f"dv-run-{run_id}-"))
        paths = await run_in_threadpool(
            extract_bundle, data, workdir, max_uncompressed_bytes
        )
        _, compile_inputs = discover_tests(paths)

        tests = [
            test
            for test in await repository.tests(run_id)
            if test.status is DvTestStatus.PENDING
        ]
        for test in tests:
            await _execute_test(
                repository,
                storage,
                runner,
                run_id,
                test,
                workdir,
                compile_inputs,
                limits,
            )
        results = [test for test in await repository.tests(run_id)]
        failed = sum(1 for test in results if test.status is DvTestStatus.FAIL)

        if failed:
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                f"{failed} of {len(results)} testcases failed",
            )
        else:
            await repository.finish_run(run_id, RunStatus.SUCCEEDED, None)
    except asyncio.CancelledError:
        await repository.finish_run(run_id, RunStatus.CANCELLED, "Run cancelled")
        raise
    except Exception as error:
        logger.exception("DV run %s failed", run_id)
        await repository.finish_run(run_id, RunStatus.FAILED, _short_error(error))
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
