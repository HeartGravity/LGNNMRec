BEGIN;

CREATE TABLE IF NOT EXISTS lightgnn.recommendation_runs (
    run_id uuid PRIMARY KEY,
    app_user_id bigint NOT NULL REFERENCES lightgnn.app_users (app_user_id) ON DELETE CASCADE,
    persona_app_user_id bigint REFERENCES lightgnn.app_users (app_user_id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    snapshot jsonb NOT NULL,
    analysis jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS recommendation_runs_owner_time_idx ON lightgnn.recommendation_runs (
    app_user_id, persona_app_user_id, created_at DESC, run_id DESC
);

GRANT SELECT, INSERT ON lightgnn.recommendation_runs TO lightgnn_app;

COMMIT;
