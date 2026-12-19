# Literary community — pre-launch checklist

Status: **blocked / not approved for public launch**. This checklist describes release evidence that must exist before the isolated community backend can be exposed to real users. A checked item requires recorded evidence, not an intention or a passing unit test alone.

## 1. Account access and abuse controls

- [ ] Implement email verification with expiring, single-use verification tokens; keep public registration closed until it is tested end to end.
- [ ] Implement password recovery with expiring, single-use tokens, generic responses that do not disclose whether an account exists, and token/session revocation after a successful reset.
- [ ] Add shared, persistent rate limiting for login, registration, password recovery, verification attempts, and other abuse-sensitive routes. An in-process counter is not sufficient across multiple workers or instances.
- [ ] Verify the hosting proxy/client-IP trust configuration before using IP-based limits; never trust arbitrary forwarded-IP headers from the public internet.
- [ ] Define trusted moderator onboarding, identity verification, least privilege, emergency access revocation, and an auditable operator process.
- [ ] Complete and test the account deletion/tombstone workflow. The account export endpoint is not account deletion; follow the data-lifecycle policy.

## 2. Database and migration safety

- [ ] Provision a dedicated PostgreSQL database for the community only, after explicit approval and confirmation that the selected plan has no unapproved cost.
- [ ] Confirm the community database credentials and schema are not shared with the critic application.
- [ ] Apply the current schema to a clean isolated database and to a representative existing community database; verify repeat application and migration ordering.
- [ ] Document migration backup, execution, verification, rollback/forward-fix, and ownership for each release.
- [ ] Run the PostgreSQL concurrency suite against PostgreSQL, not only SQLite or mocked sessions.
- [ ] Configure encrypted backups, access restrictions, retention/expiry, and perform a restore drill. Confirm deletion tombstones are replayed before restored data becomes accessible.

## 3. Hosting, secrets, and browser boundary

- [ ] Deploy only a separately named community API service after approval. Do not change the existing critic service, its database, URL, or secrets.
- [ ] Store database credentials, JWT signing secret, moderator IDs, and any email-provider credentials only in server-side secret configuration; never in Git, browser bundles, or logs.
- [ ] Use a high-entropy JWT secret, document rotation and incident revocation, and verify that rotation invalidates sessions as intended.
- [ ] Configure HTTPS and exact approved CORS origins only after the final browser origin is known. CORS is not a substitute for authentication or authorization.
- [ ] Disable or protect interactive API documentation in public production.
- [ ] Verify liveness and database-backed readiness behavior separately; a successful liveness response does not establish database readiness.
- [ ] Confirm the selected hosting and database plans, sleeping/retention behavior, capacity, and limits. Do not provision paid resources without explicit user approval.

## 4. Security, privacy, and moderation

- [ ] Complete an independent security review covering authentication, authorization, object-level access, privacy filters, messaging, blocking, exports, moderation, and abuse controls.
- [ ] Run dependency and vulnerability scanning; triage and resolve or explicitly accept findings before launch.
- [ ] Review data minimization, retention, privacy notices, report handling, moderator access, and jurisdiction-appropriate legal obligations.
- [ ] Test account export scoping and deletion effects on both participants in shared conversations, reports, audit trails, and backups.
- [ ] Define an abuse-response process for reports, urgent safety issues, moderator misuse, account compromise, and security incidents.
- [ ] Ensure audit logs do not expose passwords, bearer tokens, reset/verification tokens, or unnecessary private message contents.

## 5. Release verification and approval

- [ ] Run the complete API and demo regression workflows on the exact release commit.
- [ ] Run PostgreSQL concurrency and migration tests against the isolated release database.
- [ ] Complete browser-to-API end-to-end tests against an isolated environment; do not use the critic service or production user data as test fixtures.
- [ ] Verify registration remains closed in production configuration until all account-access and abuse gates above pass.
- [ ] Record service owner, incident contact, monitoring/alert thresholds, backup owner, and rollback decision-maker.
- [ ] Obtain explicit approval for provisioning, deployment, DNS/CORS changes, and any production data migration.

## Current decision

The backend remains an isolated development foundation. Public registration must remain closed. No production database or community API service is authorized by this checklist. Do not merge this branch, deploy it, or connect it to the critic service as part of routine development work.

Related policies:
- [Account export and deletion policy](community-account-data-lifecycle.md)
- [Backend implementation and isolation plan](community-real-backend-plan.md)
- [Community API setup and configuration](../community-api/README.md)
