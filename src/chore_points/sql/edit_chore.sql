UPDATE chores
SET
    title = COALESCE(?2, title),
    points = COALESCE(?3, points),
    due_on = CASE WHEN template_id IS NULL THEN COALESCE(?4, due_on) ELSE due_on END,
    due_on_override = CASE
        WHEN template_id IS NOT NULL THEN COALESCE(?4, due_on_override)
    END
WHERE id IN (SELECT id FROM editable)
RETURNING id;
