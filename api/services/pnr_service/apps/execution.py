import asyncio
import hashlib
import logging
import re
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import yaml
from starlette.concurrency import run_in_threadpool

from services.pnr_service.apps.bundle import (
    BundleRef,
    extract_bundle,
    read_object,
    verify_bundle,
)
from services.pnr_service.apps.ports import (
    JobLimits,
    PnrRunRepository,
    PnrStorage,
    PnrTools,
)
from services.pnr_service.domains.entities import ArtifactKind, RunStatus
from services.pnr_service.domains.errors import (
    BundleIntegrityError,
    ToolTimeout,
    UnsafeArchive,
)

logger = logging.getLogger(__name__)

_ARTIFACT_KEY = "pnr/runs/{run_id}/artifacts/{artifact_id}/{filename}"
_LOG_CONTENT_TYPE = "text/plain; charset=utf-8"
_SCRIPT_CONTENT_TYPE = "text/x-tcl"
_DEF_CONTENT_TYPE = "application/octet-stream"
_GDS_CONTENT_TYPE = "application/octet-stream"
_EMPTY_LOG = "(no output)\n"
_ERROR_MESSAGE_LIMIT = 4000
_NETLIST_JSON_CANDIDATES = ("synthesis/netlist.json", "netlist.json")
_BUILD_NETLIST = "build/netlist.v"
_TOP_FILE = "build/top.txt"
_SDC_FILE = "build/constraints.sdc"
_DEF_OUTPUT = "build/pnr.def"
_GDS_OUTPUT = "build/pnr.gds"

_SLACK = re.compile(
    r"slack\s+\((?:VIOLATED|MET)\)\s+(-?\d+(?:\.\d+)?)", re.IGNORECASE
)
_PERIOD = re.compile(r"-period\s+(-?\d+(?:\.\d+)?)")
_AREA = re.compile(
    r"Design area\s+([\d.]+)\s+u\^2\s+([\d.]+)%?\s*utilization", re.IGNORECASE
)
_VIOLATIONS = re.compile(r"violations?\s*[=:]\s*(\d+)", re.IGNORECASE)


def _short_error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"[:_ERROR_MESSAGE_LIMIT]


def _exit_error(log: str, exit_code: int) -> str:
    message = log.strip()
    if not message:
        return f"Tool exited with code {exit_code}"
    return message[:_ERROR_MESSAGE_LIMIT]


def parse_metrics(log: str, sdc: str) -> dict:
    """Extract physical and timing metrics from an OpenROAD log."""
    slacks = [float(value) for value in _SLACK.findall(log)]
    periods = [float(value) for value in _PERIOD.findall(sdc)]
    areas = _AREA.findall(log)
    violations = _VIOLATIONS.findall(log)
    return {
        "die_area": float(areas[-1][0]) if areas else None,
        "utilization": float(areas[-1][1]) if areas else None,
        "drc_violations": int(violations[-1]) if violations else None,
        "wns": min(slacks) if slacks else None,
        "tns": sum(value for value in slacks if value < 0) if slacks else 0.0,
        "clock_period": periods[0] if periods else None,
    }


def _find_netlist(paths: list[str]) -> str | None:
    verilog = [
        path
        for path in sorted(paths)
        if path == "netlist.v" or path.endswith("/netlist.v")
    ]
    if verilog:
        return verilog[0]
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


def resolved_inputs(workdir: Path, netlist: str, sdc: str, top: str) -> dict:
    """Describe the upstream netlist, constraints, and top module a PnR run consumed.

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
        "top_module": top,
    }


def _top_module(paths: list[str], workdir: Path) -> str | None:
    if "project.yaml" not in paths:
        return None
    manifest = yaml.safe_load(
        (workdir / "project.yaml").read_text(encoding="utf-8", errors="replace")
    )
    if not isinstance(manifest, dict):
        return None
    top = manifest.get("top_module")
    return top if isinstance(top, str) and top else None


def _pdk_problems(pdk_root: Path) -> list[str]:
    required = (
        "sky130A/libs.ref/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef",
        "sky130A/libs.ref/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef",
        "sky130A/libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds",
        "sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib",
    )
    return [path for path in required if not (pdk_root / path).is_file()]


def _drc_report(log: str) -> str:
    lines = [
        line
        for line in log.splitlines()
        if "violation" in line.lower() or "drc" in line.lower()
    ]
    return "\n".join(lines) + "\n" if lines else "violations = 0\n"


async def _upload_artifact(
    repository: PnrRunRepository,
    storage: PnrStorage,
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
    repository: PnrRunRepository,
    storage: PnrStorage,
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
            "openroad.log",
            _LOG_CONTENT_TYPE,
            (log if log else _EMPTY_LOG).encode("utf-8"),
        )
    await repository.finish_run(run_id, RunStatus.FAILED, None, message)


def _copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


async def run_pnr_job(
    run_id: UUID,
    repository: PnrRunRepository,
    storage: PnrStorage,
    tools: PnrTools,
    limits: JobLimits,
    pdk_root: str,
    flow_script: str,
    max_uncompressed_bytes: int,
) -> None:
    """Claim and execute one prepared PnR run with the fixed OpenROAD flow.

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
        if not Path(flow_script).is_file():
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                f"PnR flow script not found at {flow_script}",
            )
            return
        pdk_problems = _pdk_problems(Path(pdk_root))
        if pdk_problems:
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                "Missing PDK files: " + ", ".join(pdk_problems),
            )
            return

        ref = BundleRef(
            run.bundle_key, run.bundle_sha256, run.bundle_size_bytes
        )
        data = await run_in_threadpool(read_object, storage, ref.object_key)
        verify_bundle(data, ref)

        workdir = Path(tempfile.mkdtemp(prefix=f"pnr-run-{run_id}-"))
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
        top = _top_module(paths, workdir)
        if top is None:
            await _fail(
                repository,
                storage,
                run_id,
                "",
                "Deliverable bundle does not declare a top module",
            )
            return

        await repository.record_inputs(
            run_id, resolved_inputs(workdir, netlist, sdc, top)
        )

        (workdir / "build").mkdir(parents=True, exist_ok=True)
        if netlist != _BUILD_NETLIST:
            if netlist.endswith(".json"):
                converted = await tools.convert_netlist(workdir, netlist, limits)
                if converted.exit_code != 0 or not (workdir / _BUILD_NETLIST).is_file():
                    await _fail(
                        repository,
                        storage,
                        run_id,
                        converted.log,
                        _exit_error(converted.log, converted.exit_code),
                    )
                    return
            else:
                await run_in_threadpool(
                    _copy_file, workdir / netlist, workdir / _BUILD_NETLIST
                )
        (workdir / _TOP_FILE).write_text(f"{top}\n", encoding="utf-8")
        await run_in_threadpool(
            _copy_file, workdir / sdc, workdir / _SDC_FILE
        )

        flow_text = Path(flow_script).read_text(encoding="utf-8", errors="replace")
        execution = await tools.run_flow(
            workdir, flow_script, limits, {"PDK_ROOT": pdk_root}
        )
        log = execution.log if execution.log else _EMPTY_LOG

        await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.LOG,
            "openroad.log",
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
            ArtifactKind.DRC,
            "drc.rpt",
            _LOG_CONTENT_TYPE,
            _drc_report(log).encode("utf-8"),
        )
        await _upload_artifact(
            repository,
            storage,
            run_id,
            ArtifactKind.SCRIPT,
            "flow.tcl",
            _SCRIPT_CONTENT_TYPE,
            flow_text.encode("utf-8"),
        )
        for kind, relative, content_type, filename in (
            (ArtifactKind.DEF, _DEF_OUTPUT, _DEF_CONTENT_TYPE, "pnr.def"),
            (ArtifactKind.GDS, _GDS_OUTPUT, _GDS_CONTENT_TYPE, "pnr.gds"),
        ):
            output = workdir / relative
            if output.is_file() and output.stat().st_size > 0:
                await _upload_artifact(
                    repository,
                    storage,
                    run_id,
                    kind,
                    filename,
                    content_type,
                    output.read_bytes(),
                )

        if execution.exit_code != 0:
            await repository.finish_run(
                run_id,
                RunStatus.FAILED,
                None,
                _exit_error(log, execution.exit_code),
            )
            return

        for required in (_DEF_OUTPUT, _GDS_OUTPUT):
            if not (workdir / required).is_file():
                await repository.finish_run(
                    run_id,
                    RunStatus.FAILED,
                    None,
                    "OpenROAD produced no " + Path(required).suffix[1:].upper(),
                )
                return

        sdc_text = (workdir / _SDC_FILE).read_text(
            encoding="utf-8", errors="replace"
        )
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
        logger.exception("PnR run %s failed", run_id)
        await repository.finish_run(
            run_id, RunStatus.FAILED, None, _short_error(error)
        )
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
