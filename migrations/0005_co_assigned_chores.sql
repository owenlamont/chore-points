DROP VIEW balances;
DROP VIEW cash_out_requests;

CREATE TABLE ledger_entries_new (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES users (id),
    points INTEGER NOT NULL,
    chore_id INTEGER REFERENCES chores (id),
    cash_out_id INTEGER UNIQUE REFERENCES cash_outs (id),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (chore_id, member_id),
    CHECK (
        (chore_id IS NOT NULL AND cash_out_id IS NULL AND points > 0)
        OR (chore_id IS NULL AND cash_out_id IS NOT NULL AND points < 0)
    )
) STRICT;

INSERT INTO ledger_entries_new (id, member_id, points, chore_id, cash_out_id, recorded_at)
SELECT id, member_id, points, chore_id, cash_out_id, recorded_at FROM ledger_entries;

DROP TABLE ledger_entries;
ALTER TABLE ledger_entries_new RENAME TO ledger_entries;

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

CREATE TABLE template_assignments (
    template_id INTEGER NOT NULL REFERENCES chore_templates (id),
    member_id INTEGER NOT NULL REFERENCES users (id),
    PRIMARY KEY (template_id, member_id)
) STRICT, WITHOUT ROWID;

CREATE TABLE chore_assignments (
    chore_id INTEGER NOT NULL REFERENCES chores (id),
    member_id INTEGER NOT NULL REFERENCES users (id),
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'submitted', 'approved', 'rejected')
    ),
    PRIMARY KEY (chore_id, member_id)
) STRICT, WITHOUT ROWID;

CREATE INDEX chore_assignments_by_member ON chore_assignments (member_id);

INSERT INTO template_assignments
SELECT id, assignee_id FROM chore_templates;

INSERT INTO chore_assignments
SELECT id, assignee_id, status FROM chores;

CREATE TRIGGER seed_template_assignments AFTER INSERT ON chore_templates
BEGIN
    INSERT INTO template_assignments VALUES (NEW.id, NEW.assignee_id);
END;

CREATE TRIGGER seed_chore_assignments AFTER INSERT ON chores
BEGIN
    INSERT INTO chore_assignments (chore_id, member_id, status)
    SELECT NEW.id, member_id, NEW.status
    FROM template_assignments
    JOIN chore_templates ON chore_templates.id = template_id
    JOIN users ON users.id = member_id AND role = 'member'
    WHERE template_id = NEW.template_id AND assignment_mode = 'fixed'
    UNION ALL
    SELECT NEW.id, NEW.assignee_id, NEW.status
    WHERE NOT EXISTS (
        SELECT 1 FROM chore_templates WHERE id = NEW.template_id AND assignment_mode = 'fixed'
    );
END;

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
    ON credit.chore_id = assignment.chore_id AND credit.member_id = assignment.member_id;

CREATE VIEW admin_chore_details AS
SELECT
    chore.id, chore.template_id, chore.title, chore.points, chore.due_on,
    MAX(state.settled) AS settled,
    MIN(state.status = 'open' AND NOT state.settled) AS can_reassign,
    json_group_array(json_object(
        'id', state.member_id,
        'displayName', state.display_name,
        'status', state.status,
        'creditedPoints', state.credited_points
    ) ORDER BY state.member_id) AS assignments
FROM chores AS chore
JOIN assignment_states AS state ON state.chore_id = chore.id
GROUP BY chore.id;

CREATE VIEW member_chore_details AS
SELECT
    chore.id, chore.template_id, chore.title, chore.points, chore.due_on,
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

CREATE VIEW recurring_templates AS
SELECT
    template.id, template.every_days, template.starts_on, template.assignment_mode,
    json_group_array(assignment.member_id ORDER BY assignment.member_id) AS assignee_ids
FROM chore_templates AS template
JOIN template_assignments AS assignment ON assignment.template_id = template.id
GROUP BY template.id;
