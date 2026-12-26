from collections.abc import Awaitable, Callable
from enum import StrEnum
import time
from typing import Annotated, Final

from fastapi import Depends, HTTPException, Request, status
import jwt
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from chore_points.runtime import RequestEnv


type FetchCerts = Callable[[str], Awaitable[bytes]]

_ALGORITHM: Final = "RS256"
_CERTS_MAX_AGE_SECONDS: Final = 3600.0


class Role(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"


class User(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
    )

    id: int
    display_name: str
    role: Role


class _SigningKey(BaseModel, frozen=True, extra="ignore"):
    kid: str
    kty: str
    n: str
    e: str


class _Certs(BaseModel, frozen=True, extra="ignore"):
    keys: tuple[_SigningKey, ...]


class SigningKeys:
    """Access signing keys, cached because Access rotates them only every few weeks."""

    def __init__(self, fetch_certs: FetchCerts) -> None:
        self._fetch_certs = fetch_certs
        self._keys: dict[str, _SigningKey] = {}
        self._fetched_at = 0.0

    async def find(self, *, issuer: str, key_id: str) -> _SigningKey | None:
        """Look a key up, refetching when it is unknown or the cache has aged out.

        Returns:
            The key, or `None` when Access does not publish it.
        """
        now = time.monotonic()
        age_seconds = now - self._fetched_at
        if key_id not in self._keys or age_seconds > _CERTS_MAX_AGE_SECONDS:
            body = await self._fetch_certs(f"{issuer}/cdn-cgi/access/certs")
            certs = _Certs.model_validate_json(body)
            self._keys = {key.kid: key for key in certs.keys}
            self._fetched_at = now
        return self._keys.get(key_id)


async def _verified_email(request: Request, env: RequestEnv) -> str:
    token = request.headers.get("Cf-Access-Jwt-Assertion", "")
    signing_keys: SigningKeys = request.app.state.signing_keys
    try:
        key_id = jwt.get_unverified_header(token).get("kid", "")
        key = await signing_keys.find(issuer=env.ACCESS_ISSUER, key_id=key_id)
        if key is None:
            raise jwt.InvalidKeyError(f"Access publishes no signing key {key_id!r}")
        claims = jwt.decode(
            token,
            jwt.get_algorithm_by_name(_ALGORITHM).from_jwk(key.model_dump()),
            algorithms=[_ALGORITHM],
            audience=env.ACCESS_AUDIENCE,
            issuer=env.ACCESS_ISSUER,
            options={"require": ["aud", "email", "exp", "iss"]},
        )
    except jwt.PyJWTError as error:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "A valid Cloudflare Access token is required"
        ) from error
    return claims["email"].lower()


async def current_user(
    env: RequestEnv, email: Annotated[str, Depends(_verified_email)]
) -> User:
    """Resolve the request's verified Access identity to a household user.

    Returns:
        The user whose email the token carries.

    Raises:
        HTTPException: 401 without a valid Access token, 403 when its email is not a
            known user.
    """
    row = (
        await env.DB.prepare("SELECT id, display_name, role FROM users WHERE email = ?")
        .bind(email)
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has no access")
    return User.model_validate(row)


type CurrentUser = Annotated[User, Depends(current_user)]
