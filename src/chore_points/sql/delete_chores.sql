UPDATE chores
SET deleted = 1
WHERE NOT deleted AND id IN (
    SELECT chosen.id FROM chores AS chosen
    WHERE (chosen.id = ?1 OR chosen.uuid = ?1) AND NOT ?2
    UNION
    SELECT later.id
    FROM chores AS chosen
    JOIN chores AS later
        ON later.template_id = chosen.template_id AND later.due_on >= chosen.due_on
    WHERE (chosen.id = ?1 OR chosen.uuid = ?1) AND ?2 AND NOT chosen.deleted
)
RETURNING id;
