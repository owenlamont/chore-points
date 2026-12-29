INSERT INTO chore_assignments (chore_id, member_id)
SELECT chores.id, requested.value
FROM chores CROSS JOIN json_each(?2) AS requested
WHERE (chores.id = ?1 OR chores.uuid = ?1)
  AND NOT EXISTS (SELECT 1 FROM chore_assignments WHERE chore_id = chores.id);
