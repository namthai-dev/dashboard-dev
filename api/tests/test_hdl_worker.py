import asyncio
import os
import resource
import sys
from datetime import UTC, datetime, timedelta

import pytest

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.job_runner import run_job
from services.hdl_service.apps.ports import (
    TOOL_LOG_NAME,
    GeneratedFile,
    JobLimits,
    Toolchain,
    ToolResult,
)
from services.hdl_service.domains.entities import ArtifactKind, JobStatus, JobType
from services.hdl_service.infras.eda.process import (
    enforceable,
    run_tool,
    runtime_limits,
)
from tests.hdl_fakes import FakeHdlRepository, FakeHdlStorage, FakeToolchain

LIMITS = JobLimits(
    timeout_seconds=5,
    cpu_seconds=5,
    memory_bytes=256 * 1024 * 1024,
    fsize_bytes=1024 * 1024,
    max_procs=16,
    max_nofile=64,
)


def _result(**overrides) -> ToolResult:
    fields = {
        "tool_name": "icarus",
        "tool_version": "12.0",
        "command": "iverilog",
        "exit_code": 0,
        "log": "ok\n",
        "generated": [],
    }
    fields.update(overrides)
    return ToolResult(**fields)


async def _assert_process_gone(pid: int) -> None:
    """Wait for a killed process to disappear, failing after two seconds."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 2
    while loop.time() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        await asyncio.sleep(0.05)
    pytest.fail(f"process {pid} survived the process-group kill")


async def _wait_for_path(path, timeout: float = 2.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if path.exists():
            return
        await asyncio.sleep(0.01)
    pytest.fail(f"{path} was not created")


async def test_manifest_path_traversal_rejected():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job(manifest_files=[("../../escape.sv", "abc")])
    toolchain = FakeToolchain()

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.FAILED
    assert toolchain.specs == []


async def test_run_job_uploads_log_and_artifacts():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job(
        storage=storage,
        manifest_files=[("top.sv", "module top; endmodule")],
    )
    toolchain = FakeToolchain(
        result=_result(
            tool_name="icarus",
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.VCD,
                    path="wave.vcd",
                    filename="wave.vcd",
                    content_type="text/plain",
                )
            ],
        ),
        files={"wave.vcd": b"$timescale 1ns $end\n"},
    )

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    finished = repository.jobs[job.id]
    assert finished.status is JobStatus.SUCCEEDED
    assert finished.tool_name == "icarus"
    assert finished.tool_version == "12.0"
    assert finished.command == "iverilog"
    assert finished.exit_code == 0

    artifacts = await repository.list_artifacts(job.id)
    assert [artifact.kind for artifact in artifacts] == [
        ArtifactKind.LOG,
        ArtifactKind.VCD,
    ]
    assert artifacts[0].filename == "log.txt"
    assert artifacts[0].content_type == "text/plain; charset=utf-8"
    assert artifacts[0].size_bytes > 0
    assert artifacts[1].filename == "wave.vcd"
    assert artifacts[1].object_key.startswith(
        f"hdl/workspaces/{job.workspace_id}/jobs/{job.id}/artifacts/"
    )
    assert storage.objects[artifacts[1].object_key] == b"$timescale 1ns $end\n"

    assert toolchain.specs[0].sources == ["top.sv"]
    assert not toolchain.specs[0].workdir.exists()


async def test_run_job_writes_empty_log_placeholder():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(result=_result(log=""))

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    artifacts = await repository.list_artifacts(job.id)
    assert artifacts[0].kind is ArtifactKind.LOG
    assert storage.objects[artifacts[0].object_key] == b"(no output)\n"


async def test_run_job_skips_zero_byte_generated_files():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(
        result=_result(
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.VCD,
                    path="empty.vcd",
                    filename="empty.vcd",
                    content_type="text/plain",
                )
            ]
        ),
        files={"empty.vcd": b""},
    )

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.SUCCEEDED
    assert repository.artifact_names(job.id) == ["log.txt"]


async def test_generated_file_outside_workdir_is_skipped(tmp_path):
    """Generated paths escaping the work directory are skipped, not uploaded."""
    escaped = tmp_path / "escape.vcd"
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(
        result=_result(
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.VCD,
                    path=str(escaped),
                    filename="escape.vcd",
                    content_type="text/plain",
                )
            ]
        ),
        files={str(escaped): b"secret"},
    )

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    assert escaped.exists()
    assert repository.jobs[job.id].status is JobStatus.SUCCEEDED
    assert repository.artifact_names(job.id) == ["log.txt"]


async def test_nonzero_exit_marks_job_failed():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(result=_result(exit_code=2, log="syntax error\n"))

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    finished = repository.jobs[job.id]
    assert finished.status is JobStatus.FAILED
    assert finished.exit_code == 2
    assert finished.error_message == "syntax error"
    assert repository.artifact_names(job.id) == ["log.txt"]


async def test_renderer_failure_keeps_netlist_artifact():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job(
        manifest_files=[("top.sv", "module top; endmodule")],
        storage=storage,
        job_type=JobType.SYNTHESIZE,
        top_module="top",
    )
    toolchain = FakeToolchain(
        result=_result(
            tool_name="yosys",
            command="yosys -p synth",
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.NETLIST,
                    path="build/netlist.json",
                    filename="build_netlist.json",
                    content_type="application/json",
                )
            ],
        ),
        files={"build/netlist.json": b"{}"},
        render_result=_result(
            tool_name="netlistsvg",
            command="netlistsvg",
            exit_code=1,
            log="render failed\n",
        ),
    )

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    finished = repository.jobs[job.id]
    assert finished.status is JobStatus.FAILED
    assert finished.exit_code == 1
    assert finished.tool_name == "netlistsvg"
    artifacts = await repository.list_artifacts(job.id)
    assert ArtifactKind.NETLIST in {artifact.kind for artifact in artifacts}
    assert toolchain.renders == [(toolchain.specs[0].workdir, "build/netlist.json", LIMITS)]


async def test_synthesis_with_real_toolchain_renders_schematic():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job(
        storage=storage,
        manifest_files=[("top.sv", "module top; endmodule")],
        job_type=JobType.SYNTHESIZE,
        top_module="top",
    )
    fake = FakeToolchain(
        result=_result(
            tool_name="yosys",
            command="yosys -p synth",
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.NETLIST,
                    path="build/netlist.json",
                    filename="build_netlist.json",
                    content_type="application/json",
                )
            ],
        ),
        files={"build/netlist.json": b"{}"},
        render_result=_result(
            tool_name="netlistsvg",
            command="netlistsvg",
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.SCHEMATIC,
                    path="build/schematic.svg",
                    filename="build_schematic.svg",
                    content_type="image/svg+xml",
                )
            ],
        ),
        render_files={"build/schematic.svg": b"<svg/>"},
    )
    toolchain = Toolchain(
        compiler=fake.compiler,
        simulator=fake.simulator,
        synthesizer=fake.synthesizer,
        schematic_renderer=fake.schematic_renderer,
    )

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    finished = repository.jobs[job.id]
    assert finished.status is JobStatus.SUCCEEDED
    assert finished.tool_name == "yosys"
    artifacts = await repository.list_artifacts(job.id)
    assert ArtifactKind.SCHEMATIC in {artifact.kind for artifact in artifacts}
    assert fake.renders == [(fake.specs[0].workdir, "build/netlist.json", LIMITS)]


@pytest.mark.parametrize("job_type", [JobType.COMPILE, JobType.SIMULATE])
async def test_renderer_skipped_for_non_synthesis_jobs(job_type):
    repository = FakeHdlRepository()
    job = repository.seed_queued_job(job_type=job_type)
    toolchain = FakeToolchain()

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.SUCCEEDED
    assert toolchain.renders == []


async def test_renderer_skipped_when_synthesis_fails():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job(
        job_type=JobType.SYNTHESIZE, top_module="top"
    )
    toolchain = FakeToolchain(
        result=_result(
            tool_name="yosys",
            exit_code=1,
            log="synthesis failed\n",
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.NETLIST,
                    path="build/netlist.json",
                    filename="build_netlist.json",
                    content_type="application/json",
                )
            ],
        ),
        files={"build/netlist.json": b"{}"},
    )

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.FAILED
    assert toolchain.renders == []


async def test_renderer_skipped_without_netlist():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job(
        job_type=JobType.SYNTHESIZE, top_module="top"
    )
    toolchain = FakeToolchain()

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.SUCCEEDED
    assert toolchain.renders == []


async def test_oversized_generated_file_is_skipped():
    limits = JobLimits(
        timeout_seconds=5,
        cpu_seconds=5,
        memory_bytes=256 * 1024 * 1024,
        fsize_bytes=4,
        max_procs=16,
        max_nofile=64,
    )
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(
        result=_result(
            generated=[
                GeneratedFile(
                    kind=ArtifactKind.VCD,
                    path="big.vcd",
                    filename="big.vcd",
                    content_type="text/plain",
                )
            ]
        ),
        files={"big.vcd": b"12345"},
    )

    await run_job(job.id, repository, storage, toolchain, limits)

    assert repository.jobs[job.id].status is JobStatus.SUCCEEDED
    assert repository.artifact_names(job.id) == ["log.txt"]


async def test_timeout_uploads_partial_tool_log():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(
        exception=ToolTimeout("over"),
        files={TOOL_LOG_NAME: b"partial output\n"},
    )

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.FAILED
    artifacts = await repository.list_artifacts(job.id)
    assert [artifact.filename for artifact in artifacts] == [TOOL_LOG_NAME]
    assert storage.objects[artifacts[0].object_key] == b"partial output\n"


async def test_partial_log_symlink_is_not_uploaded(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("sentinel-secret\n")
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(
        exception=ToolTimeout("over"),
        links={TOOL_LOG_NAME: str(secret)},
    )

    await run_job(job.id, repository, storage, toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.FAILED
    assert repository.artifact_names(job.id) == []
    assert all(
        b"sentinel-secret" not in data for data in storage.objects.values()
    )


async def test_cancellation_uploads_partial_tool_log():
    repository = FakeHdlRepository()
    storage = FakeHdlStorage()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(
        cancel=True, files={TOOL_LOG_NAME: b"partial output\n"}
    )

    with pytest.raises(asyncio.CancelledError):
        await run_job(job.id, repository, storage, toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.CANCELLED
    artifacts = await repository.list_artifacts(job.id)
    assert [artifact.filename for artifact in artifacts] == [TOOL_LOG_NAME]
    assert storage.objects[artifacts[0].object_key] == b"partial output\n"


async def test_run_job_skips_when_claim_fails():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    repository.seed_job_status(job.id, "RUNNING")
    toolchain = FakeToolchain()

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    assert toolchain.specs == []
    assert repository.jobs[job.id].status is JobStatus.RUNNING


async def test_run_job_missing_revision_marks_failed():
    repository = FakeHdlRepository()
    job = repository.seed_job()
    toolchain = FakeToolchain()

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    assert repository.jobs[job.id].status is JobStatus.FAILED
    assert toolchain.specs == []


async def test_cancellation_marks_job_cancelled():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(cancel=True)

    with pytest.raises(asyncio.CancelledError):
        await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    finished = repository.jobs[job.id]
    assert finished.status is JobStatus.CANCELLED
    assert finished.error_message == "Job cancelled"


async def test_timeout_marks_job_failed():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(exception=ToolTimeout("over"))

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    finished = repository.jobs[job.id]
    assert finished.status is JobStatus.FAILED
    assert finished.error_message == "Timed out after 5 seconds"
    assert repository.artifact_names(job.id) == []


async def test_unexpected_exception_marks_job_failed():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    toolchain = FakeToolchain(exception=RuntimeError("adapter broke"))

    await run_job(job.id, repository, FakeHdlStorage(), toolchain, LIMITS)

    finished = repository.jobs[job.id]
    assert finished.status is JobStatus.FAILED
    assert finished.error_message == "RuntimeError: adapter broke"


async def test_timeout_kills_process_group(tmp_path):
    script = tmp_path / "spawn.sh"
    script.write_text("sleep 30 & echo $! > pid; wait\n")
    log = tmp_path / "log"
    limits = JobLimits(
        timeout_seconds=1,
        cpu_seconds=5,
        memory_bytes=256 * 1024 * 1024,
        fsize_bytes=1024 * 1024,
        # The host user already owns many tasks, so NPROC must be permissive
        # enough for the script's fork; the limit under test is the timeout.
        max_procs=4096,
        max_nofile=64,
    )

    with pytest.raises(ToolTimeout):
        await run_tool(["sh", str(script)], cwd=tmp_path, log_path=log, limits=limits)

    pid = int((tmp_path / "pid").read_text())
    await _assert_process_gone(pid)


async def test_run_tool_cancellation_kills_process_group(tmp_path):
    script = tmp_path / "spawn.sh"
    script.write_text("sleep 30 & echo $! > pid; wait\n")
    pid_file = tmp_path / "pid"
    limits = JobLimits(
        timeout_seconds=30,
        cpu_seconds=5,
        memory_bytes=256 * 1024 * 1024,
        fsize_bytes=1024 * 1024,
        max_procs=4096,
        max_nofile=64,
    )
    task = asyncio.create_task(
        run_tool(
            ["sh", str(script)], cwd=tmp_path, log_path=tmp_path / "log", limits=limits
        )
    )
    await _wait_for_path(pid_file)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    await _assert_process_gone(int(pid_file.read_text()))


async def test_run_tool_returns_exit_code(tmp_path):
    exit_code = await run_tool(
        ["sh", "-c", "exit 3"], cwd=tmp_path, log_path=tmp_path / "log", limits=LIMITS
    )
    assert exit_code == 3


async def test_run_tool_applies_resource_limits(tmp_path):
    code = (
        "import resource\n"
        "for name in ('CPU', 'AS', 'FSIZE', 'NPROC', 'NOFILE'):\n"
        "    limit = getattr(resource, f'RLIMIT_{name}')\n"
        "    print(name, resource.getrlimit(limit))\n"
    )
    log_path = tmp_path / "log"

    exit_code = await run_tool(
        [sys.executable, "-c", code], cwd=tmp_path, log_path=log_path, limits=LIMITS
    )

    assert exit_code == 0
    log = log_path.read_text()
    assert "CPU (5, 5)" in log
    if sys.platform != "darwin":
        # Darwin rejects every RLIMIT_AS setrlimit call.
        assert f"AS ({256 * 1024 * 1024}, {256 * 1024 * 1024})" in log
    assert f"FSIZE ({1024 * 1024}, {1024 * 1024})" in log
    assert "NPROC (16, 16)" in log
    assert "NOFILE (64, 64)" in log


def test_runtime_limits_skip_limits_the_platform_rejects():
    applied = {name for name, _ in runtime_limits(LIMITS)}

    assert resource.RLIMIT_CPU in applied
    assert resource.RLIMIT_NOFILE in applied
    if sys.platform == "darwin":
        assert resource.RLIMIT_AS not in applied
    else:
        assert resource.RLIMIT_AS in applied


def test_enforceable_caps_requested_limit_at_the_hard_limit():
    assert enforceable(64, resource.RLIM_INFINITY) == 64
    assert enforceable(4096, 4000) == 4000
    assert enforceable(16, 4000) == 16


async def test_run_tool_scrubs_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("HDL_SECRET_TOKEN", "leak")
    log_path = tmp_path / "log"

    exit_code = await run_tool(
        ["env"], cwd=tmp_path, log_path=log_path, limits=LIMITS
    )

    assert exit_code == 0
    log = log_path.read_text()
    assert "HDL_SECRET_TOKEN" not in log
    assert "PATH=" in log
    assert "HOME=" in log


async def test_stale_jobs_failed_on_startup():
    repository = FakeHdlRepository()
    job = repository.seed_queued_job()
    repository.seed_job_status(
        job.id, "RUNNING", started_at=datetime.now(UTC) - timedelta(hours=2)
    )

    await repository.mark_stale_jobs_failed(datetime.now(UTC) - timedelta(hours=1))

    assert repository.jobs[job.id].status is JobStatus.FAILED
