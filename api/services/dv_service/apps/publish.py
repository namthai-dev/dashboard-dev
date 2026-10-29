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

from services.dv_service.apps.ports import DvRunRepository, DvStorage
from services.dv_service.apps.prepare import extract_bundle, read_object
from services.dv_service.domains.entities import (
    DvRelease,
    DvRun,
    DvRunArtifact,
    DvTest,
    DvTestStatus,
    RunStatus,
)
from services.dv_service.domains.errors import (
    BundleIntegrityError,
    DvRunNotFound,
    RunNotPublishable,
)

CONTRACT_VERSION = 1
DELIVERABLE_KIND = "DV_RESULT"
PRODUCED_BY_STAGE = "DV"
PRODUCED_BY_SERVICE = "dv_service"
BUNDLE_CONTENT_TYPE = "application/zip"
_BUNDLE_KEY = "deliverables/{release_id}/bundle.zip"
_INCLUDED_SOURCES = ("project.yaml",)
_SOURCE_PREFIX = "src/"


def _isoformat(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _envelope(
    run: DvRun,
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


def _release_envelope(run: DvRun, release: DvRelease) -> dict:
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


def _test_entry(test: DvTest) -> dict:
    return {
        "name": test.name,
        "top_module": test.top_module,
        "status": test.status.value,
        "exit_code": test.exit_code,
        "log_artifact_id": (
            str(test.log_artifact_id) if test.log_artifact_id else None
        ),
        "vcd_artifact_id": (
            str(test.vcd_artifact_id) if test.vcd_artifact_id else None
        ),
    }


def _artifact_owner(tests: list[DvTest]) -> dict[UUID, str]:
    owner: dict[UUID, str] = {}
    for test in tests:
        if test.log_artifact_id:
            owner[test.log_artifact_id] = test.name
        if test.vcd_artifact_id:
            owner[test.vcd_artifact_id] = test.name
    return owner


def _artifact_path(test_name: str, artifact: DvRunArtifact) -> str:
    filename = artifact.filename.replace("/", "_")
    return f"artifacts/{test_name}/{artifact.id}/{filename}"


def build_release_bundle(
    sources: list[tuple[str, bytes]],
    artifacts: list[tuple[str, DvRunArtifact, bytes]],
    results: dict,
    envelope: dict,
    max_bytes: int,
) -> tuple[BytesIO, str, int]:
    """Build the DV deliverable ZIP and return it with its SHA-256 and size.

    The embedded envelope omits ``bundle.sha256`` and ``bundle.size_bytes``
    because the archive cannot contain its own digest.
    """
    files: list[tuple[str, bytes]] = list(sources)
    files.extend((path, data) for path, _, data in artifacts)
    files.append(
        ("dv/results.json", json.dumps(results, indent=2, sort_keys=True).encode())
    )
    files.append(
        (
            "deliverable.json",
            json.dumps(envelope, indent=2, sort_keys=True).encode(),
        )
    )

    written = sum(len(data) for _, data in files)
    if written > max_bytes:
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
    storage: DvStorage,
    run: DvRun,
    workdir: Path,
    max_uncompressed_bytes: int,
) -> list[tuple[str, bytes]]:
    """Extract the upstream bundle and return the sources the DV bundle keeps."""
    data = await run_in_threadpool(read_object, storage, run.bundle_key)
    if len(data) != run.bundle_size_bytes or hashlib.sha256(data).hexdigest() != (
        run.bundle_sha256
    ):
        raise BundleIntegrityError(
            "Upstream bundle failed its SHA-256 check"
        )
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
    repository: DvRunRepository,
    storage: DvStorage,
    run_id: UUID,
    published_by_user_id: UUID,
    max_bundle_bytes: int,
    max_uncompressed_bytes: int,
) -> tuple[dict, bool]:
    """Publish a succeeded run's results as an immutable DV_RESULT deliverable.

    Returns the envelope and whether this call created the release. A repeated
    call returns the existing release unchanged.
    """
    run = await repository.get(run_id)
    if run is None:
        raise DvRunNotFound

    existing = await repository.get_release_for_run(run_id)
    if existing is not None:
        return _release_envelope(run, existing), False

    if run.status is not RunStatus.SUCCEEDED:
        raise RunNotPublishable("Run must have succeeded before publishing")
    tests = await repository.tests(run_id)
    if not tests:
        raise RunNotPublishable("Run has no test results")
    if any(test.status is not DvTestStatus.PASS for test in tests):
        raise RunNotPublishable("Every testcase must pass before publishing")
    if (
        run.bundle_key is None
        or run.bundle_sha256 is None
        or run.bundle_size_bytes is None
    ):
        raise BundleIntegrityError("Run has no upstream bundle")

    artifacts = await repository.artifacts_for_run(run_id)
    owner = _artifact_owner(tests)
    artifact_entries = []
    artifact_files: list[tuple[str, DvRunArtifact, bytes]] = []
    for artifact in artifacts:
        test_name = owner.get(artifact.id, "run")
        bundle_path = _artifact_path(test_name, artifact)
        data = await run_in_threadpool(
            read_object, storage, artifact.object_key
        )
        artifact_files.append((bundle_path, artifact, data))
        artifact_entries.append(
            {
                "test": test_name,
                "artifact_id": str(artifact.id),
                "kind": artifact.kind.value,
                "filename": artifact.filename,
                "sha256": artifact.sha256,
                "size_bytes": artifact.size_bytes,
                "bundle_path": bundle_path,
            }
        )

    workdir = Path(tempfile.mkdtemp(prefix=f"dv-publish-{run_id}-"))
    try:
        sources = await _source_files(
            storage, run, workdir, max_uncompressed_bytes
        )
    finally:
        await run_in_threadpool(shutil.rmtree, workdir, True)

    evidence = {
        "policy": {
            "required_run_status": RunStatus.SUCCEEDED.value,
            "required_test_status": DvTestStatus.PASS.value,
        },
        "run": {
            "run_id": str(run.id),
            "project_id": str(run.project_id),
            "handoff_id": str(run.handoff_id),
            "upstream_deliverable_id": str(run.deliverable_id),
            "bundle_sha256": run.bundle_sha256,
        },
        "counts": {"total": len(tests), "passed": len(tests), "failed": 0},
        "tests": [_test_entry(test) for test in tests],
        "artifacts": artifact_entries,
    }
    results = {
        "run_id": str(run.id),
        "counts": evidence["counts"],
        "tests": [_test_entry(test) for test in tests],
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
        results,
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
    repository: DvRunRepository, run_id: UUID
) -> dict:
    """Return a run's published DV_RESULT envelope or raise 409."""
    run = await repository.get(run_id)
    if run is None:
        raise DvRunNotFound
    release = await repository.get_release_for_run(run_id)
    if release is None:
        raise RunNotPublishable("Run has not been published")
    return _release_envelope(run, release)
