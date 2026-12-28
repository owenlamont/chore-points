from datetime import date
from enum import StrEnum
from pathlib import Path

from chore_points.api_model import APIModel


class ChoreStatus(StrEnum):
    OPEN = "open"
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class Chore(APIModel):
    id: int
    template_id: int | None
    title: str
    points: int
    due_on: date
    settled: bool


def chore_sql(name: str) -> str:
    """Read a chore statement bundled with the Worker.

    Returns:
        The SQL text to prepare.
    """
    return (Path(__file__).parent / "sql" / f"{name}.sql").read_text(encoding="utf-8")
