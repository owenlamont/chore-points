from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Final

from pydantic import BaseModel, Json

from chore_points.admin import AssignmentMode, Member
from chore_points.runtime import Database, Statement


_HOUSEHOLD_ZONE: Final = timezone(timedelta(hours=8))


class Template(BaseModel, frozen=True):
    id: int
    every_days: int
    starts_on: date
    assignment_mode: AssignmentMode
    assignee_ids: Json[list[int]]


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


async def create_due_chores(database: Database, today: date) -> RecurringRun:
    """Create the latest due instance of each recurring template, unless it exists.

    After missed runs only the latest instance is created, not one per missed date.

    Returns:
        The number of chores created, and the started templates nobody can be given.
    """
    found_templates, found_members = await database.batch(
        [
            database.prepare(
                "SELECT id, every_days, starts_on, assignment_mode, assignee_ids "
                "FROM recurring_templates WHERE starts_on <= ? AND id IN "
                "(SELECT id FROM chore_templates WHERE NOT stopped) ORDER BY id"
            ).bind(today.isoformat()),
            database.prepare(
                "SELECT id, display_name FROM users WHERE role = 'member'"
            ),
        ]
    )
    member_ids = [Member.model_validate(row).id for row in found_members["results"]]
    inserts: list[Statement] = []
    skipped: list[SkippedTemplate] = []
    for row in found_templates["results"]:
        template = Template.model_validate(row)
        turn = (today - template.starts_on).days // template.every_days
        candidates = _candidates(template, member_ids)
        if not candidates:
            reason = f"no member can take this {template.assignment_mode} chore"
            skipped.append(SkippedTemplate(template_id=template.id, reason=reason))
            continue
        due_on = template.starts_on + timedelta(days=turn * template.every_days)
        inserts.append(
            database.prepare(
                "INSERT INTO chores (template_id, title, points, assignee_id, due_on) "
                "SELECT id, title, points, ?, ? FROM chore_templates "
                "WHERE id = ? AND NOT stopped "
                "ON CONFLICT (template_id, due_on) DO NOTHING RETURNING id"
            ).bind(candidates[turn % len(candidates)], due_on.isoformat(), template.id)
        )
    results = await database.batch(inserts) if inserts else []
    return RecurringRun(
        today=today,
        created=sum(len(result["results"]) for result in results),
        skipped=tuple(skipped),
    )


def _candidates(template: Template, member_ids: Sequence[int]) -> list[int]:
    first = template.assignee_ids[0]
    if template.assignment_mode is AssignmentMode.FIXED:
        return [
            member_id for member_id in template.assignee_ids if member_id in member_ids
        ]
    return sorted(member_ids, key=lambda member_id: (member_id < first, member_id))
