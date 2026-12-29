from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from itertools import islice
import logging
from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    Field,
    JsonValue,
    StrictInt,
    StrictStr,
    UUID7,
    ValidationError,
)
from pydantic_core import from_json, to_json

from chore_points import admin
from chore_points.agent_sessions import MCP_PATH, session_admin
from chore_points.api_model import APIModel
from chore_points.chore_models import ChoreStatus, Member
from chore_points.request_guards import media_type, read_body, request_origin
from chore_points.runtime import Env, RequestEnv


_VERSIONS: Final = ("2025-11-25", "2025-06-18")
_CAPABILITIES: Final[dict[str, JsonValue]] = {"tools": {}}
_MAX_BODY_BYTES: Final = 32 * 1024
_MAX_BATCH_ITEMS: Final = 50
_MAX_SAFE_JS_INTEGER: Final = (1 << 53) - 1
_LOGGER: Final = logging.getLogger(__name__)
type RequestId = StrictInt | StrictStr
type ToolResult = BaseModel | list[Member] | list[admin.AdminChore]
type ChoreId = (
    UUID7
    | Annotated[StrictInt, Field(ge=-_MAX_SAFE_JS_INTEGER, le=_MAX_SAFE_JS_INTEGER)]
)


def _require_mcp_origin(request: Request) -> None:
    origins = request.headers.getlist("origin")
    if origins and origins != [request_origin(request)]:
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
    chore_id: ChoreId


class DeleteChore(admin.DeleteScope):
    chore_id: ChoreId


class ChoreBatch[Item](APIModel):
    items: Annotated[list[Item], Field(min_length=1, max_length=_MAX_BATCH_ITEMS)]


class ReadChore(APIModel):
    chore_id: ChoreId


class BatchSuccess[Result](APIModel):
    index: int
    result: Result


class BatchFailure(APIModel):
    index: int
    status: int
    message: str


class BatchResult[Result](APIModel):
    items: list[BatchSuccess[Result] | BatchFailure]


class ClaimDecision(APIModel):
    chore_id: ChoreId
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


async def _list_members(_arguments: ListMembers, env: Env) -> list[Member]:
    return await admin.list_members(env)


async def _list_chores(arguments: ListChores, env: Env) -> list[admin.AdminChore]:
    return await admin.list_chores(env, arguments.status)


async def _update(arguments: UpdateChore, env: Env) -> admin.AdminChore:
    return await admin.edit_chore(arguments.chore_id, arguments, env)


async def _delete(arguments: DeleteChore, env: Env) -> admin.DeletedChores:
    return await admin.delete_chore(arguments.chore_id, env, arguments)


async def _run_batch[Result](
    operations: list[admin.ChoreOperation[Result]], env: Env
) -> list[BatchSuccess[Result] | BatchFailure]:
    statements = [
        statement for operation in operations for statement in operation.statements
    ]
    results = iter(await env.DB.batch(statements))
    items: list[BatchSuccess[Result] | BatchFailure] = []
    for index, operation in enumerate(operations):
        rows = list(islice(results, len(operation.statements)))
        try:
            result = operation.finish(rows)
        except HTTPException as error:
            items.append(
                BatchFailure(
                    index=index, status=error.status_code, message=str(error.detail)
                )
            )
        else:
            items.append(BatchSuccess[Result](index=index, result=result))
    return items


async def _bulk_read(
    arguments: ChoreBatch[ReadChore], env: Env
) -> BatchResult[admin.AdminChore]:
    operations = [
        admin.prepare_read_chore(item.chore_id, env.DB) for item in arguments.items
    ]
    return BatchResult[admin.AdminChore](items=await _run_batch(operations, env))


async def _bulk_create(
    arguments: ChoreBatch[admin.NewChore], env: Env
) -> BatchResult[admin.AdminChore]:
    operations = [admin.prepare_create_chore(item, env.DB) for item in arguments.items]
    return BatchResult[admin.AdminChore](items=await _run_batch(operations, env))


async def _bulk_update(
    arguments: ChoreBatch[UpdateChore], env: Env
) -> BatchResult[admin.AdminChore]:
    operations = [
        admin.prepare_edit_chore(chore_id=item.chore_id, edit=item, database=env.DB)
        for item in arguments.items
    ]
    return BatchResult[admin.AdminChore](items=await _run_batch(operations, env))


async def _bulk_delete(
    arguments: ChoreBatch[DeleteChore], env: Env
) -> BatchResult[admin.DeletedChores]:
    operations = [
        admin.prepare_delete_chore(
            chore_id=item.chore_id, scope=item.scope, database=env.DB
        )
        for item in arguments.items
    ]
    return BatchResult[admin.DeletedChores](items=await _run_batch(operations, env))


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
    "bulk_read_chores": _tool(
        "bulk_read_chores",
        "Read chores by ID. Returns results and item errors in input order.",
        ChoreBatch[ReadChore],
        _bulk_read,
        read_only=True,
        destructive=False,
    ),
    "bulk_create_chores": _tool(
        "bulk_create_chores",
        "Create one-off or recurring chores. "
        "Returns results and item errors in input order.",
        ChoreBatch[admin.NewChore],
        _bulk_create,
        destructive=False,
    ),
    "bulk_update_chores": _tool(
        "bulk_update_chores",
        "Edit chores using the same fields and scopes as update_chore. "
        "Returns results and item errors in input order.",
        ChoreBatch[UpdateChore],
        _bulk_update,
    ),
    "bulk_delete_chores": _tool(
        "bulk_delete_chores",
        "Delete chores using the same scopes as delete_chore. "
        "Returns results and item errors in input order.",
        ChoreBatch[DeleteChore],
        _bulk_delete,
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


@router.post(MCP_PATH, dependencies=[Depends(session_admin)])
async def _handle_mcp(request: Request, env: RequestEnv) -> Response:
    version = request.headers.get("mcp-protocol-version")
    if version is not None and version not in _VERSIONS:
        return _error(-32600, "Unsupported MCP-Protocol-Version", None, http_status=400)
    if media_type(request) != "application/json":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Send JSON")
    body = await read_body(request, max_bytes=_MAX_BODY_BYTES)
    if body is None:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "MCP request too large")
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


@router.api_route(MCP_PATH, methods=["GET", "DELETE"])
def _unsupported_mcp_method() -> Response:
    return Response(
        status_code=status.HTTP_405_METHOD_NOT_ALLOWED, headers={"Allow": "POST"}
    )
