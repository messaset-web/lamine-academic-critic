# Real literary community backend — isolated implementation plan

## Isolation boundary
- Work only on feature/literary-community-real-backend.
- Do not merge this branch into main or the existing demo branch.
- Keep the critic application's database, service, and secrets separate.
- Keep the browser-only demo unchanged until API integration is reviewed.

## Initial backend slice
The community-api service introduces PostgreSQL models and endpoints for accounts, literary posts, visibility, follows, comments, and reactions. It uses Argon2 password hashing, short-lived JWTs, SQLAlchemy parameterized operations, bounded inputs, and an explicit CORS allowlist. Its SQL schema uses community-prefixed table names.

## Public-launch blockers
1. Email verification and account recovery.
2. Per-account/IP rate limits and anti-automation controls.
3. Friend requests and a full privacy matrix for friends/followers/private profiles.
4. Private messages with participant-only authorization and no feed/log leakage.
5. Moderation, reports, blocking, and abuse response.
6. Account export/deletion with transactional cleanup and retention policy.
7. Database backups, restore drills, monitoring, migrations, and secret rotation.
8. Automated API tests, dependency scanning, and independent security review.

## Deployment gate
No database or public API service is created by this commit. First verify free-tier limits and retention and confirm a dedicated database can be provisioned without cost. Then apply schema in an isolated test database, run API tests, and deploy only the new backend service on this feature branch. Never modify the existing Render critic service or merge to production as part of this work.
