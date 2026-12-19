# Account data export and deletion policy

Status: authenticated account export implemented in the isolated backend; permanent account deletion is not implemented and must not be represented as available.

## Export endpoint

- `GET /v1/me/export` requires a valid bearer token.
- The account ID comes only from the authenticated token; there is no user-ID parameter.
- The response includes the account profile, authored posts and comments, reactions, follows, friend requests, messages in conversations where the account is a participant, notifications received, reports filed, and blocks involving the account.
- Queries are scoped to the authenticated account. The export must never include another account's unrelated content or inbox.
- Messages are shared conversation records. An export includes the messages in which the requester is a sender or recipient; it can therefore include text authored by the other participant. This is disclosed in the response.
- Moderator-only audit notes and internal security logs are excluded from the ordinary user export.
- The endpoint returns JSON and does not create a file, email it, or persist an export copy on the server.
- **Scale limitation:** the current handler materializes all matching rows in memory and returns one synchronous response. This is acceptable only for the current isolated/test scale; before public launch, either implement a bounded background export with short-lived private download access or establish and load-test strict per-account size limits. Do not silently truncate an export.

## Deletion design constraints

A direct `DELETE community_users` is unsafe with the current schema. Several foreign keys cascade from users into content, messages, notifications, and reports. Moderator audit records also use `ON DELETE RESTRICT`. A naive hard delete can destroy another participant's conversation history or moderation evidence.

Before implementing permanent deletion, the service must adopt and test these rules:

1. **Immediate access revocation:** deactivate the account in the same transaction as the deletion request so existing bearer tokens stop working.
2. **Profile and authentication data:** remove email, username, display name, biography, and usable password credentials from the public/authentication surface. Keep only a non-identifying tombstone identifier where required by retained records.
3. **Authored literary content:** deletion behavior must be explicit. Default recommendation is to remove the account's posts and comments, including dependent reactions and comment notifications, unless the user explicitly chooses a clearly described content-retention option.
4. **Private conversations:** redact content authored by the deleting account while preserving the other participant's own messages and conversation integrity. Do not cascade-delete the other participant's messages.
5. **Social relationships:** remove follows, blocks, and pending/accepted friendship edges involving the account; do not recreate them if the account is restored.
6. **Reports and moderation evidence:** retain only the minimum report and audit data required for safety, abuse prevention, appeals, and legal obligations. Pseudonymize reporter/target identity where possible; do not silently erase a moderator's audit trail.
   - **Current schema hazard:** `community_reports.reporter_id` uses `ON DELETE CASCADE`, and `community_report_audit.report_id` also uses `ON DELETE CASCADE`. Deleting a reporter therefore deletes their reports and, through the second cascade, the associated moderator audit history. Separately, `moderator_id` uses `ON DELETE RESTRICT`, so a moderator account with audit rows cannot be hard-deleted. These constraints conflict with the retention goal and must be redesigned explicitly before deletion is implemented; tests must prove that report evidence and moderator decisions survive reporter anonymization and moderator offboarding.
7. **Backups:** explain that deletion from active databases does not instantly remove copies in encrypted backups. Define a finite backup-expiry period, access restrictions, and restore-time reapplication of deletion tombstones before promising full erasure.
8. **Operational controls:** require recent re-authentication or an equivalent verified confirmation, idempotent processing, an audit event, and a recoverable job/state model. Never perform an irreversible multi-table deletion in an unbounded web request.

## Release gates

- Implement a dedicated deletion-request/tombstone model and migration; do not rely on implicit cascade behavior.
- Add transaction and failure-injection tests proving partial deletion cannot be reported as complete.
- Test the effect on both sides of private conversations.
- Test reports, moderator audit history, and appeals after account anonymization.
- Test idempotency, concurrent requests, token invalidation, and unique email/username reuse policy.
- Define and test backup expiry and restore behavior before claiming full erasure.
- Obtain a privacy/legal policy review appropriate to the service's operating jurisdiction.
- Keep this API isolated and un-deployed until migration and PostgreSQL integration tests pass.

## Current boundary

The JSON export endpoint is implemented and tested in the isolated branch. Email verification, verification-link resend, and password recovery are implemented with automated API and PostgreSQL coverage; real SMTP delivery and hosted browser flows remain unverified. Moderator account suspension is a separate enforcement action: it deactivates the account, increments the session version, invalidates outstanding one-time account tokens, rejects pending friend requests, and hides the account's public activity. It does not perform permanent deletion, anonymize retained content, or erase conversation history. Permanent deletion, backup expiry, restore-time tombstone replay, and production operations remain unimplemented. Do not describe the current endpoint as account deletion.
