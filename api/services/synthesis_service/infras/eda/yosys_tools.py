import dataclasses
from pathlib import Path

from services.synthesis_service.apps.ports import JobLimits, ToolExecution
from services.synthesis_service.domains.errors import ToolTimeout
from services.synthesis_service.infras.process import run_tool

NETLIST_PATH = "build/netlist.json"
SCHEMATIC_PATH = "build/schematic.svg"
_YOSYS_LOG = "yosys.log"
_RENDER_LOG = "netlistsvg.log"
# Node reserves close to 1 GiB of virtual address space at startup, so the
# generic address-space budget aborts netlistsvg before it can render.
_RENDER_MEMORY_BYTES = 2 * 1024**3


def _script(sources: list[str], top_module: str) -> str:
    """Build the Yosys synthesis script for one run."""
    joined = " ".join(sources)
    return (
        f"read_verilog -sv -defer {joined}; "
        f"hierarchy -top {top_module}; "
        f"synth -top {top_module}; "
        f"stat; "
        f"write_json {NETLIST_PATH}"
    )


def _read_log(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


class YosysTools:
    """Synthesizes RTL with Yosys and renders the netlist with netlistsvg."""

    async def synthesize(
        self,
        workdir: Path,
        sources: list[str],
        top_module: str,
        limits: JobLimits,
    ) -> ToolExecution:
        """Run Yosys, writing the log and JSON netlist into the work directory."""
        (workdir / "build").mkdir(parents=True, exist_ok=True)
        args = ["yosys", "-p", _script(sources, top_module)]
        log_path = workdir / _YOSYS_LOG
        try:
            exit_code = await run_tool(args, workdir, log_path, limits)
        except ToolTimeout:
            return ToolExecution(
                124, _read_log(log_path) + f"\nTimed out after {limits.timeout_seconds}s\n"
            )
        return ToolExecution(exit_code, _read_log(log_path))

    async def render(
        self, workdir: Path, netlist_path: str, limits: JobLimits
    ) -> ToolExecution:
        """Render a JSON netlist into an SVG schematic with netlistsvg."""
        runtime_limits = dataclasses.replace(
            limits, memory_bytes=max(limits.memory_bytes, _RENDER_MEMORY_BYTES)
        )
        args = ["netlistsvg", netlist_path, "-o", SCHEMATIC_PATH]
        log_path = workdir / _RENDER_LOG
        try:
            exit_code = await run_tool(
                args, workdir, log_path, runtime_limits
            )
        except ToolTimeout:
            return ToolExecution(
                124,
                _read_log(log_path)
                + f"\nTimed out after {limits.timeout_seconds}s\n",
            )
        return ToolExecution(exit_code, _read_log(log_path))
