import dataclasses
import shlex

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.ports import (
    TOOL_LOG_NAME,
    GeneratedFile,
    ToolResult,
    ToolSpec,
)
from services.hdl_service.domains.entities import ArtifactKind
from services.hdl_service.infras.eda.process import run_tool

TOOL_NAME = "yosys"
_NETLIST_PATH = "build/netlist.json"
_VERSION_LOG_NAME = "version.log"
_VERSION_TIMEOUT_SECONDS = 5


def _script(spec: ToolSpec) -> str:
    """Build the Yosys synthesis script for one spec."""
    if not spec.top_module:
        raise ValueError("Yosys synthesis requires a top module")
    sources = " ".join(spec.sources)
    # Elaboration would execute testbench system tasks such as $finish, which
    # aborts Yosys before synthesis; deferring compilation to `hierarchy` skips
    # anything outside the top module's hierarchy.
    return (
        f"read_verilog -sv -defer {sources}; "
        f"hierarchy -top {spec.top_module}; "
        f"synth -top {spec.top_module}; "
        f"write_json {_NETLIST_PATH}"
    )


def _log_text(spec: ToolSpec) -> str:
    """Read the tool log, tolerating output that is not valid UTF-8."""
    return (spec.workdir / TOOL_LOG_NAME).read_text(encoding="utf-8", errors="replace")


async def _tool_version(spec: ToolSpec) -> str:
    """Return yosys's first non-empty version line, or ``"unknown"`` on failure.

    The probe runs through ``run_tool`` so a cancelled or timed-out probe is
    killed and reaped like any other tool; ``CancelledError`` is not swallowed.
    """
    probe_limits = dataclasses.replace(
        spec.limits, timeout_seconds=_VERSION_TIMEOUT_SECONDS
    )
    log_path = spec.workdir / _VERSION_LOG_NAME
    try:
        await run_tool(["yosys", "-V"], spec.workdir, log_path, probe_limits)
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return next((line.strip() for line in lines if line.strip()), "unknown")
    except (ToolTimeout, OSError):
        return "unknown"
    finally:
        log_path.unlink(missing_ok=True)


class YosysSynthesizer:
    """Synthesizes Verilog sources into a JSON netlist with Yosys."""

    async def synthesize(self, spec: ToolSpec) -> ToolResult:
        """Run ``yosys`` on the spec's sources and return its outcome."""
        args = ["yosys", "-p", _script(spec)]
        log_path = spec.workdir / TOOL_LOG_NAME
        tool_version = await _tool_version(spec)
        exit_code = await run_tool(args, spec.workdir, log_path, spec.limits)
        generated = []
        if (spec.workdir / _NETLIST_PATH).is_file():
            generated.append(
                GeneratedFile(
                    kind=ArtifactKind.NETLIST,
                    path=_NETLIST_PATH,
                    filename="netlist.json",
                    content_type="application/json",
                )
            )
        return ToolResult(
            tool_name=TOOL_NAME,
            tool_version=tool_version,
            command=shlex.join(args),
            exit_code=exit_code,
            log=_log_text(spec),
            generated=generated,
        )
