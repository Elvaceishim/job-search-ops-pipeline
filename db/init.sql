-- Job listings we've already seen and processed.
-- The unique constraint on source_id is what makes the pipeline idempotent:
-- rerunning the workflow (manually, after a crash, or on a retry) will never
-- send a duplicate notification or double-count a listing.
CREATE TABLE IF NOT EXISTS job_listings (
    id            SERIAL PRIMARY KEY,
    source_id     TEXT UNIQUE NOT NULL,     -- stable id from the source (url hash, job id, etc.)
    title         TEXT NOT NULL,
    company       TEXT,
    source        TEXT,                     -- which job board / API this came from
    match_score   NUMERIC,
    status        TEXT NOT NULL DEFAULT 'new',  -- new | notified | applied | rejected | dismissed
    raw_payload   JSONB,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    notified_at   TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_job_listings_status ON job_listings(status);
CREATE INDEX IF NOT EXISTS idx_job_listings_first_seen ON job_listings(first_seen_at);

-- Every failed execution lands here instead of just vanishing into n8n's logs.
-- This is the "dead letter queue" pattern — anything that couldn't be processed
-- gets captured with enough context to retry or debug later, rather than
-- silently dropped.
CREATE TABLE IF NOT EXISTS pipeline_dead_letter (
    id            SERIAL PRIMARY KEY,
    workflow_name TEXT NOT NULL,
    node_name     TEXT,
    error_message TEXT,
    payload       JSONB,
    attempt_count INT NOT NULL DEFAULT 1,
    resolved      BOOLEAN NOT NULL DEFAULT false,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every run of the pipeline, success or fail, logs a summary row.
-- This is what lets you answer "did the 8am run actually work today"
-- without opening n8n's UI — you can query it, chart it, alert on gaps in it.
CREATE TABLE IF NOT EXISTS pipeline_run_log (
    id               SERIAL PRIMARY KEY,
    workflow_name    TEXT NOT NULL,
    started_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at      TIMESTAMPTZ,
    status           TEXT NOT NULL DEFAULT 'running', -- running | success | partial_failure | failed
    listings_fetched INT DEFAULT 0,
    listings_new     INT DEFAULT 0,
    listings_notified INT DEFAULT 0,
    error_count      INT DEFAULT 0
);
