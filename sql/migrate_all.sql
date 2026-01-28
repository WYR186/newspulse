-- Core tables
CREATE TABLE IF NOT EXISTS articles (
  id SERIAL PRIMARY KEY,
  url_hash VARCHAR(64) UNIQUE NOT NULL,
  title TEXT NOT NULL,
  link TEXT NOT NULL,
  source VARCHAR(100),
  published_time_utc TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Dev Console: run tracking + logs
CREATE TABLE IF NOT EXISTS runs (
  run_id BIGSERIAL PRIMARY KEY,
  started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  finished_at TIMESTAMPTZ,
  status TEXT NOT NULL DEFAULT 'running', -- running/success/fail
  rss_sources JSONB NOT NULL DEFAULT '[]'::jsonb,
  fetched_entries INT NOT NULL DEFAULT 0,
  new_articles INT NOT NULL DEFAULT 0,
  llm_ok BOOLEAN,
  llm_model TEXT,
  summary TEXT,
  error TEXT,
  duration_ms INT
);
CREATE INDEX IF NOT EXISTS idx_runs_started_at ON runs(started_at DESC);

CREATE TABLE IF NOT EXISTS run_logs (
  log_id BIGSERIAL PRIMARY KEY,
  run_id BIGINT REFERENCES runs(run_id) ON DELETE CASCADE,
  ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  level TEXT NOT NULL DEFAULT 'INFO',
  message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_run_logs_run_ts ON run_logs(run_id, ts DESC);

-- Users + preferences (single user now, scalable later)
CREATE TABLE IF NOT EXISTS users (
  user_id BIGSERIAL PRIMARY KEY,
  handle TEXT UNIQUE NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS preferences (
  user_id BIGINT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
  language_mode TEXT NOT NULL DEFAULT 'zh', -- zh/en/auto
  sections JSONB NOT NULL DEFAULT '["tech","macro"]'::jsonb,
  keywords JSONB NOT NULL DEFAULT '{"global":[],"tech":[],"macro":[]}'::jsonb,
  negative_keywords JSONB NOT NULL DEFAULT '{"global":[],"tech":[],"macro":[]}'::jsonb,
  trigger_mode TEXT NOT NULL DEFAULT 'keyword', -- keyword/multisource
  min_sources INT NOT NULL DEFAULT 3,
  alert_daily_cap INT NOT NULL DEFAULT 3,
  quiet_hours JSONB NOT NULL DEFAULT '{"enabled":false,"start":"23:00","end":"08:00","tz":"America/Chicago"}'::jsonb
);

-- Sources management
CREATE TABLE IF NOT EXISTS sources (
  source_id BIGSERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  url TEXT UNIQUE NOT NULL,
  kind TEXT NOT NULL DEFAULT 'rss', -- rss now
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  weight REAL NOT NULL DEFAULT 1.0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_ok_at TIMESTAMPTZ,
  last_error TEXT
);

-- Event layer (baseline clustering)
CREATE TABLE IF NOT EXISTS events (
  event_id BIGSERIAL PRIMARY KEY,
  representative_title TEXT NOT NULL,
  canonical_url TEXT,
  tags JSONB NOT NULL DEFAULT '[]'::jsonb,
  first_seen_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_seen_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  source_set JSONB NOT NULL DEFAULT '[]'::jsonb,
  importance_score REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX IF NOT EXISTS idx_events_last_seen ON events(last_seen_utc DESC);

CREATE TABLE IF NOT EXISTS event_members (
  event_id BIGINT REFERENCES events(event_id) ON DELETE CASCADE,
  article_id INT REFERENCES articles(id) ON DELETE CASCADE,
  PRIMARY KEY(event_id, article_id)
);

-- Summaries cache
CREATE TABLE IF NOT EXISTS summaries (
  event_id BIGINT REFERENCES events(event_id) ON DELETE CASCADE,
  language TEXT NOT NULL, -- zh/en
  summary TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(event_id, language)
);

-- Delivery bookkeeping (even if we only preview now)
CREATE TABLE IF NOT EXISTS send_history (
  send_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(user_id) ON DELETE CASCADE,
  event_id BIGINT REFERENCES events(event_id) ON DELETE CASCADE,
  channel TEXT NOT NULL, -- push/email_digest
  sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  reason_code TEXT
);
CREATE INDEX IF NOT EXISTS idx_send_history_user_time ON send_history(user_id, sent_at DESC);

-- Notifications (dev push)
CREATE TABLE IF NOT EXISTS notifications (
  notif_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(user_id) ON DELETE CASCADE,
  event_id BIGINT REFERENCES events(event_id) ON DELETE SET NULL,
  channel TEXT NOT NULL DEFAULT 'dev',
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  read BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_notifications_time ON notifications(created_at DESC);

-- Digest preview cache
CREATE TABLE IF NOT EXISTS digests (
  digest_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(user_id) ON DELETE CASCADE,
  date_local DATE NOT NULL,
  html TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_digests_user_date ON digests(user_id, date_local);

-- Config KV (persist interval, etc.)
CREATE TABLE IF NOT EXISTS kv_config (
  k TEXT PRIMARY KEY,
  v JSONB NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Cost usage (best-effort; LM Studio may not return token usage)
CREATE TABLE IF NOT EXISTS cost_usage (
  id BIGSERIAL PRIMARY KEY,
  run_id BIGINT REFERENCES runs(run_id) ON DELETE SET NULL,
  ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  provider TEXT NOT NULL DEFAULT 'lm_studio',
  model TEXT,
  prompt_chars INT,
  completion_chars INT
);

-- Seed defaults (idempotent)
INSERT INTO users (handle) VALUES ('local')
ON CONFLICT (handle) DO NOTHING;

INSERT INTO preferences (user_id)
SELECT user_id FROM users WHERE handle='local'
ON CONFLICT (user_id) DO NOTHING;

INSERT INTO sources (name, url, kind, enabled, weight)
VALUES ('BBC Technology', 'https://feeds.bbci.co.uk/news/technology/rss.xml', 'rss', TRUE, 1.0)
ON CONFLICT (url) DO NOTHING;

-- Default interval (5 min)
INSERT INTO kv_config (k, v) VALUES ('job_interval_min', '5'::jsonb)
ON CONFLICT (k) DO UPDATE SET v=EXCLUDED.v, updated_at=NOW();
