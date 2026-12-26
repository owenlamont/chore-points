from fastapi import Depends, FastAPI

from chore_points import admin, member
from chore_points.identity import (
    current_user,
    CurrentUser,
    FetchCerts,
    SigningKeys,
    User,
)
from chore_points.request_guards import add_security_headers, require_same_origin_json


def create_app(fetch_certs: FetchCerts) -> FastAPI:
    """Build the API, where every route requires a verified household user.

    Args:
        fetch_certs: Returns the body of the signing certs document at the given URL.

    Returns:
        The ASGI application.
    """
    app = FastAPI(
        title="Chore Points",
        openapi_url=None,
        dependencies=[Depends(current_user), Depends(require_same_origin_json)],
    )
    app.state.signing_keys = SigningKeys(fetch_certs)
    app.middleware("http")(add_security_headers)

    app.include_router(admin.router)
    app.include_router(member.router)

    @app.get("/api/me")
    async def me(user: CurrentUser) -> User:
        return user

    return app
