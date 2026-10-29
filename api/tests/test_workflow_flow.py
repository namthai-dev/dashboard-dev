from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from services.workflow_service.bootstrap import create_app
from services.workflow_service.domains.stages import Flow, parse_stages
from services.workflow_service.interfaces.http.dependencies import (
    get_flow_repository,
)
from tests.conftest import auth_headers


class FakeFlowRepository:
    """In-memory flow repository implementing the port."""

    def __init__(self) -> None:
        self.flows: dict[UUID, Flow] = {}

    async def get(self, project_id: UUID) -> Flow | None:
        return self.flows.get(project_id)

    async def upsert(self, project_id: UUID, stages: list[dict]) -> Flow:
        existing = self.flows.get(project_id)
        now = datetime.now(UTC)
        flow = Flow(
            project_id=project_id,
            stages=parse_stages(stages),
            version=(existing.version + 1) if existing else 1,
            created_at=existing.created_at if existing else now,
            updated_at=now,
        )
        self.flows[project_id] = flow
        return flow


@pytest.fixture
def repository() -> FakeFlowRepository:
    return FakeFlowRepository()


@pytest.fixture
def client(repository: FakeFlowRepository) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_flow_repository] = lambda: repository
    return TestClient(app)


def get_flow(client: TestClient, project_id: UUID) -> dict:
    response = client.get(
        f"/api/v1/projects/{project_id}/flow", headers=auth_headers()
    )
    assert response.status_code == 200
    return response.json()


def put_flow(
    client: TestClient, project_id: UUID, stages: list[dict], expected: int = 200
) -> dict:
    response = client.put(
        f"/api/v1/projects/{project_id}/flow",
        json={"stages": stages},
        headers=auth_headers(),
    )
    assert response.status_code == expected, response.text
    return response.json()


def test_missing_configuration_returns_default_linear_flow(client) -> None:
    project_id = uuid4()

    body = get_flow(client, project_id)

    assert body["project_id"] == str(project_id)
    assert body["version"] == 0
    assert body["created_at"] is None
    assert [stage["stage"] for stage in body["stages"]] == [
        "RTL",
        "DV",
        "SYNTHESIS",
        "DFT",
        "STA",
        "PNR",
        "SIGNOFF",
    ]
    assert body["stages"][0]["requires"] == []
    assert body["stages"][1]["requires"] == ["RTL"]
    assert body["stages"][-1]["requires"] == ["PNR"]


def test_custom_flow_round_trips(client) -> None:
    project_id = uuid4()
    stages = [
        {"stage": "RTL", "requires": []},
        {"stage": "DV", "requires": ["RTL"]},
        {"stage": "SYNTHESIS", "requires": ["RTL"]},
        {"stage": "DFT", "requires": ["SYNTHESIS"]},
        {"stage": "SIGNOFF", "requires": ["DFT", "DV"]},
    ]

    created = put_flow(client, project_id, stages)

    assert created["version"] == 1
    assert created["created_at"] is not None
    assert get_flow(client, project_id)["stages"] == stages

    updated = put_flow(client, project_id, stages[:2])
    assert updated["version"] == 2
    assert len(get_flow(client, project_id)["stages"]) == 2


@pytest.mark.parametrize(
    "stages",
    [
        [{"stage": "MAGIC", "requires": []}],
        [
            {"stage": "RTL", "requires": []},
            {"stage": "DV", "requires": ["DV"]},
        ],
        [
            {"stage": "RTL", "requires": []},
            {"stage": "RTL", "requires": []},
        ],
        [
            {"stage": "DV", "requires": ["SYNTHESIS"]},
            {"stage": "SYNTHESIS", "requires": ["DV"]},
        ],
        [{"stage": "DV", "requires": ["MAGIC"]}],
    ],
    ids=["unknown-name", "self-dependency", "duplicate", "cycle", "unknown-requires"],
)
def test_invalid_flows_are_422(client, stages) -> None:
    response = client.put(
        f"/api/v1/projects/{uuid4()}/flow",
        json={"stages": stages},
        headers=auth_headers(),
    )

    assert response.status_code == 422
    assert response.json()["detail"]


def test_flow_endpoints_require_token(client) -> None:
    project_id = uuid4()

    assert client.get(f"/api/v1/projects/{project_id}/flow").status_code == 401
    assert (
        client.put(
            f"/api/v1/projects/{project_id}/flow", json={"stages": []}
        ).status_code
        == 401
    )
