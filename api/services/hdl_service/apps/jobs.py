from uuid import UUID, uuid4

from services.hdl_service.apps.errors import (
    JobNotCancellable,
    JobNotFound,
    QueueUnavailable,
    RevisionNotFound,
    RevisionSourceMissing,
    TopModuleRequired,
    WorkspaceNotFound,
)
from services.hdl_service.apps.ports import HdlRepository, JobQueue
from services.hdl_service.domains.entities import (
    FileKind,
    Job,
    JobDetail,
    JobStatus,
    JobType,
    RevisionDetail,
)

_SOURCE_SUFFIXES = (".v", ".sv")
_TOOL_NAMES = {
    JobType.COMPILE: "icarus",
    JobType.SIMULATE: "icarus",
    JobType.SYNTHESIZE: "yosys",
}
_QUEUE_ERROR = "Job queue unavailable"


def _has_source(revision: RevisionDetail) -> bool:
    return any(
        file.kind == FileKind.FILE and file.path.lower().endswith(_SOURCE_SUFFIXES)
        for file in revision.files
    )


def _top_module(job_type: JobType, revision: RevisionDetail) -> str | None:
    if job_type == JobType.SYNTHESIZE:
        if revision.top_module is None:
            raise TopModuleRequired
        return revision.top_module
    return revision.simulation_top_module


async def create_job(
    repository: HdlRepository,
    queue: JobQueue,
    workspace_id: UUID,
    job_type: JobType,
    revision_id: UUID,
    created_by_user_id: UUID,
) -> Job:
    """Queue an EDA job for a revision scoped to the workspace."""
    revision = await repository.get_revision(workspace_id, revision_id)
    if revision is None:
        raise RevisionNotFound
    if not _has_source(revision):
        raise RevisionSourceMissing

    tool_name = _TOOL_NAMES[job_type]
    job = await repository.add_job(
        uuid4(),
        workspace_id,
        revision_id,
        job_type,
        tool_name,
        _top_module(job_type, revision),
        created_by_user_id,
    )

    try:
        await queue.enqueue(job.id)
    except QueueUnavailable:
        await repository.finish_job(
            job.id,
            JobStatus.FAILED,
            tool_name,
            None,
            None,
            None,
            _QUEUE_ERROR,
        )
        raise
    return job


async def list_jobs(
    repository: HdlRepository,
    workspace_id: UUID,
    job_type: JobType | None = None,
    status: JobStatus | None = None,
    revision_id: UUID | None = None,
) -> list[Job]:
    """Return a workspace's jobs newest-first, optionally filtered."""
    if await repository.get_workspace(workspace_id) is None:
        raise WorkspaceNotFound
    if revision_id is not None and (
        await repository.get_revision(workspace_id, revision_id) is None
    ):
        raise RevisionNotFound
    return await repository.list_jobs(
        workspace_id, job_type, status, revision_id
    )


async def get_job(repository: HdlRepository, job_id: UUID) -> JobDetail:
    """Return a job with its artifacts or raise JobNotFound."""
    job = await repository.get_job(job_id)
    if job is None:
        raise JobNotFound
    return job


async def cancel_job(
    repository: HdlRepository, queue: JobQueue, job_id: UUID
) -> Job:
    """Cancel a queued or running job, or raise JobNotCancellable."""
    job = await repository.get_job(job_id)
    if job is None:
        raise JobNotFound

    if job.status == JobStatus.QUEUED:
        cancelled = await repository.cancel_queued_job(job_id)
        if cancelled is None:
            raise JobNotCancellable
        return cancelled

    if job.status == JobStatus.RUNNING:
        if not await queue.abort(job_id):
            raise JobNotCancellable
        return job

    raise JobNotCancellable
