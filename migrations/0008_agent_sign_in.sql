DROP TABLE mcp_tokens;

CREATE TABLE authorization_codes (
    digest TEXT PRIMARY KEY CHECK (length(digest) = 64),
    admin_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    client_id TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    code_challenge TEXT NOT NULL,
    resource TEXT NOT NULL,
    expires_at INTEGER NOT NULL
) STRICT;

-- The last three columns are NULL until the first refresh.
CREATE TABLE agent_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    client_id TEXT NOT NULL,
    resource TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL CHECK (expires_at - created_at BETWEEN 1 AND 1209600),
    access_digest TEXT NOT NULL UNIQUE CHECK (length(access_digest) = 64),
    access_expires_at INTEGER NOT NULL CHECK (access_expires_at <= expires_at),
    family_digest TEXT NOT NULL UNIQUE CHECK (length(family_digest) = 64),
    refresh_digest TEXT NOT NULL CHECK (length(refresh_digest) = 64),
    previous_refresh_digest TEXT CHECK (length(previous_refresh_digest) = 64),
    rotation_salt TEXT,
    rotated_at INTEGER,
    CHECK ((previous_refresh_digest IS NULL) = (rotation_salt IS NULL)),
    CHECK ((previous_refresh_digest IS NULL) = (rotated_at IS NULL))
) STRICT;

CREATE INDEX authorization_codes_admin ON authorization_codes (admin_id);
CREATE INDEX agent_sessions_admin ON agent_sessions (admin_id);
