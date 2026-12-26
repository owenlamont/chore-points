from datetime import date
from enum import StrEnum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import Field, StringConstraints

from chore_points.api_model import APIModel
from chore_points.identity import CurrentUser, Role
from chore_points.runtime import Database, RequestEnv, Row


class AssignmentMode(StrEnum):
    FIXED = "fixed"
    ROTATE = "rotate"


class ChoreStatus(StrEnum):
    OPEN = "open"
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"


class Member(APIModel):
    id: int
    display_name: str


class Recurrence(APIModel):
    every_days: Annotated[int, Field(ge=1, le=365)]
    assignment_mode: AssignmentMode


class NewChore(APIModel):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    points: Annotated[int, Field(ge=1, le=10_000)]
    assignee_id: int
    due_on: date
    recurrence: Recurrence | None = None


class Chore(APIModel):
    id: int
    template_id: int | None
    title: str
    points: int
    assignee_id: int
    due_on: date
    status: ChoreStatus


class Reassignment(APIModel):
    assignee_id: int


class Settings(APIModel):
    cents_per_point: Annotated[int, Field(ge=1, le=10_000)]


_NOT_A_MEMBER: Final = "Chores can only be assigned to a member"


def require_admin(user: CurrentUser) -> None:
    """Refuse members.

    Raises:
        HTTPException: 403 when the user is not an admin.
    """
    if user.role is not Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can do this")


router: Final = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


@router.get("/members")
async def list_members(env: RequestEnv) -> list[Member]:
    """List the users who can be assigned chores.

    Returns:
        Members in name order.
    """
    found = await env.DB.prepare(
        "SELECT id, display_name FROM users WHERE role = 'member' ORDER BY display_name"
    ).all()
    return [Member.model_validate(row) for row in found["results"]]


@router.get("/chores")
async def list_chores(env: RequestEnv) -> list[Chore]:
    """List every chore, whatever its status.

    Returns:
        Chores in due-date order.
    """
    found = await env.DB.prepare(
        "SELECT id, template_id, title, points, assignee_id, due_on, status "
        "FROM chores ORDER BY due_on, id"
    ).all()
    return [Chore.model_validate(row) for row in found["results"]]


@router.post("/chores", status_code=status.HTTP_201_CREATED)
async def create_chore(chore: NewChore, env: RequestEnv) -> Chore:
    """Create a one-off chore, or a recurring one along with its first instance.

    Returns:
        The chore due on the requested date.

    Raises:
        HTTPException: 422 when the assignee is not a member.
    """
    if chore.recurrence is None:
        row = await _insert_one_off(env.DB, chore)
    else:
        row = await _insert_recurring(env.DB, chore, chore.recurrence)
    if row is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NOT_A_MEMBER)
    return Chore.model_validate(row)


async def _insert_one_off(database: Database, chore: NewChore) -> Row | None:
    return (
        await database.prepare(
            "INSERT INTO chores (title, points, assignee_id, due_on) "
            "SELECT ?, ?, id, ? FROM users WHERE id = ? AND role = 'member' "
            "RETURNING id, template_id, title, points, assignee_id, due_on, status"
        )
        .bind(chore.title, chore.points, chore.due_on.isoformat(), chore.assignee_id)
        .first()
    )


async def _insert_recurring(
    database: Database, chore: NewChore, recurrence: Recurrence
) -> Row | None:
    insert_template = database.prepare(
        "INSERT INTO chore_templates "
        "(title, points, every_days, starts_on, assignment_mode, assignee_id) "
        "SELECT ?, ?, ?, ?, ?, id FROM users WHERE id = ? AND role = 'member'"
    ).bind(
        chore.title,
        chore.points,
        recurrence.every_days,
        chore.due_on.isoformat(),
        recurrence.assignment_mode.value,
        chore.assignee_id,
    )
    # Repeats the member test, or a refused template would copy an older one.
    insert_first_chore = database.prepare(
        "INSERT INTO chores (template_id, title, points, assignee_id, due_on) "
        "SELECT template.id, title, points, assignee_id, starts_on "
        "FROM chore_templates AS template JOIN users ON users.id = assignee_id "
        "WHERE assignee_id = ? AND role = 'member' "
        "ORDER BY template.id DESC LIMIT 1 "
        "RETURNING id, template_id, title, points, assignee_id, due_on, status"
    ).bind(chore.assignee_id)
    _, first_chore = await database.batch([insert_template, insert_first_chore])
    return next(iter(first_chore["results"]), None)


@router.patch("/chores/{chore_id}")
async def reassign_chore(
    chore_id: int, reassignment: Reassignment, env: RequestEnv
) -> Chore:
    """Move an open chore to another member.

    Returns:
        The chore with its new assignee.

    Raises:
        HTTPException: 404 for an unknown chore, 409 once it is no longer open, 422 when
            the assignee is not a member.
    """
    moved = (
        await env.DB.prepare(
            "UPDATE chores SET assignee_id = users.id FROM users "
            "WHERE chores.id = ? AND status = 'open' "
            "AND users.id = ? AND role = 'member' "
            "RETURNING id, template_id, title, points, assignee_id, due_on, status"
        )
        .bind(chore_id, reassignment.assignee_id)
        .first()
    )
    if moved is not None:
        return Chore.model_validate(moved)
    current = (
        await env.DB.prepare("SELECT status FROM chores WHERE id = ?")
        .bind(chore_id)
        .first()
    )
    if current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such chore")
    if current["status"] != ChoreStatus.OPEN:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only open chores can move")
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NOT_A_MEMBER)


@router.get("/settings")
async def read_settings(env: RequestEnv) -> Settings:
    """Read the household's settings.

    Returns:
        The points-to-money rate.
    """
    row = await env.DB.prepare("SELECT cents_per_point FROM settings").first()
    return Settings.model_validate(row)


@router.put("/settings")
async def update_settings(settings: Settings, env: RequestEnv) -> Settings:
    """Replace the household's settings.

    Returns:
        The settings as stored.
    """
    row = (
        await env.DB.prepare(
            "UPDATE settings SET cents_per_point = ? RETURNING cents_per_point"
        )
        .bind(settings.cents_per_point)
        .first()
    )
    return Settings.model_validate(row)
