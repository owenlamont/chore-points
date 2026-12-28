INSERT INTO template_assignments (template_id, member_id)
SELECT last_insert_rowid(), value FROM json_each(?1)
WHERE changes() = 1 AND key > 0;
