DROP VIEW admin_chore_details;
DROP VIEW member_chore_details;
DROP VIEW assignment_states;
DROP VIEW chore_states;
DROP VIEW balances;
DROP VIEW cash_out_requests;

CREATE TABLE chores_uuid (
    uuid TEXT PRIMARY KEY DEFAULT (
        lower(printf(
            '%08x-%04x-7%s-%s%s-%s',
            CAST(round(unixepoch('subsec') * 1000) AS INTEGER) >> 16,
            CAST(round(unixepoch('subsec') * 1000) AS INTEGER) & 65535,
            substr(hex(randomblob(2)), 2),
            substr('89ab', (random() & 3) + 1, 1),
            substr(hex(randomblob(2)), 2),
            hex(randomblob(6))
        ))
    ) CHECK (
        uuid GLOB '????????-????-7???-[89ab]???-????????????'
        AND length(replace(uuid, '-', '')) = 32
        AND replace(uuid, '-', '') NOT GLOB '*[^0-9a-f]*'
    ),
    -- The deployed Worker and existing clients still refer to this numeric ID.
    id INTEGER UNIQUE,
    template_id INTEGER REFERENCES chore_templates (id),
    title TEXT NOT NULL,
    points INTEGER NOT NULL CHECK (points > 0),
    assignee_id INTEGER NOT NULL REFERENCES users (id),
    due_on TEXT NOT NULL CHECK (due_on IS date(due_on)),
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'submitted', 'approved', 'rejected')
    ),
    deleted INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1)),
    due_on_override TEXT CHECK (
        due_on_override IS NULL
        OR (template_id IS NOT NULL AND due_on_override IS date(due_on_override))
    ),
    UNIQUE (template_id, due_on)
) STRICT;

INSERT INTO chores_uuid (
    rowid, id, template_id, title, points, assignee_id, due_on, status, deleted,
    due_on_override
)
SELECT id, id, template_id, title, points, assignee_id, due_on, status, deleted,
    due_on_override
FROM chores;

CREATE TABLE chore_assignments_uuid (
    chore_id INTEGER NOT NULL REFERENCES chores_uuid (id),
    member_id INTEGER NOT NULL REFERENCES users (id),
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'submitted', 'approved', 'rejected')
    ),
    PRIMARY KEY (chore_id, member_id)
) STRICT, WITHOUT ROWID;

INSERT INTO chore_assignments_uuid (chore_id, member_id, status)
SELECT chore_id, member_id, status FROM chore_assignments;

CREATE TABLE ledger_entries_uuid (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES users (id),
    points INTEGER NOT NULL,
    chore_id INTEGER REFERENCES chores_uuid (id),
    cash_out_id INTEGER UNIQUE REFERENCES cash_outs (id),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (chore_id, member_id),
    CHECK (
        (chore_id IS NOT NULL AND cash_out_id IS NULL AND points > 0)
        OR (chore_id IS NULL AND cash_out_id IS NOT NULL AND points < 0)
    )
) STRICT;

INSERT INTO ledger_entries_uuid (id, member_id, points, chore_id, cash_out_id, recorded_at)
SELECT id, member_id, points, chore_id, cash_out_id, recorded_at FROM ledger_entries;

DROP TABLE chore_assignments;
DROP TABLE ledger_entries;
DROP TABLE chores;
ALTER TABLE chores_uuid RENAME TO chores;
ALTER TABLE chore_assignments_uuid RENAME TO chore_assignments;
ALTER TABLE ledger_entries_uuid RENAME TO ledger_entries;

CREATE INDEX chore_assignments_by_member ON chore_assignments (member_id);
CREATE INDEX ledger_entries_by_member ON ledger_entries (member_id);

CREATE TRIGGER seed_chore_assignments AFTER INSERT ON chores
BEGIN
    UPDATE chores
    SET id = (SELECT COALESCE(MAX(existing.id), 0) + 1 FROM chores AS existing)
    WHERE rowid = NEW.rowid AND NEW.id IS NULL;

    INSERT INTO chore_assignments (chore_id, member_id, status)
    SELECT chore.id, assignment.member_id, NEW.status
    FROM chores AS chore
    JOIN template_assignments AS assignment ON assignment.template_id = chore.template_id
    JOIN chore_templates AS template ON template.id = assignment.template_id
    JOIN users ON users.id = assignment.member_id AND users.role = 'member'
    WHERE chore.rowid = NEW.rowid AND template.assignment_mode = 'fixed'
    UNION ALL
    SELECT id, NEW.assignee_id, NEW.status
    FROM chores
    WHERE rowid = NEW.rowid AND NOT EXISTS (
        SELECT 1 FROM chore_templates WHERE id = NEW.template_id AND assignment_mode = 'fixed'
    );
END;

CREATE TRIGGER preserve_chore_ids BEFORE UPDATE OF uuid, id ON chores
WHEN OLD.uuid IS NOT NEW.uuid OR (OLD.id IS NOT NULL AND OLD.id IS NOT NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'chore IDs are immutable');
END;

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

CREATE TRIGGER mirror_legacy_reassignment AFTER UPDATE OF assignee_id ON chores
BEGIN
    DELETE FROM chore_assignments WHERE chore_id = NEW.id;
    INSERT INTO chore_assignments VALUES (NEW.id, NEW.assignee_id, NEW.status);
END;

CREATE TRIGGER mirror_legacy_claim AFTER UPDATE OF status ON chores
BEGIN
    UPDATE chore_assignments
    SET status = NEW.status
    WHERE chore_id = NEW.id AND member_id = NEW.assignee_id AND status <> NEW.status;
END;

CREATE TRIGGER settle_chore AFTER UPDATE OF status ON chore_assignments
WHEN OLD.status = 'submitted' AND NEW.status IN ('approved', 'rejected')
BEGIN
    INSERT INTO ledger_entries (member_id, points, chore_id)
    SELECT
        assignment.member_id,
        chore.points / COUNT(*) OVER () + (chore.points % COUNT(*) OVER () > 0),
        chore.id
    FROM chore_assignments AS assignment
    JOIN chores AS chore ON chore.id = assignment.chore_id
    WHERE assignment.chore_id = NEW.chore_id
      AND assignment.status = 'approved'
      AND NOT EXISTS (
          SELECT 1 FROM chore_assignments AS pending
          WHERE pending.chore_id = NEW.chore_id AND pending.status = 'submitted'
      )
      AND NOT EXISTS (SELECT 1 FROM ledger_entries WHERE chore_id = NEW.chore_id);
END;

CREATE VIEW chore_states AS
SELECT
    id,
    template_id,
    title,
    points,
    assignee_id,
    due_on,
    CASE
        WHEN status = 'open' AND EXISTS (
            SELECT 1
            FROM chores AS later
            WHERE
                later.template_id = chores.template_id
                AND later.due_on > chores.due_on
        ) THEN 'expired'
        ELSE status
    END AS status
FROM chores;

CREATE VIEW assignment_states AS
SELECT
    assignment.chore_id,
    assignment.member_id,
    users.display_name,
    CASE
        WHEN assignment.status = 'open' AND EXISTS (
            SELECT 1 FROM chores AS later
            WHERE later.template_id = chore.template_id AND later.due_on > chore.due_on
        ) AND NOT EXISTS (
            SELECT 1 FROM ledger_entries WHERE chore_id = chore.id
        ) THEN 'expired'
        ELSE assignment.status
    END AS status,
    EXISTS (SELECT 1 FROM ledger_entries WHERE chore_id = chore.id) AS settled,
    credit.points AS credited_points
FROM chore_assignments AS assignment
JOIN chores AS chore ON chore.id = assignment.chore_id
JOIN users ON users.id = assignment.member_id
LEFT JOIN ledger_entries AS credit
    ON credit.chore_id = assignment.chore_id AND credit.member_id = assignment.member_id
WHERE NOT chore.deleted;

CREATE VIEW admin_chore_details AS
SELECT
    chore.id, chore.template_id, chore.title, chore.points,
    COALESCE(chore.due_on_override, chore.due_on) AS due_on,
    MAX(state.settled) AS settled,
    MIN(state.status = 'open' AND NOT state.settled) AS can_reassign,
    NOT MAX(state.settled) AND MAX(state.status <> 'expired') AS can_edit,
    template.assignment_mode,
    json_group_array(json_object(
        'id', state.member_id,
        'displayName', state.display_name,
        'status', state.status,
        'creditedPoints', state.credited_points
    ) ORDER BY state.member_id) AS assignments
FROM chores AS chore
JOIN assignment_states AS state ON state.chore_id = chore.id
LEFT JOIN chore_templates AS template ON template.id = chore.template_id
GROUP BY chore.id;

CREATE VIEW member_chore_details AS
SELECT
    chore.id, chore.template_id, chore.title, chore.points,
    COALESCE(chore.due_on_override, chore.due_on) AS due_on,
    state.member_id, state.status, state.settled, state.credited_points,
    state.status IN ('open', 'rejected') AND NOT state.settled AS can_submit,
    (
        SELECT json_group_array(users.display_name ORDER BY users.display_name)
        FROM chore_assignments AS other
        JOIN users ON users.id = other.member_id
        WHERE other.chore_id = chore.id AND other.member_id <> state.member_id
    ) AS co_assignee_names
FROM chores AS chore
JOIN assignment_states AS state ON state.chore_id = chore.id;

CREATE VIEW admin_chore_details_with_uuid AS
SELECT detail.*, chore.uuid
FROM admin_chore_details AS detail
JOIN chores AS chore ON chore.id = detail.id;

CREATE VIEW member_chore_details_with_uuid AS
SELECT detail.*, chore.uuid
FROM member_chore_details AS detail
JOIN chores AS chore ON chore.id = detail.id;
