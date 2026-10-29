import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from services.hdl_service.bootstrap import create_app
from services.hdl_service.domains.entities import (
    ArtifactKind,
    FileKind,
    FileLanguage,
    Job,
    JobStatus,
    JobType,
    RevisionDetail,
    RevisionFile,
)
from services.hdl_service.infras.storage import get_hdl_storage
from services.hdl_service.interfaces.http.dependencies import (
    get_hdl_repository,
    get_job_queue,
    get_max_bundle_bytes,
    get_required_job_types,
)
from tests.conftest import auth_headers
from tests.hdl_fakes import FakeHdlRepository, FakeHdlStorage


def seed_revision(
    repository: FakeHdlRepository,
    storage: FakeHdlStorage,
    *,
    with_logs: bool = True,
    with_netlist: bool = True,
) -> tuple[UUID, UUID]:
    """Seed a workspace with one revision file and return their ids."""
    workspace = repository.seed_workspace(
        top_module="counter", simulation_top_module="counter_tb"
    )
    data = b"module counter; endmodule\n"
    sha256 = hashlib.sha256(data).hexdigest()
    storage.seed_object(f"hdl/workspaces/{workspace.id}/blobs/{sha256}", data)
    revision = RevisionDetail(
        id=uuid4(),
        workspace_id=workspace.id,
        sequence=1,
        message=None,
        top_module=workspace.top_module,
        simulation_top_module=workspace.simulation_top_module,
        file_count=1,
        created_by_user_id=workspace.created_by_user_id,
        created_at=datetime.now(UTC),
        files=[
            RevisionFile(
                path="rtl/counter.v",
                kind=FileKind.FILE,
                language=FileLanguage.VERILOG,
                size_bytes=len(data),
                sha256=sha256,
            )
        ],
    )
    repository.revisions[revision.id] = revision

    for job_type in (JobType.COMPILE, JobType.SIMULATE, JobType.SYNTHESIZE):
        job = repository.seed_job(
            workspace_id=workspace.id,
            revision_id=revision.id,
            job_type=job_type,
            status=JobStatus.SUCCEEDED,
            tool_name="yosys" if job_type == JobType.SYNTHESIZE else "icarus",
        )
        repository.jobs[job.id] = replace(
            job,
            tool_version="1.0",
            exit_code=0,
            finished_at=datetime.now(UTC),
        )
        if with_logs:
            _seed_artifact(repository, storage, job, ArtifactKind.LOG, "tool.log")
        if with_netlist and job_type == JobType.SYNTHESIZE:
            _seed_artifact(repository, storage, job, ArtifactKind.NETLIST, "top.v")

    return workspace.id, revision.id


def _seed_artifact(
    repository: FakeHdlRepository,
    storage: FakeHdlStorage,
    job: Job,
    kind: ArtifactKind,
    filename: str,
) -> None:
    data = f"{kind.value} output\n".encode()
    artifact = repository.seed_artifact(job.id, kind.value, filename, "text/plain", data)
    storage.seed_object(artifact.object_key, data)


def publish(client: TestClient, workspace_id: UUID, revision_id: UUID):
    return client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/publish",
        headers=auth_headers(),
    )


def test_publish_requires_evidence(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(
        repository, storage, with_logs=False, with_netlist=False
    )

    response = publish(client, workspace_id, revision_id)

    assert response.status_code == 409
    assert "COMPILE" in response.json()["detail"]
    assert repository.releases == {}
    assert repository.jobs  # jobs exist, but none produced the required artifacts


def test_publish_records_envelope_and_bundle(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)

    response = publish(client, workspace_id, revision_id)

    assert response.status_code == 201
    envelope = response.json()
    release_id = envelope["deliverable_id"]
    assert envelope["contract_version"] == 1
    assert envelope["deliverable_kind"] == "HDL_REVISION"
    assert envelope["produced_by_service"] == "hdl_service"
    assert envelope["source_revision_id"] == str(revision_id)
    assert envelope["bundle"]["object_key"] == (
        f"deliverables/{release_id}/bundle.zip"
    )
    assert envelope["bundle"]["sha256"] == hashlib.sha256(
        storage.objects[envelope["bundle"]["object_key"]]
    ).hexdigest()
    assert envelope["bundle"]["size_bytes"] == len(
        storage.objects[envelope["bundle"]["object_key"]]
    )
    assert envelope["evidence"]["policy"]["required_job_types"] == [
        "COMPILE",
        "SIMULATE",
        "SYNTHESIZE",
    ]
    assert {job["job_type"] for job in envelope["evidence"]["jobs"]} == {
        "COMPILE",
        "SIMULATE",
        "SYNTHESIZE",
    }
    assert envelope["evidence"]["revision"]["manifest_sha256"]

    with zipfile.ZipFile(
        io.BytesIO(storage.objects[envelope["bundle"]["object_key"]])
    ) as archive:
        names = set(archive.namelist())
        sums = archive.read("SHA256SUMS").decode()
        inner = archive.read("deliverable.json").decode()

    assert {"project.yaml", "deliverable.json", "SHA256SUMS"} <= names
    assert "src/rtl/counter.v" in names
    assert any(name.startswith("artifacts/COMPILE/") for name in names)
    assert any(name.startswith("artifacts/SYNTHESIZE/") for name in names)
    assert "SHA256SUMS" not in sums
    assert '"deliverable_id"' in inner


def test_publish_is_idempotent(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)

    first = publish(client, workspace_id, revision_id)
    uploads = len(storage.puts)
    second = publish(client, workspace_id, revision_id)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["deliverable_id"] == first.json()["deliverable_id"]
    assert len(storage.puts) == uploads
    assert len(repository.releases) == 1


def test_missing_netlist_blocks_publication(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage, with_netlist=False)

    response = publish(client, workspace_id, revision_id)

    assert response.status_code == 409
    assert "SYNTHESIZE NETLIST" in response.json()["detail"]


def test_get_release_returns_envelope(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)
    envelope = publish(client, workspace_id, revision_id).json()

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/release",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.json()["deliverable_id"] == envelope["deliverable_id"]


def test_get_release_before_publish_is_404(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/release",
        headers=auth_headers(),
    )

    assert response.status_code == 404


def test_download_release_streams_bundle(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)
    envelope = publish(client, workspace_id, revision_id).json()

    response = client.get(
        f"/api/v1/workspace-releases/{envelope['deliverable_id']}/download",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.content == storage.objects[envelope["bundle"]["object_key"]]


def test_required_job_types_are_configurable(repository, storage, queue) -> None:
    app = create_app()
    app.dependency_overrides[get_hdl_repository] = lambda: repository
    app.dependency_overrides[get_hdl_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_required_job_types] = lambda: ("COMPILE",)
    client = TestClient(app)
    workspace_id, revision_id = seed_revision(
        repository, storage, with_netlist=False
    )

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/publish",
        headers=auth_headers(),
    )

    assert response.status_code == 201
    assert response.json()["evidence"]["policy"]["required_job_types"] == ["COMPILE"]


def test_oversized_bundle_is_413(repository, storage, queue) -> None:
    app = create_app()
    app.dependency_overrides[get_hdl_repository] = lambda: repository
    app.dependency_overrides[get_hdl_storage] = lambda: storage
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_max_bundle_bytes] = lambda: 1
    client = TestClient(app)
    workspace_id, revision_id = seed_revision(repository, storage)

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/publish",
        headers=auth_headers(),
    )

    assert response.status_code == 413
    assert repository.releases == {}


def test_download_release_artifact(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)
    envelope = publish(client, workspace_id, revision_id).json()
    artifact = next(
        item
        for item in envelope["evidence"]["artifacts"]
        if item["kind"] == "LOG"
    )

    response = client.get(
        f"/api/v1/workspace-releases/{envelope['deliverable_id']}"
        f"/artifacts/{artifact['artifact_id']}/download",
        headers=auth_headers(),
    )

    assert response.status_code == 200
    assert response.content == b"LOG output\n"


def test_release_artifact_outside_evidence_is_404(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)
    envelope = publish(client, workspace_id, revision_id).json()

    response = client.get(
        f"/api/v1/workspace-releases/{envelope['deliverable_id']}"
        f"/artifacts/{uuid4()}/download",
        headers=auth_headers(),
    )

    assert response.status_code == 404


def test_publish_requires_token(client, repository, storage) -> None:
    workspace_id, revision_id = seed_revision(repository, storage)

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/publish"
    )

    assert response.status_code == 401
