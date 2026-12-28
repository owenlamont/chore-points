from fastapi import APIRouter, Depends, FastAPI

from chore_points import admin, agents, mcp, member, oauth
from chore_points.identity import (
    current_user,
    CurrentUser,
    FetchCerts,
    SigningKeys,
    User,
)
from chore_points.request_guards import add_security_headers, require_same_origin_json


def create_app(fetch_certs: FetchCerts) -> FastAPI:
    """Build the browser API, agent sign-in and the MCP endpoint.

    Returns:
        The ASGI application.
    """
    app = FastAPI(title="Chore Points", openapi_url=None)
    app.state.signing_keys = SigningKeys(fetch_certs)
    app.middleware("http")(add_security_headers)

    browser = APIRouter(
        dependencies=[Depends(current_user), Depends(require_same_origin_json)]
    )
    browser.include_router(admin.router)
    browser.include_router(member.router)
    browser.include_router(agents.router)

    @browser.get("/api/me")
    async def me(user: CurrentUser) -> User:
        return user

    app.include_router(browser)
    app.include_router(oauth.router)
    app.include_router(mcp.router)
    return app
