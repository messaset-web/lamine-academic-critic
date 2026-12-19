# Real literary community backend — isolated implementation plan

## Isolation boundary
- Work only on feature/literary-community-real-backend.
- Do not merge this branch into main or the existing demo branch.
- Keep the critic application's database, service, and secrets separate.
- Keep the browser-only demo unchanged until API integration is reviewed.

## Initial backend slice
The community-api service introduces PostgreSQL models and endpoints for accounts, literary posts, visibility, follows, comments, and reactions. It uses Argon2 password hashing, short-lived JWTs, SQLAlchemy parameterized operations, bounded inputs, and an explicit CORS allowlist. Its SQL schema uses community-prefixed table names.

## Implemented foundations (isolated branch; not production-verified)
- Friend requests, accepted-friend private messaging, and public/followers/friends/private content visibility.
- Participant-scoped message reads and writes, block enforcement, writer discovery, recommended feed, notifications, and account data export.
- User reports, moderator-only review endpoints, moderation-hidden content, and decision audit records.
- PostgreSQL-oriented schema, relationship-pair locking, a unique pending friend-request constraint, and PostgreSQL concurrency integration tests.
- Exact-origin CORS validation, production registration fail-closed behavior, token revocation on logout, liveness/readiness probes, and API/demo CI workflows.

## Remaining public-launch blockers
1. Email verification, password recovery, and trusted account onboarding.
2. Shared persistent rate limiting and anti-automation controls, with a verified hosting-proxy client-IP trust model.
3. Independent security review, dependency/vulnerability scanning, and operational abuse-response procedures.
4. A designed and tested permanent account deletion/tombstone workflow; export exists, deletion does not.
5. Backups, restore drills, migration execution/rollback procedures, monitoring, alerting, and secret rotation.
6. Hosted browser-to-API end-to-end verification against an isolated PostgreSQL database.
7. Verified free-tier capacity, retention, and availability constraints; no paid resources may be provisioned without explicit approval.

## Deployment gate
No database or public API service is created by this work. Before any deployment, verify free-tier limits and retention and confirm a dedicated database can be provisioned without cost. Apply schema only to an isolated community database, run API and PostgreSQL concurrency tests, and deploy only the new backend service after explicit approval. Never modify the existing Render critic service or merge to production without explicit approval.
