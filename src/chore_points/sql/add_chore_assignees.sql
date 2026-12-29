INSERT INTO chore_assignments (chore_id, member_id)
SELECT chores.id, value FROM chores CROSS JOIN json_each(?1)
WHERE chores.rowid = last_insert_rowid() AND key > 0 AND NOT EXISTS (
    SELECT 1 FROM json_each(?1) AS requested
    WHERE NOT EXISTS (
        SELECT 1 FROM users WHERE id = requested.value AND role = 'member'
    )
);
