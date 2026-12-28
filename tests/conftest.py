from base64 import urlsafe_b64encode
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import sqlite3
from typing import Final
from urllib.parse import parse_qs, urlsplit

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
import jwt
from jwt.algorithms import RSAAlgorithm
from pydantic_core import to_json
import pytest

from chore_points import agent_sessions, agents
from chore_points.app import create_app
from chore_points.runtime import QueryResult, Row, SQLValue


CLIENT_ID: Final = "test-client"
CERTS_URL: Final = "https://certs.example.com"
ADMIN_EMAIL: Final = "admin@example.com"
MEMBER_EMAIL: Final = "member@example.com"
YEAR_2000: Final = 946_684_800
YEAR_2100: Final = 4_102_444_800
MIGRATIONS: Final = Path(__file__).parent.parent / "migrations"


@dataclass(frozen=True, slots=True, kw_only=True)
class SQLiteStatement:
    connection: sqlite3.Connection
    query: str
    values: tuple[SQLValue, ...] = ()

    def bind(self, *values: SQLValue) -> SQLiteStatement:
        return SQLiteStatement(
            connection=self.connection, query=self.query, values=values
        )

    def rows(self) -> list[Row]:
        return [dict(row) for row in self.connection.execute(self.query, self.values)]

    async def first(self) -> Row | None:
        return next(iter((await self.all())["results"]), None)

    async def all(self) -> QueryResult:
        with self.connection:
            return {"results": self.rows()}


@dataclass(frozen=True, slots=True)
class SQLiteDatabase:
    connection: sqlite3.Connection

    def prepare(self, query: str) -> SQLiteStatement:
        return SQLiteStatement(connection=self.connection, query=query)

    async def batch(self, statements: Sequence[SQLiteStatement]) -> list[QueryResult]:
        with self.connection:
            return [{"results": statement.rows()} for statement in statements]


@dataclass(frozen=True, slots=True)
class FakeEnv:
    DB: SQLiteDatabase
    GOOGLE_CLIENT_ID: str = CLIENT_ID
    GOOGLE_CERTS_URL: str = CERTS_URL


@dataclass(slots=True)
class CertsEndpoint:
    keys: dict[str, rsa.RSAPrivateKey]
    requested_urls: list[str] = field(default_factory=list)

    async def fetch(self, url: str) -> bytes:
        self.requested_urls.append(url)
        return to_json(
            {
                "keys": [
                    RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
                    | {"kid": key_id}
                    for key_id, key in self.keys.items()
                ]
            }
        )


@pytest.fixture(scope="session")
def signing_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def other_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def connection() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    for migration in sorted(MIGRATIONS.glob("*.sql")):
        connection.executescript(migration.read_text(encoding="utf-8"))
    with connection:
        connection.executemany(
            "INSERT INTO users (id, email, display_name, role) VALUES (?, ?, ?, ?)",
            [
                (1, ADMIN_EMAIL, "Admin", "admin"),
                (2, MEMBER_EMAIL, "Member", "member"),
                (3, "other@example.com", "Other", "member"),
            ],
        )
    yield connection
    connection.close()


@pytest.fixture
def database(connection: sqlite3.Connection) -> SQLiteDatabase:
    return SQLiteDatabase(connection)


@pytest.fixture
def certs(signing_key: rsa.RSAPrivateKey) -> CertsEndpoint:
    return CertsEndpoint(keys={"current": signing_key})


@pytest.fixture
def make_token(signing_key: rsa.RSAPrivateKey) -> Callable[..., str]:
    def make(
        *,
        key: rsa.RSAPrivateKey | None = None,
        key_id: str = "current",
        **claims: str | int | list[str] | None,
    ) -> str:
        payload = {
            "aud": CLIENT_ID,
            "email": MEMBER_EMAIL,
            "email_verified": True,
            "exp": YEAR_2100,
            "iss": "https://accounts.google.com",
        } | claims
        return jwt.encode(
            {name: value for name, value in payload.items() if value is not None},
            key or signing_key,
            algorithm="RS256",
            headers={"kid": key_id},
        )

    return make


@pytest.fixture
def app(certs: CertsEndpoint) -> FastAPI:
    return create_app(certs.fetch)


@pytest.fixture
def anonymous(app: FastAPI, database: SQLiteDatabase) -> Iterator[TestClient]:
    env = FakeEnv(DB=database)

    async def app_with_env(scope, receive, send) -> None:
        await app(scope | {"env": env}, receive, send)

    with TestClient(app_with_env, base_url="https://chores.example.com") as client:
        yield client


@pytest.fixture
def sign_in(
    anonymous: TestClient, make_token: Callable[..., str]
) -> Callable[[str], TestClient]:
    def as_user(email: str) -> TestClient:
        return TestClient(
            anonymous.app,
            base_url=str(anonymous.base_url),
            headers={
                "Authorization": f"Bearer {make_token(email=email)}",
                "Origin": str(anonymous.base_url).rstrip("/"),
            },
        )

    return as_user


@pytest.fixture
def admin(sign_in: Callable[[str], TestClient]) -> TestClient:
    return sign_in(ADMIN_EMAIL)


@pytest.fixture
def member(sign_in: Callable[[str], TestClient]) -> TestClient:
    return sign_in(MEMBER_EMAIL)


@dataclass(slots=True)
class Clock:
    now: int


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock(YEAR_2000)
    for module in (agent_sessions, agents):
        monkeypatch.setattr(module, "time", lambda: float(clock.now))
    return clock


@pytest.fixture
def code_verifier() -> str:
    return "v" * 43


@pytest.fixture
def authorization_request(anonymous: TestClient, code_verifier: str) -> dict[str, str]:
    redirect_uri = "http://localhost:4000/callback"
    registered = anonymous.post(
        "/api/oauth/register",
        json={"client_name": "Agent", "redirect_uris": [redirect_uri]},
    )
    return {
        "response_type": "code",
        "client_id": registered.json()["client_id"],
        "redirect_uri": redirect_uri,
        "code_challenge": urlsafe_b64encode(sha256(code_verifier.encode()).digest())
        .rstrip(b"=")
        .decode(),
        "code_challenge_method": "S256",
        "state": "a&b",
        "resource": "https://chores.example.com/api/mcp",
    }


@pytest.fixture
def agent_tokens(
    admin: TestClient,
    anonymous: TestClient,
    clock: Clock,
    authorization_request: dict[str, str],
    code_verifier: str,
) -> dict[str, str]:
    approved = admin.post("/api/admin/agents", json=authorization_request).json()
    [code] = parse_qs(urlsplit(approved["redirectUrl"]).query)["code"]
    response = anonymous.post(
        "/api/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": authorization_request["client_id"],
            "redirect_uri": authorization_request["redirect_uri"],
            "code_verifier": code_verifier,
        },
    )
    response.raise_for_status()
    return response.json()
