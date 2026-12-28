INSERT INTO chore_assignments (chore_id, member_id)
SELECT ?1, value FROM json_each(?2) WHERE changes() > 0;
