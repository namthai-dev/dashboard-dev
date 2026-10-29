import hashlib
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from services.pnr_service.bootstrap import create_app
from services.pnr_service.domains.entities import RunStatus
from services.pnr_service.interfaces.http.dependencies import (
    get_pnr_queue,
    get_pnr_run_repository,
)
from tests.conftest import auth_headers
from tests.pnr_fakes import FakePnrRunRepository, FakeRunQueue

BUNDLE_KEY = "deliverables/sta/bundle.zip"


def build_bundle() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("project.yaml", b"top_module: counter\n")
        archive.writestr("synthesis/netlist.json", b"{}")
        archive.writestr("src/constraints.sdc", b"create_clock -period 10\n")
    return buffer.getvalue()


def envelope(deliverable_id, data: bytes) -> dict:
    return {
        "deliverable_kind": "STA_RESULT",
        "deliverable_id": str(deliverable_id),
        "bundle": {
            "object_key": BUNDLE_KEY,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        },
    }


@pytest.fixture
def repository() -> FakePnrRunRepository:
    return FakePnrRunRepository()


@pytest.fixture
def queue() -> FakeRunQueue:
    return FakeRunQueue()


@pytest.fixture
def client(
    repository: FakePnrRunRepository, queue: FakeRunQueue
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_pnr_run_repository] = lambda: repository
    app.dependency_overrides[get_pnr_queue] = lambda: queue
    return TestClient(app)


def prepare(client: TestClient, run_id, deliverable: dict, expected: int = 200):
    response = client.post(
        f"/api/v1/pnr/runs/{run_id}/prepare",
        json={"deliverable": deliverable},
        headers=auth_headers(),
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_prepare_records_bundle_and_queues(client, repository, queue) -> None:
    data = build_bundle()
    run = repository.seed_run()

    body = prepare(client, run.id, envelope(run.deliverable_id, data))

    assert body["bundle_key"] == BUNDLE_KEY
    assert body["bundle_sha256"] == hashlib.sha256(data).hexdigest()
    assert body["bundle_size_bytes"] == len(data)
    assert queue.enqueued == [run.id]


def test_prepare_is_idempotent(client, repository, queue) -> None:
    data = build_bundle()
    run = repository.seed_run()

    prepare(client, run.id, envelope(run.deliverable_id, data))
    prepare(client, run.id, envelope(run.deliverable_id, data))

    assert queue.enqueued == [run.id, run.id]


def test_wrong_deliverable_kind_is_422(client, repository) -> None:
    data = build_bundle()
    run = repository.seed_run()
    payload = envelope(run.deliverable_id, data)
    payload["deliverable_kind"] = "DFT_RESULT"

    prepare(client, run.id, payload, expected=422)

    assert repository.runs[run.id].status is RunStatus.QUEUED


def test_non_queued_run_cannot_be_prepared(client, repository) -> None:
    data = build_bundle()
    run = repository.seed_run(status=RunStatus.RUNNING)

    prepare(client, run.id, envelope(run.deliverable_id, data), expected=409)


def test_queue_failure_is_502(client, repository, queue) -> None:
    data = build_bundle()
    run = repository.seed_run()
    queue.fail_enqueue = True

    prepare(client, run.id, envelope(run.deliverable_id, data), expected=502)

    assert repository.runs[run.id].bundle_key == BUNDLE_KEY


def test_prepare_requires_token(client, repository) -> None:
    run = repository.seed_run()

    response = client.post(
        f"/api/v1/pnr/runs/{run.id}/prepare", json={"deliverable": {}}
    )

    assert response.status_code == 401
