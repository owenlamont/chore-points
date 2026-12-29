import asyncio
from collections.abc import Callable
from datetime import date
import sqlite3
from typing import Final

from fastapi.testclient import TestClient
import pytest

from chore_points.recurring import create_due_chores
from chore_points.runtime import Database


SHARED: Final = {
    "title": "Sweep",
    "points": 5,
    "assigneeIds": [2, 3],
    "dueOn": "2026-03-02",
}
WEEKLY: Final = {"everyDays": 7, "assignmentMode": "fixed"}


@pytest.fixture
def second_member(sign_in: Callable[[str], TestClient]) -> TestClient:
    return sign_in("other@example.com")


def test_group_approval_waits_and_rounds_up(
    admin: TestClient, member: TestClient, second_member: TestClient
) -> None:
    created = admin.post("/api/admin/chores", json=SHARED)
    assert created.status_code == 201
    uuid = created.json()["uuid"]
    assert member.post(f"/api/chores/{uuid}/submit", json={}).status_code == 200
    assert second_member.post("/api/chores/1/submit", json={}).status_code == 200

    held = admin.post(f"/api/admin/chores/{uuid}/claims/2/approve", json={}).json()
    assert held["settled"] is False
    assert [claim["status"] for claim in held["assignments"]] == [
        "approved",
        "submitted",
    ]
    assert member.get("/api/chores").json() == [
        {
            "id": 1,
            "uuid": held["uuid"],
            "title": "Sweep",
            "points": 5,
            "dueOn": "2026-03-02",
            "templateId": None,
            "settled": False,
            "status": "approved",
            "canSubmit": False,
            "creditedPoints": None,
            "coAssigneeNames": ["Other"],
        }
    ]
    assert member.get("/api/balance").json()["earnedPoints"] == 0

    paid = admin.post("/api/admin/chores/1/claims/3/approve", json={}).json()
    assert paid["settled"] is True
    assert [claim["creditedPoints"] for claim in paid["assignments"]] == [3, 3]
    for assignee in (member, second_member):
        assert assignee.get("/api/balance").json()["earnedPoints"] == 3


def test_lone_approved_claim_earns_everything_and_closes_the_chore(
    admin: TestClient, member: TestClient, second_member: TestClient
) -> None:
    admin.post("/api/admin/chores", json=SHARED)
    member.post("/api/chores/1/submit", json={})
    admin.post("/api/admin/chores/1/claims/2/approve", json={})

    assert member.get("/api/balance").json()["earnedPoints"] == 5
    assert second_member.post("/api/chores/1/submit", json={}).status_code == 409


def test_rejecting_the_last_claim_pays_the_approved_member_everything(
    admin: TestClient, member: TestClient, second_member: TestClient
) -> None:
    admin.post("/api/admin/chores", json=SHARED)
    member.post("/api/chores/1/submit", json={})
    second_member.post("/api/chores/1/submit", json={})
    admin.post("/api/admin/chores/1/claims/2/approve", json={})
    admin.post("/api/admin/chores/1/claims/3/reject", json={})

    assert member.get("/api/balance").json()["earnedPoints"] == 5
    assert second_member.get("/api/balance").json()["earnedPoints"] == 0


def test_one_claim_locks_reassignment(admin: TestClient, member: TestClient) -> None:
    admin.post("/api/admin/chores", json=SHARED)
    member.post("/api/chores/1/submit", json={})

    refused = admin.patch("/api/admin/chores/1", json={"assigneeIds": [3]})

    assert refused.status_code == 409
    assert member.get("/api/chores").json()[0]["status"] == "submitted"


def test_settled_chore_stays_closed_when_the_next_is_created(
    admin: TestClient, member: TestClient, second_member: TestClient, database: Database
) -> None:
    admin.post("/api/admin/chores", json=SHARED | {"recurrence": WEEKLY})
    member.post("/api/chores/1/submit", json={})
    admin.post("/api/admin/chores/1/claims/2/approve", json={})

    asyncio.run(create_due_chores(database, date(2026, 3, 9)))

    assert second_member.get("/api/chores").json()[0]["status"] == "open"


@pytest.mark.usefixtures("second_member")
def test_shared_recurring_chore_continues_without_a_former_member(
    admin: TestClient, connection: sqlite3.Connection, database: Database
) -> None:
    admin.post("/api/admin/chores", json=SHARED | {"recurrence": WEEKLY})
    connection.execute("UPDATE users SET role = 'admin' WHERE id = 3")

    asyncio.run(create_due_chores(database, date(2026, 3, 9)))

    latest = admin.get("/api/admin/chores").json()[-1]
    assert [assignment["id"] for assignment in latest["assignments"]] == [2]


def test_group_rejections_allow_resubmission_and_lock_reassignment(
    admin: TestClient, member: TestClient, second_member: TestClient
) -> None:
    admin.post("/api/admin/chores", json=SHARED)
    for member_id, assignee in ((2, member), (3, second_member)):
        assignee.post("/api/chores/1/submit", json={})
        refused = admin.post(f"/api/admin/chores/1/claims/{member_id}/reject", json={})
        assert refused.json()["settled"] is False
        assert assignee.get("/api/balance").json()["earnedPoints"] == 0

    assert (
        admin.patch("/api/admin/chores/1", json={"assigneeIds": [3]}).status_code == 409
    )
    assert member.post("/api/chores/1/submit", json={}).status_code == 200
    assert (
        admin.post("/api/admin/chores/1/claims/9/approve", json={}).status_code == 404
    )


def test_reassignment_replaces_the_whole_set(
    admin: TestClient, member: TestClient
) -> None:
    admin.post("/api/admin/chores", json=SHARED)
    moved = admin.patch("/api/admin/chores/1", json={"assigneeIds": [3]})

    assert [assignment["id"] for assignment in moved.json()["assignments"]] == [3]
    assert member.post("/api/chores/1/submit", json={}).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"assigneeIds": []}, id="empty"),
        pytest.param({"assigneeIds": [2, 2]}, id="duplicate"),
        pytest.param({"assigneeIds": [2, 99]}, id="unknown member"),
        pytest.param(
            {"recurrence": {"everyDays": 7, "assignmentMode": "rotate"}},
            id="group rotation",
        ),
    ],
)
def test_invalid_assignee_set_is_refused(
    admin: TestClient, change: dict[str, object]
) -> None:
    assert admin.post("/api/admin/chores", json=SHARED | change).status_code == 422
    assert admin.get("/api/admin/chores").json() == []


def test_fixed_cron_copies_every_assignee_and_only_expires_open_assignments(
    admin: TestClient, member: TestClient, second_member: TestClient, database: Database
) -> None:
    created = admin.post(
        "/api/admin/chores",
        json=SHARED | {"recurrence": {"everyDays": 7, "assignmentMode": "fixed"}},
    )
    assert [assignment["id"] for assignment in created.json()["assignments"]] == [2, 3]
    member.post("/api/chores/1/submit", json={})
    admin.post("/api/admin/chores/1/claims/2/reject", json={})

    assert asyncio.run(create_due_chores(database, date(2026, 3, 9))).created == 1
    assert asyncio.run(create_due_chores(database, date(2026, 3, 9))).created == 0
    assert [chore["status"] for chore in member.get("/api/chores").json()] == [
        "rejected",
        "open",
    ]
    assert [chore["status"] for chore in second_member.get("/api/chores").json()] == [
        "expired",
        "open",
    ]


def test_ledger_unique_key_blocks_legacy_credit_after_worker_rollback(
    admin: TestClient,
    member: TestClient,
    second_member: TestClient,
    connection: sqlite3.Connection,
) -> None:
    admin.post("/api/admin/chores", json=SHARED)
    for assignee in (member, second_member):
        assignee.post("/api/chores/1/submit", json={})
    for member_id in (2, 3):
        admin.post(f"/api/admin/chores/1/claims/{member_id}/approve", json={})

    connection.execute("UPDATE chores SET status = 'submitted' WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        connection.execute(
            "INSERT INTO ledger_entries (member_id, points, chore_id) "
            "SELECT assignee_id, points, id FROM chores "
            "WHERE id = ? AND status = 'submitted'",
            (1,),
        )
    for assignee in (member, second_member):
        assert assignee.get("/api/balance").json()["earnedPoints"] == 3
