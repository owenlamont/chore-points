from typing import Annotated, Final

from fastapi import APIRouter, HTTPException, status
from pydantic import Field

from chore_points.admin import CashOut, Chore
from chore_points.api_model import APIModel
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


@router.get("/chores")
async def list_own_chores(user: CurrentUser, env: RequestEnv) -> list[Chore]:
    """List the signed-in user's chores, whatever their status.

    Returns:
        Chores in due-date order.
    """
    found = (
        await env.DB.prepare(
            "SELECT id, template_id, title, points, assignee_id, due_on, status "
            "FROM chore_states WHERE assignee_id = ? ORDER BY due_on, id"
        )
        .bind(user.id)
        .all()
    )
    return [Chore.model_validate(row) for row in found["results"]]


@router.post("/chores/{chore_id}/submit")
async def submit_chore(chore_id: int, user: CurrentUser, env: RequestEnv) -> Chore:
    """Hand in one of the signed-in user's chores, including one sent back earlier.

    Returns:
        The chore, now waiting for approval.

    Raises:
        HTTPException: 404 for an unknown chore or someone else's, 409 when it is
            already submitted or approved, or has expired.
    """
    submitted = (
        await env.DB.prepare(
            "UPDATE chores SET status = 'submitted' "
            "WHERE id = (SELECT id FROM chore_states "
            "WHERE id = ? AND assignee_id = ? AND status IN ('open', 'rejected')) "
            "RETURNING id, template_id, title, points, assignee_id, due_on, status"
        )
        .bind(chore_id, user.id)
        .first()
    )
    if submitted is not None:
        return Chore.model_validate(submitted)
    own_chore = (
        await env.DB.prepare("SELECT id FROM chores WHERE id = ? AND assignee_id = ?")
        .bind(chore_id, user.id)
        .first()
    )
    if own_chore is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such chore")
    raise HTTPException(status.HTTP_409_CONFLICT, "This chore can't be handed in")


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
