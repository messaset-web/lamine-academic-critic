-- Persistent login abuse controls. Only keyed HMAC identifiers are stored.
CREATE TABLE IF NOT EXISTS community_login_attempts (
  id BIGSERIAL PRIMARY KEY,
  email_key VARCHAR(64) NOT NULL,
  ip_key VARCHAR(64) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_community_login_attempts_email_created
  ON community_login_attempts(email_key,created_at);
CREATE INDEX IF NOT EXISTS ix_community_login_attempts_ip_created
  ON community_login_attempts(ip_key,created_at);
CREATE INDEX IF NOT EXISTS ix_community_login_attempts_created_at
  ON community_login_attempts(created_at);

-- Persistent general API request throttling. Only HMAC bucket keys are stored.
CREATE TABLE IF NOT EXISTS community_api_rate_limits (
  id BIGSERIAL PRIMARY KEY,
  bucket_key VARCHAR(64) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_community_api_rate_limits_bucket_created
  ON community_api_rate_limits(bucket_key,created_at);
CREATE INDEX IF NOT EXISTS ix_community_api_rate_limits_created
  ON community_api_rate_limits(created_at);

-- Apply only to a dedicated community database, never the critic application's database.
CREATE TABLE IF NOT EXISTS community_users (id BIGSERIAL PRIMARY KEY,email VARCHAR(320) NOT NULL UNIQUE,username VARCHAR(32) NOT NULL UNIQUE,display_name VARCHAR(80) NOT NULL,password_hash VARCHAR(255) NOT NULL,bio VARCHAR(500) NOT NULL DEFAULT '',profile_visibility VARCHAR(16) NOT NULL DEFAULT 'public',is_active BOOLEAN NOT NULL DEFAULT TRUE,token_version INTEGER NOT NULL DEFAULT 0,created_at TIMESTAMPTZ NOT NULL DEFAULT now());
ALTER TABLE community_users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0;
-- Existing accounts remain unverified until an explicit verification flow succeeds.
ALTER TABLE community_users ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT FALSE;
-- Terminal account tombstone marker; null means the account has never been deleted.
ALTER TABLE community_users ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS ix_community_users_deleted_at ON community_users(deleted_at);
CREATE TABLE IF NOT EXISTS community_account_tokens (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,
  purpose VARCHAR(24) NOT NULL CHECK(purpose IN ('verify_email','reset_password')),
  token_digest VARCHAR(64) NOT NULL UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL,
  consumed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_community_account_tokens_user_id ON community_account_tokens(user_id);
CREATE INDEX IF NOT EXISTS ix_community_account_tokens_token_digest ON community_account_tokens(token_digest);
CREATE INDEX IF NOT EXISTS ix_community_account_tokens_user_purpose_created ON community_account_tokens(user_id,purpose,created_at);
CREATE INDEX IF NOT EXISTS ix_community_account_tokens_expiry ON community_account_tokens(expires_at);
CREATE TABLE IF NOT EXISTS community_account_token_requests (
  id BIGSERIAL PRIMARY KEY,
  email_key VARCHAR(64) NOT NULL,
  ip_key VARCHAR(64) NOT NULL,
  purpose VARCHAR(24) NOT NULL CHECK(purpose IN ('register','verify_email','reset_password')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_community_account_token_requests_email_purpose_created ON community_account_token_requests(email_key,purpose,created_at);
CREATE INDEX IF NOT EXISTS ix_community_account_token_requests_ip_created ON community_account_token_requests(ip_key,created_at);
CREATE INDEX IF NOT EXISTS ix_community_account_token_requests_created ON community_account_token_requests(created_at);
CREATE TABLE IF NOT EXISTS community_posts (id BIGSERIAL PRIMARY KEY,author_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,title VARCHAR(180) NOT NULL DEFAULT '',body TEXT NOT NULL,category VARCHAR(24) NOT NULL DEFAULT 'other',visibility VARCHAR(16) NOT NULL DEFAULT 'public',created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ix_community_posts_author ON community_posts(author_id);
CREATE INDEX IF NOT EXISTS ix_community_posts_visibility ON community_posts(visibility);
-- Support the stable newest-first feed order without a full-table sort.
CREATE INDEX IF NOT EXISTS ix_community_posts_created_id ON community_posts(created_at,id);
CREATE TABLE IF NOT EXISTS community_follows (id BIGSERIAL PRIMARY KEY,follower_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,followed_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,UNIQUE(follower_id,followed_id),CHECK(follower_id<>followed_id));
CREATE INDEX IF NOT EXISTS ix_community_follows_follower ON community_follows(follower_id);
CREATE INDEX IF NOT EXISTS ix_community_follows_followed ON community_follows(followed_id);
CREATE TABLE IF NOT EXISTS community_comments (id BIGSERIAL PRIMARY KEY,post_id BIGINT NOT NULL REFERENCES community_posts(id) ON DELETE CASCADE,author_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,body VARCHAR(1000) NOT NULL,created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ix_community_comments_post ON community_comments(post_id);
-- Support stable per-post comment pagination.
CREATE INDEX IF NOT EXISTS ix_community_comments_post_created_id ON community_comments(post_id,created_at,id);
CREATE TABLE IF NOT EXISTS community_reactions (id BIGSERIAL PRIMARY KEY,post_id BIGINT NOT NULL REFERENCES community_posts(id) ON DELETE CASCADE,user_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,UNIQUE(post_id,user_id));

CREATE TABLE IF NOT EXISTS community_friend_requests (id BIGSERIAL PRIMARY KEY,sender_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,recipient_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,status VARCHAR(12) NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','rejected')),created_at TIMESTAMPTZ NOT NULL DEFAULT now(),CHECK(sender_id<>recipient_id));
CREATE INDEX IF NOT EXISTS ix_community_friend_requests_recipient_status ON community_friend_requests(recipient_id,status);
CREATE INDEX IF NOT EXISTS ix_community_friend_requests_sender_status ON community_friend_requests(sender_id,status);
-- Enforce one pending request per unordered user pair, including concurrent
-- opposite-direction inserts. Historical accepted/rejected rows are preserved.
CREATE UNIQUE INDEX IF NOT EXISTS uq_community_friend_requests_pending_pair
ON community_friend_requests (
    (CASE WHEN sender_id < recipient_id THEN sender_id ELSE recipient_id END),
    (CASE WHEN sender_id < recipient_id THEN recipient_id ELSE sender_id END)
)
WHERE status = 'pending';
CREATE TABLE IF NOT EXISTS community_messages (id BIGSERIAL PRIMARY KEY,sender_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,recipient_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,body VARCHAR(4000) NOT NULL,created_at TIMESTAMPTZ NOT NULL DEFAULT now(),CHECK(sender_id<>recipient_id));
CREATE INDEX IF NOT EXISTS ix_community_messages_sender_recipient_created ON community_messages(sender_id,recipient_id,created_at);
CREATE INDEX IF NOT EXISTS ix_community_messages_sender_recipient_created_id ON community_messages(sender_id,recipient_id,created_at,id);
CREATE INDEX IF NOT EXISTS ix_community_messages_recipient_sender_created ON community_messages(recipient_id,sender_id,created_at);
CREATE INDEX IF NOT EXISTS ix_community_messages_recipient_sender_created_id ON community_messages(recipient_id,sender_id,created_at,id);


-- Private activity notifications; only the recipient may list or mark these rows.
CREATE TABLE IF NOT EXISTS community_notifications (
  id BIGSERIAL PRIMARY KEY,
  recipient_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,
  actor_id BIGINT REFERENCES community_users(id) ON DELETE SET NULL,
  kind VARCHAR(24) NOT NULL CHECK(kind IN ('follow','comment','like','friend_request','friend_accept','message')),
  object_id BIGINT,
  related_id BIGINT,
  is_read BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_community_notifications_recipient_created
  ON community_notifications(recipient_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_community_notifications_recipient_unread
  ON community_notifications(recipient_id, is_read);

CREATE TABLE IF NOT EXISTS community_blocks (id BIGSERIAL PRIMARY KEY,blocker_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,blocked_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,created_at TIMESTAMPTZ NOT NULL DEFAULT now(),UNIQUE(blocker_id,blocked_id),CHECK(blocker_id<>blocked_id));
CREATE INDEX IF NOT EXISTS ix_community_blocks_blocked ON community_blocks(blocked_id);


-- User-submitted reports are private intake records; no public moderator endpoints.
CREATE TABLE IF NOT EXISTS community_reports (
  id BIGSERIAL PRIMARY KEY,
  reporter_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE CASCADE,
  target_type VARCHAR(12) NOT NULL CHECK(target_type IN ('user','post','comment')),
  target_id BIGINT NOT NULL,
  reason VARCHAR(24) NOT NULL CHECK(reason IN ('harassment','hate','spam','privacy','impersonation','other')),
  details VARCHAR(1000) NOT NULL DEFAULT '',
  status VARCHAR(12) NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','reviewed','dismissed','actioned')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_community_reports_target ON community_reports(target_type,target_id);
CREATE INDEX IF NOT EXISTS ix_community_reports_status_created ON community_reports(status,created_at DESC);
CREATE INDEX IF NOT EXISTS ix_community_reports_status_created_id ON community_reports(status,created_at,id);
-- Prevent concurrent duplicate pending reports by the same reporter for one target.
CREATE UNIQUE INDEX IF NOT EXISTS uq_community_reports_pending_target
  ON community_reports(reporter_id,target_type,target_id) WHERE status='pending';


-- Moderator decisions are append-only audit records tied to a report and moderator account.
CREATE TABLE IF NOT EXISTS community_report_audit (
  id BIGSERIAL PRIMARY KEY,
  report_id BIGINT NOT NULL REFERENCES community_reports(id) ON DELETE CASCADE,
  moderator_id BIGINT NOT NULL REFERENCES community_users(id) ON DELETE RESTRICT,
  previous_status VARCHAR(12) NOT NULL,
  new_status VARCHAR(12) NOT NULL CHECK(new_status IN ('reviewed','dismissed','actioned')),
  note VARCHAR(1000) NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_community_report_audit_report_created
  ON community_report_audit(report_id,created_at DESC);
CREATE INDEX IF NOT EXISTS ix_community_report_audit_report_created_id
  ON community_report_audit(report_id,created_at,id);


-- Defense in depth: enforce profile and post enum values in PostgreSQL too.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_community_users_profile_visibility' AND conrelid='community_users'::regclass) THEN
    ALTER TABLE community_users ADD CONSTRAINT ck_community_users_profile_visibility
      CHECK(profile_visibility IN ('public','followers','friends','private'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_community_posts_category' AND conrelid='community_posts'::regclass) THEN
    ALTER TABLE community_posts ADD CONSTRAINT ck_community_posts_category
      CHECK(category IN ('poetry','criticism','prose','thought','other'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_community_posts_visibility' AND conrelid='community_posts'::regclass) THEN
    ALTER TABLE community_posts ADD CONSTRAINT ck_community_posts_visibility
      CHECK(visibility IN ('public','followers','friends','private'));
  END IF;
END $$;

-- Forward-compatible columns for moderator enforcement on existing installations.
ALTER TABLE community_posts ADD COLUMN IF NOT EXISTS moderation_hidden BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE community_comments ADD COLUMN IF NOT EXISTS moderation_hidden BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS ix_community_posts_moderation_hidden ON community_posts(moderation_hidden);
CREATE INDEX IF NOT EXISTS ix_community_comments_moderation_hidden ON community_comments(moderation_hidden);


-- Add a distinct comment reference while preserving object_id as the parent post ID.
ALTER TABLE community_notifications ADD COLUMN IF NOT EXISTS related_id BIGINT;
CREATE INDEX IF NOT EXISTS ix_community_notifications_related
  ON community_notifications(kind, related_id);
