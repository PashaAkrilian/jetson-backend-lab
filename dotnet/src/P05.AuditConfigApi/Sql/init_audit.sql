CREATE TABLE IF NOT EXISTS run_configs (
    config_key          TEXT PRIMARY KEY,
    run_id              TEXT NOT NULL,
    min_confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.80,
    max_defect_rate_pct DOUBLE PRECISION NOT NULL DEFAULT 10.0,
    roi_profile         TEXT NOT NULL DEFAULT 'default-vial',
    version             INT NOT NULL DEFAULT 1,
    updated_by          TEXT NOT NULL,
    updated_at_utc      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS config_audit_logs (
    id                  BIGSERIAL PRIMARY KEY,
    config_key          TEXT NOT NULL,
    run_id              TEXT NOT NULL,
    action              TEXT NOT NULL, -- UPSERT_CONFIG | ROLLBACK_CONFIG
    old_values_json     TEXT NULL,
    new_values_json     TEXT NOT NULL,
    reason              TEXT NOT NULL,
    actor               TEXT NOT NULL,
    correlation_id      TEXT NOT NULL,
    created_at_utc      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_audit_run_id ON config_audit_logs (run_id);
CREATE INDEX IF NOT EXISTS ix_audit_correlation_id ON config_audit_logs (correlation_id);
