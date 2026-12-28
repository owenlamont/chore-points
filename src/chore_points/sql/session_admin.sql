SELECT users.id, users.display_name, users.role
FROM agent_sessions
JOIN users ON users.id = agent_sessions.admin_id
WHERE access_digest = ? AND access_expires_at > ? AND resource = ?
  AND users.role = 'admin';
