UPDATE agent_sessions
SET previous_refresh_digest = refresh_digest, refresh_digest = ?5, rotation_salt = ?6,
    rotated_at = ?4, access_digest = ?7, access_expires_at = min(?8, expires_at)
WHERE family_digest = ?1 AND refresh_digest = ?2 AND client_id = ?3 AND resource = ?9
  AND expires_at > ?4
  AND admin_id IN (SELECT id FROM users WHERE role = 'admin')
RETURNING rotation_salt, access_expires_at;
