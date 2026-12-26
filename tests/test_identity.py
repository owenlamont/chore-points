from collections.abc import Callable

from conftest import ADMIN_EMAIL, CERTS_URL, CertsEndpoint, YEAR_2000, YEAR_2100
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt
import pytest
from pytest_mock import MockerFixture


type MakeToken = Callable[..., str]


def _get_me(client: TestClient, token: str) -> int:
    response = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    return response.status_code


def test_known_user_is_resolved_from_the_token_email(
    anonymous: TestClient, make_token: MakeToken
) -> None:
    token = make_token(email=ADMIN_EMAIL.title())

    response = anonymous.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"id": 1, "displayName": "Admin", "role": "admin"}


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param({"aud": "another-app"}, id="another application's audience"),
        pytest.param({"iss": "https://evil.example.com"}, id="foreign issuer"),
        pytest.param({"exp": YEAR_2000}, id="expired"),
        pytest.param({"nbf": YEAR_2100}, id="not valid yet"),
        pytest.param({"exp": None}, id="no expiry"),
        pytest.param({"email": None}, id="no email"),
        pytest.param({"email_verified": False}, id="unverified email"),
        pytest.param({"email_verified": None}, id="unknown email verification"),
        pytest.param({"key_id": "unpublished"}, id="unpublished signing key"),
    ],
)
def test_token_with_wrong_claims_is_unauthorised(
    anonymous: TestClient, make_token: MakeToken, claims: dict[str, str | int]
) -> None:
    assert _get_me(anonymous, make_token(**claims)) == 401


def test_issuer_without_a_scheme_is_accepted(
    anonymous: TestClient, make_token: MakeToken
) -> None:
    assert _get_me(anonymous, make_token(iss="accounts.google.com")) == 200


def test_token_signed_by_another_key_is_unauthorised(
    anonymous: TestClient, make_token: MakeToken, other_key: rsa.RSAPrivateKey
) -> None:
    assert _get_me(anonymous, make_token(key=other_key)) == 401


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("", id="missing"),
        pytest.param("not.a.token", id="malformed"),
        pytest.param(
            jwt.encode({}, "", algorithm="none", headers={"kid": "current"}),
            id="unsigned",
        ),
    ],
)
def test_request_without_a_signed_token_is_unauthorised(
    anonymous: TestClient, token: str
) -> None:
    assert _get_me(anonymous, token) == 401


def test_verified_email_outside_the_household_is_forbidden(
    anonymous: TestClient, make_token: MakeToken
) -> None:
    assert _get_me(anonymous, make_token(email="stranger@example.com")) == 403


def test_signing_keys_are_fetched_once_while_fresh(
    anonymous: TestClient, make_token: MakeToken, certs: CertsEndpoint
) -> None:
    _get_me(anonymous, make_token())
    _get_me(anonymous, make_token())

    assert certs.requested_urls == [CERTS_URL]


def test_rotated_signing_key_is_picked_up(
    anonymous: TestClient,
    make_token: MakeToken,
    certs: CertsEndpoint,
    other_key: rsa.RSAPrivateKey,
) -> None:
    _get_me(anonymous, make_token())
    certs.keys["next"] = other_key

    assert _get_me(anonymous, make_token(key=other_key, key_id="next")) == 200


def test_withdrawn_signing_key_stops_working_once_the_cache_ages_out(
    anonymous: TestClient,
    make_token: MakeToken,
    certs: CertsEndpoint,
    mocker: MockerFixture,
) -> None:
    clock = mocker.patch("chore_points.identity.time.monotonic", return_value=10_000.0)
    _get_me(anonymous, make_token())
    certs.keys.clear()
    clock.return_value += 3601.0

    assert _get_me(anonymous, make_token()) == 401
