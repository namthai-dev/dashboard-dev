import hashlib
import io
import re
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.dv_service.apps.ports import DvRunRepository, DvStorage, RunQueue
from services.dv_service.domains.entities import (
    DvRun,
    DvTest,
    DvTestStatus,
)
from services.dv_service.domains.errors import (
    BundleIntegrityError,
    DeliverableRejected,
    DiscoveryFailed,
    DvRunNotFound,
    DvRunNotPreparable,
    UnsafeArchive,
)
from services.dv_service.domains.paths import UnsafeArchivePath, safe_member_path

_HEX_SHA256 = re.compile(r"[0-9a-f]{64}")
_SOURCE_DIRS = ("rtl/", "tb/")
_TEST_SUFFIX = "_tb.sv"


@dataclass(frozen=True)
class BundleRef:
    """The storage location and integrity data for a deliverable bundle."""

    object_key: str
    sha256: str
    size_bytes: int


def _bundle_ref(deliverable: dict, run: DvRun) -> BundleRef:
    """Validate an HDL deliverable envelope and return its bundle reference."""
    if deliverable.get("deliverable_kind") != "HDL_REVISION":
        raise DeliverableRejected("Deliverable must be an HDL_REVISION")
    if deliverable.get("deliverable_id") != str(run.deliverable_id):
        raise DeliverableRejected("Deliverable does not match this run")

    bundle = deliverable.get("bundle")
    if not isinstance(bundle, dict):
        raise DeliverableRejected("Deliverable bundle is required")
    object_key = bundle.get("object_key")
    sha256 = bundle.get("sha256")
    size_bytes = bundle.get("size_bytes")
    if not isinstance(object_key, str) or not object_key:
        raise DeliverableRejected("Bundle object key is required")
    if not isinstance(sha256, str) or not _HEX_SHA256.fullmatch(sha256):
        raise DeliverableRejected("Bundle SHA-256 must be 64 hexadecimal characters")
    if not isinstance(size_bytes, int) or size_bytes <= 0:
        raise DeliverableRejected("Bundle size must be positive")
    return BundleRef(object_key, sha256, size_bytes)


def read_object(storage: DvStorage, key: str) -> bytes:
    stream: BinaryIO = storage.open(key)
    try:
        return stream.read()
    finally:
        stream.close()


def extract_bundle(data: bytes, workdir: Path, max_uncompressed_bytes: int) -> list[str]:
    """Extract a bundle into workdir and return its written file paths."""
    paths = []
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member in archive.infolist():
            is_dir = member.filename.endswith("/")
            name = member.filename.rstrip("/") if is_dir else member.filename
            try:
                safe_member_path(name)
            except UnsafeArchivePath as error:
                raise UnsafeArchive(f"Unsafe archive path: {name}") from error
            if stat.S_ISLNK(member.external_attr >> 16):
                raise UnsafeArchive(f"Symlinks are not allowed: {name}")

            target = workdir / name
            if is_dir:
                target.mkdir(parents=True, exist_ok=True)
                continue

            total += member.file_size
            if total > max_uncompressed_bytes:
                raise BundleIntegrityError("Bundle expands beyond the size cap")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, target.open("wb") as sink:
                shutil.copyfileobj(source, sink)
            paths.append(name)
    return paths


def discover_tests(paths: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """Return (name, top module) pairs and the compile inputs they need.

    The v1 convention treats every ``tb/**/*_tb.sv`` as a testcase named after
    its file stem, and every Verilog source under ``rtl/`` or ``tb/`` as a
    compile input. An HDL release bundle stores files under ``src/``, so the
    convention is applied to the path relative to that root while the returned
    compile inputs keep the bundle path the runner resolves from its workdir.
    """
    tests: set[tuple[str, str]] = set()
    compile_inputs: list[str] = []
    for path in sorted(paths):
        relative = path.removeprefix("src/")
        if not relative.startswith(_SOURCE_DIRS) or not relative.endswith(
            (".v", ".sv")
        ):
            continue
        compile_inputs.append(path)
        if relative.startswith("tb/") and relative.endswith(_TEST_SUFFIX):
            stem = Path(relative).name[: -len(".sv")]
            tests.add((stem, stem))
    return sorted(tests), compile_inputs


async def _fail(repository: DvRunRepository, run_id: UUID, message: str) -> None:
    await repository.fail_run(run_id, message)


async def prepare_run(
    repository: DvRunRepository,
    storage: DvStorage,
    queue: RunQueue,
    run_id: UUID,
    deliverable: dict,
    max_bundle_bytes: int,
    max_uncompressed_bytes: int,
) -> tuple[DvRun, list[DvTest], list[str]]:
    """Fetch a run's deliverable bundle, record its testcases, and queue it.

    Returns the run, its tests, and the discovered compile inputs. A repeated
    call re-queues a still-queued run and returns the already discovered tests.
    """
    run = await repository.get(run_id)
    if run is None:
        raise DvRunNotFound

    existing = await repository.tests(run_id)
    if existing:
        if run.can_prepare:
            await queue.enqueue(run_id)
        return run, existing, []

    if not run.can_prepare:
        raise DvRunNotPreparable

    bundle = _bundle_ref(deliverable, run)
    if bundle.size_bytes > max_bundle_bytes:
        message = "Deliverable bundle exceeds the size cap"
        await _fail(repository, run_id, message)
        raise BundleIntegrityError(message)

    try:
        data = await run_in_threadpool(read_object, storage, bundle.object_key)
    except BundleIntegrityError as error:
        await _fail(repository, run_id, str(error))
        raise

    if len(data) != bundle.size_bytes or hashlib.sha256(data).hexdigest() != (
        bundle.sha256
    ):
        message = "Deliverable bundle failed its SHA-256 check"
        await _fail(repository, run_id, message)
        raise BundleIntegrityError(message)

    workdir = Path(tempfile.mkdtemp(prefix=f"dv-run-{run_id}-"))
    try:
        try:
            paths = await run_in_threadpool(
                extract_bundle, data, workdir, max_uncompressed_bytes
            )
        except (BundleIntegrityError, UnsafeArchive, zipfile.BadZipFile) as error:
            message = f"Deliverable bundle rejected: {error}"
            await _fail(repository, run_id, message)
            raise BundleIntegrityError(message) from error

        discovered, compile_inputs = discover_tests(paths)
        if not discovered:
            message = "No testcases found under tb/"
            await _fail(repository, run_id, message)
            raise DiscoveryFailed(message)
    finally:
        await run_in_threadpool(shutil.rmtree, workdir, True)

    now = datetime.now(UTC)
    tests = [
        DvTest(
            id=uuid4(),
            run_id=run_id,
            name=name,
            top_module=top_module,
            status=DvTestStatus.PENDING,
            exit_code=None,
            log_artifact_id=None,
            vcd_artifact_id=None,
            created_at=now,
            updated_at=now,
        )
        for name, top_module in discovered
    ]
    updated = await repository.record_prepared(
        run_id,
        bundle.object_key,
        bundle.sha256,
        bundle.size_bytes,
        tests,
    )
    if updated is None:
        raise DvRunNotPreparable
    await queue.enqueue(run_id)
    return updated, tests, compile_inputs
