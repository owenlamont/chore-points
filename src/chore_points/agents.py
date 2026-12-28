from time import time
from typing import Annotated, Final, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from chore_points.admin import require_admin
from chore_points.agent_sessions import CodeRequest, issue_code, mcp_url
from chore_points.api_model import APIModel
from chore_points.identity import CurrentUser
from chore_points.oauth_client import OAuthClient
from chore_points.request_guards import request_origin
from chore_points.runtime import RequestEnv


class AuthorizationRequest(BaseModel, frozen=True, extra="ignore"):
    """The query an agent opened `/connect` with, named as OAuth names it."""

    response_type: Literal["code"]
    client_id: str
    redirect_uri: str
    code_challenge: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]
    code_challenge_method: Literal["S256"]
    state: str | None = None
    resource: str | None = None


class ConsentDetails(APIModel):
    client_name: str
    redirect_uri: str
    cancel_url: str


class Approval(APIModel):
    redirect_url: str


class Agent(APIModel):
    id: int
    name: str
    signed_in_at: int
    expires_at: int


class _SessionRow(BaseModel):
    id: int
    client_id: str
    created_at: int
    expires_at: int

    def agent(self) -> Agent:
        return Agent(
            id=self.id,
            name=OAuthClient.from_client_id(self.client_id).client_name,
            signed_in_at=self.created_at,
            expires_at=self.expires_at,
        )


router: Final = APIRouter(
    prefix="/api/admin/agents", dependencies=[Depends(require_admin)]
)


def _checked_client(wanted: AuthorizationRequest, request: Request) -> OAuthClient:
    try:
        client = OAuthClient.from_client_id(wanted.client_id)
    except ValueError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown client") from error
    if not client.may_redirect_to(wanted.redirect_uri):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Redirect refused")
    if wanted.resource not in {None, mcp_url(request)}:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown resource")
    return client


def _response_url(
    wanted: AuthorizationRequest, request: Request, answer: dict[str, str]
) -> str:
    state = {} if wanted.state is None else {"state": wanted.state}
    query = urlencode(answer | state | {"iss": request_origin(request)})
    return f"{wanted.redirect_uri}?{query}"


@router.post("/preview")
def preview_request(wanted: AuthorizationRequest, request: Request) -> ConsentDetails:
    """Check an authorization request and describe it for the consent page.

    Returns:
        What to show the admin, and where Cancel goes.
    """
    client = _checked_client(wanted, request)
    return ConsentDetails(
        client_name=client.client_name,
        redirect_uri=wanted.redirect_uri,
        cancel_url=_response_url(wanted, request, {"error": "access_denied"}),
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def approve_request(
    wanted: AuthorizationRequest, request: Request, user: CurrentUser, env: RequestEnv
) -> Approval:
    """Grant an agent a single-use code for the signed-in admin.

    Returns:
        The agent's redirect URL, carrying the code.
    """
    _checked_client(wanted, request)
    code = await issue_code(
        env.DB,
        user,
        CodeRequest(
            client_id=wanted.client_id,
            redirect_uri=wanted.redirect_uri,
            code_challenge=wanted.code_challenge,
            resource=mcp_url(request),
        ),
    )
    return Approval(redirect_url=_response_url(wanted, request, {"code": code}))


@router.get("")
async def list_agents(user: CurrentUser, env: RequestEnv) -> list[Agent]:
    """List the signed-in admin's connected agents.

    Returns:
        Live sessions in sign-in order.
    """
    found = (
        await env.DB.prepare(
            "SELECT id, client_id, created_at, expires_at FROM agent_sessions "
            "WHERE admin_id = ? AND expires_at > ? ORDER BY id"
        )
        .bind(user.id, int(time()))
        .all()
    )
    return [_SessionRow.model_validate(row).agent() for row in found["results"]]


@router.delete("/{agent_id}")
async def disconnect_agent(agent_id: int, user: CurrentUser, env: RequestEnv) -> Agent:
    """End a session belonging to the signed-in admin.

    Returns:
        The disconnected agent.

    Raises:
        HTTPException: 404 when the admin has no agent with this ID.
    """
    row = (
        await env.DB.prepare(
            "DELETE FROM agent_sessions WHERE id = ? AND admin_id = ? "
            "RETURNING id, client_id, created_at, expires_at"
        )
        .bind(agent_id, user.id)
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such agent")
    return _SessionRow.model_validate(row).agent()
