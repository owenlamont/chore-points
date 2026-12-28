from base64 import urlsafe_b64decode, urlsafe_b64encode
import re
from typing import Annotated, Final

from pydantic import AfterValidator, BaseModel, Field


_LOOPBACK: Final = re.compile(
    r"http://(?P<host>localhost|127\.0\.0\.1)(?::[0-9]{1,5})?"
    r"(?P<path>(?:/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*)?)"
)
_CLAUDE_CALLBACKS: Final = frozenset(
    {
        "https://claude.ai/api/mcp/auth_callback",
        "https://claude.com/api/mcp/auth_callback",
    }
)
_MAX_NAME_LENGTH: Final = 100


def _is_allowed(uri: str) -> bool:
    return uri in _CLAUDE_CALLBACKS or _LOOPBACK.fullmatch(uri) is not None


def _require_allowed(uri: str) -> str:
    if not _is_allowed(uri):
        raise ValueError("Redirect URI is not allowed")
    return uri


def _printable(name: str) -> str:
    visible = "".join(character for character in name if character.isprintable())
    return visible.strip()[:_MAX_NAME_LENGTH].strip() or "Unnamed agent"


def _without_port(uri: str) -> str:
    loopback = _LOOPBACK.fullmatch(uri)
    return uri if loopback is None else f"{loopback['host']}{loopback['path']}"


class OAuthClient(BaseModel, frozen=True, extra="ignore"):
    """A public client whose ID is its own registration, so nothing is stored.

    The ID is unsigned: anyone may register, and every use of it is checked against the
    redirect allowlist again.
    """

    client_name: Annotated[str, AfterValidator(_printable)] = "Unnamed agent"
    redirect_uris: Annotated[
        tuple[Annotated[str, AfterValidator(_require_allowed)], ...],
        Field(min_length=1),
    ]

    @property
    def client_id(self) -> str:
        """The registration, encoded as unpadded base64url."""
        registration = self.model_dump_json().encode()
        return urlsafe_b64encode(registration).rstrip(b"=").decode()

    @classmethod
    def from_client_id(cls, client_id: str) -> OAuthClient:
        """Decode an ID made by `client_id`.

        Returns:
            The client that registered.

        Raises:
            ValueError: The ID is not one this server could have issued.
        """
        padding = "=" * (-len(client_id) % 4)
        client = cls.model_validate_json(urlsafe_b64decode(client_id + padding))
        if client.client_id != client_id:
            raise ValueError("Client ID is not in its issued form")
        return client

    def may_redirect_to(self, uri: str) -> bool:
        """Match an allowed URI to a registered one, letting a loopback port differ.

        Returns:
            Whether a code may be sent there.
        """
        return _is_allowed(uri) and _without_port(uri) in map(
            _without_port, self.redirect_uris
        )
