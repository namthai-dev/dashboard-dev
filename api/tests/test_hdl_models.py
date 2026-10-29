from services.hdl_service.infras.models import Base


def test_models_live_in_hdl_schema():
    names = {table.name for table in Base.metadata.sorted_tables}
    assert names == {
        "workspaces",
        "files",
        "workspace_revisions",
        "workspace_releases",
        "jobs",
        "job_artifacts",
    }
    assert {table.schema for table in Base.metadata.sorted_tables} == {"hdl"}
