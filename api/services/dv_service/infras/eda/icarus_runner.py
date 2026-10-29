from pathlib import Path

from services.dv_service.apps.ports import JobLimits, TestExecution
from services.dv_service.domains.errors import ToolTimeout
from services.dv_service.infras.process import run_tool

_COMPILED_NAME = "compiled.vvp"
_COMPILE_LOG = "compile.log"
_SIMULATE_LOG = "simulate.log"
_MAX_VCD_FILES = 5
_TIMEOUT_EXIT_CODE = 124


def _log(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _timeout_text(limits: JobLimits) -> str:
    return f"\nTimed out after {limits.timeout_seconds} seconds\n"


def _discover_vcds(workdir: Path, limits: JobLimits) -> list[tuple[str, bytes]]:
    """Return up to five VCD files inside the work directory within the size limit."""
    root = workdir.resolve()
    vcds: list[tuple[str, bytes]] = []
    for path in sorted(workdir.rglob("*.vcd")):
        if not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        if path.stat().st_size > limits.fsize_bytes:
            continue
        vcds.append((path.relative_to(workdir).as_posix(), path.read_bytes()))
        if len(vcds) == _MAX_VCD_FILES:
            break
    return vcds


class IcarusRunner:
    """Compiles and simulates one testcase with Icarus Verilog."""

    async def run(
        self,
        workdir: Path,
        sources: list[str],
        top_module: str,
        limits: JobLimits,
    ) -> TestExecution:
        """Run iverilog then vvp, returning the combined log and any VCD files."""
        build = workdir / "build"
        build.mkdir(parents=True, exist_ok=True)
        compiled = build / _COMPILED_NAME
        compile_log = workdir / _COMPILE_LOG
        compile_args = [
            "iverilog",
            "-g2012",
            "-o",
            str(compiled),
            "-s",
            top_module,
            *sources,
        ]

        try:
            compile_code = await run_tool(
                compile_args, workdir, compile_log, limits
            )
        except ToolTimeout:
            return TestExecution(
                _TIMEOUT_EXIT_CODE,
                _log(compile_log) + _timeout_text(limits),
                [],
            )
        if compile_code != 0:
            return TestExecution(compile_code, _log(compile_log), [])

        simulate_log = workdir / _SIMULATE_LOG
        try:
            simulate_code = await run_tool(
                ["vvp", str(compiled)], workdir, simulate_log, limits
            )
        except ToolTimeout:
            log = f"{_log(compile_log)}\n{_log(simulate_log)}"
            return TestExecution(
                _TIMEOUT_EXIT_CODE, log + _timeout_text(limits), []
            )

        log = f"{_log(compile_log)}\n{_log(simulate_log)}"
        return TestExecution(simulate_code, log, _discover_vcds(workdir, limits))
