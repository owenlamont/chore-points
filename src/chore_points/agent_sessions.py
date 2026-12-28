from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
import hmac
import re
from secrets import token_urlsafe
from time import time
from typing import Final

from fastapi import HTTPException, Request, status
from pydantic import BaseModel

from chore_points.chore_models import chore_sql
from chore_points.identity import User
from chore_points.request_guards import request_origin
from chore_points.runtime import Database, RequestEnv


MCP_PATH: Final = "/api/mcp"
RESOURCE_METADATA_PATH: Final = f"/.well-known/oauth-protected-resource{MCP_PATH}"
_CODE_SECONDS: Final = 60
_ACCESS_SECONDS: Final = 60 * 60
_SESSION_SECONDS: Final = 14 * 24 * 60 * 60
_REUSE_GRACE_SECONDS: Final = 60
_ACCESS_PREFIX: Final = "chore_access_"
_ACCESS_FORMAT: Final = re.compile(rf"{_ACCESS_PREFIX}[A-Za-z0-9_-]{{43}}")
_REFRESH_PREFIX: Final = "chore_refresh_"
_REFRESH_FORMAT: Final = re.compile(
    rf"{_REFRESH_PREFIX}(?P<family>[A-Za-z0-9_-]{{43}})\.(?P<secret>[A-Za-z0-9_-]{{43}})"
)


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeRequest:
    client_id: str
    redirect_uri: str
    code_challenge: str
    resource: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_in_seconds: int


class _CodeOwner(BaseModel):
    admin_id: int


class _Rotation(BaseModel):
    rotation_salt: str
    access_expires_at: int


def mcp_url(request: Request) -> str:
    """Name this server's MCP endpoint, the only resource tokens are issued for.

    Returns:
        The absolute URL.
    """
    return request_origin(request) + MCP_PATH


def _digest(secret: str) -> str:
    return sha256(secret.encode()).hexdigest()


def s256_challenge(verifier: str) -> str:
    """Compute the PKCE S256 challenge for a verifier.

    Returns:
        The unpadded base64url digest.
    """
    return urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _successor(secret: str, *, salt: str, purpose: str) -> str:
    mac = hmac.digest(secret.encode(), f"{purpose}:{salt}".encode(), "sha256")
    return urlsafe_b64encode(mac).rstrip(b"=").decode()


async def issue_code(database: Database, admin: User, request: CodeRequest) -> str:
    """Store a single-use authorization code, clearing expired codes and sessions.

    Returns:
        The code's only plaintext copy.
    """
    code = token_urlsafe(32)
    now = int(time())
    await database.batch(
        [
            database.prepare(
                "DELETE FROM authorization_codes WHERE expires_at <= ?"
            ).bind(now),
            database.prepare("DELETE FROM agent_sessions WHERE expires_at <= ?").bind(
                now
            ),
            database.prepare(
                "INSERT INTO authorization_codes (digest, admin_id, client_id, "
                "redirect_uri, code_challenge, resource, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)"
            ).bind(
                _digest(code),
                admin.id,
                request.client_id,
                request.redirect_uri,
                request.code_challenge,
                request.resource,
                now + _CODE_SECONDS,
            ),
        ]
    )
    return code


async def redeem_code(
    database: Database, code: str, request: CodeRequest
) -> Tokens | None:
    """Swap a live code for a new session's first tokens.

    Returns:
        The tokens, or `None` when no live code matches every detail of the request.
    """
    now = int(time())
    row = (
        await database.prepare(chore_sql("redeem_code"))
        .bind(
            _digest(code),
            request.client_id,
            request.redirect_uri,
            request.code_challenge,
            request.resource,
            now,
        )
        .first()
    )
    if row is None:
        return None
    access_token = _ACCESS_PREFIX + token_urlsafe(32)
    family, secret = token_urlsafe(32), token_urlsafe(32)
    await (
        database.prepare(chore_sql("create_agent_session"))
        .bind(
            _CodeOwner.model_validate(row).admin_id,
            request.client_id,
            request.resource,
            now,
            now + _SESSION_SECONDS,
            _digest(access_token),
            now + _ACCESS_SECONDS,
            _digest(family),
            _digest(secret),
        )
        .all()
    )
    return Tokens(
        access_token=access_token,
        refresh_token=f"{_REFRESH_PREFIX}{family}.{secret}",
        expires_in_seconds=_ACCESS_SECONDS,
    )


async def refresh(
    database: Database, refresh_token: str, *, client_id: str, resource: str
) -> Tokens | None:
    """Rotate a session's refresh token, ending the session when an old one is reused.

    The next tokens are derived from the presented token and a random stored salt. A
    second process presenting the same token within the grace period therefore gets the
    same tokens as the first, and the session never has two live refresh tokens.

    Returns:
        The next tokens, or `None` when the refresh token is refused.
    """
    parts = _REFRESH_FORMAT.fullmatch(refresh_token)
    if parts is None:
        return None
    family, secret = parts["family"], parts["secret"]
    family_digest, secret_digest = _digest(family), _digest(secret)
    now = int(time())

    def tokens_for(salt: str, access_expires_at: int) -> Tokens:
        access = _successor(secret, salt=salt, purpose="access")
        following = _successor(secret, salt=salt, purpose="refresh")
        return Tokens(
            access_token=_ACCESS_PREFIX + access,
            refresh_token=f"{_REFRESH_PREFIX}{family}.{following}",
            expires_in_seconds=access_expires_at - now,
        )

    salt = token_urlsafe(32)
    row = (
        await database.prepare(chore_sql("rotate_refresh_token"))
        .bind(
            family_digest,
            secret_digest,
            client_id,
            now,
            _digest(_successor(secret, salt=salt, purpose="refresh")),
            salt,
            _digest(_ACCESS_PREFIX + _successor(secret, salt=salt, purpose="access")),
            now + _ACCESS_SECONDS,
            resource,
        )
        .first()
    )
    grace_start = now - _REUSE_GRACE_SECONDS
    if row is None:
        row = (
            await database.prepare(chore_sql("repeat_rotation"))
            .bind(family_digest, secret_digest, client_id, now, grace_start, resource)
            .first()
        )
    if row is None:
        await (
            database.prepare(chore_sql("end_reused_session"))
            .bind(family_digest, secret_digest, grace_start)
            .all()
        )
        return None
    rotation = _Rotation.model_validate(row)
    return tokens_for(rotation.rotation_salt, rotation.access_expires_at)


async def session_admin(request: Request, env: RequestEnv) -> User:
    """Resolve an access token to the admin whose live session it belongs to.

    Returns:
        The session owner's current user record.

    Raises:
        HTTPException: 401 when the token does not grant admin access.
    """
    headers = request.headers.getlist("authorization")
    if len(headers) == 1:
        scheme, _, token = headers[0].partition(" ")
        if scheme.lower() == "bearer" and _ACCESS_FORMAT.fullmatch(token):
            row = (
                await env.DB.prepare(chore_sql("session_admin"))
                .bind(_digest(token), int(time()), mcp_url(request))
                .first()
            )
            if row is not None:
                return User.model_validate(row)
    metadata_url = request_origin(request) + RESOURCE_METADATA_PATH
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Sign in to connect this agent",
        headers={"WWW-Authenticate": f'Bearer resource_metadata="{metadata_url}"'},
    )
