DELETE FROM chore_assignments
WHERE chore_id = ?1
  AND (SELECT can_reassign FROM admin_chore_details WHERE id = ?1)
  AND NOT EXISTS (
    SELECT 1 FROM json_each(?2) AS requested
    WHERE NOT EXISTS (
        SELECT 1 FROM users WHERE id = requested.value AND role = 'member'
    )
)
RETURNING member_id;
