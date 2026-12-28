ALTER TABLE chores ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1));
ALTER TABLE chore_templates ADD COLUMN stopped INTEGER NOT NULL DEFAULT 0 CHECK (stopped IN (0, 1));

ALTER TABLE chores ADD COLUMN due_on_override TEXT CHECK (
    due_on_override IS NULL
    OR (template_id IS NOT NULL AND due_on_override IS date(due_on_override))
);

DROP VIEW admin_chore_details;
DROP VIEW member_chore_details;

DROP VIEW assignment_states;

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
