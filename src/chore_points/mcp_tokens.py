from hashlib import sha256
import re
from secrets import token_urlsafe
from time import time
from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import StringConstraints

from chore_points.admin import require_admin
from chore_points.api_model import APIModel
from chore_points.identity import CurrentUser, User
from chore_points.runtime import RequestEnv


class TokenName(APIModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


class TokenInfo(TokenName):
    id: int
    expires_at: int


class IssuedToken(TokenInfo):
    token: str


_PREFIX: Final = "chore_pat_"
_TOKEN_FORMAT: Final = re.compile(rf"{_PREFIX}[A-Za-z0-9_-]{{43}}")
_LIFETIME_SECONDS: Final = 365 * 24 * 60 * 60
router: Final = APIRouter(
    prefix="/api/admin/mcp-tokens", dependencies=[Depends(require_admin)]
)


def _digest(token: str) -> str:
    return sha256(token.encode("ascii")).hexdigest()


@router.post("", status_code=status.HTTP_201_CREATED)
async def issue_token(
    name: TokenName, user: CurrentUser, env: RequestEnv
) -> IssuedToken:
    """Mint an MCP credential for the signed-in admin.

    Returns:
        Token metadata and its only plaintext copy.
    """
    token = _PREFIX + token_urlsafe(32)
    now = int(time())
    row = (
        await env.DB.prepare(
            "INSERT INTO mcp_tokens (admin_id, name, digest, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?) RETURNING id, name, expires_at"
        )
        .bind(user.id, name.name, _digest(token), now, now + _LIFETIME_SECONDS)
        .first()
    )
    info = TokenInfo.model_validate(row)
    return IssuedToken(
        id=info.id, name=info.name, expires_at=info.expires_at, token=token
    )


@router.get("")
async def list_tokens(user: CurrentUser, env: RequestEnv) -> list[TokenInfo]:
    """List the signed-in admin's tokens.

    Returns:
        Token metadata in creation order.
    """
    found = (
        await env.DB.prepare(
            "SELECT id, name, expires_at FROM mcp_tokens WHERE admin_id = ? ORDER BY id"
        )
        .bind(user.id)
        .all()
    )
    return [TokenInfo.model_validate(row) for row in found["results"]]


@router.delete("/{token_id}")
async def revoke_token(token_id: int, user: CurrentUser, env: RequestEnv) -> TokenInfo:
    """Revoke a token owned by the signed-in admin.

    Returns:
        The revoked token's metadata.

    Raises:
        HTTPException: 404 when the admin has no token with this ID.
    """
    row = (
        await env.DB.prepare(
            "DELETE FROM mcp_tokens WHERE id = ? AND admin_id = ? "
            "RETURNING id, name, expires_at"
        )
        .bind(token_id, user.id)
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such token")
    return TokenInfo.model_validate(row)


async def token_admin(request: Request, env: RequestEnv) -> User:
    """Resolve an active MCP token to its current admin.

    Returns:
        The token owner's current user record.

    Raises:
        HTTPException: 401 when the token does not grant admin access.
    """
    headers = request.headers.getlist("authorization")
    if len(headers) == 1:
        scheme, _, token = headers[0].partition(" ")
        if scheme.lower() == "bearer" and _TOKEN_FORMAT.fullmatch(token):
            row = (
                await env.DB.prepare(
                    "SELECT users.id, users.display_name, users.role FROM mcp_tokens "
                    "JOIN users ON users.id = mcp_tokens.admin_id "
                    "WHERE digest = ? AND expires_at > ? AND users.role = 'admin'"
                )
                .bind(_digest(token), int(time()))
                .first()
            )
            if row is not None:
                return User.model_validate(row)
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "A valid MCP token is required",
        headers={"WWW-Authenticate": "Bearer"},
    )
