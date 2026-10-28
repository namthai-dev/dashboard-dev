import os

import pytest

from services.hdl_service.apps.ports import JobLimits, ToolSpec
from services.hdl_service.domains.entities import ArtifactKind
from services.hdl_service.infras.eda.icarus import IcarusCompiler, IcarusSimulator
from services.hdl_service.infras.eda.netlistsvg import NetlistsvgRenderer
from services.hdl_service.infras.eda.yosys import YosysSynthesizer
from services.hdl_service.settings import (
    HDL_JOB_CPU_SECONDS,
    HDL_JOB_FSIZE_BYTES,
    HDL_JOB_MAX_NOFILE,
    HDL_JOB_MAX_PROCS,
    HDL_JOB_MEMORY_BYTES,
    HDL_JOB_TIMEOUT_SECONDS,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("RUN_INTEGRATION") != "1" or os.environ.get("RUN_EDA") != "1",
        reason="requires the EDA tools; set RUN_INTEGRATION=1 and RUN_EDA=1",
    ),
]

LIMITS = JobLimits(
    timeout_seconds=HDL_JOB_TIMEOUT_SECONDS,
    cpu_seconds=HDL_JOB_CPU_SECONDS,
    memory_bytes=HDL_JOB_MEMORY_BYTES,
    fsize_bytes=HDL_JOB_FSIZE_BYTES,
    max_procs=HDL_JOB_MAX_PROCS,
    max_nofile=HDL_JOB_MAX_NOFILE,
)

_TOP = """\
module top(input wire a, output wire y);
  assign y = ~a;
endmodule
"""

_TESTBENCH = """\
module tb;
  reg a;
  wire y;

  top dut(.a(a), .y(y));

  initial begin
    $dumpfile("wave.vcd");
    $dumpvars(0, tb);
    a = 0;
    #1 a = 1;
    #1 $finish;
  end
endmodule
"""


def _workspace(tmp_path):
    """Create a temp workspace with a top module and testbench."""
    (tmp_path / "top.sv").write_text(_TOP)
    (tmp_path / "tb.sv").write_text(_TESTBENCH)
    (tmp_path / "build").mkdir()
    return tmp_path


async def test_real_toolchain_compile_simulate_synthesize_and_render(tmp_path):
    workdir = _workspace(tmp_path)
    output_dir = workdir / "build"

    compilation = await IcarusCompiler().compile(
        ToolSpec(
            workdir=workdir,
            sources=["top.sv", "tb.sv"],
            top_module="tb",
            output_dir=output_dir,
            limits=LIMITS,
        )
    )
    assert compilation.exit_code == 0, compilation.log

    simulation = await IcarusSimulator().simulate(
        ToolSpec(
            workdir=workdir,
            sources=["top.sv", "tb.sv"],
            top_module="tb",
            output_dir=output_dir,
            limits=LIMITS,
        )
    )
    assert simulation.exit_code == 0, simulation.log
    assert ArtifactKind.VCD in {generated.kind for generated in simulation.generated}

    synthesis = await YosysSynthesizer().synthesize(
        ToolSpec(
            workdir=workdir,
            sources=["top.sv", "tb.sv"],
            top_module="top",
            output_dir=output_dir,
            limits=LIMITS,
        )
    )
    assert synthesis.exit_code == 0, synthesis.log
    assert ArtifactKind.NETLIST in {generated.kind for generated in synthesis.generated}

    rendering = await NetlistsvgRenderer().render(workdir, "build/netlist.json", LIMITS)
    assert rendering.exit_code == 0, rendering.log
    assert ArtifactKind.SCHEMATIC in {generated.kind for generated in rendering.generated}
