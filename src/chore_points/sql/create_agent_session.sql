INSERT INTO agent_sessions (
    admin_id, client_id, resource, created_at, expires_at,
    access_digest, access_expires_at, family_digest, refresh_digest
)
VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9);
