from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import Field, field_validator, Json, model_validator, StringConstraints
from pydantic_core import to_json

from chore_points.api_model import APIModel
from chore_points.chore_models import Chore, chore_sql, ChoreStatus
from chore_points.identity import CurrentUser, Role
from chore_points.runtime import Database, RequestEnv, Row, Statement


class AssignmentMode(StrEnum):
    FIXED = "fixed"
    ROTATE = "rotate"


class Member(APIModel):
    id: int
    display_name: str


class Recurrence(APIModel):
    every_days: Annotated[int, Field(ge=1, le=365)]
    assignment_mode: AssignmentMode


class Reassignment(APIModel):
    assignee_ids: Annotated[list[int], Field(min_length=1)]

    @field_validator("assignee_ids")
    @classmethod
    def _distinct_assignees(cls, ids: list[int]) -> list[int]:
        if len(set(ids)) != len(ids):
            raise ValueError("Choose distinct assignees")
        return ids


class NewChore(Reassignment):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    points: Annotated[int, Field(ge=1, le=10_000)]
    due_on: date
    recurrence: Recurrence | None = None

    @model_validator(mode="after")
    def _one_rotation_starter(self) -> NewChore:
        if (
            self.recurrence is not None
            and self.recurrence.assignment_mode is AssignmentMode.ROTATE
            and len(self.assignee_ids) != 1
        ):
            raise ValueError("Rotation needs exactly one starting member")
        return self


class Assignment(Member):
    status: ChoreStatus
    credited_points: int | None


class AdminChore(Chore):
    assignments: Json[list[Assignment]]
    can_reassign: bool


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class CashOut(APIModel):
    id: int
    points: int
    cents_per_point: int
    paid: bool


class MemberCashOut(CashOut):
    member_name: str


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
async def list_chores(env: RequestEnv) -> list[AdminChore]:
    """List all chores with each assignment.

    Returns:
        Chores in due-date order.
    """
    found = await env.DB.prepare(
        "SELECT * FROM admin_chore_details ORDER BY due_on, id"
    ).all()
    return [AdminChore.model_validate(row) for row in found["results"]]


@router.post("/chores", status_code=status.HTTP_201_CREATED)
async def create_chore(chore: NewChore, env: RequestEnv) -> AdminChore:
    """Create a chore and, when requested, its recurring template.

    Returns:
        The first instance with its assignments.

    Raises:
        HTTPException: 422 when an assignee is not a member.
    """
    ids = to_json(chore.assignee_ids).decode()
    values = (chore.title, chore.points, ids, chore.due_on.isoformat())
    database = env.DB
    if chore.recurrence is None:
        writes = [
            database.prepare(chore_sql("create_chore")).bind(*values),
            database.prepare(chore_sql("add_chore_assignees")).bind(ids),
        ]
    else:
        writes = [
            database.prepare(chore_sql("create_template")).bind(
                *values,
                chore.recurrence.every_days,
                chore.recurrence.assignment_mode.value,
            ),
            database.prepare(chore_sql("add_template_assignees")).bind(ids),
            database.prepare(chore_sql("first_instance")).bind(ids),
        ]
    read = database.prepare(
        "SELECT * FROM admin_chore_details WHERE id = last_insert_rowid()"
    )
    inserted, *_, found = await database.batch([*writes, read])
    if not inserted["results"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NOT_A_MEMBER)
    return AdminChore.model_validate(found["results"][0])


@router.patch("/chores/{chore_id}")
async def reassign_chore(
    chore_id: int, reassignment: Reassignment, env: RequestEnv
) -> AdminChore:
    """Replace every assignee before the first claim.

    Returns:
        The chore with its replacement assignments.

    Raises:
        HTTPException: 404 for an unknown chore, 409 after a claim or expiry,
            422 when an assignee is not a member.
    """
    ids = to_json(reassignment.assignee_ids).decode()
    database = env.DB
    cleared, _, found = await database.batch(
        [
            database.prepare(chore_sql("clear_assignees")).bind(chore_id, ids),
            database.prepare(chore_sql("replace_assignees")).bind(chore_id, ids),
            _admin_chore(database, chore_id),
        ]
    )
    current = _known_chore(found["results"])
    if cleared["results"]:
        return current
    if not current.can_reassign:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only open chores can move")
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NOT_A_MEMBER)


@router.post("/chores/{chore_id}/claims/{member_id}/{decision}")
async def decide_claim(
    chore_id: int, member_id: int, decision: Decision, env: RequestEnv
) -> AdminChore:
    """Decide one pending claim and settle the chore if ready.

    Returns:
        The chore and every current assignment state.

    Raises:
        HTTPException: 404 for an unknown claim or 409 when it is no longer pending.
    """
    outcome = _DECISION_OUTCOMES[decision]
    database = env.DB
    decided, found = await database.batch(
        [
            database.prepare(chore_sql("decide_claim")).bind(
                outcome.value, chore_id, member_id
            ),
            _admin_chore(database, chore_id),
        ]
    )
    current = _known_chore(found["results"])
    if decided["results"]:
        return current
    if member_id not in {assignment.id for assignment in current.assignments}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such assignment")
    raise HTTPException(status.HTTP_409_CONFLICT, "This claim isn't awaiting approval")


_DECISION_OUTCOMES: Final = {
    Decision.APPROVE: ChoreStatus.APPROVED,
    Decision.REJECT: ChoreStatus.REJECTED,
}


def _admin_chore(database: Database, chore_id: int) -> Statement:
    return database.prepare("SELECT * FROM admin_chore_details WHERE id = ?").bind(
        chore_id
    )


def _known_chore(rows: list[Row]) -> AdminChore:
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such chore")
    return AdminChore.model_validate(rows[0])


@router.get("/cash-outs")
async def list_cash_outs(env: RequestEnv) -> list[MemberCashOut]:
    """List every member's cash-outs.

    Returns:
        Unpaid cash-outs first, then newest first.
    """
    found = await env.DB.prepare(
        "SELECT request.id, points, cents_per_point, paid, display_name AS member_name "
        "FROM cash_out_requests AS request JOIN users ON users.id = member_id "
        "ORDER BY paid, request.id DESC"
    ).all()
    return [MemberCashOut.model_validate(row) for row in found["results"]]


@router.post("/cash-outs/{cash_out_id}/pay")
async def pay_cash_out(cash_out_id: int, env: RequestEnv) -> MemberCashOut:
    """Record that a cash-out was paid, debiting its points.

    Returns:
        The paid cash-out.

    Raises:
        HTTPException: 404 for an unknown cash-out, 409 when it was already paid.
    """
    debit = env.DB.prepare(
        "INSERT INTO ledger_entries (member_id, points, cash_out_id) "
        "SELECT member_id, -points, id FROM cash_outs WHERE id = ? "
        "ON CONFLICT (cash_out_id) DO NOTHING RETURNING id"
    ).bind(cash_out_id)
    read_back = env.DB.prepare(
        "SELECT request.id, points, cents_per_point, paid, display_name AS member_name "
        "FROM cash_out_requests AS request JOIN users ON users.id = member_id "
        "WHERE request.id = ?"
    ).bind(cash_out_id)
    debited, found = await env.DB.batch([debit, read_back])
    if not found["results"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such cash-out")
    if not debited["results"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "This cash-out is already paid")
    return MemberCashOut.model_validate(found["results"][0])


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
