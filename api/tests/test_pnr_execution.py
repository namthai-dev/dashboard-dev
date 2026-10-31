import hashlib
import io
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from services.pnr_service.apps.execution import parse_metrics, run_pnr_job
from services.pnr_service.apps.ports import JobLimits
from services.pnr_service.domains.entities import ArtifactKind, RunStatus
from tests.pnr_fakes import (
    FakePnrRunRepository,
    FakePnrStorage,
    FakePnrTools,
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
BUNDLE_KEY = "deliverables/sta/bundle.zip"
SDC = "create_clock -name clk -period 10 [get_ports clk]\n"
FLOW = (
    "Design area 1234.5 u^2 32.5% utilization.\n"
    "slack (VIOLATED) -0.120\n"
    "Number of violations = 3\n"
)
PDK_FILES = (
    "sky130A/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef",
    "sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef",
    "sky130A/libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds",
    "sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib",
)


def build_bundle(extra: dict[str, bytes] | None = None) -> bytes:
    entries = {
        "project.yaml": b"name: counter\ntop_module: counter\n",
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
def repository() -> FakePnrRunRepository:
    return FakePnrRunRepository()


@pytest.fixture
def storage() -> FakePnrStorage:
    return FakePnrStorage()


@pytest.fixture
def pdk(tmp_path: Path) -> str:
    for relative in PDK_FILES:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("data\n", encoding="utf-8")
    return str(tmp_path)


@pytest.fixture
def flow_script(tmp_path: Path) -> str:
    path = tmp_path / "flow.tcl"
    path.write_text("# fixed flow\n", encoding="utf-8")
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


def test_parse_metrics_reads_physical_and_timing_values() -> None:
    assert parse_metrics(FLOW, SDC) == {
        "die_area": 1234.5,
        "utilization": 32.5,
        "drc_violations": 3,
        "wns": -0.12,
        "tns": -0.12,
        "clock_period": 10.0,
    }


@pytest.mark.anyio
async def test_successful_run_records_metrics_and_artifacts(
    repository, storage, pdk, flow_script
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakePnrTools(log=FLOW)

    await run_pnr_job(
        run.id,
        repository,
        storage,
        tools,
        LIMITS,
        pdk,
        flow_script,
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.SUCCEEDED
    assert finished.metrics == {
        "die_area": 1234.5,
        "utilization": 32.5,
        "drc_violations": 3,
        "wns": -0.12,
        "tns": -0.12,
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
        "top_module": "counter",
    }
    assert tools.converts == ["synthesis/netlist.json"]
    assert tools.flows == [(flow_script, {"PDK_ROOT": pdk})]

    artifacts = list(repository.artifacts.values())
    assert {artifact.kind for artifact in artifacts} == {
        ArtifactKind.DEF,
        ArtifactKind.GDS,
        ArtifactKind.LOG,
        ArtifactKind.REPORT,
        ArtifactKind.DRC,
        ArtifactKind.SCRIPT,
    }
    assert all(artifact.object_key in storage.objects for artifact in artifacts)


@pytest.mark.anyio
async def test_verilog_netlist_skips_conversion(
    repository, storage, pdk, flow_script
) -> None:
    run = seed_prepared(
        repository,
        storage,
        entries={"netlist.v": b"module counter(); endmodule\n"},
    )
    tools = FakePnrTools(log=FLOW)

    await run_pnr_job(
        run.id,
        repository,
        storage,
        tools,
        LIMITS,
        pdk,
        flow_script,
        MAX_UNCOMPRESSED,
    )

    assert tools.converts == []
    finished = repository.runs[run.id]
    assert finished.status is RunStatus.SUCCEEDED
    assert finished.inputs["netlist"] == {
        "path": "netlist.v",
        "sha256": hashlib.sha256(b"module counter(); endmodule\n").hexdigest(),
    }
    assert finished.inputs["top_module"] == "counter"


@pytest.mark.anyio
async def test_missing_netlist_fails(repository, storage, pdk, flow_script) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("project.yaml", b"top_module: counter\n")
        archive.writestr("src/constraints.sdc", SDC.encode())
    data = buffer.getvalue()
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run()
    repository.runs[run.id] = replace(
        run,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    tools = FakePnrTools()

    await run_pnr_job(
        run.id, repository, storage, tools, LIMITS, pdk, flow_script, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "no netlist" in finished.error_message
    assert tools.flows == []


@pytest.mark.anyio
async def test_missing_sdc_fails(repository, storage, pdk, flow_script) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("project.yaml", b"top_module: counter\n")
        archive.writestr("synthesis/netlist.json", b"{}")
    data = buffer.getvalue()
    storage.seed_object(BUNDLE_KEY, data)
    run = repository.seed_run()
    repository.runs[run.id] = replace(
        run,
        bundle_key=BUNDLE_KEY,
        bundle_sha256=hashlib.sha256(data).hexdigest(),
        bundle_size_bytes=len(data),
    )
    tools = FakePnrTools()

    await run_pnr_job(
        run.id, repository, storage, tools, LIMITS, pdk, flow_script, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "no SDC" in finished.error_message


@pytest.mark.anyio
async def test_missing_top_module_fails(
    repository, storage, pdk, flow_script
) -> None:
    run = seed_prepared(
        repository, storage, entries={"project.yaml": b"name: counter\n"}
    )
    tools = FakePnrTools()

    await run_pnr_job(
        run.id, repository, storage, tools, LIMITS, pdk, flow_script, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "top module" in finished.error_message


@pytest.mark.anyio
async def test_missing_pdk_files_fail(
    repository, storage, tmp_path, flow_script
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakePnrTools()

    await run_pnr_job(
        run.id,
        repository,
        storage,
        tools,
        LIMITS,
        str(tmp_path / "empty"),
        flow_script,
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "Missing PDK files" in finished.error_message
    assert tools.flows == []


@pytest.mark.anyio
async def test_missing_flow_script_fails(
    repository, storage, pdk, tmp_path
) -> None:
    run = seed_prepared(repository, storage)

    await run_pnr_job(
        run.id,
        repository,
        storage,
        FakePnrTools(),
        LIMITS,
        pdk,
        str(tmp_path / "flow.tcl"),
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "flow script not found" in finished.error_message


@pytest.mark.anyio
async def test_flow_failure_keeps_reports(
    repository, storage, pdk, flow_script
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakePnrTools(flow_exit_code=1, log="Error: routing failed\n")

    await run_pnr_job(
        run.id, repository, storage, tools, LIMITS, pdk, flow_script, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "routing failed" in finished.error_message
    assert finished.metrics is None
    kinds = {artifact.kind for artifact in repository.artifacts.values()}
    assert kinds == {
        ArtifactKind.LOG,
        ArtifactKind.REPORT,
        ArtifactKind.DRC,
        ArtifactKind.SCRIPT,
    }


@pytest.mark.anyio
async def test_missing_def_fails_the_run(
    repository, storage, pdk, flow_script
) -> None:
    run = seed_prepared(repository, storage)
    tools = FakePnrTools(log=FLOW, write_outputs=False)

    await run_pnr_job(
        run.id, repository, storage, tools, LIMITS, pdk, flow_script, MAX_UNCOMPRESSED
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "no DEF" in finished.error_message


@pytest.mark.anyio
async def test_cancelled_run_is_not_executed(
    repository, storage, pdk, flow_script
) -> None:
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(run, status=RunStatus.CANCELLED)
    tools = FakePnrTools()

    await run_pnr_job(
        run.id, repository, storage, tools, LIMITS, pdk, flow_script, MAX_UNCOMPRESSED
    )

    assert tools.flows == []
    assert repository.runs[run.id].status is RunStatus.CANCELLED


@pytest.mark.anyio
async def test_checksum_mismatch_fails(
    repository, storage, pdk, flow_script
) -> None:
    run = seed_prepared(repository, storage)
    repository.runs[run.id] = replace(
        repository.runs[run.id], bundle_sha256="0" * 64
    )

    await run_pnr_job(
        run.id,
        repository,
        storage,
        FakePnrTools(),
        LIMITS,
        pdk,
        flow_script,
        MAX_UNCOMPRESSED,
    )

    finished = repository.runs[run.id]
    assert finished.status is RunStatus.FAILED
    assert "SHA-256" in finished.error_message
