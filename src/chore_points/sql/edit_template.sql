UPDATE chore_templates
SET title = COALESCE(?2, title), points = COALESCE(?3, points)
WHERE id IN (SELECT template_id FROM editable);
