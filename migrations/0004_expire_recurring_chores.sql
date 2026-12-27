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
