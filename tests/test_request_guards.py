from collections.abc import Callable

from fastapi.testclient import TestClient
import pytest


@pytest.mark.parametrize(
    ("origin", "content_type", "expected_status"),
    [
        pytest.param(
            "https://chores.example.com",
            "application/json; charset=utf-8",
            201,
            id="same origin JSON",
        ),
        pytest.param(
            "https://evil.example.com", "application/json", 403, id="foreign origin"
        ),
        pytest.param("null", "application/json", 403, id="opaque origin"),
        pytest.param(
            "https://chores.example.com", "text/plain", 415, id="simple form body"
        ),
    ],
)
def test_writes_need_a_matching_origin_and_a_json_body(
    anonymous: TestClient,
    make_token: Callable[..., str],
    origin: str,
    content_type: str,
    expected_status: int,
) -> None:
    response = anonymous.post(
        "/api/admin/chores",
        content='{"title":"Bins","points":1,"dueOn":"2026-11-01","assigneeIds":[2]}',
        headers={
            "Authorization": f"Bearer {make_token(email='admin@example.com')}",
            "Origin": origin,
            "Content-Type": content_type,
        },
    )

    assert response.status_code == expected_status


def test_responses_carry_security_headers_even_when_refused(
    anonymous: TestClient,
) -> None:
    headers = anonymous.get("/api/me").headers

    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["Strict-Transport-Security"] == "max-age=31536000"
    assert headers["Cache-Control"] == "no-store"
