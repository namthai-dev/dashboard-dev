import hashlib
from datetime import UTC, datetime
from typing import BinaryIO
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.hdl_service.apps.bundles import build_release_bundle
from services.hdl_service.apps.errors import (
    ArtifactNotFound,
    MissingEvidence,
    ReleaseNotFound,
    RevisionNotFound,
    WorkspaceNotFound,
)
from services.hdl_service.apps.exports import project_yaml
from services.hdl_service.apps.ports import HdlRepository, HdlStorage
from services.hdl_service.domains.entities import (
    ArtifactKind,
    Job,
    JobArtifact,
    JobStatus,
    JobType,
    RevisionDetail,
    Workspace,
    WorkspaceRelease,
)

CONTRACT_VERSION = 1
DELIVERABLE_KIND = "HDL_REVISION"
PRODUCED_BY_STAGE = "RTL"
PRODUCED_BY_SERVICE = "hdl_service"
BUNDLE_CONTENT_TYPE = "application/zip"
_BUNDLE_KEY = "deliverables/{release_id}/bundle.zip"


def _isoformat(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _manifest_yaml(workspace: Workspace, revision: RevisionDetail) -> str:
    return project_yaml(
        workspace.name,
        revision.top_module,
        revision.simulation_top_module,
        revision.files,
    )


def _latest_per_type(jobs: list[Job], required_types: list[JobType]) -> list[Job]:
    """Pick the latest succeeded job for each required type."""
    selected = []
    for job_type in required_types:
        candidates = [job for job in jobs if job.job_type == job_type]
        if not candidates:
            continue
        selected.append(
            max(
                candidates,
                key=lambda job: (job.finished_at or job.created_at, job.created_at),
            )
        )
    return selected


def _job_entry(job: Job) -> dict:
    return {
        "job_type": job.job_type.value,
        "job_id": str(job.id),
        "status": job.status.value,
        "tool_name": job.tool_name,
        "tool_version": job.tool_version,
        "exit_code": job.exit_code,
    }


def _artifact_entry(job: Job, artifact: JobArtifact) -> dict:
    return {
        "job_id": str(job.id),
        "artifact_id": str(artifact.id),
        "kind": artifact.kind.value,
        "filename": artifact.filename,
        "sha256": artifact.sha256,
        "size_bytes": artifact.size_bytes,
        "bundle_path": (
            f"artifacts/{job.job_type.value}/{artifact.id}/{artifact.filename}"
        ),
    }


def _has_kind(artifacts: list[JobArtifact], kind: ArtifactKind) -> bool:
    return any(artifact.kind == kind for artifact in artifacts)


def _envelope(
    project_id: UUID,
    deliverable_id: UUID,
    revision: RevisionDetail,
    evidence: dict,
    created_by_user_id: UUID,
    created_at: datetime,
    bundle: dict,
) -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "deliverable_kind": DELIVERABLE_KIND,
        "deliverable_id": str(deliverable_id),
        "project_id": str(project_id),
        "produced_by_stage": PRODUCED_BY_STAGE,
        "produced_by_service": PRODUCED_BY_SERVICE,
        "source_revision_id": str(revision.id),
        "evidence": evidence,
        "bundle": bundle,
        "created_by_user_id": str(created_by_user_id),
        "created_at": _isoformat(created_at),
    }


def _release_envelope(project_id: UUID, release: WorkspaceRelease) -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "deliverable_kind": DELIVERABLE_KIND,
        "deliverable_id": str(release.id),
        "project_id": str(project_id),
        "produced_by_stage": PRODUCED_BY_STAGE,
        "produced_by_service": PRODUCED_BY_SERVICE,
        "source_revision_id": str(release.revision_id),
        "evidence": release.evidence,
        "bundle": {
            "object_key": release.bundle_object_key,
            "sha256": release.bundle_sha256,
            "size_bytes": release.bundle_size_bytes,
            "content_type": BUNDLE_CONTENT_TYPE,
        },
        "created_by_user_id": str(release.published_by_user_id),
        "created_at": _isoformat(release.published_at),
    }


async def _select_evidence(
    repository: HdlRepository,
    workspace_id: UUID,
    revision_id: UUID,
    required_types: list[JobType],
) -> tuple[list[Job], list[tuple[Job, JobArtifact]]]:
    """Return the selected jobs and their artifacts, or raise MissingEvidence."""
    jobs = await repository.list_jobs(
        workspace_id, None, JobStatus.SUCCEEDED, revision_id
    )
    selected = _latest_per_type(jobs, required_types)
    found = {job.job_type for job in selected}
    missing = [
        job_type.value for job_type in required_types if job_type not in found
    ]

    pairs: list[tuple[Job, JobArtifact]] = []
    for job in selected:
        artifacts = await repository.list_artifacts(job.id)
        if not _has_kind(artifacts, ArtifactKind.LOG):
            missing.append(f"{job.job_type.value} LOG")
        if job.job_type == JobType.SYNTHESIZE and not _has_kind(
            artifacts, ArtifactKind.NETLIST
        ):
            missing.append("SYNTHESIZE NETLIST")
        pairs.extend((job, artifact) for artifact in artifacts)

    if missing:
        raise MissingEvidence(missing)
    return selected, pairs


async def publish_revision(
    repository: HdlRepository,
    storage: HdlStorage,
    workspace_id: UUID,
    revision_id: UUID,
    published_by_user_id: UUID,
    required_types: tuple[str, ...],
    max_bundle_bytes: int,
) -> tuple[dict, bool]:
    """Publish a revision's evidence as an immutable release.

    Returns the deliverable envelope and whether this call created the release.
    A repeated call returns the existing release unchanged.
    """
    workspace = await repository.get_workspace(workspace_id)
    if workspace is None:
        raise WorkspaceNotFound
    revision = await repository.get_revision(workspace_id, revision_id)
    if revision is None:
        raise RevisionNotFound

    existing = await repository.get_release_for_revision(workspace_id, revision_id)
    if existing is not None:
        return _release_envelope(workspace.project_id, existing), False

    required = [JobType(value) for value in required_types]
    jobs, pairs = await _select_evidence(
        repository, workspace_id, revision_id, required
    )

    manifest = _manifest_yaml(workspace, revision)
    policy = {"required_job_types": [job_type.value for job_type in required]}
    evidence = {
        "policy": policy,
        "revision": {
            "workspace_id": str(workspace_id),
            "revision_id": str(revision.id),
            "sequence": revision.sequence,
            "top_module": revision.top_module,
            "simulation_top_module": revision.simulation_top_module,
            "manifest_sha256": hashlib.sha256(manifest.encode("utf-8")).hexdigest(),
        },
        "jobs": [_job_entry(job) for job in jobs],
        "artifacts": [_artifact_entry(job, artifact) for job, artifact in pairs],
    }

    release_id = uuid4()
    object_key = _BUNDLE_KEY.format(release_id=release_id)
    inner = _envelope(
        workspace.project_id,
        release_id,
        revision,
        evidence,
        published_by_user_id,
        datetime.now(UTC),
        {"object_key": object_key, "content_type": BUNDLE_CONTENT_TYPE},
    )
    bundle, sha256, size_bytes = await run_in_threadpool(
        build_release_bundle,
        storage,
        workspace_id,
        revision,
        manifest,
        inner,
        [(job.job_type.value, artifact) for job, artifact in pairs],
        max_bundle_bytes,
    )
    try:
        await run_in_threadpool(
            storage.put, object_key, bundle, size_bytes, BUNDLE_CONTENT_TYPE
        )
    finally:
        bundle.close()

    release = await repository.add_release(
        release_id,
        workspace_id,
        revision_id,
        policy,
        evidence,
        object_key,
        sha256,
        size_bytes,
        published_by_user_id,
    )
    return _release_envelope(workspace.project_id, release), release.id == release_id


async def get_release(
    repository: HdlRepository, workspace_id: UUID, revision_id: UUID
) -> dict:
    """Return the deliverable envelope for a published revision or raise 404."""
    workspace = await repository.get_workspace(workspace_id)
    if workspace is None:
        raise WorkspaceNotFound
    if await repository.get_revision(workspace_id, revision_id) is None:
        raise RevisionNotFound
    release = await repository.get_release_for_revision(workspace_id, revision_id)
    if release is None:
        raise ReleaseNotFound
    return _release_envelope(workspace.project_id, release)


async def open_release_bundle(
    repository: HdlRepository, storage: HdlStorage, release_id: UUID
) -> tuple[BinaryIO, str]:
    """Open a release's stored bundle and the attachment filename to serve it as."""
    release = await repository.get_release(release_id)
    if release is None:
        raise ReleaseNotFound
    stream = await run_in_threadpool(storage.open, release.bundle_object_key)
    return stream, f"deliverable-{release.id}.zip"


async def get_release_artifact(
    repository: HdlRepository, release_id: UUID, artifact_id: UUID
) -> JobArtifact:
    """Return an artifact recorded in a release's evidence, or raise 404."""
    release = await repository.get_release(release_id)
    if release is None:
        raise ReleaseNotFound
    published = {
        entry.get("artifact_id") for entry in release.evidence.get("artifacts", [])
    }
    if str(artifact_id) not in published:
        raise ArtifactNotFound
    artifact = await repository.get_artifact(artifact_id)
    if artifact is None:
        raise ArtifactNotFound
    return artifact
