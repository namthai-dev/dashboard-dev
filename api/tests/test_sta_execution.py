import hashlib
import io
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from services.sta_service.apps.execution import (
    parse_metrics,
    run_sta_job,
    sta_script,
)
from services.sta_service.apps.ports import JobLimits
from services.sta_service.domains.entities import ArtifactKind, RunStatus
from tests.sta_fakes import (
    FakeStaRunRepository,
    FakeStaStorage,
    FakeStaTools,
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
BUNDLE_KEY = "deliverables/dft/bundle.zip"
SDC = "create_clock -name clk -period 10 [get_ports clk]\n"
REPORT = (
    "Startpoint: ff (rising edge-triggered flip-flop clocked by clk)\n"
    "  slack (VIOLATED) -0.520\n"
    "Startpoint: u2 (rising edge-triggered flip-flop clocked by clk)\n"
    "  slack (MET) 0.300\n"
)


def build_bundle(extra: dict[str, bytes] | None = None) -> bytes:
    entries = {
        "project.yaml": b"name: counter\n",
        "src/rtl/counter.v": b"module counter; endmodule\n",
        "src/constraints.sdc": SDC.encode(),
        "synthesis/netlist.json": b'{"modules": {}}',
    }
    entries.update(extra or {})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.fixture
def repository() -> FakeStaRunRepository:
    return FakeStaRunRepository()


@pytest.fixture
def storage() -> FakeStaStorage:
    return FakeStaStorage()


@pytest.fixture
def liberty(tmp_path: Path) -> str:
    path = tmp_path / "sky130.lib"
    path.write_text("library () {}\n", encoding="utf-8")
    return str(path)


def seed_prepared(
    repository, storage, *, entries: dict[str, bytes] | None = None
):
    data = build_bundle(entries)
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run()
    run = replace(
        run,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    repository.runs[run.id] = run
    return run


def test_parse_metrics_reads_slacks_and_period() -> None:
    assert parse_metrics(REPORT, SDC) == {
        "wns": -0.52,
        "tns": -0.52,
        "violating_paths": 1,
        "clock_period": 10.0,
    }


def test_parse_metrics_without_slacks() -> None:
    assert parse_metrics("no timing here\n", "") == {
        "wns": None,
        "tns": 0.0,
        "violating_paths": 0,
        "clock_period": None,
    }


def test_sta_script_reads_liberty_netlist_and_sdc() -> None:
    script = sta_script("/opt/lib.lib", "netlist.v", "constraints.sdc")

    assert "read_liberty {/opt/lib.lib}" in script
    assert "read_verilog {netlist.v}" in script
    assert "read_sdc {constraints.sdc}" in script
    assert "report_checks -path_delay max" in script


@pytest.mark.anyio
async def test_successful_run_records_metrics_and_artifacts(
    repository, storage, liberty
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakeStaTools(log=REPORT)

    await run_sta_job(
        run.id,
        repository,
        storage,
        tools,
        LIMITS,
        liberty,
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.SUCCEEDED
    assert finished.metrics == {
        "wns": -0.52,
        "tns": -0.52,
        "violating_paths": 1,
        "clock_period": 10.0,
    }
    assert finished.inputs == {
        "netlist": {
            "path": "synthesis/netlist.json",
            "sha256": hashlib.sha256(b'{"modules": {}}').hexdigest(),
        },
        "constraints": {
            "path": "src/constraints.sdc",
            "sha256": hashlib.sha256(SDC.encode()).hexdigest(),
        },
    }
    assert tools.converts == ["synthesis/netlist.json"]
    assert tools.runs == ["sta.tcl"]

    artifacts = list(repository.artifacts.values())
    assert {artifact.kind for artifact in artifacts} == {
        ArtifactKind.LOG,
        ArtifactKind.REPORT,
        ArtifactKind.SCRIPT,
    }
    assert all(
        artifact.object_key in storage.objects for artifact in artifacts
    )


@pytest.mark.anyio
async def test_verilog_netlist_skips_conversion(
    repository, storage, liberty
) -> None:
    run = seed_prepared(
        repository,
        storage,
        entries={"netlist.v": b"module counter(); endmodule\n"},
    )
    tools = FakeStaTools(log=REPORT)

    await run_sta_job(
        run.id, repository, storage, tools, LIMITS, liberty, MAX_UNCOMPRESSED
    )

    assert tools.converts == []
    finished = repository.runs[run.id]
    assert finished.status is RunStatus.SUCCEEDED
    assert finished.inputs["netlist"] == {
        "path": "netlist.v",
        "sha256": hashlib.sha256(b"module counter(); endmodule\n").hexdigest(),
    }


@pytest.mark.anyio
async def test_missing_netlist_fails(repository, storage, liberty) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("src/constraints.sdc", SDC.encode())
    data = buffer.getvalue()
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run()
    run = replace(
        run,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    repository.runs[run.id] = run
    tools = FakeStaTools()

    await run_sta_job(
        run.id, repository, storage, tools, LIMITS, liberty, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "no netlist" in finished.error_message
    assert tools.runs == []


@pytest.mark.anyio
async def test_missing_sdc_fails(repository, storage, liberty) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("synthesis/netlist.json", b"{}")
    data = buffer.getvalue()
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run()
    run = replace(
        run,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    repository.runs[run.id] = run
    tools = FakeStaTools()

    await run_sta_job(
        run.id, repository, storage, tools, LIMITS, liberty, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "no SDC" in finished.error_message


@pytest.mark.anyio
async def test_missing_liberty_fails(repository, storage, tmp_path) -> None:
    run = seed_prepared(repository, storage)
    tools = FakeStaTools()

    await run_sta_job(
        run.id,
        repository,
        storage,
        tools,
        LIMITS,
        str(tmp_path / "missing.lib"),
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "Liberty file not found" in finished.error_message
    assert tools.runs == []


@pytest.mark.anyio
async def test_sta_failure_keeps_artifacts(
    repository, storage, liberty
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakeStaTools(sta_exit_code=1, log="Error: cannot link design\n")

    await run_sta_job(
        run.id, repository, storage, tools, LIMITS, liberty, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "cannot link" in finished.error_message
    assert finished.metrics is None
    assert len(repository.artifacts) == 3


@pytest.mark.anyio
async def test_conversion_failure_fails_the_run(
    repository, storage, liberty
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakeStaTools(
        convert_exit_code=1, write_netlist=False, log="yosys error\n"
    )

    await run_sta_job(
        run.id, repository, storage, tools, LIMITS, liberty, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "yosys log" in finished.error_message
    assert tools.runs == []


@pytest.mark.anyio
async def test_cancelled_run_is_not_executed(repository, storage, liberty) -> None:
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(run, status=RunStatus.CANCELLED)
    tools = FakeStaTools()

    await run_sta_job(
        run.id, repository, storage, tools, LIMITS, liberty, MAX_UNCOMPRESSED
    )

    assert tools.runs == []
    assert repository.runs[run.id].status is RunStatus.CANCELLED


@pytest.mark.anyio
async def test_checksum_mismatch_fails(repository, storage, liberty) -> None:
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(
        repository.runs[run.id], bundle_sha256="0" * 64
    )

    await run_sta_job(
        run.id,
        repository,
        storage,
        FakeStaTools(),
        LIMITS,
        liberty,
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "SHA-256" in finished.error_message
