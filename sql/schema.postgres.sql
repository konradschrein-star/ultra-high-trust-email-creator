-- Optional PostgreSQL mirror schema for multi-machine / multi-agent teams.
-- Apply with: psql "$POSTGRES_DSN" -f sql/schema.postgres.sql

CREATE TABLE IF NOT EXISTS icloud_recovery_emails (
  id              SERIAL PRIMARY KEY,
  email           TEXT NOT NULL UNIQUE,
  label           TEXT NOT NULL DEFAULT '',
  source          TEXT NOT NULL DEFAULT 'iphone_hide_my_email',
  apple_id        TEXT NOT NULL DEFAULT '',
  status          TEXT NOT NULL DEFAULT 'available', -- 'available' | 'reserved' | 'assigned' | 'in_use_existing' | 'retired'
  assigned_target TEXT,
  assigned_slot   TEXT,
  notes           TEXT,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS icloud_recovery_emails_status_idx
  ON icloud_recovery_emails (status);

CREATE INDEX IF NOT EXISTS icloud_recovery_emails_target_idx
  ON icloud_recovery_emails (lower(assigned_target));
