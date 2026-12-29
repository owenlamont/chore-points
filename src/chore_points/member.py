from typing import Annotated, Final

from fastapi import APIRouter, HTTPException, status
from pydantic import Field, Json, UUID7

from chore_points.admin import CashOut
from chore_points.api_model import APIModel
from chore_points.chore_calendar import CalendarDates, HouseholdToday, read_calendar
from chore_points.chore_models import Chore, chore_sql, ChoreStatus, ScheduledChore
from chore_points.identity import CurrentUser
from chore_points.runtime import RequestEnv


class Balance(APIModel):
    earned_points: int
    redeemable_points: int
    requested_points: int
    cents_per_point: int


class NewCashOut(APIModel):
    points: Annotated[int, Field(ge=1)]


router: Final = APIRouter(prefix="/api")


class MemberChore(Chore):
    status: ChoreStatus
    credited_points: int | None
    can_submit: bool
    co_assignee_names: Json[list[str]]


class MemberScheduledChore(ScheduledChore):
    co_assignee_names: tuple[str, ...]


class MemberCalendar(APIModel):
    chores: list[MemberChore]
    scheduled: list[MemberScheduledChore]


_MEMBER_CHORES: Final = (
    "SELECT id, uuid, template_id, title, points, due_on, status, settled, "
    "credited_points, can_submit, co_assignee_names FROM member_chore_details_with_uuid"
)


@router.get("/chores")
async def list_own_chores(user: CurrentUser, env: RequestEnv) -> list[MemberChore]:
    """List the signed-in member's assignments.

    Returns:
        The member's assignments in due-date order.
    """
    found = (
        await env.DB.prepare(
            _MEMBER_CHORES + " WHERE member_id = ? ORDER BY due_on, id"
        )
        .bind(user.id)
        .all()
    )
    return [MemberChore.model_validate(row) for row in found["results"]]


@router.get("/calendar")
async def show_own_calendar(
    dates: CalendarDates, today: HouseholdToday, user: CurrentUser, env: RequestEnv
) -> MemberCalendar:
    """Show the signed-in member's chores due on the dates, created or still to come.

    Returns:
        Both lists in due-date order.
    """
    chores = env.DB.prepare(
        _MEMBER_CHORES
        + " WHERE member_id = ? AND due_on BETWEEN ? AND ? ORDER BY due_on, id"
    ).bind(user.id, dates.first.isoformat(), dates.last.isoformat())
    calendar = await read_calendar(env.DB, chores, dates=dates, today=today)
    return MemberCalendar(
        chores=[MemberChore.model_validate(row) for row in calendar.chores],
        scheduled=[
            MemberScheduledChore(
                template_id=turn.template.id,
                title=turn.template.title,
                points=turn.template.points,
                due_on=turn.due_on,
                co_assignee_names=tuple(
                    sorted(
                        assignee.display_name
                        for assignee in turn.assignees
                        if assignee.id != user.id
                    )
                ),
            )
            for turn in calendar.upcoming
            if user.id in {assignee.id for assignee in turn.assignees}
        ],
    )


@router.post("/chores/{chore_id}/submit")
async def submit_chore(
    chore_id: int | UUID7, user: CurrentUser, env: RequestEnv
) -> MemberChore:
    """Hand in the signed-in member's own assignment.

    Returns:
        The submitted assignment.

    Raises:
        HTTPException: 404 for an unknown or unassigned chore, 409 when ineligible.
    """
    database = env.DB
    submitted, found = await database.batch(
        [
            database.prepare(chore_sql("submit_claim")).bind(str(chore_id), user.id),
            database.prepare(
                _MEMBER_CHORES + " WHERE (id = ?1 OR uuid = ?1) AND member_id = ?2"
            ).bind(str(chore_id), user.id),
        ]
    )
    if not found["results"]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such chore")
    if not submitted["results"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "This chore can't be handed in")
    return MemberChore.model_validate(found["results"][0])


@router.get("/balance")
async def read_balance(user: CurrentUser, env: RequestEnv) -> Balance:
    """Add up the signed-in user's points.

    Returns:
        Points ever earned, those free to cash in, those in unpaid cash-outs, and
        today's rate.
    """
    row = (
        await env.DB.prepare(
            "SELECT earned_points, points - requested_points AS redeemable_points, "
            "requested_points, cents_per_point "
            "FROM balances CROSS JOIN settings WHERE member_id = ?"
        )
        .bind(user.id)
        .first()
    )
    return Balance.model_validate(row)


@router.get("/cash-outs")
async def list_own_cash_outs(user: CurrentUser, env: RequestEnv) -> list[CashOut]:
    """List the signed-in user's cash-outs.

    Returns:
        Cash-outs, newest first.
    """
    found = (
        await env.DB.prepare(
            "SELECT id, points, cents_per_point, paid "
            "FROM cash_out_requests WHERE member_id = ? ORDER BY id DESC"
        )
        .bind(user.id)
        .all()
    )
    return [CashOut.model_validate(row) for row in found["results"]]


@router.post("/cash-outs", status_code=status.HTTP_201_CREATED)
async def request_cash_out(
    cash_out: NewCashOut, user: CurrentUser, env: RequestEnv
) -> CashOut:
    """Ask to be paid for points, at today's rate.

    Returns:
        The unpaid cash-out.

    Raises:
        HTTPException: 409 when the user has fewer unclaimed points than that.
    """
    row = (
        await env.DB.prepare(
            "INSERT INTO cash_outs (member_id, points, cents_per_point) "
            "SELECT member_id, ?, cents_per_point FROM balances CROSS JOIN settings "
            "WHERE member_id = ? AND points - requested_points >= ? "
            "RETURNING id, points, cents_per_point, 0 AS paid"
        )
        .bind(cash_out.points, user.id, cash_out.points)
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You don't have that many points")
    return CashOut.model_validate(row)
