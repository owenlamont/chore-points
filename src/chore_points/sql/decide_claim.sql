UPDATE chore_assignments
SET status = ?1
WHERE chore_id = (
    SELECT id FROM chores WHERE (id = ?2 OR uuid = ?2) AND NOT deleted
)
  AND member_id = ?3 AND status = 'submitted'
  AND NOT EXISTS (SELECT 1 FROM ledger_entries WHERE chore_id = chore_assignments.chore_id)
RETURNING member_id;
