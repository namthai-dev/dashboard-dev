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

from services.synthesis_service.apps.bundle import (
    BundleRef,
    discover_rtl_sources,
    extract_bundle,
    read_object,
    verify_bundle,
)
from services.synthesis_service.apps.ports import (
    JobLimits,
    SynthesisRunRepository,
    SynthesisStorage,
    SynthesisTools,
)
from services.synthesis_service.domains.entities import (
    ArtifactKind,
    RunStatus,
)
from services.synthesis_service.domains.errors import (
    BundleIntegrityError,
    ToolTimeout,
    UnsafeArchive,
)
from services.synthesis_service.infras.eda.yosys_tools import (
    NETLIST_PATH,
    SCHEMATIC_PATH,
)

logger = logging.getLogger(__name__)

_ARTIFACT_KEY = "synthesis/runs/{run_id}/artifacts/{artifact_id}/{filename}"
_NETLIST_CONTENT_TYPE = "application/json"
_SCHEMATIC_CONTENT_TYPE = "image/svg+xml"
_LOG_CONTENT_TYPE = "text/plain; charset=utf-8"
_EMPTY_LOG = "(no output)\n"
_ERROR_MESSAGE_LIMIT = 4000
_TIMEOUT_EXIT_CODE = 124

_CELLS = re.compile(r"Number of cells:\s+(\d+)")
_WIRES = re.compile(r"Number of wires:\s+(\d+)")
_AREA = re.compile(r"Chip area for (?:module|top)[^:]*:\s+([\d.]+)")


def _short_error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"[:_ERROR_MESSAGE_LIMIT]


def _exit_error(log: str, exit_code: int) -> str:
    message = log.strip()
    if not message:
        return f"Tool exited with code {exit_code}"
    return message[:_ERROR_MESSAGE_LIMIT]


def parse_metrics(log: str) -> dict:
    """Extract cell, wire, area, and warning counts from a Yosys log."""
    cells = _CELLS.findall(log)
    wires = _WIRES.findall(log)
    areas = _AREA.findall(log)
    warnings = sum(
        1 for line in log.splitlines() if "warning" in line.lower()
    )
    return {
        "cells": int(cells[-1]) if cells else None,
        "wires": int(wires[-1]) if wires else None,
        "area": float(areas[-1]) if areas else None,
        "warnings": warnings,
    }


async def _upload_artifact(
    repository: SynthesisRunRepository,
    storage: SynthesisStorage,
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


async def _upload_log(
    repository: SynthesisRunRepository,
    storage: SynthesisStorage,
    run_id: UUID,
    log: str,
) -> None:
    await _upload_artifact(
        repository,
        storage,
        run_id,
        ArtifactKind.LOG,
        "yosys.log",
        _LOG_CONTENT_TYPE,
        (log if log else _EMPTY_LOG).encode("utf-8"),
    )


def _read_regular_file(path: Path) -> bytes | None:
    """Read a regular file inside the work directory, skipping symlinks."""
    if path.is_symlink() or not path.is_file():
        return None
    return path.read_bytes()


async def run_synthesis_job(
    run_id: UUID,
    repository: SynthesisRunRepository,
    storage: SynthesisStorage,
    tools: SynthesisTools,
    limits: JobLimits,
    max_uncompressed_bytes: int,
) -> None:
    """Claim and execute one prepared synthesis run.

    Cancellation marks the run CANCELLED and re-raises; any other failure marks
    it FAILED without raising, so one bad run cannot stop the worker loop.
    """
    run = await repository.claim_run(run_id)
    if run is None:
        return

    workdir: Path | None = None
    log = ""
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
        ref = BundleRef(
            run.bundle_key, run.bundle_sha256, run.bundle_size_bytes
        )
        data = await run_in_threadpool(read_object, storage, ref.object_key)
        verify_bundle(data, ref)

        workdir = Path(tempfile.mkdtemp(prefix=f"synthesis-run-{run_id}-"))
        paths = await run_in_threadpool(
            extract_bundle, data, workdir, max_uncompressed_bytes
        )
        sources = discover_rtl_sources(paths)
        if not sources:
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                "Deliverable bundle contains no RTL sources",
            )
            return

        execution = await tools.synthesize(
            workdir, sources, run.top_module, limits
        )
        log = execution.log
        if execution.exit_code != 0:
            await _upload_log(repository, storage, run_id, log)
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                _exit_error(log, execution.exit_code),
            )
            return

        netlist = await run_in_threadpool(
            _read_regular_file, workdir / NETLIST_PATH
        )
        if netlist is None:
            await _upload_log(repository, storage, run_id, log)
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                "Yosys produced no netlist",
            )
            return

        await _upload_log(repository, storage, run_id, log)
        await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.NETLIST,
            "netlist.json",
            _NETLIST_CONTENT_TYPE,
            netlist,
        )

        rendered = await tools.render(workdir, NETLIST_PATH, limits)
        if rendered.exit_code == 0:
            schematic = await run_in_threadpool(
                _read_regular_file, workdir / SCHEMATIC_PATH
            )
            if schematic is not None:
                await _upload_artifact(
                    repository,
                    storage,
                    run_id,
                    ArtifactKind.SCHEMATIC,
                    "schematic.svg",
                    _SCHEMATIC_CONTENT_TYPE,
                    schematic,
                )

        await repository.finish_run(
            run_id, RunStatus.SUCCEEDED, parse_metrics(log), None
        )
    except asyncio.CancelledError:
        await repository.finish_run(run_id, RunStatus.CANCELLED, None, "Run cancelled")
        raise
    except ToolTimeout as error:
        await repository.finish_run(
            run_id, RunStatus.FAILED, None, _short_error(error)
        )
    except (BundleIntegrityError, UnsafeArchive) as error:
        await repository.finish_run(run_id, RunStatus.FAILED, None, str(error))
    except Exception as error:
        logger.exception("Synthesis run %s failed", run_id)
        await repository.finish_run(
            run_id, RunStatus.FAILED, None, _short_error(error)
        )
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
