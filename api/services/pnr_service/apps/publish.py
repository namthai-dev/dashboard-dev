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

import yaml
from starlette.concurrency import run_in_threadpool

from services.pnr_service.apps.bundle import (
    BundleRef,
    extract_bundle,
    read_object,
    verify_bundle,
)
from services.pnr_service.apps.errors import (
    BundleIntegrityError,
    PnrRunNotFound,
    RunNotPublishable,
)
from services.pnr_service.apps.ports import PnrRunRepository, PnrStorage
from services.pnr_service.domains.entities import (
    PnrRelease,
    PnrRun,
    PnrRunArtifact,
    RunStatus,
)

CONTRACT_VERSION = 1
DELIVERABLE_KIND = "PNR_RESULT"
PRODUCED_BY_STAGE = "PNR"
PRODUCED_BY_SERVICE = "pnr_service"
BUNDLE_CONTENT_TYPE = "application/zip"
_BUNDLE_KEY = "deliverables/{release_id}/bundle.zip"


def _isoformat(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _envelope(
    run: PnrRun,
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


def _release_envelope(run: PnrRun, release: PnrRelease) -> dict:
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


def _artifact_path(artifact: PnrRunArtifact) -> str:
    filename = artifact.filename.replace("/", "_")
    return f"artifacts/PNR/{artifact.id}/{filename}"


def _verify_inputs(run: PnrRun, workdir: Path, paths: list[str]) -> None:
    """Prove the bundle still contains the inputs the run recorded consuming."""
    recorded = run.inputs
    if not isinstance(recorded, dict):
        raise BundleIntegrityError("Run has no recorded inputs")
    for kind in ("netlist", "constraints"):
        entry = recorded.get(kind)
        if not isinstance(entry, dict):
            raise BundleIntegrityError(f"Run has no recorded {kind}")
        path = entry.get("path")
        sha256 = entry.get("sha256")
        if not isinstance(path, str) or not isinstance(sha256, str):
            raise BundleIntegrityError(f"Run's recorded {kind} is invalid")
        if path not in paths:
            raise BundleIntegrityError(
                f"Upstream bundle has no {kind} at {path}"
            )
        digest = hashlib.sha256((workdir / path).read_bytes()).hexdigest()
        if digest != sha256:
            raise BundleIntegrityError(
                f"Upstream {kind} does not match its recorded SHA-256"
            )

    top = recorded.get("top_module")
    if not isinstance(top, str) or not top:
        raise BundleIntegrityError("Run has no recorded top module")
    if "project.yaml" not in paths:
        raise BundleIntegrityError("Upstream bundle has no project.yaml")
    try:
        manifest = yaml.safe_load(
            (workdir / "project.yaml").read_text(
                encoding="utf-8", errors="replace"
            )
        )
    except yaml.YAMLError as error:
        raise BundleIntegrityError("Upstream project.yaml is invalid") from error
    if not isinstance(manifest, dict) or manifest.get("top_module") != top:
        raise BundleIntegrityError(
            "Recorded top module does not match the upstream manifest"
        )


def _kept_upstream(paths: list[str]) -> list[str]:
    return [
        path
        for path in sorted(paths)
        if path == "project.yaml"
        or path.startswith("src/")
        or path == "synthesis/netlist.json"
    ]


def build_release_bundle(
    sources: list[tuple[str, bytes]],
    artifacts: list[tuple[str, bytes]],
    metrics: dict,
    envelope: dict,
    max_bytes: int,
) -> tuple[BytesIO, str, int]:
    """Build the STA deliverable ZIP and return it with its SHA-256 and size.

    The embedded envelope omits ``bundle.sha256`` and ``bundle.size_bytes``
    because the archive cannot contain its own digest.
    """
    files: list[tuple[str, bytes]] = list(sources)
    files.extend(artifacts)
    files.append(
        (
            "pnr/metrics.json",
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


async def _upstream_files(
    storage: PnrStorage,
    run: PnrRun,
    workdir: Path,
    max_uncompressed_bytes: int,
) -> list[tuple[str, bytes]]:
    ref = BundleRef(run.bundle_key, run.bundle_sha256, run.bundle_size_bytes)
    data = await run_in_threadpool(read_object, storage, ref.object_key)
    verify_bundle(data, ref)
    paths = await run_in_threadpool(
        extract_bundle, data, workdir, max_uncompressed_bytes
    )
    _verify_inputs(run, workdir, paths)
    kept = _kept_upstream(paths)
    if not kept:
        raise BundleIntegrityError("Upstream bundle contains no sources")
    return [(path, (workdir / path).read_bytes()) for path in kept]


async def publish_run(
    repository: PnrRunRepository,
    storage: PnrStorage,
    run_id: UUID,
    published_by_user_id: UUID,
    max_bundle_bytes: int,
    max_uncompressed_bytes: int,
) -> tuple[dict, bool]:
    """Publish a succeeded run's timing as an immutable PNR_RESULT deliverable."""
    run = await repository.get(run_id)
    if run is None:
        raise PnrRunNotFound

    existing = await repository.get_release_for_run(run_id)
    if existing is not None:
        return _release_envelope(run, existing), False

    if run.status is not RunStatus.SUCCEEDED:
        raise RunNotPublishable("Run must have succeeded before publishing")
    if run.metrics is None:
        raise RunNotPublishable("Run has no timing metrics")
    if (
        run.bundle_key is None
        or run.bundle_sha256 is None
        or run.bundle_size_bytes is None
    ):
        raise BundleIntegrityError("Run has no upstream deliverable")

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

    workdir = Path(tempfile.mkdtemp(prefix=f"sta-publish-{run_id}-"))
    try:
        sources = await _upstream_files(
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
            "bundle_sha256": run.bundle_sha256,
        },
        "inputs": run.inputs,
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


async def get_release(repository: PnrRunRepository, run_id: UUID) -> dict:
    """Return a run's published PNR_RESULT envelope or raise 409."""
    run = await repository.get(run_id)
    if run is None:
        raise PnrRunNotFound
    release = await repository.get_release_for_run(run_id)
    if release is None:
        raise RunNotPublishable("Run has not been published")
    return _release_envelope(run, release)
