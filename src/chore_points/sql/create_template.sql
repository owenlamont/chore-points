INSERT INTO chore_templates (title, points, assignee_id, starts_on, every_days, assignment_mode)
SELECT ?1, ?2, json_extract(?3, '$[0]'), ?4, ?5, ?6
WHERE NOT EXISTS (
    SELECT 1 FROM json_each(?3) AS requested
    WHERE NOT EXISTS (
        SELECT 1 FROM users WHERE id = requested.value AND role = 'member'
    )
)
RETURNING id;
