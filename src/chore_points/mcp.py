from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging
from typing import Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, JsonValue, StrictInt, StrictStr, ValidationError
from pydantic_core import from_json, to_json

from chore_points import admin
from chore_points.api_model import APIModel
from chore_points.chore_models import ChoreStatus
from chore_points.mcp_tokens import token_admin
from chore_points.runtime import Env, RequestEnv


_VERSIONS: Final = ("2025-11-25", "2025-06-18")
_CAPABILITIES: Final[dict[str, JsonValue]] = {"tools": {}}
_MAX_BODY_BYTES: Final = 32 * 1024
_LOGGER: Final = logging.getLogger(__name__)
type RequestId = StrictInt | StrictStr
type ToolResult = BaseModel | list[admin.Member] | list[admin.AdminChore]


def _require_mcp_origin(request: Request) -> None:
    origins = request.headers.getlist("origin")
    if origins and origins != [f"{request.url.scheme}://{request.url.netloc}"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Origin refused")


router: Final = APIRouter(dependencies=[Depends(_require_mcp_origin)])


class RpcMessage(BaseModel):
    jsonrpc: Literal["2.0"]
    method: str
    id: RequestId | None = None
    params: dict[str, JsonValue] | None = None


class Initialize(BaseModel):
    protocol_version: str = Field(alias="protocolVersion")
    capabilities: dict[str, JsonValue]
    client_info: dict[str, JsonValue] = Field(alias="clientInfo")


class CallTool(BaseModel):
    name: str
    arguments: dict[str, JsonValue] | None = None


class ListMembers(APIModel):
    pass


class ListChores(APIModel):
    status: ChoreStatus | None = None


class UpdateChore(admin.ChoreEdit):
    chore_id: StrictInt


class DeleteChore(admin.DeleteScope):
    chore_id: StrictInt


class ClaimDecision(APIModel):
    chore_id: StrictInt
    member_id: StrictInt


@dataclass(frozen=True, slots=True)
class Tool:
    descriptor: dict[str, JsonValue]
    invoke: Callable[[dict[str, JsonValue], Env], Awaitable[ToolResult]]


def _tool[Arguments: BaseModel](
    name: str,
    description: str,
    model: type[Arguments],
    handler: Callable[[Arguments, Env], Awaitable[ToolResult]],
    *,
    read_only: bool = False,
    destructive: bool = True,
) -> Tool:
    async def invoke(arguments: dict[str, JsonValue], env: Env) -> ToolResult:
        return await handler(model.model_validate(arguments), env)

    return Tool(
        {
            "name": name,
            "description": description,
            "inputSchema": model.model_json_schema(),
            "annotations": {
                "readOnlyHint": read_only,
                "destructiveHint": destructive,
                "openWorldHint": False,
            },
        },
        invoke,
    )


async def _list_members(_arguments: ListMembers, env: Env) -> list[admin.Member]:
    return await admin.list_members(env)


async def _list_chores(arguments: ListChores, env: Env) -> list[admin.AdminChore]:
    return await admin.list_chores(env, arguments.status)


async def _update(arguments: UpdateChore, env: Env) -> admin.AdminChore:
    return await admin.edit_chore(arguments.chore_id, arguments, env)


async def _delete(arguments: DeleteChore, env: Env) -> admin.DeletedChores:
    return await admin.delete_chore(arguments.chore_id, env, arguments)


async def _approve(arguments: ClaimDecision, env: Env) -> admin.AdminChore:
    return await admin.decide_claim(
        arguments.chore_id, arguments.member_id, admin.Decision.APPROVE, env
    )


async def _reject(arguments: ClaimDecision, env: Env) -> admin.AdminChore:
    return await admin.decide_claim(
        arguments.chore_id, arguments.member_id, admin.Decision.REJECT, env
    )


_TOOLS: Final = {
    "list_members": _tool(
        "list_members",
        "List member IDs and display names.",
        ListMembers,
        _list_members,
        read_only=True,
        destructive=False,
    ),
    "list_chores": _tool(
        "list_chores",
        "List chores and their claims, optionally by assignment status.",
        ListChores,
        _list_chores,
        read_only=True,
        destructive=False,
    ),
    "create_chore": _tool(
        "create_chore",
        "Create a one-off or recurring chore with member IDs.",
        admin.NewChore,
        admin.create_chore,
        destructive=False,
    ),
    "update_chore": _tool(
        "update_chore",
        "Edit title, points or due date until a chore settles or expires, and "
        "assignees until someone claims. On a recurring chore, scope 'future' also "
        "changes the title, points and assignees of instances not yet created.",
        UpdateChore,
        _update,
    ),
    "delete_chore": _tool(
        "delete_chore",
        "Delete a chore, keeping earned points. On a recurring chore, scope 'future' "
        "stops the series and also deletes every later instance.",
        DeleteChore,
        _delete,
    ),
    "approve_claim": _tool(
        "approve_claim",
        "Approve a pending member claim and settle points when ready.",
        ClaimDecision,
        _approve,
    ),
    "reject_claim": _tool(
        "reject_claim", "Reject a pending member claim.", ClaimDecision, _reject
    ),
}


def _error(
    code: int, message: str, request_id: RequestId | None, *, http_status: int = 200
) -> JSONResponse:
    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message},
        },
        status_code=http_status,
    )


def _tool_response(text: str, *, failed: bool = False) -> dict[str, JsonValue]:
    return {"content": [{"type": "text", "text": text}], "isError": failed}


async def _call(message: RpcMessage, env: Env) -> JSONResponse:
    try:
        call = CallTool.model_validate(message.params)
    except ValidationError:
        return _error(-32602, "Invalid tool call", message.id)
    tool = _TOOLS.get(call.name)
    if tool is None:
        return _error(-32602, "Unknown tool", message.id)
    try:
        value = await tool.invoke(call.arguments or {}, env)
    except ValidationError as error:
        paths = [str(item["loc"]) for item in error.errors(include_input=False)]
        result = _tool_response("Invalid arguments: " + ", ".join(paths), failed=True)
    except HTTPException as error:
        result = _tool_response(str(error.detail), failed=True)
    else:
        result = _tool_response(to_json(value, by_alias=True).decode())
    return _result(message, result)


def _result(message: RpcMessage, result: dict[str, JsonValue]) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": message.id, "result": result})


def _initialize(message: RpcMessage) -> JSONResponse:
    try:
        params = Initialize.model_validate(message.params)
    except ValidationError:
        return _error(-32602, "Invalid initialization parameters", message.id)
    version = params.protocol_version
    return _result(
        message,
        {
            "protocolVersion": version if version in _VERSIONS else _VERSIONS[0],
            "capabilities": _CAPABILITIES,
            "serverInfo": {"name": "chore-points", "version": "1"},
        },
    )


async def _dispatch(message: RpcMessage, env: Env) -> Response:
    if message.id is None:
        if "id" in message.model_fields_set:
            return _error(-32600, "Invalid request ID", None, http_status=400)
        return Response(status_code=status.HTTP_202_ACCEPTED)
    match message.method:
        case "initialize":
            return _initialize(message)
        case "ping":
            return _result(message, {})
        case "tools/list":
            return _result(
                message, {"tools": [tool.descriptor for tool in _TOOLS.values()]}
            )
        case "tools/call":
            return await _call(message, env)
        case _:
            return _error(-32601, "Method not found", message.id)


async def _read_body(request: Request) -> bytearray:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _MAX_BODY_BYTES:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE, "MCP request too large"
            )
        body.extend(chunk)
    return body


@router.post("/api/mcp", dependencies=[Depends(token_admin)])
async def _handle_mcp(request: Request, env: RequestEnv) -> Response:
    version = request.headers.get("mcp-protocol-version")
    if version is not None and version not in _VERSIONS:
        return _error(-32600, "Unsupported MCP-Protocol-Version", None, http_status=400)
    content_type = request.headers.get("content-type", "").partition(";")[0]
    if content_type.strip().lower() != "application/json":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Send JSON")
    body = await _read_body(request)
    try:
        payload = from_json(body)
    except ValueError:
        return _error(-32700, "Parse error", None, http_status=400)
    try:
        message = RpcMessage.model_validate(payload)
    except ValidationError:
        return _error(-32600, "Invalid request", None, http_status=400)
    try:
        return await _dispatch(message, env)
    except Exception:
        _LOGGER.exception("MCP request failed")
        return _error(-32603, "Internal error", message.id)


@router.api_route("/api/mcp", methods=["GET", "DELETE"])
def _unsupported_mcp_method() -> Response:
    return Response(
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED, headers={"Allow": "POST"}
    )
