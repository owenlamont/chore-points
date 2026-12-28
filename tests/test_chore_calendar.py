import asyncio
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta, UTC
import sqlite3
from typing import Final

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from chore_points import chore_calendar
from chore_points.chore_calendar import household_today
from chore_points.recurring import create_due_chores


TODAY: Final = date(2026, 1, 6)
ADMIN_CALENDAR: Final = "/api/admin/calendar"
OWN_CALENDAR: Final = "/api/calendar"

type ShownTurn = tuple[str, str, int, list[int]]


@pytest.fixture(autouse=True)
def fixed_today(app: FastAPI) -> None:
    app.dependency_overrides[household_today] = lambda: TODAY


@pytest.fixture(autouse=True)
def third_member(connection: sqlite3.Connection) -> None:
    with connection:
        connection.execute(
            "INSERT INTO users (id, email, display_name, role) "
            "VALUES (4, 'third@example.com', 'Third', 'member')"
        )


@pytest.fixture
def add_series(admin: TestClient) -> Callable[..., str]:
    def add(
        *,
        mode: str = "fixed",
        assignee_ids: Sequence[int] = (2,),
        every_days: int = 2,
        starts_on: str = "2026-01-01",
    ) -> str:
        created = admin.post(
            "/api/admin/chores",
            json={
                "title": "Bins",
                "points": 5,
                "dueOn": starts_on,
                "assigneeIds": list(assignee_ids),
                "recurrence": {"everyDays": every_days, "assignmentMode": mode},
            },
        )
        return f"/api/admin/chores/{created.json()['id']}"

    return add


@pytest.fixture
def run_daily(database) -> Callable[[int], None]:
    async def run(days: int) -> None:
        for offset in range(days):
            await create_due_chores(database, TODAY + timedelta(days=offset))

    return lambda days: asyncio.run(run(days))


def show(
    client: TestClient, path: str, *, start: str = "2026-01-06", days: int = 14
) -> Mapping[str, list]:
    response = client.get(path, params={"start": start, "days": days})
    assert response.status_code == 200
    return response.json()


def turns(chores: Sequence[Mapping], assignees_key: str) -> list[ShownTurn]:
    return [
        (
            chore["dueOn"],
            chore["title"],
            chore["points"],
            [assignee["id"] for assignee in chore[assignees_key]],
        )
        for chore in chores
    ]


def due_dates(chores: Sequence[Mapping]) -> list[str]:
    return [chore["dueOn"] for chore in chores]


@pytest.mark.parametrize(
    ("mode", "assignee_ids", "former_member_id", "expected"),
    [
        pytest.param("fixed", [3], None, [[3], [3], [3]], id="fixed"),
        pytest.param("fixed", [2, 4], None, [[2, 4]] * 3, id="shared"),
        pytest.param(
            "fixed", [2, 3, 4], 2, [[3, 4]] * 3, id="shared with a former first member"
        ),
        pytest.param("rotate", [3], None, [[3], [4], [2]], id="rotating"),
        pytest.param(
            "rotate", [3], 3, [[2], [4], [2]], id="rotating after its starter left"
        ),
        pytest.param("fixed", [2], 2, [], id="nobody left to do it"),
    ],
)
def test_upcoming_turns_match_what_the_daily_run_creates(
    admin,
    connection,
    add_series,
    run_daily,
    mode,
    assignee_ids,
    former_member_id,
    expected,
):
    add_series(mode=mode, assignee_ids=assignee_ids)
    with connection:
        connection.execute(
            "UPDATE users SET role = 'admin' WHERE id = ?", (former_member_id,)
        )

    before = show(admin, ADMIN_CALENDAR, days=6)
    run_daily(6)
    after = show(admin, ADMIN_CALENDAR, days=6)

    upcoming = turns(before["scheduled"], "assignees")
    assert [assignees for *_, assignees in upcoming] == expected
    assert turns(after["chores"], "assignments") == upcoming
    assert (before["chores"], after["scheduled"]) == ([], [])


def test_a_stopped_series_has_no_upcoming_turns(admin, add_series, run_daily):
    path = add_series()
    admin.request("DELETE", path, json={"scope": "future"})
    run_daily(6)

    assert show(admin, ADMIN_CALENDAR) == {"chores": [], "scheduled": []}


def test_todays_turn_is_upcoming_until_the_daily_run_creates_it(
    admin, add_series, run_daily
):
    add_series(every_days=5)
    before = show(admin, ADMIN_CALENDAR)
    run_daily(1)
    after = show(admin, ADMIN_CALENDAR)

    assert due_dates(before["scheduled"]) == ["2026-01-06", "2026-01-11", "2026-01-16"]
    assert due_dates(after["chores"]) == ["2026-01-06"]
    assert due_dates(after["scheduled"]) == ["2026-01-11", "2026-01-16"]


def test_missed_turns_before_the_latest_are_not_upcoming(admin, add_series):
    add_series()

    shown = show(admin, ADMIN_CALENDAR, start="2026-01-01", days=8)

    assert due_dates(shown["chores"]) == ["2026-01-01"]
    assert due_dates(shown["scheduled"]) == ["2026-01-05", "2026-01-07"]


def test_a_series_starting_later_has_no_earlier_turns(admin, add_series):
    add_series(starts_on="2026-01-10", every_days=2)

    shown = show(admin, ADMIN_CALENDAR)

    assert due_dates(shown["chores"]) == ["2026-01-10"]
    assert due_dates(shown["scheduled"]) == [
        "2026-01-12",
        "2026-01-14",
        "2026-01-16",
        "2026-01-18",
    ]


@pytest.mark.parametrize(
    ("moved_to", "expected_chores"),
    [
        pytest.param("2026-01-12", ["2026-01-12"], id="onto another turn's date"),
        pytest.param("2026-03-01", [], id="out of the dates shown"),
    ],
)
def test_a_moved_chore_leaves_no_turn_on_its_original_date(
    admin, add_series, moved_to, expected_chores
):
    path = add_series(starts_on="2026-01-07", every_days=5)
    admin.patch(path, json={"dueOn": moved_to})

    shown = show(admin, ADMIN_CALENDAR)

    assert due_dates(shown["chores"]) == expected_chores
    assert due_dates(shown["scheduled"]) == ["2026-01-12", "2026-01-17"]


def test_a_deleted_chore_is_not_replaced_by_an_upcoming_turn(admin, add_series):
    path = add_series(starts_on="2026-01-07", every_days=5)
    admin.request("DELETE", path, json={})

    shown = show(admin, ADMIN_CALENDAR)

    assert shown["chores"] == []
    assert due_dates(shown["scheduled"]) == ["2026-01-12", "2026-01-17"]


def test_members_see_only_their_own_chores_and_turns(member, add_series):
    add_series(assignee_ids=[4, 3, 2], starts_on="2026-01-06", every_days=7)
    add_series(assignee_ids=[3], starts_on="2026-01-06", every_days=7)
    add_series(mode="rotate", assignee_ids=[3], every_days=4, starts_on="2026-01-07")

    shown = show(member, OWN_CALENDAR)

    assert [
        (chore["dueOn"], chore["coAssigneeNames"]) for chore in shown["chores"]
    ] == [("2026-01-06", ["Other", "Third"])]
    assert shown["scheduled"] == [
        {
            "templateId": 1,
            "title": "Bins",
            "points": 5,
            "dueOn": "2026-01-13",
            "coAssigneeNames": ["Other", "Third"],
        },
        {
            "templateId": 3,
            "title": "Bins",
            "points": 5,
            "dueOn": "2026-01-15",
            "coAssigneeNames": [],
        },
    ]


def test_members_cannot_open_the_admin_calendar(member):
    response = member.get(ADMIN_CALENDAR, params={"start": "2026-01-06", "days": 7})

    assert response.status_code == 403


@pytest.mark.parametrize(
    ("start", "days", "status"),
    [
        pytest.param("2026-01-06", 42, 200, id="six weeks"),
        pytest.param("2026-01-06", 43, 422, id="more than six weeks"),
        pytest.param("2026-01-06", 0, 422, id="no days"),
        pytest.param("9999-12-31", 42, 422, id="past the last date"),
    ],
)
def test_the_range_is_bounded(member, start, days, status):
    response = member.get(OWN_CALENDAR, params={"start": start, "days": days})

    assert response.status_code == status


def test_the_calendar_reads_the_real_clock(app, admin, add_series):
    app.dependency_overrides.clear()
    add_series(starts_on="2026-01-01", every_days=1)

    assert due_dates(show(admin, ADMIN_CALENDAR, days=1)["scheduled"]) == []


def test_the_calendar_turns_to_the_next_day_at_midnight_in_utc_plus_8(monkeypatch):
    class MidnightClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 1, 6, 16, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(chore_calendar, "datetime", MidnightClock)

    assert household_today() == date(2026, 1, 7)
