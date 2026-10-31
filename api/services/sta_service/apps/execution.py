import asyncio
import hashlib
import logging
import re
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.sta_service.apps.bundle import (
    BundleRef,
    extract_bundle,
    read_object,
    verify_bundle,
)
from services.sta_service.apps.ports import (
    JobLimits,
    StaRunRepository,
    StaStorage,
    StaTools,
)
from services.sta_service.domains.entities import ArtifactKind, RunStatus
from services.sta_service.domains.errors import (
    BundleIntegrityError,
    ToolTimeout,
    UnsafeArchive,
)

logger = logging.getLogger(__name__)

_ARTIFACT_KEY = "sta/runs/{run_id}/artifacts/{artifact_id}/{filename}"
_LOG_CONTENT_TYPE = "text/plain; charset=utf-8"
_SCRIPT_CONTENT_TYPE = "text/x-tcl"
_EMPTY_LOG = "(no output)\n"
_ERROR_MESSAGE_LIMIT = 4000
_NETLIST_JSON_CANDIDATES = ("synthesis/netlist.json", "netlist.json")
_NETLIST_VERILOG = "netlist.v"
_SCRIPT_NAME = "sta.tcl"

_SLACK = re.compile(
    r"slack\s+\((?:VIOLATED|MET)\)\s+(-?\d+(?:\.\d+)?)", re.IGNORECASE
)
_PERIOD = re.compile(r"-period\s+(-?\d+(?:\.\d+)?)")


def _short_error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"[:_ERROR_MESSAGE_LIMIT]


def _exit_error(log: str, exit_code: int) -> str:
    message = log.strip()
    if not message:
        return f"Tool exited with code {exit_code}"
    return message[:_ERROR_MESSAGE_LIMIT]


def sta_script(liberty_path: str, netlist: str, sdc: str) -> str:
    """Build the OpenSTA script that reports timing for one run."""
    return "\n".join(
        [
            f"read_liberty {{{liberty_path}}}",
            f"read_verilog {{{netlist}}}",
            "link_design",
            f"read_sdc {{{sdc}}}",
            "report_checks -path_delay max -group_count 1000 -digits 3",
            "report_checks -path_delay min -group_count 100 -digits 3",
            "",
        ]
    )


def parse_metrics(log: str, sdc: str) -> dict:
    """Extract WNS, TNS, violating-path count, and clock period from a report."""
    slacks = [float(value) for value in _SLACK.findall(log)]
    periods = [float(value) for value in _PERIOD.findall(sdc)]
    return {
        "wns": min(slacks) if slacks else None,
        "tns": sum(value for value in slacks if value < 0) if slacks else 0.0,
        "violating_paths": sum(1 for value in slacks if value < 0),
        "clock_period": periods[0] if periods else None,
    }


def _find_netlist(paths: list[str]) -> str | None:
    if _NETLIST_VERILOG in paths:
        return _NETLIST_VERILOG
    for candidate in _NETLIST_JSON_CANDIDATES:
        if candidate in paths:
            return candidate
    return None


def _find_sdc(paths: list[str]) -> str | None:
    return next((path for path in sorted(paths) if path.endswith(".sdc")), None)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolved_inputs(workdir: Path, netlist: str, sdc: str) -> dict:
    """Describe the upstream netlist and constraints an STA run consumed.

    Paths are relative to the verified deliverable bundle; the SHA-256 pins the
    exact bytes the worker extracted, so publish can re-verify them.
    """
    return {
        "netlist": {
            "path": netlist,
            "sha256": _sha256_file(workdir / netlist),
        },
        "constraints": {
            "path": sdc,
            "sha256": _sha256_file(workdir / sdc),
        },
    }


async def _upload_artifact(
    repository: StaRunRepository,
    storage: StaStorage,
    run_id: UUID,
    kind: ArtifactKind,
    filename: str,
    content_type: str,
    data: bytes,
) -> None:
    """Store an artifact blob, then record its row."""
    artifact_id = uuid4()
    object_key = _ARTIFACT_KEY.format(
        run_id=run_id, artifact_id=artifact_id, filename=filename
    )
    await run_in_threadpool(
        storage.put, object_key, BytesIO(data), len(data), content_type
    )
    await repository.add_artifact(
        artifact_id,
        run_id,
        kind,
        filename,
        content_type,
        len(data),
        hashlib.sha256(data).hexdigest(),
        object_key,
    )


async def _fail(
    repository: StaRunRepository,
    storage: StaStorage,
    run_id: UUID,
    log: str,
    message: str,
) -> None:
    if log:
        await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.LOG,
            "sta.log",
            _LOG_CONTENT_TYPE,
            (log if log else _EMPTY_LOG).encode("utf-8"),
        )
    await repository.finish_run(run_id, RunStatus.FAILED, None, message)


async def run_sta_job(
    run_id: UUID,
    repository: StaRunRepository,
    storage: StaStorage,
    tools: StaTools,
    limits: JobLimits,
    liberty_path: str,
    max_uncompressed_bytes: int,
) -> None:
    """Claim and execute one prepared STA run, recording metrics and artifacts.

    Cancellation marks the run CANCELLED and re-raises; any other failure marks
    it FAILED without raising, so one bad run cannot stop the worker loop.
    """
    run = await repository.claim_run(run_id)
    if run is None:
        return

    workdir: Path | None = None
    try:
        if (
            run.bundle_key is None
            or run.bundle_sha256 is None
            or run.bundle_size_bytes is None
        ):
            await repository.finish_run(
                run_id, RunStatus.FAILED, None, "Run has no deliverable bundle"
            )
            return
        if not Path(liberty_path).is_file():
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                f"Liberty file not found at {liberty_path}",
            )
            return

        ref = BundleRef(
            run.bundle_key, run.bundle_sha256, run.bundle_size_bytes
        )
        data = await run_in_threadpool(read_object, storage, ref.object_key)
        verify_bundle(data, ref)

        workdir = Path(tempfile.mkdtemp(prefix=f"sta-run-{run_id}-"))
        paths = await run_in_threadpool(
            extract_bundle, data, workdir, max_uncompressed_bytes
        )
        netlist = _find_netlist(paths)
        if netlist is None:
            await _fail(
                repository,
                storage,
                run_id,
                "",
                "Deliverable bundle contains no netlist",
            )
            return
        sdc = _find_sdc(paths)
        if sdc is None:
            await _fail(
                repository,
                storage,
                run_id,
                "",
                "Deliverable bundle contains no SDC constraints",
            )
            return

        await repository.record_inputs(
            run_id, resolved_inputs(workdir, netlist, sdc)
        )

        if netlist != _NETLIST_VERILOG:
            converted = await tools.convert_netlist(workdir, netlist, limits)
            if converted.exit_code != 0 or not (workdir / _NETLIST_VERILOG).is_file():
                await _fail(
                    repository,
                    storage,
                    run_id,
                    converted.log,
                    _exit_error(converted.log, converted.exit_code),
                )
                return

        script = sta_script(liberty_path, _NETLIST_VERILOG, sdc)
        (workdir / _SCRIPT_NAME).write_text(script, encoding="utf-8")

        execution = await tools.run_sta(workdir, _SCRIPT_NAME, limits)
        log = execution.log if execution.log else _EMPTY_LOG
        await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.LOG,
            "sta.log",
            _LOG_CONTENT_TYPE,
            log.encode("utf-8"),
        )
        await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.REPORT,
            "timing.rpt",
            _LOG_CONTENT_TYPE,
            log.encode("utf-8"),
        )
        await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.SCRIPT,
            _SCRIPT_NAME,
            _SCRIPT_CONTENT_TYPE,
            script.encode("utf-8"),
        )

        if execution.exit_code != 0:
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                _exit_error(log, execution.exit_code),
            )
            return

        sdc_text = (workdir / sdc).read_text(encoding="utf-8", errors="replace")
        await repository.finish_run(
            run_id, RunStatus.SUCCEEDED, parse_metrics(log, sdc_text), None
        )
    except asyncio.CancelledError:
        await repository.finish_run(
            run_id, RunStatus.CANCELLED, None, "Run cancelled"
        )
        raise
    except ToolTimeout as error:
        await repository.finish_run(
            run_id, RunStatus.FAILED, None, _short_error(error)
        )
    except (BundleIntegrityError, UnsafeArchive) as error:
        await repository.finish_run(run_id, RunStatus.FAILED, None, str(error))
    except Exception as error:
        logger.exception("STA run %s failed", run_id)
        await repository.finish_run(
            run_id, RunStatus.FAILED, None, _short_error(error)
        )
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
