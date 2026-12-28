CREATE TABLE IF NOT EXISTS test_runs (
	run_id VARCHAR(64) PRIMARY KEY,
	device_id VARCHAR(64) NOT NULL,
	status VARCHAR(64) NOT NULL, 
	created_at TIMESTAMPTZ NOT NULL DEFAULT NOW ()
);

CREATE TABLE IF NOT EXISTS inspection_results (
	id BIGSERIAL PRIMARY KEY,
	run_id VARCHAR(64) NOT NULL REFERENCES test_runs(run_id) ON DELETE CASCADE,
	sample_code VARCHAR(128) NOT NULL,
	passed BOOLEAN NOT NULL,
	confidence DOUBLE PRECISION NOT NULL,
	defect_code VARCHAR(64),
	created_at TIMESTAMPTZ NOT NULL DEFAULT NOW ()
);

CREATE INDEX IF NOT EXISTS ix_results_run_id ON inspection_results(run_id);
CREATE INDEX IF NOT EXISTS ix_results_created_at ON inspection_results(created_at);

CREATE TABLE IF NOT EXISTS ingested_events (
	event_id VARCHAR(128) PRIMARY KEY,
	device_id VARCHAR(64) NOT NULL,
	run_id VARCHAR(64) NOT NULL,
	ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
