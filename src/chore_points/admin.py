from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import (
    Field,
    field_validator,
    Json,
    model_validator,
    StringConstraints,
    UUID7,
)
from pydantic_core import to_json

from chore_points.api_model import APIModel
from chore_points.chore_calendar import CalendarDates, HouseholdToday, read_calendar
from chore_points.chore_models import (
    AssignmentMode,
    Chore,
    chore_sql,
    ChoreStatus,
    Member,
    ScheduledChore,
)
from chore_points.identity import CurrentUser, Role
from chore_points.runtime import Database, QueryResult, RequestEnv, Row, Statement


class Recurrence(APIModel):
    every_days: Annotated[int, Field(ge=1, le=365)]
    assignment_mode: AssignmentMode


type AssigneeIds = Annotated[list[int], Field(min_length=1)]
type ChoreTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
type ChorePoints = Annotated[int, Field(ge=1, le=10_000)]


class NewChore(APIModel):
    assignee_ids: AssigneeIds
    title: ChoreTitle
    points: ChorePoints
    due_on: date
    recurrence: Recurrence | None = None

    @field_validator("assignee_ids")
    @classmethod
    def _distinct_assignees(cls, ids: list[int]) -> list[int]:
        return _distinct_assignees(ids)

    @model_validator(mode="after")
    def _one_rotation_starter(self) -> NewChore:
        if (
            self.recurrence is not None
            and self.recurrence.assignment_mode is AssignmentMode.ROTATE
            and len(self.assignee_ids) != 1
        ):
            raise ValueError("Rotation needs exactly one starting member")
        return self


def _distinct_assignees(ids: list[int]) -> list[int]:
    if len(set(ids)) != len(ids):
        raise ValueError("Choose distinct assignees")
    return ids


class ChoreScope(StrEnum):
    THIS = "this"
    FUTURE = "future"


class DeleteScope(APIModel):
    scope: ChoreScope = ChoreScope.THIS


class DeletedChores(APIModel):
    ids: tuple[int, ...]


class ChoreEdit(DeleteScope):
    assignee_ids: AssigneeIds | None = None
    title: ChoreTitle | None = None
    points: ChorePoints | None = None
    due_on: date | None = None

    @model_validator(mode="after")
    def _validate_edit(self) -> ChoreEdit:
        values = self.model_dump(
            exclude_unset=True, include={"assignee_ids", "title", "points", "due_on"}
        )
        if not values or None in values.values():
            raise ValueError("Supply at least one edit and omit unchanged fields")
        if self.assignee_ids is not None:
            _distinct_assignees(self.assignee_ids)
        return self


class Assignment(Member):
    status: ChoreStatus
    credited_points: int | None


class AdminChore(Chore):
    assignments: Json[list[Assignment]]
    can_reassign: bool
    can_edit: bool
    assignment_mode: AssignmentMode | None


class AdminScheduledChore(ScheduledChore):
    assignees: tuple[Member, ...]


class AdminCalendar(APIModel):
    chores: list[AdminChore]
    scheduled: list[AdminScheduledChore]


@dataclass(frozen=True, slots=True, kw_only=True)
class ChoreOperation[Result]:
    statements: list[Statement]
    finish: Callable[[list[QueryResult]], Result]

    async def run(self, database: Database) -> Result:
        """Execute a single operation in its own transaction.

        Returns:
            The operation's decoded result.
        """
        return self.finish(await database.batch(self.statements))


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
async def list_chores(
    env: RequestEnv, claim_status: ChoreStatus | None = None
) -> list[AdminChore]:
    """List all chores with each assignment.

    Returns:
        Chores in due-date order.
    """
    found = (
        await env.DB.prepare(
            "SELECT * FROM admin_chore_details_with_uuid AS chore "
            "WHERE ?1 IS NULL OR EXISTS ("
            "SELECT 1 FROM assignment_states WHERE chore_id = chore.id "
            "AND status = ?1) ORDER BY due_on, id"
        )
        .bind(claim_status)
        .all()
    )
    return [AdminChore.model_validate(row) for row in found["results"]]


@router.get("/calendar")
async def show_calendar(
    dates: CalendarDates, today: HouseholdToday, env: RequestEnv
) -> AdminCalendar:
    """Show every chore due on the dates, and the recurring ones not yet created.

    Returns:
        Both lists in due-date order.
    """
    chores = env.DB.prepare(
        "SELECT * FROM admin_chore_details_with_uuid WHERE due_on BETWEEN ? AND ? "
        "ORDER BY due_on, id"
    ).bind(dates.first.isoformat(), dates.last.isoformat())
    calendar = await read_calendar(env.DB, chores, dates=dates, today=today)
    return AdminCalendar(
        chores=[AdminChore.model_validate(row) for row in calendar.chores],
        scheduled=[
            AdminScheduledChore(
                template_id=turn.template.id,
                title=turn.template.title,
                points=turn.template.points,
                due_on=turn.due_on,
                assignees=turn.assignees,
            )
            for turn in calendar.upcoming
        ],
    )


@router.post("/chores", status_code=status.HTTP_201_CREATED)
async def create_chore(chore: NewChore, env: RequestEnv) -> AdminChore:
    """Create a chore and, when requested, its recurring template.

    Returns:
        The first instance with its assignments.
    """
    return await prepare_create_chore(chore, env.DB).run(env.DB)


def prepare_create_chore(
    chore: NewChore, database: Database
) -> ChoreOperation[AdminChore]:
    """Prepare the insert and read in the order required by SQLite row IDs.

    Returns:
        An operation that yields the first instance or refuses an invalid assignee.
    """
    ids = to_json(chore.assignee_ids).decode()
    values = (chore.title, chore.points, ids, chore.due_on.isoformat())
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
        "SELECT * FROM admin_chore_details_with_uuid "
        "WHERE id = (SELECT id FROM chores WHERE rowid = last_insert_rowid())"
    )
    return ChoreOperation(statements=[*writes, read], finish=_created_chore)


def _created_chore(results: list[QueryResult]) -> AdminChore:
    inserted, *_, found = results
    if not inserted["results"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NOT_A_MEMBER)
    return AdminChore.model_validate(found["results"][0])


@router.patch("/chores/{chore_id}")
async def edit_chore(
    chore_id: int | UUID7, edit: ChoreEdit, env: RequestEnv
) -> AdminChore:
    """Edit a chore before settlement or expiry.

    Returns:
        The updated chore and assignments.
    """
    return await prepare_edit_chore(chore_id=chore_id, edit=edit, database=env.DB).run(
        env.DB
    )


def prepare_edit_chore(
    *, chore_id: int | UUID7, edit: ChoreEdit, database: Database
) -> ChoreOperation[AdminChore]:
    """Prepare an edit whose eligibility is checked inside the transaction.

    Returns:
        An operation that yields the edited chore or reports why the edit was refused.
    """
    ids = to_json(edit.assignee_ids or []).decode()
    future = edit.scope is ChoreScope.FUTURE
    values = (
        str(chore_id),
        edit.title,
        edit.points,
        edit.due_on.isoformat() if edit.due_on else None,
        ids,
        int(future),
    )
    guard = chore_sql("editable_chore")
    writes = [database.prepare(guard + chore_sql("edit_chore")).bind(*values)]
    if future:
        writes += [
            database.prepare(guard + chore_sql(name)).bind(*values)
            for name in (
                "edit_template",
                "clear_template_assignees",
                "replace_template_assignees",
            )
        ]
    if edit.assignee_ids is not None:
        writes.extend(
            [
                database.prepare(guard + chore_sql("clear_assignees")).bind(*values),
                database.prepare(chore_sql("replace_assignees")).bind(
                    str(chore_id), ids
                ),
            ]
        )
    return ChoreOperation(
        statements=[*writes, _admin_chore(database, chore_id)],
        finish=lambda results: _edited_chore(results, edit),
    )


def _edited_chore(results: list[QueryResult], edit: ChoreEdit) -> AdminChore:
    edited, *_, found = results
    current = _known_chore(found["results"])
    if edited["results"]:
        return current
    _check_scope(current, edit.scope)
    if (
        edit.scope is ChoreScope.FUTURE
        and edit.assignee_ids is not None
        and current.assignment_mode is AssignmentMode.ROTATE
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Future rotation assignees cannot change",
        )
    if not current.can_edit or (
        edit.assignee_ids is not None and not current.can_reassign
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The chore or its assignees can no longer be edited",
        )
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _NOT_A_MEMBER)


def _check_scope(chore: AdminChore, scope: ChoreScope) -> None:
    """Validate whether the requested scope applies.

    Raises:
        HTTPException: 422 when a one-off chore is given future scope.
    """
    if scope is ChoreScope.FUTURE and chore.template_id is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Only recurring chores have future instances",
        )


@router.delete("/chores/{chore_id}")
async def delete_chore(
    chore_id: int | UUID7, env: RequestEnv, options: DeleteScope | None = None
) -> DeletedChores:
    """Hide one chore, or stop its series and hide every instance from it onwards.

    Returns:
        The IDs of the deleted chores.
    """
    return await prepare_delete_chore(
        chore_id=chore_id, scope=(options or DeleteScope()).scope, database=env.DB
    ).run(env.DB)


def prepare_delete_chore(
    *, chore_id: int | UUID7, scope: ChoreScope, database: Database
) -> ChoreOperation[DeletedChores]:
    """Prepare a soft deletion and capture the chore before it is hidden.

    Returns:
        An operation that yields the IDs hidden by the requested scope.
    """
    future = scope is ChoreScope.FUTURE
    statements = [_admin_chore(database, chore_id)]
    if future:
        statements.append(
            database.prepare(
                "UPDATE chore_templates SET stopped = 1 WHERE id = "
                "(SELECT template_id FROM chores WHERE (id = ?1 OR uuid = ?1) "
                "AND NOT deleted)"
            ).bind(str(chore_id))
        )
    statements.append(
        database.prepare(chore_sql("delete_chores")).bind(str(chore_id), int(future))
    )
    return ChoreOperation(
        statements=statements, finish=lambda results: _deleted_chores(results, scope)
    )


def _deleted_chores(results: list[QueryResult], scope: ChoreScope) -> DeletedChores:
    found, *_, deleted = results
    _check_scope(_known_chore(found["results"]), scope)
    return DeletedChores.model_validate(
        {"ids": [row["id"] for row in deleted["results"]]}
    )


@router.post("/chores/{chore_id}/claims/{member_id}/{decision}")
async def decide_claim(
    chore_id: int | UUID7, member_id: int, decision: Decision, env: RequestEnv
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
                outcome.value, str(chore_id), member_id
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


def _admin_chore(database: Database, chore_id: int | UUID7) -> Statement:
    return database.prepare(
        "SELECT * FROM admin_chore_details_with_uuid WHERE id = ?1 OR uuid = ?1"
    ).bind(str(chore_id))


def prepare_read_chore(
    chore_id: int | UUID7, database: Database
) -> ChoreOperation[AdminChore]:
    """Prepare a lookup that treats deleted chores as missing.

    Returns:
        An operation that yields the visible chore with its assignments.
    """
    return ChoreOperation(
        statements=[_admin_chore(database, chore_id)],
        finish=lambda results: _known_chore(results[0]["results"]),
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
