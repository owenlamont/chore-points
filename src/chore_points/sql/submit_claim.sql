UPDATE chore_assignments
SET status = 'submitted'
WHERE chore_id = (
    SELECT id FROM member_chore_details_with_uuid
    WHERE (id = ?1 OR uuid = ?1) AND member_id = ?2 AND can_submit
) AND member_id = ?2
RETURNING member_id;
