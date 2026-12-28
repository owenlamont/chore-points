from dataclasses import dataclass
from datetime import date, datetime, timedelta, UTC
from typing import Annotated

from fastapi import Depends
from pydantic import Field

from chore_points.chore_models import Member
from chore_points.recurring import household_date, Template, template_statements
from chore_points.runtime import Database, Row, Statement


@dataclass(frozen=True, slots=True, kw_only=True)
class DateRange:
    """Consecutive calendar dates, both ends included."""

    first: date
    last: date


@dataclass(frozen=True, slots=True, kw_only=True)
class UpcomingTurn:
    template: Template
    due_on: date
    assignees: tuple[Member, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Calendar:
    chores: list[Row]
    upcoming: list[UpcomingTurn]


def calendar_dates(
    start: Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))],
    days: Annotated[int, Field(ge=1, le=42)],
) -> DateRange:
    """Read the dates to show from the query string.

    Returns:
        At most six weeks.
    """
    return DateRange(first=start, last=start + timedelta(days=days - 1))


def household_today() -> date:
    """Read the clock as the household's calendar date.

    Returns:
        Today, in UTC+8.
    """
    return household_date(datetime.now(UTC))


type CalendarDates = Annotated[DateRange, Depends(calendar_dates)]
type HouseholdToday = Annotated[date, Depends(household_today)]


async def read_calendar(
    database: Database, chores: Statement, *, dates: DateRange, today: date
) -> Calendar:
    """Read created chores and work out the recurring turns still to be created.

    One transaction reads both, so a turn never appears as created and upcoming at once.

    Returns:
        The rows `chores` selects, and the upcoming turns in due-date order.
    """
    created, templates, members, taken = await database.batch(
        [
            chores,
            *template_statements(database, dates.last),
            database.prepare(
                "SELECT template_id, due_on FROM chores "
                "WHERE template_id IS NOT NULL AND due_on BETWEEN ? AND ?"
            ).bind(dates.first.isoformat(), dates.last.isoformat()),
        ]
    )
    current_members = [Member.model_validate(row) for row in members["results"]]
    taken_turns = {(row["template_id"], row["due_on"]) for row in taken["results"]}
    upcoming = [
        UpcomingTurn(template=template, due_on=due_on, assignees=assignees)
        for template in map(Template.model_validate, templates["results"])
        for turn in _turns_to_come(template, dates, today)
        if (template.id, (due_on := template.due_on(turn)).isoformat())
        not in taken_turns
        if (assignees := template.assignees_on(turn, current_members))
    ]
    upcoming.sort(key=lambda turn: (turn.due_on, turn.template.id))
    return Calendar(chores=created["results"], upcoming=upcoming)


def _turns_to_come(template: Template, dates: DateRange, today: date) -> range:
    first_in_range = template.turn_on(dates.first - timedelta(days=1)) + 1
    return range(
        max(0, template.turn_on(today), first_in_range),
        template.turn_on(dates.last) + 1,
    )
