UPDATE chore_assignments
SET status = ?1
WHERE chore_id = ?2 AND member_id = ?3 AND status = 'submitted'
  AND EXISTS (SELECT 1 FROM chores WHERE id = ?2 AND NOT deleted)
  AND NOT EXISTS (SELECT 1 FROM ledger_entries WHERE chore_id = ?2)
RETURNING member_id;
