import asyncio

import pytest

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.ports import JobLimits, ToolSpec
from services.hdl_service.infras.eda import icarus, netlistsvg, yosys
from services.hdl_service.infras.eda.icarus import IcarusCompiler, IcarusSimulator
from services.hdl_service.infras.eda.netlistsvg import NetlistsvgRenderer
from services.hdl_service.infras.eda.toolchain import build_toolchain
from services.hdl_service.infras.eda.yosys import YosysSynthesizer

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


def netlistsvg_dir(tmp_path, monkeypatch, *, body, version="1.0.2"):
    """Install a fake netlistsvg and npm, mirroring the real image's behaviour.

    The real ``netlistsvg --version`` exits 1 and prints usage; the version is
    read from ``npm ls -g --depth=0 netlistsvg --json`` instead.
    """
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(
        bindir,
        "netlistsvg",
        'if [ "$1" = "--version" ]; then echo "Usage: netlistsvg"; exit 1; fi\n'
        + body,
    )
    fake_tool(
        bindir,
        "npm",
        f'echo \'{{"dependencies":{{"netlistsvg":{{"version":"{version}"}}}}}}\'\n'
        "exit 0\n",
    )
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    return bindir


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


@pytest.mark.asyncio
async def test_yosys_synthesis_command_and_netlist(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(
        bindir,
        "yosys",
        'echo "{}" > build/netlist.json; echo "Yosys 0.40"; exit 0\n',
    )
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "build").mkdir()
    (tmp_path / "top.sv").write_text("module top; endmodule")

    result = await YosysSynthesizer().synthesize(
        ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)
    )

    assert result.exit_code == 0
    assert result.tool_name == "yosys"
    assert result.tool_version == "Yosys 0.40"
    assert "read_verilog -sv -defer" in result.command
    assert "hierarchy -top top" in result.command
    assert "synth -top top" in result.command
    assert "write_json build/netlist.json" in result.command
    assert [item.kind.value for item in result.generated] == ["NETLIST"]
    assert result.generated[0].path == "build/netlist.json"
    assert result.generated[0].filename == "netlist.json"
    assert result.generated[0].content_type == "application/json"


@pytest.mark.asyncio
async def test_yosys_failure_returns_exit_code_and_log_without_netlist(
    tmp_path, monkeypatch
):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(
        bindir,
        "yosys",
        'if [ "$1" = "-V" ]; then echo "Yosys 0.40"; exit 0; fi\n'
        'echo "ERROR: syntax error" >&2\n'
        "exit 2\n",
    )
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "top.sv").write_text("module top; endmodule")

    result = await YosysSynthesizer().synthesize(
        ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)
    )

    assert result.exit_code == 2
    assert "ERROR: syntax error" in result.log
    assert result.generated == []


@pytest.mark.asyncio
async def test_yosys_reports_netlist_only_when_file_exists(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(
        bindir,
        "yosys",
        'if [ "$1" = "-V" ]; then echo "Yosys 0.40"; exit 0; fi\n'
        'echo "finished without a netlist"\n'
        "exit 0\n",
    )
    monkeypatch.setenv("PATH", f"{bindir}:{tmp_path}")
    (tmp_path / "top.sv").write_text("module top; endmodule")

    result = await YosysSynthesizer().synthesize(
        ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)
    )

    assert result.exit_code == 0
    assert result.generated == []


@pytest.mark.asyncio
async def test_yosys_requires_a_top_module(tmp_path):
    with pytest.raises(ValueError):
        await YosysSynthesizer().synthesize(
            ToolSpec(tmp_path, ["top.sv"], None, tmp_path / "build", LIMITS)
        )


@pytest.mark.asyncio
async def test_netlistsvg_render(tmp_path, monkeypatch):
    netlistsvg_dir(
        tmp_path,
        monkeypatch,
        body='echo "<svg/>" > build/schematic.svg\nexit 0\n',
    )
    (tmp_path / "build").mkdir()
    (tmp_path / "build/netlist.json").write_text("{}")

    result = await NetlistsvgRenderer().render(tmp_path, "build/netlist.json", LIMITS)

    assert result.exit_code == 0
    assert result.tool_name == "netlistsvg"
    assert result.tool_version == "1.0.2"
    assert "build/netlist.json" in result.command
    assert "-o build/schematic.svg" in result.command
    assert [item.kind.value for item in result.generated] == ["SCHEMATIC"]
    assert result.generated[0].path == "build/schematic.svg"
    assert result.generated[0].filename == "schematic.svg"
    assert result.generated[0].content_type == "image/svg+xml"


@pytest.mark.asyncio
async def test_netlistsvg_failure_returns_exit_code_without_schematic(
    tmp_path, monkeypatch
):
    netlistsvg_dir(
        tmp_path,
        monkeypatch,
        body='echo "netlistsvg: cannot parse netlist" >&2\nexit 4\n',
    )
    (tmp_path / "build").mkdir()
    (tmp_path / "build/netlist.json").write_text("{}")

    result = await NetlistsvgRenderer().render(tmp_path, "build/netlist.json", LIMITS)

    assert result.exit_code == 4
    assert "cannot parse netlist" in result.log
    assert result.generated == []


@pytest.mark.asyncio
async def test_netlistsvg_reports_schematic_only_when_file_exists(tmp_path, monkeypatch):
    netlistsvg_dir(
        tmp_path, monkeypatch, body='echo "rendered nothing"\nexit 0\n'
    )
    (tmp_path / "build").mkdir()
    (tmp_path / "build/netlist.json").write_text("{}")

    result = await NetlistsvgRenderer().render(tmp_path, "build/netlist.json", LIMITS)

    assert result.exit_code == 0
    assert result.generated == []


@pytest.mark.asyncio
async def test_netlistsvg_version_falls_back_to_unknown_on_unparsable_output(
    tmp_path, monkeypatch
):
    bindir = netlistsvg_dir(
        tmp_path,
        monkeypatch,
        body='echo "<svg/>" > build/schematic.svg\nexit 0\n',
    )
    # npm reports packages without a version field or prints a usage line.
    fake_tool(bindir, "npm", 'echo "not json"\nexit 0\n')
    (tmp_path / "build").mkdir()
    (tmp_path / "build/netlist.json").write_text("{}")

    result = await NetlistsvgRenderer().render(tmp_path, "build/netlist.json", LIMITS)

    assert result.tool_version == "unknown"
    assert [item.kind.value for item in result.generated] == ["SCHEMATIC"]


def test_build_toolchain_wires_adapters():
    toolchain = build_toolchain()

    assert type(toolchain.compiler) is IcarusCompiler
    assert type(toolchain.simulator) is IcarusSimulator
    assert type(toolchain.synthesizer) is YosysSynthesizer
    assert type(toolchain.schematic_renderer) is NetlistsvgRenderer


@pytest.mark.asyncio
async def test_yosys_version_probe_uses_managed_runner(tmp_path, monkeypatch):
    calls = []

    async def probe(args, cwd, log_path, limits):
        calls.append((args, cwd, log_path, limits.timeout_seconds))
        log_path.write_text("Yosys 0.40\n")
        return 0

    monkeypatch.setattr(yosys, "run_tool", probe)
    spec = ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)

    assert await yosys._tool_version(spec) == "Yosys 0.40"
    assert calls == [(["yosys", "-V"], tmp_path, tmp_path / "version.log", 5)]
    assert not (tmp_path / "version.log").exists()


@pytest.mark.asyncio
async def test_netlistsvg_raises_address_space_for_node(tmp_path, monkeypatch):
    """Node reserves ~1 GiB of address space, so the generic budget kills it."""
    calls = []

    async def fake_run_tool(args, cwd, log_path, limits):
        calls.append(limits)
        log_path.write_text("1.0.2\n")
        return 0

    monkeypatch.setattr(netlistsvg, "run_tool", fake_run_tool)
    (tmp_path / "build").mkdir()
    (tmp_path / "build/netlist.json").write_text("{}")

    await NetlistsvgRenderer().render(tmp_path, "build/netlist.json", LIMITS)

    assert calls
    assert all(item.memory_bytes >= 2 * 1024**3 for item in calls)


@pytest.mark.asyncio
async def test_netlistsvg_version_probe_uses_managed_runner(tmp_path, monkeypatch):
    calls = []

    async def probe(args, cwd, log_path, limits):
        calls.append((args, cwd, log_path, limits.timeout_seconds))
        log_path.write_text(
            '{"dependencies": {"netlistsvg": {"version": "1.0.2"}}}\n'
        )
        return 0

    monkeypatch.setattr(netlistsvg, "run_tool", probe)

    assert await netlistsvg._tool_version(tmp_path, LIMITS) == "1.0.2"
    assert calls == [
        (
            ["npm", "ls", "-g", "--depth=0", "netlistsvg", "--json"],
            tmp_path,
            tmp_path / "version.log",
            5,
        )
    ]
    assert not (tmp_path / "version.log").exists()


@pytest.mark.asyncio
async def test_yosys_version_probe_timeout_returns_unknown(tmp_path, monkeypatch):
    async def timed_out(*args, **kwargs):
        raise ToolTimeout("probe timed out")

    monkeypatch.setattr(yosys, "run_tool", timed_out)
    spec = ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)

    assert await yosys._tool_version(spec) == "unknown"


@pytest.mark.asyncio
async def test_netlistsvg_version_probe_timeout_returns_unknown(tmp_path, monkeypatch):
    async def timed_out(*args, **kwargs):
        raise ToolTimeout("probe timed out")

    monkeypatch.setattr(netlistsvg, "run_tool", timed_out)

    assert await netlistsvg._tool_version(tmp_path, LIMITS) == "unknown"


@pytest.mark.asyncio
async def test_yosys_version_probe_missing_tool_returns_unknown(tmp_path, monkeypatch):
    bindir = tmp_path / "empty-bin"
    bindir.mkdir()
    monkeypatch.setenv("PATH", str(bindir))
    spec = ToolSpec(tmp_path, ["top.sv"], "top", tmp_path / "build", LIMITS)

    assert await yosys._tool_version(spec) == "unknown"
    assert not (tmp_path / "version.log").exists()


@pytest.mark.asyncio
async def test_netlistsvg_version_probe_missing_tool_returns_unknown(
    tmp_path, monkeypatch
):
    bindir = tmp_path / "empty-bin"
    bindir.mkdir()
    monkeypatch.setenv("PATH", str(bindir))

    assert await netlistsvg._tool_version(tmp_path, LIMITS) == "unknown"
    assert not (tmp_path / "version.log").exists()


@pytest.mark.asyncio
async def test_netlistsvg_version_probe_cancellation_propagates(tmp_path, monkeypatch):
    async def cancelled(*args, **kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(netlistsvg, "run_tool", cancelled)

    with pytest.raises(asyncio.CancelledError):
        await NetlistsvgRenderer().render(tmp_path, "build/netlist.json", LIMITS)
