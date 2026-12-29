import asyncio
from datetime import date

from pydantic_core import from_json
import pytest

from chore_points import admin as admin_routes
from chore_points.recurring import create_due_chores


MCP = "/api/mcp"


@pytest.fixture
def bearer(agent_tokens):
    return {"Authorization": f"Bearer {agent_tokens['access_token']}"}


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


def test_google_id_token_cannot_call_mcp(admin):
    assert rpc(admin, {}, "ping").status_code == 401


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
        "bulk_read_chores",
        "bulk_create_chores",
        "bulk_update_chores",
        "bulk_delete_chores",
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


@pytest.fixture
def new_chore():
    return {"title": "Bins", "points": 5, "dueOn": "2026-11-01", "assigneeIds": [2, 3]}


def test_bulk_create_reports_rejected_assignee_and_keeps_other_creates(
    anonymous, bearer, new_chore
):
    recurring = new_chore | {
        "title": "Sweep",
        "recurrence": {"everyDays": 7, "assignmentMode": "fixed"},
    }
    request = {"items": [new_chore, new_chore | {"assigneeIds": [2, 999]}, recurring]}

    first, rejected, last = result(
        tool(anonymous, bearer, "bulk_create_chores", request)
    )["items"]

    assert (first["index"], last["index"]) == (0, 2)
    assert rejected == {
        "index": 1,
        "status": 422,
        "message": "Chores can only be assigned to a member",
    }
    assert first["result"]["templateId"] is None
    assert isinstance(last["result"]["templateId"], int)
    assert result(tool(anonymous, bearer, "list_chores")) == [
        first["result"],
        last["result"],
    ]


def test_bulk_read_returns_requested_order_duplicates_and_missing_ids(
    anonymous, bearer, new_chore
):
    first = result(tool(anonymous, bearer, "create_chore", new_chore))
    second = result(
        tool(anonymous, bearer, "create_chore", new_chore | {"title": "Sweep"})
    )
    ids = [second["id"], 999, first["id"], second["id"]]

    returned = result(
        tool(
            anonymous,
            bearer,
            "bulk_read_chores",
            {"items": [{"choreId": chore_id} for chore_id in ids]},
        )
    )

    assert returned["items"] == [
        {"index": 0, "result": second},
        {"index": 1, "status": 404, "message": "No such chore"},
        {"index": 2, "result": first},
        {"index": 3, "result": second},
    ]


def test_bulk_update_runs_items_in_order_and_reports_rejected_edit(
    anonymous, bearer, new_chore
):
    chore = result(tool(anonymous, bearer, "create_chore", new_chore))
    change = {"choreId": chore["id"]}
    request = {
        "items": [
            change | {"title": "Recycling"},
            change | {"title": "Wrong", "scope": "future"},
            change | {"points": 10},
        ]
    }

    first, rejected, last = result(
        tool(anonymous, bearer, "bulk_update_chores", request)
    )["items"]

    assert first == {"index": 0, "result": chore | {"title": "Recycling"}}
    assert rejected == {
        "index": 1,
        "status": 422,
        "message": "Only recurring chores have future instances",
    }
    assert last == {"index": 2, "result": chore | {"title": "Recycling", "points": 10}}
    assert result(tool(anonymous, bearer, "list_chores")) == [last["result"]]


def test_bulk_delete_keeps_per_item_results_for_repeated_targets(
    anonymous, bearer, new_chore
):
    first = result(tool(anonymous, bearer, "create_chore", new_chore))
    second = result(tool(anonymous, bearer, "create_chore", new_chore))
    request = {
        "items": [
            {"choreId": first["id"], "scope": "future"},
            {"choreId": first["id"]},
            {"choreId": first["id"]},
            {"choreId": second["id"]},
        ]
    }

    returned = result(tool(anonymous, bearer, "bulk_delete_chores", request))

    assert returned["items"] == [
        {
            "index": 0,
            "status": 422,
            "message": "Only recurring chores have future instances",
        },
        {"index": 1, "result": {"ids": [first["id"]]}},
        {"index": 2, "status": 404, "message": "No such chore"},
        {"index": 3, "result": {"ids": [second["id"]]}},
    ]
    assert result(tool(anonymous, bearer, "list_chores")) == []


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param([], id="empty batch"),
        pytest.param([{}] * 51, id="over item limit"),
        pytest.param([{}, {"points": 0}], id="invalid item"),
    ],
)
def test_bulk_create_validates_every_item_before_writing(
    anonymous, bearer, new_chore, overrides
):
    request = {"items": [new_chore | fields for fields in overrides]}

    response = tool(anonymous, bearer, "bulk_create_chores", request)

    assert response.json()["result"]["isError"] is True
    assert result(tool(anonymous, bearer, "list_chores")) == []


@pytest.mark.parametrize(
    ("name", "fields"),
    [
        pytest.param("bulk_read_chores", {}, id="read"),
        pytest.param("bulk_update_chores", {"points": 6}, id="update"),
        pytest.param("bulk_delete_chores", {}, id="delete"),
    ],
)
def test_bulk_rejects_an_id_d1_cannot_bind(anonymous, bearer, new_chore, name, fields):
    chore = result(tool(anonymous, bearer, "create_chore", new_chore))
    request = {
        "items": [
            fields | {"choreId": chore["id"]},
            fields | {"choreId": 9_007_199_254_740_993},
        ]
    }

    response = tool(anonymous, bearer, name, request).json()["result"]

    assert response["isError"] is True
    assert "Invalid arguments" in response["content"][0]["text"]
    assert result(tool(anonymous, bearer, "list_chores")) == [chore]


def test_bulk_targets_use_uuid_or_legacy_id_and_bind_large_ids_as_text(
    anonymous, bearer, new_chore
):
    chore = result(tool(anonymous, bearer, "create_chore", new_chore))
    uuid = chore["uuid"]
    request = {
        "items": [
            {"choreId": uuid},
            {"choreId": 9_007_199_254_740_991},
            {"choreId": chore["id"]},
        ]
    }
    assert result(tool(anonymous, bearer, "bulk_read_chores", request))["items"] == [
        {"index": 0, "result": chore},
        {"index": 1, "status": 404, "message": "No such chore"},
        {"index": 2, "result": chore},
    ]
    update = {"items": [{"choreId": uuid, "assigneeIds": [2]}]}
    updated = result(tool(anonymous, bearer, "bulk_update_chores", update))
    assignments = updated["items"][0]["result"]["assignments"]
    assert [assignment["id"] for assignment in assignments] == [2]
    delete = {"items": [{"choreId": uuid}]}
    assert result(tool(anonymous, bearer, "bulk_delete_chores", delete))["items"] == [
        {"index": 0, "result": {"ids": [chore["id"]]}}
    ]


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
