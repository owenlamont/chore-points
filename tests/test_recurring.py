import asyncio
from datetime import date, datetime
import sqlite3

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
    assert [dict(row) for row in connection.execute("SELECT * FROM chores")] == [
        {
            "id": 1,
            "template_id": 1,
            "title": "Bins",
            "points": 5,
            "assignee_id": MEMBER_ID,
            "due_on": "2026-01-08",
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
