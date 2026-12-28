INSERT INTO chores (template_id, title, points, assignee_id, due_on)
SELECT id, title, points, assignee_id, starts_on
FROM chore_templates
WHERE id = last_insert_rowid()
  AND NOT EXISTS (
    SELECT 1 FROM json_each(?1) AS requested
    WHERE NOT EXISTS (
        SELECT 1 FROM users WHERE id = requested.value AND role = 'member'
    )
)
RETURNING id;
