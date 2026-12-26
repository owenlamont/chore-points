import sqlite3

from pydantic import ValidationError
import pytest
from seed_users import render_seed_sql


def test_seeding_twice_updates_users_without_duplicating_them(
    connection: sqlite3.Connection,
) -> None:
    connection.execute("DELETE FROM users")
    connection.executescript(
        render_seed_sql(
            """[
            {"email": "Pat@Example.com", "displayName": "Pat O'Neil", "role": "member"},
            {"email": "sam@example.com", "displayName": "Sam", "role": "member"}
            ]"""
        )
    )

    connection.executescript(
        render_seed_sql(
            '[{"email": "pat@example.com", "displayName": "Pat", "role": "admin"}]'
        )
    )

    rows = connection.execute(
        "SELECT email, display_name, role FROM users ORDER BY email"
    )
    assert [tuple(row) for row in rows] == [
        ("pat@example.com", "Pat", "admin"),
        ("sam@example.com", "Sam", "member"),
    ]


def test_unknown_role_is_rejected_before_any_sql_is_built() -> None:
    with pytest.raises(ValidationError, match="role"):
        render_seed_sql('[{"email": "a@b.c", "displayName": "A", "role": "owner"}]')
