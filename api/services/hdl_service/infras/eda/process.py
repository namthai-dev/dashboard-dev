import asyncio
import os
import resource
import signal
from functools import partial
from pathlib import Path

from services.hdl_service.apps.errors import ToolTimeout
from services.hdl_service.apps.ports import JobLimits

_DEFAULT_PATH = "/usr/local/bin:/usr/bin:/bin"
_ENV_KEYS = ("PATH", "HOME", "LANG", "TMPDIR")


def _apply_limits(limits: JobLimits) -> None:
    """Apply the job's resource limits in the forked child process."""
    for name, value in (
        (resource.RLIMIT_CPU, limits.cpu_seconds),
        (resource.RLIMIT_AS, limits.memory_bytes),
        (resource.RLIMIT_FSIZE, limits.fsize_bytes),
        (resource.RLIMIT_NPROC, limits.max_procs),
        (resource.RLIMIT_NOFILE, limits.max_nofile),
    ):
        resource.setrlimit(name, (value, value))


def _scrubbed_environment() -> dict[str, str]:
    """Return only the environment variables tools need to run."""
    env = {key: os.environ[key] for key in _ENV_KEYS if key in os.environ}
    env.setdefault("PATH", _DEFAULT_PATH)
    env.setdefault("HOME", "/tmp")
    env.setdefault("LANG", "C.UTF-8")
    env.setdefault("TMPDIR", "/tmp")
    return env


def _kill_process_group(process: asyncio.subprocess.Process) -> None:
    """Send SIGKILL to the process's whole group, tolerating an already-exited leader."""
    try:
        pgid = os.getpgid(process.pid)
    except ProcessLookupError:
        # The leader is gone, but surviving children stay in the same group.
        pgid = process.pid
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return


async def run_tool(
    args: list[str], cwd: Path, log_path: Path, limits: JobLimits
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
            env=_scrubbed_environment(),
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
