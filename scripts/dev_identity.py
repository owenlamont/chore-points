"""Stand in for Cloudflare Access during local development.

Writes a signed token for the Vite proxy and matching Worker variables, then serves the
signing certs until interrupted. Start it before `pywrangler dev` and the Vite server.
"""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import time
from typing import Final

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
from jwt.algorithms import RSAAlgorithm
from pydantic_core import to_json


_PORT: Final = 8788
_ISSUER: Final = f"http://localhost:{_PORT}"
_AUDIENCE: Final = "local-development"
_KEY_ID: Final = "local-development"
_TOKEN_LIFETIME_SECONDS: Final = 24 * 60 * 60
_ROOT: Final = Path(__file__).parent.parent


def main() -> None:
    """Issue a token for one email and serve the certs that verify it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email", help="a user in the local database")
    email = parser.parse_args().email
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = jwt.encode(
        {
            "aud": [_AUDIENCE],
            "email": email,
            "exp": int(time.time()) + _TOKEN_LIFETIME_SECONDS,
            "iss": _ISSUER,
        },
        key,
        algorithm="RS256",
        headers={"kid": _KEY_ID},
    )
    public_key = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    certs = to_json({"keys": [public_key | {"kid": _KEY_ID}]})
    (_ROOT / ".dev.vars").write_text(
        f"ACCESS_ISSUER={_ISSUER}\nACCESS_AUDIENCE={_AUDIENCE}\n", encoding="utf-8"
    )
    (_ROOT / "frontend/.env.development.local").write_text(
        f"DEV_ACCESS_TOKEN={token}\n", encoding="utf-8"
    )

    class CertsHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(certs)

    print(f"Serving {_ISSUER} as {email}; press Ctrl+C to stop")
    HTTPServer(("localhost", _PORT), CertsHandler).serve_forever()


if __name__ == "__main__":
    main()
