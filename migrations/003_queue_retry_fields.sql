-- Add durable queue retry scheduling fields.
-- The migration runner checks existing columns before applying these.
ALTER TABLE tasks ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 3;
ALTER TABLE tasks ADD COLUMN next_attempt_at TEXT;
