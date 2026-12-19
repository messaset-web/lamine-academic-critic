# Literary Community API — isolated backend foundation

This service is separate from the critic app. The demo has an opt-in API mode (`?mode=api`) that can connect to a manually entered API URL; the backend is not deployed publicly, and hosted end-to-end operation has not been verified.

## First backend slice

- PostgreSQL-backed accounts with Argon2 password hashing.
- Short-lived signed bearer tokens (2 hours), with account-wide server-side revocation through `POST /v1/auth/logout` using a token-version counter.
- Email verification with one-time, expiring tokens; unverified accounts cannot log in in production.
- Verification-link resend with generic responses, replacement of prior unused tokens, request throttling, and invalidation if delivery fails.
- Password-reset requests and confirmation with one-time, expiring tokens, generic responses, request throttling, and session revocation.
- Password changes for authenticated users with current-password verification and session revocation.
- Persistent database-backed throttles for login, registration, password-reset requests, and email-verification requests, plus general per-IP API limits on all `/v1/` routes (600 requests and 180 write requests per 15-minute window by default). Rate-limit buckets use HMAC identifiers rather than raw IP addresses; PostgreSQL advisory locks serialize concurrent checks. Health/readiness probes remain outside the user API quota.
- Editable writer profiles with public, followers-only, friends-only, and private visibility.
- Literary post creation and paginated feed.
- Paginated comment reads that enforce parent-post visibility and hide moderation-hidden comments from unrelated readers.
- Public, followers-only, friends-only, and private post visibility checks.
- Follow/unfollow, comments, and idempotent likes.
- Friend requests with recipient-only accept/reject actions.
- Private direct messages restricted to accepted friends; conversation reads are restricted to the two participants.
- Private per-user notifications for follows, comments, likes, friend requests/acceptance, and direct messages; paginated inbox and recipient-only read actions.
- Comment notifications retain the parent post in `object_id` and the individual comment in optional `related_id`, allowing precise cleanup when a single comment is deleted without removing other comments' notifications.
- A bounded social-graph traversal endpoint (`GET /v1/graph/me`) returning user nodes and typed relationship edges (following, follower, friend), filtered through profile visibility rules.
- A separate recommended feed (`GET /v1/feed/recommended`) ranking a bounded candidate set using relationship strength, engagement, and recency; it exposes score signals for testing and remains separate from the chronological feed.
- Author-only post editing/deletion and comment-author-only editing/deletion, with ownership checks enforced by the API.
- Bounded input validation, database-level relationship constraints, parameterized ORM queries, explicit CORS allowlist.
- Authenticated API responses use private no-store cache directives and defensive browser headers (`nosniff`, frame denial, and no-referrer).
- Separate community-prefixed database tables.

## Public-launch gate

The release blockers and required evidence are tracked in [the pre-launch checklist](../docs/community-prelaunch-checklist.md). A checklist item is complete only when its evidence is verified; this backend remains isolated and is not approved for public launch.

## Remaining implementation and operational work

The following are still incomplete or not yet operationally verified: trusted moderator onboarding and identity-verification procedures (moderator endpoints are closed by default and require an explicit server-side ID allowlist); media uploads; production database provisioning and migration/restore drills; real SMTP delivery; and hosted browser-to-API end-to-end verification. Authenticated JSON export is implemented at `GET /v1/me/export`. Automated tests cover the implemented authentication flows, but no real mail provider or hosted community API has been configured. Public registration must remain closed until the operational launch gates are satisfied.

The persistent general API limits described above are implemented and covered by API and PostgreSQL concurrency tests. Before launch, verify the hosting proxy/client-IP trust configuration: the current limiter uses the direct client address and must not be switched to arbitrary forwarded headers without a trusted-proxy configuration.

## Configuration

Set `DATABASE_URL` to a dedicated PostgreSQL database URL and `COMMUNITY_JWT_SECRET` to a random secret of at least 32 bytes. Set `COMMUNITY_ENV=production` to hide interactive API documentation. Registration is disabled by default. To enable verified registration, explicitly set `COMMUNITY_ALLOW_VERIFIED_SIGNUP=true`, `COMMUNITY_MAIL_ENABLED=true`, and the SMTP settings below; the API fails closed if mail configuration is missing or invalid. `COMMUNITY_ALLOW_UNVERIFIED_SIGNUP=true` is a non-production test-only path and is rejected in production. Set `COMMUNITY_API_RATE_LIMIT_ALL` and `COMMUNITY_API_RATE_LIMIT_WRITES` only when an operator has load-tested an alternative to the defaults (600 total requests and 180 write requests per IP per 15-minute window). Do not raise these limits to compensate for abusive traffic. Set `COMMUNITY_CORS_ORIGINS` to exact approved browser origins (comma-separated scheme/host/optional port, no paths or trailing slash) only after integration review. Set `COMMUNITY_PUBLIC_APP_URL` to the HTTPS community frontend URL used in account emails. Configure `COMMUNITY_MODERATOR_USER_IDS` only through trusted server-side environment settings after verifying each account identity. Never put secrets in browser code or Git.

Email settings when verified signup is explicitly enabled:
- `COMMUNITY_SMTP_HOST`
- `COMMUNITY_SMTP_PORT` (optional; defaults to `587`)
- `COMMUNITY_SMTP_USERNAME`
- `COMMUNITY_SMTP_PASSWORD`
- `COMMUNITY_SMTP_SENDER`
- `COMMUNITY_PUBLIC_APP_URL` (HTTPS)
- `COMMUNITY_SMTP_TLS` (optional: `starttls` or `ssl`; defaults to `starttls`)
- `COMMUNITY_MAIL_ENABLED=true`

The frontend API mode remains opt-in and asks for the API base URL manually. Its URL syntax is validated locally; the actual connection is only tested when a request is made. The community API is not currently deployed, so no public API URL should be entered or assumed. Verification and reset links target the frontend API-mode route and carry their one-time token in the URL fragment, not the query string. The frontend captures the token and removes the fragment from the address bar; the API still must be configured and reachable for the user to complete the operation.

Install dependencies, apply schema.sql to the dedicated database, then run: `uvicorn main:app --host 0.0.0.0 --port $PORT`

Health/liveness check: `/healthz` (does not prove database availability). Readiness check: `/readyz` (executes a trivial query against the configured database and returns 503 when the database is unavailable). FastAPI docs are enabled for isolated development and must be disabled or protected before public production use.

This is a backend foundation, not a finished social network. The existing community demo stays unchanged. Do not merge this branch into main or point the critic service at this API/database.


### Writer discovery
- `GET /v1/discover/writers?limit=20` suggests active writers using mutual follows and public literary activity.
- The endpoint excludes the authenticated user, accounts already followed, and accepted friends; private profiles are omitted unless their visibility permits the viewer.
- Suggestions are bounded to a recent candidate window and return the reason, mutual-connection count, and public-post count. No inferred interests or private-post content is used.


### Blocking and user safety
- `POST /v1/users/{target_id}/block` blocks an account in either direction: profile lookup and post visibility are hidden, and follow/friend/message interactions are disabled.
- `DELETE /v1/users/{target_id}/block` removes a block; it does not automatically restore follows or friendships.
- `GET /v1/me/blocks` lists the authenticated user's blocked accounts.
- Blocking removes follows in both directions, invalidates pending or accepted friend relationships, and hides existing notifications from the blocked account. Historical direct messages remain stored but cannot be accessed while the block is active.


### Reporting and safety intake
- `POST /v1/reports` accepts reports for visible users, posts, or comments with a constrained reason and optional details.
- Self-reports and reports of hidden or blocked content are rejected; duplicate pending reports for the same target by the same reporter return `409`.
- A PostgreSQL/SQLite partial unique index is the final concurrency guard for duplicate pending reports; the API converts a uniqueness race into `409`. Before applying the schema to an existing database, check for duplicate pending rows for the same reporter and target and resolve them deliberately.
- Submission is capped at 10 reports per account per hour. The API locks the reporter account row before checking the quota so concurrent PostgreSQL submissions cannot exceed the cap; the PostgreSQL race suite verifies 11 simultaneous attempts yield exactly 10 accepted reports.
- Reports are private records. Moderator review endpoints are closed by default. A trusted operator must set `COMMUNITY_MODERATOR_USER_IDS` to a comma-separated list of numeric user IDs in the server environment; there is no self-service role assignment. `GET /v1/moderation/reports` lists reports with optional status filtering, `PATCH /v1/moderation/reports/{id}` records a decision (reviewed, dismissed, actioned), and `GET /v1/moderation/reports/{id}/audit` exposes its decision history. Each decision writes an audit record. An `actioned` decision hides a reported post or comment from other users, or deactivates a reported account. These actions are consequential and must be reserved for verified moderators. Hidden posts remain visible to their author for appeal context, but not to other users.


## Browser API adapter (integration foundation)

The isolated demo directory includes `community-demo/api-client.js`, an ES module adapter for the current API routes. It provides typed convenience methods for authentication, profiles, feed, posts, comments, likes, follows, friendship requests, messages, notifications, blocking, and reports.

Security properties of this adapter:
- The bearer token is held in JavaScript memory only and is cleared on a 401 response; it is never persisted to browser storage.
- Requests use `credentials: "omit"`, `cache: "no-store"`, and reject redirects.
- The configured API URL must use HTTPS outside localhost.
- Request timeouts and response-format checks are enforced.
- The bearer token is not persisted across page reloads. The opt-in `?mode=api` screen provides login and calls the backend logout endpoint; logout increments the account token version and revokes all previously issued tokens for that account. If the server cannot be reached during logout, the browser still clears its local token, but remote revocation is not confirmed.

This remains an isolated integration mode, not a publicly available community service. The API URL is entered manually and the default local demo behavior remains unchanged. Browser regression tests cover the adapter and UI logic, but real browser-to-hosted-API verification is still required before public use. Never store the bearer token in localStorage or expose server secrets in this module.


### Notification reference migration

The current schema adds nullable `community_notifications.related_id` and non-null `community_users.token_version` (default `0`). Apply the updated `schema.sql` to an existing dedicated community database before deploying this API version. New comment notifications populate `object_id` with the parent post ID and `related_id` with the comment ID. Older comment notifications have `related_id = NULL`; they remain compatible with post-level cleanup but cannot be individually identified for comment-only cleanup. Do not run this migration against the critic application's database.


### Account data export and deletion boundary

- `GET /v1/me/export` returns a JSON export scoped to the authenticated account, including profile data, authored posts/comments, reactions, relationships, participant messages, received notifications, reports filed, and blocks. It enforces interim preflight limits of 500 records and 2 MiB of source text, then rejects serialized responses larger than 8 MiB; over-limit exports return HTTP 413 rather than a partial export. A detected insert race returns HTTP 409 so the client can retry.
- The export includes conversation messages where the requester is either participant; those shared records can contain another participant's text. Moderator-only audit notes and internal security logs are excluded.
- Permanent account deletion is implemented in the isolated branch as an authenticated, password-reconfirmed tombstone transaction. The `DELETE /v1/me` endpoint requires the current password, anonymizes the user row, removes authored content and relationships, redacts authored direct messages, and retains reports and moderator audit references. Its API rollback/retention tests and PostgreSQL concurrent-delete CI test pass on the current feature branch; expanded failure injection and release-environment verification remain open. Reporter details and moderator audit notes are retained as free text without automatic expiry; a privacy-approved retention/redaction policy is still required. Do not hard-delete a user row. See `docs/community-account-data-lifecycle.md` for the required tombstone, content, messaging, report-retention, backup-expiry, and release-gate policy.


## Browser-origin security

- If browser access is enabled, set `COMMUNITY_CORS_ORIGINS` to a comma-separated allowlist of exact `http://` or `https://` origins (scheme, host, and optional port only).
- Wildcards, URL paths (including a trailing slash), credentials, query strings, fragments, and non-HTTP schemes are rejected at startup. Credentialed CORS must never be paired with a wildcard or broad URL pattern.
- Keep the setting empty when browser access is not required. CORS is a browser boundary, not authentication or authorization; API routes must continue enforcing bearer-token permissions independently.
