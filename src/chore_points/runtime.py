from collections.abc import Sequence
from typing import Annotated, Protocol, TypedDict

from fastapi import Depends, Request


type SQLValue = str | int | float | None
type Row = dict[str, SQLValue]


class QueryResult(TypedDict):
    results: list[Row]


class Statement(Protocol):
    def bind(self, *values: SQLValue) -> Statement:
        """Return the statement with its `?` placeholders filled in order."""

    async def first(self) -> Row | None:
        """Run the statement and return its first row."""

    async def all(self) -> QueryResult:
        """Run the statement and return every row."""


class Database(Protocol):
    """The subset of the D1 binding this app uses."""

    def prepare(self, query: str) -> Statement:
        """Prepare one SQL statement."""

    async def batch(self, statements: Sequence[Statement]) -> list[QueryResult]:
        """Run the statements in one transaction, rolling all of them back on error."""


class Env(Protocol):
    """The bindings and variables the Worker runtime attaches to each request."""

    DB: Database
    GOOGLE_CLIENT_ID: str
    GOOGLE_CERTS_URL: str


def request_env(request: Request) -> Env:
    """Read the environment the ASGI adapter put in the request scope.

    Returns:
        The Worker's bindings and variables.
    """
    return request.scope["env"]


type RequestEnv = Annotated[Env, Depends(request_env)]
