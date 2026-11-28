CREATE TABLE admin_recovery_codes (
  user_id TEXT NOT NULL,
  code_hash TEXT NOT NULL,
  set_id TEXT NOT NULL,
  created_at BIGINT NOT NULL,
  expires_at BIGINT,
  used_at BIGINT,
  PRIMARY KEY (user_id, code_hash)
);
CREATE INDEX idx_admin_recovery_codes_set ON admin_recovery_codes (user_id, set_id);
CREATE TABLE admin_recovery_sets (
  user_id TEXT PRIMARY KEY,
  set_id TEXT NOT NULL,
  created_at BIGINT NOT NULL
)
