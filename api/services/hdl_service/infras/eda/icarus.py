import dataclasses
import shlex

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.ports import (
    TOOL_LOG_NAME,
    Compiler,
    GeneratedFile,
    ToolResult,
    ToolSpec,
)
from services.hdl_service.domains.entities import ArtifactKind
from services.hdl_service.infras.eda.process import run_tool

TOOL_NAME = "icarus"
_COMPILED_NAME = "compiled.vvp"
_VERSION_LOG_NAME = "version.log"
_VERSION_TIMEOUT_SECONDS = 5
_VCD_CONTENT_TYPE = "text/plain"
_MAX_VCD_FILES = 5
_IGNORED_SOURCE_SUFFIXES = (".vh", ".svh")
_NO_VCD_HINT = (
    "\nNo VCD waveform was produced. Add $dumpfile(\"wave.vcd\") and "
    "$dumpvars to the testbench.\n"
)


def _compile_args(spec: ToolSpec) -> list[str]:
    """Build the iverilog argument list for one compilation."""
    args = ["iverilog", "-g2012", "-o", str(spec.output_dir / _COMPILED_NAME)]
    if spec.top_module:
        args += ["-s", spec.top_module]
    args += [
        source
        for source in spec.sources
        if not source.lower().endswith(_IGNORED_SOURCE_SUFFIXES)
    ]
    return args


def _log_text(spec: ToolSpec) -> str:
    """Read the tool log, tolerating output that is not valid UTF-8."""
    return (spec.workdir / TOOL_LOG_NAME).read_text(encoding="utf-8", errors="replace")


async def _tool_version(spec: ToolSpec) -> str:
    """Return iverilog's first non-empty version line, or ``"unknown"`` on failure.

    The probe runs through ``run_tool`` so a cancelled or timed-out probe is
    killed and reaped like any other tool; ``CancelledError`` is not swallowed.
    """
    probe_limits = dataclasses.replace(
        spec.limits, timeout_seconds=_VERSION_TIMEOUT_SECONDS
    )
    log_path = spec.workdir / _VERSION_LOG_NAME
    try:
        await run_tool(["iverilog", "-V"], spec.workdir, log_path, probe_limits)
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return next((line.strip() for line in lines if line.strip()), "unknown")
    except (ToolTimeout, OSError):
        return "unknown"
    finally:
        log_path.unlink(missing_ok=True)


def _discover_vcds(spec: ToolSpec) -> list[GeneratedFile]:
    """Describe up to five VCD files under the work directory within the size limit."""
    root = spec.workdir.resolve()
    generated: list[GeneratedFile] = []
    for path in sorted(spec.workdir.rglob("*.vcd")):
        if not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        if path.stat().st_size > spec.limits.fsize_bytes:
            continue
        relative = path.relative_to(spec.workdir).as_posix()
        generated.append(
            GeneratedFile(
                kind=ArtifactKind.VCD,
                path=relative,
                filename=relative.replace("/", "_")[:255],
                content_type=_VCD_CONTENT_TYPE,
            )
        )
        if len(generated) == _MAX_VCD_FILES:
            break
    return generated


class IcarusCompiler:
    """Compiles Verilog sources into a ``.vvp`` image with Icarus Verilog."""

    async def compile(self, spec: ToolSpec) -> ToolResult:
        """Run ``iverilog`` on the spec's sources and return its outcome."""
        args = _compile_args(spec)
        log_path = spec.workdir / TOOL_LOG_NAME
        tool_version = await _tool_version(spec)
        exit_code = await run_tool(args, spec.workdir, log_path, spec.limits)
        return ToolResult(
            tool_name=TOOL_NAME,
            tool_version=tool_version,
            command=shlex.join(args),
            exit_code=exit_code,
            log=_log_text(spec),
            generated=[],
        )


class IcarusSimulator:
    """Compiles and simulates a testbench, reporting any produced VCD files."""

    def __init__(self, compiler: Compiler | None = None) -> None:
        self._compiler = compiler if compiler is not None else IcarusCompiler()

    async def simulate(self, spec: ToolSpec) -> ToolResult:
        """Compile the spec, run ``vvp``, and discover the resulting waveforms."""
        compiled = await self._compiler.compile(spec)
        if compiled.exit_code != 0:
            return compiled

        args = ["vvp", str(spec.output_dir / _COMPILED_NAME)]
        exit_code = await run_tool(
            args, spec.workdir, spec.workdir / TOOL_LOG_NAME, spec.limits
        )
        simulation_log = _log_text(spec)
        separator = "\n" if compiled.log and simulation_log else ""
        log = f"{compiled.log}{separator}{simulation_log}"
        generated = _discover_vcds(spec)
        if not generated:
            log += _NO_VCD_HINT
        return ToolResult(
            tool_name=TOOL_NAME,
            tool_version=compiled.tool_version,
            command=f"{compiled.command} && {shlex.join(args)}",
            exit_code=exit_code,
            log=log,
            generated=generated,
        )
