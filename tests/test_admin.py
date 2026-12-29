import sqlite3
from typing import Any, Final
from uuid import UUID

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
import pytest

from chore_points.admin import router


BINS: Final = {
    "title": "Take the bins out",
    "points": 5,
    "assigneeIds": [2],
    "dueOn": "2026-03-02",
}
WEEKLY_ROTATION: Final = {"everyDays": 7, "assignmentMode": "rotate"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param(method, route.path, id=f"{method} {route.path}")
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in sorted(route.methods or ())
    ],
)
def test_members_are_refused_on_every_admin_route(
    member: TestClient, method: str, path: str
) -> None:
    response = member.request(
        method,
        path.format(chore_id=1, cash_out_id=1, member_id=2, decision="approve"),
        json={},
    )

    assert response.status_code == 403


def test_only_members_are_offered_as_assignees(admin: TestClient) -> None:
    assert admin.get("/api/admin/members").json() == [
        {"id": 2, "displayName": "Member"},
        {"id": 3, "displayName": "Other"},
    ]


def expected_chore(*, template_id: int | None, uuid: str) -> dict[str, Any]:
    return {
        "id": 1,
        "uuid": uuid,
        "templateId": template_id,
        "title": "Take the bins out",
        "dueOn": "2026-03-02",
        "points": 5,
        "settled": False,
        "canReassign": True,
        "canEdit": True,
        "assignmentMode": None if template_id is None else "rotate",
        "assignments": [
            {"id": 2, "displayName": "Member", "status": "open", "creditedPoints": None}
        ],
    }


def test_one_off_chore_is_created_open_and_listed(admin: TestClient) -> None:
    created = admin.post("/api/admin/chores", json=BINS)

    assert created.status_code == 201
    uuid = created.json()["uuid"]
    assert UUID(uuid).version == 7
    assert created.json() == expected_chore(template_id=None, uuid=uuid)
    assert admin.get("/api/admin/chores").json() == [created.json()]


def test_recurring_chore_creates_a_template_and_its_first_chore(
    admin: TestClient, connection: sqlite3.Connection
) -> None:
    created = admin.post(
        "/api/admin/chores", json=BINS | {"recurrence": WEEKLY_ROTATION}
    )

    uuid = created.json()["uuid"]
    assert UUID(uuid).version == 7
    assert created.json() == expected_chore(template_id=1, uuid=uuid)
    assert [
        tuple(row) for row in connection.execute("SELECT * FROM chore_templates")
    ] == [(1, "Take the bins out", 5, 7, "2026-03-02", "rotate", 2, 0)]


def test_create_uses_the_chore_id_when_its_rowid_differs(
    admin: TestClient, connection: sqlite3.Connection
) -> None:
    admin.post("/api/admin/chores", json=BINS).raise_for_status()
    with connection:
        connection.execute("UPDATE chores SET rowid = 50 WHERE id = 1")

    created = admin.post("/api/admin/chores", json=BINS | {"assigneeIds": [2, 3]})

    assert created.status_code == 201
    assert created.json()["id"] == 2
    assert [assignment["id"] for assignment in created.json()["assignments"]] == [2, 3]


@pytest.mark.parametrize(
    "recurrence",
    [pytest.param(None, id="one-off"), pytest.param(WEEKLY_ROTATION, id="recurring")],
)
@pytest.mark.parametrize(
    "assignee_id", [pytest.param(1, id="admin"), pytest.param(99, id="unknown user")]
)
def test_chore_for_a_non_member_is_refused_and_leaves_nothing_behind(
    admin: TestClient,
    connection: sqlite3.Connection,
    assignee_id: int,
    recurrence: dict[str, Any] | None,
) -> None:
    admin.post("/api/admin/chores", json=BINS | {"recurrence": WEEKLY_ROTATION})

    response = admin.post(
        "/api/admin/chores",
        json=BINS | {"assigneeIds": [assignee_id], "recurrence": recurrence},
    )

    assert response.status_code == 422
    counts = connection.execute(
        "SELECT (SELECT count(*) FROM chore_templates), (SELECT count(*) FROM chores)"
    )
    assert tuple(counts.fetchone()) == (1, 1)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"title": "  "}, id="blank title"),
        pytest.param({"points": 0}, id="no points"),
        pytest.param({"dueOn": "2026-02-30"}, id="impossible date"),
        pytest.param({"status": "approved"}, id="caller-chosen status"),
    ],
)
def test_invalid_chore_is_refused(admin: TestClient, change: dict[str, Any]) -> None:
    assert admin.post("/api/admin/chores", json=BINS | change).status_code == 422


def test_open_chore_moves_to_another_member(admin: TestClient) -> None:
    admin.post("/api/admin/chores", json=BINS)

    moved = admin.patch("/api/admin/chores/1", json={"assigneeIds": [3]})

    assert moved.status_code == 200
    assert moved.json()["assignments"][0]["id"] == 3


@pytest.mark.parametrize(
    ("chore_id", "status", "assignee_id", "expected_status"),
    [
        pytest.param(99, "open", 3, 404, id="unknown chore"),
        pytest.param(1, "submitted", 3, 409, id="already submitted"),
        pytest.param(1, "open", 1, 422, id="to an admin"),
    ],
)
def test_refused_move_keeps_the_assignee(
    admin: TestClient,
    connection: sqlite3.Connection,
    chore_id: int,
    status: str,
    assignee_id: int,
    expected_status: int,
) -> None:
    admin.post("/api/admin/chores", json=BINS)
    connection.execute("UPDATE chore_assignments SET status = ?", (status,))

    response = admin.patch(
        f"/api/admin/chores/{chore_id}", json={"assigneeIds": [assignee_id]}
    )

    assert response.status_code == expected_status
    assert admin.get("/api/admin/chores").json()[0]["assignments"][0]["id"] == 2


def test_rate_is_stored_in_whole_cents(admin: TestClient) -> None:
    updated = admin.put("/api/admin/settings", json={"centsPerPoint": 25})

    assert updated.json() == {"centsPerPoint": 25}
    assert admin.get("/api/admin/settings").json() == {"centsPerPoint": 25}


@pytest.mark.parametrize(
    "rate", [pytest.param(0, id="zero"), pytest.param(2.5, id="part of a cent")]
)
def test_invalid_rate_is_refused(admin: TestClient, rate: float) -> None:
    response = admin.put("/api/admin/settings", json={"centsPerPoint": rate})

    assert response.status_code == 422
