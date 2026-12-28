DELETE FROM template_assignments
WHERE template_id IN (SELECT template_id FROM editable)
  AND json_array_length(?5) > 0;
