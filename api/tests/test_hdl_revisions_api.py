import io
import zipfile
from uuid import uuid4

import pytest

from services.hdl_service.apps.errors import StorageFailure
from services.hdl_service.domains.entities import FileKind, FileLanguage, RevisionFile
from services.hdl_service.domains.paths import InvalidPath
from tests.conftest import auth_headers, create_workspace


def _add_file(client, workspace_id, path, content="module top; endmodule"):
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": path, "kind": "FILE", "content": content},
        headers=auth_headers(),
    )
    assert response.status_code == 201
    return response.json()


def test_snapshot_captures_manifest_and_project_yaml(client, repository):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"top_module": "top"},
        headers=headers,
    )
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions",
        json={"message": "first"},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["sequence"] == 1
    assert body["top_module"] == "top"
    assert body["message"] == "first"
    assert [item["path"] for item in body["files"]] == ["rtl", "rtl/top.sv"]
    assert body["files"][0]["kind"] == "DIR"
    assert body["files"][0]["sha256"] is None
    assert body["files"][1]["sha256"] is not None


def test_sequences_increment(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    first = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    )
    second = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    )
    assert (first.json()["sequence"], second.json()["sequence"]) == (1, 2)


def test_empty_workspace_conflicts(client):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions",
        json={},
        headers=auth_headers(),
    )
    assert response.status_code == 409


def test_directory_only_workspace_conflicts(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/empty", "kind": "DIR"},
        headers=headers,
    )
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    )
    assert response.status_code == 409


def test_list_and_get_revisions(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    _add_file(client, workspace_id, "rtl/top.sv")
    first = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()
    second = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()

    listed = client.get(
        f"/api/v1/workspaces/{workspace_id}/revisions", headers=headers
    )
    assert listed.status_code == 200
    assert [item["sequence"] for item in listed.json()] == [2, 1]
    assert [item["id"] for item in listed.json()] == [second["id"], first["id"]]

    detail = client.get(
        f"/api/v1/workspaces/{workspace_id}/revisions/{first['id']}",
        headers=headers,
    )
    assert detail.status_code == 200
    assert [item["path"] for item in detail.json()["files"]] == [
        "rtl",
        "rtl/top.sv",
    ]


def test_revision_routes_return_404_for_unknown_ids(client):
    headers = auth_headers()
    workspace_id = create_workspace(client)
    _add_file(client, workspace_id, "rtl/top.sv")
    revision_id = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()["id"]

    missing_revision = client.get(
        f"/api/v1/workspaces/{workspace_id}/revisions/{uuid4()}", headers=headers
    )
    assert missing_revision.status_code == 404

    missing_workspace = client.get(
        f"/api/v1/workspaces/{uuid4()}/revisions", headers=headers
    )
    assert missing_workspace.status_code == 404

    missing_workspace_revision = client.get(
        f"/api/v1/workspaces/{uuid4()}/revisions/{revision_id}", headers=headers
    )
    assert missing_workspace_revision.status_code == 404

    missing_create = client.post(
        f"/api/v1/workspaces/{uuid4()}/revisions", json={}, headers=headers
    )
    assert missing_create.status_code == 404


def test_revision_manifest_is_immutable_after_edits(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    created = _add_file(client, workspace_id, "rtl/top.sv", "module top; endmodule")
    first = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()

    updated = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{created['id']}",
        json={"content": "module top; wire x; endmodule", "expected_version": 1},
        headers=headers,
    )
    assert updated.status_code == 200
    second = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()

    first_file = next(item for item in first["files"] if item["kind"] == "FILE")
    second_file = next(item for item in second["files"] if item["kind"] == "FILE")
    assert first_file["sha256"] != second_file["sha256"]
    assert first_file["size_bytes"] != second_file["size_bytes"]


def test_message_is_limited_to_4000_characters(client):
    workspace_id = create_workspace(client)
    _add_file(client, workspace_id, "rtl/top.sv")
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions",
        json={"message": "x" * 4001},
        headers=auth_headers(),
    )
    assert response.status_code == 422


def test_revision_upload_failure_does_not_fail_snapshot(client, storage):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    _add_file(client, workspace_id, "rtl/top.sv")
    storage.put_error = StorageFailure()

    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    )

    assert response.status_code == 201
    revision_id = response.json()["id"]
    key = f"hdl/workspaces/{workspace_id}/revisions/{revision_id}/project.yaml"
    assert key not in storage.objects


def test_revision_uploads_derived_project_yaml(client, storage):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"top_module": "cpu_top", "simulation_top_module": "cpu_tb"},
        headers=headers,
    )
    _add_file(client, workspace_id, "rtl/top.sv")
    revision_id = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()["id"]

    key = f"hdl/workspaces/{workspace_id}/revisions/{revision_id}/project.yaml"
    document = storage.objects[key]
    assert b"name: cpu" in document
    assert b"top_module: cpu_top" in document
    assert b"simulation_top_module: cpu_tb" in document
    assert b"path: rtl/top.sv" in document


def test_zip_contains_files_directories_and_project_yaml(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/empty", "kind": "DIR"},
        headers=headers,
    )
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    revision_id = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()["id"]

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/revisions/{revision_id}/download",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert "attachment" in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {
            "rtl/",
            "rtl/empty/",
            "rtl/top.sv",
            "project.yaml",
        }
        assert b"module top" in archive.read("rtl/top.sv")
        assert b"path: rtl/top.sv" in archive.read("project.yaml")


def test_working_copy_download_contains_current_files_and_project_yaml(
    client, repository
):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"top_module": "cpu_top"},
        headers=headers,
    )
    _add_file(client, workspace_id, "rtl/top.sv", "module top; endmodule")

    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/download", headers=headers
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {
            "rtl/",
            "rtl/top.sv",
            "project.yaml",
        }
        assert b"module top" in archive.read("rtl/top.sv")
        document = archive.read("project.yaml")
        assert b"top_module: cpu_top" in document
    assert repository.revisions == {}


def test_working_copy_download_of_empty_workspace_has_project_yaml(client):
    workspace_id = create_workspace(client)
    response = client.get(
        f"/api/v1/workspaces/{workspace_id}/download", headers=auth_headers()
    )
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.namelist() == ["project.yaml"]


def test_download_missing_parents_return_404(client):
    headers = auth_headers()
    workspace_id = create_workspace(client)
    _add_file(client, workspace_id, "rtl/top.sv")
    revision_id = client.post(
        f"/api/v1/workspaces/{workspace_id}/revisions", json={}, headers=headers
    ).json()["id"]

    assert (
        client.get(
            f"/api/v1/workspaces/{workspace_id}/revisions/{uuid4()}/download",
            headers=headers,
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/workspaces/{uuid4()}/download", headers=headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/workspaces/{uuid4()}/revisions/{revision_id}/download",
            headers=headers,
        ).status_code
        == 404
    )


def test_project_yaml_lists_files_only():
    from services.hdl_service.apps.exports import project_yaml

    files = [
        RevisionFile(
            path="rtl",
            kind=FileKind.DIR,
            language=None,
            size_bytes=0,
            sha256=None,
        ),
        RevisionFile(
            path="rtl/top.sv",
            kind=FileKind.FILE,
            language=FileLanguage.SYSTEMVERILOG,
            size_bytes=21,
            sha256="a" * 64,
        ),
    ]
    text = project_yaml("cpu", "top", None, files)
    assert "name: cpu" in text
    assert "path: rtl/top.sv" in text
    assert "path: rtl\n" not in text
    assert "sha256: " + "a" * 64 in text


def test_build_zip_rejects_unsafe_stored_path(storage):
    from services.hdl_service.apps.exports import build_zip

    files = [
        RevisionFile(
            path="../escape.sv",
            kind=FileKind.FILE,
            language=FileLanguage.SYSTEMVERILOG,
            size_bytes=1,
            sha256="a" * 64,
        )
    ]
    with pytest.raises(InvalidPath):
        build_zip(storage, uuid4(), files, "name: cpu\n")
