CREATE TABLE IF NOT EXISTS runs (
  run_id BIGSERIAL PRIMARY KEY,
  started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  finished_at TIMESTAMPTZ,
  rss_sources JSONB NOT NULL DEFAULT '[]'::jsonb,
  new_articles INT NOT NULL DEFAULT 0,
  llm_ok BOOLEAN,
  llm_model TEXT,
  summary TEXT,
  error TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_started_at ON runs(started_at DESC);
