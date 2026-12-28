import asyncio
from collections.abc import Iterator
from datetime import date
from hashlib import sha256
import re

from fastapi.routing import _IncludedRouter, APIRoute
from pydantic_core import from_json
import pytest
from starlette.routing import BaseRoute

from chore_points import admin as admin_routes
from chore_points.recurring import create_due_chores


TOKENS = "/api/admin/mcp-tokens"
MCP = "/api/mcp"


@pytest.fixture
def issued(admin):
    response = admin.post(TOKENS, json={"name": " Agent "})
    assert response.status_code == 201
    return response.json()


@pytest.fixture
def bearer(issued):
    return {"Authorization": f"Bearer {issued['token']}"}


def rpc(client, bearer, method, params=None, *, request_id=1):
    message = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return client.post(MCP, json=message, headers=bearer)


def tool(client, bearer, name, arguments=None):
    return rpc(client, bearer, "tools/call", {"name": name, "arguments": arguments})


def result(response):
    response.raise_for_status()
    payload = response.json()["result"]
    assert payload["isError"] is False
    return from_json(payload["content"][0]["text"])


def api_routes(routes: list[BaseRoute]) -> Iterator[APIRoute]:
    for route in routes:
        if isinstance(route, _IncludedRouter):
            yield from api_routes(route.original_router.routes)
        elif isinstance(route, APIRoute):
            yield route


def test_token_cannot_call_any_browser_route(app, anonymous, bearer):
    paths = set()
    for route in api_routes(app.routes):
        if route.path == MCP:
            continue
        path = re.sub(r"{decision}", "approve", route.path)
        path = re.sub(r"{[^}]+}", "1", path)
        for method in route.methods or ():
            paths.add((method, path))
            response = anonymous.request(
                method,
                path,
                json={},
                headers=bearer | {"Origin": str(anonymous.base_url).rstrip("/")},
            )
            assert response.status_code == 401, (method, path)
    assert ("GET", "/api/me") in paths
    assert ("POST", TOKENS) in paths


def test_google_id_token_cannot_call_mcp(admin):
    assert rpc(admin, {}, "ping").status_code == 401


def test_tokens_are_owner_scoped_and_revocable(
    admin, anonymous, sign_in, connection, issued, bearer
):
    connection.execute(
        "INSERT INTO users (email, display_name, role) "
        "VALUES ('owner@example.com', 'Owner', 'admin')"
    )
    other = sign_in("owner@example.com")
    token_path = f"{TOKENS}/{issued['id']}"
    assert other.get(TOKENS).json() == []
    assert other.request("DELETE", token_path, json={}).status_code == 404
    listed = admin.get(TOKENS).json()
    assert listed == [{key: issued[key] for key in ("id", "name", "expiresAt")}]
    assert listed[0]["name"] == "Agent"
    assert admin.request("DELETE", token_path, json={}).json() == listed[0]
    assert rpc(anonymous, bearer, "ping").status_code == 401


def test_token_stores_only_the_digest(connection, issued):
    row = connection.execute(
        "SELECT digest, expires_at - created_at FROM mcp_tokens"
    ).fetchone()
    assert tuple(row) == (sha256(issued["token"].encode()).hexdigest(), 31_536_000)
    assert re.fullmatch(r"chore_pat_[A-Za-z0-9_-]{43}", issued["token"])


@pytest.mark.parametrize(
    "sql",
    [
        pytest.param("UPDATE users SET role = 'member' WHERE id = 1", id="demoted"),
        pytest.param("DELETE FROM users WHERE id = 1", id="removed"),
        pytest.param(
            "UPDATE mcp_tokens SET created_at = 0, expires_at = 1", id="expired"
        ),
    ],
)
def test_inactive_admin_tokens_fail_immediately(anonymous, connection, bearer, sql):
    assert rpc(anonymous, bearer, "ping").status_code == 200
    connection.execute(sql)
    response = rpc(anonymous, bearer, "ping")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_members_cannot_manage_tokens(member):
    assert member.get(TOKENS).status_code == 403
    assert member.post(TOKENS, json={"name": "Agent"}).status_code == 403
    assert member.request("DELETE", f"{TOKENS}/1", json={}).status_code == 403


@pytest.mark.parametrize(
    ("requested", "negotiated"),
    [
        pytest.param("2025-11-25", "2025-11-25", id="latest"),
        pytest.param("2025-06-18", "2025-06-18", id="legacy"),
        pytest.param("2026-07-28", "2025-11-25", id="fallback"),
    ],
)
def test_initialize_negotiates_sessionless_tools(
    anonymous, bearer, requested, negotiated
):
    response = rpc(
        anonymous,
        bearer,
        "initialize",
        {
            "protocolVersion": requested,
            "capabilities": {},
            "clientInfo": {"name": "fixture", "version": "1"},
        },
        request_id="init",
    )
    payload = response.json()
    assert payload["id"] == "init"
    assert payload["result"]["protocolVersion"] == negotiated
    assert payload["result"]["capabilities"] == {"tools": {}}
    assert "mcp-session-id" not in response.headers
    assert (
        anonymous.post(
            MCP,
            headers=bearer | {"MCP-Protocol-Version": negotiated},
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        ).content
        == b""
    )
    tools = rpc(anonymous, bearer, "tools/list").json()["result"]["tools"]
    assert {entry["name"] for entry in tools} == {
        "list_members",
        "list_chores",
        "create_chore",
        "update_chore",
        "delete_chore",
        "approve_claim",
        "reject_claim",
    }
    assert tools[0]["annotations"]["readOnlyHint"] is True
    assert tools[-1]["annotations"]["destructiveHint"] is True


@pytest.mark.parametrize(
    ("body", "http_status", "code"),
    [
        pytest.param("!", 400, -32700, id="parse-error"),
        pytest.param("[]", 400, -32600, id="batch"),
        pytest.param(
            '{"jsonrpc":"2.0","method":"ping","id":null}', 400, -32600, id="null-id"
        ),
        pytest.param(
            '{"jsonrpc":"2.0","method":"ping","id":true}', 400, -32600, id="bool-id"
        ),
        pytest.param(
            '{"jsonrpc":"2.0","method":"unknown","id":1}', 200, -32601, id="unknown"
        ),
        pytest.param(
            '{"jsonrpc":"2.0","method":"initialize","id":1}',
            200,
            -32602,
            id="init-params",
        ),
        pytest.param(
            '{"jsonrpc":"2.0","method":"tools/call","id":1}',
            200,
            -32602,
            id="tool-params",
        ),
    ],
)
def test_protocol_errors(anonymous, bearer, body, http_status, code):
    response = anonymous.post(
        MCP, content=body, headers=bearer | {"Content-Type": "application/json"}
    )
    assert response.status_code == http_status
    assert response.json()["error"]["code"] == code


def test_transport_statuses(anonymous, bearer):
    assert anonymous.get(MCP).status_code == 405
    assert anonymous.delete(MCP).headers["Allow"] == "POST"
    assert anonymous.get(MCP, headers={"Origin": "null"}).status_code == 403
    assert (
        rpc(
            anonymous, bearer | {"Origin": str(anonymous.base_url).rstrip("/")}, "ping"
        ).status_code
        == 200
    )
    assert (
        rpc(anonymous, bearer | {"MCP-Protocol-Version": "future"}, "ping").status_code
        == 400
    )
    assert anonymous.post(MCP, headers=bearer, content="x").status_code == 415
    assert (
        anonymous.post(
            MCP,
            headers=bearer | {"Content-Type": "application/json"},
            content=" " * 32769,
        ).status_code
        == 413
    )
    assert (
        anonymous.post(MCP, headers=list(bearer.items()) * 2, json={}).status_code
        == 401
    )


def test_notifications_never_make_writes(anonymous, bearer):
    response = anonymous.post(
        MCP,
        headers=bearer,
        json={
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "create_chore"},
        },
    )
    assert response.status_code == 202
    assert response.content == b""
    assert result(tool(anonymous, bearer, "list_chores")) == []


def test_tool_errors_are_distinct(anonymous, bearer, monkeypatch):
    assert tool(anonymous, bearer, "cash_out").json()["error"]["code"] == -32602
    invalid = tool(anonymous, bearer, "update_chore", {"choreId": 1}).json()["result"]
    assert invalid["isError"]
    missing = tool(anonymous, bearer, "approve_claim", {"choreId": 1, "memberId": 2})
    assert missing.json()["result"]["content"][0]["text"] == "No such chore"

    def fail(_env):
        raise OSError("fixture failure")

    monkeypatch.setattr(admin_routes, "list_members", fail)
    assert tool(anonymous, bearer, "list_members").json()["error"] == {
        "code": -32603,
        "message": "Internal error",
    }


def test_tools_share_chore_creation_editing_and_settlement(
    anonymous, bearer, sign_in, member
):
    assert result(tool(anonymous, bearer, "list_members"))[0]["id"] == 2
    chore = result(
        tool(
            anonymous,
            bearer,
            "create_chore",
            {
                "title": "Bins",
                "points": 5,
                "dueOn": "2026-11-01",
                "assigneeIds": [2, 3],
            },
        )
    )
    chore_id = chore["id"]
    edited = result(
        tool(
            anonymous,
            bearer,
            "update_chore",
            {
                "choreId": chore_id,
                "title": "Sweep",
                "points": 7,
                "dueOn": "2026-11-02",
                "assigneeIds": [2, 3],
            },
        )
    )
    assert (edited["title"], edited["points"], edited["dueOn"]) == (
        "Sweep",
        7,
        "2026-11-02",
    )
    path = f"/api/chores/{chore_id}/submit"
    assert member.post(path, json={}).status_code == 200
    assert sign_in("other@example.com").post(path, json={}).status_code == 200
    assert result(tool(anonymous, bearer, "list_chores", {"status": "open"})) == []
    assert (
        result(tool(anonymous, bearer, "list_chores", {"status": "submitted"}))[0]["id"]
        == chore_id
    )
    assert (
        result(
            tool(
                anonymous, bearer, "approve_claim", {"choreId": chore_id, "memberId": 2}
            )
        )["settled"]
        is False
    )
    result_after_reject = result(
        tool(anonymous, bearer, "reject_claim", {"choreId": chore_id, "memberId": 3})
    )
    assert result_after_reject["settled"] is True
    assert [
        (claim["status"], claim["creditedPoints"])
        for claim in result_after_reject["assignments"]
    ] == [("approved", 7), ("rejected", None)]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({}, id="empty"),
        pytest.param({"dueOn": None}, id="null"),
        pytest.param({"assigneeIds": [2, 2]}, id="duplicate"),
    ],
)
def test_chore_edit_validates_patch(admin, body):
    assert admin.patch("/api/admin/chores/1", json=body).status_code == 422


@pytest.fixture
def series(anonymous, bearer):
    return result(
        tool(
            anonymous,
            bearer,
            "create_chore",
            {
                "title": "Bins",
                "points": 5,
                "dueOn": "2026-11-01",
                "assigneeIds": [2, 3],
                "recurrence": {"everyDays": 1, "assignmentMode": "fixed"},
            },
        )
    )


@pytest.mark.parametrize(
    ("scope", "expected_titles"),
    [
        pytest.param("this", ["Sweep", "Bins"], id="one instance"),
        pytest.param("future", ["Sweep", "Sweep"], id="series"),
    ],
)
def test_mcp_edit_honours_its_scope(
    anonymous, bearer, admin, database, series, scope, expected_titles
):
    edit = {"choreId": series["id"], "title": "Sweep", "scope": scope}
    result(tool(anonymous, bearer, "update_chore", edit))
    asyncio.run(create_due_chores(database, date(2026, 11, 2)))

    chores = admin.get("/api/admin/chores").json()
    assert [chore["title"] for chore in chores] == expected_titles


@pytest.mark.parametrize(
    ("scope", "created_next_day"),
    [
        pytest.param("this", 1, id="one instance"),
        pytest.param("future", 0, id="series"),
    ],
)
def test_mcp_delete_honours_its_scope(
    anonymous, bearer, database, series, scope, created_next_day
):
    chosen = {"choreId": series["id"], "scope": scope}

    assert result(tool(anonymous, bearer, "delete_chore", chosen)) == {
        "ids": [series["id"]]
    }
    run = asyncio.run(create_due_chores(database, date(2026, 11, 2)))
    assert run.created == created_next_day
