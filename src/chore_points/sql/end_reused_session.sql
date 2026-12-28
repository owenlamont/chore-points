DELETE FROM agent_sessions
WHERE family_digest = ?1 AND refresh_digest <> ?2
  AND (previous_refresh_digest IS NOT ?2 OR rotated_at <= ?3);
