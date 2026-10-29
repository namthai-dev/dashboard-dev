from services.hdl_service.apps.errors import StorageFailure, TooManyFiles
from tests.conftest import auth_headers, create_workspace


def test_create_file_creates_parent_directories(client, repository):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/alu/alu.sv", "kind": "FILE", "content": "module alu; endmodule"},
        headers=auth_headers(),
    )
    assert response.status_code == 201
    paths = {
        item["path"]
        for item in client.get(
            f"/api/v1/workspaces/{workspace_id}/files", headers=auth_headers()
        ).json()
    }
    assert {"rtl", "rtl/alu", "rtl/alu/alu.sv"} <= paths
    assert response.json()["language"] == "SYSTEMVERILOG"
    assert response.json()["version"] == 1


def test_update_file_requires_matching_version(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    file = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    ).json()

    saved = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}",
        json={"content": "module top; wire a; endmodule", "expected_version": 1},
        headers=headers,
    )
    assert saved.status_code == 200
    assert saved.json()["version"] == 2

    stale = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}",
        json={"content": "module top; wire b; endmodule", "expected_version": 1},
        headers=headers,
    )
    assert stale.status_code == 409


def test_rejects_oversized_file(client):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/big.sv", "kind": "FILE", "content": "x" * (1024 * 1024 + 1)},
        headers=auth_headers(),
    )
    assert response.status_code == 413


def test_delete_non_empty_directory_conflicts(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    directory = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl", "kind": "DIR"},
        headers=headers,
    ).json()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    assert (
        client.delete(
            f"/api/v1/workspaces/{workspace_id}/files/{directory['id']}", headers=headers
        ).status_code
        == 409
    )


def test_directory_cannot_be_given_content(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    directory = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl", "kind": "DIR"},
        headers=headers,
    ).json()
    response = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{directory['id']}",
        json={"content": "module top; endmodule", "expected_version": 1},
        headers=headers,
    )
    assert response.status_code == 422


def test_directory_cannot_be_renamed(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    directory = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl", "kind": "DIR"},
        headers=headers,
    ).json()
    response = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{directory['id']}",
        json={"path": "src", "expected_version": 1},
        headers=headers,
    )
    assert response.status_code == 422


def test_cross_workspace_file_is_404(client):
    first = create_workspace(client, name="first")
    second = create_workspace(client, name="second")
    headers = auth_headers()
    file = client.post(
        f"/api/v1/workspaces/{first}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    ).json()
    response = client.get(
        f"/api/v1/workspaces/{second}/files/{file['id']}", headers=headers
    )
    assert response.status_code == 404


def test_get_file_returns_content_and_hash(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    content = "module top; endmodule"
    created = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": content},
        headers=headers,
    ).json()

    fetched = client.get(
        f"/api/v1/workspaces/{workspace_id}/files/{created['id']}", headers=headers
    )
    assert fetched.status_code == 200
    assert fetched.json()["content"] == content
    assert len(fetched.json()["content_sha256"]) == 64


def test_list_files_returns_summaries(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    listed = client.get(
        f"/api/v1/workspaces/{workspace_id}/files", headers=headers
    ).json()
    assert [item["path"] for item in listed] == ["rtl", "rtl/top.sv"]
    assert all("content" not in item for item in listed)
    by_path = {item["path"]: item for item in listed}
    assert by_path["rtl"]["content_sha256"] is None
    assert len(by_path["rtl/top.sv"]["content_sha256"]) == 64


def test_create_directory_rejects_content(client):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl", "kind": "DIR", "content": "nope"},
        headers=auth_headers(),
    )
    assert response.status_code == 422


def test_create_file_requires_supported_extension(client):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.vhd", "kind": "FILE", "content": ""},
        headers=auth_headers(),
    )
    assert response.status_code == 422


def test_create_file_rejects_reserved_manifest_namespace(client):
    workspace_id = create_workspace(client)
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "project.yaml/x.sv", "kind": "FILE", "content": ""},
        headers=auth_headers(),
    )
    assert response.status_code == 422


def test_rename_file_rederives_language_and_keeps_content(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    content = "module top; endmodule"
    file = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": content},
        headers=headers,
    ).json()
    renamed = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}",
        json={"path": "rtl/top.v", "expected_version": 1},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["path"] == "rtl/top.v"
    assert renamed.json()["language"] == "VERILOG"
    assert renamed.json()["content"] == content
    assert renamed.json()["version"] == 2


def test_rename_file_creates_missing_parent_directories(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    file = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    ).json()

    renamed = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}",
        json={"path": "lib/top.sv", "expected_version": 1},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["path"] == "lib/top.sv"

    paths = {
        item["path"]
        for item in client.get(
            f"/api/v1/workspaces/{workspace_id}/files", headers=headers
        ).json()
    }
    assert {"lib", "lib/top.sv"} <= paths


def test_rename_under_existing_file_conflicts_and_changes_nothing(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    )
    other = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "x.sv", "kind": "FILE", "content": "module x; endmodule"},
        headers=headers,
    ).json()

    response = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{other['id']}",
        json={"path": "rtl/top.sv/child.sv", "expected_version": 1},
        headers=headers,
    )
    assert response.status_code == 409

    paths = [
        item["path"]
        for item in client.get(
            f"/api/v1/workspaces/{workspace_id}/files", headers=headers
        ).json()
    ]
    assert "x.sv" in paths
    assert "rtl/top.sv/child.sv" not in paths

    unchanged = client.get(
        f"/api/v1/workspaces/{workspace_id}/files/{other['id']}", headers=headers
    ).json()
    assert unchanged["path"] == "x.sv"
    assert unchanged["version"] == 1


def test_rename_at_file_limit_conflicts(client, repository):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    file = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": "module top; endmodule"},
        headers=headers,
    ).json()
    repository.update_file_error = TooManyFiles()

    response = client.patch(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}",
        json={"path": "lib/top.sv", "expected_version": 1},
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "Workspace limit exceeded"


def test_delete_file_returns_204(client):
    workspace_id = create_workspace(client)
    headers = auth_headers()
    file = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": ""},
        headers=headers,
    ).json()
    response = client.delete(
        f"/api/v1/workspaces/{workspace_id}/files/{file['id']}", headers=headers
    )
    assert response.status_code == 204


def test_storage_failure_maps_to_502(client, storage):
    workspace_id = create_workspace(client)
    storage.put_error = StorageFailure()
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/files",
        json={"path": "rtl/top.sv", "kind": "FILE", "content": ""},
        headers=auth_headers(),
    )
    assert response.status_code == 502
