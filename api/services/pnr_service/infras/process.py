import asyncio
import os
import resource
import signal
import sys
from functools import partial
from pathlib import Path

from services.pnr_service.apps.ports import JobLimits
from services.pnr_service.domains.errors import ToolTimeout

_DEFAULT_PATH = "/usr/local/bin:/usr/bin:/bin"
_ENV_KEYS = ("PATH", "HOME", "LANG", "TMPDIR")

# Darwin defines RLIMIT_AS but rejects every setrlimit call on it.
_UNSUPPORTED_LIMITS = frozenset(
    {resource.RLIMIT_AS} if sys.platform == "darwin" else set()
)


def runtime_limits(limits: JobLimits) -> tuple[tuple[int, int], ...]:
    """Return the (resource, value) limits this platform can enforce."""
    return tuple(
        (name, value)
        for name, value in (
            (resource.RLIMIT_CPU, limits.cpu_seconds),
            (resource.RLIMIT_AS, limits.memory_bytes),
            (resource.RLIMIT_FSIZE, limits.fsize_bytes),
            (resource.RLIMIT_NPROC, limits.max_procs),
            (resource.RLIMIT_NOFILE, limits.max_nofile),
        )
        if name not in _UNSUPPORTED_LIMITS
    )


def enforceable(value: int, hard: int) -> int:
    """Cap a requested limit at the platform's current hard limit."""
    return value if hard == resource.RLIM_INFINITY else min(value, hard)


def _apply_limits(limits: JobLimits) -> None:
    """Apply the execution's resource limits in the forked child process."""
    for name, value in runtime_limits(limits):
        limit = enforceable(value, resource.getrlimit(name)[1])
        resource.setrlimit(name, (limit, limit))


def _scrubbed_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Return only the environment variables tools need to run."""
    env = {key: os.environ[key] for key in _ENV_KEYS if key in os.environ}
    env.update(extra or {})
    env.setdefault("PATH", _DEFAULT_PATH)
    env.setdefault("HOME", "/tmp")
    env.setdefault("LANG", "C.UTF-8")
    env.setdefault("TMPDIR", "/tmp")
    return env


def _kill_process_group(process: asyncio.subprocess.Process) -> None:
    """Send SIGKILL to the process's whole group, tolerating an exited leader."""
    try:
        pgid = os.getpgid(process.pid)
    except ProcessLookupError:
        pgid = process.pid
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return


async def run_tool(
    args: list[str],
    cwd: Path,
    log_path: Path,
    limits: JobLimits,
    env: dict[str, str] | None = None,
) -> int:
    """Run one tool in a limited, isolated process group and return its exit code.

    stdout and stderr are redirected to ``log_path``. The child runs in a new
    session with only the four environment variables EDA tools require, and its
    resource limits are applied before exec. On wall-clock timeout or task
    cancellation the whole group is killed.

    Raises:
        ToolTimeout: the process exceeded ``limits.timeout_seconds``.
    """
    with log_path.open("wb") as log_file:
        process = await asyncio.create_subprocess_exec(
            *args,
            cwd=cwd,
            env=_scrubbed_environment(env),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=log_file,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=partial(_apply_limits, limits),
        )
        try:
            return await asyncio.wait_for(
                process.wait(), timeout=limits.timeout_seconds
            )
        except TimeoutError:
            _kill_process_group(process)
            await process.wait()
            raise ToolTimeout(
                f"Tool exceeded {limits.timeout_seconds} seconds"
            ) from None
        except asyncio.CancelledError:
            _kill_process_group(process)
            await process.wait()
            raise
