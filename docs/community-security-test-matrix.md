# Community security and privacy test matrix

Status: combined regression matrix for the local browser prototype and the isolated authenticated community API.
Scope: browser-side checks are consistency safeguards, not security controls. The local demo stores data in localStorage; the separately maintained API has server-side authentication and authorization tests, but is not yet deployed or integrated end-to-end with the demo.

## A. Local prototype regression tests

Run from the repository root:

\`\`\`sh
node --test community-demo/tests/*.test.cjs
\`\`\`

The tests extract the privacy helper functions from the demo page and cover:

| Case | Expected result |
|---|---|
| Private post with comments set to everyone | A different identity cannot view or comment |
| Followers-only post and followers-only comments | A follower can comment; a non-follower cannot |
| Public post with comments disabled | View allowed; comment denied |
| Account erasure | Remove the demo user's works, comments, reactions, relationships, messages, notices, and reports tied to removed content while preserving unrelated records |
| Account erasure with failed storage write | Restore the previous in-memory state; do not claim deletion succeeded |
| Comment erasure | Remove reports targeting the erased comment without deleting unrelated post reports |
| Untrusted rendered text | Escape post, message, report, trash, and revision content before HTML insertion |
| Owner commenting on own post | Denied by the comment helper |
| Friends-only post viewed by a non-friend | View and comment denied |

These are regression tests of prototype logic only. They do not simulate browser tampering, real HTTP requests, authenticated sessions, or database policies.

## B. Required backend authorization tests

Every test must be executed against a non-production database using three identities: anonymous, owner A, and unrelated user B. Add owner C where a third-party relationship is needed. Assert both returned rows and affected-row counts; a denied mutation must change zero records.

| Area | Scenario | Expected result |
|---|---|---|
| Profiles | Anonymous reads public profile | Allowed, public fields only |
| Profiles | User B reads followers-only profile of A without following | Denied |
| Profiles | User B reads private profile of A | Denied |
| Posts | Anonymous reads published public post | Allowed |
| Posts | Anonymous reads draft/private post | Denied |
| Posts | User B reads A's followers-only post without following | Denied |
| Posts | User B reads A's friends-only post without friendship | Denied |
| Posts | User B changes A's post body, visibility, owner ID, or deletion state | Denied; zero rows changed |
| Posts | User A edits own post | Allowed |
| Comments | User B comments on a post they cannot read | Denied even if comment policy says everyone |
| Comments | User B comments when post is visible but comments are disabled | Denied |
| Comments | User B edits or deletes A's comment | Denied; zero rows changed |
| Comments | User A edits or deletes own comment | Allowed |
| Follows | Anonymous creates a follow edge | Denied |
| Follows | User B changes an edge owned by A | Denied |
| Friendships | User B accepts or cancels a request not addressed to/from B | Denied |
| Reactions | User B removes A's reaction or forges A as actor | Denied |
| Messages | Anonymous reads any conversation | Denied |
| Messages | User B reads a conversation between A and C | Denied |
| Messages | User B inserts a message with a forged sender ID | Denied |
| Messages | A and B read their own conversation | Allowed only to participants |
| Storage | User B reads A's private object | Denied |
| Storage | User B overwrites or deletes A's object | Denied |
| Export | User A exports data | Only A's records and permitted shared records |
| Export | User B requests export for A by changing an ID | Denied |
| Deletion | User A requests account deletion | Only A's account data is deleted under documented retention rules |
| Moderation | Ordinary user assigns self moderator/admin role | Denied |
| Abuse controls | Anonymous or user exceeds configured rate limit | Rejected without bypassing shared limits |

## Backend checks currently implemented in the isolated API suite

The following checks have executable regression coverage in `community-api/tests/test_api.py`:

- Bearer-token authentication, invalid credentials, and rejection of inactive accounts at both login and authenticated-request time.
- Public/followers/friends/private post visibility and private-profile visibility.
- Recipient-only friend-request acceptance and participant-only direct-message access.
- Owner-only post/comment edits and deletions.
- Private notification inbox and recipient-only read actions.
- Blocking behavior across profile visibility and social interactions.
- Report intake constraints, moderator-only review, moderation enforcement, and audit retrieval.
- Hidden-post visibility: the author retains appeal context while unrelated readers cannot see the post.

These checks run against an isolated SQLite test database. They are not evidence of PostgreSQL migration correctness, multi-instance rate limiting, email verification, password recovery, browser/API integration, or production readiness. CI success confirms only that the listed automated checks passed.

## C. Database and migration gates

- Enable row-level security on every user-owned table before inserting user data.
- Use deny-by-default policies and test SELECT, INSERT, UPDATE, and DELETE independently.
- Derive owner/sender identity from the authenticated session, never from a client-supplied owner ID.
- Use constraints for valid visibility and comment-policy values, foreign keys, uniqueness, and bounded text lengths.
- Verify indexes for feed ordering, owner lookups, and conversation participant lookup.
- Apply migrations to a disposable test project; test both clean install and upgrade from the previous schema.
- Test rollback or forward-fix procedures before any production connection.
- Confirm no service-role key, database password, or private API secret appears in browser assets, Git history, logs, or build output.

## D. Privacy, resilience, and release gates

- Drafts and private messages must not appear in feeds, search, previews, public caches, analytics payloads, or logs.
- Confirm export completeness and deletion semantics, including backups and legally required retention.
- Verify backup restoration with a real restore drill; a successful backup job alone is insufficient.
- Test shared rate limiting across more than one application instance.
- Simulate auth/database/storage outages and verify the literary critic routes continue working.
- Keep the community feature flag disabled by default until all authorization tests pass.
- Do not enable real messaging or uploads in the first text-only release.
- Do not connect a paid provider, provision a database, or change production without explicit owner approval.

## User-pair relationship serialization (isolated branch)

- Follow creation, friend-request creation, acceptance/rejection, direct-message sending, and block creation acquire the two user rows in ascending ID order with `SELECT ... FOR UPDATE` before locking request rows, rechecking block/friendship state, and writing.
- Block creation also locks matching pending and accepted friend-request rows before revoking those relationships. This prevents a request acceptance already in progress from leaving an accepted friendship after the block transaction commits, and serializes new follow/request/message writes against a block on PostgreSQL.
- These locks are effective only on databases that implement row-level locking. SQLite test runs do not prove the concurrency invariant. The API workflow runs isolated PostgreSQL 16 integration tests: two independent transactions acquire the same user pair in reversed argument order (the second must wait for the first to commit); the partial unique index rejects a reverse-direction duplicate pending friend request while permitting a new request after rejection; and block creation is tested against in-flight follow, friend-request acceptance/rejection, and private-message operations. The route-level tests verify that block waits for the competing transaction, removes the follow or revokes the friendship, and prevents subsequent messages. Unfollow/unblock lifecycle concurrency and broader cross-endpoint races remain open review items.

## Report-submission concurrency invariant (isolated branch)

- A partial unique index on (reporter_id, target_type, target_id) where status='pending' prevents simultaneous duplicate pending reports for the same reporter and target.
- The API still performs a friendly pre-check, but the database index is authoritative under concurrent submissions; an IntegrityError is rolled back and translated to HTTP 409.
- SQLite metadata tests verify the index definition. PostgreSQL deployment schema creates the matching partial unique index; an existing database must be checked for duplicate pending rows before applying it. The SQLite test does not replace a PostgreSQL concurrency integration test, which remains a release check.

## Friend-request concurrency invariant (isolated branch)

- A partial unique index enforces at most one pending request for each unordered user pair, including simultaneous requests sent in opposite directions.
- The index is defined for both SQLite test metadata and PostgreSQL schema initialization; accepted and rejected history rows are retained, so a fresh request after rejection remains possible.
- Sending a request maps a uniqueness race to HTTP 409 and rolls back the transaction, including its notification insert.
- Accept and reject handlers first acquire the same ordered user-pair lock used by block creation, then lock the pending request row with `SELECT ... FOR UPDATE` before changing its terminal status. PostgreSQL integration covers both accept-versus-block and reject-versus-block route-level races.

## Current known boundary

The live demo is a single-browser localStorage simulation. Its JavaScript checks improve consistency and prevent accidental UI exposure, but a user can alter localStorage or call browser functions directly. It is not suitable for storing confidential work, real private messages, or multiple real users until server-side authentication and database-enforced authorization exist.


## Authentication hardening status (isolated branch)

- Unknown-email login attempts are verified against a precomputed dummy Argon2 hash before returning the same generic 401 Incorrect email or password response used for incorrect passwords and inactive accounts. This reduces a straightforward timing-based account-enumeration signal; it is not a guarantee of perfectly constant response time.
- Regression coverage verifies that unknown-email and wrong-password attempts return identical status and response bodies, and that the unknown-email path invokes password verification with the dummy hash.
- Persistent login throttling is still **not implemented**. Do not expose public registration or production login until a shared, atomic limiter is configured and tested across multiple API instances.
- A safe limiter requires an explicitly trusted client-IP extraction strategy for the hosting proxy, keyed pseudonymous identifiers (not raw email/IP storage), per-account and per-source controls, bounded retention, 429/Retry-After behavior, and concurrency tests against PostgreSQL. Do not trust arbitrary client-supplied X-Forwarded-For values.
- Report submission now locks the reporter account row before checking the 10-per-hour quota, serializing concurrent submissions on PostgreSQL so parallel requests cannot all pass the same stale count. A PostgreSQL integration race test launches 11 simultaneous submissions and requires exactly 10 commits and one limited result. This is an account-scoped report quota only; it is not a general login/API rate limiter.
- The PostgreSQL integration job proves selected row-lock and uniqueness races; it does not prove proxy identity, distributed login throttling, or all endpoint-level relationship races.

## CORS origin configuration (isolated branch)

- `COMMUNITY_CORS_ORIGINS` accepts only explicit HTTP/HTTPS browser origins; wildcard origins, URL paths, credentials, query strings, fragments, whitespace/control characters, missing hosts, malformed ports, and out-of-range ports fail closed at startup.
- The allowlist remains empty by default. When configured, credentials are enabled only for those exact origins; CORS is not an authentication or authorization mechanism.
- Regression tests cover valid default/custom ports and each rejected origin form. Deployment must still set the exact trusted frontend origin; no production origin is assumed in code.

## Authentication failure handling

- Login uses a dummy password hash when the email is unknown and returns the same generic denial for unknown accounts, wrong passwords, and inactive accounts.
- If a stored password hash is malformed or unsupported, login fails closed with the same generic 401 response after a dummy verification; it must not leak a hash-format error as a server exception.
- Regression coverage verifies the malformed-hash path. These controls reduce account-enumeration signals but do not replace persistent rate limiting or make timing behavior constant-time.

## Runtime health and readiness

- `GET /healthz` is a lightweight liveness signal only; it does not claim the database is reachable.
- `GET /readyz` executes a trivial database query and returns 503 when the configured database cannot be reached. Hosting health checks should use readiness when routing traffic requires database availability, while liveness should not restart a process solely because the database is temporarily unavailable.
- Regression coverage verifies both probes against the isolated test database. Hosted PostgreSQL connectivity and deployment health remain unverified until an approved deployment exists.


- PostgreSQL integration coverage includes concurrent moderator review of one report: one decision succeeds, the competing decision receives `409`, and exactly one audit row is written.
