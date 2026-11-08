import hashlib
import io
import zipfile
from dataclasses import replace

import pytest

from services.synthesis_service.apps.execution import (
    parse_metrics,
    run_synthesis_job,
)
from services.synthesis_service.apps.ports import JobLimits
from services.synthesis_service.domains.entities import ArtifactKind, RunStatus
from tests.synthesis_fakes import (
    FakeSynthesisRunRepository,
    FakeSynthesisStorage,
    FakeSynthesisTools,
)

LIMITS = JobLimits(
    timeout_seconds=10,
    cpu_seconds=10,
    memory_bytes=512 * 1024 * 1024,
    fsize_bytes=1024 * 1024,
    max_procs=16,
    max_nofile=64,
)
MAX_UNCOMPRESSED = 16 * 1024 * 1024
BUNDLE_KEY = "deliverables/dv-release/bundle.zip"
SOURCES = {
    "src/rtl/counter.v": b"module counter; endmodule\n",
    "src/rtl/alu.v": b"module alu; endmodule\n",
    "src/tb/counter_tb.sv": b"module counter_tb; endmodule\n",
}
METRICS_LOG = (
    "2. Executing STAT pass.\n"
    "   Number of wires:                 12\n"
    "   Number of cells:                 10\n"
    "Warning: some warning\n"
    "   Chip area for module '\\counter': 34.560000\n"
)


def build_bundle(entries: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in (entries or SOURCES).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def seed_prepared(
    repository: FakeSynthesisRunRepository,
    storage: FakeSynthesisStorage,
    *,
    with_refs: bool = True,
    entries: dict[str, bytes] | None = None,
):
    """Seed a queued run with a stored upstream bundle."""
    data = build_bundle(entries)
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
    return run


@pytest.fixture
def repository() -> FakeSynthesisRunRepository:
    return FakeSynthesisRunRepository()


@pytest.fixture
def storage() -> FakeSynthesisStorage:
    return FakeSynthesisStorage()


def test_parse_metrics_reads_stat_output() -> None:
    assert parse_metrics(METRICS_LOG) == {
        "cells": 10,
        "wires": 12,
        "area": 34.56,
        "warnings": 1,
    }


def test_parse_metrics_tolerates_missing_values() -> None:
    assert parse_metrics("no stats here\n") == {
        "cells": None,
        "wires": None,
        "area": None,
        "warnings": 0,
    }


@pytest.mark.anyio
async def test_successful_synthesis_records_metrics_and_artifacts(
    repository, storage
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakeSynthesisTools(log=METRICS_LOG)

    await run_synthesis_job(
        run.id, repository, storage, tools, LIMITS, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.SUCCEEDED
    assert finished.metrics == {
        "cells": 10,
        "wires": 12,
        "area": 34.56,
        "warnings": 1,
    }
    assert finished.error_message is None
    assert tools.calls == [(["src/rtl/alu.v", "src/rtl/counter.v"], "counter")]
    assert tools.missing_sources == []

    artifacts = list(repository.artifacts.values())
    assert {artifact.kind for artifact in artifacts} == {
        ArtifactKind.LOG,
        ArtifactKind.NETLIST,
        ArtifactKind.SCHEMATIC,
    }
    assert all(
        artifact.object_key in storage.objects for artifact in artifacts
    )
    netlist = next(
        artifact
        for artifact in artifacts
        if artifact.kind is ArtifactKind.NETLIST
    )
    assert storage.objects[netlist.object_key] == b'{"modules": {}}'


@pytest.mark.anyio
async def test_bad_top_module_fails_and_keeps_the_log(
    repository, storage
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakeSynthesisTools(
        exit_code=1, log="ERROR: Module `missing' not found\n"
    )

    await run_synthesis_job(
        run.id, repository, storage, tools, LIMITS, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "not found" in finished.error_message
    assert finished.metrics is None

    artifacts = list(repository.artifacts.values())
    assert [artifact.kind for artifact in artifacts] == [ArtifactKind.LOG]
    assert b"not found" in storage.objects[artifacts[0].object_key]


@pytest.mark.anyio
async def test_render_failure_keeps_the_run_successful(
    repository, storage
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakeSynthesisTools(
        log=METRICS_LOG, render_exit_code=1, schematic=None
    )

    await run_synthesis_job(
        run.id, repository, storage, tools, LIMITS, MAX_UNCOMPRESSED
    )

    assert repository.runs[run.id].status is RunStatus.SUCCEEDED
    kinds = {artifact.kind for artifact in repository.artifacts.values()}
    assert kinds == {ArtifactKind.LOG, ArtifactKind.NETLIST}


@pytest.mark.anyio
async def test_bundle_without_rtl_sources_fails(repository, storage) -> None:
    run = seed_prepared(
        repository,
        storage,
        entries={"src/tb/counter_tb.sv": b"module counter_tb; endmodule\n"},
    )
    tools = FakeSynthesisTools()

    await run_synthesis_job(
        run.id, repository, storage, tools, LIMITS, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "no RTL sources" in finished.error_message
    assert tools.calls == []


@pytest.mark.anyio
async def test_run_without_bundle_reference_fails(repository, storage) -> None:
    run = seed_prepared(repository, storage, with_refs=False)

    await run_synthesis_job(
        run.id,
        repository,
        storage,
        FakeSynthesisTools(),
        LIMITS,
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert finished.error_message == "Run has no deliverable bundle"


@pytest.mark.anyio
async def test_checksum_mismatch_fails(repository, storage) -> None:
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(
        repository.runs[run.id], bundle_sha256="0" * 64
    )

    await run_synthesis_job(
        run.id,
        repository,
        storage,
        FakeSynthesisTools(),
        LIMITS,
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "SHA-256" in finished.error_message


@pytest.mark.anyio
async def test_cancelled_run_is_not_executed(repository, storage) -> None:
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(run, status=RunStatus.CANCELLED)
    tools = FakeSynthesisTools()

    await run_synthesis_job(
        run.id, repository, storage, tools, LIMITS, MAX_UNCOMPRESSED
    )

    assert tools.calls == []
    assert repository.runs[run.id].status is RunStatus.CANCELLED
