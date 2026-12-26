from collections.abc import Awaitable, Callable
from typing import Final

from fastapi import HTTPException, Request, Response, status


_SAFE_METHODS: Final = frozenset({"GET", "HEAD"})
_API_HEADERS: Final = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
}


def require_same_origin_json(request: Request) -> None:
    """Block cross-site writes, which the browser would send with the Access cookie.

    Raises:
        HTTPException: 403 for a foreign or missing `Origin`, 415 for a content type
            that is not JSON. Safe methods always pass.
    """
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get("Origin") != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Cross-origin writes are refused"
        )
    media_type = request.headers.get("Content-Type", "").partition(";")[0].strip()
    if media_type.lower() != "application/json":
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Send a JSON request body"
        )


async def add_security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Set the security headers on an API response.

    Static assets get theirs from `frontend/public/_headers`.

    Returns:
        The response with the headers set.
    """
    response = await call_next(request)
    response.headers.update(_API_HEADERS)
    return response
