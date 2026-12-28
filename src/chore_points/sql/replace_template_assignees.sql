INSERT INTO template_assignments (template_id, member_id)
SELECT template_id, requested.value
FROM editable CROSS JOIN json_each(?5) AS requested;
