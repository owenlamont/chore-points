DELETE FROM chore_assignments
WHERE chore_id IN (SELECT id FROM editable)
RETURNING member_id;
