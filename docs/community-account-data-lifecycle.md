# Account data export and deletion policy

Status: authenticated JSON export and password-reconfirmed account tombstoning are implemented in the isolated feature branch. The tombstone transaction, SQLite rollback coverage, and PostgreSQL concurrent-delete test pass in CI. Public launch remains blocked by export size controls, report/audit free-text retention, backup expiry and restore replay, and production operations.

## Export endpoint

- `GET /v1/me/export` requires a valid bearer token.
- The account ID comes only from the authenticated token; there is no user-ID parameter.
- The response includes the account profile, authored posts and comments, reactions, follows, friend requests, messages in conversations where the account is a participant, notifications received, reports filed, and blocks involving the account.
- Queries are scoped to the authenticated account. The export must never include another account's unrelated content or inbox.
- Messages are shared conversation records. An export includes the messages in which the requester is a sender or recipient; it can therefore include text authored by the other participant. This is disclosed in the response.
- Moderator-only audit notes and internal security logs are excluded from the ordinary user export.
- The endpoint returns JSON and does not create a file, email it, or persist an export copy on the server.
- **Implemented synchronous export bounds:** the endpoint preflights row counts and text size before ORM materialization, caps exports at 500 records, 2 MiB of source text, and 8 MiB of serialized JSON, and checks for inserts racing the count preflight. An export exceeding any bound returns HTTP 413; a detected concurrent increase returns HTTP 409. No export is silently truncated. These conservative caps are an interim safe boundary, not a substitute for a future background export workflow for larger accounts. The API test suite covers record-count and serialized-byte rejection.

## Deletion design constraints

A direct `DELETE community_users` is unsafe with the current schema. Several foreign keys cascade from users into content, messages, notifications, and reports. Moderator audit records also use `ON DELETE RESTRICT`. A naive hard delete can destroy another participant's conversation history or moderation evidence.

These rules govern the implemented tombstone workflow and the remaining release work:

1. **Immediate access revocation:** deactivate the account in the same transaction as the deletion request so existing bearer tokens stop working.
2. **Profile and authentication data:** remove email, username, display name, biography, and usable password credentials from the public/authentication surface. Keep only a non-identifying tombstone identifier where required by retained records.
3. **Authored literary content:** deletion behavior must be explicit. Default recommendation is to remove the account's posts and comments, including dependent reactions and comment notifications, unless the user explicitly chooses a clearly described content-retention option.
4. **Private conversations:** redact content authored by the deleting account while preserving the other participant's own messages and conversation integrity. Do not cascade-delete the other participant's messages.
5. **Social relationships:** remove follows, blocks, and pending/accepted friendship edges involving the account; do not recreate them if the account is restored.
6. **Reports and moderation evidence:** retain only the minimum report and audit data required for safety, abuse prevention, appeals, and legal obligations. Pseudonymize reporter/target identity where possible; do not silently erase a moderator's audit trail.
   - **Current schema hazard:** `community_reports.reporter_id` uses `ON DELETE CASCADE`, and `community_report_audit.report_id` also uses `ON DELETE CASCADE`. Deleting a reporter therefore deletes their reports and, through the second cascade, the associated moderator audit history. Separately, `moderator_id` uses `ON DELETE RESTRICT`, so a moderator account with audit rows cannot be hard-deleted. These constraints conflict with the retention goal and must be redesigned explicitly before deletion is implemented; tests must prove that report evidence and moderator decisions survive reporter anonymization and moderator offboarding.
7. **Backups:** explain that deletion from active databases does not instantly remove copies in encrypted backups. Define a finite backup-expiry period, access restrictions, and restore-time reapplication of deletion tombstones before promising full erasure.
8. **Operational controls:** require recent re-authentication or an equivalent verified confirmation, idempotent processing, an audit event, and a recoverable job/state model. Never perform an irreversible multi-table deletion in an unbounded web request.

## Implemented deletion architecture

The isolated backend uses a **retained, non-authenticating tombstone row**, not a hard delete of `community_users`. `DELETE /v1/me` requires the current password, locks the account row, removes authored posts/comments and relationships, redacts messages authored by the account, revokes account tokens and sessions, replaces login identity fields, and commits the complete transition atomically. The user row remains only to preserve foreign-key references for reports and moderator audit history. The tombstone is not a recoverable account and must never be reactivated as an ordinary user.

### Required account-state distinction

- Add a nullable `deleted_at` timestamp (or an explicit irreversible deletion state) to `community_users`; keep `is_active` for temporary suspension. A suspended account and a deleted account are not the same lifecycle state.
- Every authentication/session path must reject a row with `deleted_at IS NOT NULL`, independently of `is_active`. Increment `token_version`, set `is_active=false`, clear `email_verified`, and delete outstanding account tokens in the same transaction.
- Replace email and username with deterministic, non-personal placeholders based on the immutable numeric user ID, clear display name and bio, set profile visibility to private, and replace the password hash with a deliberately unusable value. Reserve the tombstone username namespace at registration so a future user cannot claim it. The original email and username become reusable only after the tombstone transaction commits.
- Do not retain raw former identifiers in a new deletion audit record. If an operational audit needs correlation, use a separately protected, purpose-limited keyed digest with an explicit retention period; do not reuse the login or account-token throttling tables as a permanent identity archive.

### Data handling in the deletion transaction

- Delete authored posts and comments and their dependent reactions/activity notifications, following the documented default content-removal policy. Preserve report rows even when their target content is removed; the report's target type and numeric target ID remain historical evidence, not a live foreign-key lookup.
- Delete follows, blocks, friend-request edges, notifications received by the deleted account, and outstanding account tokens. Do not restore these relationships if a tombstone is ever inspected by an operator.
- Preserve each direct-message row's recipient-side history for the other participant, but replace the body of messages authored by the deleted account with a fixed deletion marker. Keep the sender's tombstone ID as a non-identifying historical reference; do not delete messages in which the other participant was the author.
- **Conversation access:** the API exposes a narrowly scoped read-only history path for existing conversations with a deleted peer. It must not permit sending, profile access, friendship restoration, or any other interaction with the tombstone; preserve regression coverage for both participants.
- Keep `community_reports.reporter_id` and `community_report_audit.moderator_id` linked to the tombstone row. This prevents reporter deletion from cascading away reports/audit and avoids the moderator `ON DELETE RESTRICT` problem without hard-deleting moderators. Restrict audit access to authorized moderators; review free-text report details and audit notes for unnecessary personal data and define a retention/redaction rule before launch.
- Remove the deleted account's pending login-attempt and one-time-token state where safely addressable. Existing HMAC rate-limit records expire under their existing short retention policy; do not add raw email/IP values to support deletion.

### Transaction and failure guarantees

1. Require recent password re-authentication or a fresh verified confirmation before starting deletion.
2. Serialize on the user row with `SELECT ... FOR UPDATE`; make the operation idempotent and safe under concurrent requests.
3. Perform tombstone transition, content/relationship cleanup, message redaction, token invalidation, and a minimal deletion event in one database transaction. A failure at any step must roll back the entire transition.
4. Do not report deletion as complete until commit succeeds. If later work requires a background job, introduce an explicit deletion state and durable job/outbox record first; never leave an account half-anonymized and active.
5. Keep backup expiry and restore-time tombstone replay as separate operational release gates. A tombstone row in the live database does not prove that old backup copies have expired.

### Regression tests and remaining verification

- [x] A deleted user cannot log in or use old bearer tokens; the deleted state remains distinct from temporary suspension.
- [x] Original email and username can be registered by a new account after deletion, while the reserved tombstone namespace cannot be claimed.
- [x] Reports filed by the deleted user and associated moderator audit rows survive reporter anonymization.
- [x] The deleted user's posts/comments disappear according to policy, while unrelated posts and comments remain.
- [x] Messages authored by the deleted user are redacted; the other participant's messages remain available through read-only history. Sending a new message to the tombstone is rejected.
- [x] Relationships and notifications are removed; repeated and concurrent deletion requests converge on one tombstone.
- [x] Failure injection at the deletion transaction boundary leaves the complete pre-deletion state, never a partial state.
- [x] PostgreSQL CI concurrency test verifies concurrent deletion requests converge on one tombstone.
- [ ] Expand failure injection to each cleanup stage and verify behavior against the release database.
- [ ] Complete an end-to-end privacy review proving export, profile, feed, search, notifications, and moderator views never expose former identifiers or treat the tombstone as an active person.

## Report and audit free-text retention review

`community_reports.details` stores optional reporter-supplied free text, and `community_report_audit.note` stores moderator-supplied free text. Both are returned to authorized moderators; report details are also included in the reporting user's own export. Account tombstoning currently preserves these fields and their report/audit rows. They may contain personal information about the reporter, the reported person, witnesses, or third parties. No automatic expiry or redaction policy is currently implemented. Before public launch, the service owner must approve a jurisdiction-appropriate purpose, access, retention period, deletion/redaction criteria, legal-hold exception, and appeal process. Do not invent a retention period in code or silently erase safety evidence. Add tests for the approved policy once decided.

## Release gates

- [x] Implement the retained tombstone transaction; do not rely on implicit user-row cascade deletion.
- [x] Add transaction rollback coverage and PostgreSQL concurrent-delete coverage.
- [ ] Expand failure injection across cleanup stages and run against the release database.
- [ ] Test the effect on both sides of private conversations in a hosted isolated E2E environment.
- [x] Test reports and moderator audit history after reporter anonymization.
- [ ] Define report/audit free-text retention and redaction policy, then implement and test it.
- [ ] Test idempotency, concurrent requests, token invalidation, and unique email/username reuse policy in the release environment.
- Define and test backup expiry and restore behavior before claiming full erasure.
- Obtain a privacy/legal policy review appropriate to the service's operating jurisdiction.
- Keep this API isolated and un-deployed until migration and PostgreSQL integration tests pass.

## Current boundary

The JSON export endpoint is implemented and tested in the isolated branch, but still materializes every matching row in memory; a bounded/background strategy or strict load-tested account-size limit is required before public launch. Email verification, verification-link resend, and password recovery have automated API and PostgreSQL coverage; real SMTP delivery and hosted browser flows remain unverified. Moderator account suspension is separate from deletion. The `DELETE /v1/me` tombstone workflow has automated SQLite rollback/retention coverage and a passing PostgreSQL concurrent-delete CI test. Backup expiry, restore-time tombstone replay, report/audit free-text retention, expanded failure injection, and production operations remain release blockers. Do not enable public registration or represent the isolated backend as launch-ready.
