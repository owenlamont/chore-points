"""Create or update the household's users in D1 from a 1Password secret.

The secret holds a JSON list such as
`[{"email": "a@example.com", "displayName": "A", "role": "admin"}]`.
"""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, StringConstraints, TypeAdapter
from pydantic.alias_generators import to_camel

from chore_points.identity import Role


class SeedUser(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", alias_generator=to_camel, serialize_by_alias=True
    )

    email: Annotated[
        str,
        StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^\S+@\S+$"),
    ]
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    role: Role


_SEED_USERS: Final = TypeAdapter(tuple[SeedUser, ...])


def render_seed_sql(users_json: str) -> str:
    """Build an upsert that adds or updates the listed users and leaves others alone.

    Args:
        users_json: A JSON list of users.

    Returns:
        One SQL statement, safe to rerun.
    """
    users = _SEED_USERS.dump_json(_SEED_USERS.validate_json(users_json)).decode()
    literal = users.replace("'", "''")
    return f"""
INSERT INTO users (email, display_name, role)
SELECT value ->> 'email', value ->> 'displayName', value ->> 'role'
FROM json_each('{literal}')
WHERE true
ON CONFLICT (email) DO UPDATE
SET display_name = excluded.display_name, role = excluded.role;
"""  # ruff: ignore[suspicious-sql-string-construction] - wrangler takes no bound values; quotes are doubled above


def _run(program: str, *arguments: str, capture_output: bool = False) -> str:
    executable = shutil.which(program)
    if executable is None:
        raise SystemExit(f"{program} is not on PATH")
    completed = subprocess.run(
        [executable, *arguments],
        check=True,
        encoding="utf-8",
        stdout=subprocess.PIPE if capture_output else None,
    )
    return completed.stdout or ""


def main() -> None:
    """Seed the local database, or the deployed one with `--remote`."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("secret", help="1Password reference, op://vault/item/field")
    parser.add_argument("--remote", action="store_true", help="seed the deployed D1")
    arguments = parser.parse_args()
    sql = render_seed_sql(_run("op", "read", arguments.secret, capture_output=True))
    target = "--remote" if arguments.remote else "--local"
    with tempfile.TemporaryDirectory() as directory:
        sql_file = Path(directory, "seed.sql")
        sql_file.write_text(sql, encoding="utf-8")
        _run(
            *("pnpm", "exec", "wrangler", "d1", "execute", "chore-points"),
            *(target, "--yes", "--file", str(sql_file)),
        )


if __name__ == "__main__":
    main()
