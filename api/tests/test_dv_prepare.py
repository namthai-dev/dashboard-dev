import hashlib
import io
import zipfile
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.dv_service.bootstrap import create_app
from services.dv_service.domains.entities import RunStatus
from services.dv_service.interfaces.http.dependencies import (
    get_dv_run_repository,
    get_dv_storage,
    get_run_queue,
)
from tests.conftest import auth_headers
from tests.dv_fakes import FakeDvRunRepository, FakeDvStorage, FakeRunQueue

COUNTER_FILES = {
    "project.yaml": b"name: counter\n",
    "src/rtl/counter.v": b"module counter; endmodule\n",
    "src/tb/counter_tb.sv": b"module counter_tb; endmodule\n",
    "deliverable.json": b"{}",
}


def build_zip(entries: dict[str, bytes]) -> bytes:
    """Build a ZIP archive from path-to-bytes entries."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def symlink_zip(name: str) -> bytes:
    """Build a ZIP containing one symlink entry."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo(name)
        info.external_attr = 0o120777 << 16
        archive.writestr(info, b"/etc/passwd")
    return buffer.getvalue()


def envelope(
    deliverable_id,
    data: bytes,
    *,
    key: str = "deliverables/release/bundle.zip",
    sha256: str | None = None,
    size_bytes: int | None = None,
) -> dict:
    """Build a minimal HDL deliverable envelope pointing at a bundle."""
    return {
        "deliverable_kind": "HDL_REVISION",
        "deliverable_id": str(deliverable_id),
        "bundle": {
            "object_key": key,
            "sha256": sha256 or hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data) if size_bytes is None else size_bytes,
        },
    }


@pytest.fixture
def repository() -> FakeDvRunRepository:
    return FakeDvRunRepository()


@pytest.fixture
def storage() -> FakeDvStorage:
    return FakeDvStorage()


@pytest.fixture
def queue() -> FakeRunQueue:
    return FakeRunQueue()


@pytest.fixture
def client(
    repository: FakeDvRunRepository,
    storage: FakeDvStorage,
    queue: FakeRunQueue,
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_dv_run_repository] = lambda: repository
    app.dependency_overrides[get_dv_storage] = lambda: storage
    app.dependency_overrides[get_run_queue] = lambda: queue
    return TestClient(app)


def prepare(
    client: TestClient,
    run_id,
    deliverable: dict,
    expected_status: int = 200,
) -> dict:
    response = client.post(
        f"/api/v1/dv/runs/{run_id}/prepare",
        json={"deliverable": deliverable},
        headers=auth_headers(),
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def seed_bundle(repository, storage, data: bytes):
    run = repository.seed_run()
    storage.seed_object("deliverables/release/bundle.zip", data)
    return run


def test_prepare_discovers_counter_testcase(
    client, repository, storage, queue
) -> None:
    data = build_zip(COUNTER_FILES)
    run = seed_bundle(repository, storage, data)

    body = prepare(client, run.id, envelope(run.deliverable_id, data))

    assert [test["name"] for test in body["tests"]] == ["counter_tb"]
    assert body["tests"][0]["top_module"] == "counter_tb"
    assert body["tests"][0]["status"] == "PENDING"
    assert body["compile_inputs"] == [
        "src/rtl/counter.v",
        "src/tb/counter_tb.sv",
    ]
    assert body["run"]["bundle_key"] == "deliverables/release/bundle.zip"
    assert body["run"]["bundle_sha256"] == hashlib.sha256(data).hexdigest()
    assert body["run"]["bundle_size_bytes"] == len(data)
    assert body["run"]["version"] == 2
    assert queue.enqueued == [run.id]


def test_prepare_is_idempotent(client, repository, storage) -> None:
    data = build_zip(COUNTER_FILES)
    run = seed_bundle(repository, storage, data)

    first = prepare(client, run.id, envelope(run.deliverable_id, data))
    second = prepare(client, run.id, envelope(run.deliverable_id, data))

    assert [test["id"] for test in second["tests"]] == [
        test["id"] for test in first["tests"]
    ]
    assert len(repository.tests_by_run[run.id]) == 1


def test_only_testbench_files_are_testcases(client, repository, storage) -> None:
    data = build_zip(
        {
            "src/rtl/counter.v": b"module counter; endmodule\n",
            "src/tb/helper.sv": b"module helper; endmodule\n",
            "src/tb/counter_tb.sv": b"module counter_tb; endmodule\n",
        }
    )
    run = seed_bundle(repository, storage, data)

    body = prepare(client, run.id, envelope(run.deliverable_id, data))

    assert [test["name"] for test in body["tests"]] == ["counter_tb"]


@pytest.mark.parametrize(
    "name",
    ["../escape.v", "/absolute.v", "src/tb/../../escape.v", "src\\windows.v"],
)
def test_unsafe_paths_are_rejected(client, repository, storage, name) -> None:
    data = build_zip({**COUNTER_FILES, name: b"bad"})
    run = seed_bundle(repository, storage, data)

    body = prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data),
        expected_status=409,
    )

    assert "bundle rejected" in body["detail"].lower()
    assert repository.runs[run.id].status is RunStatus.FAILED


def test_symlink_entries_are_rejected(client, repository, storage) -> None:
    data = symlink_zip("src/rtl/link.v")
    run = seed_bundle(repository, storage, data)

    body = prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data),
        expected_status=409,
    )

    assert "symlink" in body["detail"].lower()
    assert repository.runs[run.id].status is RunStatus.FAILED


def test_checksum_mismatch_fails_the_run(client, repository, storage) -> None:
    data = build_zip(COUNTER_FILES)
    run = seed_bundle(repository, storage, data)

    prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data, sha256="0" * 64),
        expected_status=409,
    )

    failed = repository.runs[run.id]
    assert failed.status is RunStatus.FAILED
    assert "SHA-256" in failed.error_message


def test_declared_size_mismatch_fails_the_run(
    client, repository, storage
) -> None:
    data = build_zip(COUNTER_FILES)
    run = seed_bundle(repository, storage, data)

    prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data, size_bytes=len(data) + 1),
        expected_status=409,
    )

    assert repository.runs[run.id].status is RunStatus.FAILED


def test_oversized_bundle_fails_the_run(client, repository, storage) -> None:
    data = build_zip(COUNTER_FILES)
    run = seed_bundle(repository, storage, data)

    prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data, size_bytes=10**12),
        expected_status=409,
    )

    failed = repository.runs[run.id]
    assert failed.status is RunStatus.FAILED
    assert "size cap" in failed.error_message


def test_missing_bundle_fails_the_run(client, repository, storage) -> None:
    data = build_zip(COUNTER_FILES)
    run = repository.seed_run()

    prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data),
        expected_status=409,
    )

    assert repository.runs[run.id].status is RunStatus.FAILED


def test_bundle_without_testcases_fails_the_run(
    client, repository, storage
) -> None:
    data = build_zip({"src/rtl/counter.v": b"module counter; endmodule\n"})
    run = seed_bundle(repository, storage, data)

    prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data),
        expected_status=409,
    )

    failed = repository.runs[run.id]
    assert failed.status is RunStatus.FAILED
    assert "No testcases" in failed.error_message


def test_mismatched_deliverable_is_422(client, repository, storage) -> None:
    data = build_zip(COUNTER_FILES)
    run = seed_bundle(repository, storage, data)

    prepare(
        client,
        run.id,
        envelope(uuid4(), data),
        expected_status=422,
    )

    assert repository.runs[run.id].status is RunStatus.QUEUED


def test_non_queued_run_cannot_be_prepared(client, repository, storage) -> None:
    data = build_zip(COUNTER_FILES)
    run = repository.seed_run(status=RunStatus.RUNNING)
    storage.seed_object("deliverables/release/bundle.zip", data)

    prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data),
        expected_status=409,
    )


def test_queue_failure_is_502_and_run_stays_queued(
    client, repository, storage, queue
) -> None:
    data = build_zip(COUNTER_FILES)
    run = seed_bundle(repository, storage, data)
    queue.fail_enqueue = True

    prepare(
        client,
        run.id,
        envelope(run.deliverable_id, data),
        expected_status=502,
    )

    assert repository.runs[run.id].status is RunStatus.QUEUED
    assert repository.tests_by_run[run.id]
