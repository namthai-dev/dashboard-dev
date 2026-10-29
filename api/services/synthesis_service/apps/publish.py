import hashlib
import json
import shutil
import tempfile
import zipfile
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from tempfile import SpooledTemporaryFile
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.synthesis_service.apps.bundle import extract_bundle, read_object
from services.synthesis_service.apps.ports import (
    SynthesisRunRepository,
    SynthesisStorage,
)
from services.synthesis_service.domains.entities import (
    RunStatus,
    SynthesisRelease,
    SynthesisRun,
    SynthesisRunArtifact,
)
from services.synthesis_service.domains.errors import (
    BundleIntegrityError,
    RunNotPublishable,
    SynthesisRunNotFound,
)

CONTRACT_VERSION = 1
DELIVERABLE_KIND = "SYNTHESIS_RESULT"
PRODUCED_BY_STAGE = "SYNTHESIS"
PRODUCED_BY_SERVICE = "synthesis_service"
BUNDLE_CONTENT_TYPE = "application/zip"
_BUNDLE_KEY = "deliverables/{release_id}/bundle.zip"
_SOURCE_PREFIX = "src/"
_INCLUDED_SOURCES = ("project.yaml",)


def _isoformat(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _envelope(
    run: SynthesisRun,
    deliverable_id: UUID,
    evidence: dict,
    created_by_user_id: UUID,
    created_at: datetime,
    bundle: dict,
) -> dict:
    return {
        "contract_version": CONTRACT_VERSION,
        "deliverable_kind": DELIVERABLE_KIND,
        "deliverable_id": str(deliverable_id),
        "project_id": str(run.project_id),
        "produced_by_stage": PRODUCED_BY_STAGE,
        "produced_by_service": PRODUCED_BY_SERVICE,
        "source_revision_id": str(run.deliverable_id),
        "evidence": evidence,
        "bundle": bundle,
        "created_by_user_id": str(created_by_user_id),
        "created_at": _isoformat(created_at),
    }


def _release_envelope(run: SynthesisRun, release: SynthesisRelease) -> dict:
    return _envelope(
        run,
        release.id,
        release.evidence,
        release.published_by_user_id,
        release.published_at,
        {
            "object_key": release.bundle_object_key,
            "sha256": release.bundle_sha256,
            "size_bytes": release.bundle_size_bytes,
            "content_type": BUNDLE_CONTENT_TYPE,
        },
    )


def _artifact_path(artifact: SynthesisRunArtifact) -> str:
    filename = artifact.filename.replace("/", "_")
    return f"artifacts/SYNTHESIS/{artifact.id}/{filename}"


def build_release_bundle(
    sources: list[tuple[str, bytes]],
    artifacts: list[tuple[str, bytes]],
    metrics: dict,
    envelope: dict,
    max_bytes: int,
) -> tuple[BytesIO, str, int]:
    """Build the synthesis deliverable ZIP and return it with its SHA-256 and size.

    The embedded envelope omits ``bundle.sha256`` and ``bundle.size_bytes``
    because the archive cannot contain its own digest.
    """
    files: list[tuple[str, bytes]] = list(sources)
    files.extend(artifacts)
    files.append(
        (
            "synthesis/metrics.json",
            json.dumps(metrics, indent=2, sort_keys=True).encode(),
        )
    )
    files.append(
        (
            "deliverable.json",
            json.dumps(envelope, indent=2, sort_keys=True).encode(),
        )
    )

    if sum(len(data) for _, data in files) > max_bytes:
        raise BundleIntegrityError("Deliverable bundle exceeds the size cap")

    archive_file = SpooledTemporaryFile()  # noqa: SIM115
    digests: dict[str, str] = {}
    with zipfile.ZipFile(archive_file, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, data in files:
            archive.writestr(path, data)
            digests[path] = hashlib.sha256(data).hexdigest()
        sums = "".join(
            f"{digests[path]}  {path}\n" for path in sorted(digests)
        )
        archive.writestr("SHA256SUMS", sums.encode())

    archive_file.seek(0)
    digest = hashlib.sha256()
    while chunk := archive_file.read(1024 * 1024):
        digest.update(chunk)
    archive_file.seek(0, 2)
    size_bytes = archive_file.tell()
    archive_file.seek(0)
    return archive_file, digest.hexdigest(), size_bytes


async def _source_files(
    storage: SynthesisStorage,
    run: SynthesisRun,
    workdir: Path,
    max_uncompressed_bytes: int,
) -> list[tuple[str, bytes]]:
    """Extract the upstream bundle and return the sources the bundle keeps."""
    data = await run_in_threadpool(read_object, storage, run.bundle_key)
    if len(data) != run.bundle_size_bytes or hashlib.sha256(data).hexdigest() != (
        run.bundle_sha256
    ):
        raise BundleIntegrityError("Upstream bundle failed its SHA-256 check")
    paths = await run_in_threadpool(
        extract_bundle, data, workdir, max_uncompressed_bytes
    )
    kept = [
        path
        for path in sorted(paths)
        if path in _INCLUDED_SOURCES or path.startswith(_SOURCE_PREFIX)
    ]
    if not kept:
        raise BundleIntegrityError("Upstream bundle contains no sources")
    return [(path, (workdir / path).read_bytes()) for path in kept]


async def publish_run(
    repository: SynthesisRunRepository,
    storage: SynthesisStorage,
    run_id: UUID,
    published_by_user_id: UUID,
    max_bundle_bytes: int,
    max_uncompressed_bytes: int,
) -> tuple[dict, bool]:
    """Publish a succeeded run's results as an immutable SYNTHESIS_RESULT deliverable.

    Returns the envelope and whether this call created the release. A repeated
    call returns the existing release unchanged.
    """
    run = await repository.get(run_id)
    if run is None:
        raise SynthesisRunNotFound

    existing = await repository.get_release_for_run(run_id)
    if existing is not None:
        return _release_envelope(run, existing), False

    if run.status is not RunStatus.SUCCEEDED:
        raise RunNotPublishable("Run must have succeeded before publishing")
    if run.metrics is None:
        raise RunNotPublishable("Run has no synthesis metrics")
    if (
        run.bundle_key is None
        or run.bundle_sha256 is None
        or run.bundle_size_bytes is None
    ):
        raise BundleIntegrityError("Run has no upstream bundle")

    artifacts = await repository.artifacts_for_run(run_id)
    artifact_entries = []
    artifact_files: list[tuple[str, bytes]] = []
    for artifact in artifacts:
        bundle_path = _artifact_path(artifact)
        data = await run_in_threadpool(
            read_object, storage, artifact.object_key
        )
        artifact_files.append((bundle_path, data))
        artifact_entries.append(
            {
                "artifact_id": str(artifact.id),
                "kind": artifact.kind.value,
                "filename": artifact.filename,
                "sha256": artifact.sha256,
                "size_bytes": artifact.size_bytes,
                "bundle_path": bundle_path,
            }
        )

    workdir = Path(tempfile.mkdtemp(prefix=f"synthesis-publish-{run_id}-"))
    try:
        sources = await _source_files(
            storage, run, workdir, max_uncompressed_bytes
        )
    finally:
        await run_in_threadpool(shutil.rmtree, workdir, True)

    evidence = {
        "policy": {"required_run_status": RunStatus.SUCCEEDED.value},
        "run": {
            "run_id": str(run.id),
            "project_id": str(run.project_id),
            "handoff_id": str(run.handoff_id),
            "upstream_deliverable_id": str(run.deliverable_id),
            "top_module": run.top_module,
            "bundle_sha256": run.bundle_sha256,
        },
        "metrics": run.metrics,
        "artifacts": artifact_entries,
    }

    release_id = uuid4()
    object_key = _BUNDLE_KEY.format(release_id=release_id)
    inner = _envelope(
        run,
        release_id,
        evidence,
        published_by_user_id,
        datetime.now(UTC),
        {"object_key": object_key, "content_type": BUNDLE_CONTENT_TYPE},
    )
    bundle, sha256, size_bytes = await run_in_threadpool(
        build_release_bundle,
        sources,
        artifact_files,
        run.metrics,
        inner,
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
        run_id,
        evidence,
        object_key,
        sha256,
        size_bytes,
        published_by_user_id,
    )
    return _release_envelope(run, release), release.id == release_id


async def get_release(
    repository: SynthesisRunRepository, run_id: UUID
) -> dict:
    """Return a run's published SYNTHESIS_RESULT envelope or raise 409."""
    run = await repository.get(run_id)
    if run is None:
        raise SynthesisRunNotFound
    release = await repository.get_release_for_run(run_id)
    if release is None:
        raise RunNotPublishable("Run has not been published")
    return _release_envelope(run, release)
