from base64 import urlsafe_b64encode
from collections.abc import Callable, Iterator
from hashlib import sha256
import re
from urllib.parse import parse_qs, urlsplit

from fastapi.routing import _IncludedRouter, APIRoute
from pydantic_core import to_json
import pytest
from starlette.routing import BaseRoute


ORIGIN = "https://chores.example.com"
MCP = "/api/mcp"
AGENTS = "/api/admin/agents"
REGISTER = "/api/oauth/register"
EXCHANGE = "/api/oauth/token"
CALLBACK = "http://localhost:4000/callback"
HOUR = 60 * 60
SESSION = 14 * 24 * HOUR
GRACE = 60


def ping(client, access_token):
    return client.post(
        MCP,
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        headers={"Authorization": f"Bearer {access_token}"},
    ).status_code


def client_id_for(**registration):
    return urlsafe_b64encode(to_json(registration)).rstrip(b"=").decode()


def answer(url):
    return {name: values for name, [values] in parse_qs(urlsplit(url).query).items()}


@pytest.fixture
def code_grant(admin, authorization_request, code_verifier) -> dict[str, str]:
    redirect_url = admin.post(AGENTS, json=authorization_request).json()["redirectUrl"]
    return {
        "grant_type": "authorization_code",
        "code": answer(redirect_url)["code"],
        "client_id": authorization_request["client_id"],
        "redirect_uri": CALLBACK,
        "code_verifier": code_verifier,
        "resource": ORIGIN + MCP,
    }


@pytest.fixture
def refresh(anonymous, agent_tokens, authorization_request) -> Callable:
    def send(refresh_token=agent_tokens["refresh_token"], **changes):
        form = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": authorization_request["client_id"],
        }
        return anonymous.post(EXCHANGE, data=form | changes)

    return send


def test_an_unauthenticated_call_leads_to_the_sign_in_endpoints(anonymous):
    refused = anonymous.post(MCP, json={})
    [metadata_url] = re.findall(
        r'^Bearer resource_metadata="(.+)"$', refused.headers["WWW-Authenticate"]
    )
    resource = anonymous.get(metadata_url).json()
    [issuer] = resource["authorization_servers"]
    server = anonymous.get(f"{issuer}/.well-known/oauth-authorization-server").json()

    assert refused.status_code == 401
    assert resource["resource"] == ORIGIN + MCP
    assert server["issuer"] == issuer == ORIGIN
    assert server["authorization_endpoint"] == f"{ORIGIN}/connect"
    assert server["token_endpoint"] == ORIGIN + EXCHANGE
    assert server["registration_endpoint"] == ORIGIN + REGISTER
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["token_endpoint_auth_methods_supported"] == ["none"]
    assert server["authorization_response_iss_parameter_supported"] is True


@pytest.mark.parametrize(
    "uri",
    [
        pytest.param("http://localhost:4000/callback", id="localhost"),
        pytest.param("http://127.0.0.1/callback/x-1", id="loopback without a port"),
        pytest.param("http://localhost:4000", id="no path"),
        pytest.param("https://claude.ai/api/mcp/auth_callback", id="claude.ai"),
        pytest.param("https://claude.com/api/mcp/auth_callback", id="claude.com"),
    ],
)
def test_registration_echoes_an_allowed_redirect_and_stores_nothing(
    anonymous, connection, uri
):
    changes = connection.total_changes
    response = anonymous.post(REGISTER, json={"redirect_uris": [uri]})

    assert response.status_code == 201
    assert (
        response.json().items()
        >= {
            "client_name": "Unnamed agent",
            "redirect_uris": [uri],
            "token_endpoint_auth_method": "none",
        }.items()
    )
    assert connection.total_changes == changes


REFUSED_REDIRECTS = [
    pytest.param("https://evil.example.com/callback", id="other host"),
    pytest.param("https://localhost/callback", id="https loopback"),
    pytest.param("http://localhost.evil.example.com/", id="loopback prefix"),
    pytest.param("http://localhost@evil.example.com/", id="loopback as userinfo"),
    pytest.param("http://localhost:80@evil.example.com/", id="port as password"),
    pytest.param("http://user@localhost/callback", id="userinfo"),
    pytest.param("http://localhost\\@evil.example.com/", id="backslash"),
    pytest.param("http://localhost/callback#fragment", id="fragment"),
    pytest.param("http://localhost/callback?next=1", id="query"),
    pytest.param("http://localhost/callback\n", id="trailing newline"),
    pytest.param("http://0.0.0.0/callback", id="wildcard address"),
    pytest.param("https://claude.ai/api/mcp/auth_callback/x", id="claude.ai suffix"),
    pytest.param("https://claude.ai.evil.example.com/", id="claude.ai prefix"),
    pytest.param("http://claude.ai/api/mcp/auth_callback", id="claude.ai over http"),
    pytest.param("javascript:alert(1)", id="script"),
]


@pytest.mark.parametrize("uri", REFUSED_REDIRECTS)
def test_registration_refuses_other_redirects(anonymous, uri):
    response = anonymous.post(REGISTER, json={"redirect_uris": [CALLBACK, uri]})

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_redirect_uri"}


@pytest.mark.parametrize("path", [AGENTS, f"{AGENTS}/preview"])
@pytest.mark.parametrize("uri", REFUSED_REDIRECTS)
def test_a_forged_client_cannot_use_another_redirect(
    admin, authorization_request, path, uri
):
    forged = client_id_for(client_name="Claude", redirect_uris=[uri])
    wanted = authorization_request | {"client_id": forged, "redirect_uri": uri}

    assert admin.post(path, json=wanted).status_code == 400


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        pytest.param('{"redirect_uris":', "application/json", id="broken JSON"),
        pytest.param(
            '{"client_name":1,"redirect_uris":["http://localhost/"]}',
            "application/json",
            id="numeric name",
        ),
        pytest.param(
            '{"redirect_uris":["http://localhost/"]}', "text/plain", id="text"
        ),
        pytest.param(" " * 4097, "application/json", id="too large"),
    ],
)
def test_registration_refuses_malformed_metadata(anonymous, body, content_type):
    response = anonymous.post(
        REGISTER, content=body, headers={"Content-Type": content_type}
    )

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_client_metadata"}


@pytest.mark.parametrize(
    ("claimed", "shown"),
    [
        pytest.param("Claude Code (chores)", "Claude Code (chores)", id="plain"),
        pytest.param("  \u202eedualC\n ", "edualC", id="hidden characters"),
        pytest.param("\u200b", "Unnamed agent", id="nothing visible"),
        pytest.param("a" * 99 + " b", "a" * 99, id="too long"),
    ],
)
def test_the_consent_page_gets_a_cleaned_name(
    anonymous, admin, authorization_request, claimed, shown
):
    registered = anonymous.post(
        REGISTER, json={"client_name": claimed, "redirect_uris": [CALLBACK]}
    ).json()
    wanted = authorization_request | {"client_id": registered["client_id"]}
    details = admin.post(f"{AGENTS}/preview", json=wanted).json()

    assert details["clientName"] == shown
    assert details["redirectUri"] == CALLBACK


def test_cancelling_returns_an_error_without_making_a_code(
    admin, connection, authorization_request
):
    details = admin.post(f"{AGENTS}/preview", json=authorization_request).json()

    assert details["cancelUrl"].startswith(f"{CALLBACK}?")
    assert answer(details["cancelUrl"]) == {
        "error": "access_denied",
        "state": "a&b",
        "iss": ORIGIN,
    }
    assert (
        connection.execute("SELECT count(*) FROM authorization_codes").fetchone()[0]
        == 0
    )


def test_approval_returns_a_code_with_state_and_issuer(admin, authorization_request):
    response = admin.post(AGENTS, json=authorization_request)
    redirect_url = response.json()["redirectUrl"]

    assert response.headers["Cache-Control"] == "no-store"
    assert redirect_url.startswith(f"{CALLBACK}?")
    assert answer(redirect_url).keys() == {"code", "state", "iss"}
    assert answer(redirect_url)["state"] == "a&b"
    assert answer(redirect_url)["iss"] == ORIGIN


@pytest.mark.parametrize(
    ("changes", "expected_status"),
    [
        pytest.param({"code_challenge": None}, 422, id="no challenge"),
        pytest.param({"code_challenge": "short"}, 422, id="bad challenge"),
        pytest.param({"code_challenge_method": "plain"}, 422, id="plain PKCE"),
        pytest.param({"code_challenge_method": None}, 422, id="no PKCE method"),
        pytest.param({"response_type": "token"}, 422, id="implicit"),
        pytest.param({"client_id": "!"}, 400, id="unknown client"),
        pytest.param(
            {"client_id": client_id_for(redirect_uris=[CALLBACK])},
            400,
            id="client ID not in issued form",
        ),
        pytest.param({"redirect_uri": "http://localhost/other"}, 400, id="other path"),
        pytest.param(
            {"redirect_uri": "http://127.0.0.1:4000/callback"}, 400, id="other loopback"
        ),
        pytest.param(
            {"redirect_uri": "https://claude.ai/api/mcp/auth_callback"},
            400,
            id="unregistered but listed",
        ),
        pytest.param({"resource": f"{ORIGIN}/other"}, 400, id="other resource"),
    ],
)
def test_approval_refuses_an_invalid_request(
    admin, connection, authorization_request, changes, expected_status
):
    changed_rows = connection.total_changes
    wanted = {
        name: value
        for name, value in (authorization_request | changes).items()
        if value is not None
    }

    assert admin.post(AGENTS, json=wanted).status_code == expected_status
    assert connection.total_changes == changed_rows


def test_a_loopback_port_may_differ_from_the_registered_one(
    admin, authorization_request
):
    moved = authorization_request | {"redirect_uri": "http://localhost:5999/callback"}

    assert admin.post(AGENTS, json=moved).status_code == 201


def test_state_and_resource_are_optional(
    admin, anonymous, authorization_request, code_verifier
):
    wanted = {
        name: value
        for name, value in authorization_request.items()
        if name not in {"state", "resource"}
    }
    returned = answer(admin.post(AGENTS, json=wanted).json()["redirectUrl"])
    response = anonymous.post(
        EXCHANGE,
        data={
            "grant_type": "authorization_code",
            "code": returned["code"],
            "client_id": wanted["client_id"],
            "redirect_uri": CALLBACK,
            "code_verifier": code_verifier,
        },
    )

    assert returned.keys() == {"code", "iss"}
    assert response.status_code == 200


def test_a_code_buys_an_hour_of_access(anonymous, clock, code_grant):
    response = anonymous.post(EXCHANGE, data=code_grant)
    tokens = response.json()

    assert response.headers["Cache-Control"] == "no-store"
    assert tokens.items() >= {"token_type": "Bearer", "expires_in": HOUR}.items()
    assert ping(anonymous, tokens["access_token"]) == 200
    clock.now += HOUR
    assert ping(anonymous, tokens["access_token"]) == 401


def test_a_code_works_once(anonymous, connection, code_grant):
    first = anonymous.post(EXCHANGE, data=code_grant)
    replay = anonymous.post(EXCHANGE, data=code_grant)

    assert first.status_code == 200
    assert replay.status_code == 400
    assert replay.json() == {"error": "invalid_grant"}
    assert connection.execute("SELECT count(*) FROM agent_sessions").fetchone()[0] == 1


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"code": "a" * 43}, id="unknown code"),
        pytest.param({"code_verifier": "w" * 43}, id="wrong verifier"),
        pytest.param({"client_id": "another"}, id="other client"),
        pytest.param({"redirect_uri": "http://localhost/callback"}, id="other URI"),
    ],
)
def test_a_code_is_bound_to_its_request(anonymous, code_grant, changes):
    refused = anonymous.post(EXCHANGE, data=code_grant | changes)

    assert refused.json() == {"error": "invalid_grant"}
    assert anonymous.post(EXCHANGE, data=code_grant).status_code == 200


def test_a_code_expires_after_a_minute(anonymous, clock, code_grant):
    clock.now += 60

    assert anonymous.post(EXCHANGE, data=code_grant).json() == {
        "error": "invalid_grant"
    }


def test_a_demoted_admin_cannot_redeem_a_code(anonymous, connection, code_grant):
    connection.execute("UPDATE users SET role = 'member' WHERE id = 1")

    assert anonymous.post(EXCHANGE, data=code_grant).json() == {
        "error": "invalid_grant"
    }


@pytest.mark.parametrize(
    ("body", "content_type", "error"),
    [
        pytest.param("{}", "application/json", "invalid_request", id="JSON"),
        pytest.param("a=" + "b" * 16384, None, "invalid_request", id="too large"),
        pytest.param("code=1", None, "invalid_request", id="no grant type"),
        pytest.param(b"\xff", None, "invalid_request", id="not ASCII"),
        pytest.param(
            "grant_type=refresh_token&grant_type=refresh_token",
            None,
            "invalid_request",
            id="repeated field",
        ),
        pytest.param(
            "grant_type=refresh_token", None, "invalid_request", id="missing field"
        ),
        pytest.param(
            "grant_type=password", None, "unsupported_grant_type", id="password"
        ),
        pytest.param(
            "grant_type=refresh_token&refresh_token=a&client_id=b"
            "&resource=https://other.example.com",
            None,
            "invalid_target",
            id="other resource",
        ),
        pytest.param(
            "grant_type=refresh_token&refresh_token=a&client_id=b",
            None,
            "invalid_grant",
            id="malformed refresh token",
        ),
    ],
)
def test_token_errors_use_the_oauth_shape(anonymous, body, content_type, error):
    response = anonymous.post(
        EXCHANGE,
        content=body,
        headers={"Content-Type": content_type or "application/x-www-form-urlencoded"},
    )

    assert response.status_code == 400
    assert response.json() == {"error": error}


def test_only_digests_are_stored(connection, code_grant, agent_tokens):
    stored = "\n".join(connection.iterdump())
    family, _, secret = (
        agent_tokens["refresh_token"].removeprefix("chore_refresh_").partition(".")
    )

    for plaintext in (code_grant["code"], agent_tokens["access_token"], family, secret):
        assert plaintext not in stored
    assert sha256(agent_tokens["access_token"].encode()).hexdigest() in stored


def test_refreshing_replaces_both_tokens(anonymous, clock, agent_tokens, refresh):
    clock.now += HOUR
    renewed = refresh().json()

    assert renewed["expires_in"] == HOUR
    assert renewed["refresh_token"] != agent_tokens["refresh_token"]
    assert ping(anonymous, renewed["access_token"]) == 200
    assert ping(anonymous, agent_tokens["access_token"]) == 401
    assert refresh(renewed["refresh_token"]).status_code == 200


def test_a_second_process_gets_the_same_tokens_within_the_grace_period(
    anonymous, clock, refresh
):
    first = refresh().json()
    clock.now += GRACE - 1
    second = refresh().json()

    assert second == first | {"expires_in": HOUR - GRACE + 1}
    assert ping(anonymous, first["access_token"]) == 200


def test_reusing_a_refresh_token_later_ends_the_session(anonymous, clock, refresh):
    renewed = refresh().json()
    clock.now += GRACE
    reused = refresh()

    assert reused.json() == {"error": "invalid_grant"}
    assert ping(anonymous, renewed["access_token"]) == 401
    assert refresh(renewed["refresh_token"]).json() == {"error": "invalid_grant"}


def test_reusing_a_token_from_two_rotations_ago_ends_the_session(anonymous, refresh):
    latest = refresh(refresh().json()["refresh_token"]).json()

    assert refresh().json() == {"error": "invalid_grant"}
    assert ping(anonymous, latest["access_token"]) == 401


def test_a_guessed_refresh_token_ends_nothing(anonymous, agent_tokens, refresh):
    guessed = f"chore_refresh_{'a' * 43}.{'b' * 43}"

    assert refresh(guessed).json() == {"error": "invalid_grant"}
    assert ping(anonymous, agent_tokens["access_token"]) == 200


def test_a_refresh_token_is_bound_to_its_client(anonymous, agent_tokens, refresh):
    assert refresh(client_id="another").json() == {"error": "invalid_grant"}
    assert ping(anonymous, agent_tokens["access_token"]) == 200


def test_refreshing_never_extends_the_session(anonymous, clock, refresh):
    clock.now += SESSION - 10
    renewed = refresh().json()

    assert renewed["expires_in"] == 10
    clock.now += 10
    assert ping(anonymous, renewed["access_token"]) == 401
    assert refresh(renewed["refresh_token"]).json() == {"error": "invalid_grant"}


@pytest.mark.parametrize(
    "sql",
    [
        pytest.param("UPDATE users SET role = 'member' WHERE id = 1", id="demoted"),
        pytest.param("DELETE FROM users WHERE id = 1", id="removed"),
    ],
)
def test_losing_admin_stops_access_and_refresh(
    anonymous, connection, agent_tokens, refresh, sql
):
    renewed = refresh().json()
    connection.execute(sql)

    assert ping(anonymous, renewed["access_token"]) == 401
    assert refresh().json() == {"error": "invalid_grant"}
    assert refresh(renewed["refresh_token"]).json() == {"error": "invalid_grant"}


def test_an_access_token_is_only_for_the_address_it_was_issued_for(
    anonymous, connection, agent_tokens
):
    connection.execute("UPDATE agent_sessions SET resource = 'https://x.example.com'")

    assert ping(anonymous, agent_tokens["access_token"]) == 401


def test_agents_are_listed_and_disconnected_by_their_owner(
    admin, anonymous, sign_in, connection, clock, agent_tokens
):
    connection.execute(
        "INSERT INTO users (email, display_name, role) "
        "VALUES ('owner@example.com', 'Owner', 'admin')"
    )
    other = sign_in("owner@example.com")
    [agent] = admin.get(AGENTS).json()

    assert agent == {
        "id": agent["id"],
        "name": "Agent",
        "signedInAt": clock.now,
        "expiresAt": clock.now + SESSION,
    }
    assert other.get(AGENTS).json() == []
    assert (
        other.request("DELETE", f"{AGENTS}/{agent['id']}", json={}).status_code == 404
    )
    assert ping(anonymous, agent_tokens["access_token"]) == 200
    assert admin.request("DELETE", f"{AGENTS}/{agent['id']}", json={}).json() == agent
    assert ping(anonymous, agent_tokens["access_token"]) == 401
    assert admin.get(AGENTS).json() == []


def test_a_new_approval_clears_expired_codes_and_sessions(
    admin, connection, clock, agent_tokens, code_grant, authorization_request
):
    clock.now += SESSION
    assert admin.get(AGENTS).json() == []
    admin.post(AGENTS, json=authorization_request)

    assert connection.execute("SELECT count(*) FROM agent_sessions").fetchone()[0] == 0
    assert (
        connection.execute("SELECT count(*) FROM authorization_codes").fetchone()[0]
        == 1
    )


def test_members_cannot_connect_or_manage_agents(member, authorization_request):
    assert member.get(AGENTS).status_code == 403
    assert member.post(AGENTS, json=authorization_request).status_code == 403
    assert (
        member.post(f"{AGENTS}/preview", json=authorization_request).status_code == 403
    )
    assert member.request("DELETE", f"{AGENTS}/1", json={}).status_code == 403


def api_routes(routes: list[BaseRoute]) -> Iterator[APIRoute]:
    for route in routes:
        if isinstance(route, _IncludedRouter):
            yield from api_routes(route.original_router.routes)
        elif isinstance(route, APIRoute):
            yield route


def test_every_other_route_needs_a_google_sign_in(app, anonymous, agent_tokens):
    open_paths = {
        MCP,
        REGISTER,
        EXCHANGE,
        f"/.well-known/oauth-protected-resource{MCP}",
        "/.well-known/oauth-authorization-server",
    }
    statuses = {
        (method, route.path): anonymous.request(
            method,
            re.sub(r"{[^}]+}", "1", route.path.replace("{decision}", "approve")),
            json={},
            headers={
                "Authorization": f"Bearer {agent_tokens['access_token']}",
                "Origin": ORIGIN,
            },
        ).status_code
        for route in api_routes(app.routes)
        if route.path not in open_paths
        for method in route.methods or ()
    }

    assert ("GET", "/api/me") in statuses
    assert ("POST", AGENTS) in statuses
    assert set(statuses.values()) == {401}
