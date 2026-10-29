from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from services.signoff_service.bootstrap import create_app
from services.signoff_service.domains.entities import (
    DEFAULT_ITEMS,
    ChecklistStatus,
    ItemState,
    SignoffChecklist,
    SignoffItem,
)
from services.signoff_service.interfaces.http.dependencies import (
    get_signoff_repository,
)
from tests.conftest import auth_headers

GOOD_DELIVERABLE = {
    "contract_version": 1,
    "deliverable_kind": "PNR_RESULT",
    "deliverable_id": str(uuid4()),
    "project_id": str(uuid4()),
    "evidence": {
        "metrics": {
            "die_area": 1000.0,
            "utilization": 40.0,
            "drc_violations": 0,
            "wns": 0.12,
        },
        "artifacts": [{"artifact_id": str(uuid4()), "kind": "GDS"}],
    },
    "bundle": {"object_key": "deliverables/x/bundle.zip", "sha256": "a" * 64},
}


class FakeSignoffRepository:
    """In-memory signoff repository implementing the port."""

    def __init__(self) -> None:
        self.checklists: dict[UUID, SignoffChecklist] = {}
        self.entries: dict[UUID, SignoffItem] = {}

    async def get_by_project(self, project_id: UUID) -> SignoffChecklist | None:
        return next(
            (
                checklist
                for checklist in self.checklists.values()
                if checklist.project_id == project_id
            ),
            None,
        )

    async def get_or_create(
        self, project_id: UUID, created_by_user_id: UUID
    ) -> tuple[SignoffChecklist, bool]:
        existing = await self.get_by_project(project_id)
        if existing is not None:
            return existing, False
        now = datetime.now(UTC)
        checklist = SignoffChecklist(
            id=uuid4(),
            project_id=project_id,
            status=ChecklistStatus.OPEN,
            evidence=None,
            version=1,
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
        )
        self.checklists[checklist.id] = checklist
        for key, label in DEFAULT_ITEMS:
            item = SignoffItem(
                id=uuid4(),
                checklist_id=checklist.id,
                key=key,
                label=label,
                state=ItemState.PENDING,
                evidence=None,
                comment=None,
                updated_by_user_id=created_by_user_id,
                updated_at=now,
            )
            self.entries[item.id] = item
        return checklist, True

    async def items(self, checklist_id: UUID) -> list[SignoffItem]:
        return sorted(
            (
                item
                for item in self.entries.values()
                if item.checklist_id == checklist_id
            ),
            key=lambda item: item.key,
        )

    async def get_item(
        self, item_id: UUID, checklist_id: UUID
    ) -> SignoffItem | None:
        item = self.entries.get(item_id)
        if item is None or item.checklist_id != checklist_id:
            return None
        return item

    async def update_item(
        self,
        item_id: UUID,
        state: ItemState,
        evidence: dict | None,
        comment: str | None,
        updated_by_user_id: UUID,
    ) -> SignoffItem | None:
        item = self.entries.get(item_id)
        if item is None:
            return None
        updated = replace(
            item,
            state=state,
            evidence=evidence,
            comment=comment,
            updated_by_user_id=updated_by_user_id,
            updated_at=datetime.now(UTC),
        )
        self.entries[item_id] = updated
        return updated

    async def set_status(
        self,
        checklist_id: UUID,
        expected_version: int,
        status: str,
        evidence: dict | None,
    ) -> SignoffChecklist | None:
        checklist = self.checklists.get(checklist_id)
        if checklist is None or checklist.version != expected_version:
            return None
        updated = replace(
            checklist,
            status=ChecklistStatus(status),
            evidence=evidence,
            version=checklist.version + 1,
            updated_at=datetime.now(UTC),
        )
        self.checklists[checklist_id] = updated
        return updated


@pytest.fixture
def repository() -> FakeSignoffRepository:
    return FakeSignoffRepository()


@pytest.fixture
def client(repository: FakeSignoffRepository) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_signoff_repository] = lambda: repository
    return TestClient(app)


def get_checklist(client: TestClient, project_id: UUID) -> dict:
    response = client.get(
        f"/api/v1/projects/{project_id}/signoff", headers=auth_headers()
    )
    assert response.status_code == 200
    return response.json()


def settle_all(client: TestClient, project_id: UUID, checklist: dict) -> dict:
    for item in checklist["items"]:
        response = client.patch(
            f"/api/v1/projects/{project_id}/signoff/items/{item['id']}",
            json={"state": "PASS"},
            headers=auth_headers(),
        )
        assert response.status_code == 200
    return get_checklist(client, project_id)


def test_new_project_gets_default_items(client) -> None:
    project_id = uuid4()

    checklist = get_checklist(client, project_id)

    assert checklist["status"] == "OPEN"
    assert [item["key"] for item in checklist["items"]] == sorted(
        key for key, _ in DEFAULT_ITEMS
    )
    assert all(item["state"] == "PENDING" for item in checklist["items"])


def test_post_creates_then_returns_existing(client) -> None:
    project_id = uuid4()

    created = client.post(
        f"/api/v1/projects/{project_id}/signoff", headers=auth_headers()
    )
    existing = client.post(
        f"/api/v1/projects/{project_id}/signoff", headers=auth_headers()
    )

    assert created.status_code == 201
    assert existing.status_code == 200
    assert existing.json()["id"] == created.json()["id"]


def test_waiver_requires_a_comment(client) -> None:
    project_id = uuid4()
    checklist = get_checklist(client, project_id)
    item = checklist["items"][0]

    response = client.patch(
        f"/api/v1/projects/{project_id}/signoff/items/{item['id']}",
        json={"state": "WAIVED"},
        headers=auth_headers(),
    )

    assert response.status_code == 422


def test_waiver_with_comment_settles_the_item(client) -> None:
    project_id = uuid4()
    checklist = get_checklist(client, project_id)
    item = checklist["items"][0]

    response = client.patch(
        f"/api/v1/projects/{project_id}/signoff/items/{item['id']}",
        json={"state": "WAIVED", "comment": "accepted risk"},
        headers=auth_headers(),
    )

    assert response.status_code == 200
    updated = next(
        entry for entry in response.json()["items"] if entry["id"] == item["id"]
    )
    assert updated["state"] == "WAIVED"
    assert updated["comment"] == "accepted risk"


def test_checklist_becomes_ready_when_every_item_is_settled(client) -> None:
    project_id = uuid4()
    checklist = get_checklist(client, project_id)

    settled = settle_all(client, project_id, checklist)

    assert settled["status"] == "READY"


def test_approval_is_blocked_while_items_are_pending(client) -> None:
    project_id = uuid4()
    get_checklist(client, project_id)

    response = client.post(
        f"/api/v1/projects/{project_id}/signoff/approve",
        json={"deliverable": GOOD_DELIVERABLE},
        headers=auth_headers(),
    )

    assert response.status_code == 409
    assert "pending" in response.json()["detail"]


def test_approval_rejects_failing_metrics(client) -> None:
    project_id = uuid4()
    checklist = get_checklist(client, project_id)
    settle_all(client, project_id, checklist)
    bad = {
        **GOOD_DELIVERABLE,
        "evidence": {
            "metrics": {"drc_violations": 2, "wns": -0.3},
            "artifacts": [{"artifact_id": str(uuid4())}],
        },
    }

    response = client.post(
        f"/api/v1/projects/{project_id}/signoff/approve",
        json={"deliverable": bad},
        headers=auth_headers(),
    )

    assert response.status_code == 409
    assert "DRC" in response.json()["detail"]


def test_approval_records_the_final_snapshot(client) -> None:
    project_id = uuid4()
    checklist = get_checklist(client, project_id)
    settle_all(client, project_id, checklist)

    response = client.post(
        f"/api/v1/projects/{project_id}/signoff/approve",
        json={"deliverable": GOOD_DELIVERABLE},
        headers=auth_headers(),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "APPROVED"
    assert body["evidence"]["deliverable_kind"] == "PNR_RESULT"

    again = client.post(
        f"/api/v1/projects/{project_id}/signoff/approve",
        json={"deliverable": GOOD_DELIVERABLE},
        headers=auth_headers(),
    )
    assert again.status_code == 200
    assert again.json()["status"] == "APPROVED"


def test_approved_checklist_cannot_change(client) -> None:
    project_id = uuid4()
    checklist = get_checklist(client, project_id)
    settle_all(client, project_id, checklist)
    client.post(
        f"/api/v1/projects/{project_id}/signoff/approve",
        json={"deliverable": GOOD_DELIVERABLE},
        headers=auth_headers(),
    )
    item = checklist["items"][0]

    response = client.patch(
        f"/api/v1/projects/{project_id}/signoff/items/{item['id']}",
        json={"state": "FAIL"},
        headers=auth_headers(),
    )

    assert response.status_code == 409


def test_signoff_endpoints_require_token(client) -> None:
    project_id = uuid4()

    assert (
        client.get(f"/api/v1/projects/{project_id}/signoff").status_code == 401
    )
