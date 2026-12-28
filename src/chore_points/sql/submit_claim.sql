UPDATE chore_assignments
SET status = 'submitted'
WHERE chore_id = ?1 AND member_id = ?2
  AND (SELECT can_submit FROM member_chore_details WHERE id = ?1 AND member_id = ?2)
RETURNING member_id;
