import asyncio
from datetime import date, datetime
import sqlite3
from uuid import UUID

import pytest

from chore_points.recurring import (
    create_due_chores,
    household_date,
    RecurringRun,
    SkippedTemplate,
)


MEMBER_ID = 2
OTHER_ID = 3


@pytest.fixture
def add_template(connection):
    def add(*, mode: str, assignee_id: int = MEMBER_ID, every_days: int = 7) -> None:
        with connection:
            connection.execute(
                "INSERT INTO chore_templates "
                "(title, points, every_days, starts_on, assignment_mode, assignee_id) "
                "VALUES ('Bins', 5, ?, '2026-01-01', ?, ?)",
                (every_days, mode, assignee_id),
            )

    return add


@pytest.fixture
def run_on(database):
    def run(day: str) -> RecurringRun:
        return asyncio.run(create_due_chores(database, date.fromisoformat(day)))

    return run


def chores(connection: sqlite3.Connection) -> list[tuple[str, int]]:
    rows = connection.execute("SELECT due_on, assignee_id FROM chores ORDER BY due_on")
    return [tuple(row) for row in rows]


@pytest.mark.parametrize(
    ("instant", "expected"),
    [
        pytest.param("2026-01-07T15:59:59Z", "2026-01-07", id="before midnight"),
        pytest.param("2026-01-07T16:00:00Z", "2026-01-08", id="at midnight"),
    ],
)
def test_household_date_changes_at_midnight_utc_plus_8(instant, expected):
    assert household_date(datetime.fromisoformat(instant)).isoformat() == expected


def test_a_due_template_creates_its_chore_once(connection, add_template, run_on):
    add_template(mode="fixed")

    assert [run_on("2026-01-08").created, run_on("2026-01-08").created] == [1, 0]
    rows = [dict(row) for row in connection.execute("SELECT * FROM chores")]
    assert UUID(rows[0].pop("uuid")).version == 7
    assert rows == [
        {
            "id": 1,
            "template_id": 1,
            "title": "Bins",
            "points": 5,
            "assignee_id": MEMBER_ID,
            "due_on": "2026-01-08",
            "due_on_override": None,
            "deleted": 0,
            "status": "open",
        }
    ]


@pytest.mark.parametrize(
    ("mode", "first", "assignees"),
    [
        pytest.param("fixed", OTHER_ID, [3, 3, 3], id="fixed keeps its assignee"),
        pytest.param("rotate", MEMBER_ID, [2, 3, 2], id="rotate from the first member"),
        pytest.param("rotate", OTHER_ID, [3, 2, 3], id="rotate from the last member"),
        pytest.param("rotate", 1, [2, 3, 2], id="rotate from someone now an admin"),
    ],
)
def test_who_gets_each_turn(connection, add_template, run_on, mode, first, assignees):
    add_template(mode=mode, assignee_id=first)

    for day in ("2026-01-01", "2026-01-08", "2026-01-15"):
        run_on(day)

    assert [assignee for _, assignee in chores(connection)] == assignees


@pytest.mark.parametrize(
    ("day", "created"),
    [
        pytest.param("2025-12-31", [], id="before the template starts"),
        pytest.param("2026-01-14", [("2026-01-08", 2)], id="a missed run is caught up"),
        pytest.param(
            "2026-01-30", [("2026-01-29", 2)], id="only the latest is created"
        ),
    ],
)
def test_which_date_is_created(connection, add_template, run_on, day, created):
    add_template(mode="fixed")

    run_on(day)

    assert chores(connection) == created


def test_a_template_nobody_can_take_is_skipped_without_blocking_others(
    connection, add_template, run_on
):
    add_template(mode="fixed", assignee_id=1)
    add_template(mode="fixed")

    assert run_on("2026-01-01") == RecurringRun(
        today=date(2026, 1, 1),
        created=1,
        skipped=(
            SkippedTemplate(
                template_id=1, reason="no member can take this fixed chore"
            ),
        ),
    )


def test_recurring_edit_preserves_identity_cron_and_expiry(admin, member, run_on):
    chore = admin.post(
        "/api/admin/chores",
        json={
            "title": "Bins",
            "points": 5,
            "dueOn": "2026-11-01",
            "assigneeIds": [2],
            "recurrence": {"everyDays": 1, "assignmentMode": "fixed"},
        },
    ).json()
    edited = admin.patch(
        f"/api/admin/chores/{chore['id']}",
        json={"title": "Sweep", "points": 8, "dueOn": "2026-11-02"},
    )
    assert edited.status_code == 200
    assert run_on("2026-11-01").created == 0
    assert run_on("2026-11-02").created == 1
    chores = member.get("/api/chores").json()
    assert [
        (chore["title"], chore["points"], chore["dueOn"], chore["status"])
        for chore in chores
    ] == [("Sweep", 8, "2026-11-02", "expired"), ("Bins", 5, "2026-11-02", "open")]


def test_delete_this_keeps_schedule_and_delete_future_stops_it(admin, run_on):
    add = admin.post(
        "/api/admin/chores",
        json={
            "title": "Bins",
            "points": 5,
            "dueOn": "2026-11-01",
            "assigneeIds": [2],
            "recurrence": {"everyDays": 1, "assignmentMode": "fixed"},
        },
    ).json()
    path = f"/api/admin/chores/{add['id']}"
    assert admin.request("DELETE", path, json={}).status_code == 200
    assert run_on("2026-11-01").created == 0
    assert run_on("2026-11-02").created == 1
    assert run_on("2026-11-03").created == 1
    prior, latest = admin.get("/api/admin/chores").json()
    assert (
        admin.patch(f"/api/admin/chores/{prior['id']}", json={"points": 7}).status_code
        == 409
    )
    assert (
        admin.request(
            "DELETE", f"/api/admin/chores/{latest['id']}", json={"scope": "future"}
        ).status_code
        == 200
    )
    assert run_on("2026-11-04").created == 0
    assert [chore["id"] for chore in admin.get("/api/admin/chores").json()] == [
        prior["id"]
    ]


def test_edit_future_fixed_updates_template_but_not_schedule(admin, run_on):
    first = admin.post(
        "/api/admin/chores",
        json={
            "title": "Bins",
            "points": 5,
            "dueOn": "2026-11-01",
            "assigneeIds": [2],
            "recurrence": {"everyDays": 1, "assignmentMode": "fixed"},
        },
    ).json()
    assert (
        admin.patch(
            f"/api/admin/chores/{first['id']}",
            json={
                "scope": "future",
                "title": "Sweep",
                "points": 9,
                "dueOn": "2026-11-20",
                "assigneeIds": [3],
            },
        ).status_code
        == 200
    )
    assert run_on("2026-11-01").created == 0
    assert run_on("2026-11-02").created == 1
    later, first = admin.get("/api/admin/chores").json()
    assert first["dueOn"] == "2026-11-20"
    assert [first["assignments"][0]["id"], later["assignments"][0]["id"]] == [3, 3]
    assert (later["title"], later["points"], later["dueOn"]) == (
        "Sweep",
        9,
        "2026-11-02",
    )


def test_delete_future_removes_later_instances_and_keeps_earlier_ones(admin, run_on):
    chore = {"title": "Bins", "points": 5, "dueOn": "2026-11-01", "assigneeIds": [2]}
    daily = {"everyDays": 1, "assignmentMode": "fixed"}
    admin.post("/api/admin/chores", json=chore | {"recurrence": daily})
    admin.post("/api/admin/chores", json=chore | {"title": "Unrelated"})
    run_on("2026-11-02")
    run_on("2026-11-03")

    deleted = admin.request("DELETE", "/api/admin/chores/3", json={"scope": "future"})

    assert deleted.json() == {"ids": [3, 4]}
    assert [row["id"] for row in admin.get("/api/admin/chores").json()] == [1, 2]
    assert run_on("2026-11-04").created == 0


@pytest.fixture
def daily_chore(admin) -> str:
    created = admin.post(
        "/api/admin/chores",
        json={
            "title": "Bins",
            "points": 5,
            "dueOn": "2026-11-01",
            "assigneeIds": [2, 3],
            "recurrence": {"everyDays": 1, "assignmentMode": "fixed"},
        },
    )
    return f"/api/admin/chores/{created.json()['id']}"


def test_renaming_a_series_keeps_its_assignees(admin, run_on, daily_chore):
    admin.patch(daily_chore, json={"scope": "future", "title": "Sweep"})
    run_on("2026-11-02")

    latest = admin.get("/api/admin/chores").json()[-1]
    assert latest["title"] == "Sweep"
    assert [assignment["id"] for assignment in latest["assignments"]] == [2, 3]


def test_refused_series_edit_leaves_later_instances_unchanged(
    admin, run_on, daily_chore
):
    refused = admin.patch(
        daily_chore, json={"scope": "future", "title": "Sweep", "assigneeIds": [99]}
    )
    run_on("2026-11-02")

    assert refused.status_code == 422
    assert [chore["title"] for chore in admin.get("/api/admin/chores").json()] == [
        "Bins",
        "Bins",
    ]


def test_deleting_the_latest_instance_leaves_the_previous_one_expired(
    admin, member, run_on, daily_chore
):
    run_on("2026-11-02")
    admin.request("DELETE", "/api/admin/chores/2", json={})

    assert [chore["status"] for chore in member.get("/api/chores").json()] == [
        "expired"
    ]


def test_deleting_a_deleted_instance_does_not_stop_the_series(
    admin, run_on, daily_chore
):
    admin.request("DELETE", daily_chore, json={})
    again = admin.request("DELETE", daily_chore, json={"scope": "future"})

    assert again.status_code == 404
    assert run_on("2026-11-02").created == 1
