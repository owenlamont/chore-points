WITH editable AS (
    SELECT id, template_id
    FROM admin_chore_details_with_uuid
    WHERE (id = ?1 OR uuid = ?1) AND can_edit
      AND (NOT ?6 OR (template_id IS NOT NULL AND (
          json_array_length(?5) = 0 OR assignment_mode = 'fixed'
      )))
      AND (json_array_length(?5) = 0 OR can_reassign)
      AND NOT EXISTS (
          SELECT 1 FROM json_each(?5) AS requested
          WHERE NOT EXISTS (
              SELECT 1 FROM users WHERE id = requested.value AND role = 'member'
          )
      )
)
