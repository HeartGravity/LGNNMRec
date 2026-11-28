BEGIN;

CREATE TABLE IF NOT EXISTS lightgnn.app_sessions (
    token_digest bytea PRIMARY KEY CHECK (octet_length(token_digest) = 32),
    app_user_id bigint NOT NULL REFERENCES lightgnn.app_users (app_user_id) ON DELETE CASCADE,
    persona_app_user_id bigint REFERENCES lightgnn.app_users (app_user_id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL CHECK (expires_at > created_at)
);

CREATE INDEX IF NOT EXISTS app_sessions_user_expiry_idx
    ON lightgnn.app_sessions (app_user_id, expires_at);
CREATE INDEX IF NOT EXISTS app_sessions_persona_idx
    ON lightgnn.app_sessions (persona_app_user_id) WHERE persona_app_user_id IS NOT NULL;

CREATE OR REPLACE TRIGGER app_sessions_validate_context
BEFORE INSERT OR UPDATE OF app_user_id, persona_app_user_id ON lightgnn.app_sessions
FOR EACH ROW EXECUTE FUNCTION lightgnn.validate_app_movie_context();

GRANT SELECT, INSERT, UPDATE, DELETE ON lightgnn.app_sessions TO lightgnn_app;

COMMIT;
