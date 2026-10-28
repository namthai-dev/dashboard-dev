import dataclasses
import json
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
# netlistsvg has no working `--version` flag, so the installed package version
# is read from npm's global dependency tree instead.
_VERSION_ARGS = ["npm", "ls", "-g", "--depth=0", "netlistsvg", "--json"]
# Node reserves close to 1 GiB of virtual address space at startup, so the
# generic address-space budget aborts netlistsvg before it can render.
_RENDER_MEMORY_BYTES = 2 * 1024**3


def _runtime_limits(limits: JobLimits) -> JobLimits:
    """Raise the address-space budget to what Node's V8 runtime needs."""
    return dataclasses.replace(
        limits, memory_bytes=max(limits.memory_bytes, _RENDER_MEMORY_BYTES)
    )


async def _tool_version(workdir: Path, limits: JobLimits) -> str:
    """Return the installed netlistsvg version, or ``"unknown"``.

    The version comes from npm's global dependency tree. A nonzero probe exit,
    unparsable output, a timeout, or a missing executable all yield
    ``"unknown"``; ``CancelledError`` is not swallowed.
    """
    probe_limits = dataclasses.replace(
        _runtime_limits(limits), timeout_seconds=_VERSION_TIMEOUT_SECONDS
    )
    log_path = workdir / _VERSION_LOG_NAME
    try:
        await run_tool(_VERSION_ARGS, workdir, log_path, probe_limits)
        listing = json.loads(
            log_path.read_text(encoding="utf-8", errors="replace")
        )
        return listing["dependencies"]["netlistsvg"]["version"]
    except (ToolTimeout, OSError, ValueError, KeyError, TypeError):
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
        runtime_limits = _runtime_limits(limits)
        tool_version = await _tool_version(workdir, limits)
        exit_code = await run_tool(
            args, workdir, workdir / TOOL_LOG_NAME, runtime_limits
        )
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
