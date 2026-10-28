import asyncio
import hashlib
import logging
import os
import shutil
import stat
import tempfile
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.hdl_service.apps.errors import (
    RevisionSourceMissing,
    ToolTimeout,
)
from services.hdl_service.apps.ports import (
    TOOL_LOG_NAME,
    HdlRepository,
    HdlStorage,
    JobLimits,
    Toolchain,
    ToolResult,
    ToolSpec,
)
from services.hdl_service.domains.entities import (
    ArtifactKind,
    FileKind,
    Job,
    JobStatus,
    JobType,
    RevisionDetail,
)
from services.hdl_service.domains.paths import InvalidPath, validate_path

logger = logging.getLogger(__name__)

_BLOB_KEY = "hdl/workspaces/{workspace_id}/blobs/{sha256}"
_ARTIFACT_KEY = (
    "hdl/workspaces/{workspace_id}/jobs/{job_id}/artifacts/{artifact_id}/{filename}"
)
_SOURCE_SUFFIXES = (".v", ".sv")
_NETLIST_PATH = "build/netlist.json"
_LOG_FILENAME = "log.txt"
_RENDER_LOG_FILENAME = "render-log.txt"
_LOG_CONTENT_TYPE = "text/plain; charset=utf-8"
_EMPTY_LOG = "(no output)\n"
_ERROR_MESSAGE_LIMIT = 4000


def _blob_key(workspace_id: UUID, sha256: str) -> str:
    return _BLOB_KEY.format(workspace_id=workspace_id, sha256=sha256)


def _artifact_filename(path: str) -> str:
    """Flatten a relative path into an artifact filename of at most 255 chars."""
    return path.replace("/", "_")[:255]


def _read_blob(storage: HdlStorage, workspace_id: UUID, sha256: str) -> bytes:
    stream = storage.open(_blob_key(workspace_id, sha256))
    try:
        return stream.read()
    finally:
        stream.close()


def _write_blob(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def _short_error(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"[:_ERROR_MESSAGE_LIMIT]


def _exit_error(log: str, exit_code: int) -> str:
    message = log.strip()
    if not message:
        return f"Tool exited with code {exit_code}"
    return message[:_ERROR_MESSAGE_LIMIT]


def _sources(revision: RevisionDetail) -> list[str]:
    """Return the revision's Verilog sources in stable path order."""
    return sorted(
        file.path
        for file in revision.files
        if file.kind == FileKind.FILE and file.path.lower().endswith(_SOURCE_SUFFIXES)
    )


async def _materialize(
    storage: HdlStorage, revision: RevisionDetail, workdir: Path
) -> None:
    """Write a revision's manifest into a fresh work directory.

    Every path is validated and checked to resolve inside ``workdir`` so a
    stored ``..`` or absolute path cannot escape it.

    Raises:
        InvalidPath: a manifest path is not canonical or escapes ``workdir``.
        RevisionSourceMissing: a file entry has no stored content hash.
    """
    root = workdir.resolve()
    for entry in revision.files:
        validate_path(entry.path)
        target = (workdir / entry.path).resolve()
        if not target.is_relative_to(root):
            raise InvalidPath(entry.path)

        if entry.kind == FileKind.DIR:
            await run_in_threadpool(target.mkdir, parents=True, exist_ok=True)
            continue
        if entry.sha256 is None:
            raise RevisionSourceMissing(entry.path)
        data = await run_in_threadpool(
            _read_blob, storage, revision.workspace_id, entry.sha256
        )
        await run_in_threadpool(_write_blob, target, data)


async def _upload_artifact(
    storage: HdlStorage,
    repository: HdlRepository,
    job: Job,
    kind: ArtifactKind,
    relative_path: str,
    content_type: str,
    data: bytes,
) -> None:
    """Store an artifact blob, then record its row."""
    filename = _artifact_filename(relative_path)
    artifact_id = uuid4()
    object_key = _ARTIFACT_KEY.format(
        workspace_id=job.workspace_id,
        job_id=job.id,
        artifact_id=artifact_id,
        filename=filename,
    )
    sha256 = hashlib.sha256(data).hexdigest()
    await run_in_threadpool(
        storage.put, object_key, BytesIO(data), len(data), content_type
    )
    await repository.add_artifact(
        artifact_id,
        job.id,
        kind,
        filename,
        content_type,
        len(data),
        sha256,
        object_key,
    )


def _upload_target(
    workdir: Path, relative_path: str, max_bytes: int
) -> Path | None:
    """Return the file to upload, or None when the output must be skipped."""
    root = workdir.resolve()
    target = (workdir / relative_path).resolve()
    if not target.is_relative_to(root):
        logger.warning(
            "Skipping generated file outside the work directory: %s", relative_path
        )
        return None
    if not target.is_file():
        logger.warning("Skipping missing generated file: %s", relative_path)
        return None
    size = target.stat().st_size
    if size == 0:
        logger.info("Skipping zero-byte generated file: %s", relative_path)
        return None
    if size > max_bytes:
        logger.warning(
            "Skipping oversized generated file: %s (%s bytes)",
            relative_path,
            size,
        )
        return None
    return target


async def _upload_tool_result(
    storage: HdlStorage,
    repository: HdlRepository,
    job: Job,
    workdir: Path,
    result: ToolResult,
    log_filename: str,
    limits: JobLimits,
) -> set[str]:
    """Upload a tool's log and generated files, returning uploaded relative paths."""
    log = result.log if result.log else _EMPTY_LOG
    await _upload_artifact(
        storage,
        repository,
        job,
        ArtifactKind.LOG,
        log_filename,
        _LOG_CONTENT_TYPE,
        log.encode("utf-8"),
    )

    uploaded = set()
    for generated in result.generated:
        target = _upload_target(workdir, generated.path, limits.fsize_bytes)
        if target is None:
            continue
        data = await run_in_threadpool(target.read_bytes)
        await _upload_artifact(
            storage,
            repository,
            job,
            generated.kind,
            generated.path,
            generated.content_type,
            data,
        )
        uploaded.add(generated.path)
    return uploaded


def _read_regular_file(path: Path) -> bytes:
    """Read a regular file, refusing to follow a symlink at the final component."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError(f"{path} is not a regular file")
        return stream.read()


async def _upload_partial_log(
    storage: HdlStorage,
    repository: HdlRepository,
    job: Job,
    workdir: Path | None,
) -> None:
    """Best-effort upload of an adapter's tool log after a timeout or cancellation.

    The tool is user-controlled, so the log must be a regular file that really
    lives inside the work directory; a symlink could otherwise exfiltrate any
    file the worker user can read.
    """
    if workdir is None:
        return
    try:
        path = workdir / TOOL_LOG_NAME
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            logger.warning("Skipping symlinked partial tool log: %s", path)
            return
        if not stat.S_ISREG(info.st_mode):
            logger.warning("Skipping non-regular partial tool log: %s", path)
            return
        if not path.resolve().is_relative_to(workdir.resolve()):
            logger.warning(
                "Skipping partial tool log outside the work directory: %s", path
            )
            return

        data = await run_in_threadpool(_read_regular_file, path)
        if not data:
            return
        await _upload_artifact(
            storage,
            repository,
            job,
            ArtifactKind.LOG,
            TOOL_LOG_NAME,
            _LOG_CONTENT_TYPE,
            data,
        )
    except FileNotFoundError:
        return
    except Exception:
        logger.warning(
            "Failed to upload the partial tool log for job %s", job.id, exc_info=True
        )


async def _execute(
    toolchain: Toolchain, job: Job, spec: ToolSpec
) -> ToolResult:
    """Dispatch the job to the adapter for its job type."""
    if job.job_type == JobType.COMPILE:
        return await toolchain.compiler.compile(spec)
    if job.job_type == JobType.SIMULATE:
        return await toolchain.simulator.simulate(spec)
    return await toolchain.synthesizer.synthesize(spec)


async def run_job(
    job_id: UUID,
    repository: HdlRepository,
    storage: HdlStorage,
    toolchain: Toolchain,
    limits: JobLimits,
) -> None:
    """Claim and execute one EDA job, recording its outcome and artifacts.

    The job is materialized into a temporary work directory that is always
    removed. Cancellation marks the job CANCELLED and re-raises; a timeout or
    any other failure marks it FAILED without raising, so one bad job cannot
    stop the worker loop.
    """
    job = await repository.claim_job(job_id)
    if job is None:
        return

    workdir: Path | None = None
    tool_name = job.tool_name
    tool_version: str | None = None
    command: str | None = None
    exit_code: int | None = None
    try:
        revision = await repository.get_revision(job.workspace_id, job.revision_id)
        if revision is None:
            await repository.finish_job(
                job.id,
                JobStatus.FAILED,
                tool_name,
                None,
                None,
                None,
                "Revision not found",
            )
            return

        workdir = Path(tempfile.mkdtemp(prefix="hdl-job-"))
        await _materialize(storage, revision, workdir)

        output_dir = workdir / "build"
        await run_in_threadpool(output_dir.mkdir, parents=True, exist_ok=True)
        spec = ToolSpec(
            workdir=workdir,
            sources=_sources(revision),
            top_module=job.top_module,
            output_dir=output_dir,
            limits=limits,
        )

        result = await _execute(toolchain, job, spec)
        tool_name = result.tool_name
        tool_version = result.tool_version
        command = result.command
        exit_code = result.exit_code
        uploaded = await _upload_tool_result(
            storage, repository, job, workdir, result, _LOG_FILENAME, limits
        )

        if (
            job.job_type == JobType.SYNTHESIZE
            and result.exit_code == 0
            and _NETLIST_PATH in uploaded
        ):
            rendered = await toolchain.schematic_renderer.render(
                workdir, _NETLIST_PATH, limits
            )
            await _upload_tool_result(
                storage,
                repository,
                job,
                workdir,
                rendered,
                _RENDER_LOG_FILENAME,
                limits,
            )
            if rendered.exit_code != 0:
                await repository.finish_job(
                    job.id,
                    JobStatus.FAILED,
                    rendered.tool_name,
                    rendered.tool_version,
                    rendered.command,
                    rendered.exit_code,
                    _exit_error(rendered.log, rendered.exit_code),
                )
                return

        if result.exit_code != 0:
            await repository.finish_job(
                job.id,
                JobStatus.FAILED,
                tool_name,
                tool_version,
                command,
                exit_code,
                _exit_error(result.log, result.exit_code),
            )
            return

        await repository.finish_job(
            job.id,
            JobStatus.SUCCEEDED,
            tool_name,
            tool_version,
            command,
            exit_code,
            None,
        )
    except ToolTimeout:
        await _upload_partial_log(storage, repository, job, workdir)
        await repository.finish_job(
            job.id,
            JobStatus.FAILED,
            tool_name,
            None,
            None,
            None,
            f"Timed out after {limits.timeout_seconds} seconds",
        )
    except asyncio.CancelledError:
        await _upload_partial_log(storage, repository, job, workdir)
        await repository.finish_job(
            job.id,
            JobStatus.CANCELLED,
            tool_name,
            None,
            None,
            None,
            "Job cancelled",
        )
        raise
    except Exception as error:
        logger.exception("HDL job %s failed", job.id)
        await repository.finish_job(
            job.id,
            JobStatus.FAILED,
            tool_name,
            None,
            None,
            None,
            _short_error(error),
        )
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
