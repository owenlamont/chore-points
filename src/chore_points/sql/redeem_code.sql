DELETE FROM authorization_codes
WHERE digest = ?1 AND client_id = ?2 AND redirect_uri = ?3 AND code_challenge = ?4
  AND resource = ?5 AND expires_at > ?6
  AND admin_id IN (SELECT id FROM users WHERE role = 'admin')
RETURNING admin_id;
