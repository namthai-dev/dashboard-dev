from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from services.auth_service.security import create_access_token
from services.workflow_service.bootstrap import create_app
from services.workflow_service.domains.handoff import (
    DeliverableKind,
    Handoff,
    HandoffEvent,
    HandoffStatus,
    TransitionResult,
)
from services.workflow_service.domains.signoff import SignoffApproval
from services.workflow_service.domains.stages import Stage
from services.workflow_service.interfaces.http.dependencies import (
    get_flow_repository,
    get_handoff_repository,
    get_signoff_approval_repository,
)
from services.workflow_service.settings import AUTH_ALGORITHM, AUTH_SECRET_KEY
from tests.workflow_fakes import (
    FakeFlowRepository,
    FakeSignoffApprovalRepository,
)

SUBMITTER_ID = UUID("00000000-0000-0000-0000-000000000003")
RECEIVER_ID = UUID("00000000-0000-0000-0000-000000000004")


class FakeHandoffRepository:
    """In-memory handoff repository implementing the HandoffRepository protocol."""

    def __init__(self) -> None:
        self.handoffs: dict[UUID, Handoff] = {}
        self.events_by_handoff: dict[UUID, list[HandoffEvent]] = {}
        self.race = False

    async def create(self, handoff: Handoff, event: HandoffEvent) -> None:
        self.handoffs[handoff.id] = handoff
        self.events_by_handoff[handoff.id] = [event]

    async def get(self, handoff_id: UUID) -> Handoff | None:
        return self.handoffs.get(handoff_id)

    async def events(self, handoff_id: UUID) -> list[HandoffEvent]:
        events = self.events_by_handoff.get(handoff_id, [])
        return sorted(events, key=lambda event: event.sequence)

    async def list_for(
        self,
        user_id: UUID,
        box: str,
        status: HandoffStatus | None,
        revision_id: UUID | None,
    ) -> list[Handoff]:
        if box == "inbox":
            selected = [
                handoff
                for handoff in self.handoffs.values()
                if handoff.receiver_user_id == user_id
                and handoff.status != HandoffStatus.DRAFT
            ]
        elif box == "sent":
            selected = [
                handoff
                for handoff in self.handoffs.values()
                if handoff.submitter_user_id == user_id
            ]
        else:
            selected = [
                handoff
                for handoff in self.handoffs.values()
                if user_id in (handoff.submitter_user_id, handoff.receiver_user_id)
            ]
        if status is not None:
            selected = [h for h in selected if h.status == status]
        if revision_id is not None:
            selected = [
                h for h in selected if h.deliverable_id == revision_id
            ]
        return sorted(selected, key=lambda h: h.created_at, reverse=True)

    async def list_for_project(self, project_id: UUID) -> list[Handoff]:
        return [
            handoff
            for handoff in self.handoffs.values()
            if handoff.project_id == project_id
        ]

    async def apply_transition(
        self,
        handoff_id: UUID,
        expected_status: HandoffStatus,
        result: TransitionResult,
        actor_id: UUID,
        now: datetime,
    ) -> Handoff | None:
        if self.race:
            return None
        handoff = self.handoffs.get(handoff_id)
        if handoff is None or handoff.status != expected_status:
            return None
        updated = replace(
            handoff,
            status=result.to_status,
            version=handoff.version + 1,
            updated_at=now,
            submitted_at=now if result.submitted else handoff.submitted_at,
            decided_at=now if result.decided else handoff.decided_at,
        )
        self.handoffs[handoff_id] = updated
        sequence = updated.version
        self.events_by_handoff[handoff_id].append(
            HandoffEvent(
                id=uuid4(),
                handoff_id=handoff_id,
                sequence=sequence,
                event_type=result.event_type,
                from_status=result.from_status,
                to_status=result.to_status,
                actor_user_id=actor_id,
                comment=result.comment,
                created_at=now,
            )
        )
        return updated


@pytest.fixture
def fake_repository() -> FakeHandoffRepository:
    return FakeHandoffRepository()


@pytest.fixture
def signoff_repository() -> FakeSignoffApprovalRepository:
    return FakeSignoffApprovalRepository()


@pytest.fixture
def client(
    fake_repository: FakeHandoffRepository,
    signoff_repository: FakeSignoffApprovalRepository,
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_handoff_repository] = lambda: fake_repository
    app.dependency_overrides[get_signoff_approval_repository] = (
        lambda: signoff_repository
    )
    app.dependency_overrides[get_flow_repository] = FakeFlowRepository
    return TestClient(app)


@pytest.fixture
def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(SUBMITTER_ID)}"}


def receiver_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(RECEIVER_ID)}"}


def outsider_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(uuid4())}"}


def create_handoff(
    client: TestClient,
    headers: dict[str, str],
    revision_id: UUID | None = None,
    receiver_user_id: UUID = RECEIVER_ID,
    note: str | None = None,
) -> dict:
    response = client.post(
        "/api/v1/handoffs",
        json={
            "revision_id": str(revision_id or uuid4()),
            "project_id": str(uuid4()),
            "stage": "DV",
            "receiver_user_id": str(receiver_user_id),
            "note": note,
        },
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def test_create_handoff_is_draft_with_created_event(client, headers) -> None:
    revision_id = uuid4()

    response = client.post(
        "/api/v1/handoffs",
        json={
            "revision_id": str(revision_id),
            "project_id": str(uuid4()),
            "stage": "DV",
            "receiver_user_id": str(RECEIVER_ID),
            "note": "ready for review",
        },
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "DRAFT"
    assert body["submitter_user_id"] == str(SUBMITTER_ID)
    assert body["receiver_user_id"] == str(RECEIVER_ID)
    assert body["revision_id"] == str(revision_id)
    assert body["version"] == 1
    assert body["note"] == "ready for review"
    assert len(body["events"]) == 1
    event = body["events"][0]
    assert event["sequence"] == 1
    assert event["event_type"] == "CREATED"
    assert event["from_status"] is None
    assert event["to_status"] == "DRAFT"
    assert event["actor_user_id"] == str(SUBMITTER_ID)


def test_create_handoff_to_self_is_400(client, headers) -> None:
    response = client.post(
        "/api/v1/handoffs",
        json={
            "revision_id": str(uuid4()),
            "stage": "DV",
            "receiver_user_id": str(SUBMITTER_ID),
        },
        headers=headers,
    )

    assert response.status_code == 400


def test_submit_requires_submitter(client, headers) -> None:
    handoff = create_handoff(client, headers)

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers
    )

    assert response.status_code == 200
    assert response.json()["status"] == "SUBMITTED"


def test_submit_by_receiver_is_403(client, headers) -> None:
    handoff = create_handoff(client, headers)

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/submit", headers=receiver_headers()
    )

    assert response.status_code == 403


def test_submit_by_non_party_is_404(client, headers) -> None:
    handoff = create_handoff(client, headers)

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/submit", headers=outsider_headers()
    )

    assert response.status_code == 404


def test_accept_moves_to_accepted(client, headers) -> None:
    handoff = create_handoff(client, headers)
    client.post(f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers)

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/accept", headers=receiver_headers()
    )

    assert response.status_code == 200
    assert response.json()["status"] == "ACCEPTED"


def test_accept_draft_is_409(client, headers) -> None:
    handoff = create_handoff(client, headers)

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/accept", headers=receiver_headers()
    )

    assert response.status_code == 409


def test_reject_requires_comment_and_is_final(client, headers) -> None:
    handoff = create_handoff(client, headers)
    client.post(f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers)

    rejected = client.post(
        f"/api/v1/handoffs/{handoff['id']}/reject",
        json={"comment": "  needs work  "},
        headers=receiver_headers(),
    )

    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"

    accepted = client.post(
        f"/api/v1/handoffs/{handoff['id']}/accept", headers=receiver_headers()
    )
    assert accepted.status_code == 409


def test_reject_with_blank_comment_is_422(client, headers) -> None:
    handoff = create_handoff(client, headers)
    client.post(f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers)

    for comment in ("", "   "):
        response = client.post(
            f"/api/v1/handoffs/{handoff['id']}/reject",
            json={"comment": comment},
            headers=receiver_headers(),
        )
        assert response.status_code == 422


def test_cancel_draft_and_submitted_by_submitter(client, headers) -> None:
    draft = create_handoff(client, headers)
    cancelled_draft = client.post(
        f"/api/v1/handoffs/{draft['id']}/cancel", headers=headers
    )
    assert cancelled_draft.status_code == 200
    assert cancelled_draft.json()["status"] == "CANCELLED"

    submitted = create_handoff(client, headers)
    client.post(f"/api/v1/handoffs/{submitted['id']}/submit", headers=headers)
    cancelled_submitted = client.post(
        f"/api/v1/handoffs/{submitted['id']}/cancel", headers=headers
    )
    assert cancelled_submitted.status_code == 200
    assert cancelled_submitted.json()["status"] == "CANCELLED"


def test_cancel_by_receiver_is_403(client, headers) -> None:
    handoff = create_handoff(client, headers)

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/cancel", headers=receiver_headers()
    )

    assert response.status_code == 403


def test_cancel_accepted_is_409(client, headers) -> None:
    handoff = create_handoff(client, headers)
    client.post(f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers)
    client.post(f"/api/v1/handoffs/{handoff['id']}/accept", headers=receiver_headers())

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/cancel", headers=headers
    )

    assert response.status_code == 409


def test_resubmission_creates_new_draft(client, headers) -> None:
    revision_id = uuid4()
    first = create_handoff(client, headers, revision_id=revision_id)
    client.post(f"/api/v1/handoffs/{first['id']}/submit", headers=headers)
    client.post(
        f"/api/v1/handoffs/{first['id']}/reject",
        json={"comment": "fix lint"},
        headers=receiver_headers(),
    )

    second = create_handoff(client, headers, revision_id=revision_id)

    assert second["status"] == "DRAFT"
    assert second["id"] != first["id"]
    old = client.get(f"/api/v1/handoffs/{first['id']}", headers=headers)
    assert old.json()["status"] == "REJECTED"


def test_inbox_excludes_draft_and_sent_includes_it(client, headers) -> None:
    draft = create_handoff(client, headers)
    submitted = create_handoff(client, headers)
    client.post(f"/api/v1/handoffs/{submitted['id']}/submit", headers=headers)

    inbox = client.get("/api/v1/handoffs", headers=receiver_headers())
    assert inbox.status_code == 200
    assert [item["id"] for item in inbox.json()] == [submitted["id"]]

    sent = client.get("/api/v1/handoffs?box=sent", headers=headers)
    assert sent.status_code == 200
    sent_ids = [item["id"] for item in sent.json()]
    assert draft["id"] in sent_ids
    assert submitted["id"] in sent_ids


def test_list_all_filters_by_revision(client, headers) -> None:
    revision_a = uuid4()
    revision_b = uuid4()
    handoff_a = create_handoff(client, headers, revision_id=revision_a)
    create_handoff(client, headers, revision_id=revision_b)

    response = client.get(
        f"/api/v1/handoffs?box=all&revision_id={revision_a}", headers=headers
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [handoff_a["id"]]


def test_events_ordered_by_sequence(client, headers) -> None:
    handoff = create_handoff(client, headers)
    submitted = client.post(
        f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers
    )
    accepted = client.post(
        f"/api/v1/handoffs/{handoff['id']}/accept", headers=receiver_headers()
    )

    events = accepted.json()["events"]
    assert [event["sequence"] for event in events] == [1, 2, 3]
    assert [event["event_type"] for event in events] == [
        "CREATED",
        "SUBMITTED",
        "ACCEPTED",
    ]
    assert len(submitted.json()["events"]) == 2


def test_create_submit_accept_versions_timestamps_and_sequences(client, headers) -> None:
    created = create_handoff(client, headers)
    assert created["version"] == 1
    assert created["submitted_at"] is None
    assert created["decided_at"] is None
    assert [event["sequence"] for event in created["events"]] == [1]
    assert created["events"][0]["event_type"] == "CREATED"

    submitted = client.post(
        f"/api/v1/handoffs/{created['id']}/submit", headers=headers
    ).json()
    assert submitted["version"] == 2
    assert submitted["submitted_at"] is not None
    assert submitted["decided_at"] is None
    assert [event["sequence"] for event in submitted["events"]] == [1, 2]
    assert submitted["events"][-1]["event_type"] == "SUBMITTED"
    assert submitted["updated_at"] != created["updated_at"]

    accepted = client.post(
        f"/api/v1/handoffs/{created['id']}/accept", headers=receiver_headers()
    ).json()
    assert accepted["version"] == 3
    assert accepted["decided_at"] is not None
    assert [event["sequence"] for event in accepted["events"]] == [1, 2, 3]
    accepted_event = accepted["events"][-1]
    assert accepted_event["event_type"] == "ACCEPTED"
    assert accepted_event["from_status"] == "SUBMITTED"
    assert accepted_event["to_status"] == "ACCEPTED"
    assert accepted_event["actor_user_id"] == str(RECEIVER_ID)
    assert accepted["updated_at"] != submitted["updated_at"]


def test_reject_versions_timestamps_and_sequences(client, headers) -> None:
    created = create_handoff(client, headers)
    submitted = client.post(
        f"/api/v1/handoffs/{created['id']}/submit", headers=headers
    ).json()

    rejected = client.post(
        f"/api/v1/handoffs/{created['id']}/reject",
        json={"comment": "needs work"},
        headers=receiver_headers(),
    ).json()

    assert rejected["version"] == 3
    assert rejected["decided_at"] is not None
    assert [event["sequence"] for event in rejected["events"]] == [1, 2, 3]
    rejected_event = rejected["events"][-1]
    assert rejected_event["event_type"] == "REJECTED"
    assert rejected_event["from_status"] == "SUBMITTED"
    assert rejected_event["to_status"] == "REJECTED"
    assert rejected_event["actor_user_id"] == str(RECEIVER_ID)
    assert rejected_event["comment"] == "needs work"
    assert rejected["updated_at"] != submitted["updated_at"]


def test_cancel_draft_versions_timestamps_and_sequences(client, headers) -> None:
    created = create_handoff(client, headers)

    cancelled = client.post(
        f"/api/v1/handoffs/{created['id']}/cancel", headers=headers
    ).json()

    assert cancelled["version"] == 2
    assert cancelled["decided_at"] is not None
    assert [event["sequence"] for event in cancelled["events"]] == [1, 2]
    cancelled_event = cancelled["events"][-1]
    assert cancelled_event["event_type"] == "CANCELLED"
    assert cancelled_event["from_status"] == "DRAFT"
    assert cancelled_event["to_status"] == "CANCELLED"
    assert cancelled_event["actor_user_id"] == str(SUBMITTER_ID)
    assert cancelled["updated_at"] != created["updated_at"]


def test_lost_race_is_409(client, headers, fake_repository) -> None:
    handoff = create_handoff(client, headers)
    fake_repository.race = True

    response = client.post(
        f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers
    )

    assert response.status_code == 409


def test_handoff_endpoints_require_token(client) -> None:
    assert client.get("/api/v1/handoffs").status_code == 401
    assert (
        client.post(
            "/api/v1/handoffs",
            json={"revision_id": str(uuid4()), "receiver_user_id": str(uuid4())},
        ).status_code
        == 401
    )


def test_bad_signature_is_rejected(client) -> None:
    token = jwt.encode(
        {
            "sub": str(SUBMITTER_ID),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "not-the-shared-secret-but-long-enough",
        algorithm=AUTH_ALGORITHM,
    )

    response = client.get(
        "/api/v1/handoffs", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


def test_expired_token_is_rejected(client) -> None:
    token = jwt.encode(
        {
            "sub": str(SUBMITTER_ID),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        AUTH_SECRET_KEY,
        algorithm=AUTH_ALGORITHM,
    )

    response = client.get(
        "/api/v1/handoffs", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


def test_token_minted_by_auth_service_is_accepted(client) -> None:
    response = client.get(
        "/api/v1/handoffs",
        headers={"Authorization": f"Bearer {create_access_token(SUBMITTER_ID)}"},
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "payload",
    [
        {"exp": datetime.now(UTC) + timedelta(minutes=5)},
        {"sub": "not-a-uuid", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        {"sub": 123, "exp": datetime.now(UTC) + timedelta(minutes=5)},
    ],
    ids=["missing-sub", "malformed-sub", "numeric-sub"],
)
def test_workflow_rejects_tokens_with_invalid_subject(client, payload) -> None:
    token = jwt.encode(payload, AUTH_SECRET_KEY, algorithm=AUTH_ALGORITHM)

    response = client.get(
        "/api/v1/handoffs", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


def hdl_envelope(
    project_id: UUID,
    deliverable_id: UUID,
    revision_id: UUID,
    *,
    jobs: list[dict] | None = None,
    bundle: dict | None = None,
) -> dict:
    """Build a structurally valid HDL deliverable envelope."""
    return {
        "contract_version": 1,
        "deliverable_kind": "HDL_REVISION",
        "deliverable_id": str(deliverable_id),
        "project_id": str(project_id),
        "produced_by_stage": "RTL",
        "produced_by_service": "hdl_service",
        "source_revision_id": str(revision_id),
        "evidence": {
            "policy": {"required_job_types": ["COMPILE"]},
            "revision": {"workspace_id": str(uuid4())},
            "jobs": jobs
            if jobs is not None
            else [{"job_type": "COMPILE", "status": "SUCCEEDED"}],
            "artifacts": [],
        },
        "bundle": bundle
        if bundle is not None
        else {
            "object_key": f"deliverables/{deliverable_id}/bundle.zip",
            "sha256": "a" * 64,
            "size_bytes": 1024,
            "content_type": "application/zip",
        },
        "created_by_user_id": str(SUBMITTER_ID),
        "created_at": "2026-10-29T12:00:00Z",
    }


def test_create_hdl_handoff_keeps_envelope(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()
    revision_id = uuid4()
    envelope = hdl_envelope(project_id, deliverable_id, revision_id)

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "HDL_REVISION",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "DV",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": envelope,
        },
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["deliverable_kind"] == "HDL_REVISION"
    assert body["deliverable_id"] == str(deliverable_id)
    assert body["revision_id"] is None
    assert body["project_id"] == str(project_id)
    assert body["deliverable"]["bundle"]["object_key"].endswith("bundle.zip")


def test_create_handoff_requires_project_id(client, headers) -> None:
    response = client.post(
        "/api/v1/handoffs",
        json={
            "revision_id": str(uuid4()),
            "receiver_user_id": str(RECEIVER_ID),
        },
        headers=headers,
    )

    assert response.status_code == 422


def test_hdl_handoff_without_bundle_is_422(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()
    envelope = hdl_envelope(project_id, deliverable_id, uuid4())
    envelope["bundle"] = {"object_key": "x", "sha256": "short", "size_bytes": 0}

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "HDL_REVISION",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "DV",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": envelope,
        },
        headers=headers,
    )

    assert response.status_code == 422


def test_rtl_handoff_mirrors_revision_id(client, headers) -> None:
    revision_id = uuid4()

    handoff = create_handoff(client, headers, revision_id=revision_id)

    assert handoff["deliverable_kind"] == "RTL_REVISION"
    assert handoff["deliverable_id"] == str(revision_id)
    assert handoff["revision_id"] == str(revision_id)


def test_submit_is_blocked_when_stored_evidence_is_incomplete(
    client, headers, fake_repository
) -> None:
    project_id = uuid4()
    handoff = Handoff(
        id=uuid4(),
        deliverable_kind=DeliverableKind.HDL_REVISION,
        deliverable_id=uuid4(),
        stage=None,
        project_id=project_id,
        deliverable={"contract_version": 1},
        submitter_user_id=SUBMITTER_ID,
        receiver_user_id=RECEIVER_ID,
        status=HandoffStatus.DRAFT,
        note=None,
        version=1,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        submitted_at=None,
        decided_at=None,
    )
    fake_repository.handoffs[handoff.id] = handoff
    fake_repository.events_by_handoff[handoff.id] = []

    response = client.post(
        f"/api/v1/handoffs/{handoff.id}/submit", headers=headers
    )

    assert response.status_code == 409


def test_legacy_rtl_handoff_without_project_id_is_readable(
    client, headers, fake_repository
) -> None:
    handoff = Handoff(
        id=uuid4(),
        deliverable_kind=DeliverableKind.RTL_REVISION,
        deliverable_id=uuid4(),
        stage=None,
        project_id=None,
        deliverable={},
        submitter_user_id=SUBMITTER_ID,
        receiver_user_id=RECEIVER_ID,
        status=HandoffStatus.SUBMITTED,
        note=None,
        version=2,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        submitted_at=datetime.now(UTC),
        decided_at=None,
    )
    fake_repository.handoffs[handoff.id] = handoff
    fake_repository.events_by_handoff[handoff.id] = []

    response = client.get(f"/api/v1/handoffs/{handoff.id}", headers=headers)

    assert response.status_code == 200
    assert response.json()["revision_id"] == str(handoff.deliverable_id)


def dv_envelope(
    project_id: UUID,
    deliverable_id: UUID,
    *,
    status: str = "PASS",
) -> dict:
    """Build a structurally valid DV_RESULT envelope."""
    return {
        "contract_version": 1,
        "deliverable_kind": "DV_RESULT",
        "deliverable_id": str(deliverable_id),
        "project_id": str(project_id),
        "produced_by_stage": "DV",
        "produced_by_service": "dv_service",
        "source_revision_id": str(uuid4()),
        "evidence": {
            "policy": {"required_test_status": "PASS"},
            "run": {"run_id": str(uuid4())},
            "counts": {"total": 1, "passed": 1, "failed": 0},
            "tests": [{"name": "counter_tb", "status": status}],
            "artifacts": [],
        },
        "bundle": {
            "object_key": f"deliverables/{deliverable_id}/bundle.zip",
            "sha256": "b" * 64,
            "size_bytes": 2048,
            "content_type": "application/zip",
        },
        "created_by_user_id": str(SUBMITTER_ID),
        "created_at": "2026-10-29T12:00:00Z",
    }


def test_create_dv_result_handoff_keeps_evidence(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "DV_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "SYNTHESIS",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": dv_envelope(project_id, deliverable_id),
        },
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["deliverable_kind"] == "DV_RESULT"
    assert body["deliverable"]["evidence"]["counts"]["passed"] == 1


def test_dv_result_with_unfinished_test_is_422(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "DV_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "SYNTHESIS",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": dv_envelope(
                project_id, deliverable_id, status="PENDING"
            ),
        },
        headers=headers,
    )

    assert response.status_code == 422


def synthesis_envelope(
    project_id: UUID,
    deliverable_id: UUID,
    *,
    metrics: dict | None = None,
) -> dict:
    """Build a structurally valid SYNTHESIS_RESULT envelope."""
    return {
        "contract_version": 1,
        "deliverable_kind": "SYNTHESIS_RESULT",
        "deliverable_id": str(deliverable_id),
        "project_id": str(project_id),
        "produced_by_stage": "SYNTHESIS",
        "produced_by_service": "synthesis_service",
        "source_revision_id": str(uuid4()),
        "evidence": {
            "policy": {"required_run_status": "SUCCEEDED"},
            "run": {"run_id": str(uuid4()), "top_module": "counter"},
            "metrics": (
                {"cells": 10, "wires": 12, "area": 34.56, "warnings": 1}
                if metrics is None
                else metrics
            ),
            "artifacts": [],
        },
        "bundle": {
            "object_key": f"deliverables/{deliverable_id}/bundle.zip",
            "sha256": "c" * 64,
            "size_bytes": 4096,
            "content_type": "application/zip",
        },
        "created_by_user_id": str(SUBMITTER_ID),
        "created_at": "2026-10-29T12:00:00Z",
    }


def test_create_synthesis_result_handoff_keeps_metrics(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "SYNTHESIS_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "DFT",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": synthesis_envelope(project_id, deliverable_id),
        },
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["deliverable_kind"] == "SYNTHESIS_RESULT"
    assert body["deliverable"]["evidence"]["metrics"]["cells"] == 10


def test_synthesis_result_without_metrics_is_422(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()
    payload = synthesis_envelope(project_id, deliverable_id)
    payload["evidence"]["metrics"] = "missing"

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "SYNTHESIS_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "DFT",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": payload,
        },
        headers=headers,
    )

    assert response.status_code == 422


def test_gate_rejects_a_handoff_that_skips_a_stage(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()
    envelope = hdl_envelope(project_id, deliverable_id, uuid4())

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "HDL_REVISION",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "SYNTHESIS",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": envelope,
        },
        headers=headers,
    )

    assert response.status_code == 422
    assert "does not depend on RTL" in response.json()["detail"]


def flow_status(
    client: TestClient, headers: dict[str, str], project_id: UUID
) -> dict:
    response = client.get(
        f"/api/v1/projects/{project_id}/flow/status", headers=headers
    )
    assert response.status_code == 200
    return {item["stage"]: item for item in response.json()["stages"]}


def test_flow_status_starts_with_rtl_unblocked(client, headers) -> None:
    project_id = uuid4()

    stages = flow_status(client, headers, project_id)

    assert stages["RTL"]["status"] == "NOT_STARTED"
    assert stages["DV"]["status"] == "BLOCKED"
    assert stages["DV"]["blockers"] == ["RTL has no accepted handoff"]
    assert stages["SYNTHESIS"]["blockers"] == ["DV has no accepted handoff"]


def test_accepted_handoff_advances_flow_status(client, headers) -> None:
    project_id = uuid4()
    handoff = _create_handoff_for_project(client, headers, project_id)
    client.post(f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers)
    client.post(
        f"/api/v1/handoffs/{handoff['id']}/accept", headers=receiver_headers()
    )

    stages = flow_status(client, headers, project_id)

    assert stages["RTL"]["status"] == "SUCCEEDED"
    assert stages["DV"]["status"] == "NOT_STARTED"
    assert stages["DV"]["blockers"] == []


def test_rejected_handoff_leaves_flow_status_unchanged(client, headers) -> None:
    project_id = uuid4()
    handoff = _create_handoff_for_project(client, headers, project_id)
    client.post(f"/api/v1/handoffs/{handoff['id']}/submit", headers=headers)
    client.post(
        f"/api/v1/handoffs/{handoff['id']}/reject",
        json={"comment": "needs work"},
        headers=receiver_headers(),
    )

    stages = flow_status(client, headers, project_id)

    assert stages["RTL"]["status"] == "NOT_STARTED"
    assert stages["DV"]["status"] == "BLOCKED"


def test_signoff_is_blocked_without_an_approval(client, headers) -> None:
    stages = flow_status(client, headers, uuid4())

    assert stages["SIGNOFF"]["status"] == "BLOCKED"
    assert stages["SIGNOFF"]["blockers"] == ["PNR has no accepted handoff"]


def test_signoff_approval_marks_signoff_succeeded(
    client, headers, fake_repository
) -> None:
    project_id = uuid4()
    pnr = _seed_accepted_pnr(fake_repository, project_id)

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=signoff_approval_payload(project_id, pnr.id),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    stages = flow_status(client, headers, project_id)
    assert stages["PNR"]["status"] == "SUCCEEDED"
    assert stages["SIGNOFF"]["status"] == "SUCCEEDED"
    assert stages["SIGNOFF"]["blockers"] == []


def test_signoff_stays_blocked_when_approval_predates_pnr(
    client, headers, signoff_repository
) -> None:
    project_id = uuid4()
    now = datetime.now(UTC)
    signoff_repository.approvals[project_id] = SignoffApproval(
        project_id=project_id,
        pnr_handoff_id=uuid4(),
        checklist_id=uuid4(),
        approved_by_user_id=SUBMITTER_ID,
        approved_at=now,
        recorded_at=now,
    )

    stages = flow_status(client, headers, project_id)

    assert stages["SIGNOFF"]["status"] == "BLOCKED"
    assert stages["SIGNOFF"]["blockers"] == ["PNR has no accepted handoff"]


def test_signoff_approval_records_the_approval(
    client, headers, fake_repository, signoff_repository
) -> None:
    project_id = uuid4()
    pnr = _seed_accepted_pnr(fake_repository, project_id)
    payload = signoff_approval_payload(project_id, pnr.id)

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["project_id"] == str(project_id)
    assert body["pnr_handoff_id"] == str(pnr.id)
    assert body["checklist_id"] == payload["checklist_id"]
    assert body["approved_by_user_id"] == payload["approved_by_user_id"]
    assert body["approved_at"].startswith("2026-11-01T12:00:00")
    assert body["recorded_at"]
    assert signoff_repository.approvals[project_id].pnr_handoff_id == pnr.id


def test_signoff_approval_requires_an_accepted_pnr_handoff(
    client, headers
) -> None:
    project_id = uuid4()

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=signoff_approval_payload(project_id, uuid4()),
        headers=headers,
    )

    assert response.status_code == 409
    assert "accepted PnR handoff" in response.json()["detail"]


def test_signoff_approval_must_cover_the_accepted_pnr_handoff(
    client, headers, fake_repository
) -> None:
    project_id = uuid4()
    _seed_accepted_pnr(fake_repository, project_id)

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=signoff_approval_payload(project_id, uuid4()),
        headers=headers,
    )

    assert response.status_code == 409
    assert "not an accepted PnR handoff" in response.json()["detail"]


@pytest.mark.parametrize(
    "field",
    [
        "project_id",
        "pnr_handoff_id",
        "checklist_id",
        "approved_by_user_id",
        "approved_at",
    ],
)
def test_signoff_approval_requires_every_field(
    client, headers, fake_repository, field
) -> None:
    project_id = uuid4()
    pnr = _seed_accepted_pnr(fake_repository, project_id)
    payload = signoff_approval_payload(project_id, pnr.id)
    del payload[field]

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 422


def test_signoff_approval_rejects_malformed_ids(
    client, headers, fake_repository
) -> None:
    project_id = uuid4()
    pnr = _seed_accepted_pnr(fake_repository, project_id)
    payload = signoff_approval_payload(project_id, pnr.id)
    payload["checklist_id"] = "not-a-uuid"

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 422


def test_signoff_approval_project_must_match_path(
    client, headers, fake_repository
) -> None:
    project_id = uuid4()
    pnr = _seed_accepted_pnr(fake_repository, project_id)
    payload = signoff_approval_payload(uuid4(), pnr.id)

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 422
    assert "project_id" in response.json()["detail"]


def test_signoff_approval_requires_token(client) -> None:
    project_id = uuid4()

    response = client.post(
        f"/api/v1/projects/{project_id}/flow/signoff-approval",
        json=signoff_approval_payload(project_id, uuid4()),
    )

    assert response.status_code == 401


def _seed_accepted_pnr(
    fake_repository: FakeHandoffRepository, project_id: UUID
) -> Handoff:
    now = datetime.now(UTC)
    handoff = Handoff(
        id=uuid4(),
        deliverable_kind=DeliverableKind.PNR_RESULT,
        deliverable_id=uuid4(),
        stage=Stage.PNR,
        project_id=project_id,
        deliverable={},
        submitter_user_id=SUBMITTER_ID,
        receiver_user_id=RECEIVER_ID,
        status=HandoffStatus.ACCEPTED,
        note=None,
        version=2,
        created_at=now,
        updated_at=now,
        submitted_at=now,
        decided_at=now,
    )
    fake_repository.handoffs[handoff.id] = handoff
    fake_repository.events_by_handoff[handoff.id] = []
    return handoff


def signoff_approval_payload(
    project_id: UUID, pnr_handoff_id: UUID
) -> dict[str, str]:
    return {
        "project_id": str(project_id),
        "pnr_handoff_id": str(pnr_handoff_id),
        "checklist_id": str(uuid4()),
        "approved_by_user_id": str(SUBMITTER_ID),
        "approved_at": "2026-11-01T12:00:00Z",
    }


def _create_handoff_for_project(
    client: TestClient, headers: dict[str, str], project_id: UUID
) -> dict:
    response = client.post(
        "/api/v1/handoffs",
        json={
            "revision_id": str(uuid4()),
            "project_id": str(project_id),
            "stage": "DV",
            "receiver_user_id": str(RECEIVER_ID),
        },
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


def dft_envelope(
    project_id: UUID,
    deliverable_id: UUID,
    *,
    summary: dict | None = None,
) -> dict:
    """Build a structurally valid DFT_RESULT envelope."""
    return {
        "contract_version": 1,
        "deliverable_kind": "DFT_RESULT",
        "deliverable_id": str(deliverable_id),
        "project_id": str(project_id),
        "produced_by_stage": "DFT",
        "produced_by_service": "dft_service",
        "source_revision_id": str(uuid4()),
        "evidence": {
            "policy": {"required_run_status": "SUCCEEDED"},
            "run": {"run_id": str(uuid4())},
            "summary": summary
            if summary is not None
            else {"scan_chains": 4, "coverage": 0.98, "patterns": 1200, "tool": "Tessent"},
            "artifacts": [],
        },
        "bundle": {
            "object_key": f"deliverables/{deliverable_id}/bundle.zip",
            "sha256": "d" * 64,
            "size_bytes": 2048,
            "content_type": "application/zip",
        },
        "created_by_user_id": str(SUBMITTER_ID),
        "created_at": "2026-10-29T12:00:00Z",
    }


def test_create_dft_result_handoff_keeps_summary(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "DFT_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "STA",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": dft_envelope(project_id, deliverable_id),
        },
        headers=headers,
    )

    assert response.status_code == 201
    assert response.json()["deliverable"]["evidence"]["summary"]["scan_chains"] == 4


def test_dft_result_without_summary_is_422(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()
    payload = dft_envelope(project_id, deliverable_id)
    payload["evidence"]["summary"] = "missing"

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "DFT_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "STA",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": payload,
        },
        headers=headers,
    )

    assert response.status_code == 422


def sta_envelope(
    project_id: UUID,
    deliverable_id: UUID,
    *,
    metrics: dict | None = None,
) -> dict:
    """Build a structurally valid STA_RESULT envelope."""
    return {
        "contract_version": 1,
        "deliverable_kind": "STA_RESULT",
        "deliverable_id": str(deliverable_id),
        "project_id": str(project_id),
        "produced_by_stage": "STA",
        "produced_by_service": "sta_service",
        "source_revision_id": str(uuid4()),
        "evidence": {
            "policy": {"required_run_status": "SUCCEEDED"},
            "run": {"run_id": str(uuid4()), "corner": "tt_025C_1v80"},
            "metrics": metrics
            if metrics is not None
            else {"wns": -0.52, "tns": -0.52, "violating_paths": 1},
            "artifacts": [],
        },
        "bundle": {
            "object_key": f"deliverables/{deliverable_id}/bundle.zip",
            "sha256": "e" * 64,
            "size_bytes": 2048,
            "content_type": "application/zip",
        },
        "created_by_user_id": str(SUBMITTER_ID),
        "created_at": "2026-10-29T12:00:00Z",
    }


def test_create_sta_result_handoff_keeps_metrics(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "STA_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "PNR",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": sta_envelope(project_id, deliverable_id),
        },
        headers=headers,
    )

    assert response.status_code == 201
    assert response.json()["deliverable"]["evidence"]["metrics"]["wns"] == -0.52


def test_sta_result_without_metrics_is_422(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()
    payload = sta_envelope(project_id, deliverable_id)
    payload["evidence"]["metrics"] = []

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "STA_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "PNR",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": payload,
        },
        headers=headers,
    )

    assert response.status_code == 422


def pnr_envelope(project_id: UUID, deliverable_id: UUID, *, metrics=None) -> dict:
    """Build a structurally valid PNR_RESULT envelope."""
    return {
        "contract_version": 1,
        "deliverable_kind": "PNR_RESULT",
        "deliverable_id": str(deliverable_id),
        "project_id": str(project_id),
        "produced_by_stage": "PNR",
        "produced_by_service": "pnr_service",
        "source_revision_id": str(uuid4()),
        "evidence": {
            "policy": {"required_run_status": "SUCCEEDED"},
            "run": {"run_id": str(uuid4())},
            "metrics": metrics
            if metrics is not None
            else {"die_area": 1234.5, "drc_violations": 0, "wns": 0.1},
            "artifacts": [],
        },
        "bundle": {
            "object_key": f"deliverables/{deliverable_id}/bundle.zip",
            "sha256": "f" * 64,
            "size_bytes": 2048,
            "content_type": "application/zip",
        },
        "created_by_user_id": str(SUBMITTER_ID),
        "created_at": "2026-10-29T12:00:00Z",
    }


def test_create_pnr_result_handoff_keeps_metrics(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "PNR_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "SIGNOFF",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": pnr_envelope(project_id, deliverable_id),
        },
        headers=headers,
    )

    assert response.status_code == 201
    assert response.json()["deliverable"]["evidence"]["metrics"]["die_area"] == 1234.5


def test_pnr_result_without_metrics_is_422(client, headers) -> None:
    project_id = uuid4()
    deliverable_id = uuid4()
    payload = pnr_envelope(project_id, deliverable_id)
    payload["evidence"]["metrics"] = None

    response = client.post(
        "/api/v1/handoffs",
        json={
            "deliverable_kind": "PNR_RESULT",
            "deliverable_id": str(deliverable_id),
            "project_id": str(project_id),
            "stage": "SIGNOFF",
            "receiver_user_id": str(RECEIVER_ID),
            "deliverable": payload,
        },
        headers=headers,
    )

    assert response.status_code == 422
