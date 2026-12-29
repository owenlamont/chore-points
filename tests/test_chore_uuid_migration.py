from contextlib import closing
from itertools import starmap
from pathlib import Path
import sqlite3
from typing import Final
from uuid import UUID


_MIGRATIONS: Final = Path(__file__).resolve().parents[1] / "migrations"


def test_chore_uuid_upgrade_keeps_history_and_legacy_writes() -> None:
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        for path in sorted(_MIGRATIONS.glob("000[1-9]_*.sql")):
            connection.executescript(path.read_text(encoding="utf-8"))
        connection.executescript("""
            INSERT INTO users VALUES
                (2, 'first@example.com', 'First', 'member'),
                (3, 'second@example.com', 'Second', 'member');
            INSERT INTO chores (id, title, points, assignee_id, due_on) VALUES
                (7, 'Finished', 5, 2, '2026-03-01'),
                (27, 'To do', 3, 3, '2026-03-02');
            UPDATE chore_assignments SET status = 'submitted' WHERE chore_id = 7;
            UPDATE chore_assignments SET status = 'approved' WHERE chore_id = 7;
            UPDATE chores SET deleted = 1 WHERE id = 7;
            INSERT INTO cash_outs (id, member_id, points, cents_per_point)
            VALUES (1, 2, 2, 1);
            INSERT INTO ledger_entries (member_id, points, cash_out_id)
            VALUES (2, -2, 1);
        """)
        ledger = connection.execute(
            "SELECT * FROM ledger_entries ORDER BY id"
        ).fetchall()
        balances = connection.execute(
            "SELECT * FROM balances ORDER BY member_id"
        ).fetchall()
        chores = connection.execute(
            "SELECT * FROM admin_chore_details ORDER BY id"
        ).fetchall()
        upgrade = _MIGRATIONS / "0010_uuidv7_chore_primary_key.sql"

        connection.executescript(upgrade.read_text(encoding="utf-8"))

        assert connection.execute(
            "SELECT name FROM pragma_table_info('chores') WHERE pk = 1"
        ).fetchall() == [("uuid",)]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert (
            connection.execute("SELECT * FROM ledger_entries ORDER BY id").fetchall()
            == ledger
        )
        assert (
            connection.execute("SELECT * FROM balances ORDER BY member_id").fetchall()
            == balances
        )
        assert (
            connection.execute(
                "SELECT * FROM admin_chore_details ORDER BY id"
            ).fetchall()
            == chores
        )
        assert connection.execute(
            "SELECT id, deleted FROM chores ORDER BY id"
        ).fetchall() == [(7, 1), (27, 0)]

        inserted = connection.execute(
            "INSERT INTO chores (title, points, assignee_id, due_on) "
            "VALUES ('New', 4, 3, '2026-03-03') RETURNING id"
        ).fetchall()
        assert len(inserted) == 1
        assert connection.execute(
            "SELECT id FROM admin_chore_details WHERE id = last_insert_rowid()"
        ).fetchone() == (28,)
        ids = set(starmap(UUID, connection.execute("SELECT uuid FROM chores")))
        assert len(ids) == 3
        assert {uuid.version for uuid in ids} == {7}
