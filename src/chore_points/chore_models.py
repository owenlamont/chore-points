from datetime import date
from enum import StrEnum
from pathlib import Path

from pydantic import UUID7

from chore_points.api_model import APIModel


class ChoreStatus(StrEnum):
    OPEN = "open"
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class AssignmentMode(StrEnum):
    FIXED = "fixed"
    ROTATE = "rotate"


class Member(APIModel):
    id: int
    display_name: str


class Chore(APIModel):
    id: int
    uuid: UUID7
    template_id: int | None
    title: str
    points: int
    due_on: date
    settled: bool


class ScheduledChore(APIModel):
    """A turn of a recurring chore that the daily run has yet to create."""

    template_id: int
    title: str
    points: int
    due_on: date


def chore_sql(name: str) -> str:
    """Read a chore statement bundled with the Worker.

    Returns:
        The SQL text to prepare.
    """
    return (Path(__file__).parent / "sql" / f"{name}.sql").read_text(encoding="utf-8")
