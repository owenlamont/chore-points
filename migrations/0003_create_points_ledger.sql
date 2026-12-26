CREATE TABLE cash_outs (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES users (id),
    points INTEGER NOT NULL CHECK (points > 0),
    cents_per_point INTEGER NOT NULL CHECK (cents_per_point > 0),
    requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE INDEX cash_outs_by_member ON cash_outs (member_id);

CREATE TABLE ledger_entries (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES users (id),
    points INTEGER NOT NULL,
    -- Each entry has one source: an approved chore, or a cash-out that was paid.
    chore_id INTEGER UNIQUE REFERENCES chores (id),
    cash_out_id INTEGER UNIQUE REFERENCES cash_outs (id),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (
        (chore_id IS NOT NULL AND cash_out_id IS NULL AND points > 0)
        OR (chore_id IS NULL AND cash_out_id IS NOT NULL AND points < 0)
    )
) STRICT;

CREATE INDEX ledger_entries_by_member ON ledger_entries (member_id);

CREATE TRIGGER ledger_entries_refuse_update BEFORE UPDATE ON ledger_entries
BEGIN
    SELECT RAISE(ABORT, 'ledger entries are append-only');
END;

CREATE TRIGGER ledger_entries_refuse_delete BEFORE DELETE ON ledger_entries
BEGIN
    SELECT RAISE(ABORT, 'ledger entries are append-only');
END;

CREATE VIEW cash_out_requests AS
SELECT
    id,
    member_id,
    points,
    cents_per_point,
    EXISTS (
        SELECT 1 FROM ledger_entries WHERE cash_out_id = cash_outs.id
    ) AS paid
FROM cash_outs;

CREATE VIEW balances AS
SELECT
    id AS member_id,
    -- Never falls: cashing in lowers `points` only.
    (
        SELECT COALESCE(SUM(points), 0)
        FROM ledger_entries
        WHERE member_id = users.id AND chore_id IS NOT NULL
    ) AS earned_points,
    (
        SELECT COALESCE(SUM(points), 0)
        FROM ledger_entries
        WHERE member_id = users.id
    ) AS points,
    (
        SELECT COALESCE(SUM(points), 0)
        FROM cash_out_requests
        WHERE member_id = users.id AND NOT paid
    ) AS requested_points
FROM users;
