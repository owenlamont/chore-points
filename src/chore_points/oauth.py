from time import time
from typing import Annotated, Final, Literal
from urllib.parse import parse_qsl

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, JsonValue, TypeAdapter, ValidationError

from chore_points.agent_sessions import (
    CodeRequest,
    mcp_url,
    redeem_code,
    refresh,
    RESOURCE_METADATA_PATH,
    s256_challenge,
)
from chore_points.oauth_client import OAuthClient
from chore_points.request_guards import media_type, read_body, request_origin
from chore_points.runtime import RequestEnv


_MAX_REGISTRATION_BYTES: Final = 4 * 1024
_MAX_TOKEN_REQUEST_BYTES: Final = 16 * 1024
_REGISTER_PATH: Final = "/api/oauth/register"
_EXCHANGE_PATH: Final = "/api/oauth/token"
router: Final = APIRouter()


class CodeGrant(BaseModel, extra="ignore"):
    grant_type: Literal["authorization_code"]
    code: str
    client_id: str
    redirect_uri: str
    code_verifier: Annotated[str, Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")]
    resource: str | None = None


class RefreshGrant(BaseModel, extra="ignore"):
    grant_type: Literal["refresh_token"]
    refresh_token: str
    client_id: str
    resource: str | None = None


_GRANT: Final = TypeAdapter[CodeGrant | RefreshGrant](
    Annotated[CodeGrant | RefreshGrant, Field(discriminator="grant_type")]
)


def _error(code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status.HTTP_400_BAD_REQUEST)


@router.get(RESOURCE_METADATA_PATH)
def resource_metadata(request: Request) -> dict[str, JsonValue]:
    """Point MCP clients at this server's own authorization server (RFC 9728).

    Returns:
        The protected resource metadata.
    """
    return {
        "resource": mcp_url(request),
        "authorization_servers": [request_origin(request)],
        "bearer_methods_supported": ["header"],
        "resource_name": "Chore Points",
    }


@router.get("/.well-known/oauth-authorization-server")
def server_metadata(request: Request) -> dict[str, JsonValue]:
    """Describe the sign-in endpoints (RFC 8414).

    Returns:
        The authorization server metadata.
    """
    origin = request_origin(request)
    return {
        "issuer": origin,
        "authorization_endpoint": f"{origin}/connect",
        "token_endpoint": origin + _EXCHANGE_PATH,
        "registration_endpoint": origin + _REGISTER_PATH,
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
        "authorization_response_iss_parameter_supported": True,
    }


@router.post(_REGISTER_PATH)
async def register(request: Request) -> JSONResponse:
    """Register a public client without storing it (RFC 7591).

    Returns:
        The registration, or an error in the RFC's shape.
    """
    body = await read_body(request, max_bytes=_MAX_REGISTRATION_BYTES)
    if body is None or media_type(request) != "application/json":
        return _error("invalid_client_metadata")
    try:
        client = OAuthClient.model_validate_json(body)
    except ValidationError as error:
        about_redirects = any(
            item["loc"][:1] == ("redirect_uris",) for item in error.errors()
        )
        return _error(
            "invalid_redirect_uri" if about_redirects else "invalid_client_metadata"
        )
    return JSONResponse(
        {
            "client_id": client.client_id,
            "client_id_issued_at": int(time()),
            "client_name": client.client_name,
            "redirect_uris": list(client.redirect_uris),
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        status_code=status.HTTP_201_CREATED,
    )


async def _token_form(request: Request) -> dict[str, str] | None:
    body = await read_body(request, max_bytes=_MAX_TOKEN_REQUEST_BYTES)
    if body is None or media_type(request) != "application/x-www-form-urlencoded":
        return None
    try:
        fields = parse_qsl(body.decode("ascii"), errors="strict")
    except ValueError:
        return None
    form = dict(fields)
    return form if len(form) == len(fields) else None


@router.post(_EXCHANGE_PATH)
async def token(request: Request, env: RequestEnv) -> JSONResponse:
    """Swap an authorization code or a refresh token for new tokens.

    Returns:
        The tokens, or an error in the RFC 6749 shape.
    """
    form = await _token_form(request)
    if form is None or "grant_type" not in form:
        return _error("invalid_request")
    if form["grant_type"] not in {"authorization_code", "refresh_token"}:
        return _error("unsupported_grant_type")
    try:
        grant = _GRANT.validate_python(form)
    except ValidationError:
        return _error("invalid_request")
    resource = mcp_url(request)
    if grant.resource not in {None, resource}:
        return _error("invalid_target")
    match grant:
        case CodeGrant():
            tokens = await redeem_code(
                env.DB,
                grant.code,
                CodeRequest(
                    client_id=grant.client_id,
                    redirect_uri=grant.redirect_uri,
                    code_challenge=s256_challenge(grant.code_verifier),
                    resource=resource,
                ),
            )
        case RefreshGrant():
            tokens = await refresh(
                env.DB,
                grant.refresh_token,
                client_id=grant.client_id,
                resource=resource,
            )
    if tokens is None:
        return _error("invalid_grant")
    return JSONResponse(
        {
            "access_token": tokens.access_token,
            "token_type": "Bearer",
            "expires_in": tokens.expires_in_seconds,
            "refresh_token": tokens.refresh_token,
        }
    )
