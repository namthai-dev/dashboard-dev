import zipfile
from tempfile import SpooledTemporaryFile
from typing import BinaryIO
from uuid import UUID

import yaml

from services.hdl_service.apps.ports import HdlStorage
from services.hdl_service.domains.entities import FileKind, RevisionFile
from services.hdl_service.domains.paths import validate_path

_BLOB_KEY = "hdl/workspaces/{workspace_id}/blobs/{sha256}"
_PROJECT_YAML_NAME = "project.yaml"


def project_yaml(
    name: str,
    top_module: str | None,
    simulation_top_module: str | None,
    files: list[RevisionFile],
) -> str:
    """Render the derived project manifest for a workspace snapshot."""
    document = {
        "name": name,
        "top_module": top_module,
        "simulation_top_module": simulation_top_module,
        "files": [
            {"path": file.path, "sha256": file.sha256}
            for file in files
            if file.kind == FileKind.FILE
        ],
    }
    return yaml.safe_dump(document, sort_keys=False)


def build_zip(
    storage: HdlStorage,
    workspace_id: UUID,
    files: list[RevisionFile],
    manifest_yaml: str,
) -> BinaryIO:
    """Build a ZIP of workspace paths and blobs plus the generated manifest."""
    # The open stream is handed to the caller, so it cannot be closed here.
    archive_file = SpooledTemporaryFile()  # noqa: SIM115
    with zipfile.ZipFile(archive_file, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            validate_path(file.path)
            if file.kind == FileKind.DIR:
                archive.writestr(f"{file.path}/", b"")
                continue
            key = _BLOB_KEY.format(
                workspace_id=workspace_id, sha256=file.sha256
            )
            archive.writestr(file.path, storage.open(key).read())
        archive.writestr(_PROJECT_YAML_NAME, manifest_yaml.encode("utf-8"))
    archive_file.seek(0)
    return archive_file
