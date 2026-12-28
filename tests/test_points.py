import asyncio
from collections.abc import Callable
from datetime import date
import sqlite3
from typing import Final

from fastapi.testclient import TestClient
import pytest

from chore_points.recurring import create_due_chores
from chore_points.runtime import Database


BINS: Final = {
    "title": "Take the bins out",
    "points": 50,
    "assigneeIds": [2],
    "dueOn": "2026-03-02",
}


@pytest.fixture
def other_member(sign_in: Callable[[str], TestClient]) -> TestClient:
    return sign_in("other@example.com")


@pytest.fixture
def chore(admin: TestClient) -> dict[str, str | int | None]:
    return admin.post("/api/admin/chores", json=BINS).json()


@pytest.fixture
def submitted_chore(
    member: TestClient, chore: dict[str, str | int | None]
) -> dict[str, str | int | None]:
    return member.post(f"/api/chores/{chore['id']}/submit", json={}).json()


@pytest.fixture
def fifty_points(
    admin: TestClient, submitted_chore: dict[str, str | int | None]
) -> None:
    admin.post(f"/api/admin/chores/{submitted_chore['id']}/claims/2/approve", json={})


@pytest.fixture
def weekly_chore(admin: TestClient) -> None:
    admin.post(
        "/api/admin/chores",
        json=BINS | {"recurrence": {"everyDays": 7, "assignmentMode": "fixed"}},
    )


@pytest.fixture
def start_next_week(database: Database) -> Callable[[], None]:
    def start() -> None:
        asyncio.run(create_due_chores(database, date(2026, 3, 9)))

    return start


def statuses(client: TestClient, path: str) -> list[str]:
    return [chore["status"] for chore in client.get(path).json()]


@pytest.mark.usefixtures("weekly_chore")
def test_undone_recurring_chore_expires_when_the_next_is_created(
    admin: TestClient, member: TestClient, start_next_week: Callable[[], None]
) -> None:
    start_next_week()

    assert member.post("/api/chores/1/submit", json={}).status_code == 409
    moved = admin.patch("/api/admin/chores/1", json={"assigneeIds": [3]})
    assert moved.status_code == 409
    assert [
        chore["assignments"][0]["status"]
        for chore in admin.get("/api/admin/chores").json()
    ] == ["expired", "open"]
    assert statuses(member, "/api/chores") == ["expired", "open"]
    assert member.post("/api/chores/2/submit", json={}).status_code == 200


@pytest.mark.usefixtures("weekly_chore")
@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_chore_handed_in_on_time_outlives_its_period(
    admin: TestClient,
    member: TestClient,
    start_next_week: Callable[[], None],
    decision: str,
) -> None:
    member.post("/api/chores/1/submit", json={})
    start_next_week()

    settled = admin.post(f"/api/admin/chores/1/claims/2/{decision}", json={})

    assert settled.status_code == 200
    assert statuses(member, "/api/chores") == [
        settled.json()["assignments"][0]["status"],
        "open",
    ]


@pytest.mark.usefixtures("weekly_chore")
def test_chore_sent_back_after_its_period_can_be_handed_in_again(
    admin: TestClient, member: TestClient, start_next_week: Callable[[], None]
) -> None:
    member.post("/api/chores/1/submit", json={})
    start_next_week()
    admin.post("/api/admin/chores/1/claims/2/reject", json={})

    assert member.post("/api/chores/1/submit", json={}).status_code == 200


@pytest.mark.usefixtures("chore")
def test_members_see_only_their_own_chores(
    member: TestClient, other_member: TestClient
) -> None:
    assert [chore["title"] for chore in member.get("/api/chores").json()] == [
        "Take the bins out"
    ]
    assert other_member.get("/api/chores").json() == []


def test_submitted_chore_waits_for_approval(
    submitted_chore: dict[str, str | int | None], member: TestClient
) -> None:
    assert submitted_chore["status"] == "submitted"
    assert member.get("/api/balance").json()["earnedPoints"] == 0


@pytest.mark.usefixtures("chore")
@pytest.mark.parametrize(
    "chore_id", [pytest.param(1, id="another member's"), pytest.param(99, id="unknown")]
)
def test_chore_that_is_not_the_members_looks_missing(
    other_member: TestClient, admin: TestClient, chore_id: int
) -> None:
    response = other_member.post(f"/api/chores/{chore_id}/submit", json={})

    assert response.status_code == 404
    assert (
        admin.get("/api/admin/chores").json()[0]["assignments"][0]["status"] == "open"
    )


@pytest.mark.usefixtures("submitted_chore")
def test_chore_cannot_be_submitted_twice(member: TestClient) -> None:
    assert member.post("/api/chores/1/submit", json={}).status_code == 409


@pytest.mark.usefixtures("submitted_chore")
def test_approval_credits_once_however_often_it_is_sent(
    admin: TestClient, member: TestClient
) -> None:
    first = admin.post("/api/admin/chores/1/claims/2/approve", json={})
    second = admin.post("/api/admin/chores/1/claims/2/approve", json={})

    assert first.json()["assignments"][0]["status"] == "approved"
    assert second.status_code == 409
    assert member.get("/api/balance").json()["earnedPoints"] == 50


@pytest.mark.usefixtures("submitted_chore")
def test_failed_credit_leaves_the_chore_unapproved(
    admin: TestClient, connection: sqlite3.Connection
) -> None:
    connection.execute(
        "CREATE TRIGGER fail_credit BEFORE INSERT ON ledger_entries "
        "BEGIN SELECT RAISE(ABORT, 'credit failed'); END"
    )

    with pytest.raises(sqlite3.IntegrityError, match="credit failed"):
        admin.post("/api/admin/chores/1/claims/2/approve", json={})

    assert (
        admin.get("/api/admin/chores").json()[0]["assignments"][0]["status"]
        == "submitted"
    )


@pytest.mark.usefixtures("submitted_chore")
def test_rejected_chore_credits_nothing_and_can_be_submitted_again(
    admin: TestClient, member: TestClient
) -> None:
    rejected = admin.post("/api/admin/chores/1/claims/2/reject", json={})

    assert rejected.json()["assignments"][0]["status"] == "rejected"
    assert member.get("/api/balance").json()["earnedPoints"] == 0
    assert member.post("/api/chores/1/submit", json={}).status_code == 200


@pytest.mark.usefixtures("chore")
@pytest.mark.parametrize("decision", ["approve", "reject"])
@pytest.mark.parametrize(
    ("chore_id", "expected_status"),
    [
        pytest.param(1, 409, id="not submitted yet"),
        pytest.param(99, 404, id="unknown chore"),
    ],
)
def test_only_submitted_chores_can_be_settled(
    admin: TestClient, decision: str, chore_id: int, expected_status: int
) -> None:
    response = admin.post(f"/api/admin/chores/{chore_id}/claims/2/{decision}", json={})

    assert response.status_code == expected_status


@pytest.mark.usefixtures("fifty_points")
def test_requested_points_stay_earned_but_cannot_be_requested_again(
    member: TestClient,
) -> None:
    requested = member.post("/api/cash-outs", json={"points": 30})
    too_many = member.post("/api/cash-outs", json={"points": 21})

    assert requested.status_code == 201
    assert too_many.status_code == 409
    assert member.get("/api/balance").json() == {
        "earnedPoints": 50,
        "redeemablePoints": 20,
        "requestedPoints": 30,
        "centsPerPoint": 1,
    }
    assert member.post("/api/cash-outs", json={"points": 20}).status_code == 201


@pytest.mark.parametrize(
    "points", [pytest.param(0, id="nothing"), pytest.param(-5, id="negative")]
)
def test_cash_out_needs_a_positive_number_of_points(
    member: TestClient, points: int
) -> None:
    assert member.post("/api/cash-outs", json={"points": points}).status_code == 422


@pytest.mark.usefixtures("fifty_points")
def test_paying_a_cash_out_debits_once_however_often_it_is_sent(
    admin: TestClient, member: TestClient
) -> None:
    member.post("/api/cash-outs", json={"points": 30})

    first = admin.post("/api/admin/cash-outs/1/pay", json={})
    second = admin.post("/api/admin/cash-outs/1/pay", json={})

    assert first.json() == {
        "id": 1,
        "points": 30,
        "centsPerPoint": 1,
        "paid": True,
        "memberName": "Member",
    }
    assert second.status_code == 409
    assert member.get("/api/balance").json() == {
        "earnedPoints": 50,
        "redeemablePoints": 20,
        "requestedPoints": 0,
        "centsPerPoint": 1,
    }


def test_unknown_cash_out_cannot_be_paid(admin: TestClient) -> None:
    assert admin.post("/api/admin/cash-outs/9/pay", json={}).status_code == 404


@pytest.mark.usefixtures("fifty_points")
def test_cash_out_keeps_the_rate_it_was_requested_at(
    admin: TestClient, member: TestClient, other_member: TestClient
) -> None:
    member.post("/api/cash-outs", json={"points": 10})
    admin.put("/api/admin/settings", json={"centsPerPoint": 7})
    member.post("/api/cash-outs", json={"points": 5})
    admin.post("/api/admin/cash-outs/2/pay", json={})

    assert member.get("/api/cash-outs").json() == [
        {"id": 2, "points": 5, "centsPerPoint": 7, "paid": True},
        {"id": 1, "points": 10, "centsPerPoint": 1, "paid": False},
    ]
    assert [entry["id"] for entry in admin.get("/api/admin/cash-outs").json()] == [1, 2]
    assert other_member.get("/api/cash-outs").json() == []


@pytest.mark.usefixtures("fifty_points")
@pytest.mark.parametrize(
    "statement",
    [
        pytest.param("UPDATE ledger_entries SET points = 1", id="update"),
        pytest.param("DELETE FROM ledger_entries", id="delete"),
    ],
)
def test_ledger_entries_cannot_be_changed(
    connection: sqlite3.Connection, statement: str
) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute(statement)
