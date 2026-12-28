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


def request_origin(request: Request) -> str:
    """Take this app's own origin from the request URL.

    Returns:
        The scheme, host and any port.
    """
    return f"{request.url.scheme}://{request.url.netloc}"


def media_type(request: Request) -> str:
    """Read the body's declared type without its parameters.

    Returns:
        The lowercase media type, empty when undeclared.
    """
    return request.headers.get("Content-Type", "").partition(";")[0].strip().lower()


async def read_body(request: Request, *, max_bytes: int) -> bytes | None:
    """Read a request body, giving up once it exceeds the limit.

    Returns:
        The body, or `None` when it is too large.
    """
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_bytes:
            return None
        body.extend(chunk)
    return bytes(body)


def require_same_origin_json(request: Request) -> None:
    """Refuse writes that do not come from this app's own pages.

    Raises:
        HTTPException: 403 for a foreign or missing `Origin`, 415 for a content type
            that is not JSON. Safe methods always pass.
    """
    if request.method in _SAFE_METHODS:
        return
    if request.headers.get("Origin") != request_origin(request):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Cross-origin writes are refused"
        )
    if media_type(request) != "application/json":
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
