from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Final

from pydantic import BaseModel, Json

from chore_points.chore_models import AssignmentMode, Member
from chore_points.runtime import Database, Statement


_HOUSEHOLD_ZONE: Final = timezone(timedelta(hours=8))


class Template(BaseModel, frozen=True):
    id: int
    title: str
    points: int
    every_days: int
    starts_on: date
    assignment_mode: AssignmentMode
    assignee_ids: Json[list[int]]

    def turn_on(self, calendar_date: date) -> int:
        """Number the turn under way on a date, from 0 at the start date.

        Returns:
            The turn, negative before the start date.
        """
        return (calendar_date - self.starts_on).days // self.every_days

    def due_on(self, turn: int) -> date:
        """Find when a turn falls due.

        Returns:
            The date before any edit to that one chore.
        """
        return self.starts_on + timedelta(days=turn * self.every_days)

    def assignees_on(self, turn: int, members: Sequence[Member]) -> tuple[Member, ...]:
        """Choose who does a turn from the current members.

        Returns:
            Everyone still assigned a fixed chore, or the one member whose rotation
            turn it is. Empty when nobody can take it.
        """
        if self.assignment_mode is AssignmentMode.FIXED:
            return tuple(member for member in members if member.id in self.assignee_ids)
        starter_id = self.assignee_ids[0]
        order = sorted(members, key=lambda member: (member.id < starter_id, member.id))
        return (order[turn % len(order)],) if order else ()


class SkippedTemplate(BaseModel, frozen=True):
    template_id: int
    reason: str


class RecurringRun(BaseModel, frozen=True):
    today: date
    created: int
    skipped: tuple[SkippedTemplate, ...]


def household_date(instant: datetime) -> date:
    """Find the household's calendar date, in UTC+8, at a timezone-aware instant.

    Returns:
        The date, which changes at 16:00 UTC.
    """
    return instant.astimezone(_HOUSEHOLD_ZONE).date()


def template_statements(database: Database, starts_by: date) -> list[Statement]:
    """Prepare reads of the running templates and of the members who can take turns.

    Returns:
        The templates starting on or before the date, then the members, by ID.
    """
    return [
        database.prepare(
            "SELECT id, title, points, recurring.every_days, recurring.starts_on, "
            "recurring.assignment_mode, assignee_ids "
            "FROM recurring_templates AS recurring JOIN chore_templates USING (id) "
            "WHERE recurring.starts_on <= ? AND NOT stopped ORDER BY id"
        ).bind(starts_by.isoformat()),
        database.prepare(
            "SELECT id, display_name FROM users WHERE role = 'member' ORDER BY id"
        ),
    ]


async def create_due_chores(database: Database, today: date) -> RecurringRun:
    """Create the latest due instance of each recurring template, unless it exists.

    After missed runs only the latest instance is created, not one per missed date.

    Returns:
        The number of chores created, and the started templates nobody can be given.
    """
    found_templates, found_members = await database.batch(
        template_statements(database, today)
    )
    members = [Member.model_validate(row) for row in found_members["results"]]
    inserts: list[Statement] = []
    skipped: list[SkippedTemplate] = []
    for row in found_templates["results"]:
        template = Template.model_validate(row)
        turn = template.turn_on(today)
        assignees = template.assignees_on(turn, members)
        if not assignees:
            reason = f"no member can take this {template.assignment_mode} chore"
            skipped.append(SkippedTemplate(template_id=template.id, reason=reason))
            continue
        inserts.append(
            database.prepare(
                "INSERT INTO chores (template_id, title, points, assignee_id, due_on) "
                "SELECT id, title, points, ?, ? FROM chore_templates "
                "WHERE id = ? AND NOT stopped "
                "ON CONFLICT (template_id, due_on) DO NOTHING RETURNING id"
            ).bind(assignees[0].id, template.due_on(turn).isoformat(), template.id)
        )
    results = await database.batch(inserts) if inserts else []
    return RecurringRun(
        today=today,
        created=sum(len(result["results"]) for result in results),
        skipped=tuple(skipped),
    )
