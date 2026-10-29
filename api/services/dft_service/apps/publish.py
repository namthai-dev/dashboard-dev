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

from services.dft_service.apps.bundle import (
    BundleRef,
    extract_bundle,
    kept_upstream_paths,
    read_object,
    verify_bundle,
)
from services.dft_service.apps.errors import (
    BundleIntegrityError,
    DftRunNotFound,
    RunNotPublishable,
)
from services.dft_service.apps.ports import DftRepository, DftStorage
from services.dft_service.domains.entities import (
    DftArtifact,
    DftRelease,
    DftRun,
    RunStatus,
)

CONTRACT_VERSION = 1
DELIVERABLE_KIND = "DFT_RESULT"
PRODUCED_BY_STAGE = "DFT"
PRODUCED_BY_SERVICE = "dft_service"
BUNDLE_CONTENT_TYPE = "application/zip"
_BUNDLE_KEY = "deliverables/{release_id}/bundle.zip"
REQUIRED_SUMMARY_FIELDS = ("scan_chains", "coverage", "patterns", "tool")


def _isoformat(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _envelope(
    run: DftRun,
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


def _release_envelope(run: DftRun, release: DftRelease) -> dict:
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


def _artifact_path(artifact: DftArtifact) -> str:
    filename = artifact.filename.replace("/", "_")
    return f"artifacts/DFT/{artifact.id}/{filename}"


def build_release_bundle(
    sources: list[tuple[str, bytes]],
    artifacts: list[tuple[str, bytes]],
    summary: dict,
    envelope: dict,
    max_bytes: int,
) -> tuple[BytesIO, str, int]:
    """Build the DFT deliverable ZIP and return it with its SHA-256 and size.

    The embedded envelope omits ``bundle.sha256`` and ``bundle.size_bytes``
    because the archive cannot contain its own digest.
    """
    files: list[tuple[str, bytes]] = list(sources)
    files.extend(artifacts)
    files.append(
        (
            "dft/summary.json",
            json.dumps(summary, indent=2, sort_keys=True).encode(),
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


def _incomplete_summary(run: DftRun) -> list[str]:
    summary = run.summary or {}
    return [
        field
        for field in REQUIRED_SUMMARY_FIELDS
        if summary.get(field) in (None, "")
    ]


async def _upstream_files(
    storage: DftStorage,
    run: DftRun,
    workdir: Path,
    max_uncompressed_bytes: int,
) -> list[tuple[str, bytes]]:
    ref = BundleRef(run.bundle_key, run.bundle_sha256, run.bundle_size_bytes)
    data = await run_in_threadpool(read_object, storage, ref.object_key)
    verify_bundle(data, ref)
    paths = await run_in_threadpool(
        extract_bundle, data, workdir, max_uncompressed_bytes
    )
    kept = kept_upstream_paths(paths)
    if not kept:
        raise BundleIntegrityError("Upstream bundle contains no sources")
    return [(path, (workdir / path).read_bytes()) for path in kept]


async def publish_run(
    repository: DftRepository,
    storage: DftStorage,
    run_id: UUID,
    published_by_user_id: UUID,
    max_bundle_bytes: int,
    max_uncompressed_bytes: int,
) -> tuple[dict, bool]:
    """Publish a completed run's evidence as an immutable DFT_RESULT deliverable."""
    run = await repository.get(run_id)
    if run is None:
        raise DftRunNotFound

    existing = await repository.get_release_for_run(run_id)
    if existing is not None:
        return _release_envelope(run, existing), False

    if run.status is not RunStatus.SUCCEEDED:
        raise RunNotPublishable("Run must have succeeded before publishing")
    missing = _incomplete_summary(run)
    if missing:
        raise RunNotPublishable(
            f"Summary is missing {', '.join(missing)}"
        )
    artifacts = await repository.list_artifacts(run_id)
    if not artifacts:
        raise RunNotPublishable("Run has no evidence artifacts")
    if (
        run.bundle_key is None
        or run.bundle_sha256 is None
        or run.bundle_size_bytes is None
    ):
        raise BundleIntegrityError("Run has no upstream deliverable")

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
                "kind": artifact.kind,
                "filename": artifact.filename,
                "sha256": artifact.sha256,
                "size_bytes": artifact.size_bytes,
                "bundle_path": bundle_path,
            }
        )

    workdir = Path(tempfile.mkdtemp(prefix=f"dft-publish-{run_id}-"))
    try:
        sources = await _upstream_files(
            storage, run, workdir, max_uncompressed_bytes
        )
    finally:
        await run_in_threadpool(shutil.rmtree, workdir, True)

    summary = run.summary or {}
    evidence = {
        "policy": {
            "required_run_status": RunStatus.SUCCEEDED.value,
            "required_summary_fields": list(REQUIRED_SUMMARY_FIELDS),
        },
        "run": {
            "run_id": str(run.id),
            "project_id": str(run.project_id),
            "handoff_id": str(run.handoff_id),
            "upstream_deliverable_id": str(run.deliverable_id),
            "bundle_sha256": run.bundle_sha256,
        },
        "summary": summary,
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
        summary,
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


async def get_release(repository: DftRepository, run_id: UUID) -> dict:
    """Return a run's published DFT_RESULT envelope or raise 409."""
    run = await repository.get(run_id)
    if run is None:
        raise DftRunNotFound
    release = await repository.get_release_for_run(run_id)
    if release is None:
        raise RunNotPublishable("Run has not been published")
    return _release_envelope(run, release)
