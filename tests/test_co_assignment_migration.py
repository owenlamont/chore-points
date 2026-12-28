from pathlib import Path
import sqlite3


MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def test_upgrade_preserves_ledger_and_balances_and_accepts_legacy_writes() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    previous = sorted(MIGRATIONS.glob("000[1-4]_*.sql"))
    for migration in previous:
        connection.executescript(migration.read_text(encoding="utf-8"))
    connection.executescript("""
        INSERT INTO users VALUES
            (2, 'first@example.com', 'First', 'member'),
            (3, 'second@example.com', 'Second', 'member');
        INSERT INTO chores VALUES
            (1, NULL, 'Existing', 7, 2, '2026-03-01', 'approved'),
            (2, NULL, 'Open', 5, 2, '2026-03-01', 'open'),
            (3, NULL, 'Submitted', 3, 2, '2026-03-01', 'submitted'),
            (4, NULL, 'Rejected', 5, 2, '2026-03-01', 'rejected');
        INSERT INTO cash_outs VALUES
            (1, 2, 2, 1, '2026-03-01'), (2, 2, 1, 1, '2026-03-01');
        INSERT INTO ledger_entries VALUES
            (9, 2, 7, 1, NULL, '2026-03-01'),
            (11, 2, -2, NULL, 1, '2026-03-02');
    """)
    ledger_sql = "SELECT * FROM ledger_entries ORDER BY id"
    ledger = connection.execute(ledger_sql).fetchall()
    balances = connection.execute(
        "SELECT * FROM balances ORDER BY member_id"
    ).fetchall()

    upgrade = MIGRATIONS / "0005_co_assigned_chores.sql"
    connection.executescript(upgrade.read_text(encoding="utf-8"))

    assert (
        connection.execute("SELECT * FROM ledger_entries ORDER BY id").fetchall()
        == ledger
    )
    assert (
        connection.execute("SELECT * FROM balances ORDER BY member_id").fetchall()
        == balances
    )
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert connection.execute(
        "SELECT chore_id, member_id, status FROM chore_assignments ORDER BY chore_id"
    ).fetchall() == [
        (1, 2, "approved"),
        (2, 2, "open"),
        (3, 2, "submitted"),
        (4, 2, "rejected"),
    ]

    replay_legacy_statements(connection)

    assert connection.execute(
        "SELECT chore_id, member_id, status FROM chore_assignments WHERE chore_id >= 5 "
        "ORDER BY chore_id"
    ).fetchall() == [(5, 3, "approved"), (6, 2, "open"), (7, 2, "open")]
    assert connection.execute("SELECT * FROM template_assignments").fetchall() == [
        (1, 2)
    ]
    assert connection.execute(
        "SELECT member_id, points FROM ledger_entries WHERE chore_id = 5"
    ).fetchall() == [(3, 5)]
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def replay_legacy_statements(connection: sqlite3.Connection) -> None:
    connection.execute(
        "INSERT INTO chores (title, points, assignee_id, due_on) "
        "SELECT ?, ?, id, ? FROM users WHERE id = ? AND role = 'member' "
        "RETURNING id, template_id, title, points, assignee_id, due_on, status",
        ("One-off", 5, "2026-03-02", 2),
    ).fetchall()
    connection.execute(
        "UPDATE chores SET assignee_id = users.id FROM users "
        "WHERE chores.id = (SELECT id FROM chore_states "
        "WHERE id = ? AND status = 'open') "
        "AND users.id = ? AND role = 'member' "
        "RETURNING id, template_id, title, points, assignee_id, due_on, status",
        (5, 3),
    ).fetchall()
    submit = (
        "UPDATE chores SET status = 'submitted' "
        "WHERE id = (SELECT id FROM chore_states "
        "WHERE id = ? AND assignee_id = ? AND status IN ('open', 'rejected')) "
        "RETURNING id, template_id, title, points, assignee_id, due_on, status"
    )
    decide = (
        "UPDATE chores SET status = ? WHERE id = ? AND status = 'submitted' "
        "RETURNING id, template_id, title, points, assignee_id, due_on, status"
    )
    connection.execute(submit, (5, 3)).fetchall()
    connection.execute(decide, ("rejected", 5)).fetchall()
    assert connection.execute(
        "SELECT status FROM chore_assignments WHERE chore_id = 5"
    ).fetchone() == ("rejected",)
    connection.execute(submit, (5, 3)).fetchall()
    with connection:
        connection.execute(
            "INSERT INTO ledger_entries (member_id, points, chore_id) "
            "SELECT assignee_id, points, id FROM chores "
            "WHERE id = ? AND status = 'submitted'",
            (5,),
        )
        connection.execute(decide, ("approved", 5)).fetchall()
    with connection:
        connection.execute(
            "INSERT INTO chore_templates "
            "(title, points, every_days, starts_on, assignment_mode, assignee_id) "
            "SELECT ?, ?, ?, ?, ?, id FROM users WHERE id = ? AND role = 'member'",
            ("Recurring", 4, 7, "2026-03-02", "fixed", 2),
        )
        connection.execute(
            "INSERT INTO chores (template_id, title, points, assignee_id, due_on) "
            "SELECT template.id, title, points, assignee_id, starts_on "
            "FROM chore_templates AS template JOIN users ON users.id = assignee_id "
            "WHERE assignee_id = ? AND role = 'member' "
            "ORDER BY template.id DESC LIMIT 1 "
            "RETURNING id, template_id, title, points, assignee_id, due_on, status",
            (2,),
        ).fetchall()
    connection.execute(
        "INSERT INTO chores (template_id, title, points, assignee_id, due_on) "
        "SELECT id, title, points, ?, ? FROM chore_templates WHERE id = ? "
        "ON CONFLICT (template_id, due_on) DO NOTHING RETURNING id",
        (2, "2026-03-09", 1),
    ).fetchall()
