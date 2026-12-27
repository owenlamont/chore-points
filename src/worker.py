from datetime import datetime, UTC
from typing import Final, Never, override, Protocol

import js
import jwt
from jwt.algorithms import Algorithm
from pyodide.ffi import JsProxy, run_sync, to_js
from workers import asgi, fetch, Request, Response, WorkerEntrypoint

from chore_points.app import create_app
from chore_points.recurring import create_due_chores, household_date


def _rs256() -> JsProxy:
    # Built per call: Cloudflare's deploy-time snapshot refuses a global JS object.
    return to_js(
        {"name": "RSASSA-PKCS1-v1_5", "hash": "SHA-256"},
        dict_converter=js.Object.fromEntries,
    )


class WebCryptoRS256(Algorithm):
    """Verify RS256 with the runtime's WebCrypto.

    Pyodide's `cryptography` build lags upstream security releases, so PyJWT's own RS256
    is not used.
    """

    @override
    def prepare_key(self, key: JsProxy) -> JsProxy:
        return key

    @override
    def verify(self, msg: bytes, key: JsProxy, sig: bytes) -> bool:
        return run_sync(js.crypto.subtle.verify(_rs256(), key, to_js(sig), to_js(msg)))

    @override
    def sign(self, msg: bytes, key: JsProxy) -> Never:
        raise NotImplementedError

    @staticmethod
    @override
    def from_jwk(jwk: str | dict[str, str]) -> JsProxy:
        return run_sync(
            js.crypto.subtle.importKey(
                "jwk",
                to_js(jwk, dict_converter=js.Object.fromEntries),
                _rs256(),
                False,
                to_js(["verify"]),
            )
        )

    @staticmethod
    @override
    def to_jwk(key_obj: JsProxy, as_dict: bool = False) -> Never:
        raise NotImplementedError


async def fetch_certs(url: str) -> bytes:
    """Download the signing certs document.

    Returns:
        The raw JSON body.

    Raises:
        OSError: The certs endpoint did not answer with a success status.
    """
    response = await fetch(url)
    if not response.ok:
        raise OSError(f"Fetching {url} failed with HTTP {response.status}")
    return await response.bytes()


jwt.register_algorithm("RS256", WebCryptoRS256())


_APP: Final = create_app(fetch_certs)


class ScheduledController(Protocol):
    scheduledTime: int  # ruff: ignore[mixed-case-variable-in-class-scope] - named by the Workers runtime


class Default(WorkerEntrypoint):
    async def fetch(self, request: Request) -> Response:
        """Answer one HTTP request with the FastAPI app.

        Returns:
            The app's response.
        """
        return await asgi.fetch(_APP, request, self.env, self.ctx)

    async def scheduled(
        self, controller: ScheduledController, _env: None, _ctx: None
    ) -> None:
        """Create today's recurring chores and log the outcome as one JSON line."""
        scheduled_at = datetime.fromtimestamp(controller.scheduledTime / 1000, UTC)
        run = await create_due_chores(self.env.DB, household_date(scheduled_at))
        print(run.model_dump_json())
