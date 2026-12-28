SELECT rotation_salt, access_expires_at
FROM agent_sessions
WHERE family_digest = ?1 AND previous_refresh_digest = ?2 AND client_id = ?3
  AND resource = ?6 AND rotated_at > ?5 AND expires_at > ?4
  AND admin_id IN (SELECT id FROM users WHERE role = 'admin');
