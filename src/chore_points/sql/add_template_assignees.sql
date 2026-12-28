INSERT INTO template_assignments (template_id, member_id)
SELECT last_insert_rowid(), value FROM json_each(?1)
WHERE key > 0 AND NOT EXISTS (
    SELECT 1 FROM json_each(?1) AS requested
    WHERE NOT EXISTS (
        SELECT 1 FROM users WHERE id = requested.value AND role = 'member'
    )
);
