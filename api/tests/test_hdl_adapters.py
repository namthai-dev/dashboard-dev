import asyncio

import pytest

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.ports import JobLimits, ToolSpec
from services.hdl_service.infras.eda import icarus
from services.hdl_service.infras.eda.icarus import IcarusCompiler, IcarusSimulator

LIMITS = JobLimits(10, 10, 256 * 1024 * 1024, 1024 * 1024, 16, 64)


def fake_tool(tmp_path, name, body):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


def iverilog_dir(tmp_path, monkeypatch, *, compile_body, vvp_body=None):
    """Install fake iverilog/vvp scripts on PATH."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "iverilog", compile_body)
    if vvp_body is not None:
        fake_tool(bindir, "vvp", vvp_body)
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")


@pytest.mark.asyncio
async def test_icarus_compile_command(tmp_path, monkeypatch):
    iverilog_dir(
        tmp_path,
        monkeypatch,
        compile_body='echo "Icarus Verilog version 12.0"; exit 0\n',
    )
    (tmp_path / "top.sv").write_text("module top; endmodule")
    result = await IcarusCompiler().compile(
        ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)
    )
    assert result.exit_code == 0
    assert "iverilog -g2012 -o" in result.command
    assert "-s top" in result.command
    assert result.tool_name == "icarus"
    assert result.tool_version == "Icarus Verilog version 12.0"
    assert result.generated == []


@pytest.mark.asyncio
async def test_icarus_simulation_discovers_vcd(tmp_path, monkeypatch):
    iverilog_dir(
        tmp_path,
        monkeypatch,
        compile_body=(
            'if [ "$1" = "-V" ]; then echo "Icarus Verilog version 12.0"; exit 0; fi\n'
            'echo "warning: implicit wire"; exit 0\n'
        ),
        vvp_body='echo "$time" > wave.vcd; exit 0\n',
    )
    (tmp_path / "top_tb.sv").write_text("module top_tb; endmodule")
    result = await IcarusSimulator().simulate(
        ToolSpec(tmp_path, ["top_tb.sv"], "top_tb", tmp_path / "build", LIMITS)
    )
    assert [item.kind.value for item in result.generated] == ["VCD"]
    assert result.tool_version == "Icarus Verilog version 12.0"
    assert "warning: implicit wire" in result.log
    assert result.generated[0].path == "wave.vcd"
    assert result.generated[0].filename == "wave.vcd"
    assert result.generated[0].content_type == "text/plain"
    assert " && vvp " in result.command


@pytest.mark.asyncio
async def test_simulation_without_vcd_adds_hint(tmp_path, monkeypatch):
    iverilog_dir(
        tmp_path,
        monkeypatch,
        compile_body="exit 0\n",
        vvp_body="exit 0\n",
    )
    (tmp_path / "top_tb.sv").write_text("module top_tb; endmodule")
    result = await IcarusSimulator().simulate(
        ToolSpec(tmp_path, ["top_tb.sv"], "top_tb", tmp_path / "build", LIMITS)
    )
    assert result.generated == []
    assert "$dumpfile" in result.log
    assert "$dumpvars" in result.log


@pytest.mark.asyncio
async def test_failed_compile_is_returned_without_running_vvp(tmp_path, monkeypatch):
    iverilog_dir(
        tmp_path,
        monkeypatch,
        compile_body='echo "syntax error" >&2; exit 3\n',
        vvp_body="touch vvp-ran\n",
    )
    (tmp_path / "top_tb.sv").write_text("module top_tb; endmodule")
    result = await IcarusSimulator().simulate(
        ToolSpec(tmp_path, ["top_tb.sv"], "top_tb", tmp_path / "build", LIMITS)
    )
    assert result.exit_code == 3
    assert "syntax error" in result.log
    assert " && vvp " not in result.command
    assert not (tmp_path / "vvp-ran").exists()


@pytest.mark.asyncio
async def test_vcd_discovery_is_bounded_and_skips_oversized(tmp_path, monkeypatch):
    limits = JobLimits(10, 10, 256 * 1024 * 1024, 8, 16, 64)
    iverilog_dir(
        tmp_path,
        monkeypatch,
        compile_body="exit 0\n",
        vvp_body="exit 0\n",
    )
    (tmp_path / "top_tb.sv").write_text("module top_tb; endmodule")
    (tmp_path / "big.vcd").write_text("x" * 9)
    for index in range(1, 7):
        (tmp_path / f"wave{index}.vcd").write_text("x")

    result = await IcarusSimulator().simulate(
        ToolSpec(tmp_path, ["top_tb.sv"], "top_tb", tmp_path / "build", limits)
    )

    assert [item.path for item in result.generated] == [
        f"wave{index}.vcd" for index in range(1, 6)
    ]


@pytest.mark.asyncio
async def test_nested_vcd_filename_is_flattened(tmp_path, monkeypatch):
    iverilog_dir(
        tmp_path,
        monkeypatch,
        compile_body="exit 0\n",
        vvp_body="exit 0\n",
    )
    (tmp_path / "top_tb.sv").write_text("module top_tb; endmodule")
    waves = tmp_path / "waves"
    waves.mkdir()
    (waves / "nested.vcd").write_text("x")

    result = await IcarusSimulator().simulate(
        ToolSpec(tmp_path, ["top_tb.sv"], "top_tb", tmp_path / "build", LIMITS)
    )

    assert [item.path for item in result.generated] == ["waves/nested.vcd"]
    assert result.generated[0].filename == "waves_nested.vcd"


@pytest.mark.asyncio
async def test_version_probe_failure_returns_unknown(tmp_path, monkeypatch):
    bindir = tmp_path / "empty-bin"
    bindir.mkdir()
    monkeypatch.setenv("PATH", str(bindir))
    spec = ToolSpec(tmp_path, [], "top", tmp_path / "build", LIMITS)

    assert await icarus._tool_version(spec) == "unknown"
    assert not (tmp_path / "version.log").exists()


@pytest.mark.asyncio
async def test_version_probe_timeout_returns_unknown(tmp_path, monkeypatch):
    async def timed_out(*args, **kwargs):
        raise ToolTimeout("probe timed out")

    monkeypatch.setattr(icarus, "run_tool", timed_out)
    spec = ToolSpec(tmp_path, [], "top", tmp_path / "build", LIMITS)

    assert await icarus._tool_version(spec) == "unknown"


@pytest.mark.asyncio
async def test_version_probe_cancellation_propagates(tmp_path, monkeypatch):
    async def cancelled(*args, **kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(icarus, "run_tool", cancelled)
    spec = ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)

    with pytest.raises(asyncio.CancelledError):
        await IcarusCompiler().compile(spec)

