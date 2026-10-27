import dataclasses
import shlex
from pathlib import Path

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.ports import (
    TOOL_LOG_NAME,
    GeneratedFile,
    JobLimits,
    ToolResult,
)
from services.hdl_service.domains.entities import ArtifactKind
from services.hdl_service.infras.eda.process import run_tool

TOOL_NAME = "netlistsvg"
_SCHEMATIC_PATH = "build/schematic.svg"
_VERSION_LOG_NAME = "version.log"
_VERSION_TIMEOUT_SECONDS = 5


async def _tool_version(workdir: Path, limits: JobLimits) -> str:
    """Return netlistsvg's first non-empty version line, or ``"unknown"``.

    A nonzero probe exit, a timeout, or a missing executable all yield
    ``"unknown"``; ``CancelledError`` is not swallowed.
    """
    probe_limits = dataclasses.replace(
        limits, timeout_seconds=_VERSION_TIMEOUT_SECONDS
    )
    log_path = workdir / _VERSION_LOG_NAME
    try:
        exit_code = await run_tool(
            ["netlistsvg", "--version"], workdir, log_path, probe_limits
        )
        if exit_code != 0:
            return "unknown"
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return next((line.strip() for line in lines if line.strip()), "unknown")
    except (ToolTimeout, OSError):
        return "unknown"
    finally:
        log_path.unlink(missing_ok=True)


class NetlistsvgRenderer:
    """Renders a JSON netlist into an SVG schematic with netlistsvg."""

    async def render(
        self, workdir: Path, netlist_path: str, limits: JobLimits
    ) -> ToolResult:
        """Run ``netlistsvg`` on ``netlist_path`` and return its outcome.

        The scratch log uses the shared ``TOOL_LOG_NAME`` so a timeout or
        cancellation leaves the renderer's partial output where the runner's
        partial-log uploader looks; the runner names the completed upload
        ``render-log.txt``.
        """
        args = ["netlistsvg", netlist_path, "-o", _SCHEMATIC_PATH]
        tool_version = await _tool_version(workdir, limits)
        exit_code = await run_tool(args, workdir, workdir / TOOL_LOG_NAME, limits)
        generated = []
        if (workdir / _SCHEMATIC_PATH).is_file():
            generated.append(
                GeneratedFile(
                    kind=ArtifactKind.SCHEMATIC,
                    path=_SCHEMATIC_PATH,
                    filename="schematic.svg",
                    content_type="image/svg+xml",
                )
            )
        log = (workdir / TOOL_LOG_NAME).read_text(
            encoding="utf-8", errors="replace"
        )
        return ToolResult(
            tool_name=TOOL_NAME,
            tool_version=tool_version,
            command=shlex.join(args),
            exit_code=exit_code,
            log=log,
            generated=generated,
        )
