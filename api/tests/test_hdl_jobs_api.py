from uuid import UUID, uuid4

from services.hdl_service.apps.ports import WaveformLimits
from services.hdl_service.interfaces.http.dependencies import get_waveform_limits
from tests.conftest import auth_headers, create_workspace

_SOURCE = "module top; endmodule"
_VCD = (
    b"$timescale 1ns $end\n"
    b"$scope module tb $end\n"
    b"$var wire 1 ! clk $end\n"
    b"$upscope $end\n"
    b"$enddefinitions $end\n"
    b"#0\n"
    b"0!\n"
    b"#5\n"
    b"1!\n"
)


def _add_file(client, workspace_id: str, path: str, content: str = _SOURCE) -> None:
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": path, "kind": "FILE", "content": content},
        headers=auth_headers(),
    )
    assert response.status_code == 201


def create_workspace_with_revision(
    client,
    *,
    name: str = "cpu",
    top_module: str | None = "top",
    simulation_top_module: str | None = None,
    sources: tuple[str, ...] = ("rtl/top.sv",),
) -> tuple[str, str]:
    """Create a workspace, snapshot it, and return (workspace_id, revision_id)."""
    workspace_id = create_workspace(client, name=name)
    headers = auth_headers()
    settings = {
        key: value
        for key, value in (
            ("top_module", top_module),
            ("simulation_top_module", simulation_top_module),
        )
        if value is not None
    }
    if settings:
        response = client.patch(
            f"/api/v1/workspaces/{workspace_id}", json=settings, headers=headers
        )
        assert response.status_code == 200
    for path in sources:
        _add_file(client, workspace_id, path)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    )
    assert response.status_code == 201
    return workspace_id, response.json()["id"]


def create_revision(client, workspace_id: str) -> str:
    """Snapshot the workspace again and return the new revision id."""
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions",
        json={},
        headers=auth_headers(),
    )
    assert response.status_code == 201
    return response.json()["id"]


def seed_artifact(
    repository,
    storage,
    *,
    kind: str = "LOG",
    data: bytes = b"log",
    filename: str = "artifact.bin",
    content_type: str = "application/octet-stream",
    job_id: UUID | None = None,
) -> UUID:
    """Seed a job (when needed) plus an artifact row and its stored blob."""
    job = repository.seed_job() if job_id is None else repository.jobs[job_id]
    artifact = repository.seed_artifact(
        job.id, kind, filename, content_type, data
    )
    storage.objects[artifact.object_key] = data
    return artifact.id


def _create_job(client, workspace_id: str, revision_id: str, job_type: str) -> dict:
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": job_type, "revision_id": revision_id},
        headers=auth_headers(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_compile_job_enqueues(client, repository, queue):
    workspace_id, revision_id = create_workspace_with_revision(
        client, simulation_top_module="top_tb"
    )

    body = _create_job(client, workspace_id, revision_id, "COMPILE")

    assert body["status"] == "QUEUED"
    assert body["job_type"] == "COMPILE"
    assert body["tool_name"] == "icarus"
    assert body["top_module"] == "top_tb"
    assert body["revision_sequence"] == 1
    assert "created_by_user_id" not in body
    assert queue.enqueued == [body["id"]]


def test_create_synthesize_job_uses_yosys_and_design_top(client, queue):
    workspace_id, revision_id = create_workspace_with_revision(
        client, top_module="cpu_top", simulation_top_module="cpu_tb"
    )

    body = _create_job(client, workspace_id, revision_id, "SYNTHESIZE")

    assert body["tool_name"] == "yosys"
    assert body["top_module"] == "cpu_top"
    assert queue.enqueued == [body["id"]]


def test_synthesis_requires_top_module(client):
    workspace_id, revision_id = create_workspace_with_revision(
        client, top_module=None
    )

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "SYNTHESIZE", "revision_id": revision_id},
        headers=auth_headers(),
    )

    assert response.status_code == 422


def test_revision_without_hdl_sources_is_rejected(client):
    workspace_id, revision_id = create_workspace_with_revision(
        client, sources=("docs/readme.md",)
    )

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "COMPILE", "revision_id": revision_id},
        headers=auth_headers(),
    )

    assert response.status_code == 422


def test_rejects_revision_from_other_workspace(client):
    first, _ = create_workspace_with_revision(client, name="first")
    _, second_revision = create_workspace_with_revision(client, name="second")

    response = client.post(
        f"/api/v1/workspaces/{first}/jobs",
        json={"job_type": "COMPILE", "revision_id": second_revision},
        headers=auth_headers(),
    )

    assert response.status_code == 404


def test_rejects_unknown_revision(client):
    workspace_id, _ = create_workspace_with_revision(client)

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "COMPILE", "revision_id": str(uuid4())},
        headers=auth_headers(),
    )

    assert response.status_code == 404


def test_enqueue_failure_marks_job_failed(client, repository, queue):
    queue.fail_enqueue = True
    workspace_id, revision_id = create_workspace_with_revision(client)

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        json={"job_type": "COMPILE", "revision_id": revision_id},
        headers=auth_headers(),
    )

    assert response.status_code == 502
    [job] = repository.jobs.values()
    assert job.status == "FAILED"
    assert job.error_message


def test_list_jobs_filters_and_newest_first(client, repository):
    workspace_id, first_revision = create_workspace_with_revision(client)
    first = _create_job(client, workspace_id, first_revision, "COMPILE")
    second_revision = create_revision(client, workspace_id)
    second = _create_job(client, workspace_id, second_revision, "SIMULATE")
    third = _create_job(client, workspace_id, second_revision, "SYNTHESIZE")
    repository.seed_job_status(second["id"], "SUCCEEDED")
    headers = auth_headers()

    listed = client.get(
        f"/api/v1/workspaces/{workspace_id}/jobs", headers=headers
    )
    assert listed.status_code == 200
    assert [job["id"] for job in listed.json()] == [
        third["id"],
        second["id"],
        first["id"],
    ]

    by_type = client.get(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        params={"job_type": "SYNTHESIZE"},
        headers=headers,
    )
    assert [job["id"] for job in by_type.json()] == [third["id"]]

    by_status = client.get(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        params={"status": "SUCCEEDED"},
        headers=headers,
    )
    assert [job["id"] for job in by_status.json()] == [second["id"]]

    by_revision = client.get(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        params={"revision_id": second_revision},
        headers=headers,
    )
    assert [job["id"] for job in by_revision.json()] == [third["id"], second["id"]]


def test_list_jobs_rejects_foreign_revision_filter(client):
    workspace_id, _ = create_workspace_with_revision(client)
    _, other_revision = create_workspace_with_revision(client, name="other")

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/jobs",
        params={"revision_id": other_revision},
        headers=auth_headers(),
    )

    assert response.status_code == 404


def test_list_jobs_for_unknown_workspace_is_404(client):
    response = client.get(
        f"/api/v1/workspaces/{uuid4()}/jobs", headers=auth_headers()
    )

    assert response.status_code == 404


def test_get_job_returns_artifacts_without_internal_fields(client, repository, storage):
    workspace_id, revision_id = create_workspace_with_revision(client)
    job = _create_job(client, workspace_id, revision_id, "COMPILE")
    seed_artifact(repository, storage, job_id=UUID(job["id"]), kind="LOG", data=b"run")

    response = client.get(f"/api/v1/jobs/{job['id']}", headers=auth_headers())

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == job["id"]
    assert "created_by_user_id" not in body
    [artifact] = body["artifacts"]
    assert artifact["kind"] == "LOG"
    assert artifact["size_bytes"] == 3
    assert "object_key" not in artifact


def test_get_missing_job_is_404(client):
    response = client.get(f"/api/v1/jobs/{uuid4()}", headers=auth_headers())
    assert response.status_code == 404


def test_cancel_queued_job(client, repository):
    workspace_id, revision_id = create_workspace_with_revision(client)
    job = _create_job(client, workspace_id, revision_id, "COMPILE")

    cancelled = client.post(
        f"/api/v1/jobs/{job['id']}/cancel", headers=auth_headers()
    )

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert repository.jobs[UUID(job["id"])].status == "CANCELLED"


def test_cancel_running_job_aborts_queue(client, repository, queue):
    workspace_id, revision_id = create_workspace_with_revision(client)
    job = _create_job(client, workspace_id, revision_id, "COMPILE")
    repository.seed_job_status(job["id"], "RUNNING")

    cancelled = client.post(
        f"/api/v1/jobs/{job['id']}/cancel", headers=auth_headers()
    )

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "RUNNING"
    assert queue.aborted == [job["id"]]


def test_cancel_running_job_conflicts_when_abort_fails(client, repository, queue):
    workspace_id, revision_id = create_workspace_with_revision(client)
    job = _create_job(client, workspace_id, revision_id, "COMPILE")
    repository.seed_job_status(job["id"], "RUNNING")
    queue.abort_result = False

    response = client.post(
        f"/api/v1/jobs/{job['id']}/cancel", headers=auth_headers()
    )

    assert response.status_code == 409


def test_cancel_terminal_job_conflicts(client, repository):
    workspace_id, revision_id = create_workspace_with_revision(client)
    job = _create_job(client, workspace_id, revision_id, "COMPILE")
    repository.seed_job_status(job["id"], "SUCCEEDED")

    response = client.post(
        f"/api/v1/jobs/{job['id']}/cancel", headers=auth_headers()
    )

    assert response.status_code == 409


def test_cancel_missing_job_is_404(client):
    response = client.post(
        f"/api/v1/jobs/{uuid4()}/cancel", headers=auth_headers()
    )
    assert response.status_code == 404


def test_download_artifact_streams_stored_content(client, repository, storage):
    artifact_id = seed_artifact(
        repository,
        storage,
        kind="LOG",
        data=b"compile output",
        filename="run.log",
        content_type="text/plain",
    )

    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/download", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.content == b"compile output"
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["content-disposition"] == (
        "attachment; filename=\"run.log\"; filename*=UTF-8''run.log"
    )


def _disposition_parameters(header: str) -> list[str]:
    """Split a Content-Disposition header into parameters, honouring quotes."""
    parts: list[str] = []
    current: list[str] = []
    in_quotes = False
    for char in header:
        if char == '"':
            in_quotes = not in_quotes
            current.append(char)
        elif char == ";" and not in_quotes:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    parts.append("".join(current).strip())
    return parts


def test_download_artifact_with_non_ascii_filename_is_rfc5987_encoded(
    client, repository, storage
):
    artifact_id = seed_artifact(
        repository, storage, kind="LOG", data=b"output", filename="设计.log"
    )

    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/download", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.content == b"output"
    disposition = response.headers["content-disposition"]
    assert "filename*=UTF-8''" in disposition
    assert "%E8%AE%BE%E8%AE%A1.log" in disposition
    disposition.encode("latin-1")


def test_download_artifact_sanitizes_header_injection(
    client, repository, storage
):
    artifact_id = seed_artifact(
        repository,
        storage,
        kind="LOG",
        data=b"payload",
        filename='report";filename="evil.html\n',
    )

    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/download", headers=auth_headers()
    )

    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    parameters = _disposition_parameters(disposition)
    names = [item.split("=", 1)[0] for item in parameters]
    assert names == ["attachment", "filename", "filename*"]
    fallback = parameters[1].removeprefix("filename=")
    assert fallback.startswith('"') and fallback.endswith('"')
    assert '"' not in fallback[1:-1]
    assert "\r" not in disposition
    assert "\n" not in disposition
    disposition.encode("latin-1")


def test_download_missing_artifact_is_404(client):
    response = client.get(
        f"/api/v1/job-artifacts/{uuid4()}/download", headers=auth_headers()
    )
    assert response.status_code == 404


def test_waveform_endpoint_rejects_non_vcd(client, repository, storage):
    artifact_id = seed_artifact(repository, storage, kind="LOG", data=b"log")

    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/waveform", headers=auth_headers()
    )

    assert response.status_code == 415


def test_waveform_endpoint_parses_vcd(client, repository, storage):
    artifact_id = seed_artifact(
        repository, storage, kind="VCD", data=_VCD, filename="wave.vcd"
    )

    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/waveform", headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json() == {
        "timescale": "1ns",
        "end_time": 5,
        "truncated": False,
        "signals": [
            {
                "id": "!",
                "name": "clk",
                "scope": "tb",
                "width": 1,
                "changes": [[0, "0"], [5, "1"]],
            }
        ],
    }


def test_waveform_endpoint_rejects_oversized_blob(client, repository, storage):
    artifact_id = seed_artifact(repository, storage, kind="VCD", data=_VCD)
    client.app.dependency_overrides[get_waveform_limits] = lambda: WaveformLimits(
        max_bytes=len(_VCD) - 1, max_signals=256, max_changes=1000
    )

    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/waveform", headers=auth_headers()
    )

    assert response.status_code == 413


def test_waveform_endpoint_rejects_invalid_vcd(client, repository, storage):
    artifact_id = seed_artifact(
        repository, storage, kind="VCD", data=b"not a waveform"
    )

    response = client.get(
        f"/api/v1/job-artifacts/{artifact_id}/waveform", headers=auth_headers()
    )

    assert response.status_code == 422


def test_waveform_missing_artifact_is_404(client):
    response = client.get(
        f"/api/v1/job-artifacts/{uuid4()}/waveform", headers=auth_headers()
    )
    assert response.status_code == 404
