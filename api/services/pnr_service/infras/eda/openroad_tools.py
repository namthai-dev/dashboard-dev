from pathlib import Path

from services.pnr_service.apps.ports import JobLimits, ToolExecution
from services.pnr_service.domains.errors import ToolTimeout
from services.pnr_service.infras.process import run_tool

_YOSYS_LOG = "yosys.log"
_FLOW_LOG = "openroad.log"
_TIMEOUT_EXIT_CODE = 124


def _read_log(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _timeout_text(limits: JobLimits) -> str:
    return f"\nTimed out after {limits.timeout_seconds}s\n"


class OpenRoadTools:
    """Converts a Yosys JSON netlist and runs the fixed OpenROAD flow."""

    async def convert_netlist(
        self, workdir: Path, json_path: str, limits: JobLimits
    ) -> ToolExecution:
        """Convert the JSON netlist into a gate-level Verilog netlist."""
        args = [
            "yosys",
            "-p",
            f"read_json {json_path}; write_verilog -noattr build/netlist.v",
        ]
        log_path = workdir / _YOSYS_LOG
        try:
            exit_code = await run_tool(args, workdir, log_path, limits)
        except ToolTimeout:
            return ToolExecution(
                _TIMEOUT_EXIT_CODE, _read_log(log_path) + _timeout_text(limits)
            )
        return ToolExecution(exit_code, _read_log(log_path))

    async def run_flow(
        self,
        workdir: Path,
        script_path: str,
        limits: JobLimits,
        env: dict[str, str],
    ) -> ToolExecution:
        """Run the fixed OpenROAD flow script and return its log."""
        args = ["openroad", "-exit", script_path]
        log_path = workdir / _FLOW_LOG
        try:
            exit_code = await run_tool(
                args, workdir, log_path, limits, env=env
            )
        except ToolTimeout:
            return ToolExecution(
                _TIMEOUT_EXIT_CODE, _read_log(log_path) + _timeout_text(limits)
            )
        return ToolExecution(exit_code, _read_log(log_path))
