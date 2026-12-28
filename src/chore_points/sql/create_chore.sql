INSERT INTO chores (title, points, assignee_id, due_on)
SELECT ?1, ?2, json_extract(?3, '$[0]'), ?4
WHERE NOT EXISTS (
    SELECT 1 FROM json_each(?3) AS requested
    WHERE NOT EXISTS (
        SELECT 1 FROM users WHERE id = requested.value AND role = 'member'
    )
)
RETURNING id;
